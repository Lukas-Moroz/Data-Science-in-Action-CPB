import {curveLookup, needFactorText, needScore, orderedRepresentation, reachMinute, selectedGroupReach,
  tractReached} from "./model.mjs";
import {desertStyle, dotStyles, institutions, makeMap, needColors, optionStyles, scenarioStyles} from "./map.mjs";
import {optionsForBlock, territoryId} from "./whatif-model.mjs";
import {createWhatifPanel} from "./whatif-panel.mjs";

const $ = id => document.getElementById(id);
const whole = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2, minimumFractionDigits: 2});
const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 1});
const minutesFmt = new Intl.NumberFormat("en-US", {maximumFractionDigits: 1});
const statusText = {
  show: "Shown", too_few_to_measure: "Too few residents to measure reliably",
  no_residents: "No residents estimated", unavailable: "Estimate unavailable",
};
const titles = {people: "People", need: "Need lens", deserts: "Banking deserts", reach: "Central Pacific Bank reach",
  institutions: "Institutions"};
const state = {
  mode: "drive", network: "cpb", group: "all_residents", tract: "", active: "people", times: {},
  ratioOrder: "ascending",
  layers: {people: true, need: false, deserts: true, reach: false, institutions: true},
  categories: new Set(["cpb_branch", "cpb_atm"]),
  need: new Set(),
};
let summary, getCurves, mapView, tracts, data, explanations, selectedCoverage;
let reachTask, coverageTask, territoryTask, renderingError, whatif;
let scenarioMarkers = {sites: []};
let mapReady = false;

function element(tag, txt = "", className) {
  const node = document.createElement(tag);
  if (txt !== "") node.textContent = txt;
  if (className) node.className = className;
  return node;
}

function option(value, display) {
  const node = element("option", display);
  node.value = value;
  return node;
}

function choices(select, items) {
  select.replaceChildren(...Object.entries(items).map(([key, label]) => option(key, label)));
}

function toggle(container, id, label, checked, onUpdate, className) {
  const row = element("label", "", className);
  const box = element("input");
  box.type = "checkbox";
  box.id = id;
  box.checked = checked;
  box.addEventListener("change", () => onUpdate(box.checked));
  row.append(box, element("span", label));
  container.append(row);
}

const load = async (path, bytes = false) => {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return bytes ? response.arrayBuffer() : response.json();
};
const getReach = () => reachTask ??= load("./data/reach.geojson");
const getTractCoverage = () => coverageTask ??= load("./data/tract_coverage.json");
const getTerritory = () => territoryTask ??= load("./data/whatif/territory.geojson");
const time = () => state.times[state.mode];
const titleForGroup = key => summary.groups[key]?.label ?? key;
const censusTerm = value => value == null ? "Unknown" : value.charAt(0).toUpperCase() + value.slice(1);
const number = value => value == null ? "Unavailable" : whole.format(value);
const pct = value => value == null ? "Unavailable" : percent.format(value);

function activate(layer) {
  state.active = layer;
  $("about-layer").value = layer;
  $("table-layer").value = layer;
  renderExplainer();
  if (!$("map-table").hidden) renderMapTable();
}

