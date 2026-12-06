import argparse
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from openpyxl import Workbook
from shapely.geometry import box

from cpb_analysis.access_dashboard import _sensitivity_rows, _tracts_with_lmi, _validate_parameters, add_access_arguments
from cpb_analysis.dashboard_demographics import Group, allocate_blocks, branch_reliance
from cpb_analysis.dashboard_metrics import (
    group_access, is_banking_desert, need_agreement, reliability_flag, representation_ratio, tract_access,
)
from cpb_analysis.dashboard_sources import FFIEC_DIR, FFIEC_NAME
from cpb_analysis.ffiec import DICTIONARY, load_lmi
from cpb_analysis.routing import build_road_graph, road_travel_matrix


class BlockAllocationTests(unittest.TestCase):
    def test_population_groups_and_moes_conserve_tract_totals(self):
        blocks = pd.DataFrame({
            "block_geoid": ["a1", "a2", "b1"], "geoid": ["a", "a", "b"], "population_2020": [10, 30, 5],
        })
        tracts = pd.DataFrame({"population": [100, 25], "group": [24, np.nan], "group_moe": [8, np.nan]},
                              index=["a", "b"])
        allocated = allocate_blocks(blocks, tracts, list(tracts.columns))
        self.assertEqual(allocated.population.tolist(), [25, 75, 25])
        self.assertEqual(allocated.group.tolist()[:2], [6, 18])
        pd.testing.assert_frame_equal(allocated.groupby("geoid").sum(min_count=1)[tracts.columns],
                                      tracts.rename_axis("geoid").astype(float))


