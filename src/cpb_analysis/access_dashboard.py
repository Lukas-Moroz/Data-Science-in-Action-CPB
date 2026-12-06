"""Offline Oʻahu access-dashboard build for metrics M1–M7."""
from __future__ import annotations

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import pandas as pd
from shapely import make_valid
from shapely.geometry import shape

from .boundaries import load_boundaries
from .cpb_locations import LOCATOR_DIR, LOCATOR_NAME, load_cpb_locations, reconcile_branches
from .credit_unions import load_credit_unions
from .dashboard_demographics import (AGE_BANDS, AGE_RATES, ALLOCATION_METHOD, FDIC_TABLE, INCOME_BANDS,
                                     INCOME_RATES, allocate_blocks, load_access_demographics)
from .dashboard_metrics import (DESERT_MILES, MOE_Z, RELATIVE_ERROR_LIMIT, banking_deserts, group_access,
                                need_agreement, reliability_flag, tract_access)
from .dashboard_routes import route_dashboard
from .route_checks import _shorten, check_nearest
from .routing import KM_PER_MILE
from .dashboard_sources import (COUNTY, DELINEATION_URL, FFIEC_DIR, GEO_DIR, METRO, PRINCIPAL_PLACE,
                                load_block_points, load_military_areas, load_principal_city, manifest_entry,
                                point_membership)
from .data import load_public_data
from .ffiec import load_lmi
from .need import YEAR, _digest, demographics_dir
from .rq45 import write_json

CPB_CERT = "17308"
SERVICE_TYPES = (11, 12, 13)
LEGACY_BASELINE = Path("outputs/rq45/rq4_tract_access.csv")
LEGACY_CPB_COVERAGE = {"drive": .776, "walk": .146, "bus": .517}
LEGACY_NHPI_DRIVE_RATIO = .83
FED_DESERT_SOURCE = "https://fedcommunities.org/data/banking-deserts-dashboard/"


def _csv_numbers(value):
    try:
        numbers = tuple(float(x) for x in value.split(","))
    except ValueError as error:
        raise ValueError(f"Expected a comma-delimited list of numbers: {value!r}") from error
    if not numbers or not np.isfinite(numbers).all():
        raise ValueError("Expected finite numbers")
    return numbers


def add_access_arguments(parser):
    parser.add_argument("--acs-year", type=int, default=YEAR)
    parser.add_argument("--modes", default="drive,walk,bus")
    parser.add_argument("--drive-minutes", type=float, default=10)
    parser.add_argument("--walk-minutes", type=float, default=15)
    parser.add_argument("--bus-minutes", type=float, default=30)
    parser.add_argument("--walk-mph", type=float, default=3)
    parser.add_argument("--walk-sensitivity-mph", type=float, default=2)
    parser.add_argument("--gate-delay-minutes", type=float, default=0)
    parser.add_argument("--gate-sensitivity-minutes", type=_csv_numbers, default=(3, 10))
    parser.add_argument("--service-date", default="2026-11-24")
    parser.add_argument("--departure-time", default="10:00:00")
    parser.add_argument("--max-journey-minutes", type=float, default=90)
    parser.add_argument("--max-walk-minutes", type=float, default=20)
    parser.add_argument("--max-snap-km", type=float, default=.5)
    parser.add_argument("--transfer-walk-minutes", type=float, default=5)
    parser.add_argument("--transfer-buffer-minutes", type=float, default=2)
    parser.add_argument("--bus-origins", choices=["block", "block-group"], default="block")
    parser.add_argument("--bus-batch-size", type=int, default=1024)
    parser.add_argument("--principal-city-file", type=Path, help="Optional TIGER place ZIP or EPSG:4326 GeoJSON")
    parser.add_argument("--principal-place-geoid", default=PRINCIPAL_PLACE)
    parser.add_argument("--urban-population-fraction", type=float, default=.5)
    for category, radius in DESERT_MILES.items():
        parser.add_argument(f"--{category}-desert-miles", type=float, default=radius)
    parser.add_argument("--fdic-income-rates", type=_csv_numbers, default=INCOME_RATES)
    parser.add_argument("--fdic-age-rates", type=_csv_numbers, default=AGE_RATES)
    parser.add_argument("--quintile-threshold", type=float, default=.8)
    parser.add_argument("--need-reliance-model", choices=["income", "age"], default="income")
    parser.add_argument("--relative-error-limit", type=float, default=RELATIVE_ERROR_LIMIT)
    parser.add_argument("--moe-z", type=float, default=MOE_Z)
    parser.add_argument("--curve-start-minute", type=int, default=5)
    parser.add_argument("--curve-end-minute", type=int, default=60)
    parser.add_argument("--curve-step-minutes", type=int, default=1)
    parser.add_argument("--fdic-reconciliation-km", type=float, default=.5)
    parser.add_argument("--provisional", action="store_true",
                        help="Write available results when the FFIEC file is absent, with LMI-dependent cells blank")


