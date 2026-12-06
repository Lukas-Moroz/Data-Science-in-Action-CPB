"""Nearest branch and ATM routes from Oʻahu blocks and historical tract points."""
from __future__ import annotations

import gzip

import numpy as np
import pandas as pd

from .dashboard_metrics import weighted_centers
from .dashboard_sources import point_membership
from .routing import (KM_PER_MILE, SOURCE_NAMES, _validate_osm, build_road_graph, load_bus_connections,
                      parse_gtfs_time, road_travel_matrix, scan_connections, validate_routing_cache)


def network_nearest(matrix, networks):
    nearest = {}
    for network, mask in networks.items():
        routes = matrix[:, mask]
        if routes.shape[1] == 0:
            raise ValueError(f"No Oʻahu destinations for {network}")
        valid = ~np.isnan(routes)
        times = np.min(np.where(valid, routes, np.inf), axis=1)
        nearest[network] = np.where(valid.any(axis=1), times, np.nan)
    return nearest


class ScheduledBus:
    def __init__(self, graph, path, destinations, networks, args, detail_mask=None):
        self.args = args
        self.destinations = destinations
        self.networks = networks
        self.stops, self.connections, self.metadata = load_bus_connections(
            path, args.service_date, args.departure_time, args.max_journey_minutes)
        is_inside = point_membership(self.stops, graph.restricted_areas).notna()
        restricted_stops = set(self.stops.loc[is_inside, "stop_id"])
        # Bus trips may run along roads bordering an installation. Keep public
        # stop pairs and break trips at restricted stops so buses cannot be used
        # to enter, traverse via those stops or bypass the modeled exit delay.
        blocked = (self.connections.from_stop_id.isin(restricted_stops)
                   | self.connections.to_stop_id.isin(restricted_stops))
        segment = blocked.astype(int).groupby(self.connections.trip_id).cumsum()
        self.connections["trip_id"] = self.connections.trip_id + "_" + segment.astype(str)
        self.connections = self.connections.loc[~blocked].copy()
        self.stops = self.stops.loc[~is_inside].reset_index(drop=True)
        self.metadata["restricted_stop_count"] = int(is_inside.sum())
        self.metadata["retained_connection_count"] = len(self.connections)
        egress = self._legs(graph, self.stops, destinations, args.max_walk_minutes)
        detail = egress[:, networks["cpb"] if detail_mask is None else detail_mask]
        self.branch_egress = [(known := np.flatnonzero(np.isfinite(times)), times[known]) for times in detail.T]
        self.egress = network_nearest(egress, networks)
        for key in self.egress:
            self.egress[key] = np.where(np.isnan(self.egress[key]), np.inf, self.egress[key])
        self.footpaths = self._legs(graph, self.stops, self.stops, args.transfer_walk_minutes) * 60
        self.footpaths[np.isnan(self.footpaths)] = np.inf
        np.fill_diagonal(self.footpaths, 0)

    def _legs(self, graph, origins, destinations, threshold, reverse=True):
        return road_travel_matrix(graph, origins, destinations, max_snap_km=self.args.max_snap_km,
                                  horizon_minutes=threshold, reverse=reverse)[0]

    def travel(self, graph, origins, walk_nearest, branch_walk=None):
        results = {key: np.empty(len(origins)) for key in self.networks}
        branch_times = np.empty_like(branch_walk) if branch_walk is not None else None
        start = parse_gtfs_time(self.args.departure_time)
        batch = self.args.bus_batch_size
        for left in range(0, len(origins), batch):
            right = min(left + batch, len(origins))
            access = self._legs(graph, origins.iloc[left:right], self.stops, self.args.max_walk_minutes, reverse=False)
            access[np.isnan(access)] = np.inf
            arrivals = scan_connections(
                self.connections, self.stops.stop_id.tolist(), access * 60, self.footpaths,
                departure_seconds=start, horizon_seconds=self.args.max_journey_minutes * 60,
                transfer_buffer_seconds=self.args.transfer_buffer_minutes * 60,
            )
            arrivals -= start
            arrivals /= 60
            for key, values in results.items():
                by_bus = np.min(arrivals + self.egress[key], axis=1)
                direct = walk_nearest[key][left:right]
                direct = np.where(direct > self.args.max_walk_minutes, np.inf, direct)
                values[left:right] = np.fmin(direct, by_bus)
                values[left:right][np.isnan(direct)] = np.nan
            if branch_times is not None:
                for j, (stops, egress) in enumerate(self.branch_egress):
                    direct = branch_walk[left:right, j]
                    by_bus = np.min(arrivals[:, stops] + egress, axis=1, initial=np.inf)
                    best = np.minimum(np.where(direct > self.args.max_walk_minutes, np.inf, direct), by_bus)
                    branch_times[left:right, j] = np.where(best > self.args.max_journey_minutes, np.inf, best)
        for values in results.values():
            values[values > self.args.max_journey_minutes] = np.inf
        return results, branch_times