class MetricTests(unittest.TestCase):
    def test_representation_example_and_shared_tract_uncertainty(self):
        self.assertAlmostEqual(representation_ratio(83, 500, 200, 1000), .83)
        blocks = pd.DataFrame({"geoid": ["a", "b"], "population_2020": [100, 100]})
        tracts = pd.DataFrame({
            "population": [500, 500], "population_moe": [25, 25],
            "nhpi": [83, 117], "nhpi_moe": [9, 12],
        }, index=["a", "b"])
        ratios, curves = group_access(blocks, tracts, {}, [Group("nhpi", "NHPI", "B02001")],
                                      np.array([10., np.inf]), np.array([5., 10.]), 10., .40, 1.645)
        self.assertAlmostEqual(ratios.representation_ratio.iloc[0], .83)
        self.assertGreater(ratios.representation_ratio_moe.iloc[0], 0)
        np.testing.assert_allclose(curves.share_reached, [0, 83 / 200])

    def test_inclusive_desert_radii_and_tract_exception(self):
        for category, cutoff in [("urban", 2), ("suburban", 5), ("rural", 10)]:
            with self.subTest(category=category):
                self.assertFalse(is_banking_desert(cutoff, False, category))
                self.assertTrue(is_banking_desert(cutoff + .00001, False, category))
                self.assertFalse(is_banking_desert(cutoff + 100, True, category))
        self.assertIs(is_banking_desert(np.nan, False, "urban"), pd.NA)

    def test_reliability_flags_respect_boundary_missing_and_zero(self):
        result = reliability_flag([100, 100, 0, 0, np.nan], [65.8, 66, 0, 1, 10])
        self.assertEqual(result.tolist(), [False, True, False, True, pd.NA])

    def test_display_states_use_aggregate_error_and_keep_every_group(self):
        blocks = pd.DataFrame({"geoid": ["a", "b", "c"], "population_2020": [100, 100, 100]})
        tracts = pd.DataFrame({
            "population": [1000, 1000, 1000], "population_moe": [5, 5, 5],
            "reliable": [100, 100, 0], "reliable_moe": [3, 3, 10],
            "sparse": [2, 1, 0], "sparse_moe": [20, 10, 1],
            "empty": [0, 0, 0], "empty_moe": [2, 2, 2],
            "unknown": [np.nan, 5, 6], "unknown_moe": [np.nan, 1, 1],
        }, index=blocks.geoid)
        groups = [Group(key, key, "B02001") for key in ("reliable", "sparse", "empty", "unknown", "all_residents")]
        ratios, curves = group_access(blocks, tracts, {}, groups, np.array([10., np.inf, np.inf]),
                                      np.array([10.]), 10., .40, 1.645)
        expected = {"reliable": "show", "sparse": "too_few_to_measure", "empty": "no_residents"}
        for table in (ratios, curves.loc[curves.group.ne("all_residents")]):
            self.assertEqual(len(table), 4)
            self.assertEqual(table.set_index("group").display_status.dropna().to_dict(), expected)
            self.assertTrue(table.loc[table.group.ne("unknown"), "any_tract_input_high_error"].all())
            self.assertTrue(table.loc[table.group.eq("unknown"), "aggregate_high_relative_error"].isna().all())
            self.assertNotIn("high_relative_error", table)
        self.assertTrue(curves.loc[curves.group.eq("all_residents"), "display_status"].isna().all())

    def test_need_agreement_missing_lmi_preserves_score_range(self):
        tracts = pd.DataFrame({
            "population": [100, 200, 300], "lmi": pd.array([False, True, pd.NA], dtype="boolean"),
            "reliance_income_rate": [.1, .2, .3], "poverty_rate": [.1, .2, .3],
            "disability_rate": [.1, .2, .3], "nhpi_combination_share": [.1, .2, .3],
        })
        scores, _ = need_agreement(tracts)
        self.assertEqual(scores.need_agreement.tolist(), [0, 1, pd.NA])
        self.assertEqual(scores.need_agreement_minimum.tolist(), [0, 1, 4])
        self.assertEqual(scores.need_agreement_maximum.tolist(), [0, 1, 5])

    def test_lmi_only_restricts_counts_in_tracts_with_known_flags(self):
        blocks = pd.DataFrame({"geoid": ["a", "a", "b", "c"], "population_2020": [25, 75, 100, 100]})
        tracts = pd.DataFrame({"population": [100., 100., 100.], "population_moe": [10., 10., 10.],
                              "reliant_income": [10., 10., 10.], "reliant_income_moe": [1., 1., 1.],
                              "reliant_age": [5., 5., 5.], "reliant_age_moe": [1., 1., 1.]},
                             index=["a", "b", "c"])
        lmi = pd.DataFrame({"lmi": pd.array([True, False, pd.NA], dtype="boolean")}, index=tracts.index)
        enriched = _tracts_with_lmi(tracts, lmi)
        times = np.array([10., 15., np.inf, np.inf])
        result = tract_access(blocks, enriched, times, 10., .4, 1.645)
        self.assertEqual(result.underserved_population.tolist(), [75., 100., 100.])
        np.testing.assert_allclose(result.underserved_lmi_residents, [75., 0., np.nan], equal_nan=True)
        self.assertAlmostEqual(result.loc["a", "underserved_lmi_residents_moe"], 7.5)

    def test_islandwide_lmi_ratio_and_scenario_keep_unknown_tract_in_reference(self):
        blocks = pd.DataFrame({"geoid": ["a", "a", "b", "c"], "population_2020": [25, 75, 100, 200]})
        tracts = pd.DataFrame({"population": [100., 100., 200.], "population_moe": [10., 10., 10.]},
                              index=["a", "b", "c"])
        lmi = pd.DataFrame({"ffiec_income_level": ["low", "unknown", "upper"],
                            "lmi": pd.array([True, pd.NA, False], dtype="boolean")}, index=tracts.index)
        tracts = _tracts_with_lmi(tracts, lmi)
        groups = [Group("lmi_residents", "Residents of LMI tracts", "FFIEC 2026")]
        ratios, curves = group_access(blocks, tracts, {}, groups, np.array([5., 40., 20., 10.]),
                                      np.array([10., 20.]), 10., .40, 1.645)
        ratio = ratios.iloc[0]
        self.assertEqual((ratio.reference_total, ratio.reference_reached), (400., 225.))
        self.assertEqual((ratio.group_total, ratio.group_reached, ratio.lmi_unknown_population), (100., 25., 100.))
        self.assertAlmostEqual(ratio.representation_ratio, 4 / 9)
        self.assertAlmostEqual(ratio.lmi_unknown_as_lmi_ratio, 2 / 9)
        # With one LMI tract, its reach share is fixed as its population varies.
        gradient = .25 / 225 * (1 - 400 / 225 * np.array([.25, 0., 1.]))
        self.assertAlmostEqual(ratio.representation_ratio_moe, np.linalg.norm(gradient * 10))
        self.assertEqual(ratio.display_status, "show")
        np.testing.assert_allclose(curves.representation_ratio, [4 / 9, 4 / 13])
        np.testing.assert_allclose(curves.lmi_unknown_as_lmi_ratio, [2 / 9, 10 / 13])
        np.testing.assert_allclose(curves.share_reached, [.25, .25])
        self.assertEqual(curves.display_status.tolist(), ["show", "show"])

    def test_fdic_income_and_age_mapping(self):
        # Give each ACS source line its own tract so every bin is checked
        # against its assigned FDIC weight, including 55–59/60–64 and tenure splits.
        cases = {
            "B19001": ({2: .274, 3: .274, 4: .278, 5: .278, 6: .278, 7: .214, 8: .214, 9: .214,
                        10: .214, 11: .157, 12: .157, 13: .082, 14: .082, 15: .082, 16: .082, 17: .082}, "income"),
            "B19037": ({2: .055, 53: .304}, "age"),
            "B25007": ({4: .046, 14: .046, 5: .064, 15: .064, 6: .103, 16: .103, 7: .158,
                        8: .158, 17: .158, 18: .158}, "age"),
        }
        index = pd.Index(f"{table}_{line}" for table, (values, _) in cases.items() for line in values)
        tables = {}
        for table, (values, _) in cases.items():
            tables[table] = pd.DataFrame(0., index=index, columns=[
                f"{table}_{stat}{line:03d}" for line in values for stat in "EM"])
            for line in values:
                tables[table].loc[f"{table}_{line}", f"{table}_E{line:03d}"] = 100.
        result = branch_reliance(tables)
        for table, (values, model) in cases.items():
            for line, rate in values.items():
                self.assertAlmostEqual(result.loc[f"{table}_{line}", f"reliant_{model}"], rate * 100)


