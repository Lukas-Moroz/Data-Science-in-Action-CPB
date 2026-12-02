"""ACS tract-level need indicators for the RQ4/RQ5 access analysis.

The index is a transparent screening assumption, not an unbanked probability.
Race is reported separately and never contributes to the need index.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from .data import _ssl_context

YEAR = 2024
LEGACY_YEAR = 2023
TABLES = ("B02001", "B17001", "B08201", "B28002", "C16002", "B18101", "B01001")
ACCESS_TABLES = TABLES + tuple(f"B020{n:02d}" for n in (8, 9, 10, 11, 12, 13, 15, 16)) + (
    "B03002", "B19037", "B19001", "B25007", "B11001", "B01003", "B19013",
)
DEFINITIONS = {
    "poverty": ("B17001", [2], 1),
    "no_vehicle": ("B08201", [2], 1),
    "no_internet": ("B28002", [13], 1),
    "limited_english": ("C16002", [4, 7, 10, 13], 1),
    "disability": ("B18101", [4, 7, 10, 13, 16, 19, 23, 26, 29, 32, 35, 38], 1),
    "age65_plus": ("B01001", list(range(20, 26)) + list(range(44, 50)), 1),
    "nhpi": ("B02001", [6], 1),
}
NEED_COMPONENTS = [f"{name}_rate" for name in DEFINITIONS if name != "nhpi"]


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def demographics_dir(repo_root, year):
    source = "rq45_demographics" if year == LEGACY_YEAR else f"acs_{year}"
    return Path(repo_root) / "data/raw" / source


def _source_specs(year, tables):
    base = f"https://www2.census.gov/programs-surveys/acs/summary_file/{year}/table-based-SF/data/5YRData/"
    for table in tables:
        yield (f"{table}_metadata.json",
               f"https://api.census.gov/data/{year}/acs/acs5/groups/{table}.json", table, False)
        yield (f"acsdt5y{year}-{table.lower()}.dat.gz",
               f"{base}acsdt5y{year}-{table.lower()}.dat", table, True)


def download_rq45_demographics(repo_root: str | Path, refresh: bool = False, *,
                               year=YEAR, tables=TABLES) -> dict:
    """Cache official metadata and complete summary files with provenance."""
    raw = demographics_dir(repo_root, year)
    raw.mkdir(parents=True, exist_ok=True)
    manifest_path = raw / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for name, url, table, compress in _source_specs(year, tables):
        destination = raw / name
        if destination.exists() and name in manifest and not refresh:
            if _digest(destination) != manifest[name]["sha256"]:
                raise ValueError(f"Demographic cache checksum mismatch: {destination}")
            continue
        if destination.exists() and name not in manifest and not refresh:
            if compress:
                with gzip.open(destination, "rb") as stream:
                    columns = stream.readline().decode("utf-8-sig").strip().split("|")
                    if not {"GEO_ID", f"{table}_E001", f"{table}_M001"}.issubset(columns):
                        raise ValueError(f"Invalid Census summary table at {destination}")
            elif f"{table}_001E" not in json.loads(destination.read_text()).get("variables", {}):
                raise ValueError(f"Invalid Census metadata at {destination}")
            manifest[name] = {
                "url": url, "table": table, "observation_year": year,
                "survey_period": f"{year - 4}-{year} ACS five-year",
                "registered_at_utc": datetime.now(timezone.utc).isoformat(),
                "retrieved_at_utc": None, "acquisition": "manual placement",
                "bytes": destination.stat().st_size, "sha256": _digest(destination),
            }
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
            continue
        request = Request(url, headers={"User-Agent": "CPB-research-analysis/1.0"})
        temporary = destination.with_name(destination.name + ".part")
        source_digest = hashlib.sha256()
        source_bytes = 0
        try:
            with urlopen(request, context=_ssl_context(), timeout=120) as response:
                first = response.readline()
                if compress:
                    columns = first.decode("utf-8-sig").strip().split("|")
                    if not {"GEO_ID", f"{table}_E001", f"{table}_M001"}.issubset(columns):
                        raise ValueError(f"Expected Census summary table {table}, received another payload")
                    with temporary.open("wb") as target:
                        with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as gz:
                            source_digest.update(first)
                            source_bytes += len(first)
                            gz.write(first)
                            while block := response.read(1024 * 1024):
                                source_digest.update(block)
                                source_bytes += len(block)
                                gz.write(block)
                else:
                    payload = first + response.read()
                    metadata = json.loads(payload)
                    if f"{table}_001E" not in metadata.get("variables", {}):
                        raise ValueError(f"Invalid Census metadata for {table}")
                    temporary.write_bytes(payload)
                    source_digest.update(payload)
                    source_bytes = len(payload)
                last_modified = response.headers.get("Last-Modified")
            temporary.replace(destination)
        except Exception as error:
            temporary.unlink(missing_ok=True)
            raise RuntimeError(f"Could not fetch {url}. Place the source at {destination} "
                               f"(gzip the .dat first) and rerun download. {error}") from error
        manifest[name] = {
            "url": url, "table": table, "observation_year": year,
            "survey_period": f"{year - 4}-{year} ACS five-year",
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "sha256": _digest(destination), "source_sha256": source_digest.hexdigest(),
            "bytes": destination.stat().st_size, "source_bytes": source_bytes,
            "storage_transformation": "gzip compression only" if compress else "none",
            "last_modified": last_modified,
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"Cached {name}: {destination.stat().st_size:,} bytes", flush=True)
    return manifest


def _read_table(raw: Path, table: str, lines: list[int], year=LEGACY_YEAR) -> pd.DataFrame:
    columns = ["GEO_ID"] + [f"{table}_{stat}{line:03d}" for line in lines for stat in ("E", "M")]
    chunks = pd.read_csv(raw / f"acsdt5y{year}-{table.lower()}.dat.gz", sep="|",
                         dtype=str, usecols=columns, chunksize=50000)
    rows = []
    for chunk in chunks:
        rows.append(chunk.loc[chunk.GEO_ID.str.fullmatch(r"1400000US15\d{9}")])
    frame = pd.concat(rows, ignore_index=True)
    frame["geoid"] = frame.GEO_ID.str[-11:]
    if frame.empty or frame.geoid.duplicated().any():
        raise ValueError(f"Invalid Hawaii tract coverage for {table}")
    for name in columns[1:]:
        values = pd.to_numeric(frame[name], errors="coerce")
        frame[name] = values.where(values >= 0)
    return frame.drop(columns="GEO_ID")


def add_need_index(frame: pd.DataFrame) -> pd.DataFrame:
    """Average six equally weighted statewide rate percentiles, complete cases.

    Percentile ranks use average ranks for ties. Need quintiles also preserve
    ties, so group sizes need not be exactly equal. Higher values mean more
    potential barriers to physical/digital branch substitutes, not greater
    individual financial risk. Missing rates are never treated as zero.
    """
    result = frame.copy()
    missing = set(NEED_COMPONENTS) - set(result)
    if missing:
        raise ValueError(f"Need components missing: {sorted(missing)}")
    rates = result[NEED_COMPONENTS]
    if ((rates < 0) | (rates > 1)).any().any():
        raise ValueError("Need rates must lie in [0, 1]")
    complete = rates.notna().all(axis=1)
    result["need_component_count"] = rates.notna().sum(axis=1)
    result["need_index"] = np.nan
    if complete.any():
        ranked = rates.loc[complete].rank(method="average", pct=True)
        result.loc[complete, "need_index"] = ranked.mean(axis=1)
    result["need_quintile"] = np.ceil(result.need_index.rank(method="average", pct=True) * 5).astype("Int64")
    return result


def validate_demographics(repo_root, year, tables):
    raw = demographics_dir(repo_root, year)
    manifest_path = raw / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing ACS manifest at {manifest_path}. Run download --acs-year {year}.")
    manifest = json.loads(manifest_path.read_text())
    for name, url, _, _ in _source_specs(year, tables):
        path = raw / name
        if name not in manifest or not path.exists():
            raise FileNotFoundError(f"Missing ACS snapshot or provenance: {path}. "
                                    f"Download {url} and run the download command to register it.")
        if _digest(path) != manifest[name]["sha256"]:
            raise ValueError(f"Demographic cache checksum mismatch: {path}")
    return raw


def load_need_data(repo_root: str | Path, year=YEAR) -> pd.DataFrame:
    """Return 461 Hawaii tracts with rates, count denominators, MOEs and index.

    ``nhpi_share`` uses Native Hawaiian and Other Pacific Islander race alone;
    residents reporting multiple races are excluded from that numerator.
    Original ACS 90% count margins of error are retained. For sums, the count
    MOE uses root-sum-of-squares, which assumes unavailable covariances are zero.
    Neither this approximation nor survey uncertainty is propagated to index
    percentiles; access analysis intervals must not imply that it is.
    """
    raw = validate_demographics(repo_root, year, TABLES)
    output = None
    for name, (table, numerators, denominator) in DEFINITIONS.items():
        source = _read_table(raw, table, sorted(set(numerators + [denominator])), year)
        count_cols = [f"{table}_E{line:03d}" for line in numerators]
        moe_cols = [f"{table}_M{line:03d}" for line in numerators]
        part = source[["geoid"]].copy()
        part[f"{name}_count"] = source[count_cols].sum(axis=1, min_count=len(count_cols))
        part[f"{name}_denominator"] = source[f"{table}_E{denominator:03d}"]
        part[f"{name}_count_moe"] = np.sqrt(source[moe_cols].pow(2).sum(axis=1, min_count=len(moe_cols)))
        part[f"{name}_denominator_moe"] = source[f"{table}_M{denominator:03d}"]
        count, total = part[f"{name}_count"], part[f"{name}_denominator"]
        if (count > total).any():
            raise ValueError(f"{name} numerator exceeds its ACS universe")
        part["nhpi_share" if name == "nhpi" else f"{name}_rate"] = count.div(total.where(total > 0))
        if output is None:
            output = part
        else:
            if set(output.geoid) != set(part.geoid):
                raise ValueError(f"Demographic tract coverage differs for {table}")
            output = output.merge(part, on="geoid", validate="one_to_one")
    output = add_need_index(output)
    output["acs_need_year"] = year
    output["nhpi_definition"] = "Native Hawaiian and Other Pacific Islander alone (B02001_006E)"
    return output.sort_values("geoid").reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--year", type=int, default=YEAR)
    args = parser.parse_args()
    download_rq45_demographics(args.repo, refresh=args.refresh, year=args.year)
    frame = load_need_data(args.repo, year=args.year)
    print(f"Loaded {len(frame)} tracts; {frame.need_index.notna().sum()} have complete need indicators")


if __name__ == "__main__":
    main()
