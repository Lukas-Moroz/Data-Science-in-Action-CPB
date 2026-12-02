"""Behavioral checks for geography, self exclusion and comparable scenarios."""

import unittest

import numpy as np
import pandas as pd

from cpb_analysis.features import LOCATION_FEATURES, build_features, make_candidates
from cpb_analysis.geo import EARTH_RADIUS_KM, haversine_km


def branch_frame():
    return pd.DataFrame(
        {
            "branch_id": ["243616", "rival", "other_cpb", "other_county"],
            "bank_id": ["17308", "999", "17308", "999"],
            "bank_name": ["CPB", "Other", "CPB", "Other"],
            "branch_name": ["McCully", "Rival", "Other CPB", "Other county"],
            "county_fips": ["15003", "15003", "15003", "15001"],
            "latitude": [0.0, 0.0, 0.0, 0.0],
            "longitude": [0.0, 0.0, 0.02, 0.0],
            "year": [2025] * 4,
            "opened_year": [1950, 1960, 1970, 1980],
            "deposits_dollars": [100, 200, 300, 400],
        }
    )


def tract_frame():
    return pd.DataFrame(
        {
            "geoid": ["15003000100", "15003000200", "15001000100"],
            "county_fips": ["15003", "15003", "15001"],
            "latitude": [0.0, 0.0, 0.0],
            "longitude": [0.0, 0.02, 0.0],
            "population": [100.0, 200.0, 1000.0],
            "households": [20.0, 60.0, 300.0],
            "median_household_income": [10000.0, 20000.0, 90000.0],
            "jobs": [50.0, 70.0, 800.0],
            "office_jobs": [10.0, 20.0, 600.0],
        }
    )


class HaversineTests(unittest.TestCase):
    def test_distance_matrix_and_empty_inputs(self):
        result = haversine_km([[0, 0], [0, 1]], [[0, 0], [0, 2]])
        np.testing.assert_allclose(
            result, [[0, 222.390160467], [111.1950802335, 111.1950802335]], rtol=1e-10
        )
        self.assertEqual(haversine_km(np.empty((0, 2)), [[0, 0]]).shape, (0, 1))
        self.assertEqual(haversine_km([[0, 0]], np.empty((0, 2))).shape, (1, 0))

    def test_reject_invalid_coordinates(self):
        for bad in ([[91, 0]], [[0, np.nan]], [0, 0]):
            with self.assertRaises(ValueError):
                haversine_km(bad, [[0, 0]])


class FeatureTests(unittest.TestCase):
    def test_self_exclusion_preserves_colocated_rivals_and_county_boundary(self):
        branches = branch_frame()
        result = build_features(branches.iloc[[0]], branches, tract_frame()).iloc[0]
        self.assertEqual(result["log_nearest_other_branch_km"], 0)
        self.assertAlmostEqual(np.expm1(result["log_other_bank_branches_radius"]), 1)
        self.assertAlmostEqual(np.expm1(result["log_other_cpb_branches_radius"]), 1)
        self.assertAlmostEqual(np.expm1(result["log_population_radius"]), 300)
        self.assertAlmostEqual(np.expm1(result["log_jobs_radius"]), 120)
        self.assertAlmostEqual(np.expm1(result["log_mean_tract_income_radius"]), 17500)

    def test_boundary_is_inclusive_and_missing_is_not_zero(self):
        branches = branch_frame().iloc[[0]]
        tracts = tract_frame().iloc[[0]].copy()
        tracts["longitude"] = np.degrees(4.0 / EARTH_RADIUS_KM)
        tracts["jobs"] = np.nan
        result = build_features(branches, branches, tracts).iloc[0]
        self.assertAlmostEqual(np.expm1(result["log_population_radius"]), 100)
        self.assertTrue(np.isnan(result["log_jobs_radius"]))
        self.assertTrue(np.isnan(result["log_nearest_other_branch_km"]))
        self.assertEqual(result["log_other_bank_branches_radius"], 0)

    def test_suppressed_income_and_missing_households_stay_missing(self):
        branches, tracts = branch_frame(), tract_frame()
        tracts.loc[1, "median_household_income"] = -666666666
        result = build_features(branches.iloc[[0]], branches, tracts).iloc[0]
        self.assertTrue(np.isnan(result["log_mean_tract_income_radius"]))
        self.assertAlmostEqual(np.expm1(result["log_nearest_tract_income"]), 10000)
        result = build_features(
            branches.iloc[[0]], branches, tracts.drop(columns=["households"])
        ).iloc[0]
        self.assertTrue(np.isnan(result["log_mean_tract_income_radius"]))

    def test_features_do_not_depend_on_deposits(self):
        branches, tracts = branch_frame(), tract_frame()
        before = build_features(branches, branches, tracts)
        branches["deposits_dollars"] *= 99999
        after = build_features(branches, branches, tracts)
        pd.testing.assert_frame_equal(before[LOCATION_FEATURES], after[LOCATION_FEATURES])

    def test_relocation_anchor_matches_identical_candidate_location(self):
        branches, tracts = branch_frame(), tract_frame()
        candidates = make_candidates(branches, tracts, candidate_age=7)
        network = branches.loc[branches["branch_id"].ne("243616")]
        result = build_features(candidates, network, tracts).set_index("site_id")
        comparison = LOCATION_FEATURES + ["branch_age"]
        np.testing.assert_allclose(
            result.loc["mccully_anchor", comparison].to_numpy(dtype=float),
            result.loc["tract_15003000100", comparison].to_numpy(dtype=float),
        )
        self.assertTrue(result["branch_age"].eq(7).all())

    def test_candidates_exclude_empty_tracts_and_duplicate_ids_fail(self):
        branches, tracts = branch_frame(), tract_frame()
        tracts.loc[1, "population"] = 0
        candidates = make_candidates(branches, tracts)
        self.assertEqual(len(candidates), 3)  # two populated centroids plus anchor
        self.assertNotIn("tract_15003000200", candidates["site_id"].tolist())
        with self.assertRaises(ValueError):
            make_candidates(branches, pd.concat([tracts, tracts.iloc[[0]]]))
        with self.assertRaises(ValueError):
            make_candidates(branches, tracts, candidate_age=-1)


if __name__ == "__main__":
    unittest.main()
