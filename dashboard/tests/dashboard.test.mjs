import {readFileSync} from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";
import {blockGeometry, curveLookup, dotStatus, gapsByHex, groupBlockCounts, hexClass, hexKey, hexPolygon, needClass,
  needFactorText, needScore, orderedRepresentation, reachMinute, selectedGroupReach} from "../model.mjs";
import {branchProfile, tractAccess, tractSearchCode} from "../app.mjs";

const read = url => readFileSync(new URL(url, import.meta.url), "utf8");
const json = url => JSON.parse(read(url));
const summary = json("../data/summary.json");
const blocks = json("../data/blocks.json");
const tracts = json("../data/tracts.geojson");
const groups = json("../data/whatif/groups.json");
const blockShapes = json("../data/whatif/territory.geojson").features.filter(({properties}) => properties.kind === "block");
const curves = curveLookup(summary);
const parseRow = line => line.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)
  .map(text => text.startsWith('"') ? text.slice(1, -1).replaceAll('""', '"') : text);

function csv(path, select) {
  const [headline, ...lines] = read(path).trimEnd().split(/\r?\n/);
  const names = parseRow(headline);
  const indices = select.map(name => names.indexOf(name));
  assert.ok(indices.every(i => i >= 0));
  return lines.map(line => {
    const row = parseRow(line);
    return Object.fromEntries(select.map((key, i) => [key, row[indices[i]]]));
  });
}

test("tract coverage used by the place card and table separates unknown routes from beyond reach", () => {
  const tract = "15003006100";
  const route = "walk_cpb_minutes";
  const coverage = {
    totals: {[tract]: 96},
    routes: {[route]: {[tract]: [[5, 30], [8, 63], [15, 80]]}},
  };
  const unknown = new Map([[tract, 10]]);
  assert.deepEqual(tractAccess(coverage, tract, route, 10, unknown), {total: 96, within: 63, beyond: 23, unknown: 10});
  assert.deepEqual(tractAccess(coverage, tract, route, 15, unknown), {total: 96, within: 80, beyond: 6, unknown: 10});
  assert.deepEqual(tractAccess(coverage, "absent", route, 15, unknown), {total: 0, within: 0, beyond: 0, unknown: 0});
});

test("tract lookup matches dotted, compact, and prefixed tract numbers", () => {
  for (const query of ["63.01", "6301", "tract 63.01", "Census tract 63.01"]) assert.equal(tractSearchCode(query), "6301");
  assert.equal(tractSearchCode("9400.03"), "940003");
  assert.equal(tractSearchCode("63 Kalihi"), undefined);
});

test("branch profiles keep public jobs independent of local deposits", () => {
  const profiles = {branches: {one: {office_jobs_10min: 120}, main: {office_jobs_10min: 800}}};
  const deposits = {data: {branches: {one: {deposits_musd: 100, band: "about"}}}, content: {bands: {about: "About"}}};
  assert.deepEqual(branchProfile("one", profiles, deposits), {officeJobs: 120, deposits: 100, band: "About"});
  assert.equal(branchProfile("one", profiles, null).officeJobs, 120);
  assert.equal(branchProfile("main", profiles, deposits).deposits, undefined);
  assert.equal(branchProfile("absent", profiles, deposits).officeJobs, undefined);
});

test("default and selected slider coverage match the Python access curves", () => {
  const python = csv("../../outputs/access_dashboard/access_curves.csv",
    ["mode", "network", "minutes", "group", "share_reached"]);
  for (const [mode, standard] of Object.entries(summary.standards)) {
    for (const time of new Set([standard, 5, 20, 45])) {
      const row = python.find(r => r.mode === mode && r.network === "cpb" && r.group === "all_residents" &&
        Number(r.minutes) === time);
      assert.ok(row, `${mode}/${time} Python record`);
      const displayed = curves(mode, "cpb", time).get("all_residents").share_reached;
      assert.ok(Math.abs(displayed - Number(row.share_reached)) < 1e-12);
      if (time === standard) assert.equal(displayed, summary.coverage[`${mode}/cpb`]);
    }
  }
});

