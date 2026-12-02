"""Offline reader for the FFIEC 2026 Census Flat File and its file dictionary."""
from __future__ import annotations

import csv
from io import TextIOWrapper
from itertools import chain
from pathlib import Path
import re
from zipfile import ZipFile

import pandas as pd

from .dashboard_sources import (COUNTY, FFIEC_DIR, FFIEC_INCOME, FFIEC_NAME, FFIEC_PAGE,
                                FFIEC_TEXT, FFIEC_URL, checked_source, manifest_entry, register_source)

DICTIONARY = "FFIEC_Census_File_Definitions_09JULY26.xlsx"
DICTIONARY_URL = f"https://www.ffiec.gov/sites/default/files/data/cra/flat-files/{DICTIONARY}"
DICTIONARY_FIELDS = {
    "state": (3, "fips state code"),
    "county": (4, "fips county code"),
    "tract": (5, "census tract"),
    "income": (15, "income indicator"),
}
HEADER_NAMES = {
    "state": {"state", "statecode", "statefips", "statefipscode", "fipsstatecode", "censusstatecode"},
    "county": {"county", "countycode", "countyfips", "countyfipscode", "fipscountycode", "censuscountycode"},
    "tract": {"tract", "tractcode", "tractnumber", "censustract", "censustractnumber", "tractfips"},
    "income": {"incomelevelindicator", "tractincomelevelindicator", "tractincomelevel", "incomelevel"},
    "geoid": {"geoid", "tractgeoid", "censustractgeoid", "censustractfips"},
}


