"""Reproduce the access-equity and marginal-reach research questions."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .access import (compute_access, evaluate_unique_reach, greedy_coverage,
                     rank_new_reach, spatial_block_ids, summarize_equity)
from .credit_unions import load_credit_unions
from .data import load_public_data
from .need import LEGACY_YEAR, load_need_data
from .origins import anchor_unroutable_points
from .boundaries import load_boundaries
from .routing import build_travel_matrices, load_road_graph, validate_routing_cache

QUESTION_SOURCE = "CPB_Branch_Recommendation_Combined.pptx.pdf"
QUESTIONS = {
    "RQ4": "Who Has the Weakest Branch Access?",
    "H4": "High-need and Native Hawaiian & Pacific Islander tracts have less branch access.",
    "RQ5": "Who Does McCully Reach That Others Don't?",
    "H5": "Few rely on McCully by car, more by walk or bus; a high-need site elsewhere reaches more still.",
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def write_json(path, value):
    path.write_text(json.dumps(_json_safe(value), indent=2, allow_nan=False) + "\n", encoding="utf-8")


def common_routing_cohort(matrices, origins, destinations):
    """Audit missing snaps and use the same known origin/destination set in all modes.

    Unknown routes are never converted to infinity. Inaccessible routes that
    the router explicitly marks infinite remain in the analysis denominator.
    """
    bad_origins, bad_destinations = set(), set()
    for mode, matrix in matrices.items():
        bad_origins.update(matrix.index[matrix.isna().all(axis=1)].astype(str))
        bad_destinations.update(matrix.columns[matrix.isna().all(axis=0)].astype(str))
    included_origins = origins.loc[~origins.geoid.isin(bad_origins)].copy()
    included_destinations = destinations.loc[~destinations.destination_id.isin(bad_destinations)].copy()
    if included_origins.empty or included_destinations.empty:
        raise ValueError("No common routed cohort remains; inspect routing snap settings")
    if "243616" in bad_destinations or "mccully_anchor" in bad_destinations:
        raise ValueError("McCully has an unknown route snap; resolve it before comparing sites")
    selected = {}
    for mode, matrix in matrices.items():
        selected[mode] = matrix.loc[included_origins.geoid, included_destinations.destination_id]
        if selected[mode].isna().any().any():
            raise ValueError(f"Partial unknown routes remain for {mode}; inspect the matrix")
    origin_audit = origins.copy()
    origin_audit["included_in_common_routing_cohort"] = ~origin_audit.geoid.isin(bad_origins)
    destination_audit = destinations.copy()
    destination_audit["included_in_common_routing_cohort"] = ~destination_audit.destination_id.isin(bad_destinations)
    return selected, included_origins.reset_index(drop=True), included_destinations, origin_audit, destination_audit


def _travel(root, origins, destinations, modes, args, processed):
    validate_routing_cache(root)
    settings = {"modes": modes, "service_date": args.service_date, "departure_time": args.departure_time,
                "max_journey_minutes": args.max_journey_minutes, "max_walk_minutes": args.max_walk_minutes,
                "max_snap_km": args.max_snap_km}
    inputs = {"origins": origins.to_csv(index=False), "destinations": destinations.to_csv(index=False),
              "settings": settings, "routing_code": digest(Path(__file__).with_name("routing.py")),
              "source_manifest": digest(root / "data/raw/rq45_routing/manifest.json")}
    signature = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    metadata_path = processed / "travel_metadata.json"
    if metadata_path.exists() and not args.rebuild_travel:
        cached = json.loads(metadata_path.read_text())
        if cached.get("input_signature") == signature:
            matrices = {}
            for mode in modes:
                path = processed / f"travel_{mode}.csv.gz"
                if not path.exists() or digest(path) != cached["matrix_sha256"][mode]:
                    raise ValueError("Cached travel matrix changed; rerun with --rebuild-travel")
                matrices[mode] = pd.read_csv(path, index_col=0)
                matrices[mode].index = matrices[mode].index.astype(str)
                matrices[mode].columns = matrices[mode].columns.astype(str)
            print("Using verified local travel matrices", flush=True)
            return matrices, cached
    print(f"Routing {len(origins)} origins to {len(destinations)} destinations by {', '.join(modes)}...", flush=True)
    matrices, metadata = build_travel_matrices(root, origins, destinations, **settings)
    hashes = {}
    for mode, frame in matrices.items():
        path = processed / f"travel_{mode}.csv.gz"
        frame.to_csv(path, compression={"method": "gzip", "mtime": 0})
        hashes[mode] = digest(path)
    metadata.update(input_signature=signature, matrix_sha256=hashes)
    write_json(metadata_path, metadata)
    return matrices, metadata


def run_rq45(args):
    root = args.repo.resolve()
    output = root / "outputs/rq45"
    processed = root / "data/processed/rq45"
    for directory in [output, processed]:
        directory.mkdir(parents=True, exist_ok=True)
    modes = tuple(args.modes.split(","))
    if len(set(modes)) != len(modes) or not set(modes).issubset({"drive", "walk", "bus"}):
        raise ValueError("--modes must contain unique drive,walk,bus values")
    thresholds = {"drive": args.drive_minutes, "walk": args.walk_minutes, "bus": args.bus_minutes}
    if any(not np.isfinite(thresholds[m]) or thresholds[m] <= 0 or thresholds[m] > args.max_journey_minutes for m in modes):
        raise ValueError("Access thresholds must be positive and no greater than the routing horizon")
    branches, tracts = load_public_data(root)
    need = load_need_data(root, year=LEGACY_YEAR)
    tracts = tracts.merge(need, on="geoid", validate="one_to_one")
    # TheBus and archived road extract cover Oahu. Other-island centroids must
    # never be silently interpreted as inaccessible in an Oahu routing model.
    tracts = tracts.loc[tracts.county_fips.eq("15003") & tracts.population.gt(0)].copy()
    # Large rural tracts can have an internal point in unroaded land. Move only
    # those onto an in-tract road node so their residents are not dropped.
    tracts = anchor_unroutable_points(tracts, load_boundaries(root, county_fips="15003"),
                                      [load_road_graph(root, "drive").nodes, load_road_graph(root, "walk").nodes],
                                      args.max_snap_km)
    branches = branches.loc[branches.county_fips.eq("15003") & branches.service_type.isin([11, 12, 13])].copy()
    branches["institution_type"] = "bank"
    credit_unions, geocode_audit = load_credit_unions(root)
    geocode_audit.to_csv(output / "credit_union_geocode_audit.csv", index=False)
    credit_unions = credit_unions.loc[credit_unions.county_fips.eq("15003")]
    columns = ["branch_id", "bank_id", "bank_name", "branch_name", "latitude", "longitude", "institution_type"]
    institutions = pd.concat([branches[columns], credit_unions[columns]], ignore_index=True)
    institutions["destination_id"] = institutions.branch_id
    institutions["destination_type"] = "branch"
    candidates = tracts[["geoid", "latitude", "longitude", "need_index", "need_quintile"]].copy()
    candidates["destination_id"] = "tract_" + candidates.geoid
    candidates["branch_name"] = "Tract " + candidates.geoid
    candidates["destination_type"] = "candidate"
    target = branches.loc[branches.branch_id.eq("243616")].iloc[0]
    anchor = pd.DataFrame([{"destination_id": "mccully_anchor", "latitude": target.latitude,
                            "longitude": target.longitude, "branch_name": "McCully reference",
                            "destination_type": "candidate"}])
    candidates = pd.concat([candidates, anchor], ignore_index=True)
    destinations = pd.concat([institutions, candidates], ignore_index=True)
    origins = tracts.rename(columns={"geoid": "origin_id"})[["origin_id", "latitude", "longitude"]]
    matrices, travel_metadata = _travel(root, origins, destinations, modes, args, processed)
    matrices, cohort, destinations, origin_audit, destination_audit = common_routing_cohort(matrices, tracts, destinations)
    origin_audit.to_csv(output / "routing_origin_audit.csv", index=False)
    destination_audit.to_csv(output / "routing_destination_audit.csv", index=False)
    cohort.to_csv(processed / "tract_need.csv", index=False)
    destinations.to_csv(processed / "destinations.csv", index=False)
    institutions = destinations.loc[destinations.destination_type.eq("branch")]
    candidate_sites = destinations.loc[destinations.destination_type.eq("candidate")]
    networks = {
        "cpb": institutions.loc[institutions.bank_id.eq("17308"), "destination_id"].tolist(),
        "banks": institutions.loc[institutions.institution_type.eq("bank"), "destination_id"].tolist(),
        "banks_and_credit_unions": institutions.destination_id.tolist(),
    }
    access_rows, quintile_rows, gap_rows, unique_rows, unique_summaries, ranking_rows, curves = [], [], [], [], [], [], []
    candidate_ids = candidate_sites.destination_id.tolist()
    for mode, matrix in matrices.items():
        threshold = thresholds[mode]
        for name, ids in networks.items():
            access = compute_access(matrix[ids], cohort, ids, threshold)
            quintiles, gaps = summarize_equity(access, spatial_block_ids(cohort, args.cell_km), args.bootstrap, args.seed)
            detail, unique = evaluate_unique_reach(matrix[ids], cohort, ids, threshold_minutes=threshold)
            for frame in (access, quintiles, gaps, detail):
                frame["mode"], frame["network"] = mode, name
            access_rows.append(access)
            quintile_rows.append(quintiles)
            gap_rows.append(gaps)
            unique_rows.append(detail)
            unique.update(mode=mode, network=name)
            unique_summaries.append(unique)
        # RQ5 relocation: existing CPB network excluding McCully is common to
        # both the rebuild reference and every alternative candidate.
        baseline_ids = [i for i in networks["cpb"] if i != "243616"]
        ranked = rank_new_reach(matrix[baseline_ids], matrix[candidate_ids], cohort, candidate_ids, threshold)
        ranked = ranked.merge(candidate_sites[["destination_id", "latitude", "longitude", "branch_name", "need_index", "need_quintile"]],
                              left_on="site_id", right_on="destination_id", validate="one_to_one")
        ranked["mode"] = mode
        ranking_rows.append(ranked)
        for objective in ("population", "high_need_population"):
            curve = greedy_coverage(matrix[baseline_ids], matrix[candidate_ids], cohort, candidate_ids,
                                    threshold, max_sites=3, objective=objective)
            curve["mode"] = mode
            curves.append(curve)
    frames = {"rq4_tract_access": pd.concat(access_rows, ignore_index=True),
              "rq4_need_quintiles": pd.concat(quintile_rows, ignore_index=True),
              "rq4_equity_gaps": pd.concat(gap_rows, ignore_index=True),
              "rq5_mccully_catchments": pd.concat(unique_rows, ignore_index=True),
              "rq5_mccully_unique_reach": pd.DataFrame(unique_summaries),
              "rq5_candidate_reach": pd.concat(ranking_rows, ignore_index=True),
              "rq5_coverage_curves": pd.concat(curves, ignore_index=True)}
    # H5 specifically refers to a site located in a high-need area. This is
    # distinct from optimizing how many high-need residents a site reaches.
    high_need_sites = frames["rq5_candidate_reach"].loc[
        lambda d: ~d.is_reference & d.need_quintile.eq(5)].copy()
    high_need_sites["rank_among_high_need_sites"] = high_need_sites.groupby("mode").new_population.rank(
        method="min", ascending=False).astype("Int64")
    frames["rq5_high_need_sites"] = high_need_sites.sort_values(["mode", "rank_among_high_need_sites", "site_id"])
    if args.deposit_scores:
        scores = pd.read_csv(args.deposit_scores, dtype={"site_id": str})
        if not {"site_id", "relative_score"}.issubset(scores) or scores.site_id.duplicated().any():
            raise ValueError("Deposit scores require unique site_id and numeric relative_score columns")
        scores["relative_score"] = pd.to_numeric(scores.relative_score, errors="raise")
        if not np.isfinite(scores.relative_score).all() or scores.relative_score.le(0).any():
            raise ValueError("Deposit relative scores must be finite and positive")
        frames["rq5_deposits_and_reach"] = frames["rq5_candidate_reach"].merge(
            scores[["site_id", "relative_score"]], on="site_id", how="left", validate="many_to_one")
    for name, frame in frames.items():
        frame.to_csv(output / f"{name}.csv", index=False)
    summary = {"source": QUESTION_SOURCE, "source_pages": [15, 16, 18], "questions": QUESTIONS,
               "scope": "Oahu (Honolulu County 15003)", "modes": modes, "threshold_minutes": thresholds,
               "population_before_routing_exclusions": float(tracts.population.sum()),
               "population_analyzed": float(cohort.population.sum()),
               "excluded_population_unknown_snaps": float(tracts.population.sum() - cohort.population.sum()),
               "tracts_before_routing_exclusions": len(tracts), "tracts_analyzed": len(cohort),
               "network_branch_counts": {name: len(ids) for name, ids in networks.items()},
               "credit_union_geocodes_hawaii_matched": int(geocode_audit.included_in_network.sum()),
               "credit_union_geocodes_hawaii_total": len(geocode_audit),
               "credit_union_geocodes_oahu_unmatched": int((geocode_audit.county_fips.eq("15003") & ~geocode_audit.included_in_network).sum()),
               "candidate_count_excluding_reference": len(candidate_ids)-1,
               "max_journey_minutes": args.max_journey_minutes,
               "missing_need_population": float(cohort.loc[cohort.need_index.isna(), "population"].sum()),
               "bootstrap": args.bootstrap, "seed": args.seed,
               "service_date": args.service_date, "departure_time_hawaii": args.departure_time,
               "deposit_scores_supplied": bool(args.deposit_scores),
               "mcCully_unique_reach": unique_summaries}
    write_json(output / "summary.json", summary)
    manifest_paths = list((root / "data/raw").rglob("manifest.json"))
    metadata = {"settings": {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()},
                "source_manifest_sha256": {str(path.relative_to(root)): digest(path) for path in manifest_paths},
                "question_source_sha256": digest(root / QUESTION_SOURCE),
                "code_sha256": {str(p.relative_to(root)): digest(p) for p in (root / "src").rglob("*.py")},
                "packages": {p: importlib.metadata.version(p) for p in ["numpy", "pandas", "scipy", "matplotlib"]},
                "routing": travel_metadata}
    if args.deposit_scores:
        metadata["deposit_score_sha256"] = digest(args.deposit_scores)
    write_json(output / "run_metadata.json", metadata)
    from .rq45_report import write_rq45_report
    write_rq45_report(root, frames, summary, cohort)
    print(f"Finished RQ4/RQ5. Open {output / 'report.html'}", flush=True)
