"""Cross-check travel times between modes so they obey rules any real trip must.

Each block's start point is attached to its nearest road node. A few attach to
small road pieces cut off from the island network (a driveway, a parking loop),
and then report no route, or a far longer one than the block's other modes
show. These rules use one mode to correct or flag another:

1. Driving is never slower than walking: you can drive the walking route.
   Drive minutes become min(drive, walk).
2. A "bus or walk" trip is never slower than walking it.
   Bus minutes become min(bus, walk).
3. Every block on Oʻahu has a finite drive time to a branch (the longest real
   drive to any bank is about 25 minutes). A block with no drive route to any
   branch of a network failed to attach to the road network, so its drive time
   for that network becomes unknown (NaN) rather than "unreachable".
4. If the drive distance could be walked within the journey horizon, walking
   cannot be unreachable. The drive distance is at most drive minutes × the
   fastest posted speed, so a block whose walk is unreachable but whose drive
   is shorter than horizon × walk speed / fastest drive speed (about 5 minutes)
   gets an unknown walk time for that network.

Unknown times are already excluded from the reached and underserved counts.
Rules 1 and 2 only ever shorten a time. Snap failures that are already unknown
(NaN) stay unknown. The rules give the same nearest-branch times whether they
run on a block × branch matrix (``check_matrices``) or on the nearest times
(``check_nearest``), so the published nearest times and branch matrices agree.
"""
from __future__ import annotations

import numpy as np

from .routing import DRIVE_SPEEDS_KPH

FASTEST_DRIVE_KPH = max(DRIVE_SPEEDS_KPH.values())
# Networks listed before the network that contains them, so a rule that fires
# for the larger network also covers its sub-network.
SUBSETS = {"cpb": "any"}


def _shorten(slow, fast):
    """min(slow, fast) where slow is known; an unknown (NaN) time stays unknown."""
    return np.where(np.isnan(slow), slow, np.fmin(slow, fast))


def walkable_drive_minutes(walk_kph, horizon_minutes):
    return horizon_minutes * walk_kph / FASTEST_DRIVE_KPH


def check_nearest(times, *, walk_kph, horizon_minutes, networks=("cpb", "any")):
    """Apply the rules to nearest-branch times: ``times[mode][network]`` is a vector of minutes per block.

    Returns the checked times and a count of blocks each rule changed.
    """
    out = {mode: {key: np.array(values, dtype=float) for key, values in by_network.items()}
           for mode, by_network in times.items()}
    counts = {}
    if "drive" not in out or "walk" not in out:
        return out, counts
    drive, walk = out["drive"], out["walk"]
    for key in drive:
        if key in walk:
            changed = drive[key] > walk[key]
            drive[key] = _shorten(drive[key], walk[key])
            counts[f"drive_from_walk/{key}"] = int(changed.sum())
    if "bus" in out:
        for key in out["bus"]:
            if key in walk:
                changed = out["bus"][key] > walk[key]
                out["bus"][key] = _shorten(out["bus"][key], walk[key])
                counts[f"bus_from_walk/{key}"] = int(changed.sum())
    limit = walkable_drive_minutes(walk_kph, horizon_minutes)
    for key in networks:
        no_drive = np.isposinf(drive[key])
        no_walk = np.isposinf(walk[key]) & (drive[key] <= limit)
        counts[f"drive_unknown/{key}"] = int(no_drive.sum())
        counts[f"walk_unknown/{key}"] = int(no_walk.sum())
        # A rule for the larger network also marks its sub-networks, matching the matrix form.
        for target in [key, *[small for small, big in SUBSETS.items() if big == key and small in networks]]:
            drive[target] = np.where(no_drive, np.nan, drive[target])
            walk[target] = np.where(no_walk, np.nan, walk[target])
    return out, counts


def _nearest(matrix, mask):
    routes = matrix[:, mask]
    valid = ~np.isnan(routes)
    return np.where(valid.any(axis=1), np.min(np.where(valid, routes, np.inf), axis=1), np.nan)


def check_matrices(minutes, networks, *, walk_kph, horizon_minutes, checked=("cpb", "any")):
    """Apply the rules to block × destination matrices ``minutes[mode]`` with boolean column masks ``networks``.

    Columns outside every checked network (for example planning candidates)
    receive rules 1 and 2 only.
    """
    out = {mode: np.array(values, dtype=float) for mode, values in minutes.items()}
    for mode, matrix in out.items():
        # Unknown times come from a block or a destination failing to attach to the road network, so they fill whole
        # rows or columns. The matrix and nearest forms agree only under that pattern.
        unknown = np.isnan(matrix)
        if not np.array_equal(unknown, unknown.all(axis=1)[:, None] | unknown.all(axis=0)[None, :]):
            raise ValueError(f"{mode} has unknown times that are neither whole blocks nor whole destinations")
    branches = np.zeros(out["drive"].shape[1], dtype=bool)
    for key in checked:
        branches |= np.asarray(networks[key], dtype=bool)
    # Within the checked networks a destination must have both, or the nearest form would borrow its walk time.
    # Other columns (planning sites) simply keep an unknown drive time unknown.
    if (np.isnan(out["drive"]).all(axis=0) & ~np.isnan(out["walk"]).all(axis=0) & branches).any():
        raise ValueError("A branch has walk times but no drive times; the drive-from-walk rule needs both")
    drive, walk = out["drive"], out["walk"]
    out["drive"] = drive = _shorten(drive, walk)
    if "bus" in out:
        out["bus"] = _shorten(out["bus"], walk)
    limit = walkable_drive_minutes(walk_kph, horizon_minutes)
    for key in checked:
        mask = np.asarray(networks[key], dtype=bool)
        no_drive = np.isposinf(_nearest(drive, mask))
        no_walk = np.isposinf(_nearest(walk, mask)) & (_nearest(drive, mask) <= limit)
        drive[np.ix_(no_drive, mask)] = np.nan
        walk[np.ix_(no_walk, mask)] = np.nan
    return out
