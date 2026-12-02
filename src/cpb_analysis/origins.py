"""Road-anchored representative points for tracts whose internal point is off-network.

A Census Gazetteer internal point can sit in mountains or undeveloped land far
from the roads where a large rural tract's residents live. Routing rejects any
point farther than the snap limit from the road network, which would silently
remove those residents. Only such tracts are re-anchored: the replacement is
the road node inside the tract nearest the median coordinates of the tract's
own road nodes, a transparent proxy for where people live. Every tract whose
internal point already snaps is left untouched.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.path import Path as PlotPath
from scipy.spatial import cKDTree

from .geo import EARTH_RADIUS_KM, haversine_km
from .routing import _unit_xyz

GAZETTEER = "gazetteer_internal_point"
ROAD_NODE = "road_node_median_in_tract"


def _exterior_rings(feature) -> list[np.ndarray]:
    geometry = feature["geometry"]
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return [np.asarray(polygon[0], dtype=float) for polygon in polygons]


def _snap_km(nodes: pd.DataFrame, points: pd.DataFrame) -> np.ndarray:
    chord, _ = cKDTree(_unit_xyz(nodes[["latitude", "longitude"]])).query(_unit_xyz(points[["latitude", "longitude"]]))
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.clip(chord / 2, 0, 1))


def anchor_unroutable_points(tracts: pd.DataFrame, boundaries: dict, graph_nodes: list[pd.DataFrame],
                             max_snap_km: float = .5) -> pd.DataFrame:
    """Return ``tracts`` with off-network points moved onto in-tract road nodes.

    ``graph_nodes`` holds the node tables of every road network used for routing
    (for example drive and walk). A point needs moving when it is farther than
    ``max_snap_km`` from the nodes of *any* of them. The replacement comes from
    the first table and must itself snap to all the others. Adds
    ``origin_point_source``, ``origin_shift_km`` and the original
    ``gazetteer_latitude``/``gazetteer_longitude``. Tracts with no usable road
    node inside their boundary keep their original point and remain auditable
    as unroutable.
    """
    nodes = graph_nodes[0]
    result = tracts.copy()
    result["gazetteer_latitude"] = result.latitude
    result["gazetteer_longitude"] = result.longitude
    result["origin_point_source"] = GAZETTEER
    result["origin_shift_km"] = 0.0
    node_xy = nodes[["longitude", "latitude"]].to_numpy(dtype=float)
    usable = np.ones(len(nodes), dtype=bool)
    for other in graph_nodes[1:]:
        usable &= _snap_km(other, nodes) <= max_snap_km
    nearest_km = np.max([_snap_km(table, result) for table in graph_nodes], axis=0)
    features = {f["properties"]["geoid"]: f for f in boundaries["features"]}
    for position in np.flatnonzero(nearest_km > max_snap_km):
        geoid = str(result.geoid.iloc[position])
        if geoid not in features:
            continue
        inside = np.zeros(len(node_xy), dtype=bool)
        for ring in _exterior_rings(features[geoid]):
            lo, hi = ring.min(axis=0), ring.max(axis=0)
            box = np.flatnonzero((node_xy >= lo).all(axis=1) & (node_xy <= hi).all(axis=1))
            if box.size:
                inside[box] |= PlotPath(ring).contains_points(node_xy[box])
        members = np.flatnonzero(inside & usable)
        if members.size == 0:
            continue
        median = np.median(node_xy[members], axis=0)
        chosen = members[np.argmin(((node_xy[members] - median) ** 2).sum(axis=1))]
        lon, lat = node_xy[chosen]
        old = result.iloc[[position]][["latitude", "longitude"]].to_numpy(dtype=float)
        shift = float(haversine_km(old, np.array([[lat, lon]]))[0, 0])
        result.iloc[position, result.columns.get_loc("latitude")] = lat
        result.iloc[position, result.columns.get_loc("longitude")] = lon
        result.iloc[position, result.columns.get_loc("origin_point_source")] = ROAD_NODE
        result.iloc[position, result.columns.get_loc("origin_shift_km")] = shift
    return result
