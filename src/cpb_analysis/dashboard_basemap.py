"""Static base layers for the Oʻahu access map: place names and major roads.

Both come from archived OpenStreetMap extracts (© OpenStreetMap contributors, ODbL),
so the dashboard needs no map service at runtime.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

from shapely.geometry import LineString, MultiLineString, mapping, shape
from shapely.ops import linemerge

PLACES = "data/raw/basemap/oahu_places.json.gz"
HIGHWAYS = "data/raw/rq45_routing/oahu_highways.json.gz"
# Rank 0 is drawn first and wins label collisions. minzoom keeps small places
# off the island-wide view.
PLACE_RANKS = {"city": (0, 8), "town": (1, 8), "village": (2, 9), "suburb": (3, 10.5), "quarter": (3, 10.5),
               "neighbourhood": (4, 12), "hamlet": (4, 11.5)}
ROAD_CLASSES = {"motorway": ("major", 0), "trunk": ("major", 0), "primary": ("minor", 10.5)}
SIMPLIFY_DEGREES = .00012
# OSM spells some places without the ʻokina or kahakō. Use the Hawaiian
# spelling (Hawaiian Dictionary / Board on Geographic Names). Keep English
# names, such as Pearl City, as they are.
HAWAIIAN_SPELLINGS = {
    "Aiea": "ʻAiea", "Ewa Beach": "ʻEwa Beach", "Halawa Valley": "Hālawa Valley", "Kakaako Waterfront": "Kakaʻako Waterfront",
    "Kapalama": "Kapālama", "Laie": "Lāʻie", "Moiliili": "Mōʻiliʻili", "Pawaa": "Pāwaʻa",
    "Waialae–Kahala": "Waiʻalae–Kāhala", "Waimanalo": "Waimānalo", "Waipio": "Waipiʻo",
}


def hawaiian_name(name: str) -> str:
    """The Hawaiian spelling of a place name, with the ʻokina as U+02BB rather than a quotation mark."""
    name = HAWAIIAN_SPELLINGS.get(name, name)
    return name.replace("\u2018", "\u02bb").replace("\u2019", "\u02bb")
GRID = 5


def _round(geometry):
    def coords(line):
        return [[round(x, GRID), round(y, GRID)] for x, y in line.coords]
    if isinstance(geometry, LineString):
        return {"type": "LineString", "coordinates": coords(geometry)}
    return {"type": "MultiLineString", "coordinates": [coords(line) for line in geometry.geoms]}


def place_features(osm: dict, bounds=(-158.32, 21.20, -157.60, 21.75)):
    """Named OSM place nodes on Oʻahu, ranked for label priority."""
    west, south, east, north = bounds
    features, seen = [], set()
    for element in osm["elements"]:
        tags = element.get("tags", {})
        name, kind = hawaiian_name(tags.get("name") or ""), tags.get("place")
        if element.get("type") != "node" or not name or kind not in PLACE_RANKS:
            continue
        lon, lat = element["lon"], element["lat"]
        if not (west <= lon <= east and south <= lat <= north) or name in seen:
            continue
        seen.add(name)
        rank, minzoom = PLACE_RANKS[kind]
        features.append({"type": "Feature", "id": element["id"],
                         "geometry": {"type": "Point", "coordinates": [round(lon, GRID), round(lat, GRID)]},
                         "properties": {"name": name, "kind": kind, "rank": rank, "minzoom": minzoom}})
    features.sort(key=lambda feature: (feature["properties"]["rank"], feature["properties"]["name"]))
    return features


def road_features(osm: dict):
    """Motorways and trunk roads as one merged, simplified line per class; primary roads for close zooms."""
    nodes = {element["id"]: (element["lon"], element["lat"]) for element in osm["elements"] if element.get("type") == "node"}
    lines = {}
    for element in osm["elements"]:
        if element.get("type") != "way":
            continue
        road = ROAD_CLASSES.get(element.get("tags", {}).get("highway"))
        points = [nodes[node] for node in element.get("nodes", []) if node in nodes]
        if road and len(points) > 1:
            lines.setdefault(road, []).append(LineString(points))
    features = []
    for (kind, minzoom), parts in sorted(lines.items()):
        merged = linemerge(MultiLineString(parts)).simplify(SIMPLIFY_DEGREES, preserve_topology=False)
        features.append({"type": "Feature", "geometry": _round(merged), "properties": {"kind": kind, "minzoom": minzoom}})
    return features


def _read(root: Path, name: str) -> dict:
    return json.loads(gzip.decompress((root / name).read_bytes()))


def build_basemap(root):
    root = Path(root).resolve()
    output = root / "dashboard/data"
    places = place_features(_read(root, PLACES))
    roads = road_features(_read(root, HIGHWAYS))
    for name, features in (("places.geojson", places), ("roads.geojson", roads)):
        (output / name).write_text(json.dumps({"type": "FeatureCollection", "features": features},
                                              ensure_ascii=False, separators=(",", ":")))
    print(f"Wrote {len(places)} place names and {len(roads)} road layers to {output}", flush=True)
    return places, roads
