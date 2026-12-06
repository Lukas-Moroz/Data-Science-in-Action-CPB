import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from cpb_analysis.routing import (
    active_services, build_road_graph, load_external_travel_matrix, parse_gtfs_time,
    road_travel_matrix, scan_connections,
)


def network(tags=None):
    tags = tags or {"highway": "residential", "maxspeed": "30 mph", "oneway": "yes"}
    return {"elements": [
        {"type": "node", "id": 1, "lat": 21.3, "lon": -157.8},
        {"type": "node", "id": 2, "lat": 21.3, "lon": -157.79},
        {"type": "node", "id": 3, "lat": 21.3, "lon": -157.78},
        {"type": "way", "id": 10, "nodes": [1, 2, 3], "tags": tags},
    ]}


def points():
    return pd.DataFrame({"latitude": [21.3, 21.3], "longitude": [-157.8, -157.78]})


class RoadRoutingTests(unittest.TestCase):
    def test_motor_oneway_does_not_apply_to_walking(self):
        drive = build_road_graph(network(), "drive")
        walk = build_road_graph(network(), "walk")
        d, _ = road_travel_matrix(drive, points(), points())
        w, _ = road_travel_matrix(walk, points(), points())
        self.assertTrue(np.isfinite(d[0, 1]))
        self.assertTrue(np.isinf(d[1, 0]))
        self.assertAlmostEqual(w[0, 1], w[1, 0])
        self.assertGreater(w[0, 1], d[0, 1])
        np.testing.assert_equal(np.diag(d), 0)

    def test_duplicate_way_uses_fastest_edge_not_sum(self):
        osm = network()
        graph = build_road_graph(osm, "drive")
        osm["elements"].append(dict(osm["elements"][-1], id=11))
        duplicate = build_road_graph(osm, "drive")
        np.testing.assert_allclose(graph.weights.toarray(), duplicate.weights.toarray())

    def test_foot_access_override_and_reverse_oneway(self):
        osm = network({"highway": "residential", "oneway": "-1", "access": "private", "foot": "yes"})
        with self.assertRaisesRegex(ValueError, "No usable drive"):
            build_road_graph(osm, "drive")
        walk = build_road_graph(osm, "walk")
        times, _ = road_travel_matrix(walk, points(), points())
        self.assertTrue(np.isfinite(times).all())

    def test_connected_snap_skips_cut_off_road_fragments(self):
        osm = network({"highway": "residential"})
        # A two-node driveway right beside the origin, linked to nothing else.
        osm["elements"] += [{"type": "node", "id": 20, "lat": 21.3005, "lon": -157.8},
                            {"type": "node", "id": 21, "lat": 21.3006, "lon": -157.8},
                            {"type": "way", "id": 11, "nodes": [20, 21], "tags": {"highway": "service"}}]
        origin = pd.DataFrame({"latitude": [21.3005], "longitude": [-157.8]})
        loose = build_road_graph(osm, "drive")
        times, _ = road_travel_matrix(loose, origin, points())
        self.assertTrue(np.isinf(times).all())
        connected = build_road_graph(osm, "drive", connected_snap=True)
        self.assertEqual(connected.metadata["nodes_excluded_from_snapping"], 2)
        times, diagnostics = road_travel_matrix(connected, origin, points())
        self.assertTrue(np.isfinite(times).all())
        self.assertAlmostEqual(diagnostics["origin_snap_km"][0], .0556, places=3)
        # With no connected road within the snap limit, the nearest node is kept.
        far = pd.DataFrame({"latitude": [21.3006], "longitude": [-157.8]})
        _, diagnostics = road_travel_matrix(connected, far, points(), max_snap_km=.05)
        self.assertLess(diagnostics["origin_snap_km"][0], .001)

    def test_closed_road_piece_that_cannot_reach_the_network_is_not_a_snap_target(self):
        from scipy.sparse import csr_matrix
        from cpb_analysis.routing import connected_snap_nodes
        # Nodes 0-3: a two-way loop (the island network). Nodes 4-6: a closed
        # two-way loop, big enough for the area rule but with no way out.
        # Node 7 is an exit-only spur onto the network: it still qualifies.
        pairs = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 4)]
        rows = [a for a, b in pairs] + [b for a, b in pairs] + [7]
        cols = [b for a, b in pairs] + [a for a, b in pairs] + [0]
        weights = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(8, 8))
        areas = np.array([""] * 7 + ["base"], dtype=object)
        keep = connected_snap_nodes(weights, areas, min_nodes=3, network_nodes=4)
        self.assertEqual(keep.tolist(), [True] * 4 + [False] * 3 + [True])

    def test_unmatched_snap_is_unknown_and_horizon_is_unreachable(self):
        graph = build_road_graph(network(), "walk")
        origins = points().copy()
        origins.loc[1, "latitude"] += .1
        times, diagnostics = road_travel_matrix(graph, origins, points(), horizon_minutes=1)
        self.assertTrue(np.isnan(times[1]).all())
        self.assertTrue(np.isinf(times[0, 1]))
        self.assertEqual(diagnostics["unmatched_origin_count"], 1)


