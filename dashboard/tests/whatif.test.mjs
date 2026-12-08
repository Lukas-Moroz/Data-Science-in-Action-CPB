import {readFileSync} from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";
import {computeScenario, decodeSite, nearestSite, optionsForBlock, SCENARIO_MODES, scenarioMapSites, scenarioSiteName, scenarioSiteTitle,
  scenarioImpact, territoryId, territoryLabelFits} from "../whatif-model.mjs";
import {territoryLabelStyle} from "../map.mjs";
import {scenarioEstimateText} from "../whatif.mjs";

const read = path => readFileSync(new URL(path, import.meta.url));
const json = path => JSON.parse(read(path));
const blocks = json("../data/blocks.json");
const index = json("../data/whatif/index.json");
const groups = json("../data/whatif/groups.json");
const fixture = json("./whatif-fixture.json");

function checkNumbers(actual, expected, path) {
  if (typeof expected === "number") {
    assert.ok(typeof actual === "number" && Math.abs(actual - expected) <= 1e-8 * Math.max(1, Math.abs(expected)),
      `${path}: ${actual} differs from ${expected}`);
  } else if (expected === null || typeof expected !== "object") {
    assert.equal(actual, expected, path);
  } else {
    assert.deepEqual(Object.keys(actual), Object.keys(expected), path);
    for (const [key, value] of Object.entries(expected)) checkNumbers(actual[key], value, `${path}.${key}`);
  }
}

test("three additions and two closures reproduce the independent Python fixture", () => {
  assert.equal(fixture.scenarios.filter(row => row.action === "add").length, 3);
  assert.equal(fixture.scenarios.filter(row => row.action === "remove").length, 2);
  assert.ok(fixture.scenarios.some(row => row.id === "remove-243616"));
  for (const scenario of fixture.scenarios) {
    const site = [...index.additions, ...index.removals].find(row => row.id === scenario.id);
    const bytes = read(`../data/whatif/${site.id}.bin`);
    for (const mode of index.modes) {
      const actual = computeScenario(blocks, groups, decodeSite(bytes, index, mode),
        {action: scenario.action, branch: site.branch, mode, minutes: fixture.standards[mode]});
      const {changedBlocks, ...table} = actual;
      checkNumbers(table, scenario.result[mode], `${site.id}/${mode}`);
    }
  }
});

test("shaded blocks sum to the same population as the scenario table", () => {
  for (const scenario of fixture.scenarios) {
    const site = [...index.additions, ...index.removals].find(row => row.id === scenario.id);
    const buffer = read(`../data/whatif/${site.id}.bin`);
    for (const mode of index.modes) {
      const result = computeScenario(blocks, groups, decodeSite(buffer, index, mode),
        {action: scenario.action, branch: site.branch, mode, minutes: fixture.standards[mode]});
      for (const group of ["all_residents", "age65_plus"]) {
        const impact = scenarioImpact(result, groups, group);
        assert.ok(impact);
        const {estimates} = groups.groups[group === "all_residents" ? "population" : group];
        const total = impact.blocks.reduce((sum, i) => sum + groups.fractions[i] * estimates[groups.block_tract[i]][0], 0);
        const table = group === "all_residents" ? result.affected : result.groups[group].count;
        checkNumbers(total, table[0], `${site.id}/${mode}/${group}`);
      }
    }
  }
});

test("each ranked candidate matches the banner at the ranking standard", () => {
  const {rows, standard} = json("../data/best_sites.json");
  assert.equal(rows.length, 5);
  const number = new Intl.NumberFormat("en-US");
  for (const row of rows) {
    const site = index.additions.find(site => site.id === row.site_id);
    assert.ok(site, row.site_id);
    const buffer = read(`../data/whatif/${site.id}.bin`);
    const result = computeScenario(blocks, groups, decodeSite(buffer, index, standard.mode), {action: "add", ...standard});
    const {estimate} = scenarioImpact(result, groups, "all_residents");
    assert.equal(scenarioEstimateText(estimate, "add"), `+${number.format(row.gain)} ± ${number.format(row.gain_moe)}`, row.place);
  }
});

test("options cap at three and match the Python full network at 5, 15 and 30 minutes", () => {
  for (const sample of fixture.blocks)
    for (const mode of index.modes)
      for (const network of ["cpb", "any"])
        for (const minutes of [5, 15, 30])
          assert.equal(optionsForBlock(blocks.rows[sample.id], blocks, mode, network, minutes),
            sample.options[mode][network][minutes]);
  const unknown = [[255, 255, 255], [255, 255, 255]];
  assert.equal(optionsForBlock([0, [], 0, unknown], blocks, "drive", "cpb", 30), null);
});