def primary_destination_times(root, blocks, destinations, networks, restricted_areas, args):
    """Route every destination at the published primary settings, including bus."""
    validate_routing_cache(root)
    raw = root / "data/raw/rq45_routing"
    osm = _validate_osm(gzip.decompress((raw / SOURCE_NAMES[0]).read_bytes()))
    minutes = {}
    for mode in ("drive", "walk"):
        print(f"Routing {mode} to {len(destinations)} Oʻahu points…", flush=True)
        graph = build_road_graph(osm, mode, restricted_areas=restricted_areas, connected_snap=True,
                                 walk_kph=args.walk_mph * KM_PER_MILE).with_gate_delay(args.gate_delay_minutes)
        minutes[mode], _ = road_travel_matrix(graph, blocks, destinations, max_snap_km=args.max_snap_km,
                                              horizon_minutes=args.max_journey_minutes, reverse=True)
    print("Routing scheduled bus to all Oʻahu points…", flush=True)
    bus = ScheduledBus(graph, raw / SOURCE_NAMES[1], destinations, networks, args, detail_mask=slice(None))
    _, minutes["bus"] = bus.travel(graph, blocks, network_nearest(minutes["walk"], networks), minutes["walk"])
    return minutes


def _block_group_origins(blocks, military):
    # A mixed block group must retain separate access permissions for each
    # installation and its public area. Anchor each cohort to an actual block.
    areas = point_membership(blocks, military).fillna("")
    key = blocks.block_group_geoid + "|" + areas
    centers = weighted_centers(blocks, key).reindex(key).to_numpy()
    distances = ((blocks[["latitude", "longitude"]].to_numpy() - centers) ** 2).sum(axis=1)
    anchor = pd.DataFrame({"origin_key": key, "distance": distances}, index=blocks.index)
    selected = anchor.sort_values("distance").drop_duplicates("origin_key").index
    origins = blocks.loc[selected].copy()
    index = pd.Index(key.loc[selected]).get_indexer(key)
    return origins, index


