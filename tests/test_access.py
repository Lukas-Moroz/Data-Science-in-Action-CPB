import unittest

import numpy as np
import pandas as pd

from cpb_analysis.access import (
    compute_access, evaluate_unique_reach, greedy_coverage,
    population_weighted_quintiles, rank_new_reach, summarize_equity,
)


def tracts():
    return pd.DataFrame({
        "geoid": ["a", "b", "c"], "population": [100., 200., 300.],
        "need_index": [.1, .5, .9], "need_quintile": [1, 3, 5],
        "nhpi_share": [.1, .2, .4],
    })


class AccessScoreTests(unittest.TestCase):
    def test_competing_catchments_share_supply_and_conserve_capacity(self):
        times = np.array([[5, np.inf], [5, 5], [np.inf, 5]])
        output = compute_access(times, tracts(), ["x", "y"], threshold_minutes=5)
        np.testing.assert_allclose(output.access_score_per_10000, [10000 / 300, 10000 / 300 + 10000 / 500, 10000 / 500])
        self.assertAlmostEqual((output.population * output.access_score_per_10000).sum() / 10000, 2)
        self.assertEqual(output.accessible_branch_count.tolist(), [1, 2, 1])

    def test_branch_capacity_and_exact_threshold_are_respected(self):
        times = np.array([[10.], [10.001], [np.inf]])
        output = compute_access(times, tracts(), ["x"], threshold_minutes=10, supply=[2])
        np.testing.assert_allclose(output.access_score_per_10000, [200, 0, 0])
        self.assertEqual(output.covered.tolist(), [True, False, False])

    def test_unknown_routes_are_not_unreachable_routes(self):
        times = np.array([[np.nan], [1], [2]])
        with self.assertRaisesRegex(ValueError, "Unknown"):
            compute_access(times, tracts(), ["x"])
        times[0, 0] = np.inf
        output = compute_access(times, tracts(), ["x"])
        self.assertFalse(output.covered.iloc[0])
        self.assertTrue(np.isinf(output.nearest_travel_minutes.iloc[0]))

    def test_dataframe_origin_destination_labels_are_aligned(self):
        times = pd.DataFrame([[5, 1], [3, 7], [12, 2]], index=["c", "a", "b"], columns=["y", "x"])
        output = compute_access(times, tracts(), ["x", "y"], 4)
        expected = compute_access(np.array([[7, 3], [2, 12], [1, 5]]), tracts(), ["x", "y"], 4)
        np.testing.assert_allclose(output.access_score_per_10000, expected.access_score_per_10000)
        with self.assertRaisesRegex(ValueError, "origins"):
            compute_access(times.rename(index={"a": "unknown"}), tracts(), ["x", "y"])

    def test_empty_network_is_unreachable_and_zero_access(self):
        output = compute_access(np.empty((3, 0)), tracts(), [])
        self.assertFalse(output.covered.any())
        self.assertTrue(np.isinf(output.nearest_travel_minutes).all())
        self.assertEqual(output.access_score_per_10000.sum(), 0)

    def test_supplied_statewide_quintiles_are_preserved(self):
        output = compute_access(np.ones((3, 1)), tracts(), ["x"])
        self.assertEqual(output.need_quintile.tolist(), [1, 3, 5])

    def test_unknown_population_negative_times_and_duplicate_ids_fail(self):
        broken = tracts()
        broken.loc[0, "population"] = np.nan
        with self.assertRaisesRegex(ValueError, "Population"):
            compute_access(np.ones((3, 1)), broken, ["x"])
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            compute_access(-np.ones((3, 1)), tracts(), ["x"])
        with self.assertRaisesRegex(ValueError, "unique"):
            compute_access(np.ones((3, 2)), tracts(), ["x", "x"])


