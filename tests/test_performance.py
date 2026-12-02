"""Behavioral tests for cohort construction and neighborhood diagnostics."""

from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from cpb_analysis.performance import analyze_performance, build_trend_summary, load_cpb_history


def sample_history() -> pd.DataFrame:
    observations = {
        "243616": (100.0, 102.0),
        "peer": (100.0, 200.0),
        "zero": (500.0, 0.0),
        "missing": (100.0, np.nan),
    }
    return pd.DataFrame([
        {"branch_id": branch, "branch_name": branch, "year": year, "deposits_dollars": amount}
        for branch, values in observations.items()
        for year, amount in zip((2020, 2021), values)
    ])


def sample_predictions() -> pd.DataFrame:
    return pd.DataFrame([
        {"branch_id": "243616", "bank_id": "17308", "branch_name": "McCully", "year": 2025,
         "latitude": 21.3, "longitude": -157.83, "deposits_dollars": 50.0, "predicted_deposits_dollars": 100.0},
        {"branch_id": "rival1", "bank_id": "1", "branch_name": "Rival 1", "year": 2025,
         "latitude": 21.301, "longitude": -157.83, "deposits_dollars": 25.0, "predicted_deposits_dollars": 100.0},
        {"branch_id": "rival2", "bank_id": "2", "branch_name": "Rival 2", "year": 2025,
         "latitude": 21.299, "longitude": -157.83, "deposits_dollars": 100.0, "predicted_deposits_dollars": 100.0},
        {"branch_id": "other_cpb", "bank_id": "17308", "branch_name": "CPB neighbor", "year": 2025,
         "latitude": 21.3, "longitude": -157.831, "deposits_dollars": 800.0, "predicted_deposits_dollars": 100.0},
    ])


class PerformanceTests(unittest.TestCase):
    def test_history_units_zero_and_missing_are_distinct(self):
        wide = pd.DataFrame({
            "UNINUMBR": ["243616", "9"], "NAMEBR": ["McCully", "Peer"],
            "CERT": ["17308", "17308"], "STCNTYBR": ["15003", "15003"],
            "SIMS_LATITUDE": [21.3, 21.4], "SIMS_LONGITUDE": [-157.8, -157.9],
            "2020 DEPSUMBR": ["1,000", "0"], "2021 DEPSUMBR": ["1,100", None],
            "Unnamed: 37": [None, None],
        })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cpb.csv"
            wide.to_csv(path, index=False)
            history = load_cpb_history(path).set_index(["branch_id", "year"])
        self.assertEqual(history.loc[("243616", 2020), "deposits_dollars"], 1_000_000)
        self.assertEqual(history.loc[("9", 2020), "deposit_status"], "reported_zero")
        self.assertEqual(history.loc[("9", 2021), "deposit_status"], "missing")
        self.assertTrue(pd.isna(history.loc[("9", 2021), "deposits_dollars"]))

    def test_balanced_cohort_excludes_target_zero_and_missing(self):
        annual, growth = build_trend_summary(sample_history())
        last = annual.iloc[-1]
        self.assertEqual(last["peer_count"], 1)
        self.assertEqual(last["balanced_cohort_count"], 2)
        self.assertEqual(last["peer_median_index"], 200)
        self.assertAlmostEqual(last["balanced_cohort_median_index"], 151)
        self.assertAlmostEqual(last["target_index"], 102)
        self.assertFalse(growth.set_index("branch_id").loc["243616", "included_in_peer_median"])

    def test_missing_branch_year_is_excluded_from_cohort(self):
        history = sample_history()
        history = history.loc[~(history["branch_id"].eq("missing") & history["year"].eq(2021))]
        annual, growth = build_trend_summary(history)
        self.assertEqual(annual.iloc[-1]["peer_count"], 1)
        self.assertEqual(growth.set_index("branch_id").loc["missing", "missing_years"], 1)

    def test_local_adjustment_uses_geometric_mean_and_other_banks(self):
        summary, neighbors = analyze_performance(sample_predictions(), sample_history())
        # Other-bank geometric mean sqrt(0.25 * 1) = 0.5. CPB's ratio 8 is excluded.
        self.assertEqual(summary["other_bank_neighbor_count"], 2)
        self.assertAlmostEqual(summary["other_bank_neighbor_geometric_mean_ratio"], 0.5)
        self.assertAlmostEqual(summary["locally_adjusted_actual_predicted_ratio"], 1.0)
        self.assertEqual(summary["cpb_rank_highest_ratio_first"], 2)
        self.assertEqual(int(neighbors["used_for_local_benchmark"].sum()), 2)
        self.assertEqual(summary["prediction_year"], 2025)
        self.assertEqual(summary["trend_end_year"], 2021)

    def test_no_local_peers_returns_missing_adjustment(self):
        predictions = sample_predictions().loc[lambda x: x["bank_id"].eq("17308")]
        summary, _ = analyze_performance(predictions, sample_history())
        self.assertEqual(summary["other_bank_neighbor_count"], 0)
        self.assertIsNone(summary["other_bank_neighbor_geometric_mean_ratio"])
        self.assertIsNone(summary["locally_adjusted_actual_predicted_ratio"])
        self.assertIsNone(summary["all_other_bank_neighbors_below_prediction"])

    def test_multiple_years_and_invalid_predictions_are_rejected(self):
        predictions = sample_predictions()
        predictions.loc[0, "year"] = 2024
        with self.assertRaisesRegex(ValueError, "single year"):
            analyze_performance(predictions, sample_history())
        predictions = sample_predictions()
        predictions.loc[0, "predicted_deposits_dollars"] = 0
        with self.assertRaisesRegex(ValueError, "positive"):
            analyze_performance(predictions, sample_history())


if __name__ == "__main__":
    unittest.main()