def _validate_parameters(args):
    args.modes = tuple(mode.strip() for mode in args.modes.split(","))
    if len(set(args.modes)) != len(args.modes) or not set(args.modes) <= {"drive", "walk", "bus"}:
        raise ValueError("--modes must contain unique drive, walk or bus values")
    limits = [args.drive_minutes, args.walk_minutes, args.bus_minutes, args.curve_end_minute]
    positive = [*limits, args.walk_mph, args.walk_sensitivity_mph, args.max_snap_km,
                args.max_walk_minutes, args.max_journey_minutes, args.moe_z, args.bus_batch_size,
                args.curve_start_minute, args.curve_step_minutes, args.fdic_reconciliation_km,
                *[getattr(args, f"{category}_desert_miles") for category in DESERT_MILES]]
    delays = [args.gate_delay_minutes, *args.gate_sensitivity_minutes, args.transfer_walk_minutes,
              args.transfer_buffer_minutes, args.relative_error_limit]
    if not np.isfinite(positive).all() or min(positive) <= 0 or not np.isfinite(delays).all() or min(delays) < 0:
        raise ValueError("Access sizes and speeds must be finite and positive and delays nonnegative")
    if max(limits) > args.max_journey_minutes or args.curve_start_minute > args.curve_end_minute:
        raise ValueError("Access and curve thresholds must be ordered and within the routing horizon")
    if not 0 < args.quintile_threshold < 1 or not 0 < args.urban_population_fraction < 1:
        raise ValueError("Quintile and urban population fractions must be between zero and one")


def _tracts_with_lmi(tracts, lmi):
    if lmi is None:
        tracts = tracts.assign(ffiec_income_level=pd.NA, lmi=pd.Series(pd.NA, index=tracts.index, dtype="boolean"))
    else:
        tracts = tracts.join(lmi, validate="one_to_one")
        missing_ids = tracts.index[tracts.population.gt(0) & ~tracts.index.isin(lmi.index)]
        if len(missing_ids):
            raise ValueError(f"FFIEC file lacks populated Honolulu County tracts: {', '.join(missing_ids)}")
    tracts["lmi_residents"] = tracts.population.where(tracts.lmi, 0).where(tracts.lmi.notna() | tracts.population.eq(0))
    tracts["lmi_residents_moe"] = tracts.population_moe.where(tracts.lmi, 0).where(
        tracts.lmi.notna() | tracts.population.eq(0))
    return tracts