class TransitRoutingTests(unittest.TestCase):
    def test_gtfs_hours_can_extend_beyond_midnight(self):
        self.assertEqual(parse_gtfs_time("25:10:30"), 90630)
        with self.assertRaises(ValueError):
            parse_gtfs_time("10:63:00")

    def test_calendar_exceptions_override_regular_service(self):
        calendar = pd.DataFrame([
            {"service_id": "weekday", "start_date": "20260101", "end_date": "20261231", "tuesday": "1"},
            {"service_id": "removed", "start_date": "20260101", "end_date": "20261231", "tuesday": "1"},
        ])
        exceptions = pd.DataFrame([
            {"service_id": "removed", "date": "20261124", "exception_type": "2"},
            {"service_id": "special", "date": "20261124", "exception_type": "1"},
        ])
        self.assertEqual(active_services(calendar, exceptions, "2026-11-24"), {"weekday", "special"})

    def test_same_trip_continuation_skips_transfer_buffer(self):
        connections = pd.DataFrame([
            ("one", "A", "B", 300, 900, True, True),
            ("one", "B", "C", 900, 1500, True, True),
            ("too_soon", "B", "D", 960, 1560, True, True),
            ("later", "B", "D", 1080, 1680, True, True),
        ], columns=["trip_id", "from_stop_id", "to_stop_id", "departure_seconds", "arrival_seconds_to", "can_board", "can_alight"])
        footpaths = np.full((4, 4), np.inf)
        np.fill_diagonal(footpaths, 0)
        arrival = scan_connections(connections, ["A", "B", "C", "D"],
                                   np.array([[0, np.inf, np.inf, np.inf]]), footpaths,
                                   departure_seconds=0, horizon_seconds=2000, transfer_buffer_seconds=120)
        self.assertEqual(arrival[0, 2], 1500)
        self.assertEqual(arrival[0, 3], 1680)

    def test_pickup_dropoff_restrictions_and_transfer_walk(self):
        connections = pd.DataFrame([
            ("no_board", "A", "C", 200, 300, False, True),
            ("one", "A", "B", 300, 500, True, False),
            ("one", "B", "C", 500, 800, True, True),
        ], columns=["trip_id", "from_stop_id", "to_stop_id", "departure_seconds", "arrival_seconds_to", "can_board", "can_alight"])
        footpaths = np.full((4, 4), np.inf)
        np.fill_diagonal(footpaths, 0)
        footpaths[2, 3] = 60
        arrival = scan_connections(connections, ["A", "B", "C", "D"],
                                   np.array([[0, np.inf, np.inf, np.inf]]), footpaths,
                                   departure_seconds=0, horizon_seconds=1000)
        self.assertTrue(np.isinf(arrival[0, 1]))
        self.assertEqual(arrival[0, 2], 800)
        self.assertEqual(arrival[0, 3], 860)

    def test_zero_duration_ties_are_independent_of_connection_order(self):
        # The continuation appears before boarding at the same timestamp.
        connections = pd.DataFrame([
            ("one", "B", "C", 300, 300, True, True),
            ("transfer", "C", "D", 300, 600, True, True),
            ("one", "A", "B", 300, 300, True, True),
        ], columns=["trip_id", "from_stop_id", "to_stop_id", "departure_seconds", "arrival_seconds_to", "can_board", "can_alight"])
        connections["stop_sequence"] = [2, 1, 1]
        footpaths = np.full((4, 4), np.inf)
        np.fill_diagonal(footpaths, 0)
        arrival = scan_connections(connections, ["A", "B", "C", "D"],
                                   np.array([[0, np.inf, np.inf, np.inf]]), footpaths,
                                   departure_seconds=0, horizon_seconds=1000,
                                   transfer_buffer_seconds=0)
        self.assertEqual(arrival[0, 3], 600)

    def test_zero_duration_ties_cannot_ride_backwards_on_a_trip(self):
        connections = pd.DataFrame([
            ("one", "A", "B", 300, 300, True, True, 1),
            ("one", "B", "C", 300, 300, True, True, 2),
            ("one", "C", "D", 300, 600, True, True, 3),
        ], columns=["trip_id", "from_stop_id", "to_stop_id", "departure_seconds", "arrival_seconds_to", "can_board", "can_alight", "stop_sequence"])
        footpaths = np.full((4, 4), np.inf)
        np.fill_diagonal(footpaths, 0)
        arrival = scan_connections(connections, ["A", "B", "C", "D"],
                                   np.array([[np.inf, np.inf, 0, np.inf]]), footpaths,
                                   departure_seconds=0, horizon_seconds=1000,
                                   transfer_buffer_seconds=0)
        self.assertTrue(np.isinf(arrival[0, 1]))
        self.assertEqual(arrival[0, 3], 600)

    def test_external_matrix_requires_complete_pairs_and_transit_provenance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "travel.csv"
            meta = Path(folder) / "travel.json"
            pd.DataFrame([
                {"origin_id": "a", "destination_id": "b", "mode": "bus", "travel_minutes": 10, "status": "ok"},
                {"origin_id": "a", "destination_id": "c", "mode": "bus", "travel_minutes": np.nan, "status": "unknown"},
            ]).to_csv(path, index=False)
            meta.write_text(json.dumps({"source": "test fixture", "method": "known route"}))
            with self.assertRaisesRegex(ValueError, "departure_datetime"):
                load_external_travel_matrix(path, ["a"], ["b", "c"], "bus", meta)
            meta.write_text(json.dumps({"source": "test fixture", "method": "known route", "departure_datetime": "2026-11-24T10:00:00", "timezone": "Pacific/Honolulu"}))
            matrix, _ = load_external_travel_matrix(path, ["a"], ["b", "c"], "bus", meta)
            self.assertEqual(matrix.loc["a", "b"], 10)
            self.assertTrue(pd.isna(matrix.loc["a", "c"]))
            with self.assertRaisesRegex(ValueError, "missing requested pairs"):
                load_external_travel_matrix(path, ["a"], ["b", "c", "d"], "bus", meta)


if __name__ == "__main__":
    unittest.main()