function controls() {
  choices($("network"), summary.network_labels);
  choices($("group"), Object.fromEntries(summary.dot_groups.map(key => [key, titleForGroup(key)])));
  choices($("about-layer"), titles);
  choices($("table-layer"), titles);
  $("network").value = state.network;
  $("group").value = state.group;
  for (const [mode, label] of Object.entries(summary.mode_labels)) {
    const radio = element("input");
    radio.type = "radio";
    radio.value = mode;
    radio.name = "mode";
    radio.checked = state.mode === mode;
    radio.addEventListener("change", () => {
      state.mode = mode;
      update();
    });
    const labelWrapper = element("label");
    labelWrapper.append(radio, element("span", label));
    $("mode-options").append(labelWrapper);

    const row = element("div", "", "slider");
    row.id = `slider-${mode}`;
    const labelNode = element("label", "Time limit");
    labelNode.htmlFor = `time-${mode}`;
    const output = element("output");
    output.id = `minutes-${mode}`;
    const input = element("input");
    input.id = labelNode.htmlFor;
    input.type = "range";
    input.min = summary.minutes[0];
    input.max = summary.minutes.at(-1);
    input.step = summary.minutes[1] - summary.minutes[0];
    input.value = state.times[mode];
    input.setAttribute("aria-label", `${label} time limit`);
    const tick = element("datalist");
    tick.id = `standard-${mode}`;
    tick.append(option(summary.standards[mode], "Access standard"));
    input.setAttribute("list", tick.id);
    input.setAttribute("aria-describedby", `note-${mode}`);
    input.addEventListener("input", () => {
      state.times[mode] = Number(input.value);
      update();
    });
    const note = element("p", `Access standard: ${summary.standards[mode]} min. ${summary.standard_notes[mode]}`, "standard-note");
    note.id = `note-${mode}`;
    labelNode.append(output);
    row.append(labelNode, input, tick, note);
    $("sliders").append(row);
  }

  for (const [key, label] of Object.entries(titles)) {
    const id = key === "options" ? "layer-options-view" : `layer-${key}`;
    toggle($("layer-options"), id, label, state.layers[key], value => {
      state.layers[key] = value;
      if (value && (key === "territory" || key === "options")) {
        state.layers.people = false;
        $("layer-people").checked = false;
      }
      if (value && key === "people" && state.layers.options) {
        state.layers.options = false;
        $("layer-options-view").checked = false;
      }
      activate(key);
      update();
    });
    if (key === "institutions") {
      for (const [category, {label: name}] of Object.entries(institutions)) {
        toggle($("layer-options"), `category-${category}`, name, state.categories.has(category), enabled => {
          if (enabled) state.categories.add(category);
          else state.categories.delete(category);
          state.layers.institutions = true;
          $("layer-institutions").checked = true;
          activate("institutions");
          update();
        }, "sub-option");
      }
    }
  }
  for (const [key, label] of Object.entries(summary.need_factors)) {
    state.need.add(key);
    toggle($("need-options"), `factor-${key}`, label, true, enabled => {
      if (enabled) state.need.add(key);
      else state.need.delete(key);
      state.layers.need = true;
      $("layer-need").checked = true;
      activate("need");
      update();
    });
  }
  $("network").addEventListener("change", event => { state.network = event.target.value; update(); });
  $("group").addEventListener("change", event => {
    state.group = event.target.value;
    state.layers.people = true;
    $("layer-people").checked = true;
    activate("people");
    update();
  });
  $("about-layer").addEventListener("change", event => activate(event.target.value));
  $("table-layer").addEventListener("change", event => activate(event.target.value));
  if (Object.hasOwn(state.layers, "territory")) {
    const select = $("territory-branch");
    const branches = data.institutions.features.filter(({properties}) => properties.category === "cpb_branch")
      .sort((a, b) => a.properties.name.localeCompare(b.properties.name));
    select.append(option("", "Select a branch"), ...branches.map(({id, properties}) => option(id, properties.name)));
    for (const event of ["focus", "change", "blur"]) {
      select.addEventListener(event, () => mapView?.focusTerritory(event === "blur" ? "" : select.value));
    }
  }
  $("ratio-sort").addEventListener("click", () => {
    state.ratioOrder = state.ratioOrder === "ascending" ? "descending" : "ascending";
    renderRepresentation(getCurves(state.mode, state.network, time()));
  });
  $("copy-map").addEventListener("click", async () => {
    const url = new URL(location.href);
    url.hash = "access-map";
    $("map-url").hidden = true;
    try {
      await navigator.clipboard.writeText(url.href);
      $("copy-status").textContent = "Map link copied.";
    } catch {
      const field = $("map-url");
      field.hidden = false;
      field.value = url.href;
      field.select();
      $("copy-status").textContent = "Copy the selected map link.";
    }
  });
  $("people-only").addEventListener("click", () => {
    for (const key of Object.keys(state.layers)) {
      state.layers[key] = key === "people";
      $(key === "options" ? "layer-options-view" : `layer-${key}`).checked = state.layers[key];
    }
    activate("people");
    update();
    recordView();
    $("copy-map").focus();
  });
  $("rank-measure").addEventListener("change", () => { renderMapTable(); recordView(); });
  $("map-table-button").addEventListener("click", () => {
    const table = $("map-table");
    table.hidden = !table.hidden;
    recordView();
    $("map-table-button").setAttribute("aria-expanded", String(!table.hidden));
    $("map-table-button").textContent = table.hidden ? "View as table" : "Hide map table";
    if (!table.hidden) {
      renderMapTable();
      $("rank-measure").focus();
      table.scrollIntoView({block: "start"});
    }
  });
  $("tract").append(option("", "Select a tract"), ...Array.from(tracts.values(), tract =>
    option(tract.geoid, `${tract.name}${tract.banking_desert ? " · banking desert" : ""}`)));
  $("tract").value = state.tract;
  $("tract").addEventListener("change", event => selectTract(event.target.value));
}

