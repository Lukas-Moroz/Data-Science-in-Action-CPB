"""Command line interface. Analysis never downloads data implicitly."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path

import pandas as pd

from .data import download_sources, load_public_data
from .features import LOCATION_FEATURES, build_features, make_candidates
from .modeling import cross_validate, rank_candidates
from .performance import analyze_performance, build_trend_summary, load_cpb_history
from .reporting import write_report

ROOT = Path(__file__).resolve().parents[2]
HISTORY_NAME = "CPB Summary Of Deposits - 2020 to 2026.csv"


def run_deposits(args):
    root = args.repo.resolve()
    output = root / "outputs" / "deposit_baseline"
    processed = root / "data" / "processed" / "deposit_baseline"
    output.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)
    branches, tracts = load_public_data(root)
    if "service_type" in branches:
        branches = branches.loc[pd.to_numeric(branches.service_type).isin([11, 12, 13])].copy()
    inventory = branches.copy()
    training = branches.loc[branches.deposits_dollars.gt(0)].copy().reset_index(drop=True)
    if training.year.nunique() != 1:
        raise ValueError("Expected a single FDIC snapshot year")
    features = build_features(training, inventory, tracts, args.radius_km, args.bank_radius_km)
    print(f"Fitting spatial validation on {len(training)} branches...", flush=True)
    predictions, metrics = cross_validate(features, folds=args.folds, seed=args.seed,
                                         cell_km=args.cell_km, alpha=args.alpha)
    history = load_cpb_history(root / HISTORY_NAME)
    trends, growth = build_trend_summary(history)
    h2, neighbors = analyze_performance(predictions, history)
    candidates = make_candidates(inventory, tracts, candidate_age=args.candidate_age)
    relocated_inventory = inventory.loc[inventory.branch_id.astype(str).ne("243616")]
    candidate_features = build_features(candidates, relocated_inventory, tracts,
                                        args.radius_km, args.bank_radius_km)
    print(f"Comparing {len(candidates)-1} tract centers using {args.bootstrap} paired spatial refits...", flush=True)
    rankings = rank_candidates(features, candidate_features, n_bootstrap=args.bootstrap,
                              seed=args.seed, cell_km=args.cell_km, alpha=args.alpha)
    missingness = pd.DataFrame({
        "feature": LOCATION_FEATURES,
        "branch_missing_count": features[LOCATION_FEATURES].isna().sum().to_numpy(),
        "branch_missing_fraction": features[LOCATION_FEATURES].isna().mean().to_numpy(),
        "candidate_missing_count": candidate_features[LOCATION_FEATURES].isna().sum().to_numpy(),
        "candidate_missing_fraction": candidate_features[LOCATION_FEATURES].isna().mean().to_numpy(),
    })
    # Reconcile source snapshots without substituting supplied outcomes into FDIC.
    year = int(training.year.iloc[0])
    reconciliation = history.loc[history.year.eq(year), ["branch_id", "branch_name", "deposits_dollars"]].merge(
        training.loc[training.bank_id.astype(str).eq("17308"), ["branch_id", "deposits_dollars"]],
        on="branch_id", how="outer", suffixes=("_cpb", "_fdic"), indicator=True)
    reconciliation["difference_dollars"] = reconciliation.deposits_dollars_cpb - reconciliation.deposits_dollars_fdic
    for name, frame in [("branches", inventory), ("tracts", tracts), ("branch_features", features),
                        ("candidate_features", candidate_features), ("cpb_history", history)]:
        frame.to_csv(processed / f"{name}.csv", index=False)
    for name, frame in [("h2_branch_predictions", predictions), ("h2_local_neighbors", neighbors),
                        ("h2_annual_trends", trends), ("h2_branch_growth", growth),
                        ("h3_candidate_rankings", rankings), ("validation_metrics", metrics),
                        ("feature_missingness", missingness),
                        ("cpb_fdic_reconciliation", reconciliation)]:
        frame.to_csv(output / f"{name}.csv", index=False)
    settings = {k: v for k, v in vars(args).items() if k not in {"repo", "command"}}
    settings["deposit_year"] = year
    summary = {"h2": h2, "settings": settings, "scope": "PDF research-question bullets 3 and 4: H2 and H3"}
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    files = [root / HISTORY_NAME] + sorted((root / "data" / "raw").rglob("*"))
    hashes = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}
    versions = {p: importlib.metadata.version(p) for p in ["numpy", "pandas", "scipy", "scikit-learn", "matplotlib"]}
    metadata = {"settings": settings, "input_sha256": hashes, "packages": versions,
                "code_sha256": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in sorted((root / "src").rglob("*.py"))},
                "source_difference": "PDF is newer than PPTX; original fitted model and road features are not present",
                "candidate_method": "Paired spatial block bootstrap; McCully block excluded; fixed bank and age; relocation inventory",
                "candidate_score_units": "ratio of geometric deposit estimates; McCully address=1"}
    (output / "run_metadata.json").write_text(json.dumps(metadata, indent=2, allow_nan=False) + "\n")
    write_report(output, trends, predictions, neighbors, rankings, metrics, summary)
    print(f"Completed. Open {output / 'report.html'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Repository containing source data and outputs (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    from .need import YEAR

    fetch = commands.add_parser("download", help="Download/cache public RQ4/RQ5 and access-dashboard sources")
    fetch.add_argument("--acs-year", type=int, default=YEAR)
    fetch.add_argument("--refresh", action="store_true", help="Explicitly replace cached source versions")
    research = commands.add_parser("run", help="Run RQ4 access equity and RQ5 marginal reach offline")
    research.add_argument("--modes", default="drive,walk,bus")
    research.add_argument("--drive-minutes", type=float, default=10.0)
    research.add_argument("--walk-minutes", type=float, default=15.0)
    research.add_argument("--bus-minutes", type=float, default=30.0)
    research.add_argument("--service-date", default="2026-11-24", help="Pinned GTFS scenario date, not the execution date")
    research.add_argument("--departure-time", default="10:00:00", help="Local Pacific/Honolulu departure time")
    research.add_argument("--max-journey-minutes", type=float, default=90.0)
    research.add_argument("--max-walk-minutes", type=float, default=20.0)
    research.add_argument("--max-snap-km", type=float, default=0.5)
    research.add_argument("--bootstrap", type=int, default=500)
    research.add_argument("--seed", type=int, default=42)
    research.add_argument("--cell-km", type=float, default=5.0)
    research.add_argument("--rebuild-travel", action="store_true")
    research.add_argument("--deposit-scores", type=Path, help="Optional independently validated site_id/relative_score CSV")
    analysis = commands.add_parser("deposits", help="Exploratory H2/H3 deposit baseline (separate from RQ4/RQ5)")
    analysis.add_argument("--bootstrap", type=int, default=200)
    analysis.add_argument("--seed", type=int, default=42)
    analysis.add_argument("--folds", type=int, default=5)
    analysis.add_argument("--cell-km", type=float, default=5.0)
    analysis.add_argument("--radius-km", type=float, default=4.0)
    analysis.add_argument("--bank-radius-km", type=float, default=2.0)
    analysis.add_argument("--candidate-age", type=float, default=10.0)
    analysis.add_argument("--alpha", type=float, default=10.0)
    from .access_dashboard import add_access_arguments

    dashboard = commands.add_parser("access", help="Build Oʻahu block-level M1–M7 tables from local sources")
    add_access_arguments(dashboard)
    export = commands.add_parser("export-dashboard", help="Package the static Oʻahu access map from cached data")
    whatif = commands.add_parser("whatif", help="Export Oʻahu what-if routes, estimates and territories")
    whatif.add_argument("--rebuild-routes", action="store_true", help="Recompute the local scenario route cache")
    basemap = commands.add_parser("basemap", help="Write the dashboard's place names and major roads from archived OSM")
    huff = commands.add_parser("huff", help="Model branch pull (Huff) from the what-if travel times and write outputs/huff")
    best = commands.add_parser("best-sites", help="Rank new-branch sites and profile CPB branches for the dashboard (after whatif)")
    validate = commands.add_parser("validate-routes",
                                   help="Compare a sample of travel times with the free public OSRM server (cached)")
    validate.add_argument("--sample", type=int, default=240, help="Population-weighted blocks to check")
    validate.add_argument("--unknown", type=int, default=60, help="Blocks with unknown routes to check")
    validate.add_argument("--seed", type=int, default=2026)
    validate.add_argument("--offline", action="store_true", help="Use cached responses only; send no requests")
    args = parser.parse_args()
    if args.command == "download":
        download_sources(args.repo.resolve(), refresh=args.refresh)
        from .need import ACCESS_TABLES, LEGACY_YEAR, TABLES, download_rq45_demographics
        from .cpb_locations import download_cpb_locations
        from .dashboard_sources import download_dashboard_geography
        from .credit_unions import download_credit_unions
        from .routing import download_routing_sources
        from .boundaries import download_boundaries, download_display_boundaries
        if args.acs_year != LEGACY_YEAR:
            download_rq45_demographics(args.repo, args.refresh, year=LEGACY_YEAR, tables=TABLES)
        download_rq45_demographics(args.repo, args.refresh, year=args.acs_year, tables=ACCESS_TABLES)
        download_credit_unions(args.repo, args.refresh)
        download_routing_sources(args.repo, args.refresh)
        download_boundaries(args.repo, args.refresh)
        download_display_boundaries(args.repo, args.refresh)
        download_dashboard_geography(args.repo.resolve(), args.refresh)
        download_cpb_locations(args.repo.resolve(), args.refresh)
    elif args.command == "run":
        from .rq45 import run_rq45
        run_rq45(args)
    elif args.command == "access":
        from .access_dashboard import run_access

        try:
            run_access(args)
        except (FileNotFoundError, ValueError) as error:
            dashboard.exit(1, f"{error}\n")
    elif args.command == "export-dashboard":
        from .dashboard_export import export_dashboard

        try:
            export_dashboard(args.repo)
        except (FileNotFoundError, ValueError) as error:
            export.exit(1, f"{error}\n")
    elif args.command == "basemap":
        from .dashboard_basemap import build_basemap

        try:
            build_basemap(args.repo)
        except (FileNotFoundError, ValueError) as error:
            basemap.exit(1, f"{error}\n")
    elif args.command == "huff":
        from .huff import plot_huff, run_huff

        try:
            run_huff(args.repo)
            plot_huff(args.repo)
        except (FileNotFoundError, ValueError) as error:
            huff.exit(1, f"{error}\n")
    elif args.command == "best-sites":
        from .site_ranking import export_site_ranking

        try:
            ranked, branches, jobs = export_site_ranking(args.repo)
        except (FileNotFoundError, ValueError) as error:
            best.exit(1, f"{error}\n")
        print(json.dumps(ranked, indent=1, ensure_ascii=False))
        print(branches.to_string(index=False))
        print(json.dumps(jobs, indent=1))
    elif args.command == "validate-routes":
        from .route_validation import validate_routes

        try:
            summary, sent = validate_routes(args.repo, args.sample, args.unknown, args.seed, args.offline)
        except (FileNotFoundError, ValueError, RuntimeError) as error:
            validate.exit(1, f"{error}\n")
        print(f"Sent {sent} OSRM requests. Wrote outputs/route_validation.")
        print(json.dumps(summary["comparison"], indent=1))
    elif args.command == "whatif":
        from .whatif import export_whatif

        try:
            export_whatif(args.repo, rebuild=args.rebuild_routes)
        except (FileNotFoundError, ValueError) as error:
            whatif.exit(1, f"{error}\n")
    else:
        run_deposits(args)