def _destinations(root, tolerance_km):
    fdic, _ = load_public_data(root)
    banks = fdic.loc[fdic.county_fips.eq(COUNTY) & fdic.service_type.isin(SERVICE_TYPES)].copy()
    banks["institution_type"] = "bank"
    banks["source"] = "FDIC Summary of Deposits"
    locations = load_cpb_locations(root)
    reconciliation = reconcile_branches(locations, banks.loc[banks.bank_id.eq(CPB_CERT)], tolerance_km)
    unions, audit = load_credit_unions(root)
    unions = unions.loc[unions.county_fips.eq(COUNTY)].copy()
    address_fields = ["PhysicalAddressLine1", "PhysicalAddressLine2", "PhysicalAddressCity", "PhysicalAddressStateCode",
                      "PhysicalAddressPostalCode"]
    addresses = audit.set_index("SiteId")[address_fields].fillna("").apply(
        lambda row: ", ".join(value for value in row if value), axis=1)
    unions["address"] = unions.branch_id.str.removeprefix("ncua_").map(addresses)
    unions["source"] = "NCUA member-service offices"
    unmapped_cu = int((audit.county_fips.eq(COUNTY) & ~audit.included_in_network).sum())
    branches = pd.concat([banks, unions], ignore_index=True)
    branches["destination_id"] = branches.branch_id
    branches["destination_name"] = branches.branch_name
    atms = locations.loc[locations.atm].copy()
    atms["destination_id"] = "cpb_atm_" + atms.SiteId
    atms["destination_name"] = atms.location_name
    atms["bank_id"] = CPB_CERT
    atms["institution_type"] = "atm"
    atms["address"] = atms.address + ", " + atms.city + ", HI " + atms.zip
    atms["source"] = "Central Pacific Bank locator"
    for coordinate in ("latitude", "longitude"):
        branches[f"map_{coordinate}"] = branches[coordinate]
        atms[f"map_{coordinate}"] = atms[f"locator_{coordinate}"]
    cols = ["destination_id", "destination_name", "bank_id", "institution_type", "latitude", "longitude",
            "address", "source", "map_latitude", "map_longitude"]
    destinations = pd.concat([branches[cols], atms[cols]], ignore_index=True)
    if not np.isfinite(destinations[["latitude", "longitude"]]).all().all():
        raise ValueError("Branch source contains missing locations. Review the FDIC and NCUA source records.")
    networks = {
        "cpb": (destinations.bank_id.eq(CPB_CERT) & destinations.institution_type.eq("bank")).to_numpy(),
        "any": destinations.institution_type.ne("atm").to_numpy(),
        "cpb_atm": destinations.institution_type.eq("atm").to_numpy(),
    }
    return destinations, networks, locations, reconciliation, unmapped_cu


def _historical_baseline(root):
    path = root / LEGACY_BASELINE
    if not path.exists():
        raise FileNotFoundError(f"Missing reference for the base-road audit. Place the archived RQ4 tract access CSV at {path}.")
    data = pd.read_csv(path, dtype={"geoid": str})
    audit = data.loc[data["mode"].eq("drive") & data.network.eq("cpb") & np.isposinf(data.nearest_travel_minutes),
                     ["geoid", "latitude", "longitude", "population", "nearest_travel_minutes"]].copy()
    return audit.reset_index(drop=True).rename(columns={"population": "historical_population",
                                                       "nearest_travel_minutes": "old_nearest_travel_minutes"})


def _tract_flags(tracts, limit, z):
    pairs = [(name[:-4], name) for name in tracts if name.endswith("_moe") and name[:-4] in tracts]
    flags = {f"{name}_high_relative_error": reliability_flag(tracts[name], tracts[moe], limit, z)
             for name, moe in pairs}
    for key, columns in {
        "poverty_rate": ("poverty", "poverty_denominator"),
        "disability_rate": ("disability", "disability_denominator"),
        "nhpi_combination_share": ("nhpi_alone_or_combination", "population"),
        "reliance_income_rate": ("reliant_income", "households"),
        "reliance_age_rate": ("reliant_age", "households"),
    }.items():
        flags[f"{key}_high_relative_error"] = flags[f"{columns[0]}_high_relative_error"] | flags[
            f"{columns[1]}_high_relative_error"]
    return tracts.join(pd.DataFrame(flags, index=tracts.index))