class GateRoutingTests(unittest.TestCase):
    def test_zero_gate_delay_is_primary_and_three_and_ten_are_sensitivities(self):
        parser = argparse.ArgumentParser()
        add_access_arguments(parser)
        args = parser.parse_args([])
        _validate_parameters(args)
        delays = (args.gate_delay_minutes, *args.gate_sensitivity_minutes)
        routes = {("drive", delay, args.walk_mph): {"cpb": np.array([5. + delay])} for delay in delays}
        summary = _sensitivity_rows(pd.DataFrame({"population": [100]}), routes, {"drive": 10}, args)
        self.assertEqual(summary.set_index("gate_delay_minutes").primary.to_dict(), {0: True, 3: False, 10: False})

    def test_inside_trip_can_leave_with_delay_and_outside_trip_cannot_enter(self):
        nodes = [{"type": "node", "id": i, "lat": 21.3, "lon": -157.8 + i / 1000} for i in range(6)]
        ways = [
            {"type": "way", "nodes": [0, 1, 2], "tags": {"highway": "residential", "access": "private"}},
            {"type": "way", "nodes": [2, 3], "tags": {"highway": "residential"}},
            {"type": "way", "nodes": [3, 4, 5], "tags": {"highway": "residential", "access": "private"}},
        ]
        homes = pd.DataFrame({"latitude": [21.3] * 4, "longitude": [-157.8 + i / 1000 for i in (0, 1, 3, 5)]})
        areas = {"base": box(-157.801, 21.29, -157.7985, 21.31),
                 "another_base": box(-157.7965, 21.29, -157.7945, 21.31)}
        for mode in ("drive", "walk"):
            with self.subTest(mode=mode):
                graph = build_road_graph({"elements": nodes + ways}, mode, restricted_areas=areas)
                baseline, _ = road_travel_matrix(graph.with_gate_delay(0), homes, homes, reverse=True)
                delayed, _ = road_travel_matrix(graph.with_gate_delay(3), homes, homes, reverse=True)
                self.assertAlmostEqual(delayed[0, 2] - baseline[0, 2], 3)
                self.assertAlmostEqual(delayed[0, 1], baseline[0, 1])
                self.assertTrue(np.isinf(delayed[2, 0]))
                self.assertTrue(np.isinf(delayed[0, 3]))


    def test_private_roads_are_exit_only(self):
        # Public road 0-1-2, a gated street 2-3-4 behind it, and a private shortcut 0-5-2.
        nodes = [{"type": "node", "id": i, "lat": 21.3, "lon": -157.8 + i / 1000} for i in range(5)]
        nodes.append({"type": "node", "id": 5, "lat": 21.3001, "lon": -157.799})
        ways = [
            {"type": "way", "nodes": [0, 1, 2], "tags": {"highway": "residential", "maxspeed": "5 mph"}},
            {"type": "way", "nodes": [2, 3, 4], "tags": {"highway": "residential", "access": "private"}},
            {"type": "way", "nodes": [0, 5, 2], "tags": {"highway": "service", "access": "private"}},
        ]
        points = pd.DataFrame({"latitude": [21.3, 21.3], "longitude": [-157.8, -157.796]})
        graph = build_road_graph({"elements": nodes + ways}, "drive", restricted_areas={})
        times, _ = road_travel_matrix(graph, points, points, reverse=True)
        self.assertTrue(np.isfinite(times[1, 0]), "a resident behind the gate can drive out")
        self.assertTrue(np.isinf(times[0, 1]), "no trip enters the gated street")
        public_only = 2 / 1000 * 111 * np.cos(np.radians(21.3)) / (5 * 1.609344) * 60
        self.assertGreater(times[1, 0], public_only, "the private shortcut is not used")

    def test_public_streets_behind_a_private_gate_road_can_leave(self):
        # Island road 0-1-2-3, a private gate road 3-4, and public-tagged streets 4-5-6 inside the gate.
        nodes = [{"type": "node", "id": i, "lat": 21.3, "lon": -157.8 + i / 1000} for i in range(7)]
        ways = [
            {"type": "way", "nodes": [0, 1, 2, 3], "tags": {"highway": "residential"}},
            {"type": "way", "nodes": [3, 4], "tags": {"highway": "service", "access": "private"}},
            {"type": "way", "nodes": [4, 5, 6], "tags": {"highway": "residential"}},
        ]
        points = pd.DataFrame({"latitude": [21.3, 21.3], "longitude": [-157.8, -157.794]})
        graph = build_road_graph({"elements": nodes + ways}, "drive", restricted_areas={})
        times, _ = road_travel_matrix(graph, points, points, reverse=True)
        self.assertTrue(np.isfinite(times[1, 0]), "residents inside the gate can drive out")
        self.assertTrue(np.isinf(times[0, 1]), "no trip drives in through the gate")


