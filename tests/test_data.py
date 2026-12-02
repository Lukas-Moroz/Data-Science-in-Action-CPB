"""Checks for reproducible input snapshots and Census missing-value semantics."""

import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from cpb_analysis.data import (
    FDIC_FIELDS,
    FDIC_YEAR,
    SOURCES,
    _load_acs_table,
    _validate_payload,
    download_sources,
    validate_cache,
)


def create_cache(root):
    """Create small snapshots without depending on the real national downloads."""
    raw = Path(root) / "data" / "raw"
    raw.mkdir(parents=True)
    manifest = {}
    for name in SOURCES:
        payload = f"snapshot fixture for {name}".encode()
        (raw / name).write_bytes(payload)
        manifest[name] = {"sha256": hashlib.sha256(payload).hexdigest()}
    (raw / "manifest.json").write_text(json.dumps(manifest))
    return raw, manifest


class CacheTests(unittest.TestCase):
    def test_missing_manifest_fails_with_download_instruction(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(FileNotFoundError, "python -m cpb_analysis.data"):
                validate_cache(root)

    def test_changed_snapshot_is_rejected_by_load_and_download(self):
        with tempfile.TemporaryDirectory() as root:
            raw, _ = create_cache(root)
            (raw / "fdic_hi_sod_2026.json").write_bytes(b"changed after download")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                validate_cache(root)
            with patch("cpb_analysis.data.urlopen", side_effect=AssertionError("network called")):
                with self.assertRaisesRegex(ValueError, "Unverified or changed cache"):
                    download_sources(root)

    def test_missing_file_and_missing_manifest_entry_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            raw, manifest = create_cache(root)
            name = "hi_wac_S000_JT00_2022.csv.gz"
            original = (raw / name).read_bytes()
            (raw / name).unlink()
            with self.assertRaisesRegex(FileNotFoundError, "Missing public snapshot"):
                validate_cache(root)
            (raw / name).write_bytes(original)
            del manifest[name]
            (raw / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaisesRegex(FileNotFoundError, "Missing public snapshot"):
                validate_cache(root)

    def test_verified_cache_is_reused_without_network(self):
        with tempfile.TemporaryDirectory() as root:
            _, manifest = create_cache(root)
            with patch("cpb_analysis.data.urlopen", side_effect=AssertionError("network called")):
                self.assertEqual(validate_cache(root), manifest)
                self.assertEqual(download_sources(root), manifest)


class PayloadTests(unittest.TestCase):
    def test_fdic_refuses_incomplete_response_and_wrong_year(self):
        row = {field: 0 for field in FDIC_FIELDS.split(",")}
        row["YEAR"] = FDIC_YEAR
        payload = {"meta": {"total": 2}, "data": [{"data": row}]}
        with self.assertRaisesRegex(ValueError, "truncated"):
            _validate_payload("fdic_hi_sod_2026.json", json.dumps(payload).encode())
        payload["meta"]["total"] = 1
        row["YEAR"] -= 1
        with self.assertRaisesRegex(ValueError, "unexpected observation year"):
            _validate_payload("fdic_hi_sod_2026.json", json.dumps(payload).encode())
        row["YEAR"] = FDIC_YEAR
        del row["DEPSUMBR"]
        with self.assertRaisesRegex(ValueError, "lacks requested fields"):
            _validate_payload("fdic_hi_sod_2026.json", json.dumps(payload).encode())

    def test_html_error_pages_cannot_be_cached_as_data(self):
        html = b"<html><title>Missing Key</title></html>"
        with self.assertRaises(json.JSONDecodeError):
            _validate_payload("fdic_hi_sod_2026.json", html)
        with self.assertRaisesRegex(ValueError, "Invalid Census"):
            _validate_payload("acsdt5y2023-b19013.dat.gz", html)
        with self.assertRaisesRegex(ValueError, "Invalid Gazetteer"):
            _validate_payload("2023_gaz_tracts_15.txt", html)
        with self.assertRaises(gzip.BadGzipFile):
            _validate_payload("hi_wac_S000_JT00_2022.csv.gz", html)

    def test_lodes_requires_office_sector_columns(self):
        incomplete = gzip.compress(b"w_geocode,C000,CNS10\n150030001001000,4,1\n")
        with self.assertRaisesRegex(ValueError, "Invalid LODES"):
            _validate_payload("hi_wac_S000_JT00_2022.csv.gz", incomplete)


class CensusSummaryTests(unittest.TestCase):
    def test_suppressed_values_remain_missing_and_only_hawaii_tracts_load(self):
        text = (
            "GEO_ID|B19013_E001|B19013_M001\n"
            "1400000US15003000100|95000|12000\n"
            "1400000US15003000200|-666666666|-222222222\n"
            "1400000US15003000300|0|0\n"
            "1400000US06001000100|120000|10000\n"
            "0500000US15003|100000|900\n"
        )
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "acsdt5y2023-b19013.dat.gz"
            path.write_bytes(gzip.compress(text.encode()))
            frame = _load_acs_table(Path(raw), "b19013", "median_household_income").set_index("geoid")
            self.assertEqual(frame.index.tolist(), ["15003000100", "15003000200", "15003000300"])
            self.assertEqual(frame.loc["15003000100", "median_household_income"], 95000)
            self.assertEqual(frame.loc["15003000100", "median_household_income_moe"], 12000)
            self.assertTrue(pd.isna(frame.loc["15003000200", "median_household_income"]))
            self.assertTrue(pd.isna(frame.loc["15003000200", "median_household_income_moe"]))
            self.assertEqual(frame.loc["15003000300", "median_household_income"], 0)

    def test_duplicate_tract_rows_are_rejected(self):
        text = (
            "GEO_ID|B01003_E001|B01003_M001\n"
            "1400000US15003000100|1200|100\n"
            "1400000US15003000100|2400|200\n"
        )
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "acsdt5y2023-b01003.dat.gz"
            path.write_bytes(gzip.compress(text.encode()))
            with self.assertRaisesRegex(ValueError, "duplicate Hawaii tract"):
                _load_acs_table(Path(raw), "b01003", "population")


if __name__ == "__main__":
    unittest.main()
