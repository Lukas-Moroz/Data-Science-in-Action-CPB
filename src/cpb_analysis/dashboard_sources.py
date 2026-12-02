"""Verified local source snapshots for the Oʻahu access dashboard."""
from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pandas as pd
import shapefile
from shapely import STRtree, make_valid, points
from shapely.geometry import shape

from .data import _ssl_context
from .need import _digest

COUNTY = "15003"
TIGER = "https://www2.census.gov/geo/tiger"
PL_NAME = "hi2020.pl.zip"
PL_URL = ("https://www2.census.gov/programs-surveys/decennial/2020/data/"
          "01-Redistricting_File--PL_94-171/Hawaii/" + PL_NAME)
BLOCK_NAME = "tl_2020_15_tabblock20.zip"
PLACE_NAME = "tl_2024_15_place.zip"
MILITARY_NAME = "tl_2024_us_mil.zip"
GEOGRAPHY_SOURCES = {
    PL_NAME: PL_URL,
    BLOCK_NAME: f"{TIGER}/TIGER2020/TABBLOCK20/{BLOCK_NAME}",
    PLACE_NAME: f"{TIGER}/TIGER2024/PLACE/{PLACE_NAME}",
    MILITARY_NAME: f"{TIGER}/TIGER2024/MIL/{MILITARY_NAME}",
}
GEO_DIR = Path("data/raw/access_geography")
PRINCIPAL_PLACE = "1571550"
METRO = "46520"
DELINEATION_URL = ("https://www.census.gov/geographies/reference-files/time-series/"
                   "demo/metro-micro/delineation-files.html")
FFIEC_PAGE = "https://www.ffiec.gov/data/census/flat-files"
FFIEC_NAME = "CensusFlatFile2026.zip"
FFIEC_URL = ("https://www.ffiec.gov/sites/default/files/data/cra/flat-files/" + FFIEC_NAME)
FFIEC_DIR = Path("data/raw/ffiec")
FFIEC_TEXT = "CensusFlatFile2026.txt"
FFIEC_INCOME = {"0": "unknown", "1": "low", "2": "moderate", "3": "middle", "4": "upper"}


def manifest_entry(raw, name):
    path = raw / "manifest.json"
    return json.loads(path.read_text()).get(name) if path.exists() else None


def checked_source(raw, name, url):
    path = raw / name
    entry = manifest_entry(raw, name)
    if not path.exists() or entry is None:
        raise FileNotFoundError(f"Missing source or manifest entry at {path}. Download {url}, "
                                "place the unmodified file there and rerun download to register it.")
    if path.stat().st_size != entry["bytes"] or _digest(path) != entry["sha256"]:
        raise ValueError(f"Source checksum or size mismatch: {path}")
    return path


def register_source(raw, name, url, *, retrieved_at=None, **metadata):
    path = raw / name
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    manifest[name] = {
        "url": url, "retrieved_at_utc": retrieved_at,
        "registered_at_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": path.stat().st_size, "sha256": _digest(path), **metadata,
    }
    temporary = manifest_path.with_suffix(".json.part")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    temporary.replace(manifest_path)


def _fetch(url):
    request = Request(url, headers={"User-Agent": "CPB-research-analysis/1.0"})
    with urlopen(request, context=_ssl_context(), timeout=150) as response:
        return response.read()


def cache_source(raw, name, url, validate, refresh=False, fetch=None, **metadata):
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / name
    if path.exists() and not refresh:
        if manifest_entry(raw, name) is not None:
            return checked_source(raw, name, url)
        validate(path.read_bytes())
        register_source(raw, name, url, acquisition="manual placement", **metadata)
        return path
    try:
        payload = (fetch or (lambda: _fetch(url)))()
        validate(payload)
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Could not fetch or validate {url}. Save the source file at {path} "
                           f"and rerun download. {error}") from error
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(payload)
    temporary.replace(path)
    register_source(raw, name, url, retrieved_at=datetime.now(timezone.utc).isoformat(),
                    acquisition="downloaded", **metadata)
    return path


def _has_zip_members(payload, members):
    with ZipFile(BytesIO(payload)) as archive:
        if not set(members).issubset(archive.namelist()) or archive.testzip() is not None:
            raise ValueError(f"ZIP does not contain intact required members: {members}")


def download_dashboard_geography(root, refresh=False):
    for name, url in GEOGRAPHY_SOURCES.items():
        if name == PL_NAME:
            members = ("higeo2020.pl", "hi000012020.pl")
        else:
            stem = Path(name).stem
            members = tuple(f"{stem}.{suffix}" for suffix in ("dbf", "shp", "shx"))
        cache_source(root / GEO_DIR, name, url, lambda payload: _has_zip_members(payload, members), refresh)


def _table_from_zip(path, suffix):
    archive = ZipFile(path)
    member = Path(path).stem + "." + suffix
    try:
        return BytesIO(archive.read(member))
    finally:
        archive.close()


