export const UNKNOWN_ROUTE = 255;
export const TIME_TICKS = 2;
export const SCENARIO_MODES = ["drive", "walk", "bus"];

export function scenarioSiteTitle(site) {
  const title = site.type === "exploratory" ? [site.label, site.name] : [site.name ?? site.label, site.address];
  return title.filter(Boolean).join(" · ");
}

// A title with the nearest place name; exploratory points lead with it, since their block group number means nothing to most readers.
export function scenarioSiteName(site, place) {
  if (!place) return scenarioSiteTitle(site);
  return site.type === "exploratory" ? `Near ${place} · ${site.name}` : `${scenarioSiteTitle(site)} · ${place}`;
}

// The modeled site nearest a dropped pin, with its distance in kilometers. Results for a pin come
// from this site's precomputed travel times, so the distance tells the reader how close the match is.
export function nearestSite(sites, [lng, lat]) {
  const scale = Math.cos(lat * Math.PI / 180);
  let best = null, squared = Infinity;
  for (const site of sites) {
    const [x, y] = site.coordinates;
    const d = ((x - lng) * scale) ** 2 + (y - lat) ** 2;
    if (d < squared) [best, squared] = [site, d];
  }
  return best && {site: best, km: Math.sqrt(squared) * 111.32};
}

export function scenarioMapSites(sites, selected, picking) {
  return picking ? sites : sites.filter(site => site.id === selected);
}

export function territoryLabelFits(footprint, width, height, zoom) {
  const degreesPerPixel = 360 / (512 * 2 ** zoom);
  const labelWidth = (width + 2) * degreesPerPixel;
  const labelHeight = (height + 2) * degreesPerPixel;
  return labelWidth <= footprint.label_width && labelHeight <= footprint.label_height &&
    labelWidth * labelHeight <= footprint.label_area;
}

function routeIndex(blocks, mode, network) {
  const i = blocks.routes.indexOf(`${mode}_${network}_minutes`);
  if (i < 0) throw new Error("The selected route was not exported.");
  return i;
}

export function optionsForBlock(row, blocks, mode, network, minutes) {
  const times = row[3][routeIndex(blocks, mode, network)];
  const reached = times.filter(value => value <= minutes * TIME_TICKS).length;
  return reached === 0 && times[0] === UNKNOWN_ROUTE ? null : reached;
}

export function territoryId(row, blocks, mode) {
  return blocks.branch_ids[row[4][routeIndex(blocks, mode, "cpb")]] ?? null;
}

export function decodeSite(buffer, index, mode) {
  const bytes = new Uint8Array(buffer);
  const modeIndex = index.modes.indexOf(mode);
  if (modeIndex < 0 || bytes.length !== index.blocks * index.modes.length) throw new Error("Site route file has the wrong format.");
  const values = bytes.subarray(modeIndex * index.blocks, (modeIndex + 1) * index.blocks);
  if (values.some(code => code > index.over_horizon && code !== index.unknown)) {
    throw new Error("Site route file contains an invalid travel time.");
  }
  return values;
}

function removalTime(row, route, removed) {
  return row[3][route][row[4][route] === removed ? 1 : 0];
}

function weighted(estimates, weights) {
  let value = 0;
  let variance = 0;
  for (let i = 0; i < estimates.length; i++) {
    const weight = weights[i];
    if (weight === 0) continue;
    const [count, moe] = estimates[i];
    value += weight * (count ?? NaN);
    variance += (weight * (moe ?? NaN)) ** 2;
  }
  return [Number.isFinite(value) ? value : null, Number.isFinite(variance) ? Math.sqrt(variance) : null];
}

function newRatio(group, reference, reached, totals, lmiMembership) {
  const [groupCount] = weighted(group, reached);
  const [populationCount] = weighted(reference, reached);
  const [groupTotal] = weighted(group, totals);
  const [populationTotal] = weighted(reference, totals);
  if (groupCount == null || !(groupTotal > 0 && populationCount > 0 && populationTotal > 0)) return [null, null];
  const ratio = (groupCount / populationCount) / (groupTotal / populationTotal);
  let variance = 0;
  for (let i = 0; i < group.length; i++) {
    const fromGroup = (populationTotal / populationCount) * (reached[i] - groupCount / groupTotal) / groupTotal;
    const fromReference = (groupCount / groupTotal) / populationCount *
      (1 - populationTotal / populationCount * reached[i]);
    if (lmiMembership) {
      const gradient = fromReference + (lmiMembership[i] ? fromGroup : 0);
      if (gradient) variance += (gradient * (reference[i][1] ?? NaN)) ** 2;
    } else {
      if (fromGroup) variance += (fromGroup * (group[i][1] ?? NaN)) ** 2;
      if (fromReference) variance += (fromReference * (reference[i][1] ?? NaN)) ** 2;
    }
  }
  return [ratio, Number.isFinite(variance) ? Math.sqrt(variance) : null];
}

