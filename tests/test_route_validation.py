"""Route validation against OSRM, with the network replaced by a fake server."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from cpb_analysis.route_validation import OsrmTable, agreement, nearest, osrm_minutes, sample_blocks


def fake_server(seconds_per_km):
    """Answer table requests with straight-line time; the last destination has no route."""
    def fetch(url):
        parsed = urlsplit(url)
        coords = [tuple(map(float, pair.split(","))) for pair in parsed.path.split("/")[-1].split(";")]
        query = parse_qs(parsed.query)
        sources = [int(i) for i in query["sources"][0].split(";")]
        targets = [int(i) for i in query["destinations"][0].split(";")]
        km = lambda a, b: 111 * np.hypot(a[0] - b[0], a[1] - b[1])
        distances = [[km(coords[s], coords[t]) * 1000 for t in targets] for s in sources]
        durations = [[d / 1000 * seconds_per_km for d in row] for row in distances]
        for row in durations:
            row[-1] = None
        return {"code": "Ok", "durations": durations, "distances": distances}
    return fetch


class RouteValidationTests(unittest.TestCase):
    def test_nearest_keeps_unknown_rows_unknown(self):
        minutes = np.array([[3, 9, np.nan], [np.nan, np.nan, np.nan], [np.inf, 4, 2]])
        result = nearest(minutes, np.array([True, True, False]))
        self.assertEqual(result[0], 3)
        self.assertTrue(np.isnan(result[1]))
        self.assertEqual(result[2], 4)

    def test_sample_draws_known_and_unknown_blocks_separately(self):
        population = np.r_[np.full(50, 10.0), np.zeros(5), np.full(10, 3.0)]
        unknown = np.r_[np.zeros(55, bool), np.ones(10, bool)]
        blocks, kind = sample_blocks(population, unknown, 20, 4, seed=1)
        self.assertEqual(len(set(blocks)), 24)
        self.assertTrue((~unknown[blocks[kind == "random"]]).all() and (population[blocks] > 0).all())
        self.assertTrue(unknown[blocks[kind == "unknown"]].all())

    def test_requests_are_cached_and_offline_reads_the_cache(self):
        block_xy = np.array([[21.30, -157.85], [21.40, -157.95], [21.35, -157.90], [21.31, -157.86]])
        branch_xy = np.array([[21.305, -157.855], [21.39, -157.94], [21.50, -158.00], [21.36, -157.91]])
        cpb = np.array([True, False, False, True])
        blocks = np.arange(4)
        with tempfile.TemporaryDirectory() as cache:
            online = OsrmTable(cache, fetch=fake_server(60))
            first = osrm_minutes(online, "drive", blocks, block_xy, branch_xy, cpb)
            self.assertEqual(online.sent, 2)
            offline = OsrmTable(cache, offline=True, fetch=lambda url: self.fail("sent a request offline"))
            second = osrm_minutes(offline, "drive", blocks, block_xy, branch_xy, cpb)
            for key in first:
                np.testing.assert_array_equal(first[key], second[key])
            stored = json.loads(next(Path(cache).iterdir()).read_text())
            self.assertEqual(set(stored), {"durations", "distances"})
        # One minute per km, so block 0 is about 0.8 km (0.8 min) from the CPB branch beside it.
        self.assertAlmostEqual(first["cpb"][0], 111 * np.hypot(.005, .005) / 1, places=1)
        self.assertLessEqual(first["any"][1], first["cpb"][1])

    def test_walk_uses_the_dashboard_walking_speed(self):
        block_xy, branch_xy = np.array([[21.30, -157.85]]), np.array([[21.30, -157.85 + 1 / 111], [21.9, -158.2]])
        with tempfile.TemporaryDirectory() as cache:
            minutes = osrm_minutes(OsrmTable(cache, fetch=fake_server(1)), "walk", np.arange(1), block_xy, branch_xy,
                                   np.array([True, False]))
        # 1 km at 3 mph is about 12.4 minutes, whatever the server's own walking speed.
        self.assertAlmostEqual(minutes["cpb"][0], 60 / 4.828032, places=1)

    def test_agreement_counts_threshold_disagreements(self):
        ours = np.array([5, 8, 12, 20, np.nan, np.inf])
        osrm = np.array([6, 11, 9, 21, 4, 5])
        result = agreement(ours, osrm, 10)
        self.assertEqual(result["blocks"], 4)
        self.assertEqual(result["ours_within_10_osrm_not"], 1)
        self.assertEqual(result["osrm_within_10_ours_not"], 1)
        self.assertEqual(result["same_side_of_10_minutes"], 0.5)


if __name__ == "__main__":
    unittest.main()
