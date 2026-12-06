"""Cross-mode travel time checks."""
import unittest

import numpy as np

from cpb_analysis.dashboard_routes import network_nearest
from cpb_analysis.route_checks import check_matrices, check_nearest, walkable_drive_minutes

WALK_KPH, HORIZON = 4.828032, 90


class RouteCheckTests(unittest.TestCase):
    def test_rules_on_single_blocks(self):
        times = {"drive": {"cpb": np.array([np.inf, 3, np.inf, 2, np.nan]), "any": np.array([np.inf, 3, 4, 2, np.nan])},
                 "walk": {"cpb": np.array([12, 40, 30, np.inf, 9]), "any": np.array([7, 40, 30, np.inf, 9])},
                 "bus": {"cpb": np.array([25, 20, np.inf, np.inf, 30]), "any": np.array([25, 20, 50, np.inf, 30])}}
        checked, _ = check_nearest(times, walk_kph=WALK_KPH, horizon_minutes=HORIZON)
        # Block 0 walks in 7/12 minutes, so it drives in at most that.
        self.assertEqual(checked["drive"]["any"][0], 7)
        self.assertEqual(checked["drive"]["cpb"][0], 12)
        # Bus or walk is never slower than walking.
        self.assertEqual(checked["bus"]["cpb"][2], 30)
        # Block 3 drives in 2 minutes but cannot walk at all: walking becomes unknown.
        self.assertTrue(np.isnan(checked["walk"]["any"][3]) and np.isnan(checked["walk"]["cpb"][3]))
        # An unknown snap stays unknown.
        self.assertTrue(np.isnan(checked["drive"]["cpb"][4]))
        self.assertEqual(checked["drive"]["cpb"][1], 3)

    def test_no_drive_route_becomes_unknown(self):
        times = {"drive": {"cpb": np.array([np.inf, np.inf]), "any": np.array([np.inf, 5])},
                 "walk": {"cpb": np.array([np.inf, np.inf]), "any": np.array([np.inf, np.inf])}}
        checked, counts = check_nearest(times, walk_kph=WALK_KPH, horizon_minutes=HORIZON)
        self.assertTrue(np.isnan(checked["drive"]["cpb"]).all())
        self.assertTrue(np.isnan(checked["drive"]["any"][0]))
        self.assertEqual(checked["drive"]["any"][1], 5)
        self.assertEqual(counts["drive_unknown/cpb"], 2)

    def test_matrix_and_nearest_forms_agree(self):
        rng = np.random.default_rng(7)
        blocks, branches = 400, 12
        networks = {"cpb": np.r_[np.ones(4, bool), np.zeros(8, bool)], "any": np.ones(branches, bool)}
        matrices = {mode: rng.uniform(.5, scale, (blocks, branches)) for mode, scale in
                    (("drive", 20), ("walk", 120), ("bus", 100))}
        for mode, matrix in matrices.items():
            matrix[matrix > HORIZON] = np.inf
            # Planted failures: whole rows unreachable, unreachable sub-networks, and whole rows unknown.
            matrix[rng.random(blocks) < .05] = np.inf
            matrix[np.ix_(rng.random(blocks) < .05, networks["cpb"])] = np.inf
            matrix[rng.random(blocks) < .03] = np.nan
        nearest = {mode: network_nearest(matrix, networks) for mode, matrix in matrices.items()}
        from_vectors, _ = check_nearest(nearest, walk_kph=WALK_KPH, horizon_minutes=HORIZON)
        from_matrix = check_matrices(matrices, networks, walk_kph=WALK_KPH, horizon_minutes=HORIZON)
        for mode in matrices:
            expected = network_nearest(from_matrix[mode], networks)
            for key in networks:
                np.testing.assert_array_equal(from_vectors[mode][key], expected[key], err_msg=f"{mode}/{key}")

    def test_rejects_scattered_unknown_times(self):
        matrices = {mode: np.full((3, 2), 5.0) for mode in ("drive", "walk")}
        matrices["drive"][0, 0] = np.nan
        with self.assertRaises(ValueError):
            check_matrices(matrices, {"cpb": np.array([True, False]), "any": np.ones(2, bool)},
                           walk_kph=WALK_KPH, horizon_minutes=HORIZON)

    def test_rules_never_lengthen_a_known_time(self):
        rng = np.random.default_rng(3)
        matrices = {mode: rng.uniform(1, 80, (50, 6)) for mode in ("drive", "walk", "bus")}
        networks = {"cpb": np.r_[True, True, False, False, False, False], "any": np.ones(6, bool)}
        checked = check_matrices(matrices, networks, walk_kph=WALK_KPH, horizon_minutes=HORIZON)
        for mode in matrices:
            known = ~np.isnan(checked[mode])
            self.assertTrue((checked[mode][known] <= matrices[mode][known]).all())

    def test_walkable_limit_is_about_five_minutes(self):
        self.assertAlmostEqual(walkable_drive_minutes(WALK_KPH, HORIZON), 4.91, places=2)


if __name__ == "__main__":
    unittest.main()