export function computeScenario(blocks, population, siteTimes, {action, branch, mode, minutes}) {
  const cpb = routeIndex(blocks, mode, "cpb");
  const any = routeIndex(blocks, mode, "any");
  const limit = minutes * TIME_TICKS;
  const count = population.tract_ids.length;
  const totals = new Float64Array(count).fill(1);
  const weights = Object.fromEntries(["changed", "noBranch", "unknown", "reached", "underservedBefore", "underservedAfter"]
    .map(key => [key, new Float64Array(count)]));
  const added = action === "add";
  const removed = added ? -1 : blocks.branch_ids.indexOf(branch);
  const rows = Object.values(blocks.rows);
  const changedBlocks = [];
  if (siteTimes.length !== rows.length || rows.length !== population.block_tract.length ||
    (!added && removed < 0)) throw new Error("Scenario inputs do not match the dashboard release.");

  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const cpbBefore = row[3][cpb][0];
    const anyBefore = row[3][any][0];
    const cpbAfter = added ? Math.min(cpbBefore, siteTimes[i]) : removalTime(row, cpb, removed);
    const anyAfter = added ? Math.min(anyBefore, siteTimes[i]) : removalTime(row, any, removed);
    const reachedBefore = cpbBefore <= limit;
    const reachedAfter = cpbAfter <= limit;
    const unknownBefore = cpbBefore === UNKNOWN_ROUTE;
    const unknownAfter = cpbAfter === UNKNOWN_ROUTE ||
      (added && !reachedAfter && (unknownBefore || siteTimes[i] === UNKNOWN_ROUTE));
    const underservedBefore = !unknownBefore && !reachedBefore;
    const underservedAfter = !unknownAfter && !reachedAfter;
    const changed = added ? underservedBefore && reachedAfter : reachedBefore && underservedAfter;
    const alternative = added ? anyBefore : anyAfter;
    const tract = population.block_tract[i], fraction = population.fractions[i];
    if (changed) {
      changedBlocks.push(i);
      weights.changed[tract] += fraction;
    }
    if (changed && alternative > limit && alternative !== UNKNOWN_ROUTE) weights.noBranch[tract] += fraction;
    if (unknownBefore || unknownAfter) weights.unknown[tract] += fraction;
    if (reachedAfter) weights.reached[tract] += fraction;
    if (underservedBefore) weights.underservedBefore[tract] += fraction;
    if (underservedAfter) weights.underservedAfter[tract] += fraction;
  }
  const groups = population.groups;
  const estimate = (key, selection) => weighted(groups[key].estimates, selection);
  const underserved = {};
  const delta = weights.underservedAfter.map((value, i) => value - weights.underservedBefore[i]);
  for (const key of ["lmi_residents", "reliant_income", "reliant_age"]) {
    underserved[key] = {
      before: estimate(key, weights.underservedBefore), after: estimate(key, weights.underservedAfter),
      change: estimate(key, delta),
    };
  }
  const changes = {};
  for (const [key, group] of Object.entries(groups)) {
    if (!group.status) continue;
    const reference = groups[group.unit === "households" ? "households" : "population"].estimates;
    changes[key] = {
      count: estimate(key, weights.changed),
      ratio: newRatio(group.estimates, reference, weights.reached, totals,
        key === "lmi_residents" ? population.lmi_membership : null),
      display_status: group.status[mode][minutes] ?? null,
    };
  }
  return {affected: estimate("population", weights.changed), no_branch: estimate("population", weights.noBranch),
    route_unknown: estimate("population", weights.unknown), underserved, groups: changes, changedBlocks};
}

export function scenarioImpact(result, population, group) {
  const everyone = group === "all_residents";
  const change = result.groups[group];
  if (!everyone && change?.display_status !== "show") return null;
  const estimate = everyone ? result.affected : change.count;
  if (estimate[0] == null) return null;
  const {estimates, unit} = population.groups[everyone ? "population" : group];
  return {estimate, unit, blocks: result.changedBlocks.filter(index =>
    population.fractions[index] > 0 && estimates[population.block_tract[index]][0] > 0)};
}