def _allocated_blocks(points, tracts, groups, extra, military):
    columns = ["population", "households", "reliant_income", "reliant_age"] + [
        group.key for group in groups if group.geography == "tract" and group.key != "all_residents"]
    tracts_with_no_populated_blocks = tracts.index.difference(points.geoid)
    if tracts.loc[tracts_with_no_populated_blocks, columns].gt(0).any().any():
        raise ValueError("Positive ACS counts in a tract with no populated 2020 blocks need a new origin source")
    with_moe = [name for col in columns for name in (col, f"{col}_moe")]
    blocks = allocate_blocks(points, tracts, with_moe)
    bg = extra.get("block_group")
    if bg is not None:
        blocks = allocate_blocks(blocks, bg, list(bg.columns), geography="block_group_geoid")
    blocks["restricted_area"] = point_membership(blocks, military)
    blocks["lmi"] = blocks.geoid.map(tracts.lmi)
    return blocks


def _sensitivity_rows(blocks, routes, thresholds, args):
    rows = []
    population = blocks.population.to_numpy()
    for (mode, delay, speed), networks in routes.items():
        if mode not in args.modes:
            continue
        for key, times in networks.items():
            known = ~np.isnan(times)
            reached = known & (times <= thresholds[mode])
            total = population.sum()
            rows.append({"mode": mode, "network": key, "gate_delay_minutes": delay,
                         "walk_mph": speed, "standard_minutes": thresholds[mode],
                         "population_reached": population[reached].sum(),
                         "population_underserved": population[known & ~reached].sum(),
                         "population_route_unknown": population[~known].sum(), "population_total": total,
                         "coverage": population[reached].sum() / total,
                         "coverage_possible_max": population[reached | ~known].sum() / total,
                         "primary": delay == args.gate_delay_minutes and speed == args.walk_mph})
    return pd.DataFrame(rows)


def _metrics(blocks, tracts, extra, groups, routing, deserts, args):
    curves, ratios, tables = [], [], []
    thresholds = {mode: getattr(args, f"{mode}_minutes") for mode in args.modes}
    minutes = np.arange(args.curve_start_minute, args.curve_end_minute + 1, args.curve_step_minutes)
    census = tracts.join(deserts.drop(columns=["population", "population_moe"]))
    need, cutoffs = need_agreement(tracts, args.quintile_threshold, args.need_reliance_model)
    census = _tract_flags(census.join(need), args.relative_error_limit, args.moe_z)
    for mode, threshold in thresholds.items():
        networks = routing[(mode, args.gate_delay_minutes, args.walk_mph)]
        for key, times in networks.items():
            blocks[f"{mode}_{key}_minutes"] = times
            blocks[f"{mode}_{key}_access_status"] = np.select(
                [np.isnan(times), times <= threshold], ["unknown", "reached"], default="underserved")
            if key == "cpb_atm":
                continue
            identifiers = {"mode": mode, "network": key, "standard_minutes": threshold}
            aggregates = tract_access(blocks, tracts, times, threshold, args.relative_error_limit, args.moe_z)
            tables.append(census.join(aggregates).assign(**identifiers).reset_index())
            representation, curve = group_access(blocks, tracts, extra, groups, times, minutes, threshold,
                                                 args.relative_error_limit, args.moe_z)
            ratios.append(representation.assign(**identifiers))
            curves.append(curve.assign(**identifiers))
    return (pd.concat(tables, ignore_index=True), pd.concat(ratios, ignore_index=True),
            pd.concat(curves, ignore_index=True), cutoffs, _sensitivity_rows(blocks, routing, thresholds, args))


