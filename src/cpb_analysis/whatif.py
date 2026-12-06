"""Publish independent branch scenarios and nearest-branch territories for the dashboard."""
from __future__ import annotations

import json
import shutil
from math import atan, degrees, sinh, radians
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from shapely import transform, union_all
from shapely.geometry import Point, shape
from shapely.ops import nearest_points
from shapely.strtree import STRtree

from .dashboard_demographics import Group
from .dashboard_export import (
    DATA_LIMIT, _blocks_data, _collection, _feature, _map_geometry, _write,
    dashboard_initial_bytes, load_block_polygons,
)
from .dashboard_metrics import group_access
from .rq45 import digest
from .whatif_metrics import coverage_changes, scenario_results
from .whatif_routes import (
    CACHE, CACHE_META, DEDUP_KM, MCCULLY, MODES, NETWORKS, OVER_HORIZON, RESOLUTION,
    UNKNOWN, build_routes, read_inputs,
)

PALETTE = ("#9bd5c4", "#f6b998", "#adbddd", "#e9bad5", "#c4de99", "#f7dd86", "#dfc9aa", "#c3c5cb")
SITE_LABELS = {"bank": "Existing bank site", "cpb_branch": "Existing bank site",
               "credit_union": "Existing credit union site", "cpb_atm": "CPB ATM site"}
FORMAT_VERSION = 1
IMPACT_GROUPS = ("lmi_residents", "reliant_income", "reliant_age")
SOURCE_FILES = ("blocks.csv", "tract_metrics.csv", "representation.csv", "access_curves.csv",
                "locations.csv", "run_metadata.json")


def source_hashes(source):
    return {name: digest(source / name) for name in SOURCE_FILES}


def extend_blocks(data, routes):
    if list(data["rows"]) != routes["block_ids"].tolist():
        raise ValueError("Scenario route file and blocks.json have different block order")
    tops = np.stack([routes[f"top_{mode}_{network}"] for mode in MODES for network in NETWORKS], axis=1)
    nearest = np.column_stack([routes[f"nearest_{mode}_{network}"] for mode in MODES for network in NETWORKS])
    data.update(branch_ids=routes["branch_ids"].tolist(), whatif_version=FORMAT_VERSION)
    for i, row in enumerate(data["rows"].values()):
        row.extend((tops[i].tolist(), nearest[i].tolist()))
    return data


def restore_whatif_blocks(root, data):
    """Retain matching scenario data if the core dashboard is exported again."""
    index_path = root / "dashboard/data/whatif/index.json"
    source = root / "outputs/access_dashboard"
    if not index_path.is_file() or not (source / CACHE).is_file():
        return data
    index = json.loads(index_path.read_text())
    if index.get("sources") != source_hashes(source) or index.get("routes_sha256") != digest(source / CACHE):
        print("Scenario sources changed. Rerun whatif to publish updated scenarios.", flush=True)
        return data
    with np.load(source / CACHE, allow_pickle=False) as routes:
        return extend_blocks(data, routes)


