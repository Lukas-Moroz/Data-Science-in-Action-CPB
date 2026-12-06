"""Huff branch-pull model checks."""
import unittest

import numpy as np

from cpb_analysis.huff import decode_minutes, huff_probabilities


class HuffTests(unittest.TestCase):
    def test_rows_sum_to_one_and_unreachable_rows_are_zero(self):
        minutes = np.array([[5, 10, np.inf], [np.inf, np.nan, np.inf]])
        probability = huff_probabilities(minutes, [1, 1, 1], 2)
        np.testing.assert_allclose(probability.sum(axis=1), [1, 0])
        self.assertEqual(probability[0, 2], 0)

    def test_closer_and_larger_branches_draw_more(self):
        probability = huff_probabilities(np.array([[5, 10]]), [1, 1], 2)
        np.testing.assert_allclose(probability, [[.8, .2]])
        larger = huff_probabilities(np.array([[5, 5]]), [3, 1], 2)
        np.testing.assert_allclose(larger, [[.75, .25]])

    def test_zero_decay_splits_by_attractiveness_and_short_times_are_floored(self):
        np.testing.assert_allclose(huff_probabilities(np.array([[2, 40]]), [1, 3], 0), [[.25, .75]])
        np.testing.assert_allclose(huff_probabilities(np.array([[0, .5]]), [1, 1], 2), [[.5, .5]])

    def test_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):
            huff_probabilities(np.array([[1, 2]]), [1], 2)
        with self.assertRaises(ValueError):
            huff_probabilities(np.array([[1]]), [1], -1)
        with self.assertRaises(ValueError):
            huff_probabilities(np.array([[1]]), [np.nan], 2)

    def test_decodes_whatif_bytes(self):
        minutes = decode_minutes(np.array([0, 21, 120, 121, 255], dtype=np.uint8))
        self.assertEqual(minutes[:3].tolist(), [0, 10.5, 60])
        self.assertTrue(np.isinf(minutes[3]))
        self.assertTrue(np.isnan(minutes[4]))


if __name__ == "__main__":
    unittest.main()