test("sliders recolour blocks at exactly the exported reach thresholds", () => {
  assert.equal(blockShapes.length, Object.keys(blocks.rows).length);
  assert.equal(groups.block_tract.length, Object.keys(blocks.rows).length);
  const total = Object.values(blocks.rows).reduce((sum, row) => sum + row[0], 0);
  for (const mode of Object.keys(summary.standards)) {
    for (const network of Object.keys(summary.network_labels)) {
      for (const time of summary.minutes) {
        let reached = 0;
        for (const row of Object.values(blocks.rows)) {
          if (dotStatus(row, blocks.routes, mode, network, time) === "reached") reached += row[0];
        }
        assert.ok(Math.abs(reached / total - curves(mode, network, time).get("all_residents").share_reached) < 1e-12,
          `${mode}/${network}/${time}`);
      }
    }
  }
  assert.equal(reachMinute(summary.reach_minutes, 14), 10);
});

test("need lens matches the Python flags on three sample tracts", () => {
  const factors = Object.keys(summary.need_factors);
  const flags = factors.map(key => `${key}_flag`);
  const python = csv("../../outputs/access_dashboard/tract_metrics.csv", ["geoid", ...flags])
    .reduce((mapping, row) => mapping.set(row.geoid, row), new Map());
  const samples = [tracts.features[0], tracts.features.find(feature => feature.properties.banking_desert),
    tracts.features.find(feature => feature.properties.need_flags.lmi === null)];
  for (const {id, properties} of samples) {
    const original = python.get(id);
    assert.ok(original);
    for (const selected of [factors, factors.slice(0, 3)]) {
      const values = selected.map(key => original[`${key}_flag`]);
      assert.deepEqual(needScore(properties.need_flags, selected), {
        flagged: values.filter(value => value === "True").length,
        unknown: values.filter(value => value === "").length,
      });
    }
  }
});

test("representation rows and LMI sensitivity follow the slider", () => {
  for (const [mode, standard] of Object.entries(summary.standards)) {
    const recorded = summary.representation.find(r => r.mode === mode && r.network === "cpb" &&
      r.group === "lmi_residents");
    const current = curves(mode, "cpb", standard).get("lmi_residents");
    assert.equal(current.representation_ratio, recorded.representation_ratio);
    assert.equal(current.lmi_unknown_as_lmi_ratio, recorded.lmi_unknown_as_lmi_ratio);
    const shifted = curves(mode, "cpb", 45).get("lmi_residents");
    assert.ok(shifted.ratio_low_90 < shifted.ratio_high_90);
  }
});

test("representation sorts shown ratios in either direction and keeps withheld rows last", () => {
  const rows = new Map([
    ["all_residents", {group: "all_residents", representation_ratio: 1, display_status: "show"}],
    ["highest", {group: "highest", representation_ratio: 1.3, display_status: "show"}],
    ["small", {group: "small", representation_ratio: .1, display_status: "too_few_to_measure"}],
    ["lowest", {group: "lowest", representation_ratio: .8, display_status: "show"}],
    ["empty", {group: "empty", representation_ratio: null, display_status: "no_residents"}],
    ["unavailable", {group: "unavailable", representation_ratio: null, display_status: null}],
  ]);
  const order = direction => orderedRepresentation(rows, direction, key => key).map(row => row.group);
  assert.deepEqual(order("ascending"), ["lowest", "highest", "empty", "small", "unavailable"]);
  assert.deepEqual(order("descending"), ["highest", "lowest", "empty", "small", "unavailable"]);
});

