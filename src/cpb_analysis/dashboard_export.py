"""Package the Oʻahu access analysis as a self-contained static map."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import defaultdict

import numpy as np
import pandas as pd
import shapefile
from shapely import intersects_xy, line_merge, make_valid, set_precision, union_all
from shapely.geometry import MultiLineString, Polygon, MultiPolygon, box, mapping, shape

from .access_dashboard import CPB_CERT
from .boundaries import CB_URL, load_display_boundaries
from .cpb_locations import OAHU_BOUNDS
from .dashboard_demographics import Group
from .dashboard_metrics import group_access, reliability_flag
from .dashboard_sources import BLOCK_NAME, GEOGRAPHY_SOURCES, GEO_DIR, _table_from_zip, checked_source, point_membership
from .rq45 import _json_safe, digest

MODES = ("drive", "walk", "bus")
NETWORKS = ("cpb", "any")
ROUTES = tuple(f"{mode}_{network}_minutes" for mode in MODES for network in NETWORKS)
NEED = {"lmi": "Low- or moderate-income tract", "branch_reliance": "Teller reliance",
        "poverty": "Poverty", "disability": "Disability", "nhpi": "Native Hawaiian or Pacific Islander alone or in combination"}
DOT_GROUPS = ("all_residents", "lmi_residents", "nhpi_alone_or_combination", "b02016_002", "age65_plus",
              "disability", "reliant_income", "hispanic_or_latino", "black_alone_or_combination", "b02015_012")
DISPLAY_NAMES = {"b02016_002": "Native Hawaiian alone", "b02015_012": "Filipino alone",
                 "lmi_residents": "Residents of low- or moderate-income tracts"}
PEOPLE_PER_DOT = 25
SEED = 42
DATA_LIMIT = 15_000_000
COORDINATE_GRID = .00001
MAP_TOLERANCE = .00022
REACH_TOLERANCE = .00065
OVER_LIMIT = 61
RATIO_COLUMNS = ("group", "minutes", "share_reached", "share_reached_possible_max", "group_reached", "group_total",
                 "group_unknown_routing", "representation_ratio", "ratio_low_90", "ratio_high_90", "display_status",
                 "lmi_unknown_as_lmi_ratio", "lmi_unknown_population")


def _write(directory, name, data):
    (directory / name).write_text(json.dumps(_json_safe(data), separators=(",", ":"), ensure_ascii=False,
                                            allow_nan=False) + "\n", encoding="utf-8")


def _feature(geometry, properties, id_=None):
    def coordinates(values):
        if isinstance(values[0], (int, float)):
            return [round(value, 5) for value in values]
        return [coordinates(item) for item in values]

    geo = mapping(geometry)
    geo["coordinates"] = coordinates(geo["coordinates"])
    feature = {"type": "Feature", "geometry": geo, "properties": properties}
    if id_ is not None:
        feature["id"] = id_
    return feature


def _collection(features):
    return {"type": "FeatureCollection", "features": features}


def _polygons(geometry):
    if isinstance(geometry, Polygon):
        return [geometry] if not geometry.is_empty else []
    if hasattr(geometry, "geoms"):
        return [polygon for component in geometry.geoms for polygon in _polygons(component)]
    return []


def _map_geometry(geometry, tolerance=MAP_TOLERANCE):
    rounded = set_precision(geometry.simplify(tolerance, preserve_topology=True), COORDINATE_GRID)
    parts = _polygons(rounded)
    return (parts[0] if len(parts) == 1 else MultiPolygon(parts)) if parts else None


def load_block_polygons(root, ids):
    raw = root / GEO_DIR
    path = checked_source(raw, BLOCK_NAME, GEOGRAPHY_SOURCES[BLOCK_NAME])
    with shapefile.Reader(shp=_table_from_zip(path, "shp"), shx=_table_from_zip(path, "shx"),
                          dbf=_table_from_zip(path, "dbf"), encoding="utf-8") as reader:
        result = {row.record.GEOID20: make_valid(shape(row.shape.__geo_interface__))
                  for row in reader.iterShapeRecords() if row.record.GEOID20 in ids}
    if result.keys() != ids or not all(_polygons(g) for g in result.values()):
        raise ValueError("TIGER block polygons do not cover the populated Oʻahu blocks")
    return result


def dot_counts(population, people_per_dot=PEOPLE_PER_DOT):
    """Use largest remainders so each block differs by <1 and totals match."""
    ideal = np.asarray(population, dtype=float) / people_per_dot
    if not np.isfinite(ideal).all() or (ideal < 0).any():
        raise ValueError("Dot weights must be known and nonnegative")
    whole = np.floor(ideal).astype(int)
    extra = int(np.floor(ideal.sum() + .5)) - whole.sum()
    whole[np.argsort(-(ideal - whole), kind="stable")[:extra]] += 1
    return whole


def sample_dots(geometry, count, rng):
    """Area-weighted random points whose published rounded values are inside."""
    if not count:
        return []
    polygons = _polygons(geometry)
    areas = np.array([polygon.area for polygon in polygons])
    chosen = rng.multinomial(count, areas / areas.sum())
    dots = []
    for polygon, amount in zip(polygons, chosen):
        west, south, east, north = polygon.bounds
        remaining = amount
        # Oversample by the rectangle/polygon area ratio for coastal slivers.
        acceptance = polygon.area / ((east - west) * (north - south))
        for _ in range(150):
            if not remaining:
                break
            candidates = rng.uniform([west, south], [east, north],
                                     size=(min(50000, max(16, int(2 * remaining / acceptance))), 2)).round(5)
            hits = candidates[intersects_xy(polygon, candidates[:, 0], candidates[:, 1])][:remaining]
            dots.extend(hits.tolist())
            remaining -= len(hits)
        if remaining:
            raise ValueError("Could not sample the rounded points inside a populated block")
    rng.shuffle(dots)
    return dots


def _group_population(blocks, key):
    if key == "all_residents":
        return blocks.population.to_numpy()
    if key == "lmi_residents":
        return blocks.population.where(blocks.lmi.eq(True), 0).to_numpy()
    return blocks[key].to_numpy()


def _dot_sets(blocks, polygons, groups, land):
    rng = np.random.default_rng(SEED)
    counts = {key: dot_counts(_group_population(blocks, key)) for key in groups}
    max_counts = np.maximum.reduce(list(counts.values()))
    result = {key: [] for key in counts}
    for i, block in enumerate(blocks.block_geoid):
        polygon = polygons[block]
        onshore = polygon.intersection(land) if max_counts[i] else polygon
        points = sample_dots(onshore if onshore.area > 0 else polygon, max_counts[i], rng)
        for key, numbers in counts.items():
            result[key].extend([*point, i] for point in points[:numbers[i]])
    return {"block_ids": blocks.block_geoid.tolist(), "groups": result}


def encode_block_times(values):
    """Ceil to half minutes to preserve reach at every integer slider tick."""
    values = np.asarray(values)
    unknown = np.isnan(values)
    binned = np.where(values > OVER_LIMIT - 1, OVER_LIMIT, np.ceil(values * 2) / 2)
    return [None if missing else float(value) for missing, value in zip(unknown, binned)], sum(
        1 << i for i, missing in enumerate(unknown) if missing)


def _blocks_data(blocks):
    data = {}
    for row in blocks[["block_geoid", "population", *ROUTES]].itertuples(index=False, name=None):
        minutes, unknown = encode_block_times(row[2:])
        data[row[0]] = [row[1], minutes, unknown]
    return {"routes": ROUTES, "over_limit": OVER_LIMIT, "rows": data}


def _estimate(value, moe, limit, z):
    flag = reliability_flag(value, moe, limit, z)
    status = "unavailable" if pd.isna(flag) else "too_few_to_measure" if flag else "show"
    return [round(float(value), 6), round(float(moe), 6), status] if status == "show" else [None, None, status]


def _share(value, moe, denominator, denom_moe, limit, z, *, retain_low_reliability=False):
    if pd.isna(denominator) or denominator <= 0:
        return [None, None, "unavailable"]
    fraction = value / denominator
    margin = np.hypot(moe, fraction * denom_moe) / denominator
    flags = reliability_flag([value, denominator, fraction], [moe, denom_moe, margin], limit, z)
    if flags.isna().any():
        return [None, None, "unavailable"]
    if flags.any():
        estimate = [round(float(fraction), 6), round(float(margin), 6)] if retain_low_reliability else [None, None]
        return [*estimate, "too_few_to_measure"]
    return _estimate(fraction, margin, limit, z)


def _tract_properties(tracts, blocks, groups, params):
    limit, z = params["relative_error_limit"], params["moe_z"]
    minima = blocks.groupby("geoid")[list(ROUTES)].min()
    result = {}
    for geoid, row in tracts.iterrows():
        pop_pair = (row.population, row.population_moe)
        households = (row.households, row.households_moe)

        def rate(key, denominator, *, retain_low_reliability=False):
            return _share(row[key], row[f"{key}_moe"], *denominator, limit, z,
                          retain_low_reliability=retain_low_reliability)

        shares = {}
        for key, group in groups.items():
            if key != "all_residents" and key in row:
                shares[key] = rate(key, households if group["unit"] == "households" else pop_pair)
        need_rates = {"branch_reliance": ("reliant_income", households),
                      "poverty": ("poverty", (row.poverty_denominator, row.poverty_denominator_moe)),
                      "disability": ("disability", (row.disability_denominator, row.disability_denominator_moe)),
                      "nhpi": ("nhpi_alone_or_combination", pop_pair)}
        values = {factor: rate(key, denominator, retain_low_reliability=True)
                  for factor, (key, denominator) in need_rates.items()}
        closest = minima.loc[geoid] if geoid in minima.index else [np.nan] * len(ROUTES)
        result[geoid] = {
            "geoid": geoid, "name": f"Census tract {int(geoid[-6:-2])}.{geoid[-2:]}",
            "population": _estimate(*pop_pair, limit, z), "lmi_status": row.ffiec_income_level,
            "banking_desert": None if pd.isna(row.banking_desert) else bool(row.banking_desert),
            "community_type": row.community_type,
            "teller_reliance": {"income": rate("reliant_income", households), "age": rate("reliant_age", households)},
            "need_flags": {key: None if pd.isna(row[f"{key}_flag"]) else bool(row[f"{key}_flag"]) for key in NEED},
            "need_estimates": values, "group_shares": shares, "nearest": encode_block_times(closest),
        }
    return result


def _bank_features(locations, tracts):
    names = {"Kapiolani": "Kapiʻolani", "Waianae": "Waiʻanae", "Mccully": "McCully",
             "Manoa": "Mānoa", "Hawaii": "Hawaiʻi", "Kaneohe": "Kāneʻohe", "Aiea": "ʻAiea",
             "Ewa": "ʻEwa", "Waikiki": "Waikīkī", "Mililani": "Mililani"}
    points = locations[["map_latitude", "map_longitude"]].rename(
        columns={"map_latitude": "latitude", "map_longitude": "longitude"})
    membership = point_membership(points, tracts)
    rows = []
    for row, tract in zip(locations.itertuples(index=False), membership):
        category = ("cpb_branch" if row.bank_id == CPB_CERT and row.institution_type == "bank"
                    else "cpb_atm" if row.institution_type == "atm" else row.institution_type)
        name = row.destination_name
        address = row.address
        for ascii_name, spelling in names.items():
            name = name.replace(ascii_name, spelling)
            if isinstance(address, str):
                address = address.replace(ascii_name, spelling)
        rows.append({"type": "Feature", "id": row.destination_id,
                     "geometry": {"type": "Point", "coordinates": [round(row.map_longitude, 5), round(row.map_latitude, 5)]},
                     "properties": {"name": name, "address": address, "source": row.source, "category": category, "tract": tract}})
    return rows


def _reach_features(path, metadata, blocks, polygons, land, cutoffs):
    spec = metadata.get("cpb_branch_times")
    if not spec or not (path / spec["file"]).is_file():
        raise FileNotFoundError("CPB branch times are missing. Run the access command before export-dashboard.")
    filename = path / spec["file"]
    if digest(filename) != spec["sha256"]:
        raise ValueError("CPB branch times do not match the access run. Rerun access.")
    clipped = [geometry.intersection(land) for geometry in (polygons[key] for key in blocks.block_geoid)]
    edge_cases, cases, by_tract = {}, [], {}
    with np.load(filename, allow_pickle=False) as matrix:
        if not np.array_equal(matrix["block_ids"], blocks.block_geoid.to_numpy()):
            raise ValueError("CPB branch times and block IDs differ")
        for mode in MODES:
            times = matrix[mode]
            selected_any = np.fmin.reduce(times, axis=1)
            by_tract[mode] = {int(cutoff): blocks.loc[selected_any <= cutoff, "geoid"].value_counts().to_dict()
                              for cutoff in cutoffs}
            for j, branch in enumerate(matrix["branch_ids"]):
                accumulation = Polygon()
                last = -np.inf
                for cutoff in cutoffs:
                    selected = np.flatnonzero((times[:, j] <= cutoff) & (times[:, j] > last))
                    if len(selected):
                        accumulation = union_all([accumulation, *[clipped[i] for i in selected]])
                    geometry = _map_geometry(accumulation, REACH_TOLERANCE)
                    case = len(cases)
                    cases.append([str(branch), mode, int(cutoff)])
                    for component in _polygons(geometry):
                        for ring in (component.exterior, *component.interiors):
                            vertices = [(round(x, 5), round(y, 5)) for x, y in ring.coords]
                            for left, right in zip(vertices, vertices[1:]):
                                edge = tuple(sorted((left, right)))
                                edge_cases[edge] = edge_cases.get(edge, 0) | (1 << case)
                    last = cutoff
    # Neighboring catchments share many exact coastline and block edges.
    # Store each edge once and retain its full branch/mode/time membership.
    grouped_edges = defaultdict(list)
    for edge, membership in edge_cases.items():
        grouped_edges[membership].append(edge)
    features, memberships = [], []
    for bits, edges in grouped_edges.items():
        membership = len(memberships)
        memberships.append([i for i in range(len(cases)) if bits & (1 << i)])
        features.append(_feature(line_merge(MultiLineString(edges)), {"membership": membership}))
    return features, cases, memberships, by_tract


def _tract_coverage(blocks, groups, minutes):
    """Sparse per-tract cumulative counts for the accessible People table."""
    result = {}
    for key in groups:
        weights = _group_population(blocks, key)
        totals = pd.Series(weights).groupby(blocks.geoid).sum()
        routes = {}
        for column in ROUTES:
            values = blocks[column].to_numpy()
            cutoff = np.ceil(np.clip(values, minutes[0], minutes[-1] + 1))
            eligible = np.isfinite(values) & (cutoff <= minutes[-1]) & (weights > 0)
            events = pd.DataFrame({"tract": blocks.geoid[eligible], "minute": cutoff[eligible].astype(int),
                                   "count": weights[eligible]})
            counts = events.groupby(["tract", "minute"])["count"].sum()
            cumulative = counts.groupby(level=0).cumsum()
            routes[column] = {tract: [[int(minute), round(float(value), 3)] for (_, minute), value in part.items()]
                              for tract, part in cumulative.groupby(level=0)}
        result[key] = {"totals": {tract: round(float(total), 3) for tract, total in totals.items()}, "routes": routes}
    return result


def _source_list(root, metadata):
    read = lambda name: json.loads((root / "data/raw" / name).read_text())
    banks = read("manifest.json")["fdic_hi_sod_2026.json"]
    cu_manifest = read("rq45_credit_unions/manifest.json")
    ncua = next(value for name, value in cu_manifest.items() if name.endswith(".zip"))
    transit = read("rq45_routing/manifest.json")
    roads = transit["oahu_highways.json.gz"]
    census = metadata["parameters"]["acs_year"]
    return {
        "acs": {"label": "U.S. Census Bureau, American Community Survey", "vintage": f"{census - 4}–{census}",
                "url": "https://www.census.gov/programs-surveys/acs"},
        "blocks": {"label": "U.S. Census Bureau, redistricting counts and TIGER/Line blocks", "vintage": "2020",
                   "url": GEOGRAPHY_SOURCES[BLOCK_NAME]},
        "coast": {"label": "U.S. Census Bureau, cartographic tract boundaries", "vintage": "2023", "url": CB_URL},
        "ffiec": {"label": "Federal Financial Institutions Examination Council Census Flat File", "vintage": "2026",
                  "url": "https://www.ffiec.gov/data/census/flat-files"},
        "fdic": {"label": "Federal Deposit Insurance Corporation Summary of Deposits",
                 "vintage": banks.get("observation_date", "June 2026"), "url": "https://www.fdic.gov/bank-financial-reports/summary-deposits"},
        "ncua": {"label": "National Credit Union Administration branch offices",
                 "vintage": ncua.get("observation_date", "June 2026"), "url": ncua["url"]},
        "cpb": {"label": "Central Pacific Bank branch and ATM locator",
                "vintage": metadata["cpb_locator"]["collection_date"], "url": "https://www.cpb.bank/locations/"},
        "osm": {"label": "© OpenStreetMap contributors", "vintage": roads["osm_snapshot_utc"][:10],
                "url": "https://www.openstreetmap.org/copyright"},
        "bus": {"label": "TheBus published schedules", "vintage": metadata["parameters"]["service_date"],
                "url": "https://www.thebus.org/transitdata/"},
        "tellers": {"label": "FDIC National Survey of Unbanked and Underbanked Households", "vintage": "2023",
                    "url": metadata["fdic_teller_rates"]["source"]},
        "deserts": {"label": "Fed Communities Banking Deserts Dashboard", "vintage": "Definition",
                    "url": metadata["principal_city"]["fed_definition"]},
    }


INITIAL_DATA = ("summary.json", "blocks.json", "dots.json", "tracts.geojson", "deserts.geojson", "institutions.geojson")


def dashboard_initial_bytes(directory):
    return sum((Path(directory) / name).stat().st_size for name in INITIAL_DATA)


def data_size(directory):
    return sum(path.stat().st_size for path in directory.rglob("*") if path.is_file())


def _summary(root, path, metadata, blocks, tracts):
    params = metadata["parameters"]
    if not set(MODES).issubset(params["modes"]):
        raise ValueError("Run access with drive, walk and bus before exporting the dashboard")
    standards = {mode: params[f"{mode}_minutes"] for mode in MODES}
    minutes = list(range(params["curve_start_minute"], params["curve_end_minute"] + 1, params["curve_step_minutes"]))
    primary = pd.read_csv(path / "representation.csv", low_memory=False)
    curves = pd.read_csv(path / "access_curves.csv", low_memory=False)
    if not set(RATIO_COLUMNS).issubset(curves):
        raise ValueError("Per-minute representation intervals are missing. Rerun access before exporting.")
    branch_group = Group("reliant_income", "Teller-reliant households (income)", "FDIC survey / ACS", "households")
    pairs = [(mode, network) for mode in MODES for network in NETWORKS]
    extra_primary, extra_curves = [], []
    for mode, network in pairs:
        rr, curve = group_access(blocks, tracts, {}, [branch_group], blocks[f"{mode}_{network}_minutes"].to_numpy(),
                                 minutes, standards[mode], params["relative_error_limit"], params["moe_z"])
        extra_primary.append(rr.assign(mode=mode, network=network))
        extra_curves.append(curve.assign(mode=mode, network=network))
    primary = pd.concat([primary, *extra_primary], ignore_index=True)
    curves = pd.concat([curves, *extra_curves], ignore_index=True)
    groups = {row.group: {"label": DISPLAY_NAMES.get(row.group, row.group_label), "unit": row.unit, "table": row.source_table}
              for row in curves.drop_duplicates("group").itertuples()}
    eligible = primary.loc[primary.display_status.eq("show")].groupby("group").size()
    dot_groups = [key for key in DOT_GROUPS if key == "all_residents" or eligible.get(key, 0) == len(pairs)]
    visible = set(eligible.index)
    return {
        "standards": standards, "minutes": minutes, "reach_minutes": list(range(5, 61, 5)), "ratio_reference": 1,
        "network_labels": {"cpb": "Central Pacific Bank", "any": "Any bank or credit union"},
        "mode_labels": {"drive": "Drive", "walk": "Walk", "bus": "Bus"},
        "standard_notes": {"drive": "Matches the deposit team's drive-time threshold.",
                           "walk": "Uses the Federal Transit Administration walking catchment as a planning reference.",
                           "bus": "Planning threshold for a scheduled bus or walk trip."},
        "groups": groups, "dot_groups": dot_groups, "people_per_dot": PEOPLE_PER_DOT,
        "dot_seed": SEED, "need_factors": NEED, "sources": _source_list(root, metadata),
        "moe_confidence": 90, "relative_error_limit": params["relative_error_limit"],
        "walk_mph": params["walk_mph"], "primary_gate_delay": params["gate_delay_minutes"],
        "curve_columns": RATIO_COLUMNS,
        "curves": {f"{mode}/{network}": frame[list(RATIO_COLUMNS)].to_numpy(object).tolist()
                   for (mode, network), frame in curves.groupby(["mode", "network"], sort=False)},
        "representation": primary[["mode", "network", *RATIO_COLUMNS]].to_dict("records"),
        "coverage": {f"{row.mode}/{row.network}": row.share_reached
                     for row in curves.loc[curves.group.eq("all_residents")].itertuples()
                     if row.minutes == standards[row.mode]},
        "gate_sensitivity": pd.read_csv(path / "sensitivity.csv").loc[lambda frame:
            frame.network.isin(NETWORKS) & frame.walk_mph.eq(params["walk_mph"]),
            ["mode", "network", "gate_delay_minutes", "coverage", "primary"]].to_dict("records"),
        "representation_assumptions": metadata["assumptions"]["lmi_representation"],
    }, visible


def export_dashboard(root):
    root = Path(root).resolve()
    source = root / "outputs/access_dashboard"
    metadata = json.loads((source / "run_metadata.json").read_text())
    blocks = pd.read_csv(source / "blocks.csv", dtype={"block_geoid": str, "geoid": str}, low_memory=False)
    tracts = pd.read_csv(source / "tract_metrics.csv", dtype={"geoid": str}, low_memory=False)
    tracts = tracts.drop_duplicates("geoid").set_index("geoid")
    locations = pd.read_csv(source / "locations.csv", dtype={"destination_id": str, "bank_id": str})
    summary, visible = _summary(root, source, metadata, blocks, tracts)
    geography = load_display_boundaries(root)
    south, west, north, east = OAHU_BOUNDS
    extent = box(west, south, east, north)
    clipped_tracts = {feature["id"]: make_valid(shape(feature["geometry"])).intersection(extent)
                      for feature in geography["features"]}
    raw_tracts = {geoid: geometry for geoid, geometry in clipped_tracts.items() if _polygons(geometry)}
    if not set(blocks.geoid).issubset(raw_tracts):
        raise ValueError("Shoreline-clipped map omits a populated tract")
    groups = {key: data for key, data in summary["groups"].items() if key in visible}
    properties = _tract_properties(tracts, blocks, groups, metadata["parameters"])
    tract_features = [_feature(_map_geometry(geometry), properties[geoid], geoid)
                      for geoid, geometry in raw_tracts.items()]
    deserts = [_feature(shape(feature["geometry"]), {"geoid": feature["id"]}, feature["id"])
               for feature in tract_features if feature["properties"]["banking_desert"]]
    polygons = load_block_polygons(root, set(blocks.block_geoid))
    land = union_all(list(raw_tracts.values()))
    reach, reach_cases, reach_memberships, reach_by_tract = _reach_features(source, metadata, blocks, polygons, land,
                                           summary["reach_minutes"])
    summary["reach_cases"] = reach_cases
    summary["reach_memberships"] = reach_memberships
    summary["reach_by_tract"] = reach_by_tract
    summary["map_precision"] = {"coordinate_grid_degrees": COORDINATE_GRID, "reach_tolerance_degrees": REACH_TOLERANCE}
    lands = [feature["geometry"] for feature in tract_features]
    west, south, east, north = union_all([shape(item) for item in lands]).bounds
    summary["bounds"] = [[round(west, 5), round(south, 5)], [round(east, 5), round(north, 5)]]
    summary["tract_count"] = len(tract_features)
    summary["desert_count"] = len(deserts)
    summary["desert_population"] = int(tracts.desert_population.sum())
    output = root / "dashboard/data"
    output.parent.mkdir(parents=True, exist_ok=True)
    from .whatif import restore_whatif_blocks

    assets = {
        "tracts.geojson": _collection(tract_features), "deserts.geojson": _collection(deserts),
        "institutions.geojson": _collection(_bank_features(locations, raw_tracts)), "reach.geojson": _collection(reach),
        "blocks.json": restore_whatif_blocks(root, _blocks_data(blocks)), "dots.json": _dot_sets(blocks, polygons, summary["dot_groups"], land),
        "summary.json": summary, "tract_coverage.json": _tract_coverage(blocks, summary["dot_groups"], summary["minutes"]),
    }
    with TemporaryDirectory(dir=output.parent, prefix=".dashboard-export-") as temporary:
        staging = Path(temporary)
        for name, asset in assets.items():
            _write(staging, name, asset)
        size = data_size(staging)
        required = dashboard_initial_bytes(staging)
        if required >= DATA_LIMIT:
            raise ValueError(f"Initial dashboard data exceed the {DATA_LIMIT:,}-byte budget: {required:,}")
        output.mkdir(exist_ok=True)
        for name in assets:
            (staging / name).replace(output / name)
    print(f"Exported dashboard data ({size:,} bytes) to {output}", flush=True)