def _cross_check_routes(routing, branch_times, args):
    """Apply route_checks to each gate-delay run and the CPB branch matrix, in place; return what changed."""
    walk_kph = args.walk_mph * KM_PER_MILE
    report = {}
    for delay in dict.fromkeys((args.gate_delay_minutes, *args.gate_sensitivity_minutes)):
        keys = {mode: (mode, delay, args.walk_mph) for mode in ("drive", "walk", "bus") if (mode, delay, args.walk_mph) in routing}
        raw = {mode: routing[key] for mode, key in keys.items()}
        checked, counts = check_nearest(raw, walk_kph=walk_kph, horizon_minutes=args.max_journey_minutes)
        for mode, key in keys.items():
            routing[key] = checked[mode]
        report[f"gate_{delay:g}"] = counts
        if delay != args.gate_delay_minutes:
            continue
        # The branch matrix gets the same rules, so its row minimum still equals the checked nearest time.
        if "drive" in branch_times and "walk" in branch_times:
            branch_times["drive"] = _shorten(branch_times["drive"], branch_times["walk"])
            if "bus" in branch_times:
                branch_times["bus"] = _shorten(branch_times["bus"], branch_times["walk"])
        for mode in branch_times:
            if mode in checked:
                unknown = np.isnan(checked[mode]["cpb"]) & ~np.isnan(raw[mode]["cpb"])
                branch_times[mode][unknown] = np.nan
    return {"rules": ("Drive and bus-or-walk times are at most the walk time; a block with no drive route to any branch "
                      "of a network, or no walk route although its drive could be walked within the journey horizon, "
                      "gets an unknown time for that network."), "changed_blocks": report}


