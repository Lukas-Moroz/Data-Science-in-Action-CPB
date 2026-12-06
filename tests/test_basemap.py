"""Checks for the bundled place-name and road layers."""
import json
from pathlib import Path
import unittest

from cpb_analysis.dashboard_basemap import PLACE_RANKS, hawaiian_name, place_features, road_features

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dashboard/data"


class BasemapUnitTests(unittest.TestCase):
    def test_places_keep_named_ranked_nodes_inside_oahu(self):
        osm = {"elements": [
            {"type": "node", "id": 1, "lon": -157.86, "lat": 21.33, "tags": {"place": "suburb", "name": "Kalihi"}},
            {"type": "node", "id": 2, "lon": -157.86, "lat": 21.33, "tags": {"place": "suburb", "name": "Kalihi"}},
            {"type": "node", "id": 3, "lon": -157.80, "lat": 21.40, "tags": {"place": "town", "name": "Kāneʻohe"}},
            {"type": "node", "id": 4, "lon": -157.80, "lat": 21.40, "tags": {"place": "locality", "name": "Skip"}},
            {"type": "node", "id": 5, "lon": -156.30, "lat": 20.80, "tags": {"place": "town", "name": "Maui town"}},
            {"type": "node", "id": 6, "lon": -157.80, "lat": 21.40, "tags": {"place": "village"}},
        ]}
        names = [feature["properties"]["name"] for feature in place_features(osm)]
        self.assertEqual(names, ["Kāneʻohe", "Kalihi"])

    def test_place_names_use_hawaiian_spelling(self):
        self.assertEqual(hawaiian_name("Laie"), "Lāʻie")
        self.assertEqual(hawaiian_name("Hawai\u2019i Kai"), "Hawaiʻi Kai")
        self.assertEqual(hawaiian_name("\u2018Ewa Villages"), "ʻEwa Villages")
        self.assertEqual(hawaiian_name("Mariner's Cove"), "Mariner's Cove")
        self.assertEqual(hawaiian_name("Pearl City"), "Pearl City")

    def test_roads_merge_by_class_and_drop_minor_highways(self):
        osm = {"elements": [
            {"type": "node", "id": 1, "lon": 0, "lat": 0}, {"type": "node", "id": 2, "lon": .01, "lat": 0},
            {"type": "node", "id": 3, "lon": .02, "lat": 0},
            {"type": "way", "id": 10, "nodes": [1, 2], "tags": {"highway": "motorway"}},
            {"type": "way", "id": 11, "nodes": [2, 3], "tags": {"highway": "trunk"}},
            {"type": "way", "id": 12, "nodes": [1, 3], "tags": {"highway": "residential"}},
        ]}
        features = road_features(osm)
        self.assertEqual([feature["properties"]["kind"] for feature in features], ["major"])
        self.assertEqual(features[0]["geometry"]["coordinates"], [[0, 0], [.02, 0]])


@unittest.skipUnless((DATA / "places.geojson").exists(), "Run the basemap command to check generated layers")
class BasemapExportTests(unittest.TestCase):
    def test_exported_layers_name_key_places_and_highways(self):
        places = json.loads((DATA / "places.geojson").read_text())["features"]
        names = {feature["properties"]["name"] for feature in places}
        for expected in ("Kalihi", "Makiki", "McCully", "Kāneʻohe", "Kailua", "Kapolei", "Lāʻie", "ʻAiea"):
            self.assertIn(expected, names)
        self.assertFalse([name for name in names if "\u2018" in name or "\u2019" in name])
        self.assertTrue(all(feature["properties"]["kind"] in PLACE_RANKS for feature in places))
        roads = json.loads((DATA / "roads.geojson").read_text())["features"]
        self.assertEqual({feature["properties"]["kind"] for feature in roads}, {"major", "minor"})