class EquityTests(unittest.TestCase):
    def test_weighted_quintiles_keep_ties_and_missing_values(self):
        result = population_weighted_quintiles([0, 0, 1, np.nan], [100, 100, 800, 20])
        self.assertEqual(result.iloc[0], result.iloc[1])
        self.assertEqual(result.iloc[2], 2)  # Large tied mass leaves higher quintiles empty.
        self.assertTrue(pd.isna(result.iloc[3]))

    def test_spatial_intervals_and_fixed_quintile_comparison(self):
        q = np.tile(np.arange(1, 6), 3)
        frame = pd.DataFrame({
            "geoid": [str(i) for i in range(15)], "population": np.ones(15) * 100,
            "need_index": q / 5, "need_quintile": q,
            "nhpi_share": q / 10,
            "access_score_per_10000": 6 - q,
            "covered": q < 5,
            "nearest_travel_minutes": q * 5,
        })
        quintiles, gaps = summarize_equity(frame, blocks=np.repeat(["x", "y", "z"], 5), n_bootstrap=40)
        self.assertEqual(quintiles.population.tolist(), [300.] * 5)
        row = gaps.loc[(gaps.contrast == "highest_need_minus_lowest_need") & (gaps.metric == "access_score_per_10000")].iloc[0]
        self.assertAlmostEqual(row.estimate, -4)
        self.assertAlmostEqual(row.ci_low, -4)
        self.assertAlmostEqual(row.ci_high, -4)
        self.assertEqual(row.valid_refits, 40)

    def test_missing_race_share_is_excluded_from_both_population_groups(self):
        frame = compute_access(np.array([[1], [1], [np.inf]]), tracts(), ["x"])
        frame.loc[2, "nhpi_share"] = np.nan
        _, gaps = summarize_equity(frame, blocks=["x", "y", "z"], n_bootstrap=20)
        row = gaps.loc[gaps.contrast.eq("nhpi_minus_other_residents")].iloc[0]
        self.assertEqual(row.left_group_population, 50)
        self.assertEqual(row.right_group_population, 250)
        self.assertEqual(row.missing_nhpi_population, 300)

    def test_unreachable_time_is_reported_apart_from_conditional_travel_mean(self):
        frame = tracts()
        frame["need_quintile"] = 5
        access = compute_access(np.array([[5], [np.inf], [15]]), frame, ["x"], 10)
        quintiles, gaps = summarize_equity(access, blocks=["x", "y", "z"], n_bootstrap=20)
        row = quintiles.loc[quintiles.need_quintile.eq(5)].iloc[0]
        self.assertAlmostEqual(row.unreachable_or_over_horizon_population_fraction, 1 / 3)
        self.assertAlmostEqual(row.mean_nearest_minutes_among_finite_routes, 12.5)
        highlow = gaps.loc[gaps.contrast.eq("highest_need_minus_lowest_need")]
        self.assertTrue(highlow.estimate.isna().all())
        self.assertTrue(highlow.ci_low.isna().all())


class MarginalReachTests(unittest.TestCase):
    def test_mccully_only_reach_excludes_people_with_alternatives(self):
        times = np.array([[5, 30], [5, 5], [30, 5]])
        detail, summary = evaluate_unique_reach(times, tracts(), ["243616", "other"], threshold_minutes=10)
        self.assertEqual(detail.target_only.tolist(), [True, False, False])
        self.assertEqual(summary["target_only_population"], 100)
        self.assertEqual(summary["target_only_high_need_population"], 0)
        self.assertEqual(summary["covered_before_population"] - summary["covered_after_population"], 100)

    def test_only_branch_removal_is_whole_catchment_and_missing_need_not_high(self):
        frame = tracts()
        frame.loc[2, "need_quintile"] = pd.NA
        _, summary = evaluate_unique_reach(np.ones((3, 1)), frame, ["243616"])
        self.assertEqual(summary["target_only_population"], 600)
        self.assertEqual(summary["target_only_missing_need_population"], 300)
        self.assertEqual(summary["target_only_high_need_population"], 0)

    def test_candidate_gains_are_relative_to_common_base_and_reference(self):
        base = np.array([[5], [30], [30]])
        candidates = np.array([[5, 30], [5, 30], [30, 5]])
        result = rank_new_reach(base, candidates, tracts(), ["mccully_anchor", "candidate"], 10).set_index("site_id")
        self.assertEqual(result.loc["candidate", "new_population"], 300)
        self.assertEqual(result.loc["candidate", "new_high_need_population"], 300)
        self.assertEqual(result.loc["candidate", "additional_population_vs_reference"], 100)
        self.assertEqual(result.loc["mccully_anchor", "new_population"], 200)
        self.assertTrue(pd.isna(result.loc["mccully_anchor", "rank"]))

    def test_greedy_union_never_double_counts_and_stops_when_saturated(self):
        base = np.empty((3, 0))
        candidates = np.array([[5, 30, 5], [5, 5, 30], [30, 5, 5]])
        result = greedy_coverage(base, candidates, tracts(), ["a", "b", "c"], 10, max_sites=3)
        self.assertEqual(result.site_id.tolist(), [None, "b", "a"])
        self.assertEqual(result.marginal_population.tolist(), [0, 500, 100])
        self.assertEqual(result.cumulative_new_population.tolist(), [0, 500, 600])
        self.assertEqual(result.total_covered_high_need_population.iloc[-1], 300)

    def test_greedy_ties_are_order_independent_and_high_need_objective_supported(self):
        base = np.empty((3, 0))
        candidates = np.array([[30, 30], [30, 30], [5, 5]])
        first = greedy_coverage(base, candidates, tracts(), ["z", "a"], 10, objective="high_need_population")
        second = greedy_coverage(base, candidates[:, ::-1], tracts(), ["a", "z"], 10, objective="high_need_population")
        self.assertEqual(first.site_id.tolist(), [None, "a"])
        pd.testing.assert_frame_equal(first, second)


if __name__ == "__main__":
    unittest.main()
