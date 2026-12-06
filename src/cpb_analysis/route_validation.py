"""Check the dashboard's travel times against an independent routing engine.

The dashboard routes on its own graph built from archived OpenStreetMap data.
This module asks a different engine, OSRM, for the same trips and compares the
answers on a sample of census blocks. It uses the free public OSRM server run
by FOSSGIS (routing.openstreetmap.de), which allows light use at no more than
one request per second. Responses are cached under outputs/route_validation, so
a rerun reads the cache and sends nothing.

Both engines use OpenStreetMap roads and free-flow speeds, so this tests the
graph, the snapping and the speed assumptions, not traffic. OSRM attaches a
point to the nearest road that is part of the main network, which the
dashboard's nearest-node snapping does not, so the comparison also shows what
the blocks with unknown routes would likely get.

Walking: OSRM's foot profile walks at 5 km/h. The dashboard walks at 3 mph,
so OSRM walking distance is converted at the dashboard's speed.

Sample: every block is drawn with probability proportional to population, so
unweighted shares describe residents, plus a separate draw of blocks whose
routes are unknown in the dashboard.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .huff import decode_minutes
from .routing import KM_PER_MILE

SERVER = "https://routing.openstreetmap.de"
PROFILES = {"drive": "routed-car", "walk": "routed-foot"}
USER_AGENT = "cpb-access-validation/1.0 (academic project; low volume)"
WALK_KPH = 3 * KM_PER_MILE
THRESHOLDS = {"drive": 10, "walk": 15}
SOURCES_PER_REQUEST = 3
NEAREST_OTHER = 12
REQUEST_GAP_SECONDS = 1.1


def nearest(minutes, mask):
    """Nearest minutes over the masked columns; a row with no known time stays unknown (NaN)."""
    routes = minutes[:, mask]
    known = ~np.isnan(routes)
    return np.where(known.any(axis=1), np.min(np.where(known, routes, np.inf), axis=1), np.nan)


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def sample_blocks(population, unknown, n_random, n_unknown, seed):
    """Population-weighted draw of blocks with known routes, plus a uniform draw of blocks with unknown routes."""
    rng = np.random.default_rng(seed)
    known = np.flatnonzero(~unknown & (population > 0))
    weights = population[known] / population[known].sum()
    random = rng.choice(known, size=min(n_random, len(known)), replace=False, p=weights)
    pool = np.flatnonzero(unknown & (population > 0))
    flagged = rng.choice(pool, size=min(n_unknown, len(pool)), replace=False)
    return np.r_[random, flagged], np.r_[np.full(len(random), "random"), np.full(len(flagged), "unknown")]


def destinations_for(block, block_xy, branch_xy, cpb):
    """All CPB branches plus the nearest other branches in a straight line."""
    distance = haversine_km(block_xy[block, 0], block_xy[block, 1], branch_xy[:, 0], branch_xy[:, 1])
    others = np.flatnonzero(~cpb)
    return np.r_[np.flatnonzero(cpb), others[np.argsort(distance[others])[:NEAREST_OTHER]]]


class OsrmTable:
    """OSRM table requests against the public server, cached on disk."""

    def __init__(self, cache, offline=False, fetch=None):
        self.cache = Path(cache)
        self.offline = offline
        self.fetch = fetch or self._fetch
        self.sent = 0
        self._last = 0.0

    def _fetch(self, url):
        import requests

        wait = REQUEST_GAP_SECONDS - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        problem = None
        for attempt in range(5):
            self._last = time.monotonic()
            try:
                response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
            except requests.RequestException as error:
                problem = error
            else:
                if response.status_code == 200:
                    return response.json()
                problem = f"HTTP {response.status_code}"
            time.sleep(10 * (attempt + 1))
        raise RuntimeError(f"OSRM request failed after retries ({problem}); cached responses are kept, rerun to resume")

    def table(self, mode, points):
        """Durations (s) and distances (m) from points[0:n] (sources) to the rest; points are (lat, lon)."""
        sources, targets = points
        coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in [*sources, *targets])
        n = len(sources)
        url = (f"{SERVER}/{PROFILES[mode]}/table/v1/driving/{coords}"
               f"?sources={';'.join(map(str, range(n)))}"
               f"&destinations={';'.join(map(str, range(n, n + len(targets))))}"
               f"&annotations=duration,distance")
        path = self.cache / f"{mode}-{hashlib.sha1(url.encode()).hexdigest()[:20]}.json"
        if path.exists():
            body = json.loads(path.read_text())
        else:
            if self.offline:
                raise FileNotFoundError(f"No cached OSRM response for {path.name}; run without --offline")
            raw = self.fetch(url)
            self.sent += 1
            if raw.get("code") != "Ok":
                raise RuntimeError(f"OSRM said {raw.get('code')}: {raw.get('message')}")
            body = {"durations": raw["durations"], "distances": raw["distances"]}
            self.cache.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body))
        as_array = lambda rows: np.array([[np.nan if v is None else v for v in row] for row in rows], dtype=float)
        return as_array(body["durations"]), as_array(body["distances"])


def osrm_minutes(osrm, mode, blocks, block_xy, branch_xy, cpb):
    """OSRM minutes from each sampled block to its nearest CPB branch and nearest branch of any bank."""
    out = {"cpb": np.full(len(blocks), np.nan), "any": np.full(len(blocks), np.nan)}
    for start in range(0, len(blocks), SOURCES_PER_REQUEST):
        group = blocks[start:start + SOURCES_PER_REQUEST]
        targets = np.unique(np.concatenate([destinations_for(b, block_xy, branch_xy, cpb) for b in group]))
        durations, distances = osrm.table(mode, (block_xy[group], branch_xy[targets]))
        minutes = durations / 60 if mode == "drive" else distances / 1000 / WALK_KPH * 60
        for row in range(len(group)):
            out["cpb"][start + row] = np.nanmin(minutes[row, cpb[targets]], initial=np.inf)
            out["any"][start + row] = np.nanmin(minutes[row], initial=np.inf)
    return out


def agreement(ours, theirs, threshold):
    """Compare two vectors of minutes where both engines report a route within an hour."""
    both = np.isfinite(ours) & np.isfinite(theirs) & (ours <= 60) & (theirs <= 60)
    a, b = ours[both], theirs[both]
    if not both.any():
        return {"blocks": 0}
    difference = a - b
    return {
        "blocks": int(both.sum()),
        "median_difference_minutes": round(float(np.median(difference)), 2),
        "median_absolute_difference_minutes": round(float(np.median(np.abs(difference))), 2),
        "within_2_minutes": round(float(np.mean(np.abs(difference) <= 2)), 3),
        "median_ratio": round(float(np.median(a / np.maximum(b, 0.5))), 3),
        "rank_correlation": round(float(pd.Series(a).corr(pd.Series(b), method="spearman")), 3),
        f"same_side_of_{threshold}_minutes": round(float(np.mean((a <= threshold) == (b <= threshold))), 3),
        f"ours_within_{threshold}_osrm_not": int(np.sum((a <= threshold) & (b > threshold))),
        f"osrm_within_{threshold}_ours_not": int(np.sum((a > threshold) & (b <= threshold))),
    }


def validate_routes(root, n_random=240, n_unknown=60, seed=2026, offline=False, fetch=None):
    root = Path(root)
    output = root / "outputs/route_validation"
    routes = np.load(root / "outputs/access_dashboard/whatif_routes.npz")
    blocks = pd.read_csv(root / "outputs/access_dashboard/blocks.csv",
                         usecols=["block_geoid", "latitude", "longitude", "population"], dtype={"block_geoid": str})
    if blocks.block_geoid.tolist() != routes["block_ids"].tolist():
        raise ValueError("Block order differs between blocks.csv and the what-if route matrix")
    locations = pd.read_csv(root / "outputs/access_dashboard/locations.csv", dtype={"destination_id": str})
    locations = locations.set_index("destination_id").loc[routes["branch_ids"]]
    cpb = routes["cpb"].astype(bool)
    networks = {"cpb": cpb, "any": np.ones(len(cpb), bool)}
    ours = {mode: {key: nearest(decode_minutes(routes[f"branches_{mode}"]), mask) for key, mask in networks.items()}
            for mode in PROFILES}
    unknown = np.isnan(ours["drive"]["cpb"]) | np.isnan(ours["walk"]["cpb"])
    population = blocks.population.to_numpy(float)
    sample, kind = sample_blocks(population, unknown, n_random, n_unknown, seed)
    block_xy = blocks[["latitude", "longitude"]].to_numpy(float)
    branch_xy = locations[["latitude", "longitude"]].to_numpy(float)
    osrm = OsrmTable(output / "cache", offline=offline, fetch=fetch)
    theirs = {mode: osrm_minutes(osrm, mode, sample, block_xy, branch_xy, cpb) for mode in PROFILES}

    table = pd.DataFrame({"block_geoid": blocks.block_geoid.to_numpy()[sample], "sample": kind,
                          "population": population[sample].round(1),
                          "latitude": block_xy[sample, 0], "longitude": block_xy[sample, 1]})
    for mode in PROFILES:
        for key in networks:
            table[f"ours_{mode}_{key}"] = ours[mode][key][sample].round(1)
            table[f"osrm_{mode}_{key}"] = theirs[mode][key].round(1)
    random = kind == "random"
    summary = {"engine": "OSRM 5.27 via routing.openstreetmap.de (FOSSGIS), car and foot profiles",
               "walk_speed_kph": round(WALK_KPH, 3), "seed": seed,
               "sample": {"random_population_weighted": int(random.sum()), "unknown_in_dashboard": int((~random).sum())},
               "comparison": {}, "unknown_blocks_per_osrm": {}}
    for mode, threshold in THRESHOLDS.items():
        for key in networks:
            summary["comparison"][f"{mode}_{key}"] = agreement(ours[mode][key][sample][random],
                                                               theirs[mode][key][random], threshold)
            flagged = theirs[mode][key][~random & np.isnan(ours[mode][key][sample])]
            if len(flagged):
                summary["unknown_blocks_per_osrm"][f"{mode}_{key}"] = {
                    "blocks": int(len(flagged)),
                    f"within_{threshold}_minutes": round(float(np.mean(flagged <= threshold)), 3),
                    "median_minutes": round(float(np.nanmedian(np.where(np.isfinite(flagged), flagged, np.nan))), 1),
                }
    output.mkdir(parents=True, exist_ok=True)
    table.to_csv(output / "blocks.csv", index=False)
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    plot_validation(table, output / "drive_walk_vs_osrm.png")
    return summary, osrm.sent


def plot_validation(table, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    blue, orange, ink, muted, rule = "#257de0", "#f47230", "#191919", "#666666", "#d9d9d9"
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 7.2), dpi=150)
    random = table["sample"].eq("random")
    for ax, (mode, title) in zip(axes, (("drive", "Drive to nearest CPB branch"), ("walk", "Walk to nearest CPB branch"))):
        limit = 30 if mode == "drive" else 60
        x, y = table[f"osrm_{mode}_cpb"], table[f"ours_{mode}_cpb"]
        known = random & x.le(limit) & y.le(limit)
        ax.plot([0, limit], [0, limit], color=muted, lw=1, zorder=1)
        threshold = THRESHOLDS[mode]
        ax.axvline(threshold, color=rule, lw=1, ls="--", zorder=0)
        ax.axhline(threshold, color=rule, lw=1, ls="--", zorder=0)
        ax.scatter(x[known], y[known], s=22, color=blue, edgecolor="white", linewidth=1, zorder=3,
                   label="Sampled block (both engines route)")
        flagged = ~random & y.isna() & x.le(limit)
        ax.scatter(x[flagged], np.full(flagged.sum(), -limit * 0.04), marker="|", s=60, color=orange, zorder=3,
                   label="Unknown in dashboard, placed at OSRM time")
        ax.axhline(0, color=rule, lw=1, zorder=0)
        ax.set_xlim(0, limit)
        ax.set_ylim(-limit * 0.08, limit)
        ax.set_title(title, loc="left", color=ink, fontsize=15)
        ax.set_xlabel("OSRM minutes (independent engine)", color=muted, fontsize=12)
        ax.set_ylabel("Dashboard minutes", color=muted, fontsize=12)
        ax.tick_params(colors=muted, labelsize=11)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(rule)
        ax.text(limit * 0.78, limit * 0.70, "same time in both", color=muted, fontsize=11, ha="left", va="top")
    axes[0].legend(loc="upper left", frameon=False, fontsize=11, labelcolor=ink)
    drive = agreement(table.loc[random, "ours_drive_cpb"].to_numpy(), table.loc[random, "osrm_drive_cpb"].to_numpy(), 10)
    walk = agreement(table.loc[random, "ours_walk_cpb"].to_numpy(), table.loc[random, "osrm_walk_cpb"].to_numpy(), 15)
    fig.suptitle("Travel times match an independent routing engine\n"
                 f"Drive: median gap {drive['median_absolute_difference_minutes']:.1f} min, "
                 f"{drive['same_side_of_10_minutes']:.0%} of blocks on the same side of 10 minutes. "
                 f"Walk: median gap {walk['median_absolute_difference_minutes']:.1f} min, "
                 f"{walk['same_side_of_15_minutes']:.0%} on the same side of 15 minutes.",
                 x=0.01, ha="left", fontsize=15, color=ink, linespacing=1.4)
    fig.text(0.01, 0.01, "Dashed lines: 10-minute drive and 15-minute walk standards. "
             "Sample drawn by population. OSRM via routing.openstreetmap.de; map data © OpenStreetMap contributors.",
             fontsize=11, color=muted)
    fig.tight_layout(rect=(0, 0.04, 1, 0.9))
    fig.savefig(path, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