function placeSearch() {
  const input = $("place-search");
  const matches = $("place-matches");
  const fold = text => text.normalize("NFD").replace(/\p{M}|[ʻ‘’']/gu, "").toLowerCase().trim();
  const offices = data.institutions.features.filter(({properties}) => properties.category !== "cpb_atm" && tracts.has(properties.tract));
  input.addEventListener("input", () => {
    matches.replaceChildren();
    const query = fold(input.value);
    if (!query) return;
    const results = offices.filter(({properties: {name, address}}) => fold(`${name} ${address}`).includes(query));
    const list = element("ul");
    for (const {properties, geometry} of results.slice(0, 12)) {
      const item = element("li");
      const button = element("button", `${properties.name} · ${institutions[properties.category].label} · ${properties.address}`, "secondary");
      button.type = "button";
      button.addEventListener("click", () => {
        input.value = "";
        matches.replaceChildren();
        selectTract(properties.tract, false);
        if (mapReady) mapView.map.jumpTo({center: geometry.coordinates, zoom: 13});
        recordView();
        $("tract").focus({preventScroll: true});
      });
      item.append(button);
      list.append(item);
    }
    const count = results.length;
    const status = element("p", count ? `Showing ${Math.min(12, count)} of ${count} matching offices. Choose one to view its census tract.` : "No matching office. Try a branch name or street.");
    status.setAttribute("role", "status");
    matches.append(status, list);
  });
}

function selectTract(id, record = true) {
  state.tract = tracts.has(String(id)) ? String(id) : "";
  $("tract").value = state.tract;
  if (mapReady) mapView.selectTract(state.tract);
  renderPlace();
  if (record) recordView();
}

// Keep section anchors available for navigation. Map settings use the existing query URL.
let defaults, camera, restoring = false, lastSearch;
function viewSettings() {
  return {
    mode: state.mode, network: state.network, group: state.group, tract: state.tract,
    ...state.times, active: state.active,
    layers: Object.keys(state.layers).filter(key => state.layers[key]).join(","),
    categories: [...state.categories].sort().join(","), need: [...state.need].sort().join(","),
    table: $("map-table").hidden ? "" : "open", rank: $("rank-measure").value,
    camera: camera?.join(",") ?? "",
  };
}

function recordView() {
  if (!defaults || restoring) return;
  const url = new URL(location.href);
  for (const [key, value] of Object.entries(viewSettings())) {
    if (value === defaults[key]) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  if (url.search !== location.search) history.pushState(null, "", url);
  lastSearch = url.search;
}

function recordCamera() {
  if (restoring) return;
  const map = mapView.map;
  const {lng, lat} = map.getCenter();
  camera = [lng, lat, map.getZoom()].map(n => Number(n.toFixed(6)));
  recordView();
}

function restoreCamera() {
  if (!mapReady) return;
  const map = mapView.map;
  if (camera) map.jumpTo({center: camera.slice(0, 2), zoom: camera[2]});
  else map.fitBounds(summary.bounds, {padding: 34, duration: 0});
}

function restoreView(params) {
  restoring = true;
  $("place-search").value = "";
  $("place-matches").replaceChildren();
  const read = key => params.get(key) ?? defaults[key];
  const allowed = (key, choices) => choices.includes(read(key)) ? read(key) : defaults[key];
  state.mode = allowed("mode", Object.keys(summary.mode_labels));
  state.network = allowed("network", Object.keys(summary.network_labels));
  state.group = allowed("group", summary.dot_groups);
  for (const mode of Object.keys(state.times)) {
    const minute = Number(read(mode));
    state.times[mode] = summary.minutes.includes(minute) ? minute : summary.standards[mode];
    $(`time-${mode}`).value = state.times[mode];
  }
  for (const box of $("mode-options").querySelectorAll("input")) box.checked = box.value === state.mode;
  $("network").value = state.network;
  $("group").value = state.group;
  const layers = read("layers").split(",");
  for (const key of Object.keys(state.layers)) {
    state.layers[key] = layers.includes(key);
    $(key === "options" ? "layer-options-view" : `layer-${key}`).checked = state.layers[key];
  }
  for (const [key, prefix, choices] of [["categories", "category", institutions], ["need", "factor", summary.need_factors]]) {
    state[key] = new Set(read(key).split(",").filter(value => Object.hasOwn(choices, value)));
    for (const value of Object.keys(choices)) $(`${prefix}-${value}`).checked = state[key].has(value);
  }
  const coordinates = read("camera").split(",").map(Number);
  camera = coordinates.length === 3 && coordinates.every(Number.isFinite) && Math.abs(coordinates[0]) <= 180
    && Math.abs(coordinates[1]) < 85 && coordinates[2] >= 8 && coordinates[2] <= 16 ? coordinates : null;
  restoreCamera();
  selectTract(read("tract"), false);
  $("map-table").hidden = read("table") !== "open";
  $("map-table-button").setAttribute("aria-expanded", String(!$("map-table").hidden));
  $("map-table-button").textContent = $("map-table").hidden ? "View as table" : "Hide map table";
  $("rank-measure").value = allowed("rank", ["count", "share"]);
  activate(allowed("active", Object.keys(titles)));
  update();
  restoring = false;
}

function initializeMapHistory() {
  defaults = viewSettings();
  lastSearch = location.search;
  restoreView(new URLSearchParams(lastSearch));
  for (const id of ["filters", "about-layer", "table-layer"]) $(id).addEventListener("change", recordView);
  window.addEventListener("popstate", () => {
    if (location.search !== lastSearch) restoreView(new URLSearchParams(location.search));
    lastSearch = location.search;
  });
  $("clear-tract").addEventListener("click", () => { selectTract(""); $("tract").focus(); });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && state.tract) selectTract("");
  });
  $("reset-map").addEventListener("click", () => {
    restoreView(new URLSearchParams());
    $("territory-branch").value = "";
    recordView();
  });
}

function estimate(values, format = pct) {
  if (!values || values[2] !== "show") return statusText[values?.[2]] ?? statusText.unavailable;
  return `${format(values[0])} ± ${format(values[1])}`;
}

