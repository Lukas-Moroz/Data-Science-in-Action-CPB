import gzip
import tempfile
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from cpb_analysis.need import NEED_COMPONENTS, _read_table, add_need_index, load_need_data


class NeedIndexTests(unittest.TestCase):
    def test_higher_barriers_receive_higher_index_and_race_is_not_used(self):
        frame = pd.DataFrame({name: [0.1, 0.2, 0.5, 0.8, 0.9] for name in NEED_COMPONENTS})
        frame["nhpi_share"] = [1, 0, 1, 0, 1]
        result = add_need_index(frame)
        self.assertTrue(result.need_index.is_monotonic_increasing)
        self.assertEqual(result.need_quintile.tolist(), [1, 2, 3, 4, 5])
        frame["nhpi_share"] = [0, 1, 0, 1, 0]
        np.testing.assert_allclose(result.need_index, add_need_index(frame).need_index)

    def test_incomplete_components_do_not_silently_average(self):
        frame = pd.DataFrame({name: [0.1, 0.8] for name in NEED_COMPONENTS})
        frame.loc[1, "poverty_rate"] = np.nan
        result = add_need_index(frame)
        self.assertTrue(pd.isna(result.loc[1, "need_index"]))
        self.assertTrue(pd.isna(result.loc[1, "need_quintile"]))
        self.assertEqual(result.need_component_count.tolist(), [6, 5])

    def test_ties_have_identical_scores_and_groups(self):
        frame = pd.DataFrame({name: [0.2, 0.2, 0.9] for name in NEED_COMPONENTS})
        result = add_need_index(frame)
        self.assertEqual(result.need_index.iloc[0], result.need_index.iloc[1])
        self.assertEqual(result.need_quintile.iloc[0], result.need_quintile.iloc[1])

    def test_invalid_rates_fail(self):
        frame = pd.DataFrame({name: [0.2] for name in NEED_COMPONENTS})
        frame.loc[0, "no_vehicle_rate"] = 1.1
        with self.assertRaises(ValueError):
            add_need_index(frame)

    def test_missing_cache_never_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                load_need_data(directory)


class DemographicSourceTests(unittest.TestCase):
    def test_scope_and_suppression_keep_zero_distinct_from_missing(self):
        payload = (
            "GEO_ID|B02001_E001|B02001_M001|B02001_E006|B02001_M006\n"
            "1400000US15003000100|100|10|0|0\n"
            "1400000US15003000200|200|20|-666666666|-999999999\n"
            "1400000US06003000100|300|30|50|5\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "acsdt5y2023-b02001.dat.gz"
            path.write_bytes(gzip.compress(payload.encode()))
            result = _read_table(Path(directory), "B02001", [1, 6])
        self.assertEqual(result.geoid.tolist(), ["15003000100", "15003000200"])
        self.assertEqual(result.B02001_E006.iloc[0], 0)
        self.assertTrue(pd.isna(result.B02001_E006.iloc[1]))

    def test_duplicate_tracts_rejected(self):
        payload = "GEO_ID|B02001_E001|B02001_M001\n" + "1400000US15003000100|100|10\n" * 2
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "acsdt5y2023-b02001.dat.gz").write_bytes(gzip.compress(payload.encode()))
            with self.assertRaises(ValueError):
                _read_table(Path(directory), "B02001", [1])


if __name__ == "__main__":
    unittest.main()