def _group_estimates(source, summary, blocks, metadata):
    tracts = pd.read_csv(source / "tract_metrics.csv", dtype={"geoid": str}, low_memory=False)
    tracts = tracts.drop_duplicates("geoid").set_index("geoid").sort_index()
    if tracts.ffiec_income_level.isna().all():
        raise ValueError("Run the full access build with FFIEC to export LMI what-if results.")
    membership = tracts.lmi.eq(True).to_numpy()
    fractions = blocks.population_2020 / blocks.groupby("geoid").population_2020.transform("sum")
    block_tract = tracts.index.get_indexer(blocks.geoid)
    primary = pd.DataFrame(summary["representation"])
    eligible = primary.loc[primary.network.eq("cpb") & primary.display_status.eq("show")].groupby("group")["mode"].nunique()
    # The ground truth estimates are packed once per tract. Each block
    # reconstructs its count and MOE using the exact Milestone 1 allocation.
    keys = sorted(set(eligible[eligible.eq(len(MODES))].index) | set(IMPACT_GROUPS))
    definitions = {**summary["groups"], "population": {"label": "All residents", "unit": "people"},
                   "households": {"label": "All households", "unit": "households"},
                   "reliant_age": {"label": "Teller-reliant households (age)", "unit": "households"}}
    params = metadata["parameters"]
    groups = {}
    for key in ["population", "households", *keys]:
        if key == "lmi_residents":
            pairs = np.where(membership[:, None], tracts[["population", "population_moe"]].to_numpy(), 0)
        else:
            pairs = tracts[[key, f"{key}_moe"]].to_numpy()
        groups[key] = {"label": definitions[key]["label"], "unit": definitions[key]["unit"], "estimates": pairs.tolist()}
    status_column = summary["curve_columns"].index("display_status")
    group_column = summary["curve_columns"].index("group")
    time_column = summary["curve_columns"].index("minutes")
    for key in keys:
        statuses = {}
        for mode in MODES:
            if key == "reliant_age":
                _, curve = group_access(
                    blocks, tracts, {}, [Group(key, definitions[key]["label"], "FDIC survey / ACS", "households")],
                    blocks[f"{mode}_cpb_minutes"].to_numpy(), summary["minutes"], summary["standards"][mode],
                    params["relative_error_limit"], params["moe_z"],
                )
                statuses[mode] = {str(int(row.minutes)): row.display_status if isinstance(row.display_status, str) else None
                                  for row in curve.itertuples()}
            else:
                statuses[mode] = {str(int(row[time_column])): row[status_column] for row in summary["curves"][f"{mode}/cpb"]
                                  if row[group_column] == key}
        groups[key]["status"] = statuses
    return {"tract_ids": tracts.index.tolist(), "block_tract": block_tract.tolist(),
            "fractions": fractions.tolist(), "groups": groups, "lmi_membership": membership.tolist(),
            "moe_z": params["moe_z"], "relative_error_limit": params["relative_error_limit"]}


def _adjacent_colors(areas):
    ids = list(areas)
    geometries = list(areas.values())
    neighbors = {id_: set() for id_ in ids}
    if geometries:
        tree = STRtree(geometries)
        for i, geometry in enumerate(geometries):
            for j in tree.query(geometry, predicate="intersects"):
                if i != j:
                    neighbors[ids[i]].add(ids[j])
    assigned = {}
    pending = set(ids)
    while pending:
        def priority(id_):
            return len({assigned[n] for n in neighbors[id_] if n in assigned}), len(neighbors[id_]), -id_

        id_ = max(pending, key=priority)
        used = {assigned[n] for n in neighbors[id_] if n in assigned}
        color = next((i for i in range(len(PALETTE)) if i not in used), None)
        if color is None:
            raise ValueError("Territory adjacency exceeds the current qualitative palette")
        assigned[id_] = color
        pending.remove(id_)
    return assigned


def _territory_label(area):
    def mercator(coordinates):
        return np.column_stack((coordinates[:, 0], np.degrees(np.arcsinh(np.tan(np.radians(coordinates[:, 1]))))))

    projected = transform(area, mercator)
    footprint = max(projected.geoms, key=lambda part: part.area) if projected.geom_type == "MultiPolygon" else projected
    left, bottom, right, top = footprint.bounds
    anchor, _ = nearest_points(footprint, Point((left + right) / 2, (bottom + top) / 2))
    point = Point(anchor.x, degrees(atan(sinh(radians(anchor.y)))))
    # Measure the connected footprint's usable extent around its on-territory anchor.
    return point, {"label_width": 2 * min(anchor.x - left, right - anchor.x),
                   "label_height": 2 * min(anchor.y - bottom, top - anchor.y),
                   "label_area": footprint.area}


def _territories(root, blocks, routes, bank_features, land):
    polygons = load_block_polygons(root, set(blocks.block_geoid))
    footprints = [polygons[geoid].intersection(land) for geoid in blocks.block_geoid]
    shell = []
    for i, polygon in enumerate(footprints):
        geometry = _map_geometry(polygon)
        if geometry is not None:
            shell.append(_feature(geometry, {"kind": "block", **{mode: int(routes[f"top_{mode}_cpb"][i, 0])
                                                                   for mode in MODES}}))
    for mode in MODES:
        nearest = routes[f"nearest_{mode}_cpb"]
        areas = {}
        for j in sorted(set(nearest) - {-1}):
            merged = union_all([footprints[i] for i in np.flatnonzero(nearest == j)])
            geometry = _map_geometry(merged)
            if geometry is not None:
                areas[int(j)] = geometry
        for j, color in _adjacent_colors(areas).items():
            branch = str(routes["branch_ids"][j])
            props = bank_features[branch]["properties"]
            attrs = {"mode": mode, "branch": branch, "branch_index": j, "name": props["name"], "color": PALETTE[color]}
            shell.append(_feature(areas[j], {"kind": "area", **attrs}))
            label, footprint = _territory_label(areas[j])
            shell.append(_feature(label, {"kind": "label", **attrs, **footprint}))
    return _collection(shell)


