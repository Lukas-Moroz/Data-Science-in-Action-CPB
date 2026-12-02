"""Versioned official public inputs, retained in the repository for offline use.

Run ``python -m cpb_analysis.data`` once to download the pinned input snapshots.
Loading never contacts the network. All money columns returned by this module
are dollars; the FDIC source stores deposits in thousands of dollars.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import ssl
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd


FDIC_YEAR = 2026
ACS_YEAR = 2023
LODES_YEAR = 2022
FDIC_FIELDS = (
    "YEAR,UNINUMBR,CERT,NAMEFULL,NAMEBR,STCNTYBR,SIMS_LATITUDE,"
    "SIMS_LONGITUDE,DEPSUMBR,SIMS_ESTABLISHED_DATE,BRSERTYP,ADDRESBR"
)
FDIC_URL = "https://api.fdic.gov/banks/sod?" + urlencode(
    {
        "filters": f"STALPBR:HI AND YEAR:{FDIC_YEAR}",
        "fields": FDIC_FIELDS,
        "sort_by": "UNINUMBR",
        "sort_order": "ASC",
        "limit": 10000,
        "format": "json",
    }
)
ACS_BASE = (
    "https://www2.census.gov/programs-surveys/acs/summary_file/2023/"
    "table-based-SF/data/5YRData/"
)
SOURCES = {
    "fdic_hi_sod_2026.json": {
        "url": FDIC_URL, "year": FDIC_YEAR, "kind": "fdic",
        "description": "FDIC Summary of Deposits, Hawaii, June 30 2026; all service types",
    },
    "2023_gaz_tracts_15.txt": {
        "url": "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_gaz_tracts_15.txt",
        "year": ACS_YEAR, "kind": "gazetteer",
        "description": "2023 Census Gazetteer Hawaii tract internal points (2020 tract geography)",
    },
    "hi_wac_S000_JT00_2022.csv.gz": {
        "url": "https://lehd.ces.census.gov/data/lodes/LODES8/hi/wac/hi_wac_S000_JT00_2022.csv.gz",
        "year": LODES_YEAR, "kind": "lodes",
        "description": "LODES8 workplace counts, all jobs, 2022, 2020 census blocks",
    },
    **{
        f"acsdt5y2023-{table}.dat.gz": {
            "url": f"{ACS_BASE}acsdt5y2023-{table}.dat",
            "year": ACS_YEAR, "kind": "acs",
            "description": f"2019-2023 ACS 5-year national table {table.upper()}, including estimates and margins of error",
            "gzip_after_download": True,
        }
        for table in ("b01003", "b19013", "b11001")
    },
}


def _ssl_context() -> ssl.SSLContext:
    # Python.org macOS installations can lack a CA bundle. Use the operating
    # system bundle where it exists; TLS certificate verification stays enabled.
    system_bundle = Path("/etc/ssl/cert.pem")
    if system_bundle.is_file():
        return ssl.create_default_context(cafile=str(system_bundle))
    return ssl.create_default_context()


def _validate_payload(name: str, payload: bytes) -> None:
    kind = SOURCES[name]["kind"]
    if kind == "fdic":
        parsed = json.loads(payload)
        rows = parsed.get("data", [])
        if not rows or len(rows) != parsed["meta"]["total"]:
            raise ValueError("FDIC response is empty or truncated; pagination is required")
        fields = set(FDIC_FIELDS.split(","))
        for row in rows:
            if not fields.issubset(row["data"]):
                raise ValueError("FDIC response lacks requested fields")
            if int(row["data"]["YEAR"]) != FDIC_YEAR:
                raise ValueError("FDIC response has an unexpected observation year")
    elif kind == "gazetteer":
        if not {"GEOID", "INTPTLAT", "INTPTLONG"}.issubset(
            payload.decode("utf-8-sig").splitlines()[0].split()
        ):
            raise ValueError("Invalid Gazetteer response")
    elif kind == "lodes":
        header = gzip.decompress(payload).decode().splitlines()[0].split(",")
        if not {"w_geocode", "C000", "CNS09", "CNS10", "CNS11", "CNS12"}.issubset(header):
            raise ValueError("Invalid LODES response")
    elif kind == "acs":
        header = payload.decode("utf-8-sig").splitlines()[0].split("|")
        table = name.split("-")[1].split(".")[0].upper()
        if not {"GEO_ID", f"{table}_E001", f"{table}_M001"}.issubset(header):
            raise ValueError(f"Invalid Census summary file: {name}")


def download_sources(repo_root: str | Path, refresh: bool = False) -> dict:
    """Fetch pinned public inputs and record their URLs, timestamps and hashes.

    Existing snapshots must match their recorded SHA-256 checksum. Use refresh
    explicitly to replace a snapshot; network failures never create fake data.
    National ACS source files are retained intact, with gzip compression only.
    """
    raw = Path(repo_root) / "data" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for name, source in SOURCES.items():
        destination = raw / name
        if destination.exists() and not refresh:
            entry = manifest.get(name)
            if not entry or hashlib.sha256(destination.read_bytes()).hexdigest() != entry["sha256"]:
                raise ValueError(f"Unverified or changed cache file: {destination}; use --refresh")
            continue
        request = Request(source["url"], headers={"User-Agent": "CPB-research-analysis/1.0"})
        with urlopen(request, context=_ssl_context(), timeout=180) as response:
            payload = response.read()
            headers = dict(response.headers.items())
        _validate_payload(name, payload)
        stored = gzip.compress(payload, mtime=0) if source.get("gzip_after_download") else payload
        temporary = destination.with_name(destination.name + ".part")
        temporary.write_bytes(stored)
        temporary.replace(destination)
        manifest[name] = {
            "url": source["url"],
            "description": source["description"],
            "observation_year": source["year"],
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "sha256": hashlib.sha256(stored).hexdigest(),
            "source_sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(stored),
            "source_bytes": len(payload),
            "storage_transformation": "gzip compression only" if source.get("gzip_after_download") else "none",
            "last_modified": headers.get("Last-Modified"),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"Cached {name} ({len(stored):,} bytes)")
    return manifest


def validate_cache(repo_root: str | Path) -> dict:
    """Fail if any required snapshot is absent, altered or lacks provenance."""
    raw = Path(repo_root) / "data" / "raw"
    manifest_path = raw / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("Public data is missing. Run python -m cpb_analysis.data first.")
    manifest = json.loads(manifest_path.read_text())
    for name in SOURCES:
        path = raw / name
        if not path.exists() or name not in manifest:
            raise FileNotFoundError(f"Missing public snapshot: {path}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest[name]["sha256"]:
            raise ValueError(f"Public snapshot checksum mismatch: {path}")
    return manifest


def _load_acs_table(raw: Path, table: str, output_name: str) -> pd.DataFrame:
    """Read just Hawaii tract rows, preserving suppressed values as missing."""
    prefix = table.upper()
    usecols = ["GEO_ID", f"{prefix}_E001", f"{prefix}_M001"]
    chunks = pd.read_csv(
        raw / f"acsdt5y2023-{table}.dat.gz", sep="|", dtype=str,
        usecols=usecols, chunksize=50000,
    )
    frames = [chunk[chunk["GEO_ID"].str.fullmatch(r"1400000US15\d{9}")] for chunk in chunks]
    frame = pd.concat(frames, ignore_index=True)
    frame["geoid"] = frame["GEO_ID"].str[-11:]
    for source, target in [(f"{prefix}_E001", output_name), (f"{prefix}_M001", output_name + "_moe")]:
        values = pd.to_numeric(frame[source], errors="coerce")
        frame[target] = values.where(values >= 0)
    if frame.empty or frame["geoid"].duplicated().any():
        raise ValueError(f"Invalid or duplicate Hawaii tract records in {table}")
    return frame[["geoid", output_name, output_name + "_moe"]]


def load_public_data(repo_root: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return normalized FDIC branches and ACS/LODES/Gazetteer tracts offline.

    All FDIC service types are returned so downstream filters stay explicit.
    Gazetteer points are internal points, not exact area-weighted centroids.
    LODES totals aggregate workplace blocks by the first 11 geocode digits.
    """
    validate_cache(repo_root)
    raw = Path(repo_root) / "data" / "raw"
    payload = json.loads((raw / "fdic_hi_sod_2026.json").read_text())
    source = pd.DataFrame([row["data"] for row in payload["data"]])
    branch_map = {
        "UNINUMBR": "branch_id", "CERT": "bank_id", "NAMEFULL": "bank_name",
        "NAMEBR": "branch_name", "STCNTYBR": "county_fips", "SIMS_LATITUDE": "latitude",
        "SIMS_LONGITUDE": "longitude", "YEAR": "year", "BRSERTYP": "service_type",
        "ADDRESBR": "address",
    }
    branches = source[list(branch_map)].rename(columns=branch_map)
    for name in ("branch_id", "bank_id", "county_fips"):
        branches[name] = branches[name].astype(str)
    branches["county_fips"] = branches["county_fips"].str.zfill(5)
    branches["deposits_dollars"] = pd.to_numeric(source["DEPSUMBR"], errors="raise") * 1000.0
    branches["opened_year"] = pd.to_datetime(source["SIMS_ESTABLISHED_DATE"], format="%m/%d/%Y", errors="coerce").dt.year
    branches["latitude"] = pd.to_numeric(branches["latitude"], errors="coerce")
    branches["longitude"] = pd.to_numeric(branches["longitude"], errors="coerce")
    if branches["branch_id"].duplicated().any() or (branches["deposits_dollars"] < 0).any():
        raise ValueError("FDIC contains duplicate branches or negative deposits")

    gazetteer = pd.read_csv(raw / "2023_gaz_tracts_15.txt", sep="\t", dtype={"GEOID": str})
    gazetteer.columns = gazetteer.columns.str.strip()
    tracts = gazetteer[["GEOID", "INTPTLAT", "INTPTLONG", "ALAND"]].rename(
        columns={"GEOID": "geoid", "INTPTLAT": "latitude", "INTPTLONG": "longitude", "ALAND": "land_area_m2"}
    )
    tracts["county_fips"] = tracts["geoid"].str[:5]
    for table, column in [("b01003", "population"), ("b19013", "median_household_income"), ("b11001", "households")]:
        estimates = _load_acs_table(raw, table, column)
        if set(tracts["geoid"]) != set(estimates["geoid"]):
            raise ValueError(f"ACS {table} and Gazetteer tract coverage do not match")
        tracts = tracts.merge(estimates, on="geoid", validate="one_to_one")

    lodes = pd.read_csv(raw / "hi_wac_S000_JT00_2022.csv.gz", dtype={"w_geocode": str})
    if not lodes["w_geocode"].str.fullmatch(r"15\d{13}").all() or lodes["w_geocode"].duplicated().any():
        raise ValueError("LODES block geocodes are invalid or duplicated")
    lodes["geoid"] = lodes["w_geocode"].str[:11]
    lodes["office_jobs"] = lodes[["CNS09", "CNS10", "CNS11", "CNS12"]].sum(axis=1)
    jobs = lodes.groupby("geoid", as_index=False).agg(jobs=("C000", "sum"), office_jobs=("office_jobs", "sum"))
    missing = set(jobs["geoid"]) - set(tracts["geoid"])
    if missing:
        raise ValueError(f"LODES tracts absent from the Gazetteer: {sorted(missing)}")
    tracts = tracts.merge(jobs, on="geoid", how="left", validate="one_to_one")
    # LODES omits workplace blocks without jobs. Tracts with no listed block
    # therefore have zero covered jobs, not a missing income/population value.
    tracts[["jobs", "office_jobs"]] = tracts[["jobs", "office_jobs"]].fillna(0).astype(int)
    tracts["acs_year"] = ACS_YEAR
    tracts["jobs_year"] = LODES_YEAR
    return branches.sort_values("branch_id").reset_index(drop=True), tracts.sort_values("geoid").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--refresh", action="store_true", help="Replace the cached official snapshots")
    args = parser.parse_args()
    download_sources(args.repo_root, refresh=args.refresh)
    branches, tracts = load_public_data(args.repo_root)
    print(f"Validated {len(branches)} FDIC branches and {len(tracts)} Hawaii census tracts")


if __name__ == "__main__":
    main()
