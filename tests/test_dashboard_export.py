"""Unit and exported-artifact checks for the static map."""
import json
from pathlib import Path
import unittest

import numpy as np

from cpb_analysis.dashboard_export import DATA_LIMIT, dashboard_initial_bytes, encode_block_times

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dashboard/data"


class ExportUnitTests(unittest.TestCase):
    def test_encoded_times_keep_integer_coverage_and_unknown_distinct(self):
        raw = [4.75, 5.0, 5.001, 60.01, 61, np.inf, np.nan]
        values, unknown = encode_block_times(raw)
        self.assertEqual(values, [5, 5, 5.5, 61, 61, 61, None])
        self.assertEqual(unknown, 1 << 6)
        for cutoff in range(5, 61):
            self.assertEqual([value is not None and value <= cutoff for value in values],
                             [value <= cutoff for value in raw])


@unittest.skipUnless((DATA / "summary.json").exists(), "Run export-dashboard to check generated assets")
class ExportedMapTests(unittest.TestCase):
    def test_budget_and_reach_cases(self):
        self.assertLess(dashboard_initial_bytes(DATA), DATA_LIMIT)
        self.assertFalse((DATA / "dots.json").exists(), "The dot layer is retired; remove dots.json")
        reach = json.loads((DATA / "reach.geojson").read_text())
        summary = json.loads((DATA / "summary.json").read_text())
        cases = summary["reach_cases"]
        for feature in reach["features"]:
            self.assertIn(feature["geometry"]["type"], {"LineString", "MultiLineString"})
            membership = summary["reach_memberships"][feature["properties"]["membership"]]
            self.assertTrue(all(0 <= index < len(cases) for index in membership))
        for mode in summary["standards"]:
            self.assertTrue(any(case[1] == mode for case in cases))
        self.assertEqual({case[2] for case in cases}, set(summary["reach_minutes"]))


if __name__ == "__main__":
    unittest.main()
