"""CPB's public Oʻahu locator, Census address geocodes and FDIC reconciliation."""
from __future__ import annotations

import csv
from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path
import re
import unicodedata
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .credit_unions import BENCHMARK, GEOCODER_URL, _parse_response, request_address_geocodes
from .dashboard_sources import cache_source, checked_source, manifest_entry, register_source
from .geo import haversine_km

LOCATOR_URL = "https://www.cpb.bank/locations/"
LOCATOR_DIR = Path("data/raw/cpb_locations")
LOCATOR_NAME = "locations.html"
REQUEST = "census_geocode_request.csv"
RESPONSE = "census_geocodes.csv"
OAHU_BOUNDS = (21.20, -158.32, 21.75, -157.60)


class _LocatorParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.locations = []
        self.location = None
        self.address = None
        self.address_parts = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "li" and "openstreetmap__link" in classes:
            self.location = attrs
            self.address_parts = []
        if self.location is not None and "openstreetmap__link__address" in classes:
            self.address = []
        if self.address is not None and tag in {"span", "br"}:
            part = "".join(self.address).strip()
            if part:
                self.address_parts.append(part)
            self.address = []

    def handle_data(self, data):
        if self.address is not None:
            self.address.append(data)

    def handle_endtag(self, tag):
        if tag in {"span", "div"} and self.address is not None:
            part = "".join(self.address).strip()
            if part:
                self.address_parts.append(part)
            self.address = None if tag == "div" else []
        if tag == "li" and self.location is not None:
            self.locations.append((self.location, self.address_parts))
            self.location = None
            self.address = None


def parse_locator(payload):
    parser = _LocatorParser()
    parser.feed(payload.decode("utf-8-sig"))
    rows = []
    south, west, north, east = OAHU_BOUNDS
    for record, address in parser.locations:
        latitude, longitude = float(record["data-latitude"]), float(record["data-longitude"])
        inside = south <= latitude <= north and west <= longitude <= east
        area = record["data-area"]
        if area == "oahu" and not inside:
            raise ValueError(f"CPB locator has an Oʻahu entry outside Oʻahu: {record['data-title']}")
        if area != "oahu" and not (not area and inside):
            continue
        if len(address) < 2:
            raise ValueError(f"Missing CPB locator address for {record['data-title']}")
        city_postal = re.fullmatch(r"(.+?),\s*HI\s+(\d{5})(?:-\d{4})?", address[-1])
        if city_postal is None:
            raise ValueError(f"Unexpected CPB locator city/ZIP format: {address}")
        kinds = set(record["data-service"].split(","))
        if not kinds or not kinds <= {"branch", "atm"}:
            raise ValueError(f"Unknown CPB locator service: {kinds}")
        rows.append({
            "SiteId": record["data-href"].rstrip("/").split("/")[-1],
            "location_name": record["data-title"], "address": ", ".join(address[:-1]),
            "city": city_postal[1], "zip": city_postal[2], "area_as_listed": area,
            "branch": "branch" in kinds, "atm": "atm" in kinds,
            "locator_latitude": latitude, "locator_longitude": longitude,
        })
    frame = pd.DataFrame(rows)
    if frame.empty or not frame.branch.any() or not frame.atm.any() or frame.SiteId.duplicated().any():
        raise ValueError("CPB locator has incomplete or duplicate Oʻahu records")
    return frame


def _geocode_request(locations):
    output = StringIO()
    writer = csv.writer(output)
    for row in locations.itertuples(index=False):
        writer.writerow([row.SiteId, row.address, row.city, "HI", row.zip])
    return output.getvalue().encode()


def _validated_response(payload, locations):
    response = _parse_response(payload)
    if response.empty or response.SiteId.duplicated().any() or set(response.SiteId) != set(locations.SiteId):
        raise ValueError("Census geocoder must return exactly one status per CPB location")
    south, west, north, east = OAHU_BOUNDS
    matched = response.geocode_status.eq("Match")
    if not (response.loc[matched, "latitude"].between(south, north)
            & response.loc[matched, "longitude"].between(west, east)).all():
        raise ValueError("Census geocoder returned a CPB location outside the Oʻahu routing extent")
    return response