def _p1_counts(path):
    # 2020 P.L. 94-171 summary file technical documentation: join on LOGRECNO,
    # geography summary level 750, segment 1's first data field is P1_001N.
    with ZipFile(path) as archive:
        with archive.open("higeo2020.pl") as stream:
            by_record = {}
            for line in stream:
                cols = line.decode("latin1").split("|")
                if cols[2] == "750" and cols[9].startswith(COUNTY):
                    by_record[cols[7]] = cols[9]
        with archive.open("hi000012020.pl") as stream:
            rows = {}
            for line in stream:
                cols = line.split(b"|", maxsplit=6)
                geoid = by_record.get(cols[4].decode("ascii"))
                if geoid is not None:
                    if geoid in rows:
                        raise ValueError(f"Duplicate block in 2020 P1: {geoid}")
                    rows[geoid] = int(cols[5])
    if len(rows) != len(by_record) or not rows or min(rows.values()) < 0:
        raise ValueError("Incomplete or invalid 2020 Honolulu County P1 block counts")
    return rows


def load_block_points(root):
    raw = root / GEO_DIR
    counts = _p1_counts(checked_source(raw, PL_NAME, PL_URL))
    path = checked_source(raw, BLOCK_NAME, GEOGRAPHY_SOURCES[BLOCK_NAME])
    with shapefile.Reader(dbf=_table_from_zip(path, "dbf")) as reader:
        rows = [row.as_dict() for row in reader.iterRecords()]
    points_frame = pd.DataFrame(rows).rename(columns={
        "GEOID20": "block_geoid", "INTPTLAT20": "latitude", "INTPTLON20": "longitude",
    })
    result = points_frame.loc[points_frame.block_geoid.str.startswith(COUNTY),
                              ["block_geoid", "latitude", "longitude"]].copy()
    if result.block_geoid.duplicated().any() or set(result.block_geoid) != set(counts):
        raise ValueError("TIGER and 2020 P1 Honolulu County block IDs differ")
    result["population_2020"] = result.block_geoid.map(counts)
    result = result.loc[result.population_2020.gt(0)].copy()
    for column in ("latitude", "longitude"):
        result[column] = pd.to_numeric(result[column], errors="raise")
    result["geoid"] = result.block_geoid.str[:11]
    result["block_group_geoid"] = result.block_geoid.str[:12]
    return result.sort_values("block_geoid").reset_index(drop=True)


def _tiger_shapes(path, key, include):
    with shapefile.Reader(shp=_table_from_zip(path, "shp"), shx=_table_from_zip(path, "shx"),
                          dbf=_table_from_zip(path, "dbf"), encoding="utf-8") as reader:
        return {key(row.record.as_dict()): make_valid(shape(row.shape.__geo_interface__))
                for row in reader.iterShapeRecords() if include(row)}


def load_principal_city(root, path=None, place_geoid=PRINCIPAL_PLACE):
    if path is None:
        path = checked_source(root / GEO_DIR, PLACE_NAME, GEOGRAPHY_SOURCES[PLACE_NAME])
    else:
        path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Missing principal-city geography at {path}. Supply a polygon GeoJSON "
                                "or a TIGER place ZIP with --principal-city-file.")
    if path.suffix.lower() == ".zip":
        polygons = _tiger_shapes(path, lambda r: r["GEOID"], lambda row: row.record.GEOID == place_geoid)
        if place_geoid not in polygons:
            raise ValueError(f"Principal-city GEOID {place_geoid} not found in {path}")
    else:
        data = json.loads(path.read_text())
        features = data["features"] if data["type"] == "FeatureCollection" else [data]
        polygons = {i: make_valid(shape(feature.get("geometry", feature))) for i, feature in enumerate(features)}
    if not polygons or any(g.is_empty or g.area <= 0 for g in polygons.values()):
        raise ValueError(f"Principal-city input needs nonempty polygons: {path}")
    return path, polygons


def load_military_areas(root):
    path = checked_source(root / GEO_DIR, MILITARY_NAME, GEOGRAPHY_SOURCES[MILITARY_NAME])
    def oahu(row):
        west, south, east, north = row.shape.bbox
        return west <= -157.60 and east >= -158.32 and south <= 21.75 and north >= 21.20
    polygons = _tiger_shapes(path, lambda r: r["FULLNAME"], oahu)
    if not polygons:
        raise ValueError("No Oʻahu military installation polygons in TIGER")
    return polygons


def point_membership(frame, polygons):
    """Return polygon keys for points, preferring the smallest in an overlap."""
    keys = list(polygons)
    if not keys:
        return pd.Series(None, index=frame.index, dtype=object)
    geometry = list(polygons.values())
    locations = points(frame.longitude.to_numpy(), frame.latitude.to_numpy())
    matches = STRtree(geometry).query(locations, predicate="covered_by")
    output = [None] * len(frame)
    for i, j in sorted(zip(*matches), key=lambda pair: (-geometry[pair[1]].area, str(keys[pair[1]]))):
        output[i] = keys[j]
    return pd.Series(output, index=frame.index, dtype=object)