test("three sample blocks retain their Python nearest-branch assignments", () => {
  assert.equal(fixture.blocks.length, 3);
  assert.equal(new Set(fixture.blocks.map(row => row.territory.drive)).size, 3);
  for (const sample of fixture.blocks)
    for (const mode of index.modes)
      assert.equal(territoryId(blocks.rows[sample.id], blocks, mode), sample.territory[mode]);
});

test("candidate titles use type and address while CPB branches retain their names", () => {
  const categories = {bank: "Existing bank site", credit_union: "Existing credit union site", cpb_atm: "CPB ATM site"};
  const institutions = new Map(json("../data/institutions.geojson").features.map(site => [site.id, site.properties]));
  for (const site of index.additions.filter(row => row.type === "existing_site")) {
    const {category, address, name} = institutions.get(site.id.slice(4));
    const title = category === "cpb_branch" ? name : categories[category];
    if (category !== "cpb_branch") assert.equal(site.name, undefined);
    assert.equal(scenarioSiteTitle(site), `${title} · ${address}`);
  }
  const example = index.additions.find(row => row.id === "add-243429");
  assert.equal(scenarioSiteTitle(example), "Existing bank site · 86-020 Farrington Hwy");
  assert.match(scenarioSiteTitle(index.removals.find(row => row.id === index.mccully)), /^McCully Branch · Mōʻiliʻili/);
  assert.match(scenarioSiteTitle(index.additions.find(row => row.type === "exploratory")), /^Exploratory point/);
});

test("site names lead exploratory points with a place and keep the source title otherwise", () => {
  const point = index.additions.find(row => row.type === "exploratory");
  const site = index.additions.find(row => row.id === "add-243429");
  assert.equal(scenarioSiteName(point, "Hawaiʻi Kai"), `Near Hawaiʻi Kai · ${point.name}`);
  assert.equal(scenarioSiteName(site, "Waiʻanae"), "Existing bank site · 86-020 Farrington Hwy · Waiʻanae");
  assert.equal(scenarioSiteName(site, null), scenarioSiteTitle(site));
});

test("a dropped pin matches the closest modeled site and reports the distance", () => {
  const site = index.additions[42];
  const exact = nearestSite(index.additions, site.coordinates);
  assert.equal(exact.site.id, site.id);
  assert.ok(exact.km < 1e-9);
  // About 0.01° of latitude north of the site is about 1.1 km.
  const [lng, lat] = site.coordinates;
  const moved = nearestSite([site], [lng, lat + .01]);
  assert.ok(Math.abs(moved.km - 1.113) < .01, moved.km);
  assert.equal(nearestSite([], [lng, lat]), null);
});

test("scenario modes default to drive, walk, bus", () => {
  assert.deepEqual(SCENARIO_MODES, ["drive", "walk", "bus"]);
  assert.deepEqual(SCENARIO_MODES, index.modes);
});

test("only an active picker exposes the full inventory of map markers", () => {
  const sites = index.additions.slice(0, 3), selected = sites[1];
  assert.deepEqual(scenarioMapSites(sites, "", false), []);
  assert.deepEqual(scenarioMapSites(sites, "", true), sites);
  assert.deepEqual(scenarioMapSites(sites, selected.id, false), [selected]);
  assert.deepEqual(scenarioMapSites(sites, selected.id, true), sites);
  assert.deepEqual(scenarioMapSites(sites, "removed", false), []);
});

test("territory label fit depends on width, height and area at the current zoom", () => {
  const zoom = 10, unit = 360 / (512 * 2 ** zoom);
  const footprint = {label_width: 105 * unit, label_height: 23 * unit, label_area: 2325 * unit ** 2};
  assert.equal(territoryLabelFits(footprint, 100, 20, zoom), true);
  assert.equal(territoryLabelFits(footprint, 105, 20, zoom), false);
  assert.equal(territoryLabelFits(footprint, 100, 23, zoom), false);
  assert.equal(territoryLabelFits({...footprint, label_area: 1500 * unit ** 2}, 100, 20, zoom), false);
  assert.equal(territoryLabelFits(footprint, 100, 20, zoom - 1), false);
  assert.equal(territoryLabelFits(footprint, 105, 23, zoom + 1), true);
});

test("territory labels are at least 13 px and exceed 4.5:1 contrast on every fill", () => {
  function luminance(hex) {
    return [0.2126, 0.7152, 0.0722].reduce((sum, weight, i) => {
      const channel = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255;
      const linear = channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      return sum + weight * linear;
    }, 0);
  }
  const fills = new Set(json("../data/whatif/territory.geojson").features
    .filter(site => site.properties.kind === "area").map(site => site.properties.color));
  assert.ok(territoryLabelStyle.size >= 13);
  for (const fill of [...fills, "#c2c6c5", territoryLabelStyle.halo]) {
    const contrast = (luminance(fill) + 0.05) / (luminance(territoryLabelStyle.color) + 0.05);
    assert.ok(contrast >= 4.5, `${fill} has ${contrast.toFixed(2)}:1 contrast`);
  }
});