def _normal(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _header_indexes(header):
    names = [_normal(value) for value in header]
    result = {}
    for field, options in HEADER_NAMES.items():
        matches = [index for index, name in enumerate(names) if name in options]
        if len(matches) == 1:
            result[field] = matches[0]
    return result


def _has_fields(columns):
    return "income" in columns and ("geoid" in columns or {"county", "state", "tract"} <= columns.keys())


def _dictionary_indexes(source):
    from openpyxl import load_workbook

    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        if "Data Dictionary" not in workbook.sheetnames:
            raise ValueError("FFIEC 2026 file dictionary lacks the Data Dictionary sheet")
        rows = workbook["Data Dictionary"].values
        headers = [_normal(value) for value in next(rows, ())]
        if not {"index", "description"}.issubset(headers):
            raise ValueError("FFIEC Data Dictionary must have Index and Description columns")
        index_col, description_col = headers.index("index"), headers.index("description")
        expected_indexes = {index for index, _ in DICTIONARY_FIELDS.values()}
        descriptions = {row[index_col]: str(row[description_col]).casefold()
                        for row in rows if row[index_col] in expected_indexes}
    finally:
        workbook.close()
    missing = [f"{phrase} at index {index}" for index, phrase in DICTIONARY_FIELDS.values()
               if phrase not in descriptions.get(index, "")]
    if missing:
        raise ValueError(f"FFIEC 2026 Data Dictionary is missing expected fields: {', '.join(missing)}")
    return {field: index - 1 for field, (index, _) in DICTIONARY_FIELDS.items()}


def _read_rows(stream, dictionary, path):
    dictionary_indexes = _dictionary_indexes(dictionary) if dictionary is not None else None
    first = stream.readline()
    if not first:
        raise ValueError(f"Empty FFIEC flat file: {path}")
    delim = max(("|", ",", "\t", ";"), key=first.count)
    if delim not in first:
        raise ValueError(f"Unrecognized delimiter in FFIEC flat file: {path}")
    first_cells = next(csv.reader([first], delimiter=delim))
    indexes = _header_indexes(first_cells)
    if not _has_fields(indexes):
        if dictionary_indexes is None:
            raise FileNotFoundError(f"Download File Definitions/Dictionary from {FFIEC_PAGE} "
                                    f"and place it at {path.parent / DICTIONARY} to read the headerless FFIEC file.")
        indexes = dictionary_indexes
        stream = chain((first,), stream)

    rows = {}
    last_index = max(indexes.values())
    for line in csv.reader(stream, delimiter=delim):
        if not line:
            continue
        if len(line) <= last_index:
            raise ValueError(f"FFIEC row has fewer fields than its definitions: {path}")
        if "geoid" in indexes:
            geoid = line[indexes["geoid"]].strip()
        else:
            state = line[indexes["state"]].strip().zfill(2)
            county = line[indexes["county"]].strip().zfill(3)
            if state + county != COUNTY:
                continue
            tract = line[indexes["tract"]].strip()
            if "." in tract:
                leading, trailing = tract.split(".", maxsplit=1)
                tract = leading.zfill(4) + trailing.ljust(2, "0")
            geoid = state + county + tract.zfill(6)
        if not re.fullmatch(f"{COUNTY}[0-9]{{6}}", geoid) or geoid.endswith("999999"):
            continue
        level = line[indexes["income"]].strip().lower()
        level = FFIEC_INCOME.get(level, level)
        if level in {"", "na", "n/a", "not available", "not applicable"}:
            level = "unknown"
        if level not in FFIEC_INCOME.values():
            raise ValueError(f"Unrecognized FFIEC income level for {geoid}: {level!r}")
        if geoid in rows:
            raise ValueError(f"Duplicate Honolulu County FFIEC tract: {geoid}")
        rows[geoid] = level
    if not rows:
        raise ValueError(f"No Honolulu County tracts found in FFIEC file: {path}")
    levels = pd.Series(rows, name="ffiec_income_level", dtype="string").rename_axis("geoid")
    flag = levels.isin(["low", "moderate"]).astype("boolean").where(levels.ne("unknown"))
    return pd.DataFrame({"ffiec_income_level": levels, "lmi": flag})


def load_lmi(root):
    """Read the manually supplied 2026 ZIP or extracted text, with provenance."""
    raw = Path(root) / FFIEC_DIR
    path = next((raw / name for name in (FFIEC_NAME, FFIEC_TEXT) if (raw / name).exists()), None)
    if path is None:
        raise FileNotFoundError(f"Download 2026 Census Flat File (July 9) from {FFIEC_PAGE} "
                                f"and place it at {raw / FFIEC_NAME}. Save File Definitions/Dictionary "
                                f"as {raw / DICTIONARY} for the headerless release.")
    dictionary_path = raw / DICTIONARY
    if dictionary_path.exists() and manifest_entry(raw, DICTIONARY):
        checked_source(raw, DICTIONARY, DICTIONARY_URL)
    if manifest_entry(raw, path.name):
        checked_source(raw, path.name, FFIEC_URL)
    dictionary = dictionary_path if dictionary_path.exists() else None
    if path.suffix == ".zip":
        from io import BytesIO

        with ZipFile(path) as archive:
            candidates = [name for name in archive.namelist()
                          if Path(name).suffix.lower() in {".txt", ".csv", ".dat"}
                          and "readme" not in Path(name).stem.lower()]
            if len(candidates) != 1:
                raise ValueError(f"Expected exactly one FFIEC flat data member in {path}: {candidates}")
            dictionaries = [name for name in archive.namelist()
                            if Path(name).suffix.lower() == ".xlsx" and "defin" in name.lower()]
            if dictionary is None and len(dictionaries) == 1:
                dictionary = BytesIO(archive.read(dictionaries[0]))
            with TextIOWrapper(archive.open(candidates[0]), encoding="utf-8-sig", newline="") as stream:
                result = _read_rows(stream, dictionary, path)
    else:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            result = _read_rows(stream, dictionary, path)
    for source, url in ((path, FFIEC_URL), (dictionary_path, DICTIONARY_URL)):
        if source.exists() and not manifest_entry(raw, source.name):
            register_source(raw, source.name, url, release="2026-07-09", acquisition="manual placement")
    return result