def run_access(args):
    start = perf_counter()
    root = args.repo.resolve()
    _validate_parameters(args)
    ffiec_error = None
    try:
        lmi = load_lmi(root)
    except FileNotFoundError as error:
        if not args.provisional:
            raise
        ffiec_error, lmi = str(error), None
    tracts, groups, extra, availability = load_access_demographics(
        root, args.acs_year, args.fdic_income_rates, args.fdic_age_rates)
    tracts = _tracts_with_lmi(tracts, lmi)
    military = load_military_areas(root)
    block_points = load_block_points(root)
    blocks = _allocated_blocks(block_points, tracts, groups, extra, military)
    city_path, city = load_principal_city(root, args.principal_city_file, args.principal_place_geoid)
    tract_shapes = {item["id"]: make_valid(shape(item["geometry"])) for item in load_boundaries(root, COUNTY)["features"]}
    if not set(tracts.index).issubset(tract_shapes):
        raise ValueError("TIGER tract boundaries do not cover all Honolulu County ACS IDs")
    destinations, networks, locations, reconciliation, unmapped_cu = _destinations(root, args.fdic_reconciliation_km)
    destinations["restricted_area"] = point_membership(destinations, military)
    history = _historical_baseline(root)
    print(f"Loaded {len(blocks):,} populated 2020 blocks, {networks['any'].sum()} mapped branches "
          f"and {networks['cpb_atm'].sum()} CPB locator ATM entries.", flush=True)
    routing, branch_times, base_audit, routing_metadata = route_dashboard(root, blocks, destinations, networks, military, history, args)
    routing_metadata["cross_checks"] = _cross_check_routes(routing, branch_times, args)
    if "drive" in args.modes:
        for delay in dict.fromkeys((args.gate_delay_minutes, *args.gate_sensitivity_minutes)):
            block_minutes = routing[("drive", delay, args.walk_mph)]["cpb"]
            mins = pd.Series(block_minutes).groupby(blocks.geoid).min()
            base_audit[f"minimum_populated_block_minutes_gate_{delay:g}"] = base_audit.geoid.map(mins)
    deserts = banking_deserts(blocks, tracts, destinations.loc[networks["any"]], tract_shapes, city,
                              args.urban_population_fraction, {key: getattr(args, f"{key}_desert_miles") for key in DESERT_MILES})
    tract_metrics, representation, curves, quintiles, sensitivity = _metrics(
        blocks, tracts, extra, groups, routing, deserts, args)
    coverage = sensitivity.loc[sensitivity.primary & sensitivity.network.eq("cpb")]
    nhpi = representation.loc[representation.network.eq("cpb") & representation["mode"].eq("drive")
                              & representation.group.eq("nhpi_alone"), "representation_ratio"]
    metadata = {
        "status": "provisional_missing_ffiec" if ffiec_error else "complete",
        "missing_ffiec": ffiec_error,
        "scope": {"county_fips": COUNTY, "name": "Oʻahu", "msa": METRO},
        "parameters": {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()
                       if key not in {"repo", "command"}},
        "assumptions": {
            "allocation": ALLOCATION_METHOD,
            "resident_total": "B01003 5-year tract estimates allocated using 2020 P1; both vintages are retained",
            "block_group_bus": "Optional. Nearest populated block to population-weighted center within each block group and restricted-area cohort",
            "m1": "Urban threshold uses the share of 2020 residents whose block point lies in the principal city; all Honolulu County is metropolitan",
            "m4": "Apply FDIC rates for banked households to all ACS households as a planning estimate. Income and age models are separate.",
            "m5_and_m6": ("Household denominator for limited English; all residents for other groups. Count MOEs use tract root-sum-of-squares "
                           "with shared within-tract block weights. M5 uses a delta method with shared numerator and denominator "
                           "estimates, assuming unavailable between-table and between-tract covariances are zero."),
            "lmi_representation": ("Residents of FFIEC code-1 and code-2 tracts form the LMI group. Code-0 tract residents remain "
                                   "in the island reference population and join the LMI group in the sensitivity scenario."),
            "m7": "Unweighted quantiles of populated Oʻahu tracts with observed rates; ties at the threshold are included",
            "destination_inventory": "FDIC branch coordinates and mapped NCUA member-service offices; CPB ATM Census geocodes with published locator pin fallback",
            "restricted_routing": ("Base residents drive out with no gate delay because checks happen on entry; "
                                   "people from outside cannot route through bases."),
            "routing_missingness": ("Unknown origin snaps remain blank and are excluded from the reached and underserved counts. "
                                    "Coverage uses all ACS residents, with bounds for unknown routes. Mapped destinations are conditional on valid snaps."),
            "route_horizon": "Infinity indicates no route within the journey horizon",
            "detail_fallback": "If only county counts are published, report those totals and leave access metrics blank",
            "restricted_membership": "TIGER military installation polygon coverage at endpoint and road nodes; smallest polygon in overlaps",
        },
        "fdic_teller_rates": {"source": FDIC_TABLE, "table": "2.2", "income_B19001_lines": INCOME_BANDS,
                             "age_table_lines": AGE_BANDS},
        "principal_city": {"file": str(city_path.relative_to(root) if city_path.is_relative_to(root) else city_path),
                           "sha256": _digest(city_path), "metro_delineation": DELINEATION_URL,
                           "designation": "Urban Honolulu is the principal city of MSA 46520 (OMB Bulletin 23-01)",
                           "omb_bulletin": "https://www.whitehouse.gov/wp-content/uploads/2023/07/OMB-Bulletin-23-01.pdf#page=78",
                           "any_rural_tract": False, "fed_definition": FED_DESERT_SOURCE},
        "detailed_race_availability": availability,
        "need_cutoffs": quintiles,
        "routing": routing_metadata,
        "source_manifest_sha256": {},
        "analysis_code_sha256": {name: _digest(Path(__file__).with_name(name)) for name in (
            "access_dashboard.py", "route_checks.py", "cli.py", "dashboard_demographics.py", "dashboard_metrics.py", "dashboard_routes.py",
            "dashboard_sources.py", "cpb_locations.py", "credit_unions.py", "ffiec.py", "need.py", "routing.py")},
        "historical_rq45_sha256": _digest(root / LEGACY_BASELINE),
        "cpb_locator": {"collection_date": manifest_entry(root / LOCATOR_DIR, LOCATOR_NAME)["collection_date"],
                        "branch_entries": int(locations.branch.sum()), "atm_entries": int(locations.atm.sum()),
                        "unmatched_geocodes": locations.loc[locations.geocode_status.ne("Match"), "SiteId"].tolist(),
                        "branch_reconciliation_status": reconciliation.status.value_counts().to_dict()},
        "unmapped_credit_union_offices": unmapped_cu,
        "totals": {"populated_blocks": len(blocks), "p1_population_2020": int(blocks.population_2020.sum()),
                   "acs_population": int(tracts.population.sum()), "tract_count": len(tracts),
                   "population_with_unknown_lmi": int(tracts.population.where(tracts.lmi.isna(), 0).sum()),
                   "populated_tracts_with_lmi_classification": int((tracts.lmi.notna() & tracts.population.gt(0)).sum()),
                   "banking_desert_tracts": int(deserts.banking_desert.sum()),
                   "banking_desert_population": int(deserts.desert_population.sum())},
        "baseline_comparison": {
            "cpb_coverage": {row.mode: {"previous": LEGACY_CPB_COVERAGE[row.mode], "current": row.coverage,
                                        "percentage_point_change": 100 * (row.coverage - LEGACY_CPB_COVERAGE[row.mode]),
                                        "possible_max": row.coverage_possible_max}
                             for row in coverage.itertuples(index=False)},
            "nhpi_alone_drive_ratio": {"previous": LEGACY_NHPI_DRIVE_RATIO,
                                       "current": nhpi.iloc[0] if not nhpi.empty else None},
        },
    }
    manifests = [Path("data/raw"), Path("data/raw/rq45_routing"), Path("data/raw/rq45_credit_unions"),
                 Path("data/raw/rq45_boundaries"), GEO_DIR, LOCATOR_DIR,
                 demographics_dir(root, args.acs_year).relative_to(root)]
    if lmi is not None:
        manifests.append(FFIEC_DIR)
    for directory in manifests:
        path = directory / "manifest.json"
        metadata["source_manifest_sha256"][str(path)] = _digest(root / path)
    output = root / "outputs/access_dashboard"
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = {
        "blocks": blocks, "tract_metrics": tract_metrics, "representation": representation,
        "access_curves": curves, "deserts": deserts.reset_index(), "base_roads_audit": base_audit,
        "cpb_geocode_audit": locations, "cpb_fdic_reconciliation": reconciliation,
        "locations": destinations, "sensitivity": sensitivity,
    }
    # Staged outside the repository and copied into place: see dashboard_export.export_dashboard.
    with TemporaryDirectory(prefix="cpb-access-dashboard-") as temporary:
        staging = Path(temporary)
        for name, frame in frames.items():
            frame.to_csv(staging / f"{name}.csv", index=False)
        cpb_ids = destinations.loc[networks["cpb"], "destination_id"].to_numpy(dtype=str)
        for mode in args.modes:
            nearest = routing[(mode, args.gate_delay_minutes, args.walk_mph)]["cpb"]
            per_branch = branch_times[mode]
            np.testing.assert_allclose(np.fmin.reduce(per_branch, axis=1), nearest, equal_nan=True)
        np.savez_compressed(staging / "cpb_branch_times.npz", block_ids=blocks.block_geoid.to_numpy(dtype=str),
                            branch_ids=cpb_ids, **{mode: branch_times[mode] for mode in args.modes})
        metadata["cpb_branch_times"] = {"file": "cpb_branch_times.npz",
                                        "sha256": _digest(staging / "cpb_branch_times.npz"),
                                        "modes": args.modes, "units": "minutes",
                                        "gate_delay_minutes": args.gate_delay_minutes}
        metadata["runtime_seconds"] = round(perf_counter() - start, 3)
        write_json(staging / "run_metadata.json", metadata)
        output.mkdir(exist_ok=True)
        for name in frames:
            filename = f"{name}.csv"
            shutil.copyfile(staging / filename, output / filename)
        shutil.copyfile(staging / "cpb_branch_times.npz", output / "cpb_branch_times.npz")
        shutil.copyfile(staging / "run_metadata.json", output / "run_metadata.json")
    status = "Wrote provisional results" if ffiec_error else "Completed"
    print(f"{status} in {metadata['runtime_seconds']:.1f} seconds. See {output / 'run_metadata.json'}", flush=True)
    if ffiec_error:
        print(ffiec_error, flush=True)
