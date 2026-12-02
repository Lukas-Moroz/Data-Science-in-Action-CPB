"""Archived 2023 Census TIGER/Line Hawaii tract boundaries for RQ4/RQ5 maps."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

import shapefile

from .data import _ssl_context


ARCHIVE = "tl_2023_15_tract.zip"
URL = "https://www2.census.gov/geo/tiger/TIGER2023/TRACT/" + ARCHIVE
STEM = "tl_2023_15_tract"


def _read_features(payload: bytes, county_fips: str | None = None, stem: str = STEM,
                   expected_count: int = 461) -> list[dict]:
    with ZipFile(BytesIO(payload)) as archive:
        required = [f"{stem}.{suffix}" for suffix in ("shp", "shx", "dbf", "prj")]
        if not set(required).issubset(archive.namelist()):
            raise ValueError("Census tract ZIP lacks required shapefile components")
        if archive.testzip() is not None:
            raise ValueError("Census tract ZIP failed its integrity check")
        with shapefile.Reader(
            shp=BytesIO(archive.read(f"{stem}.shp")),
            shx=BytesIO(archive.read(f"{stem}.shx")),
            dbf=BytesIO(archive.read(f"{stem}.dbf")),
            encoding="utf-8",
        ) as reader:
            features = []
            seen = set()
            for row in reader.iterShapeRecords():
                record = row.record.as_dict()
                geoid = str(record["GEOID"])
                if not geoid.startswith("15") or len(geoid) != 11 or geoid in seen:
                    raise ValueError("Census ZIP contains invalid or duplicate Hawaii tract IDs")
                seen.add(geoid)
                if county_fips is not None and geoid[:5] != str(county_fips):
                    continue
                geometry = row.shape.__geo_interface__
                if geometry["type"] not in {"Polygon", "MultiPolygon"}:
                    raise ValueError("Census tract has a non-polygon geometry")
                features.append({
                    "type": "Feature", "id": geoid, "geometry": geometry,
                    "properties": {
                        "geoid": geoid, "county_fips": geoid[:5],
                        "name": record["NAME"], "namelsad": record["NAMELSAD"],
                        "land_area_m2": int(record["ALAND"]),
                        "water_area_m2": int(record["AWATER"]),
                    },
                })
            if len(seen) != expected_count:
                raise ValueError(f"Expected {expected_count} Hawaii 2023 tracts; found {len(seen)}")
    return features

# Display-only shoreline-clipped tracts. TIGER/Line tracts extend over coastal
# water to the maritime limit, which makes land maps look misaligned with the
# islands. These Census cartographic boundaries are clipped to the shoreline.
# They omit water-only tracts (none are analyzed); all calculations still use
# TIGER-based identifiers and Gazetteer internal points.
CB_ARCHIVE = "cb_2023_15_tract_500k.zip"
CB_URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/" + CB_ARCHIVE
CB_STEM = "cb_2023_15_tract_500k"
CB_TRACT_COUNT = 436


def download_display_boundaries(root: str | Path, refresh: bool = False) -> dict:
    """Download the shoreline-clipped map shapes once, with provenance."""
    raw = Path(root) / "data" / "raw" / "rq45_boundaries"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / CB_ARCHIVE
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    if path.exists() and not refresh:
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest.get(CB_ARCHIVE, {}).get("sha256"):
            raise ValueError("Cartographic boundary archive checksum mismatch; refresh explicitly")
        return manifest
    request = Request(CB_URL, headers={"User-Agent": "CPB-research-analysis/1.0"})
    with urlopen(request, context=_ssl_context(), timeout=120) as response:
        payload = response.read()
        last_modified = response.headers.get("Last-Modified")
    features = _read_features(payload, stem=CB_STEM, expected_count=CB_TRACT_COUNT)
    temporary = path.with_suffix(".zip.part")
    temporary.write_bytes(payload)
    temporary.replace(path)
    manifest[CB_ARCHIVE] = {
        "url": CB_URL, "observation_year": 2023,
        "description": "Census 2023 Hawaii cartographic tract boundaries (1:500,000, shoreline-clipped), used for maps only",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
        "tract_count": len(features), "last_modified": last_modified,
        "source_crs": "NAD83 geographic longitude/latitude (EPSG:4269)",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def load_display_boundaries(root: str | Path, county_fips: str | None = "15003") -> dict:
    """Return shoreline-clipped tract shapes for maps (offline, checksum-verified)."""
    raw = Path(root) / "data" / "raw" / "rq45_boundaries"
    manifest_path = raw / "manifest.json"
    if not (raw / CB_ARCHIVE).exists() or not manifest_path.exists():
        raise FileNotFoundError(
            f"Missing {CB_ARCHIVE}; run `python -m cpb_analysis download` to fetch the map boundaries")
    payload = (raw / CB_ARCHIVE).read_bytes()
    if hashlib.sha256(payload).hexdigest() != json.loads(manifest_path.read_text()).get(CB_ARCHIVE, {}).get("sha256"):
        raise ValueError("Cartographic boundary archive checksum mismatch")
    features = _read_features(payload, stem=CB_STEM, expected_count=CB_TRACT_COUNT)
    if county_fips is not None:
        features = [f for f in features if f["properties"]["county_fips"] == str(county_fips)]
        if not features:
            raise ValueError(f"No tract boundaries found for county {county_fips}")
    return {"type": "FeatureCollection", "features": features, "source": CB_URL, "source_year": 2023}


def download_boundaries(root: str | Path, refresh: bool = False) -> dict:
    """Download once, retaining the original ZIP and checksum provenance."""
    raw = Path(root) / "data" / "raw" / "rq45_boundaries"
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / ARCHIVE
    manifest_path = raw / "manifest.json"
    if path.exists() and not refresh:
        if not manifest_path.exists():
            raise ValueError("Boundary archive has no provenance manifest; refresh explicitly")
        manifest = json.loads(manifest_path.read_text())
        expected = manifest.get(ARCHIVE, {}).get("sha256")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("Boundary archive checksum mismatch; refresh explicitly")
        return manifest
    request = Request(URL, headers={"User-Agent": "CPB-research-analysis/1.0"})
    with urlopen(request, context=_ssl_context(), timeout=120) as response:
        payload = response.read()
        last_modified = response.headers.get("Last-Modified")
    features = _read_features(payload)
    temporary = path.with_suffix(".zip.part")
    temporary.write_bytes(payload)
    temporary.replace(path)
    manifest = {ARCHIVE: {
        "url": URL, "observation_year": 2023,
        "description": "Census TIGER/Line 2023 Hawaii census tract boundaries",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
        "tract_count": len(features), "last_modified": last_modified,
        "source_crs": "NAD83 geographic longitude/latitude (EPSG:4269)",
    }}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def load_boundaries(root: str | Path, county_fips: str | None = "15003") -> dict:
    """Return an offline GeoJSON FeatureCollection; None selects all Hawaii.

    TIGER coordinates remain in their source NAD83 longitude/latitude. For
    regional display these closely approximate WGS84; this loader makes no
    datum transformation and boundaries should not be used for precise survey
    work. All source tract IDs are checked against the archived Gazetteer when
    that file is present. County filtering happens only after that check.
    """
    root = Path(root)
    raw = root / "data" / "raw" / "rq45_boundaries"
    manifest = json.loads((raw / "manifest.json").read_text())
    payload = (raw / ARCHIVE).read_bytes()
    if hashlib.sha256(payload).hexdigest() != manifest.get(ARCHIVE, {}).get("sha256"):
        raise ValueError("Boundary archive checksum mismatch")
    features = _read_features(payload)
    gazetteer = root / "data" / "raw" / "2023_gaz_tracts_15.txt"
    if gazetteer.exists():
        import csv
        with gazetteer.open(encoding="utf-8-sig") as stream:
            ids = {row["GEOID"] for row in csv.DictReader(stream, delimiter="\t")}
        if ids != {feature["id"] for feature in features}:
            raise ValueError("TIGER and cached Gazetteer tract coverage do not match")
    if county_fips is not None:
        county_fips = str(county_fips)
        if len(county_fips) != 5 or not county_fips.startswith("15"):
            raise ValueError("county_fips must be a five-digit Hawaii county FIPS or None")
        features = [feature for feature in features if feature["properties"]["county_fips"] == county_fips]
        if not features:
            raise ValueError(f"No tract boundaries found for county {county_fips}")
    return {
        "type": "FeatureCollection", "features": features,
        "source": URL, "source_year": 2023,
        "source_crs": "EPSG:4269 (NAD83 longitude/latitude; no datum transformation)",
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    download_boundaries(args.repo, args.refresh)
    download_display_boundaries(args.repo, args.refresh)
    collection = load_boundaries(args.repo, county_fips=None)
    print(f"Validated {len(collection['features'])} Hawaii tract boundaries")