def route_dashboard(root, blocks, destinations, networks, military, historical, args):
    needed = SOURCE_NAMES if "bus" in args.modes else SOURCE_NAMES[:1]
    validate_routing_cache(root, needed)
    raw = root / "data/raw/rq45_routing"
    osm = _validate_osm(gzip.decompress((raw / SOURCE_NAMES[0]).read_bytes()))
    modes = {"walk" if mode == "bus" else mode for mode in args.modes} | {"drive"}
    graphs = {mode: build_road_graph(osm, mode, restricted_areas=military, connected_snap=True,
                                    walk_kph=args.walk_mph * KM_PER_MILE)
              for mode in sorted(modes)}
    routing, branch_times = {}, {}
    audit = historical.copy()
    if args.bus_origins == "block-group":
        bus_origins, bus_index = _block_group_origins(blocks, military)
    else:
        bus_origins, bus_index = blocks, np.arange(len(blocks))
    restricted_blocks = point_membership(blocks, military).notna().to_numpy()
    restricted_bus_origins = point_membership(bus_origins, military).notna().to_numpy()
    bus_metadata = None
    cpb_destinations = destinations.loc[networks["cpb"]]
    gate_delays = list(dict.fromkeys((args.gate_delay_minutes, *args.gate_sensitivity_minutes)))
    primary_bus = None
    for delay in gate_delays:
        primary = delay == args.gate_delay_minutes
        print(f"Routing Oʻahu origins with a {delay:g}-minute gate delay...", flush=True)
        routed_walk = None
        for mode, base in graphs.items():
            graph = base.with_gate_delay(delay)
            if mode in args.modes or mode == "walk" and "bus" in args.modes:
                # Public origins cannot use any exit edge. Reuse their routes
                # in later gate scenarios and re-search only the base origins.
                selection = np.ones(len(blocks), dtype=bool) if delay == args.gate_delay_minutes else restricted_blocks
                minutes, details = road_travel_matrix(graph, blocks.loc[selection], destinations,
                                                        max_snap_km=args.max_snap_km,
                                                        horizon_minutes=args.max_journey_minutes, reverse=True)
                nearest = network_nearest(minutes, networks)
                if delay != args.gate_delay_minutes:
                    for network in nearest:
                        primary_values = routing[(mode, args.gate_delay_minutes, args.walk_mph)][network]
                        values = primary_values.copy()
                        values[selection] = nearest[network]
                        nearest[network] = values
                routing[(mode, delay, args.walk_mph)] = nearest
                if primary:
                    branch_times[mode] = minutes[:, networks["cpb"]]
                    unmatched = np.asarray(details["destination_snap_km"])
                    graph.metadata["unmatched_destination_ids"] = destinations.loc[
                        ~np.isfinite(unmatched) | (unmatched > args.max_snap_km), "destination_id"].tolist()
                    base.metadata["unmatched_destination_ids"] = graph.metadata["unmatched_destination_ids"]
                if mode == "walk":
                    routed_walk = nearest
            if mode == "drive":
                values, _ = road_travel_matrix(graph, historical, cpb_destinations, max_snap_km=args.max_snap_km,
                                                horizon_minutes=args.max_journey_minutes, reverse=True)
                audit[f"new_minutes_gate_{delay:g}"] = network_nearest(
                    values, {"cpb": np.ones(len(cpb_destinations), dtype=bool)})["cpb"]
        if "bus" in args.modes:
            if primary_bus is None:
                primary_bus = ScheduledBus(graphs["walk"], raw / SOURCE_NAMES[1], destinations, networks, args)
                bus_metadata = primary_bus.metadata
            bus_graph = graphs["walk"].with_gate_delay(delay)
            selection = np.ones(len(bus_origins), dtype=bool) if primary else restricted_bus_origins
            # Bus group anchors are themselves blocks, so reuse road walks at those exact points.
            bus_walk = {key: values[bus_origins.index.to_numpy()][selection] for key, values in routed_walk.items()}
            branch_walk = branch_times["walk"][bus_origins.index.to_numpy()] if primary else None
            nearest, bus_times = primary_bus.travel(bus_graph, bus_origins.loc[selection], bus_walk, branch_walk)
            if primary:
                branch_times["bus"] = bus_times[bus_index]
            for key in nearest:
                if primary:
                    nearest[key] = nearest[key][bus_index]
                else:
                    values = routing[("bus", args.gate_delay_minutes, args.walk_mph)][key].copy()
                    origin_position = np.full(len(bus_origins), -1, dtype=int)
                    origin_position[selection] = np.arange(selection.sum())
                    affected = selection[bus_index]
                    values[affected] = nearest[key][origin_position[bus_index[affected]]]
                    nearest[key] = values
            routing[("bus", delay, args.walk_mph)] = nearest
    if "walk" in args.modes and args.walk_sensitivity_mph != args.walk_mph:
        graph = build_road_graph(osm, "walk", restricted_areas=military, connected_snap=True,
                                 walk_kph=args.walk_sensitivity_mph * KM_PER_MILE).with_gate_delay(args.gate_delay_minutes)
        values, _ = road_travel_matrix(graph, blocks, destinations, max_snap_km=args.max_snap_km,
                                       horizon_minutes=args.max_journey_minutes, reverse=True)
        routing[("walk", args.gate_delay_minutes, args.walk_sensitivity_mph)] = network_nearest(values, networks)
    audit["new_nearest_travel_minutes"] = audit[f"new_minutes_gate_{args.gate_delay_minutes:g}"]
    in_base = blocks.assign(in_base=restricted_blocks).groupby("geoid").in_base.any()
    audit["historical_origin_restricted_area"] = point_membership(historical, military)
    audit["is_base"] = audit.geoid.map(in_base).fillna(False).astype(bool) | audit.historical_origin_restricted_area.notna()
    audit["tract_classification"] = np.where(audit.is_base, "contains_base_residents_or_old_origin",
                                             "no_base_evidence")
    return routing, branch_times, audit, {"graphs": {mode: graph.metadata for mode, graph in graphs.items()},
                            "bus": bus_metadata, "bus_origin_count": len(bus_origins) if bus_metadata else None,
                            "bus_origin_geography": args.bus_origins if bus_metadata else None}
