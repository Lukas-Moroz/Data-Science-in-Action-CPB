import json
import unittest
from pathlib import Path

import numpy as np

from cpb_analysis.site_ranking import (MAX_OVERLAP, ROWS, STANDARD, TICKS, UNKNOWN, choose_rows, deposit_band,
                                       gained_blocks, tract_weights, weighted)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dashboard/data"


class SiteRankingUnits(unittest.TestCase):
    def test_margins_add_within_a_tract_and_combine_across_tracts(self):
        weights = tract_weights(np.array([True, True, True]), np.array([0, 0, 1]), np.array([.25, .25, 1.]), 2)
        value, moe = weighted(weights, [[100, 40], [50, 30]])
        self.assertAlmostEqual(value, 100)
        self.assertAlmostEqual(moe, np.hypot(.5 * 40, 30))

    def test_only_known_blocks_beyond_reach_can_gain(self):
        before = np.array([30, 10, UNKNOWN, 30])
        site = np.array([10, 0, 0, UNKNOWN])
        self.assertEqual(gained_blocks(before, site, 20).tolist(), [True, False, False, False])

    def test_a_site_mostly_reaching_people_already_covered_is_skipped(self):
        masks = {"a": np.array([1, 1, 1, 0, 0], bool), "b": np.array([1, 1, 0, 0, 0], bool),
                 "c": np.array([0, 0, 0, 1, 1], bool)}
        self.assertEqual(choose_rows(["a", "b", "c"], masks, np.ones(5), rows=5, max_overlap=.1), ["a", "c"])

    def test_deposit_bands(self):
        self.assertEqual([deposit_band(r) for r in (.49, .5, 1, 2, 2.01)], ["below", "about", "about", "about", "above"])


class PublishedRanking(unittest.TestCase):
    """The published list must equal what the What-if panel computes for the same sites."""

    @classmethod
    def setUpClass(cls):
        cls.best = json.loads((DATA / "best_sites.json").read_text())
        blocks = json.loads((DATA / "blocks.json").read_text())
        cls.index = json.loads((DATA / "whatif/index.json").read_text())
        cls.groups = json.loads((DATA / "whatif/groups.json").read_text())
        route = blocks["routes"].index(f"{STANDARD['mode']}_cpb_minutes")
        cls.before = np.array([row[3][route][0] for row in blocks["rows"].values()])
        cls.mode = cls.index["modes"].index(STANDARD["mode"])

    def gained(self, site_id):
        times = np.fromfile(DATA / f"whatif/{site_id}.bin", dtype=np.uint8).reshape(len(self.index["modes"]), -1)
        return gained_blocks(self.before, times[self.mode], STANDARD["minutes"] * TICKS)

    def test_rows_match_the_scenario_calculation(self):
        g = self.groups
        for row in self.best["rows"]:
            weights = tract_weights(self.gained(row["site_id"]), np.array(g["block_tract"]), np.array(g["fractions"]),
                                    len(g["tract_ids"]))
            value, moe = weighted(weights, g["groups"]["population"]["estimates"])
            self.assertEqual((row["gain"], row["gain_moe"]), (round(value), round(moe)), row["site_id"])

    def test_rows_are_ranked_and_reach_different_people(self):
        rows = self.best["rows"]
        self.assertEqual(len(rows), ROWS)
        self.assertEqual([r["rank"] for r in rows], list(range(1, ROWS + 1)))
        civilian = [r["gain_civilian"] for r in rows]
        self.assertEqual(civilian, sorted(civilian, reverse=True))
        counts = np.array([e[0] or 0 for e in self.groups["groups"]["population"]["estimates"]], float)
        people = np.array(self.groups["fractions"]) * counts[np.array(self.groups["block_tract"])]
        covered = np.zeros_like(self.before, dtype=bool)
        for row in rows:
            mask = self.gained(row["site_id"])
            self.assertLessEqual(people[mask & covered].sum(), MAX_OVERLAP * people[mask].sum() + 1)
            covered |= mask

    def test_public_profiles_hold_no_deposits(self):
        profiles = json.loads((DATA / "branch_profiles.json").read_text())["branches"]
        deposits = json.loads((DATA / "branch_deposits.json").read_text())["branches"]
        blocks = json.loads((DATA / "blocks.json").read_text())
        self.assertTrue(set(profiles) <= set(blocks["branch_ids"]))
        self.assertTrue(set(deposits) <= set(profiles))
        for entry in profiles.values():
            self.assertEqual(set(entry), {"office_jobs_10min"})
        for entry in deposits.values():
            self.assertEqual(set(entry), {"deposits_musd", "band"})

    def test_pages_workflow_drops_the_local_only_files(self):
        workflow = (ROOT / ".github/workflows/pages.yml").read_text()
        for path in ("_site/data/branch_deposits.json", "_site/content/deposits.json"):
            self.assertIn(path, workflow)

if __name__ == "__main__":
    unittest.main()