function tractTime(tract, key) {
  const index = data.blocks.routes.indexOf(key);
  const [values, unknown] = tract.nearest;
  if (unknown & (1 << index)) return "Unknown";
  return values[index] >= data.blocks.over_limit ? `Over ${summary.minutes.at(-1)} min` : `${minutesFmt.format(values[index])} min`;
}

function addPairs(container, values) {
  const list = element("dl", "", "place-data");
  for (const [title, value] of values) list.append(element("dt", title), element("dd", value));
  container.append(list);
}

function renderPlace() {
  const node = $("place-content");
  node.replaceChildren();
  $("clear-tract").hidden = !state.tract;
  const tract = tracts.get(state.tract);
  if (!tract) {
    node.append(element("p", "Select a tract on the map or use the list above to see its population, banking access and need factors.", "muted"));
    return;
  }
  node.append(element("h3", tract.name));
  if (tract.banking_desert) node.append(element("p", "Banking desert", "tag"));
  addPairs(node, [
    ["Population", estimate(tract.population, number)], ["Community type", censusTerm(tract.community_type)],
    ["Income level", censusTerm(tract.lmi_status)], ["Teller reliance · income", estimate(tract.teller_reliance.income)],
    ["Teller reliance · age", estimate(tract.teller_reliance.age)],
  ]);

  const need = element("details");
  need.open = true;
  need.append(element("summary", "Need factors"));
  addPairs(need, Object.entries(summary.need_factors).map(([key, label]) => {
    const flag = tract.need_flags[key];
    const classification = key === "lmi" && tract.lmi_status !== "unknown" && tract.lmi_status != null
      ? censusTerm(tract.lmi_status) : null;
    return [label, needFactorText(flag, classification, tract.need_estimates[key], pct)];
  }));
  node.append(need);

  const travel = element("details");
  travel.append(element("summary", "Nearest branch times"));
  travel.append(element("p", "Shortest modeled time among this tract’s populated blocks.", "muted"));
  addPairs(travel, Object.keys(summary.mode_labels).flatMap(mode => Object.keys(summary.network_labels).map(network =>
    [`${summary.mode_labels[mode]} · ${network === "cpb" ? "Central Pacific Bank" : "Any branch"}`,
      tractTime(tract, `${mode}_${network}_minutes`)])));
  node.append(travel);

  const groups = element("details");
  groups.append(element("summary", "Population group estimates"));
  addPairs(groups, Object.entries(tract.group_shares).map(([key, values]) => [titleForGroup(key), estimate(values)]));
  node.append(groups);
}

function renderExplainer() {
  fillExplainer($("explanation"), explanations[state.active]);
}

function fillExplainer(out, content) {
  out.replaceChildren();
  out.append(element("dt", "What this shows"), element("dd", content.what));
  const sources = element("dd");
  const list = element("ul");
  for (const source of content.sources) {
    const line = element("li");
    const link = element("a", source.label);
    link.href = source.url;
    line.append(link);
    list.append(line);
  }
  sources.append(list);
  out.append(element("dt", "Where it comes from"), sources, element("dt", "How to read it"), element("dd", content.how),
    element("dt", "Watch out for"), element("dd", content.watch));
}

function legendItem(label, {color = "transparent", shape = "square"}) {
  const item = element("span", "", "legend-item");
  const swatch = element("i", "", `swatch ${shape}`);
  swatch.style.setProperty("--symbol", color);
  swatch.setAttribute("aria-hidden", "true");
  item.append(swatch, document.createTextNode(label));
  return item;
}

function updateLegend() {
  const list = $("legend");
  list.replaceChildren();
  const row = (title, cells) => {
    const line = element("div", "", "legend-row");
    line.append(element("strong", title), ...cells);
    list.append(line);
  };
  const selectedGroup = summary.groups[state.group];
  const dotUnit = selectedGroup?.unit === "households" ? "households" : "residents";
  if (state.layers.people && !state.layers.options) {
    const reach = state.network === "cpb" ? "Central Pacific Bank reached" : "Any branch reached";
    const labels = {reached: reach, alternate: "Other branch only", outside: "Outside reach", unknown: "Route unknown"};
    const active = state.network === "cpb" ? Object.keys(dotStyles) : ["reached", "outside", "unknown"];
    row(`People · each dot ≈ ${number(summary.people_per_dot)} ${dotUnit}`,
      active.map(key => legendItem(labels[key], dotStyles[key])));
  }
  if (state.layers.territory) row("Nearest Central Pacific Bank branch", [
    legendItem("Branch territory", {color: "#9bd5c4"}), legendItem("Beyond the limit or route unknown", {color: "#c2c6c5"}),
  ]);
  if (state.layers.options) {
    const labels = ["0 branches", "1 branch · would lose access if this branch closed", "2 branches", "3+ branches"];
    row(`${summary.network_labels[state.network]} options · each dot ≈ ${number(summary.people_per_dot)} ${dotUnit}`,
      [...labels.map((label, i) => legendItem(label, optionStyles[i])), legendItem("Route unknown", dotStyles.unknown)]);
  }
  if (state.layers.need) row("Need factors flagged",
    [...needColors.slice(0, state.need.size + 1).map((color, score) => legendItem(String(score), {color})),
      legendItem("Some factors unknown", {color: "#dedbeb"})]);
  if (state.layers.deserts) row("Banking deserts", [legendItem("Desert tract", desertStyle)]);
  if (state.layers.reach) row("Branch reach", [
    legendItem(`${summary.mode_labels[state.mode]} · ${reachMinute(summary.reach_minutes, time())} min`, {shape: "line", color: "#145fd5"}),
  ]);
  if (state.layers.institutions) row("Institutions", Object.entries(institutions).filter(([key]) => state.categories.has(key))
    .map(([, values]) => legendItem(values.label, values)));
  if (scenarioMarkers.sites.length) {
    const {action, picking, sites} = scenarioMarkers;
    const entries = action === "remove" ? [legendItem(picking ? "Selectable branch closure" : "Selected closure", scenarioStyles.remove)]
      : picking ? [legendItem("Existing financial-service site", scenarioStyles.existing_site),
        legendItem("Exploratory point", scenarioStyles.exploratory)]
      : [legendItem("Selected site", scenarioStyles[sites[0].type])];
    row("Scenario sites", entries);
  }
}

