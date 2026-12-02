"""Unit and exported-artifact checks for the static map."""
import json
from collections import Counter, defaultdict
from pathlib import Path
import unittest

import numpy as np
import pandas as pd
from shapely import intersects_xy
from shapely.geometry import Polygon

from cpb_analysis.dashboard_export import (
    DATA_LIMIT, PEOPLE_PER_DOT, dashboard_initial_bytes, dot_counts, encode_block_times, load_block_polygons, sample_dots,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dashboard/data"


class ExportUnitTests(unittest.TestCase):
    def test_largest_remainder_conserves_group_totals(self):
        people = np.array([11, 31, 41, 91, 40.3, 0])
        counts = dot_counts(people)
        self.assertLessEqual(abs(counts - people / PEOPLE_PER_DOT).max(), 1)
        self.assertEqual(counts.sum(), int(np.floor(people.sum() / PEOPLE_PER_DOT + .5)))
        np.testing.assert_array_equal(counts, dot_counts(people))

    def test_seeded_rounded_dots_respect_polygon_holes(self):
        geometry = Polygon([(0, 0), (0, 1), (1, 1), (1, 0)], [[(.2, .2), (.2, .8), (.8, .8), (.8, .2)]])
        dots = sample_dots(geometry, 400, np.random.default_rng(42))
        self.assertEqual(dots, sample_dots(geometry, 400, np.random.default_rng(42)))
        xs, ys = np.asarray(dots).T
        self.assertTrue(intersects_xy(geometry, xs, ys).all())
        self.assertTrue(np.array_equal(np.round(xs, 5), xs))

    def test_encoded_times_keep_integer_coverage_and_unknown_distinct(self):
        raw = [4.75, 5.0, 5.001, 60.01, 61, np.inf, np.nan]
        values, unknown = encode_block_times(raw)
        self.assertEqual(values, [5, 5, 5.5, 61, 61, 61, None])
        self.assertEqual(unknown, 1 << 6)
        for cutoff in range(5, 61):
            self.assertEqual([value is not None and value <= cutoff for value in values],
                             [value <= cutoff for value in raw])


@unittest.skipUnless((DATA / "dots.json").exists(), "Run export-dashboard to check generated assets")
class ExportedMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dots = json.loads((DATA / "dots.json").read_text())
        cls.source_blocks = pd.read_csv(ROOT / "outputs/access_dashboard/blocks.csv",
                                        dtype={"block_geoid": str}, low_memory=False).set_index("block_geoid")
        cls.polygons = load_block_polygons(ROOT, set(cls.dots["block_ids"]))

    def test_group_dot_counts_and_locations(self):
        ids = self.dots["block_ids"]
        for key, dots in self.dots["groups"].items():
            with self.subTest(group=key):
                counts = Counter(block for _, _, block in dots)
                group_counts = (self.source_blocks.population if key == "all_residents" else
                                self.source_blocks.population.where(self.source_blocks.lmi.eq(True), 0)
                                if key == "lmi_residents" else self.source_blocks[key])
                self.assertLessEqual(abs(len(dots) - group_counts.sum() / PEOPLE_PER_DOT), 1)
                for i, geoid in enumerate(ids):
                    self.assertLessEqual(abs(counts[i] - group_counts.loc[geoid] / PEOPLE_PER_DOT), 1)
                by_block = defaultdict(list)
                for longitude, latitude, i in dots:
                    by_block[ids[i]].append((longitude, latitude))
                for geoid, points in by_block.items():
                    longitude, latitude = np.asarray(points).T
                    self.assertTrue(intersects_xy(self.polygons[geoid], longitude, latitude).all(), geoid)

    def test_budget_and_reach_cases(self):
        self.assertLess(dashboard_initial_bytes(DATA), DATA_LIMIT)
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
