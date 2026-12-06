"""Generate and validate resident-to-site route matrices for the static scenario tool."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import pandas as pd

from .route_checks import check_matrices
from .routing import KM_PER_MILE
from .access_dashboard import CPB_CERT
from .dashboard_metrics import weighted_centers
from .dashboard_routes import network_nearest, primary_destination_times
from .dashboard_sources import load_military_areas
from .geo import haversine_km
from .rq45 import digest, write_json

MODES = ("drive", "walk", "bus")
NETWORKS = ("cpb", "any")
ROUTE_ORDER = tuple(f"{mode}_{network}_minutes" for mode in MODES for network in NETWORKS)
UNKNOWN = 255
OVER_HORIZON = 121
RESOLUTION = 2
DEDUP_KM = .05
CACHE = "whatif_routes.npz"
CACHE_META = "whatif_route_metadata.json"
MCCULLY = "243616"


def encode_minutes(minutes):
    values = np.asarray(minutes, dtype=float)
    if (values < 0).any():
        raise ValueError("Travel minutes must be nonnegative")
    known = np.isfinite(values) & (values <= 60)
    codes = np.full(values.shape, OVER_HORIZON, dtype=np.uint8)
    codes[known] = np.ceil(values[known] * RESOLUTION).astype(np.uint8)
    codes[np.isnan(values)] = UNKNOWN
    return codes


def decode_minutes(codes):
    values = np.asarray(codes, dtype=np.uint8)
    if ((values > OVER_HORIZON) & (values != UNKNOWN)).any():
        raise ValueError("Unexpected scenario travel-time code")
    return np.where(values == UNKNOWN, np.nan, np.where(values == OVER_HORIZON, np.inf, values / RESOLUTION))


def merge_candidates(candidates, radius_km=DEDUP_KM):
    """Keep one representative per 50 m neighborhood, prioritizing existing sites."""
    candidates = candidates.sort_values(["priority", "site_id"], kind="stable").reset_index(drop=True)
    xy = candidates[["latitude", "longitude"]].to_numpy()
    near = haversine_km(xy, xy) <= radius_km
    kept, merged, assigned = [], {}, set()
    for i, site in enumerate(candidates.site_id):
        if i in assigned:
            continue
        duplicates = [int(j) for j in np.flatnonzero(near[i]) if j not in assigned and j != i]
        assigned.update(duplicates)
        kept.append(i)
        merged[site] = candidates.site_id.iloc[duplicates].tolist()
    return candidates.iloc[kept].reset_index(drop=True), merged


def candidates_and_branches(blocks, locations):
    sites = locations[["destination_id", "destination_name", "institution_type", "address",
                       "map_latitude", "map_longitude"]].rename(columns={
                           "map_latitude": "latitude", "map_longitude": "longitude",
                       }).copy()
    sites["site_id"] = "add-" + sites.destination_id
    sites["type"] = "existing_site"
    atm = sites.institution_type.eq("atm")
    sites["label"] = np.where(atm, "CPB ATM site", "Existing bank or credit union site")
    sites["priority"] = np.where(atm, 1, 0)
    centers = weighted_centers(blocks, blocks.block_group_geoid).reset_index()
    centers["site_id"] = "add-bg-" + centers.block_group_geoid
    centers["destination_name"] = centers.block_group_geoid.map(lambda key: f"Block group {key}")
    centers["type"] = "exploratory"
    centers["label"] = "Exploratory point, not a verified site"
    centers["priority"] = 2
    candidates, merged = merge_candidates(pd.concat([sites, centers], ignore_index=True))
    branches = locations.loc[locations.institution_type.ne("atm")].reset_index(drop=True).copy()
    return candidates, branches, merged, len(sites), len(centers)


def nearest_three(minutes):
    """Sort raw times with stable ties, retaining the nearest known branch index."""
    values = np.asarray(minutes, dtype=float)
    if values.ndim != 2 or not values.shape[1]:
        raise ValueError("Expected a nonempty branch dimension")
    index = np.argsort(values, axis=1, kind="stable")[:, :3]
    top = np.take_along_axis(values, index, axis=1)
    nearest = np.where(np.isfinite(top[:, 0]), index[:, 0], -1)
    codes = encode_minutes(top)
    if index.shape[1] < 3:
        # A known but absent branch contributes no service.
        pad = np.where(codes[:, :1] == UNKNOWN, UNKNOWN, OVER_HORIZON)
        codes = np.concatenate((codes, np.repeat(pad, 3 - index.shape[1], axis=1)), axis=1)
    return codes, nearest


def read_inputs(root):
    root = Path(root).resolve()
    source = root / "outputs/access_dashboard"
    metadata = json.loads((source / "run_metadata.json").read_text())
    blocks = pd.read_csv(source / "blocks.csv", dtype={"block_geoid": str, "geoid": str, "block_group_geoid": str},
                         low_memory=False)
    locations = pd.read_csv(source / "locations.csv", dtype={"destination_id": str, "bank_id": str})
    candidates, branches, merged, sites, centers = candidates_and_branches(blocks, locations)
    return source, metadata, blocks, candidates, branches, merged, sites, centers


def build_routes(root, rebuild=False):
    root = Path(root).resolve()
    source, metadata, blocks, candidates, branches, *_ = read_inputs(root)
    settings = SimpleNamespace(**metadata["parameters"])
    if settings.gate_delay_minutes != 0 or settings.bus_origins != "block" or set(settings.modes) != set(MODES):
        raise ValueError("Run access for all modes with zero exit delay and block-level bus before whatif.")
    source_hashes = {name: digest(source / name) for name in ("blocks.csv", "locations.csv", "cpb_branch_times.npz")}
    signature = {"version": 1, "inputs": source_hashes, "route_parameters": metadata["parameters"],
                 "routing_sources": metadata["source_manifest_sha256"],
                 "code": {name: digest(Path(__file__).with_name(name)) for name in (
                     "whatif_routes.py", "dashboard_routes.py", "routing.py", "route_checks.py")}}
    if (source / CACHE).is_file() and (source / CACHE_META).is_file() and not rebuild:
        checked = json.loads((source / CACHE_META).read_text())
        if checked["signature"] == signature and checked["sha256"] == digest(source / CACHE):
            print("Using cached Oʻahu what-if routes.", flush=True)
            return source / CACHE

    existing = len(branches)
    cpb = branches.bank_id.eq(CPB_CERT).to_numpy()
    network = {"cpb": np.r_[cpb, np.zeros(len(candidates), dtype=bool)],
               "any": np.arange(existing + len(candidates)) < existing}
    destinations = pd.concat([branches[["latitude", "longitude"]], candidates[["latitude", "longitude"]]],
                             ignore_index=True)
    raw = primary_destination_times(root, blocks, destinations, network, load_military_areas(root), settings)
    # The same cross-mode rules as the access build, so the parity checks below compare like with like.
    raw = check_matrices(raw, network, walk_kph=settings.walk_mph * KM_PER_MILE, horizon_minutes=settings.max_journey_minutes)
    arrays = {"block_ids": blocks.block_geoid.to_numpy(str), "branch_ids": branches.destination_id.to_numpy(str),
              "candidate_ids": candidates.site_id.to_numpy(str), "cpb": cpb}
    old = metadata["cpb_branch_times"]
    if digest(source / old["file"]) != old["sha256"]:
        raise ValueError("Published Milestone 1 CPB matrix checksum differs")
    with np.load(source / old["file"], allow_pickle=False) as baseline:
        if not (np.array_equal(baseline["block_ids"], arrays["block_ids"])
                and np.array_equal(baseline["branch_ids"], arrays["branch_ids"][cpb])):
            raise ValueError("Branch and block order differ from the published primary scenario")
        for mode in MODES:
            np.testing.assert_allclose(baseline[mode], raw[mode][:, network["cpb"]], equal_nan=True,
                                       err_msg=f"{mode} CPB route parity")
            nearest = network_nearest(raw[mode], network)
            for name in NETWORKS:
                np.testing.assert_allclose(nearest[name], blocks[f"{mode}_{name}_minutes"], equal_nan=True,
                                           err_msg=f"{mode}/{name} primary route parity")
                codes, index = nearest_three(raw[mode][:, network[name]])
                global_indices = np.flatnonzero(network[name])
                arrays[f"top_{mode}_{name}"] = codes
                arrays[f"nearest_{mode}_{name}"] = np.where(index < 0, -1, global_indices[index])
            arrays[f"branches_{mode}"] = encode_minutes(raw[mode][:, :existing])
            arrays[f"candidates_{mode}"] = encode_minutes(raw[mode][:, existing:])

    with TemporaryDirectory(dir=source) as directory:
        staging = Path(directory)
        np.savez_compressed(staging / CACHE, **arrays)
        write_json(staging / CACHE_META, {"signature": signature, "sha256": digest(staging / CACHE)})
        (staging / CACHE).replace(source / CACHE)
        (staging / CACHE_META).replace(source / CACHE_META)
    return source / CACHE