function renderStats(rows) {
  const all = rows.get("all_residents");
  const label = titleForGroup(state.group);
  const group = selectedGroupReach(rows, state.group, label);
  const {label: acs, vintage} = summary.sources.acs;
  const source = `${acs.split(", ")[1]} ${vintage}`;
  const groupReach = group.displayStatus && group.displayStatus !== "show"
    ? statusText[group.displayStatus] : number(group.reached);
  const row = rows.get(state.group);
  const counts = [row?.group_total, row?.group_reached, row?.group_unknown_routing];
  if (counts.every(Number.isFinite) && (!row.display_status || row.display_status === "show")) {
    const outside = Math.max(0, row.group_total - row.group_reached - row.group_unknown_routing);
    const population = state.group === "all_residents" ? "Oʻahu residents" : summary.groups[state.group].unit === "households" ? "households" : "residents";
    const subject = state.group === "all_residents" ? population : `${population} in the “${label}” group`;
    const branch = state.network === "cpb" ? "a CPB branch" : "any bank or credit union branch";
    const travel = {drive: "drive", walk: "walk", bus: "bus or walk trip"}[state.mode];
    $("gap-claim").textContent = `An estimated ${number(outside)} ${subject} are beyond a ${time()}-minute ${travel} to ${branch}. The estimate excludes ${number(row.group_unknown_routing)} with unknown routes.`;
  } else {
    $("gap-claim").textContent = `${label} outside reach: ${statusText[row?.display_status] ?? statusText.unavailable}.`;
  }
  const triples = [[pct(group.share), group.coverageLabel, source],
    [groupReach, state.group === "all_residents" ? "Residents reached" : `${label} reached`, source],
    [number(all?.group_unknown_routing), "Residents with unknown routes (all Oʻahu)", `${summary.mode_labels[state.mode]} model`]];
  $("stats").replaceChildren(...triples.map(([value, label, foot]) => {
    const card = element("div", "", "stat");
    card.append(element("strong", value), element("span", label), element("small", foot));
    return card;
  }));
}

function renderRepresentation(rows) {
  const groups = orderedRepresentation(rows, state.ratioOrder, titleForGroup);
  const span = Math.max(summary.ratio_reference,
    ...groups.filter(row => row.display_status === "show" && Number.isFinite(row.representation_ratio))
      .map(row => row.ratio_high_90 ?? row.representation_ratio));
  $("ratio-heading").setAttribute("aria-sort", state.ratioOrder);
  $("ratio-sort").textContent = state.ratioOrder === "ascending" ? "Sort highest first" : "Sort lowest first";
  $("interval-heading").textContent = `${summary.moe_confidence}% interval`;
  $("representation-context").textContent = `${summary.mode_labels[state.mode]} · ${time()} min · ${summary.network_labels[state.network]}`;
  $("ratio-rows").replaceChildren(...groups.map(row => {
    const visible = row.display_status === "show" && Number.isFinite(row.representation_ratio);
    const tr = element("tr", "", visible ? "" : "unavailable");
    const name = element("th", titleForGroup(row.group));
    name.scope = "row";
    if (visible) {
      const reference = summary.groups[row.group]?.unit === "households" ? "Oʻahu households overall" : "Oʻahu residents overall";
      let reading;
      if (row.ratio_low_90 == null || row.ratio_high_90 == null) {
        reading = "An uncertainty interval is unavailable.";
      } else if (row.ratio_high_90 < 1 || row.ratio_low_90 > 1) {
        const direction = row.representation_ratio < 1 ? "lower" : "higher";
        reading = `Estimated reach is about ${pct(Math.abs(1 - row.representation_ratio))} ${direction} than for ${reference}.`;
      } else {
        reading = `The ${summary.moe_confidence}% interval includes equal reach with ${reference}.`;
      }
      name.append(element("p", reading, "muted"));
    }
    if (row.lmi_unknown_as_lmi_ratio != null && visible) {
      name.append(element("p", `All unknown income tracts treated as low or moderate income: ${decimal.format(row.lmi_unknown_as_lmi_ratio)}. ${number(row.lmi_unknown_population)} residents in unknown tracts.`, "muted"));
    }
    const chart = element("div", "", "plot");
    chart.setAttribute("aria-hidden", "true");
    const position = value => `${100 * value / span}%`;
    const parity = element("i", "", "parity");
    parity.style.left = position(summary.ratio_reference);
    chart.append(parity);
    if (visible) {
      const point = element("i", "", "point");
      point.style.left = position(row.representation_ratio);
      if (row.ratio_low_90 != null && row.ratio_high_90 != null) {
        const interval = element("i", "", "interval");
        interval.style.left = position(row.ratio_low_90);
        interval.style.width = position(row.ratio_high_90 - row.ratio_low_90);
        chart.append(interval);
      }
      chart.append(point);
    }
    const chartCell = element("td");
    chartCell.append(chart);
    tr.append(name, element("td", visible ? decimal.format(row.representation_ratio) : "—"),
      element("td", visible && row.ratio_low_90 != null
        ? `${decimal.format(row.ratio_low_90)}–${decimal.format(row.ratio_high_90)}` : "—"),
      chartCell, element("td", visible ? statusText.show : statusText[row.display_status] ?? statusText.unavailable));
    return tr;
  }));
}