test("need flags retain low-reliability values and margins of error in the place card", () => {
  const pct = Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 1}).format;
  const low = [.2, .15, "too_few_to_measure"];
  assert.equal(needFactorText(true, null, low, pct), "Flagged (low-reliability estimate) · 20% ± 15%");
  assert.equal(needFactorText(false, null, low, pct), "Not flagged (low-reliability estimate) · 20% ± 15%");
  assert.equal(needFactorText(null, null, low, pct), "Unknown");
  assert.equal(needFactorText(false, "Middle", null, pct), "Not flagged · Middle");
  assert.equal(needFactorText(false, null, [null, null, "unavailable"], pct), "Not flagged · Estimate unavailable");

  const {properties: tract} = tracts.features.find(({properties}) => properties.banking_desert &&
    properties.need_estimates.poverty[2] === "too_few_to_measure");
  const [value, moe] = tract.need_estimates.poverty;
  assert.ok(Number.isFinite(value) && Number.isFinite(moe));
  const flag = tract.need_flags.poverty ? "Flagged" : "Not flagged";
  assert.equal(needFactorText(tract.need_flags.poverty, null, tract.need_estimates.poverty, pct),
    `${flag} (low-reliability estimate) · ${pct(value)} ± ${pct(moe)}`);
});

test("number-card share and count follow the selected group's access curve", () => {
  const group = "b02016_002";
  const label = summary.groups[group].label;
  for (const minute of [summary.standards.walk, 20, 45]) {
    const rows = curves("walk", "cpb", minute);
    const result = selectedGroupReach(rows, group, label);
    assert.equal(result.share, rows.get(group).share_reached);
    assert.notEqual(result.share, rows.get("all_residents").share_reached);
    assert.equal(result.reached, rows.get(group).group_reached);
    assert.equal(result.coverageLabel, "Native Hawaiian alone within reach");
    const overall = selectedGroupReach(rows, "all_residents", "All residents");
    assert.equal(overall.share, rows.get("all_residents").share_reached);
    assert.equal(overall.coverageLabel, "All residents within reach");
  }
});

test("gap hexagons add up to the headline count for every mode, network and a subgroup", () => {
  const hexes = blockShapes.map(feature => hexKey(blockGeometry(feature.geometry).centroid));
  for (const [mode, minute] of Object.entries(summary.standards)) {
    for (const network of Object.keys(summary.network_labels)) {
      const statuses = Object.values(blocks.rows).map(row => dotStatus(row, blocks.routes, mode, network, minute));
      for (const group of ["all_residents", "age65_plus"]) {
        const counts = groupBlockCounts(blocks, groups, group);
        const total = [...gapsByHex(statuses, counts, hexes).values()].reduce((sum, value) => sum + value, 0);
        const row = curves(mode, network, minute).get(group);
        const headline = row.group_total - row.group_reached - row.group_unknown_routing;
        assert.ok(Math.abs(total - headline) <= 1e-6 * headline, `${mode}/${network}/${group}`);
      }
    }
  }
});

test("hexagon keys, shapes and classes are consistent", () => {
  const key = hexKey([-157.86, 21.33]);
  const ring = hexPolygon(key).coordinates[0];
  assert.equal(ring.length, 7);
  const centre = ring.slice(0, 6).reduce(([x, y], [lon, lat]) => [x + lon / 6, y + lat / 6], [0, 0]);
  assert.equal(hexKey(centre), key);
  assert.deepEqual([0.5, 1, 49, 50, 999, 1000].map(hexClass), [-1, 0, 0, 1, 3, 4]);
  assert.deepEqual([0, 1, 2, 3, 5].map(needClass), [0, 1, 2, 3, 3]);
  const square = blockGeometry({type: "Polygon", coordinates: [[[-157.9, 21.3], [-157.89, 21.3], [-157.89, 21.31], [-157.9, 21.31], [-157.9, 21.3]]]});
  assert.ok(Math.abs(square.areaKm2 - 1.15) < .02);
  assert.ok(Math.abs(square.centroid[0] + 157.895) < 1e-6 && Math.abs(square.centroid[1] - 21.305) < 1e-6);
});
