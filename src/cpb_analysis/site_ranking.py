"""Rank modeled sites for a new CPB branch and profile the existing branches.

Reads the published dashboard release (``dashboard/data``) so every gain here is
the number the What-if panel shows for the same site. Office jobs within a
10-minute drive use LODES 2022 workplace blocks routed on the dashboard's own
drive network. Deposits come from FDIC Summary of Deposits, June 2026; the
expected-deposit band comes from the teammate deposit model (see TEAM_MODEL).
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import shapefile

from .access_dashboard import CPB_CERT
from .dashboard_sources import (BLOCK_NAME, GEO_DIR, GEOGRAPHY_SOURCES, _table_from_zip, checked_source,
                                load_military_areas)
from .routing import KM_PER_MILE, SOURCE_NAMES, _validate_osm, build_road_graph, road_travel_matrix, \
    validate_routing_cache
from .rq45 import write_json

STANDARD = {"mode": "drive", "minutes": 10}
TICKS = 2
UNKNOWN = 255
ROWS = 5
MAX_OVERLAP = .1
OFFICE_SECTORS = ("CNS09", "CNS10", "CNS11", "CNS12", "CNS13")
LODES_NAME = "hi_wac_S000_JT00_2022.csv.gz"
BAND_LIMITS = (.5, 2.)
DEPOSITS_FILE = "branch_deposits.json"
TEAM_MODEL = {
    "repository": "https://github.com/KantaS12/cpb-branch-model",
    "commit": "08fc2a8",
    "file": "results/branch_actual_vs_predicted.csv",
    "local": "data/raw/team_deposit_model/branch_actual_vs_predicted.csv",
}


def weighted(fractions_by_tract, estimates):
    """Sum and margin the way the dashboard does: fractions within a tract add, tracts combine by RSS."""
    counts = np.array([np.nan if e[0] is None else e[0] for e in estimates], float)
    moes = np.array([np.nan if e[1] is None else e[1] for e in estimates], float)
    used = fractions_by_tract != 0
    return float(fractions_by_tract[used] @ counts[used]), float(np.sqrt(((fractions_by_tract[used] * moes[used]) ** 2).sum()))


def tract_weights(mask, block_tract, fractions, tract_count):
    return np.bincount(block_tract[mask], weights=fractions[mask], minlength=tract_count)


def gained_blocks(before, site, limit):
    """Blocks a new site brings within reach: known and beyond before, within the limit after."""
    return (before != UNKNOWN) & (before > limit) & (site <= limit)


def choose_rows(order, masks, weights, rows=ROWS, max_overlap=MAX_OVERLAP):
    """Walk sites best first; skip one when most of its gain is already reached by a site kept above it."""
    kept, covered = [], np.zeros_like(next(iter(masks.values())))
    for site in order:
        total = weights[masks[site]].sum()
        if total <= 0:
            break
        if weights[masks[site] & covered].sum() / total > max_overlap:
            continue
        kept.append(site)
        covered |= masks[site]
        if len(kept) == rows:
            break
    return kept


def deposit_band(ratio, limits=BAND_LIMITS):
    low, high = limits
    return "below" if ratio < low else "above" if ratio > high else "about"


def nearest_place(places, lng, lat):
    coordinates = np.array([f["geometry"]["coordinates"] for f in places])
    scale = np.cos(np.radians(lat))
    distance = ((coordinates[:, 0] - lng) * scale) ** 2 + (coordinates[:, 1] - lat) ** 2
    return places[int(distance.argmin())]["properties"]["name"]


def _release(root):
    data = root / "dashboard/data"
    blocks = json.loads((data / "blocks.json").read_text())
    index = json.loads((data / "whatif/index.json").read_text())
    groups = json.loads((data / "whatif/groups.json").read_text())
    places = json.loads((data / "places.geojson").read_text())["features"]
    keys = list(blocks["rows"])
    if len(keys) != index["blocks"] or len(groups["block_tract"]) != len(keys):
        raise ValueError("Dashboard release files disagree on the block count; rerun export-dashboard and whatif.")
    return data, blocks, index, groups, places, keys


def _all_block_points(root):
    path = checked_source(root / GEO_DIR, BLOCK_NAME, GEOGRAPHY_SOURCES[BLOCK_NAME])
    with shapefile.Reader(dbf=_table_from_zip(path, "dbf")) as reader:
        rows = [row.as_dict() for row in reader.iterRecords()]
    frame = pd.DataFrame(rows).rename(columns={"GEOID20": "block_geoid", "INTPTLAT20": "latitude",
                                               "INTPTLON20": "longitude"})
    frame = frame.loc[frame.block_geoid.str.startswith("15003"), ["block_geoid", "latitude", "longitude"]]
    return frame.astype({"latitude": float, "longitude": float}).set_index("block_geoid")


def office_jobs(root):
    """Office jobs (LODES sectors CNS09–CNS13, the deposit model's definition) by Oʻahu workplace block."""
    raw = root / "data/raw"
    jobs = pd.read_csv(raw / LODES_NAME, dtype={"w_geocode": str}, usecols=["w_geocode", *OFFICE_SECTORS])
    jobs = jobs.loc[jobs.w_geocode.str.startswith("15003")]
    jobs = jobs.assign(office=jobs[list(OFFICE_SECTORS)].sum(axis=1)).query("office > 0")
    points = _all_block_points(root).reindex(jobs.w_geocode)
    if points.latitude.isna().any():
        raise ValueError("LODES workplace blocks missing from the 2020 block file")
    return pd.DataFrame({"origin_id": jobs.w_geocode.to_numpy(), "latitude": points.latitude.to_numpy(),
                         "longitude": points.longitude.to_numpy(), "office": jobs.office.to_numpy()})


def office_jobs_within(root, points, minutes=STANDARD["minutes"]):
    """Office jobs whose workplace block is within ``minutes`` by car of each point, on the dashboard's drive network."""
    metadata = json.loads((root / "outputs/access_dashboard/run_metadata.json").read_text())
    settings = SimpleNamespace(**metadata["parameters"])
    validate_routing_cache(root)
    osm = _validate_osm(gzip.decompress((root / "data/raw/rq45_routing" / SOURCE_NAMES[0]).read_bytes()))
    graph = build_road_graph(osm, "drive", restricted_areas=load_military_areas(root), connected_snap=True,
                             walk_kph=settings.walk_mph * KM_PER_MILE).with_gate_delay(settings.gate_delay_minutes)
    jobs = office_jobs(root)
    times, details = road_travel_matrix(graph, jobs, points, max_snap_km=settings.max_snap_km,
                                        horizon_minutes=minutes, reverse=True)
    within = np.nan_to_num(times, nan=np.inf) <= minutes
    routed = details["unmatched_origin_count"]
    return jobs.office.to_numpy() @ within, {"office_jobs_oahu": int(jobs.office.sum()),
                                             "workplace_blocks": len(jobs), "unmatched_workplace_blocks": routed,
                                             "unmatched_office_jobs": int(jobs.office.to_numpy()[np.isnan(times).all(axis=1)].sum())}


def rank_sites(root, release):
    data, blocks, index, groups, places, keys = release
    limit = STANDARD["minutes"] * TICKS
    route = blocks["routes"].index(f"{STANDARD['mode']}_cpb_minutes")
    mode = index["modes"].index(STANDARD["mode"])
    before = np.array([blocks["rows"][k][3][route][0] for k in keys])
    block_tract, fractions = np.array(groups["block_tract"]), np.array(groups["fractions"])
    estimates = groups["groups"]["population"]["estimates"]
    tracts = len(groups["tract_ids"])
    counts = np.array([e[0] or 0 for e in estimates], float)
    people = fractions * counts[block_tract]

    restricted = pd.read_csv(root / "outputs/access_dashboard/blocks.csv", dtype={"block_geoid": str},
                             usecols=["block_geoid", "restricted_area"]).set_index("block_geoid").reindex(keys)
    military = restricted.restricted_area.notna().to_numpy()
    civilian = np.where(military, 0, people)

    masks, rows = {}, []
    for site in index["additions"]:
        times = np.fromfile(data / f"whatif/{site['id']}.bin", dtype=np.uint8).reshape(len(index["modes"]), -1)[mode]
        mask = gained_blocks(before, times, limit)
        masks[site["id"]] = mask
        gain, moe = weighted(tract_weights(mask, block_tract, fractions, tracts), estimates)
        civ, civ_moe = weighted(tract_weights(mask & ~military, block_tract, fractions, tracts), estimates)
        lng, lat = site["coordinates"]
        rows.append({"site_id": site["id"], "kind": site["type"], "place": nearest_place(places, lng, lat),
                     "address": site.get("address"), "name": site.get("name"), "label": site.get("label"),
                     "longitude": lng, "latitude": lat, "gain": gain, "gain_moe": moe,
                     "gain_civilian": civ, "gain_civilian_moe": civ_moe})
    table = pd.DataFrame(rows).sort_values(["gain_civilian", "site_id"], ascending=[False, True])
    chosen = choose_rows(table.site_id, masks, civilian)
    beyond = (before != UNKNOWN) & (before > limit)
    military_beyond = weighted(tract_weights(beyond & military, block_tract, fractions, tracts), estimates)
    return table.reset_index(drop=True), chosen, military_beyond


def branch_profiles(root, release, office):
    data, blocks, *_ = release
    locations = pd.read_csv(root / "outputs/access_dashboard/locations.csv", dtype={"destination_id": str, "bank_id": str})
    cpb = locations.loc[locations.bank_id.eq(CPB_CERT) & locations.destination_id.isin(blocks["branch_ids"])]
    fdic = json.loads((root / "data/raw/fdic_hi_sod_2026.json").read_text())
    deposits = {str(r["data"]["UNINUMBR"]): r["data"] for r in fdic["data"]}
    team = pd.read_csv(root / TEAM_MODEL["local"])
    team = team.loc[team.bank.eq("Central Pacific Bank")]
    profiles, deposits_out, rows = {}, {}, []
    for branch in cpb.itertuples():
        record = deposits.get(branch.destination_id, {})
        match = team.loc[team.ADDRESBR.str.casefold().eq(str(record.get("ADDRESBR", "")).casefold())]
        entry = {"office_jobs_10min": int(round(office[branch.destination_id]))}
        row = {"branch_id": branch.destination_id, "branch": record.get("NAMEBR"), "address": branch.address,
               **entry, "deposits_thousands": record.get("DEPSUMBR"), "team_ratio": None, "band": None}
        if len(match) == 1:
            team_row = match.iloc[0]
            if int(team_row.deposits) != int(record["DEPSUMBR"]):
                raise ValueError(f"Teammate deposits differ from FDIC for {branch.destination_id}")
            ratio = float(team_row.actual_over_pred)
            deposits_out[branch.destination_id] = {"deposits_musd": round(record["DEPSUMBR"] / 1000),
                                                   "band": deposit_band(ratio)}
            row |= {"team_ratio": ratio, "band": deposits_out[branch.destination_id]["band"]}
        profiles[branch.destination_id] = entry
        rows.append(row)
    return profiles, deposits_out, pd.DataFrame(rows)


def export_site_ranking(root):
    root = Path(root).resolve()
    release = _release(root)
    data = release[0]
    table, chosen, (military_count, military_moe) = rank_sites(root, release)
    branches = list(release[1]["branch_ids"])
    points = pd.concat([
        pd.DataFrame({"destination_id": table.site_id, "latitude": table.latitude, "longitude": table.longitude}),
        pd.read_csv(root / "outputs/access_dashboard/locations.csv", dtype={"destination_id": str})
          .query("destination_id in @branches")[["destination_id", "latitude", "longitude"]],
    ], ignore_index=True)
    jobs, job_meta = office_jobs_within(root, points)
    office = dict(zip(points.destination_id, jobs))
    table["office_jobs_10min"] = table.site_id.map(office).round().astype(int)
    profiles, deposits, branch_table = branch_profiles(root, release, office)

    picked = table.set_index("site_id").loc[chosen].reset_index()
    best = {
        "standard": STANDARD,
        "ranked_on": "residents outside military installations",
        "max_overlap": MAX_OVERLAP,
        "military_beyond": round(military_count), "military_beyond_moe": round(military_moe),
        "rows": [{"rank": i + 1, "site_id": r.site_id, "place": r.place, "address": r.address, "kind": r.kind,
                  "gain": round(r.gain), "gain_moe": round(r.gain_moe), "gain_civilian": round(r.gain_civilian),
                  "office_jobs_10min": int(r.office_jobs_10min)} for i, r in enumerate(picked.itertuples())],
    }
    write_json(data / "best_sites.json", best)
    write_json(data / "branch_profiles.json", {"branches": profiles})
    # Local only: the Pages workflow drops this file, so the public site shows no deposit bands.
    write_json(data / DEPOSITS_FILE, {"source": "FDIC Summary of Deposits, June 2026",
                                      "band_limits": list(BAND_LIMITS), "team_model": TEAM_MODEL,
                                      "branches": deposits})
    out = root / "outputs/site_ranking"
    out.mkdir(parents=True, exist_ok=True)
    table.assign(rank=table.site_id.map({s: i + 1 for i, s in enumerate(chosen)})).to_csv(out / "all_sites.csv", index=False)
    branch_table.to_csv(out / "branch_profiles.csv", index=False)
    write_json(out / "run_metadata.json", {"standard": STANDARD, "rows": ROWS, "max_overlap": MAX_OVERLAP,
                                           "office_sectors": list(OFFICE_SECTORS), "office_jobs": job_meta,
                                           "deposit_band_limits": list(BAND_LIMITS), "team_model": TEAM_MODEL})
    return best, branch_table, job_meta