def download_cpb_locations(root, refresh=False):
    raw = root / LOCATOR_DIR
    path = cache_source(raw, LOCATOR_NAME, LOCATOR_URL, parse_locator, refresh,
                        collection_date=datetime.now(ZoneInfo("Pacific/Honolulu")).date().isoformat())
    if manifest_entry(raw, LOCATOR_NAME)["acquisition"] == "manual placement":
        # The registration date is known. A manually supplied page can predate it.
        entry = manifest_entry(raw, LOCATOR_NAME)
        if entry.get("collection_date") is not None:
            register_source(raw, LOCATOR_NAME, LOCATOR_URL, acquisition="manual placement",
                            collection_date=None)
    locations = parse_locator(path.read_bytes())
    request = _geocode_request(locations)
    request_hash = sha256(request).hexdigest()
    request_path = raw / REQUEST
    if request_path.exists() and not refresh:
        checked_source(raw, REQUEST, LOCATOR_URL)
        if request_path.read_bytes() != request:
            raise ValueError("CPB geocode request differs from the locator snapshot; rerun download --refresh")
    else:
        request_path.write_bytes(request)
        register_source(raw, REQUEST, LOCATOR_URL, acquisition="derived from locator",
                        locator_sha256=manifest_entry(raw, LOCATOR_NAME)["sha256"])
    cache_source(raw, RESPONSE, GEOCODER_URL, lambda payload: _validated_response(payload, locations),
                 refresh, fetch=lambda: request_address_geocodes(request),
                 benchmark=BENCHMARK, request_sha256=request_hash)
    if manifest_entry(raw, RESPONSE)["request_sha256"] != request_hash:
        raise ValueError("CPB geocodes belong to a different request; rerun download --refresh")


def load_cpb_locations(root):
    raw = root / LOCATOR_DIR
    locations = parse_locator(checked_source(raw, LOCATOR_NAME, LOCATOR_URL).read_bytes())
    request = checked_source(raw, REQUEST, LOCATOR_URL).read_bytes()
    if request != _geocode_request(locations):
        raise ValueError("CPB geocode request does not match the locator snapshot")
    payload = checked_source(raw, RESPONSE, GEOCODER_URL).read_bytes()
    if manifest_entry(raw, RESPONSE)["request_sha256"] != sha256(request).hexdigest():
        raise ValueError("CPB geocodes do not match the cached request")
    audit = locations.merge(_validated_response(payload, locations), on="SiteId", validate="one_to_one")
    audit["coordinate_source"] = np.where(audit.geocode_status.eq("Match"), "Census address geocoder", "CPB locator pin")
    audit = audit.rename(columns={"latitude": "geocoded_latitude", "longitude": "geocoded_longitude"})
    for axis in ("latitude", "longitude"):
        audit[axis] = audit[f"geocoded_{axis}"].combine_first(audit[f"locator_{axis}"])
    audit["geocode_to_pin_km"] = np.nan
    matched = audit.geocode_status.eq("Match")
    for index, row in audit.loc[matched].iterrows():
        audit.loc[index, "geocode_to_pin_km"] = haversine_km(
            [[row.latitude, row.longitude]], [[row.locator_latitude, row.locator_longitude]])[0, 0]
    return audit


def _address_key(address):
    street = unicodedata.normalize("NFKD", address.upper().split(",")[0])
    street = re.split(r"\b(?:SUITE|STE|UNIT)\b|#", street)[0]
    street = re.sub(r"[^A-Z0-9 -]", "", street)
    aliases = {"STREET": "ST", "AVENUE": "AVE", "HIGHWAY": "HWY", "BOULEVARD": "BLVD",
               "ROAD": "RD", "PARKWAY": "PKWY", "PLACE": "PL", "DRIVE": "DR",
               "SOUTH": "S", "NORTH": "N", "EAST": "E", "WEST": "W"}
    return " ".join(aliases.get(token, token) for token in street.split())


def reconcile_branches(locations, branches, candidate_km=.5):
    """Compare normalized street addresses, then flag nearby candidates for review."""
    listed = locations.loc[locations.branch].reset_index(drop=True)
    fdic = branches.reset_index(drop=True)
    distances = haversine_km(listed[["locator_latitude", "locator_longitude"]],
                             fdic[["latitude", "longitude"]])
    rows, used = [], set()
    for i, site in enumerate(listed.itertuples(index=False)):
        exact = [j for j, address in enumerate(fdic.address) if _address_key(site.address) == _address_key(address)]
        nearby = int(np.argmin(distances[i]))
        j = exact[0] if len(exact) == 1 else nearby
        if len(exact) == 1:
            status = "additional_locator_entry_at_address" if j in used else "address_match"
            used.add(j)
        elif distances[i, j] <= candidate_km:
            status = "nearby_address_mismatch"
        else:
            status = "locator_only"
            j = None
        branch = fdic.iloc[j] if j is not None else {}
        rows.append({"status": status, "locator_id": site.SiteId, "locator_name": site.location_name,
                     "locator_address": site.address, "fdic_id": branch.get("branch_id"),
                     "fdic_name": branch.get("branch_name"), "fdic_address": branch.get("address"),
                     "locator_to_fdic_km": distances[i, j] if j is not None else np.nan})
    candidates = {row["fdic_id"] for row in rows if row["status"] == "nearby_address_mismatch"}
    rows.extend({"status": "fdic_only", "fdic_id": row.branch_id, "fdic_name": row.branch_name,
                 "fdic_address": row.address}
                for j, row in enumerate(fdic.itertuples(index=False)) if j not in used and row.branch_id not in candidates)
    return pd.DataFrame(rows)
