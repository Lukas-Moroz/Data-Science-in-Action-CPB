import unittest

import numpy as np
import pandas as pd

from cpb_analysis.credit_unions import _parse_response
from cpb_analysis.origins import anchor_unroutable_points
from cpb_analysis.rq45 import common_routing_cohort


class RoutingCohortTests(unittest.TestCase):
    def test_common_cohort_audits_unknowns_without_dropping_unreachable(self):
        origins = pd.DataFrame({"geoid": ["a", "b", "c"], "population": [100, 200, 300]})
        destinations = pd.DataFrame({"destination_id": ["243616", "mccully_anchor", "unknown"]})
        drive = pd.DataFrame([[2, 2, np.nan], [4, 4, np.nan], [np.inf, np.inf, np.nan]],
                             index=origins.geoid, columns=destinations.destination_id)
        walk = drive.copy()
        walk.loc["b"] = np.nan
        matrices, cohort, places, origin_audit, place_audit = common_routing_cohort(
            {"drive": drive, "walk": walk}, origins, destinations)
        self.assertEqual(cohort.geoid.tolist(), ["a", "c"])
        self.assertEqual(places.destination_id.tolist(), ["243616", "mccully_anchor"])
        self.assertTrue(np.isinf(matrices["drive"].loc["c", "243616"]))
        self.assertEqual(origin_audit.loc[~origin_audit.included_in_common_routing_cohort, "population"].sum(), 200)
        self.assertEqual(place_audit.included_in_common_routing_cohort.sum(), 2)

    def test_unmatched_mccully_and_partial_unknowns_fail(self):
        origins = pd.DataFrame({"geoid": ["a", "b"]})
        destinations = pd.DataFrame({"destination_id": ["243616", "mccully_anchor", "other"]})
        matrix = pd.DataFrame([[np.nan, 2, 3], [np.nan, 4, 5]], index=origins.geoid,
                              columns=destinations.destination_id)
        with self.assertRaisesRegex(ValueError, "McCully"):
            common_routing_cohort({"walk": matrix}, origins, destinations)
        matrix.iloc[1, 0] = 3
        with self.assertRaisesRegex(ValueError, "Partial unknown"):
            common_routing_cohort({"walk": matrix}, origins, destinations)


class OriginAnchoringTests(unittest.TestCase):
    @staticmethod
    def square(geoid, lon0, lat0, size):
        ring = [[lon0, lat0], [lon0+size, lat0], [lon0+size, lat0+size], [lon0, lat0+size], [lon0, lat0]]
        return {"properties": {"geoid": geoid}, "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_only_off_network_points_move_onto_in_tract_road_nodes(self):
        boundaries = {"features": [self.square("near", -157.90, 21.30, .05), self.square("far", -157.80, 21.30, .05)]}
        # Road nodes cover the "near" tract and one corner of the "far" tract.
        nodes = pd.DataFrame({"latitude": [21.320, 21.321, 21.302, 21.303, 21.304],
                              "longitude": [-157.880, -157.881, -157.795, -157.7951, -157.7952]})
        tracts = pd.DataFrame({"geoid": ["near", "far"], "latitude": [21.3205, 21.325], "longitude": [-157.8805, -157.775]})
        out = anchor_unroutable_points(tracts, boundaries, [nodes, nodes.copy()], max_snap_km=.5)
        self.assertEqual(out.origin_point_source.tolist(), ["gazetteer_internal_point", "road_node_median_in_tract"])
        self.assertEqual(out.loc[0, ["latitude", "longitude"]].tolist(), [21.3205, -157.8805])
        self.assertEqual(out.loc[1, "latitude"], 21.303)
        self.assertGreater(out.loc[1, "origin_shift_km"], 1)
        self.assertEqual(out.loc[1, "gazetteer_latitude"], 21.325)

    def test_tract_without_road_nodes_keeps_its_point(self):
        boundaries = {"features": [self.square("empty", -157.70, 21.30, .02)]}
        nodes = pd.DataFrame({"latitude": [21.35], "longitude": [-157.85]})
        tracts = pd.DataFrame({"geoid": ["empty"], "latitude": [21.31], "longitude": [-157.69]})
        out = anchor_unroutable_points(tracts, boundaries, [nodes], max_snap_km=.5)
        self.assertEqual(out.origin_point_source.tolist(), ["gazetteer_internal_point"])
        self.assertEqual(out.origin_shift_km.tolist(), [0.0])


class GeocodingTests(unittest.TestCase):
    def test_unmatched_is_not_assigned_fake_coordinates(self):
        response = b'"1","Address","Match","Exact","Matched","-157.8,21.3","10","L"\n"2","Address","No_Match"\n'
        frame = _parse_response(response).set_index("SiteId")
        self.assertAlmostEqual(frame.loc["1", "latitude"], 21.3)
        self.assertTrue(pd.isna(frame.loc["2", "latitude"]))

    def test_geocodes_outside_hawaii_and_html_errors_fail(self):
        with self.assertRaises(ValueError):
            _parse_response(b'"1","Address","Match","Exact","Matched","-122,47","10","L"')
        with self.assertRaises(ValueError):
            _parse_response(b'<html>Error</html>')


if __name__ == "__main__":
    unittest.main()
