"""NCUA member-service branches and archived Census address geocodes."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .data import _ssl_context

NCUA_URL = "https://ncua.gov/files/publications/analysis/call-report-data-2026-06.zip"
BENCHMARK = "Public_AR_Current"
GEOCODER_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
ARCHIVE = "call-report-data-2026-06.zip"
RESPONSE = "census_geocodes.csv"


def _source_rows(archive: bytes) -> pd.DataFrame:
    with ZipFile(BytesIO(archive)) as z:
        frame = pd.read_csv(z.open("Credit Union Branch Information.txt"), dtype=str, encoding="latin1")
    frame = frame.loc[frame.PhysicalAddressStateCode.eq("HI") & frame.MemberServices.eq("1")].copy()
    if frame.empty or frame.SiteId.duplicated().any():
        raise ValueError("NCUA Hawaii member-service branch file is empty or has duplicate IDs")
    return frame


def _parse_response(payload: bytes) -> pd.DataFrame:
    rows = []
    for record in csv.reader(StringIO(payload.decode("utf-8-sig"))):
        if len(record) < 3:
            raise ValueError("Invalid Census batch geocoder response")
        row = {"SiteId": record[0], "geocode_status": record[2], "longitude": np.nan, "latitude": np.nan,
               "geocode_match_type": record[3] if len(record) > 3 else ""}
        if record[2] == "Match":
            lon, lat = map(float, record[5].split(","))
            if not (-161 <= lon <= -154 and 18 <= lat <= 23):
                raise ValueError("Matched address lies outside Hawaiʻi bounds")
            row.update(longitude=lon, latitude=lat)
        rows.append(row)
    return pd.DataFrame(rows)


def request_address_geocodes(request_bytes):
    boundary = "cpbResearchGeocodeBoundary"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\n{BENCHMARK}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"branches.csv\"\r\n"
            "Content-Type: text/csv\r\n\r\n").encode() + request_bytes + f"\r\n--{boundary}--\r\n".encode()
    req = Request(GEOCODER_URL, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urlopen(req, context=_ssl_context(), timeout=180) as r:
        return r.read()


def download_credit_unions(root: str | Path, refresh: bool = False):
    """Cache source ZIP, exact batch request and response; never guess locations."""
    raw = Path(root) / "data/raw/rq45_credit_unions"
    raw.mkdir(parents=True, exist_ok=True)
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    def save(name, payload, url, **extra):
        (raw / name).write_bytes(payload)
        manifest[name] = {"url": url, "sha256": hashlib.sha256(payload).hexdigest(),
                          "retrieved_at_utc": datetime.now(timezone.utc).isoformat(), **extra}
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    if not (raw / ARCHIVE).exists() or refresh:
        with urlopen(NCUA_URL, context=_ssl_context(), timeout=180) as r:
            payload = r.read()
        _source_rows(payload)
        save(ARCHIVE, payload, NCUA_URL, observation_date="2026-06-30")
    elif ARCHIVE not in manifest:
        payload = (raw / ARCHIVE).read_bytes()
        _source_rows(payload)
        save(ARCHIVE, payload, NCUA_URL, observation_date="2026-06-30")
    elif hashlib.sha256((raw / ARCHIVE).read_bytes()).hexdigest() != manifest[ARCHIVE]["sha256"]:
        raise ValueError("NCUA archive checksum mismatch")
    source = _source_rows((raw / ARCHIVE).read_bytes())
    request_buffer = StringIO()
    writer = csv.writer(request_buffer)
    for row in source.fillna("").itertuples():
        writer.writerow([row.SiteId, row.PhysicalAddressLine1, row.PhysicalAddressCity,
                         row.PhysicalAddressStateCode, row.PhysicalAddressPostalCode[:5]])
    request_bytes = request_buffer.getvalue().encode()
    request_hash = hashlib.sha256(request_bytes).hexdigest()
    if not (raw / RESPONSE).exists() or refresh:
        save("census_geocode_request.csv", request_bytes, NCUA_URL, description="Derived public-address batch request")
        payload = request_address_geocodes(request_bytes)
        geocodes = _parse_response(payload)
        if set(geocodes.SiteId) != set(source.SiteId) or geocodes.SiteId.duplicated().any():
            raise ValueError("Geocoder did not return exactly one result per submitted branch")
        save(RESPONSE, payload, GEOCODER_URL, benchmark="Public_AR_Current", request_sha256=request_hash)
    else:
        if RESPONSE not in manifest or hashlib.sha256((raw / RESPONSE).read_bytes()).hexdigest() != manifest[RESPONSE]["sha256"]:
            raise ValueError("Geocoder response checksum mismatch")
        if manifest[RESPONSE]["request_sha256"] != request_hash:
            raise ValueError("Geocoder response belongs to a different branch list; refresh it explicitly")


def load_credit_unions(root: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return mapped branches and a complete geocoding audit, offline.

    Credit-union membership restrictions are not modeled. Each mapped office
    counts as one location, not a measured capacity or guaranteed eligible site.
    """
    raw = Path(root) / "data/raw/rq45_credit_unions"
    manifest = json.loads((raw / "manifest.json").read_text())
    for name in (ARCHIVE, RESPONSE, "census_geocode_request.csv"):
        if hashlib.sha256((raw / name).read_bytes()).hexdigest() != manifest[name]["sha256"]:
            raise ValueError(f"Checksum mismatch: {name}")
    source = _source_rows((raw / ARCHIVE).read_bytes())
    response = _parse_response((raw / RESPONSE).read_bytes())
    if set(source.SiteId) != set(response.SiteId) or response.SiteId.duplicated().any():
        raise ValueError("Geocoder response IDs do not match the NCUA branch list")
    request_hash = hashlib.sha256((raw / "census_geocode_request.csv").read_bytes()).hexdigest()
    if manifest[RESPONSE].get("request_sha256") != request_hash:
        raise ValueError("Geocoder response does not match the cached request")
    audit = source.merge(response, on="SiteId", validate="one_to_one")
    county = {"Honolulu": "15003", "Hawaii": "15001", "Maui": "15009", "Kauai": "15007", "Kalawao": "15005"}
    audit["county_fips"] = audit.PhysicalAddressCountyName2.map(county)
    audit["branch_id"] = "ncua_" + audit.SiteId
    audit["bank_id"] = "ncua_" + audit.CU_NUMBER
    audit["bank_name"] = audit.CU_NAME
    audit["branch_name"] = audit.SiteName
    audit["institution_type"] = "credit_union"
    valid = audit.geocode_status.eq("Match") & audit.county_fips.notna()
    audit["included_in_network"] = valid
    columns = ["branch_id", "bank_id", "bank_name", "branch_name", "county_fips", "latitude", "longitude", "institution_type"]
    return audit.loc[valid, columns].reset_index(drop=True), audit


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    download_credit_unions(args.repo, args.refresh)
    branches, audit = load_credit_unions(args.repo)
    print(f"Mapped {len(branches)} of {len(audit)} member-service credit-union offices")