def _fixture_scenarios(index, routes, groups, standards):
    # Stable, named fixtures cover a coastal existing site, another financial
    # site, one exploratory center, Mōʻiliʻili, and another CPB closure.
    additions, removals = index["additions"], index["removals"]
    coast = next((item for item in additions if item["id"] == "add-243429"), None)
    existing = [item for item in additions if item["type"] == "existing_site" and item != coast]
    inland = next(item for item in additions if item["type"] == "exploratory")
    mccully = next(item for item in removals if item["branch"] == MCCULLY)
    examples = [(coast or existing[0], "add"), (existing[1], "add"), (inland, "add"),
                (mccully, "remove"), (next(item for item in removals if item != mccully), "remove")]
    candidate_ids = routes["candidate_ids"].tolist()
    branch_ids = routes["branch_ids"].tolist()
    block_tract, fractions = np.asarray(groups["block_tract"]), np.asarray(groups["fractions"])
    results = []
    for candidate, action in examples:
        remove_index = branch_ids.index(candidate["branch"]) if action == "remove" else None
        modes = {}
        for mode, standard in standards.items():
            choice = (routes[f"branches_{mode}"][:, remove_index] if remove_index is not None
                      else routes[f"candidates_{mode}"][:, candidate_ids.index(candidate["id"])])
            masks = coverage_changes(routes[f"top_{mode}_cpb"], routes[f"top_{mode}_any"],
                                     choice, standard, remove_index=remove_index,
                                     cpb_ids=routes[f"nearest_{mode}_cpb"], any_ids=routes[f"nearest_{mode}_any"])
            modes[mode] = scenario_results(groups, block_tract, fractions, masks, mode, int(standard))
        results.append({"id": candidate["id"], "action": action, "result": modes})
    nearest = routes["nearest_drive_cpb"]
    samples = [int(np.flatnonzero(nearest == branch)[0]) for branch in sorted(set(nearest) - {-1})[:3]]
    block_checks = []
    for i in samples:
        options, territory = {}, {}
        for mode in MODES:
            branch = routes[f"nearest_{mode}_cpb"][i]
            territory[mode] = branch_ids[branch] if branch >= 0 else None
            options[mode] = {}
            for network in NETWORKS:
                values = routes[f"branches_{mode}"][i]
                if network == "cpb":
                    values = values[routes["cpb"]]
                options[mode][network] = {str(minute): None if np.all(values == UNKNOWN) else
                                          min(3, int((values <= minute * RESOLUTION).sum()))
                                          for minute in (5, 15, 30)}
        block_checks.append({"id": str(routes["block_ids"][i]), "options": options, "territory": territory})
    return {"scenarios": results, "standards": standards, "blocks": block_checks}


