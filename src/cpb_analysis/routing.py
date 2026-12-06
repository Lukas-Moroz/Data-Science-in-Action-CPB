"""Cached Oʻahu OSM routing and timetable-based TheBus access.

This research router is deliberately explicit about approximations. OSM drive
times are free-flow estimates, walk speeds are assumed, endpoint connectors are
straight-line walks to nearby graph nodes, and bus journeys use one departure
time in a published GTFS schedule. It is not a navigation or accessibility API.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import gzip
import hashlib
import io
from itertools import groupby
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

from .geo import EARTH_RADIUS_KM, haversine_km

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_QUERY = '[out:json][timeout:180];\nway["highway"](21.20,-158.32,21.75,-157.60);\n(._;>;);\nout body;\n'
GTFS_URL = "https://www.thebus.org/transitdata/production/google_transit.zip"
SOURCE_NAMES = ("oahu_highways.json.gz", "thebus_gtfs.zip")
DRIVE_SPEEDS_KPH = {
    "motorway": 88.5, "motorway_link": 48.3, "trunk": 72.4, "trunk_link": 40.2,
    "primary": 56.3, "primary_link": 40.2, "secondary": 40.2, "secondary_link": 32.2,
    "tertiary": 40.2, "tertiary_link": 32.2, "residential": 32.2, "unclassified": 32.2,
    "road": 32.2, "service": 16.1, "living_street": 9.7,
}
WALK_KPH = 4.8
KM_PER_MILE = 1.609344
STEPS_KPH = 2.4
DENIED = {"no", "private", "agricultural", "forestry"}


def _context():
    bundle = Path("/etc/ssl/cert.pem")
    return ssl.create_default_context(cafile=str(bundle)) if bundle.exists() else ssl.create_default_context()


def _validate_osm(payload: bytes) -> dict:
    data = json.loads(payload)
    if data.get("remark") or not data.get("elements"):
        raise ValueError("OSM response is empty or contains an Overpass error")
    if not any(e.get("type") == "way" for e in data["elements"]):
        raise ValueError("OSM response has no highway ways")
    return data


def _validate_gtfs(payload: bytes):
    with ZipFile(io.BytesIO(payload)) as archive:
        required = {"agency.txt", "routes.txt", "trips.txt", "stops.txt", "stop_times.txt"}
        if not required.issubset(archive.namelist()):
            raise ValueError("GTFS ZIP lacks required routing tables")
        if not ({"calendar.txt", "calendar_dates.txt"} & set(archive.namelist())):
            raise ValueError("GTFS ZIP has no service calendar")


def download_routing_sources(repo_root: str | Path, refresh: bool = False) -> dict:
    """Download raw sources into the repository; reuse only verified snapshots."""
    raw = Path(repo_root) / "data" / "raw" / "rq45_routing"
    raw.mkdir(parents=True, exist_ok=True)
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    query_url = OVERPASS_URL + "?" + urlencode({"data": OVERPASS_QUERY})
    for name, url in [(SOURCE_NAMES[0], query_url), (SOURCE_NAMES[1], GTFS_URL)]:
        destination = raw / name
        if destination.exists() and not refresh:
            if name not in manifest or hashlib.sha256(destination.read_bytes()).hexdigest() != manifest[name]["sha256"]:
                raise ValueError(f"Unverified routing cache: {destination}")
            continue
        request = Request(url, headers={"User-Agent": "CPB-research-analysis/1.0"})
        with urlopen(request, context=_context(), timeout=240) as response:
            payload = response.read()
        if name.endswith(".gz"):
            source = _validate_osm(payload)
            observed = source.get("osm3s", {}).get("timestamp_osm_base")
            stored = gzip.compress(payload, mtime=0)
        else:
            _validate_gtfs(payload)
            observed = None
            stored = payload
        temporary = destination.with_suffix(destination.suffix + ".part")
        temporary.write_bytes(stored)
        temporary.replace(destination)
        manifest[name] = {"url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                          "sha256": hashlib.sha256(stored).hexdigest(),
                          "source_sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(stored),
                          "osm_snapshot_utc": observed,
                          "storage_transformation": "gzip only" if name.endswith(".gz") else "none"}
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    (raw / "oahu_highways.overpassql").write_text(OVERPASS_QUERY)
    return manifest


def validate_routing_cache(repo_root: str | Path, names=SOURCE_NAMES) -> dict:
    raw = Path(repo_root) / "data" / "raw" / "rq45_routing"
    if not (raw / "manifest.json").exists():
        raise FileNotFoundError("Routing cache is missing; run download_routing_sources first")
    manifest = json.loads((raw / "manifest.json").read_text())
    for name in names:
        path = raw / name
        if not path.exists() or name not in manifest:
            raise FileNotFoundError(f"Missing routing snapshot: {path}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest[name]["sha256"]:
            raise ValueError(f"Routing snapshot checksum mismatch: {path}")
    return manifest


def load_road_graph(repo_root: str | Path, mode: str) -> "RoadGraph":
    """Build a drive or walk graph from the verified archived OSM extract."""
    validate_routing_cache(repo_root, SOURCE_NAMES[:1])
    raw = Path(repo_root) / "data" / "raw" / "rq45_routing"
    return build_road_graph(_validate_osm(gzip.decompress((raw / SOURCE_NAMES[0]).read_bytes())), mode)


@dataclass
class RoadGraph:
    nodes: pd.DataFrame
    weights: csr_matrix
    mode: str
    metadata: dict
    restricted_areas: dict | None = None
    exit_edges: csr_matrix | None = None
    connector_speed_kph: float = WALK_KPH
    gate_delay_minutes: float = 0.0
    # Nodes a point may attach to; None means every node in the point's area.
    snap_nodes: np.ndarray | None = None

    def with_gate_delay(self, minutes):
        if not np.isfinite(minutes) or minutes < 0:
            raise ValueError("Gate delay must be finite and nonnegative")
        if self.exit_edges is None:
            raise ValueError("Graph needs restricted areas to model gate delays")
        change = minutes - self.gate_delay_minutes
        weights = self.weights + self.exit_edges * change if change else self.weights
        return replace(self, weights=weights, gate_delay_minutes=minutes,
                       metadata={**self.metadata, "gate_delay_minutes": minutes})


def _allowed(tags: dict, mode: str, allow_private=False) -> bool:
    highway = tags.get("highway", "")
    if highway in {"construction", "proposed", "abandoned", "raceway", "corridor", "elevator"}:
        return False
    if mode == "drive":
        if highway not in DRIVE_SPEEDS_KPH:
            return False
        access = tags.get("motorcar", tags.get("motor_vehicle", tags.get("vehicle", tags.get("access", "yes"))))
    else:
        access = tags.get("foot", tags.get("access", "yes"))
        if highway in {"motorway", "motorway_link", "trunk", "trunk_link", "busway"} and tags.get("foot") not in {"yes", "designated", "permissive"}:
            return False
    return access not in DENIED or (allow_private and access == "private")


def _speed(tags: dict, mode: str, walk_kph=WALK_KPH) -> tuple[float, bool]:
    if mode == "walk":
        return (min(STEPS_KPH, walk_kph) if tags.get("highway") == "steps" else walk_kph), False
    raw = str(tags.get("maxspeed", ""))
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(mph|km/h|kph)?\s*", raw)
    if match:
        speed = float(match.group(1)) * (KM_PER_MILE if match.group(2) == "mph" else 1)
        if 0 < speed <= 150:
            return speed, False
    return DRIVE_SPEEDS_KPH[tags["highway"]], True


def build_road_graph(osm: dict, mode: str, *, restricted_areas=None, walk_kph=WALK_KPH,
                     connected_snap=False) -> RoadGraph:
    """Build directed drive or walk weights, combining duplicate edges by min.

    OSM turn restrictions, traffic/signal delays and node barriers are not
    modeled. Drive uses posted speeds where parseable and declared defaults
    otherwise. Walking ignores motor-vehicle one-way tags. With restricted
    areas, private roads outside them are exit-only: a trip can start on one
    and leave, but never enter one.

    With ``connected_snap``, points prefer roads that belong to a real
    network over cut-off fragments such as a gated driveway or a parking
    loop whose only link is a one-way exit. See ``connected_snap_nodes``.
    """
    if mode not in {"drive", "walk"}:
        raise ValueError("Road graph mode must be drive or walk")
    if not np.isfinite(walk_kph) or walk_kph <= 0:
        raise ValueError("Walking speed must be finite and positive")
    coordinates = {e["id"]: (e["lat"], e["lon"]) for e in osm["elements"] if e.get("type") == "node"}
    edge_records = []
    defaults = 0
    accepted_ways = 0
    for way in osm["elements"]:
        tags = way.get("tags", {})
        if way.get("type") != "way" or not _allowed(tags, mode, allow_private=restricted_areas is not None):
            continue
        accepted_ways += 1
        speed, used_default = _speed(tags, mode, walk_kph)
        private = not _allowed(tags, mode)
        defaults += used_default
        one = tags.get("oneway:foot", "no") if mode == "walk" else tags.get("oneway", "yes" if tags.get("junction") == "roundabout" or tags.get("highway") == "motorway" else "no")
        for left, right in zip(way["nodes"][:-1], way["nodes"][1:]):
            if left not in coordinates or right not in coordinates:
                raise ValueError("OSM extract is missing a referenced road node")
            if left == right:
                continue
            if one != "-1":
                edge_records.append((left, right, speed, private))
            if one not in {"yes", "1", "true"}:
                edge_records.append((right, left, speed, private))
    if not edge_records:
        raise ValueError(f"No usable {mode} edges")
    edges = pd.DataFrame(edge_records, columns=["from_id", "to_id", "speed_kph", "private"])
    ids = np.unique(edges[["from_id", "to_id"]].to_numpy())
    index = {value: i for i, value in enumerate(ids)}
    nodes = pd.DataFrame([coordinates[i] for i in ids], columns=["latitude", "longitude"])
    nodes["node_id"] = ids
    from_index = edges.from_id.map(index).to_numpy()
    to_index = edges.to_id.map(index).to_numpy()
    coords = np.radians(nodes[["latitude", "longitude"]].to_numpy())
    a, b = coords[from_index], coords[to_index]
    chord = np.sin((a[:, 0]-b[:, 0])/2)**2 + np.cos(a[:, 0])*np.cos(b[:, 0])*np.sin((a[:, 1]-b[:, 1])/2)**2
    length = 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(chord, 0, 1)))
    if restricted_areas is not None:
        from .dashboard_sources import point_membership

        nodes["restricted_area"] = point_membership(nodes, restricted_areas)
        areas = nodes.restricted_area.fillna("").to_numpy()
        start_area, end_area = areas[from_index], areas[to_index]
        inside, ends_inside = start_area != "", end_area != ""
        same_area = start_area == end_area
        # An origin can stay in its own installation or exit to the public
        # network. Edges into an installation or directly into another one
        # are absent.
        private = edges.private.to_numpy()
        installation_rules = (same_area | (inside & ~ends_inside)) & (~private | inside)
        # Private roads outside installations (gated neighborhoods, private
        # housing, driveways) are exit-only: residents can leave on them, but
        # no trip enters them from the island's public network or cuts through
        # them. The island network is the largest connected piece of public
        # roads; a private edge may be used unless it starts on that network.
        # Streets inside a gate are often tagged public while only the gate
        # road is private, so "behind the gate" means "off the island network".
        public = ~private & ~inside & ~ends_inside
        public_roads = csr_matrix((np.ones(int(public.sum())), (from_index[public], to_index[public])),
                                  shape=(len(nodes), len(nodes)))
        _, piece = connected_components(public_roads, directed=True, connection="weak")
        touched = np.zeros(len(nodes), dtype=bool)
        touched[from_index[public]] = touched[to_index[public]] = True
        island = touched & (piece == np.bincount(piece[touched]).argmax())
        private_exit = private & ~inside & ~ends_inside & ~island[from_index]
        allowed = installation_rules | private_exit
        edges["exit"] = inside & ~ends_inside
    else:
        allowed = np.ones(len(edges), dtype=bool)
        edges["exit"] = False
    edges["minutes"] = np.maximum(length / edges.speed_kph.to_numpy() * 60, 1e-8)
    edges["from_index"] = from_index
    edges["to_index"] = to_index
    grouped = edges.loc[allowed].groupby(["from_index", "to_index", "exit"], as_index=False).minutes.min()
    size = (len(nodes), len(nodes))
    weights = csr_matrix((grouped.minutes, (grouped.from_index, grouped.to_index)), shape=size)
    exit_edges = None
    if restricted_areas is not None:
        exits = grouped.loc[grouped.exit]
        exit_edges = csr_matrix((np.ones(len(exits)), (exits.from_index, exits.to_index)), shape=size)
        used = np.union1d(grouped.from_index, grouped.to_index)
        # Private ways outside the modeled areas may leave orphan nodes.
        # Remove them before using nearest-node connectors.
        nodes = nodes.iloc[used].reset_index(drop=True)
        weights = weights[used][:, used]
        exit_edges = exit_edges[used][:, used]
    snap_nodes = None
    if connected_snap:
        areas = (nodes.restricted_area.fillna("").to_numpy() if restricted_areas is not None
                 else np.full(len(nodes), "", dtype=object))
        snap_nodes = connected_snap_nodes(weights, areas)
    return RoadGraph(nodes, weights, mode, {
        "mode": mode, "nodes": len(nodes), "directed_edges": len(grouped),
        "snap_to": (f"nearest node in a strongly connected road piece of at least {MIN_SNAP_COMPONENT_NODES} nodes "
                    "(or the largest piece in its area) that can reach a piece of the whole network of at least "
                    f"{MIN_NETWORK_NODES} nodes; nearest node if none is within the snap limit"
                    if connected_snap else "nearest node"),
        "nodes_excluded_from_snapping": int((~snap_nodes).sum()) if connected_snap else 0,
        "ways": accepted_ways, "ways_using_default_drive_speed": defaults,
        "drive_defaults_kph": DRIVE_SPEEDS_KPH if mode == "drive" else None,
        "walk_speed_kph": walk_kph, "steps_speed_kph": min(STEPS_KPH, walk_kph),
        "restricted_area_exit_edges": int(grouped.exit.sum()),
        "limitations": "Nearest-node connectors; no turn restrictions, signals, congestion, node barriers or wheelchair profile",
    }, restricted_areas, exit_edges, walk_kph, snap_nodes=snap_nodes)


MIN_SNAP_COMPONENT_NODES = 100
MIN_NETWORK_NODES = 1000


def connected_snap_nodes(weights, areas, min_nodes=MIN_SNAP_COMPONENT_NODES, network_nodes=MIN_NETWORK_NODES):
    """Nodes in a strongly connected piece of their area's own roads with at least ``min_nodes`` nodes.

    The largest piece in each area always qualifies. Edges between areas are
    ignored, so an installation's roads are judged on their own and the public
    network without them. The island network is not one piece: walking routes
    between Honolulu and Central Oʻahu connect only through exit-only base
    roads, and a few real neighborhoods sit behind closed private roads. Those
    pieces have hundreds or thousands of nodes. Snapping faults come from
    fragments of a few dozen nodes or fewer.
    """
    areas = np.asarray(areas, dtype=object)
    edges = weights.tocoo()
    inside = areas[edges.row] == areas[edges.col]
    internal = csr_matrix((edges.data[inside], (edges.row[inside], edges.col[inside])), shape=weights.shape)
    _, labels = connected_components(internal, directed=True, connection="strong")
    sizes = np.bincount(labels)
    keep = sizes[labels] >= min_nodes
    for area in np.unique(areas):
        members = np.flatnonzero(areas == area)
        keep[members] |= labels[members] == np.bincount(labels[members]).argmax()
    return keep & reaches_large_network(weights, network_nodes)


def reaches_large_network(weights, min_nodes=MIN_NETWORK_NODES):
    """Nodes with a path to a strongly connected piece of the whole graph of at least ``min_nodes`` nodes.

    A private complex mapped without its link to a public street is a closed
    piece of a hundred or more nodes: large enough for the area rule, but a
    block placed there could never leave it.
    """
    _, labels = connected_components(weights, directed=True, connection="strong")
    sizes = np.bincount(labels)
    large = np.flatnonzero(sizes[labels] >= min(min_nodes, sizes.max()))
    found = dijkstra(weights.T.tocsr(), indices=large, min_only=True, unweighted=True)
    return np.isfinite(found)


def _unit_xyz(coordinates):
    rad = np.radians(np.asarray(coordinates, dtype=float))
    return np.column_stack([np.cos(rad[:, 0])*np.cos(rad[:, 1]),
                            np.cos(rad[:, 0])*np.sin(rad[:, 1]), np.sin(rad[:, 0])])


def snap_points(graph: RoadGraph, points: pd.DataFrame, max_snap_km: float = .5):
    if not np.isfinite(max_snap_km) or max_snap_km <= 0:
        raise ValueError("max_snap_km must be finite and positive")
    coords = points[["latitude", "longitude"]].to_numpy(dtype=float)
    haversine_km(coords, np.empty((0, 2)))  # validate degrees and finite values
    if graph.restricted_areas is None:
        origin_areas = np.full(len(points), "", dtype=object)
        node_areas = np.full(len(graph.nodes), "", dtype=object)
    else:
        from .dashboard_sources import point_membership

        origin_areas = point_membership(points, graph.restricted_areas).fillna("").to_numpy()
        node_areas = graph.nodes.restricted_area.fillna("").to_numpy()
    nearest = np.zeros(len(points), dtype=int)
    distances = np.full(len(points), np.nan)
    node_xyz = _unit_xyz(graph.nodes[["latitude", "longitude"]])
    point_xyz = _unit_xyz(coords)
    for area in np.unique(origin_areas):
        in_area = node_areas == area
        indexes = np.flatnonzero(in_area)
        if not len(indexes):
            continue
        mask = origin_areas == area
        chord, found = cKDTree(node_xyz[indexes]).query(point_xyz[mask])
        nearest[mask] = indexes[found]
        distances[mask] = 2 * EARTH_RADIUS_KM * np.arcsin(np.clip(chord / 2, 0, 1))
        preferred = np.flatnonzero(in_area & graph.snap_nodes) if graph.snap_nodes is not None else indexes
        if len(preferred) and len(preferred) < len(indexes):
            # Prefer a connected road within the snap limit; otherwise keep the nearest node.
            chord, found = cKDTree(node_xyz[preferred]).query(point_xyz[mask])
            km = 2 * EARTH_RADIUS_KM * np.arcsin(np.clip(chord / 2, 0, 1))
            use = km <= max_snap_km
            rows = np.flatnonzero(mask)[use]
            nearest[rows] = preferred[found[use]]
            distances[rows] = km[use]
    return nearest, distances, distances <= max_snap_km


def _node_routes(graph: RoadGraph, from_nodes, to_nodes, limit=np.inf, batch_size=16, reverse=False):
    if reverse:
        reversed_graph = replace(graph, weights=graph.weights.T.tocsr())
        return _node_routes(reversed_graph, to_nodes, from_nodes, limit, batch_size).T
    from_nodes = np.asarray(from_nodes, dtype=int)
    to_nodes = np.asarray(to_nodes, dtype=int)
    unique, inverse = np.unique(from_nodes, return_inverse=True)
    result = np.empty((len(unique), len(to_nodes)), dtype=float)
    for start in range(0, len(unique), batch_size):
        values = dijkstra(graph.weights, directed=True, indices=unique[start:start+batch_size], limit=limit)
        result[start:start+batch_size] = values[:, to_nodes]
    return result[inverse]


def road_travel_matrix(graph: RoadGraph, origins: pd.DataFrame, destinations: pd.DataFrame,
                       *, max_snap_km=.5, horizon_minutes=90.0, reverse=False):
    """Return minutes plus snap diagnostics; endpoints use walking connectors."""
    onodes, odist, ovalid = snap_points(graph, origins, max_snap_km)
    dnodes, ddist, dvalid = snap_points(graph, destinations, max_snap_km)
    values = _node_routes(graph, onodes, dnodes, limit=horizon_minutes, reverse=reverse)
    values += (odist[:, None] + ddist[None, :]) / graph.connector_speed_kph * 60
    # An origin at exactly the destination has zero travel, not two connectors.
    if graph.restricted_areas is None:
        same_place = haversine_km(origins[["latitude", "longitude"]], destinations[["latitude", "longitude"]]) < 1e-8
    else:
        same_place = ((origins.latitude.to_numpy()[:, None] == destinations.latitude.to_numpy())
                      & (origins.longitude.to_numpy()[:, None] == destinations.longitude.to_numpy()))
    values[same_place] = 0
    values[values > horizon_minutes] = np.inf
    values[~ovalid, :] = np.nan
    values[:, ~dvalid] = np.nan
    return values, {"origin_snap_km": odist.tolist(), "destination_snap_km": ddist.tolist(),
                    "unmatched_origin_count": int((~ovalid).sum()), "unmatched_destination_count": int((~dvalid).sum()),
                    "max_snap_km": max_snap_km, "journey_horizon_minutes": horizon_minutes,
                    "connector_speed_kph": graph.connector_speed_kph}


def parse_gtfs_time(value: str) -> int:
    """Seconds since service-day midnight; GTFS permits hours greater than 23."""
    match = re.fullmatch(r"(\d{1,3}):(\d{2}):(\d{2})", str(value))
    if not match or int(match.group(2)) >= 60 or int(match.group(3)) >= 60:
        raise ValueError(f"Invalid GTFS time: {value}")
    h, m, s = map(int, match.groups())
    return 3600*h + 60*m + s


def active_services(calendar: pd.DataFrame, exceptions: pd.DataFrame, service_date: str) -> set:
    day = date.fromisoformat(service_date)
    key = day.strftime("%Y%m%d")
    weekday = day.strftime("%A").lower()
    active = set()
    if not calendar.empty:
        mask = calendar.start_date.le(key) & calendar.end_date.ge(key) & calendar[weekday].eq("1")
        active.update(calendar.loc[mask, "service_id"])
    if not exceptions.empty:
        rows = exceptions.loc[exceptions.date.eq(key)]
        active.difference_update(rows.loc[rows.exception_type.eq("2"), "service_id"])
        active.update(rows.loc[rows.exception_type.eq("1"), "service_id"])
    return active


def load_bus_connections(path: Path, service_date: str, departure_time: str,
                         horizon_minutes: float = 90):
    """Read dated bus connections; reject unsupported timetable constructs.

    Actual cached TheBus feed has no frequencies, transfer restrictions or
    missing intermediate times. Such a future feed fails explicitly instead
    of silently discarding routing semantics.
    """
    with ZipFile(path) as archive:
        def read(name):
            return pd.read_csv(archive.open(name), dtype=str).fillna("") if name in archive.namelist() else pd.DataFrame()
        for optional in ("frequencies.txt", "transfers.txt"):
            if not read(optional).empty:
                raise ValueError(f"This router requires explicit support for {optional}; supply a validated external travel matrix")
        calendar, exceptions = read("calendar.txt"), read("calendar_dates.txt")
        services = active_services(calendar, exceptions, service_date)
        if not services:
            raise ValueError(f"No GTFS service on {service_date}; choose a date within the cached feed")
        agency = read("agency.txt")
        if not agency.agency_timezone.eq("Pacific/Honolulu").all():
            raise ValueError("GTFS timezone must be Pacific/Honolulu")
        routes = read("routes.txt")
        bus_routes = set(routes.loc[routes.route_type.eq("3"), "route_id"])
        trips = read("trips.txt")
        trips = trips.loc[trips.service_id.isin(services) & trips.route_id.isin(bus_routes)]
        times = read("stop_times.txt")
        times = times.loc[times.trip_id.isin(trips.trip_id)].copy()
        if times.empty:
            raise ValueError("No scheduled bus stop times for requested day")
        if times.arrival_time.eq("").any() or times.departure_time.eq("").any():
            raise ValueError("GTFS missing stop times need interpolation before routing")
        times["arrival_seconds"] = times.arrival_time.map(parse_gtfs_time)
        times["departure_seconds"] = times.departure_time.map(parse_gtfs_time)
        times["stop_sequence"] = pd.to_numeric(times.stop_sequence, errors="raise")
        times = times.sort_values(["trip_id", "stop_sequence"])
        for col in ("pickup_type", "drop_off_type"):
            if col not in times:
                times[col] = "0"
            times[col] = times[col].replace("", "0")
        grouped = times.groupby("trip_id", sort=False)
        times["to_stop_id"] = grouped.stop_id.shift(-1)
        times["to_arrival"] = grouped.arrival_seconds.shift(-1)
        times["to_dropoff"] = grouped.drop_off_type.shift(-1)
        start = parse_gtfs_time(departure_time)
        finish = start + horizon_minutes * 60
        connections = times.loc[times.to_stop_id.notna() & times.departure_seconds.ge(start)
                                & times.departure_seconds.le(finish)].copy()
        if (connections.to_arrival < connections.departure_seconds).any():
            raise ValueError("GTFS has non-monotonic connection times")
        connections = connections.rename(columns={"stop_id": "from_stop_id", "departure_seconds": "departure_seconds",
                                                  "to_arrival": "arrival_seconds_to"})
        connections["can_board"] = connections.pickup_type.eq("0")
        connections["can_alight"] = connections.to_dropoff.eq("0")
        connections = connections[["trip_id", "from_stop_id", "to_stop_id", "departure_seconds",
                                   "arrival_seconds_to", "can_board", "can_alight", "stop_sequence"]].sort_values(
                                       ["departure_seconds", "trip_id", "stop_sequence"], kind="stable")
        stops = read("stops.txt")
        used = set(connections.from_stop_id) | set(connections.to_stop_id)
        stops = stops.loc[stops.stop_id.isin(used)].copy().reset_index(drop=True)
        stops["latitude"] = pd.to_numeric(stops.stop_lat, errors="raise")
        stops["longitude"] = pd.to_numeric(stops.stop_lon, errors="raise")
        feed = read("feed_info.txt")
    return stops, connections, {"service_date": service_date, "departure_time": departure_time,
                                "timezone": "Pacific/Honolulu", "connection_count": len(connections),
                                "bus_only": True, "feed_info": feed.to_dict("records")}


def scan_connections(connections: pd.DataFrame, stop_ids: list[str], initial_access_seconds: np.ndarray,
                     transfer_walk_seconds: np.ndarray, *, departure_seconds: int,
                     horizon_seconds: float, transfer_buffer_seconds: float = 120):
    """Earliest stop arrivals for many origins using sorted scheduled connections.

    Initial access includes walking from the origin. A transfer buffer is
    required when boarding, but staying aboard the same trip incurs no buffer.
    Transfer footpaths are network walks with a short maximum duration.
    """
    access = np.asarray(initial_access_seconds, dtype=float)
    footpaths = np.asarray(transfer_walk_seconds, dtype=float)
    if access.ndim != 2 or access.shape[1] != len(stop_ids) or footpaths.shape != (len(stop_ids), len(stop_ids)):
        raise ValueError("Transit access/footpath matrix dimensions do not match stops")
    if np.isnan(access).any() or np.isnan(footpaths).any() or (access < 0).any() or (footpaths < 0).any():
        raise ValueError("Transit routing expects nonnegative seconds or infinity")
    if not np.isfinite(horizon_seconds) or horizon_seconds <= 0:
        raise ValueError("Transit horizon must be positive and finite")
    if not np.isfinite(transfer_buffer_seconds) or transfer_buffer_seconds < 0:
        raise ValueError("Transfer buffer must be nonnegative and finite")
    if not connections.departure_seconds.is_monotonic_increasing:
        raise ValueError("Connections must be sorted by departure time")
    if (connections.arrival_seconds_to < connections.departure_seconds).any():
        raise ValueError("Connections cannot arrive before departure")
    connections = connections.copy()
    if "stop_sequence" not in connections:
        # Callers with zero-duration ties must preserve the actual stop order.
        # The official GTFS loader supplies stop_sequence explicitly.
        connections["stop_sequence"] = connections.groupby("trip_id", sort=False).cumcount()
    arrivals = departure_seconds + access.copy()
    index = {value: i for i, value in enumerate(stop_ids)}
    trip_index = {value: i for i, value in enumerate(connections.trip_id.unique())}
    boarded_at = np.full((access.shape[0], len(trip_index)), np.inf)
    finish = departure_seconds + horizon_seconds
    neighbors = [np.flatnonzero(np.isfinite(footpaths[i]) & (np.arange(len(stop_ids)) != i)) for i in range(len(stop_ids))]
    def relax(row):
        u, v, trip = index[row.from_stop_id], index[row.to_stop_id], trip_index[row.trip_id]
        can_reach = boarded_at[:, trip] <= row.stop_sequence
        changed = False
        if row.can_board:
            boarding = arrivals[:, u] + transfer_buffer_seconds <= row.departure_seconds
            can_reach |= boarding
            new_positions = np.minimum(boarded_at[:, trip], np.where(boarding, row.stop_sequence, np.inf))
            changed = bool((new_positions < boarded_at[:, trip]).any())
            boarded_at[:, trip] = new_positions
        if not row.can_alight or row.arrival_seconds_to > finish:
            return changed
        improved = np.flatnonzero(can_reach & (row.arrival_seconds_to < arrivals[:, v]))
        if not len(improved):
            return changed
        arrivals[improved, v] = row.arrival_seconds_to
        adjacent = neighbors[v]
        if len(adjacent):
            proposed = row.arrival_seconds_to + footpaths[v, adjacent]
            arrivals[np.ix_(improved, adjacent)] = np.minimum(arrivals[np.ix_(improved, adjacent)], proposed[None, :])
        return True

    for departure, rows in groupby(connections.itertuples(index=False), key=lambda r: r.departure_seconds):
        if departure > finish:
            break
        batch = list(rows)
        # GTFS can contain consecutive stops with identical timestamps. Resolve
        # all zero-duration connections at one timestamp to a fixed point so
        # file order, trip IDs, or a zero transfer buffer cannot lose a journey.
        zero_duration = any(row.arrival_seconds_to == departure for row in batch)
        while True:
            changed = False
            for row in batch:
                changed |= relax(row)
            if not zero_duration or not changed:
                break
    arrivals[arrivals > finish] = np.inf
    return arrivals


def bus_travel_matrix(graph: RoadGraph, gtfs_path: Path, origins: pd.DataFrame,
                      destinations: pd.DataFrame, *, service_date="2026-11-24",
                      departure_time="10:00:00", max_journey_minutes=90,
                      max_walk_minutes=20, max_snap_km=.5, transfer_walk_minutes=5,
                      transfer_buffer_minutes=2):
    if graph.mode != "walk":
        raise ValueError("Bus access requires a walking graph")
    stops, connections, metadata = load_bus_connections(gtfs_path, service_date, departure_time, max_journey_minutes)
    onodes, odist, ovalid = snap_points(graph, origins, max_snap_km)
    dnodes, ddist, dvalid = snap_points(graph, destinations, max_snap_km)
    snodes, sdist, svalid = snap_points(graph, stops, max_snap_km)
    metadata["unmatched_gtfs_stop_count"] = int((~svalid).sum())
    # Stops without usable connectors cannot be boarded/alighted. Keeping their
    # timetable connections still permits staying aboard through those stops.
    access = _node_routes(graph, onodes, snodes, limit=max_walk_minutes)
    access += (odist[:, None] + sdist[None, :]) / WALK_KPH * 60
    access[(access > max_walk_minutes) | (~ovalid[:, None]) | (~svalid[None, :])] = np.inf
    egress = _node_routes(graph, snodes, dnodes, limit=max_walk_minutes)
    egress += (sdist[:, None] + ddist[None, :]) / WALK_KPH * 60
    egress[(egress > max_walk_minutes) | (~svalid[:, None]) | (~dvalid[None, :])] = np.inf
    footpaths = _node_routes(graph, snodes, snodes, limit=transfer_walk_minutes)
    footpaths += (sdist[:, None] + sdist[None, :]) / WALK_KPH * 60
    footpaths[(footpaths > transfer_walk_minutes) | (~svalid[:, None]) | (~svalid[None, :])] = np.inf
    np.fill_diagonal(footpaths, 0)
    start = parse_gtfs_time(departure_time)
    arrival = scan_connections(connections, stops.stop_id.tolist(), access * 60, footpaths * 60,
                               departure_seconds=start, horizon_seconds=max_journey_minutes * 60,
                               transfer_buffer_seconds=transfer_buffer_minutes * 60)
    # Include direct walking as a fallback: this is public-transit-or-walk access.
    best, diagnostics = road_travel_matrix(graph, origins, destinations, max_snap_km=max_snap_km,
                                          horizon_minutes=max_walk_minutes)
    for j in range(len(destinations)):
        by_bus = np.min((arrival-start)/60 + egress[:, j][None, :], axis=1)
        best[:, j] = np.minimum(best[:, j], by_bus)
    best[best > max_journey_minutes] = np.inf
    best[~ovalid, :] = np.nan
    best[:, ~dvalid] = np.nan
    metadata.update(diagnostics)
    metadata.update({"journey_horizon_minutes": max_journey_minutes,
                     "max_access_egress_walk_minutes_each": max_walk_minutes,
                     "max_transfer_walk_minutes_each": transfer_walk_minutes,
                     "boarding_buffer_minutes": transfer_buffer_minutes,
                     "interpretation": "Scheduled bus or direct walk at a single departure; walking fallback limited to access/egress walking cap",
                     "limitations": "No real-time delays, fares, wheelchair routing, guaranteed transfers or maximum transfer count"})
    return best, metadata


def build_travel_matrices(repo_root: str | Path, origins: pd.DataFrame, destinations: pd.DataFrame,
                          modes=("drive", "walk", "bus"), *, service_date="2026-11-24",
                          departure_time="10:00:00", max_journey_minutes=90,
                          max_walk_minutes=20, max_snap_km=.5):
    """Return ``({mode: DataFrame(minutes)}, metadata)`` entirely from cache.

    Origin/destination IDs must be unique. Matrix index and columns preserve
    input order. NaN marks an unmatched snap; infinity means no computed route
    within the configured horizon. Snap diagnostics align with the same order.
    All inputs must lie on Oʻahu; the source bounding box covers Oʻahu only.
    """
    modes = tuple(modes)
    if not modes or not set(modes).issubset({"drive", "walk", "bus"}):
        raise ValueError("Choose drive, walk and/or bus")
    for frame, id_column in [(origins, "origin_id"), (destinations, "destination_id")]:
        if not {id_column, "latitude", "longitude"}.issubset(frame):
            raise ValueError(f"Missing {id_column} or coordinate columns")
        if frame.empty or frame[id_column].isna().any() or frame[id_column].astype(str).duplicated().any():
            raise ValueError(f"{id_column} must be nonempty, nonmissing and unique")
        if not (frame.latitude.between(21.20, 21.75) & frame.longitude.between(-158.32, -157.60)).all():
            raise ValueError("Routing extract covers Oʻahu only; filter points to the source bounding box")
    for value in (max_journey_minutes, max_walk_minutes, max_snap_km):
        if not np.isfinite(value) or value <= 0:
            raise ValueError("Routing limits must be positive and finite")
    needed = SOURCE_NAMES if "bus" in modes else SOURCE_NAMES[:1]
    manifest = validate_routing_cache(repo_root, needed)
    raw = Path(repo_root) / "data" / "raw" / "rq45_routing"
    osm = _validate_osm(gzip.decompress((raw / SOURCE_NAMES[0]).read_bytes()))
    graphs = {mode: build_road_graph(osm, mode) for mode in {"walk" if m == "bus" else m for m in modes}}
    matrices, metadata = {}, {"sources": {name: manifest[name] for name in needed}, "modes": {},
                              "origin_ids": origins.origin_id.astype(str).tolist(),
                              "destination_ids": destinations.destination_id.astype(str).tolist()}
    for mode in modes:
        if mode == "bus":
            values, details = bus_travel_matrix(graphs["walk"], raw / SOURCE_NAMES[1], origins, destinations,
                                                service_date=service_date, departure_time=departure_time,
                                                max_journey_minutes=max_journey_minutes,
                                                max_walk_minutes=max_walk_minutes, max_snap_km=max_snap_km)
            details["graph"] = graphs["walk"].metadata
        else:
            values, details = road_travel_matrix(graphs[mode], origins, destinations,
                                                 max_snap_km=max_snap_km, horizon_minutes=max_journey_minutes)
            details["graph"] = graphs[mode].metadata
        matrices[mode] = pd.DataFrame(values, index=origins.origin_id.astype(str), columns=destinations.destination_id.astype(str))
        metadata["modes"][mode] = details
    return matrices, metadata


def load_external_travel_matrix(path: str | Path, origin_ids, destination_ids, mode: str,
                                metadata_path: str | Path):
    """Strict long-form import for independently validated routing engines.

    Required columns: origin_id,destination_id,mode,travel_minutes,status.
    Status is ok, unreachable, or unknown. Every requested pair is required;
    missing rows cannot silently turn into zero reach. Bus metadata must record
    its local departure timestamp and timezone.
    """
    metadata = json.loads(Path(metadata_path).read_text())
    if not metadata.get("source") or not metadata.get("method"):
        raise ValueError("External travel metadata needs source and method")
    if mode in {"bus", "transit"} and (not metadata.get("departure_datetime") or not metadata.get("timezone")):
        raise ValueError("Transit metadata needs departure_datetime and timezone")
    table = pd.read_csv(path, dtype={"origin_id": str, "destination_id": str})
    required = {"origin_id", "destination_id", "mode", "travel_minutes", "status"}
    if not required.issubset(table):
        raise ValueError("External travel table lacks required columns")
    table = table.loc[table["mode"].eq(mode)].copy()
    origins, destinations = list(map(str, origin_ids)), list(map(str, destination_ids))
    if len(origins) != len(set(origins)) or len(destinations) != len(set(destinations)):
        raise ValueError("Requested origin/destination IDs must be unique")
    table = table.loc[table.origin_id.isin(origins) & table.destination_id.isin(destinations)]
    if table.duplicated(["origin_id", "destination_id"]).any() or len(table) != len(origins)*len(destinations):
        raise ValueError("External travel table has duplicate or missing requested pairs")
    if not table.status.isin(["ok", "unreachable", "unknown"]).all():
        raise ValueError("Unknown routing status")
    values = pd.to_numeric(table.travel_minutes, errors="coerce")
    ok = table.status.eq("ok")
    if not np.isfinite(values[ok]).all() or (values[ok] < 0).any():
        raise ValueError("Successful routes require finite nonnegative minutes")
    table["travel_minutes"] = values.where(ok, np.where(table.status.eq("unreachable"), np.inf, np.nan))
    matrix = table.pivot(index="origin_id", columns="destination_id", values="travel_minutes").reindex(index=origins, columns=destinations)
    return matrix, metadata