class FFIECTests(unittest.TestCase):
    def test_missing_ffiec_mentions_download_and_path(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "CensusFlatFile2026.zip"):
                load_lmi(directory)

    def test_reads_headerless_zip_dictionary_and_preserves_unknowns(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / FFIEC_DIR
            raw.mkdir(parents=True)
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Data Dictionary"
            sheet.append(["Index", "Description"])
            for index, description in (
                (3, "Key field. FIPS state code."),
                (4, "Key field. FIPS county code."),
                (5, "Key field. Census tract. Implied decimal point."),
                (15, "Income indicator, which identifies low (1) through upper (4)."),
            ):
                sheet.append([index, description])
            workbook.save(raw / DICTIONARY)
            records = [("003", "000101", "1"), ("003", "000102", "2"), ("003", "000103", "3"),
                       ("003", "000104", "4"), ("003", "000105", "0"), ("001", "000101", "1"),
                       ("003", "999999", "0")]
            csv_text = "\n".join(",".join(["2026", "46520", "15", county, tract, *[""] * 9, income])
                                 for county, tract, income in records)
            with ZipFile(raw / FFIEC_NAME, "w") as archive:
                archive.writestr("CensusFlatFile2026.csv", csv_text.encode("utf-8-sig"))
            result = load_lmi(directory)
            self.assertEqual(result.lmi.tolist(), [True, True, False, False, pd.NA])
            self.assertEqual(result.ffiec_income_level.tolist(), ["low", "moderate", "middle", "upper", "unknown"])
            self.assertTrue((raw / "manifest.json").exists())

    def test_official_2026_honolulu_tract_counts(self):
        source = Path(__file__).resolve().parents[1] / FFIEC_DIR
        files = [source / FFIEC_NAME, source / DICTIONARY]
        if not all(path.is_file() for path in files):
            self.skipTest("Official 2026 FFIEC snapshots were not placed in data/raw/ffiec")
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / FFIEC_DIR
            raw.mkdir(parents=True)
            for path in files:
                (raw / path.name).symlink_to(path)
            result = load_lmi(directory)
        self.assertEqual(len(result), 330)
        self.assertEqual(result.ffiec_income_level.value_counts().to_dict(),
                         {"low": 11, "moderate": 81, "middle": 135, "upper": 83, "unknown": 20})
        self.assertEqual(int(result.lmi.sum()), 92)
        self.assertEqual(int(result.lmi.isna().sum()), 20)


if __name__ == "__main__":
    unittest.main()
