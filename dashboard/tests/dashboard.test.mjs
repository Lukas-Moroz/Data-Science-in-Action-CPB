import {readFileSync} from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";
import {curveLookup, dotStatus, needFactorText, needScore, orderedRepresentation, reachMinute,
  selectedGroupReach} from "../model.mjs";

const read = url => readFileSync(new URL(url, import.meta.url), "utf8");
const json = url => JSON.parse(read(url));
const summary = json("../data/summary.json");
const blocks = json("../data/blocks.json");
const tracts = json("../data/tracts.geojson");
const dots = json("../data/dots.json");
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

test("sliders recolour dot blocks at exactly the exported reach thresholds", () => {
  assert.ok(dots.groups.all_residents.length > 0);
  for (const [, , id] of dots.groups.all_residents) assert.ok(blocks.rows[dots.block_ids[id]]);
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