def export_whatif(root, rebuild=False):
    root = Path(root).resolve()
    route_path = build_routes(root, rebuild)
    source, metadata, blocks, candidates, branches, merged, site_count, center_count = read_inputs(root)
    dashboard = root / "dashboard"
    data_dir = dashboard / "data"
    output = data_dir / "whatif"
    summary = json.loads((data_dir / "summary.json").read_text())
    if summary["standards"] != {mode: metadata["parameters"][f"{mode}_minutes"] for mode in MODES}:
        raise ValueError("Run export-dashboard with the current access standards before whatif.")
    bank_features = {row["id"]: row for row in json.loads((data_dir / "institutions.geojson").read_text())["features"]}
    groups = _group_estimates(source, summary, blocks, metadata)
    land = union_all([shape(feature["geometry"]) for feature in
                      json.loads((data_dir / "tracts.geojson").read_text())["features"]])
    with np.load(route_path, allow_pickle=False) as routes:
        print("Packaging scenario routes, population estimates and territory polygons…", flush=True)
        added, removed = [], []
        for row in candidates.itertuples(index=False):
            site = {"id": row.site_id, "type": row.type,
                    "coordinates": [round(row.longitude, 5), round(row.latitude, 5)],
                    "merged_sites": merged[row.site_id]}
            if row.type == "existing_site":
                attrs = bank_features[row.destination_id]["properties"]
                category = attrs["category"]
                site.update(label=SITE_LABELS[category], address=attrs["address"])
                if category == "cpb_branch":
                    site["name"] = attrs["name"]
            else:
                site.update(label=row.label, name=row.destination_name)
            added.append(site)
        for branch in branches.loc[routes["cpb"]].destination_id:
            site = bank_features[branch]
            name = "McCully Branch · Mōʻiliʻili" if branch == MCCULLY else site["properties"]["name"]
            removed.append({"id": f"remove-{branch}", "branch": branch, "name": name,
                            "address": site["properties"]["address"], "coordinates": site["geometry"]["coordinates"]})
        route_meta = json.loads((source / CACHE_META).read_text())
        index = {"version": FORMAT_VERSION, "modes": list(MODES), "resolution": RESOLUTION,
                 "unknown": UNKNOWN, "over_horizon": OVER_HORIZON, "blocks": len(blocks),
                 "scenario_limit": 3, "dedup_meters": int(1000 * DEDUP_KM), "additions": added, "removals": removed,
                 "sources": source_hashes(source), "routes_sha256": route_meta["sha256"],
                 "mccully": f"remove-{MCCULLY}"}
        fixture = _fixture_scenarios(index, routes, groups, summary["standards"])
        output.mkdir(exist_ok=True)
        # Staged outside the repository and copied into place; see export_dashboard.
        with TemporaryDirectory(prefix="cpb-whatif-") as directory:
            staging = Path(directory)
            _write(staging, "groups.json", groups)
            _write(staging, "territory.geojson", _territories(root, blocks, routes, bank_features, land))
            _write(staging, "index.json", index)
            for kind, sites, lookup in (
                ("candidates", added, routes["candidate_ids"].tolist()),
                ("branches", removed, routes["branch_ids"].tolist()),
            ):
                for site in sites:
                    j = lookup.index(site["id"] if kind == "candidates" else site["branch"])
                    vectors = np.stack([routes[f"{kind}_{mode}"][:, j] for mode in MODES])
                    (staging / f'{site["id"]}.bin').write_bytes(vectors.tobytes(order="C"))
            block_data = extend_blocks(_blocks_data(blocks), routes)
            _write(staging, "blocks.json", block_data)
            initial = dashboard_initial_bytes(data_dir) - (data_dir / "blocks.json").stat().st_size
            initial += (staging / "blocks.json").stat().st_size
            if initial >= DATA_LIMIT:
                raise ValueError(f"Initial dashboard data exceed the budget: {initial:,} bytes")
            binary_bytes = sum(file.stat().st_size for file in staging.glob("*.bin"))
            lazy_bytes = sum(file.stat().st_size for file in staging.iterdir() if file.name != "blocks.json")
            filenames = ["groups.json", "territory.geojson", *[f'{site["id"]}.bin' for site in [*added, *removed]]]
            for name in [*filenames, "index.json"]:
                target = output / name
                candidate = staging / name
                if not target.is_file() or target.read_bytes() != candidate.read_bytes():
                    shutil.copyfile(candidate, target)
            target = data_dir / "blocks.json"
            if target.read_bytes() != (staging / "blocks.json").read_bytes():
                shutil.copyfile(staging / "blocks.json", target)

    tests = dashboard / "tests"
    tests.mkdir(exist_ok=True)
    _write(tests, "whatif-fixture.json", fixture)
    mccully = next(row["result"] for row in fixture["scenarios"] if row["id"] == index["mccully"])
    audit = {"initial_data_bytes": initial, "on_demand_bytes": lazy_bytes, "binary_bytes": binary_bytes,
             "existing_sites_input": site_count, "populated_block_groups_input": center_count,
             "additions": len(added), "removals": len(removed), "mccully": mccully}
    _write(source, "whatif_summary.json", audit)
    print(f"Exported {len(added)} additions and {len(removed)} removals. "
          f"Initial data {initial:,} bytes, on-demand data {lazy_bytes:,} bytes.", flush=True)