let tableVersion = 0;
function districtBranchTable(layer, mode, network, minute) {
  const rows = new Map();
  if (layer !== "territory" && layer !== "options") return rows;
  for (const [id, block] of Object.entries(data.blocks.rows)) {
    const tract = id.slice(0, 11);
    if (layer === "territory") {
      const branch = territoryId(block, data.blocks, mode);
      if (!rows.has(tract)) rows.set(tract, new Set());
      if (branch != null) rows.get(tract).add(data.branchNames.get(branch) ?? branch);
    } else {
      if (!rows.has(tract)) rows.set(tract, [0, 0, 0, 0, 0]);
      const count = optionsForBlock(block, data.blocks, mode, network, minute);
      rows.get(tract)[count ?? 4] += block[0];
    }
  }
  return rows;
}

function renderRanking(route, minute) {
  const coverage = selectedCoverage.all_residents;
  const unknown = new Map();
  const mask = 1 << data.blocks.routes.indexOf(route);
  for (const [block, [population, , flags]] of Object.entries(data.blocks.rows)) {
    if (flags & mask) {
      const tract = block.slice(0, 11);
      unknown.set(tract, (unknown.get(tract) ?? 0) + population);
    }
  }
  const landmarks = new Map();
  for (const {properties: office} of data.institutions.features) {
    if (office.category === "cpb_atm") continue;
    if (!landmarks.has(office.tract)) landmarks.set(office.tract, office.name);
  }
  const ranked = [];
  for (const tract of tracts.values()) {
    const total = coverage.totals[tract.geoid];
    if (!(total > 0)) continue;
    const unclassified = unknown.get(tract.geoid) ?? 0;
    const reached = tractReached(coverage.routes[route][tract.geoid], minute);
    const count = Math.max(0, total - reached - unclassified);
    ranked.push({tract, count, share: count / total, unclassified});
  }
  const measure = $("rank-measure").value;
  ranked.sort((a, b) => b[measure] - a[measure] || a.tract.geoid.localeCompare(b.tract.geoid));
  const context = [summary.mode_labels[state.mode], `${minute} min`, summary.network_labels[state.network], "All residents", `ACS ${summary.sources.acs.vintage}`];
  $("rank-context").textContent = context.join(" · ") + ". Residents with unknown routes are counted separately. Each office name is a landmark inside its tract.";
  const header = ["Rank", "Census tract", "Office landmark", "Residents beyond reach", "Share of all residents", "Unknown routes"];
  const rows = ranked.slice(0, 10).map(({tract, count, share, unclassified}, i) =>
    [i + 1, tract.name, landmarks.get(tract.geoid) ?? "—", Math.round(count), pct(share), Math.round(unclassified)]);
  const table = element("table");
  const heading = table.createTHead().insertRow();
  for (const label of header) heading.append(element("th", label));
  const body = table.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) row.append(element("td", typeof value === "number" ? number(value) : value));
  }
  $("rank-results").replaceChildren(table);
  const download = $("rank-download");
  download.disabled = false;
  download.onclick = () => {
    const csv = [[...header, "Mode", "Time limit", "Network", "Group", "Population source", "Rank measure"],
      ...rows.map(row => [...row, ...context, $("rank-measure").selectedOptions[0].text])];
    const content = csv.map(row => row.map(cell => '"' + String(cell).replaceAll('"', '""') + '"').join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF", content], {type: "text/csv;charset=utf-8"}));
    const link = element("a");
    link.href = url;
    link.download = `oahu-top-10-${state.mode}-${minute}min-${state.network}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
}

async function renderMapTable() {
  const version = ++tableVersion;
  const out = $("map-table-content");
  const layer = state.active;
  const group = state.group;
  const mode = state.mode;
  const minute = time();
  const route = `${mode}_${state.network}_minutes`;
  try {
    selectedCoverage ??= await getTractCoverage();
  } catch (error) {
    if (tableVersion !== version) return;
    coverageTask = undefined;
    $("rank-download").disabled = true;
    $("rank-results").textContent = `Ranked estimates unavailable. ${error.message}`;
    if (layer === "people") {
      out.textContent = error.message;
      return;
    }
  }
  if (tableVersion !== version) return;
  if (selectedCoverage) renderRanking(route, minute);
  const tbl = element("table");
  tbl.append(element("caption", `${titles[layer]} by census tract`, "sr-only"));
  const columns = {
    people: [`${titleForGroup(group)} reached`, "Estimate in tract"],
    need: ["Flagged factors", "Factors with unknown status"], deserts: ["Banking desert", "Community type"],
    reach: ["Reachable blocks", "Nearest branch time"], institutions: ["Visible institutions"],
    territory: ["Nearest CPB branches across populated blocks"],
    options: ["No branch", "One branch", "Two branches", "Three or more", "Unknown routes"],
  };
  const branchRows = districtBranchTable(layer, mode, state.network, minute);
  const header = tbl.createTHead().insertRow();
  for (const name of ["Census tract", ...columns[layer]]) {
    const cell = element("th", name);
    cell.scope = "col";
    header.append(cell);
  }
  const body = tbl.createTBody();
  for (const tract of tracts.values()) {
    const row = body.insertRow();
    const address = element("th", "");
    address.scope = "row";
    const control = element("button", tract.name, "secondary");
    control.type = "button";
    control.addEventListener("click", () => { selectTract(tract.geoid); $("tract").focus(); });
    address.append(control);
    row.append(address);
    let values;
    if (layer === "people") {
      const entry = selectedCoverage[group];
      values = [number(tractReached(entry.routes[route][tract.geoid], minute)), number(entry.totals[tract.geoid] ?? 0)];
    } else if (layer === "need") {
      const counts = needScore(tract.need_flags, state.need);
      values = [number(counts.flagged), number(counts.unknown)];
    } else if (layer === "reach") {
      values = [number(summary.reach_by_tract[mode][reachMinute(summary.reach_minutes, minute)]?.[tract.geoid] ?? 0),
        tractTime(tract, `${mode}_cpb_minutes`)];
    } else if (layer === "deserts") {
      values = [tract.banking_desert == null ? "Unknown" : tract.banking_desert ? "Yes" : "No",
        censusTerm(tract.community_type)];
    } else if (layer === "territory") {
      values = [Array.from(branchRows.get(tract.geoid) ?? []).sort().join(", ") || "Unavailable"];
    } else if (layer === "options") {
      values = (branchRows.get(tract.geoid) ?? [0, 0, 0, 0, 0]).map(number);
    } else {
      const matches = data.institutions.features.filter(feature =>
        feature.properties.tract === tract.geoid && state.categories.has(feature.properties.category));
      values = [matches.map(({properties}) => properties.name).join(", ") || "None"];
    }
    row.append(...values.map(value => element("td", value)));
  }
  out.replaceChildren(tbl);
}

function showMapError(message) {
  renderingError = message;
  $("map-message").hidden = false;
  $("map-message").textContent = `Map unavailable. The tract selector and tables are available. ${message}`;
}

let mapFrame, mapVersion = 0, lastDots, lastNeed, lastReach, lastVisibility, lastTerritory, lastMarkers;
let firstDrawStarted = false;
function renderMap() {
  if (!mapReady || renderingError) return;
  cancelAnimationFrame(mapFrame);
  mapFrame = requestAnimationFrame(async () => {
    const version = ++mapVersion;
    const dots = [state.group, state.mode, state.network, time(), state.layers.options === true];
    const dotKey = dots.join("/");
    if ((state.layers.people || state.layers.options) && dotKey !== lastDots) {
      mapView.showDots(...dots);
      lastDots = dotKey;
    }
    const needKey = [...state.need].join("/");
    if (state.layers.need && needKey !== lastNeed) {
      mapView.showNeed(state.need);
      lastNeed = needKey;
    }
    const visibility = JSON.stringify([state.layers, [...state.categories]]);
    if (visibility !== lastVisibility) {
      mapView.showLayers(state.layers, [...state.categories]);
      if (!state.layers.territory) mapView.focusTerritory("");
      lastVisibility = visibility;
    }
    if (lastMarkers !== scenarioMarkers) {
      const {sites, action, selected} = scenarioMarkers;
      mapView.showScenarioSites(sites, action, selected);
      lastMarkers = scenarioMarkers;
    }
    if (!firstDrawStarted) {
      firstDrawStarted = true;
      mapView.map.once("idle", () => {
        performance.mark("access-map-drawn");
        document.body.dataset.mapDrawn = "true";
      });
    }
    const reachKey = `${state.mode}/${reachMinute(summary.reach_minutes, time())}`;
    if (state.layers.reach && reachKey !== lastReach) {
      try {
        const geometry = await getReach();
        if (version === mapVersion && state.layers.reach) {
          mapView.showReach(geometry, state.mode, time());
          lastReach = reachKey;
        }
      } catch (error) {
        showMapError(error.message);
      }
    }
    const territoryKey = `${state.mode}/${time()}`;
    if (state.layers.territory && lastTerritory !== territoryKey) {
      try {
        const geometry = await getTerritory();
        if (version === mapVersion && state.layers.territory) {
          mapView.showTerritory(geometry, state.mode, time());
          const select = $("territory-branch");
          if (document.activeElement === select) mapView.focusTerritory(select.value);
          lastTerritory = territoryKey;
        }
      } catch (error) {
        showMapError(error.message);
      }
    }
  });
}

function update() {
  for (const mode of Object.keys(summary.mode_labels)) {
    const current = state.times[mode];
    const standard = current === summary.standards[mode] ? " · Access standard" : "";
    $(`slider-${mode}`).hidden = mode !== state.mode;
    $(`minutes-${mode}`).textContent = `${current} min`;
    $(`time-${mode}`).setAttribute("aria-valuetext", `${current} minutes${standard}`);
  }
  $("map-caption").textContent = `${summary.mode_labels[state.mode]} · ${time()} min · ${summary.network_labels[state.network]}`;
  $("map-view-context").textContent = `Oʻahu · ${$("map-caption").textContent} · ${titleForGroup(state.group)} · ACS ${summary.sources.acs.vintage}`;
  const overlays = Object.keys(titles).filter(key => state.layers[key]).map(key => {
    if (key === "institutions") return [...state.categories].map(id => institutions[id].label).join(", ");
    return titles[key];
  }).filter(Boolean);
  $("visible-layers").textContent = `Layers: ${overlays.join(" · ") || "None"}`;
  $("people-only").hidden = !Object.keys(state.layers).some(key => key !== "people" && state.layers[key]);
  $("copy-status").textContent = "";
  $("map-url").hidden = true;
  $("territory-control").hidden = !state.layers.territory;
  const rows = getCurves(state.mode, state.network, time());
  renderStats(rows);
  updateLegend();
  renderRepresentation(rows);
  whatif?.update();
  renderMap();
  if (!$("map-table").hidden) renderMapTable();
}

function renderSources() {
  for (const link of document.querySelectorAll('a[href="#sources"]')) {
    link.addEventListener("click", () => { $("sources").open = true; });
  }
  if (location.hash === "#sources") $("sources").open = true;
  for (const {label, vintage, url} of Object.values(summary.sources)) {
    const row = element("li");
    const link = element("a", label);
    link.href = url;
    row.append(link, document.createTextNode(` · ${vintage}`));
    $("source-list").append(row);
  }
  const gate = summary.gate_sensitivity.filter(row => row.network === "cpb" && row.mode === "drive");
  $("sensitivity-note").textContent = `Gate exit sensitivity at the drive standard for Central Pacific Bank: ${gate.map(row =>
    `${row.gate_delay_minutes} min = ${pct(row.coverage)}${row.primary ? " (primary)" : ""}`).join(", ")}.`;
}

async function start() {
  const [summaryData, blockData, dots, tractData, deserts, bankData, content] = await Promise.all([
    load("./data/summary.json"), load("./data/blocks.json"), load("./data/dots.json"), load("./data/tracts.geojson"),
    load("./data/deserts.geojson"), load("./data/institutions.geojson"), load("./content/explainers.json"),
  ]);
  summary = summaryData;
  explanations = content;
  data = {summary, blocks: blockData, dots, tracts: tractData, deserts, institutions: bankData};
  tracts = new Map(tractData.features.map(({id, properties}) => [id, properties]));
  getCurves = curveLookup(summary);
  state.times = {...summary.standards};
  if (blockData.whatif_version) {
    data.branchNames = new Map(bankData.features.map(feature => [feature.id, feature.properties.name]));
    Object.assign(titles, {territory: "Branch territory", options: "Branch options"});
    Object.assign(state.layers, {territory: false, options: false});
    $("whatif").hidden = $("whatif-nav").hidden = false;
    fillExplainer($("scenario-explainer"), explanations.whatif);
    whatif = createWhatifPanel({blocks: blockData, summary, fetchData: load, readTimes: () => ({times: state.times, mode: state.mode}),
      onMarkers(sites, action, selected, picking) {
        scenarioMarkers = {sites, action, selected, picking};
        updateLegend();
        renderMap();
      }});
  }
  controls();
  placeSearch();
  initializeMapHistory();
  renderPlace();
  renderSources();
  for (const id of ["workspace", "representation", "sources"]) $(id).hidden = false;
  $("load-status").hidden = true;
  update();
  try {
    mapView = makeMap(data, id => selectTract(String(id) === state.tract ? "" : id), showMapError, id => whatif?.chooseOnMap(id));
    mapView.map.once("load", () => {
      mapReady = true;
      restoreCamera();
      mapView.map.on("moveend", recordCamera);
      mapView.selectTract(state.tract);
      renderMap();
    });
  } catch (error) {
    showMapError(error.message);
  }
  document.body.dataset.ready = "true";
}

start().catch(error => { $("load-status").textContent = `Dashboard could not load. ${error.message}`; });
