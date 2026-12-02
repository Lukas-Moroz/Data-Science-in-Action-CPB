"""Scenario arithmetic, route encoding, and all-branch closure verification."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from cpb_analysis.whatif_metrics import coverage_changes
from cpb_analysis.whatif_routes import (
    CACHE, MODES, UNKNOWN, decode_minutes, encode_minutes, merge_candidates, nearest_three,
)

ROOT = Path(__file__).resolve().parents[1]
ROUTES = ROOT / "outputs/access_dashboard" / CACHE
STANDARDS = {"drive": 10, "walk": 15, "bus": 30}


class WhatifUnitTests(unittest.TestCase):
    def test_addition_and_removal_match_brute_force(self):
        options = np.array([[2., 8., 9.], [8., 4., 4.], [9., 9., 8.], [3., 3., 4.], [8., 8., 4.]])
        cpb, cpb_nearest = nearest_three(options[:, :2])
        any_branch, any_nearest = nearest_three(options)
        new_site = np.array([4., 6., 5., 6., 2.])
        baseline = options[:, :2].min(axis=1) <= 5
        baseline_any = options.min(axis=1) <= 5
        added = coverage_changes(cpb, any_branch, encode_minutes(new_site), 5)
        after_add = np.column_stack([options[:, :2], new_site]).min(axis=1) <= 5
        np.testing.assert_array_equal(added["changed"], after_add & ~baseline)
        np.testing.assert_array_equal(added["no_branch"], after_add & ~baseline & ~baseline_any)

        removed = coverage_changes(cpb, any_branch, encode_minutes(options[:, 0]), 5, remove_index=0,
                                   cpb_ids=cpb_nearest, any_ids=any_nearest)
        after_remove = options[:, 1] <= 5
        after_remove_any = options[:, 1:].min(axis=1) <= 5
        np.testing.assert_array_equal(removed["changed"], baseline & ~after_remove)
        np.testing.assert_array_equal(removed["no_branch"], baseline & ~after_remove & ~after_remove_any)
        np.testing.assert_array_equal(removed["reached"], after_remove)

    def test_unknown_routes_do_not_create_definite_changes(self):
        cpb = np.array([[UNKNOWN, UNKNOWN, UNKNOWN], [24, 30, 34]], dtype=np.uint8)
        added = coverage_changes(cpb, cpb, np.array([5, UNKNOWN], dtype=np.uint8), 10)
        np.testing.assert_array_equal(added["changed"], [False, False])
        np.testing.assert_array_equal(added["unknown"], [True, True])
        np.testing.assert_array_equal(added["reached"], [True, False])

    def test_merge_preserves_existing_sites_within_radius(self):
        points = pd.DataFrame({
            "site_id": ["center", "atm", "branch", "distant"],
            "priority": [2, 1, 0, 2],
            "latitude": [21.3001, 21.3002, 21.30, 21.301],
            "longitude": [-157.8] * 4,
        })
        kept, details = merge_candidates(points)
        self.assertEqual(kept.site_id.tolist(), ["branch", "distant"])
        self.assertEqual(details, {"branch": ["atm", "center"], "distant": []})

    def test_binary_round_trip_and_integer_threshold_parity(self):
        times = np.array([[0, .51, 5, 5.01, 60, 60.01, np.inf, np.nan],
                          [4, 25.5, 10, 19.01, 51, 54.51, np.inf, np.nan],
                          [6, 1.1, 8, 5.01, 2, 0, np.inf, np.nan]])
        codes = encode_minutes(times)
        self.assertEqual(codes[0].tolist(), [0, 2, 10, 11, 120, 121, 121, 255])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "site.bin"
            path.write_bytes(codes.tobytes(order="C"))
            binary = np.frombuffer(path.read_bytes(), dtype=np.uint8).reshape(times.shape)
        self.assertEqual(binary.size, 3 * times.shape[1])
        np.testing.assert_array_equal(encode_minutes(decode_minutes(binary)), codes)
        for minute in range(61):
            np.testing.assert_array_equal(binary <= minute * 2, times <= minute)


@unittest.skipUnless(ROUTES.exists(), "Run whatif to test all exported branches")
class OahuWhatifTests(unittest.TestCase):
    def test_second_route_matches_every_real_closure_at_the_standards(self):
        with np.load(ROUTES, allow_pickle=False) as routes:
            branch_ids = routes["branch_ids"]
            cpb = routes["cpb"]
            for mode in MODES:
                times = routes[f"branches_{mode}"]
                for j in np.flatnonzero(cpb):
                    with self.subTest(mode=mode, branch=branch_ids[j]):
                        for label, members in (("cpb", cpb), ("any", np.ones(len(cpb), dtype=bool))):
                            remaining = members.copy()
                            remaining[j] = False
                            brute = times[:, remaining].min(axis=1)
                            nearest = routes[f"nearest_{mode}_{label}"]
                            top = routes[f"top_{mode}_{label}"]
                            shortcut = np.where(nearest == j, top[:, 1], top[:, 0])
                            np.testing.assert_array_equal(shortcut, brute)
                            np.testing.assert_array_equal(shortcut <= STANDARDS[mode] * 2,
                                                          brute <= STANDARDS[mode] * 2)


if __name__ == "__main__":
    unittest.main()
