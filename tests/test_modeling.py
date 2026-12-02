import unittest

import numpy as np
import pandas as pd

from cpb_analysis.features import LOCATION_FEATURES
from cpb_analysis.modeling import cross_validate, rank_candidates, spatial_groups, spatial_splits


def sample_branches():
    rng = np.random.default_rng(1)
    n = 36
    frame = pd.DataFrame({
        "branch_id": ["243616"] + [str(i) for i in range(1, n)],
        "bank_id": ["17308"] * n,
        "county_fips": ["15003"] * n,
        "latitude": 21.2 + np.repeat(np.arange(12), 3) * .07,
        "longitude": -158 + np.tile([0, .002, .004], 12),
        "branch_age": rng.uniform(1, 50, n),
    })
    for feature in LOCATION_FEATURES:
        frame[feature] = rng.uniform(1, 5, n)
    frame["deposits_dollars"] = np.exp(16 + .6 * frame[LOCATION_FEATURES[0]] + rng.normal(0, .1, n))
    return frame


class ModelTests(unittest.TestCase):
    def test_entire_spatial_groups_stay_together_and_all_rows_test_once(self):
        groups = spatial_groups(sample_branches())
        tests = []
        for train, test in spatial_splits(groups, 5, 42):
            self.assertFalse(set(groups[train]) & set(groups[test]))
            tests.extend(test)
        self.assertEqual(sorted(tests), list(range(len(groups))))

    def test_held_out_outcome_cannot_change_its_prediction(self):
        frame = sample_branches()
        predicted, _ = cross_validate(frame)
        changed = frame.copy()
        changed.loc[0, "deposits_dollars"] *= 100
        after, _ = cross_validate(changed)
        self.assertAlmostEqual(predicted.loc[0, "predicted_deposits_dollars"],
                               after.loc[0, "predicted_deposits_dollars"])
        self.assertGreater(predicted.oof_log_residual.abs().sum(), 0)

    def test_paired_candidate_ratios_are_one_for_identical_features(self):
        frame = sample_branches()
        candidates = pd.concat([frame.iloc[[0]], frame.iloc[[0]]], ignore_index=True)
        candidates["site_id"] = ["mccully_anchor", "duplicate_address"]
        candidates["branch_id"] = ["243616", "new"]
        result = rank_candidates(frame, candidates, n_bootstrap=4)
        np.testing.assert_allclose(result.relative_score, 1)
        np.testing.assert_allclose(result.relative_score_p025, 1)
        np.testing.assert_allclose(result.relative_score_p975, 1)
        self.assertTrue(pd.isna(result.set_index("site_id").loc["mccully_anchor", "refit_win_fraction"]))

    def test_candidate_ranking_withholds_entire_mccully_block(self):
        frame = sample_branches()
        candidates = frame.iloc[[0, 8]].copy()
        candidates["site_id"] = ["mccully_anchor", "candidate"]
        candidates["branch_age"] = 10.0
        first = rank_candidates(frame, candidates, n_bootstrap=4)
        groups = spatial_groups(frame)
        frame.loc[groups == groups[0], "deposits_dollars"] *= 100
        second = rank_candidates(frame, candidates, n_bootstrap=4)
        np.testing.assert_allclose(first.relative_score, second.relative_score)
        np.testing.assert_allclose(first.refit_win_fraction, second.refit_win_fraction)

    def test_candidate_scenarios_must_hold_age_and_bank_constant(self):
        frame = sample_branches()
        candidates = frame.iloc[[0, 8]].copy()
        candidates["site_id"] = ["mccully_anchor", "candidate"]
        with self.assertRaisesRegex(ValueError, "same branch age"):
            rank_candidates(frame, candidates, n_bootstrap=4)
        candidates["branch_age"] = 10.0
        candidates.iloc[1, candidates.columns.get_loc("bank_id")] = "another_bank"
        with self.assertRaisesRegex(ValueError, "same bank"):
            rank_candidates(frame, candidates, n_bootstrap=4)

    def test_invalid_outcomes_and_small_group_count_fail(self):
        frame = sample_branches()
        frame.loc[0, "deposits_dollars"] = 0
        with self.assertRaises(ValueError):
            cross_validate(frame)
        with self.assertRaises(ValueError):
            list(spatial_splits(np.array(["a", "a", "b"]), 5))


if __name__ == "__main__":
    unittest.main()
