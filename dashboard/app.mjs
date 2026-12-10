import {blockGeometry, curveLookup, dotStatus, gapsByHex, groupBlockCounts, hexClass, hexKey, hexPolygon, HEX_BREAKS,
  needClass, needFactorText, needScore, orderedRepresentation, reachMinute, selectedGroupReach, tractReached} from "./model.mjs";
import {anyReachLabels, desertStyle, hexColors, institutions, makeMap, needColors, needUnknownColor, reachStyles,
  scenarioImpactColors, scenarioStyles, territoryStyle} from "./map.mjs";
import {optionsForBlock, territoryId} from "./whatif-model.mjs";
import {createWhatifPanel} from "./whatif-panel.mjs";
import {renderScenarioPins} from "./whatif.mjs";
import {createTour} from "./tour.mjs";

const $ = id => document.getElementById(id);
const whole = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2, minimumFractionDigits: 2});
const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 1});
const minutesFmt = new Intl.NumberFormat("en-US", {maximumFractionDigits: 1});
const fold = text => text.normalize("NFD").replace(/\p{M}|[ʻ‘’']/gu, "").toLowerCase().trim();
const statusText = {
  show: "Shown", too_few_to_measure: "Too few residents to measure reliably",
  no_residents: "No residents estimated", unavailable: "Estimate unavailable",
};
// Three questions, one map view each. Area fills are never stacked.
const views = {
  reach: {label: "Who can reach a branch?", table: "people"},
  need: {label: "Where is need highest?", table: "need"},
  territory: {label: "Which branch serves where?", table: "territory"},
};
const overlays = {others: "Other banks and credit unions", deserts: "Banking deserts (outline)"};
// Tract tables, independent of the map view.
const titles = {people: "Who can reach a branch", need: "Need factors", deserts: "Banking deserts",
  reach: "Central Pacific Bank reach", institutions: "Branches and offices"};
const state = {
  view: "reach", gaps: false, others: false, deserts: false,
  mode: "drive", network: "cpb", group: "all_residents", tract: "", branch: "", times: {},
  ratioOrder: "ascending", allGroups: false, table: "people", about: false,
  need: new Set(),
};
let summary, getCurves, mapView, tracts, data, explanations, selectedCoverage;
let coverageTask, populationTask, renderingError, whatif, tour;
let scenarioMarkers = {sites: [], pins: []};
const scenarioPins = new Map();
let mapReady = false;
let blockIds, blockTracts, blockAreas, blockCentroids, blockHexes;
const countCache = new Map();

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

function toggle(container, id, label, checked, onUpdate, type = "checkbox", name) {
  const row = element("label");
  const box = element("input");
  box.type = type;
  box.id = id;
  if (name) box.name = name;
  box.checked = checked;
  box.addEventListener("change", () => onUpdate(box.checked));
  row.append(box, element("span", label));
  container.append(row);
  return box;
}

const load = async (path, bytes = false) => {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return bytes ? response.arrayBuffer() : response.json();
};
let branchProfilesTask, depositsTask;
const getBranchProfiles = () => branchProfilesTask ??= load("./data/branch_profiles.json").catch(() => null);
function getDeposits() {
  if (location.hostname !== "127.0.0.1") return Promise.resolve(null);
  return depositsTask ??= Promise.all([load("./data/branch_deposits.json"), load("./content/deposits.json")])
    .then(([data, content]) => ({data, content})).catch(() => null);
}

export function branchProfile(id, profiles, deposits) {
  const officeJobs = profiles?.branches[id]?.office_jobs_10min;
  const deposit = deposits?.data.branches[id];
  const band = deposit && deposits.content.bands[deposit.band];
  return {officeJobs, deposits: band ? deposit.deposits_musd : undefined, band};
}

async function appendBranchProfile(target, id) {
  if (target.querySelector(".branch-profile")) return;
  const block = element("div", "", "branch-profile");
  block.hidden = true;
  target.append(block);
  const [profiles, deposits] = await Promise.all([getBranchProfiles(), getDeposits()]);
  if (!block.isConnected) return;
  const profile = branchProfile(id, profiles, deposits);
  if (profile.deposits != null) {
    const figure = element("p");
    figure.append(element("strong", `$${number(profile.deposits)}M in deposits, June 2026`));
    block.append(figure, element("p", profile.band, "branch-deposit-band"));
  }
  if (profile.officeJobs != null) block.append(element("p", `Office jobs within a 10-minute drive: ${number(profile.officeJobs)}`));
  if (profile.deposits != null) {
    const caveat = element("p", deposits.content.caveat + " ", "muted");
    const link = element("a", "Sources");
    link.href = "#sources";
    link.addEventListener("click", () => { $("sources").open = true; });
    caveat.append(link);
    block.append(caveat);
  }
  block.hidden = !block.childElementCount;
}

function profilePopup(id) {
  const branch = data.offices.get(String(id));
  if (branch?.category !== "cpb_branch") return;
  for (const popup of $("map").querySelectorAll(".maplibregl-popup-content")) {
    const title = popup.querySelector("strong")?.textContent ?? popup.firstChild?.textContent;
    if (title === branch.name) appendBranchProfile(popup, id);
  }
}

function branchPopup(id) {
  const office = data.offices.get(String(id));
  const content = element("div", "", "branch-popup");
  content.append(element("strong", office.name));
  const jobs = element("p");
  jobs.hidden = true;
  const details = element("a", "Details");
  details.href = "#place-panel";
  details.addEventListener("click", event => {
    event.preventDefault();
    selectTract(office.tract, true, String(id));
    placeOpener = $("territory-branch");
    focusPlace();
  });
  content.append(jobs, details);
  getBranchProfiles().then(profiles => {
    const {officeJobs} = branchProfile(id, profiles);
    if (officeJobs == null) return;
    jobs.textContent = `Office jobs within a 10-minute drive: ${number(officeJobs)}`;
    jobs.hidden = false;
  });
  return content;
}
const getTractCoverage = () => coverageTask ??= load("./data/tract_coverage.json").catch(error => {
  coverageTask = undefined;
  throw error;
});
const populationGroupsPath = "./data/whatif/groups.json";
const getPopulationGroups = () => populationTask ??= load(populationGroupsPath)
  .then(groups => data.groups = groups)
  .catch(error => {
    populationTask = undefined;
    throw error;
  });
const time = () => state.times[state.mode];
const titleForGroup = key => summary.groups[key]?.label ?? key;
const censusTerm = value => value == null ? "Unknown" : value.charAt(0).toUpperCase() + value.slice(1);
const number = value => value == null ? "Unavailable" : whole.format(value);
const pct = value => value == null ? "Unavailable" : percent.format(value);
const unitFor = key => summary.groups[key]?.unit === "households" ? "households" : "residents";
const showOthers = () => state.others || state.network === "any";

function groupCounts(key) {
  if (!countCache.has(key)) {
    const counts = groupBlockCounts(data.blocks, data.groups, key === "population" ? "all_residents" : key)
      ?? groupBlockCounts(data.blocks, data.groups, "all_residents");
    countCache.set(key, {counts, densities: counts.map((count, i) => count / Math.max(blockAreas[i], .005))});
  }
  return countCache.get(key);
}

function setView(view) {
  state.view = views[view] ? view : "reach";
  state.table = views[state.view].table;
  $("table-layer").value = state.table;
  for (const box of $("view-options").querySelectorAll("input")) box.checked = box.value === state.view;
}

function initializeGuide() {
  const key = "oahu-bank-access-guide-dismissed";
  const guide = $("first-visit-guide");
  const opener = $("show-guide");
  const setOpen = open => {
    guide.hidden = !open;
    opener.setAttribute("aria-expanded", String(open));
  };
  function dismiss() {
    setOpen(false);
    try {
      localStorage.setItem(key, "1");
    } catch {
      // The guide remains usable when the browser blocks storage.
    }
    opener.focus();
  }
  let dismissed = false;
  try {
    dismissed = localStorage.getItem(key) === "1";
  } catch {
    // A private session or file viewer may block storage.
  }
  const sharedView = location.search || location.hash === "#access-map";
  setOpen(!dismissed && !sharedView);
  opener.addEventListener("click", () => {
    setOpen(true);
    $("guide-heading").focus();
  });
  $("dismiss-guide").addEventListener("click", dismiss);
  guide.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.stopPropagation();
      dismiss();
    }
  });
}

function controls() {
  const filterToggle = $("toggle-filters");
  const showFilters = open => filterToggle.setAttribute("aria-expanded", String(open));
  filterToggle.addEventListener("click", () => showFilters(filterToggle.getAttribute("aria-expanded") !== "true"));
  document.querySelector('.skip[href="#lens"]').addEventListener("click", () => showFilters(true));
  for (const [key, {label}] of Object.entries(views)) {
    if (key === "territory" && !titles.territory) continue;
    toggle($("view-options"), `view-${key}`, label, state.view === key, () => {
      setView(key);
      update();
    }, "radio", "view").value = key;
  }
  $("gaps-only").addEventListener("change", event => { state.gaps = event.target.checked; update(); });
  for (const [key, label] of Object.entries(overlays)) {
    toggle($("overlay-options"), `show-${key}`, label, state[key], value => {
      state[key] = value;
      update();
    });
  }
  $("show-others").setAttribute("aria-describedby", "others-note");
  choices($("network"), summary.network_labels);
  choices($("group"), Object.fromEntries(summary.dot_groups.map(key => [key, titleForGroup(key)])));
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
  for (const [key, label] of Object.entries(summary.need_factors)) {
    state.need.add(key);
    toggle($("need-options"), `factor-${key}`, label, true, enabled => {
      if (enabled) state.need.add(key);
      else state.need.delete(key);
      update();
    });
  }
  $("network").addEventListener("change", event => {
    state.network = event.target.value;
    update();
  });
  $("group").addEventListener("change", event => { state.group = event.target.value; update(); });
  $("table-layer").addEventListener("change", event => { state.table = event.target.value; renderMapTable(); recordView(); });
  if (titles.territory) {
    const select = $("territory-branch");
    const branches = data.institutions.features.filter(({properties}) => properties.category === "cpb_branch")
      .sort((a, b) => a.properties.name.localeCompare(b.properties.name));
    select.append(option("", "Select a branch"), ...branches.map(({id, properties}) => option(id, properties.name)));
    select.addEventListener("change", () => {
      const branch = select.value;
      selectTract(data.offices.get(branch)?.tract, true, branch);
      mapView?.focusTerritory(branch);
      placeOpener = select;
    });
  }
  $("ratio-sort").addEventListener("click", () => {
    state.ratioOrder = state.ratioOrder === "ascending" ? "descending" : "ascending";
    renderRepresentation(getCurves(state.mode, state.network, time()));
  });
  $("ratio-all").addEventListener("click", () => {
    state.allGroups = !state.allGroups;
    renderRepresentation(getCurves(state.mode, state.network, time()));
  });
  $("copy-map").addEventListener("click", async () => {
    const url = currentViewUrl();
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
  const downloads = element("div", "", "table-downloads");
  const allTracts = element("button", "Download all tracts as CSV", "secondary");
  allTracts.id = "tract-download";
  allTracts.type = "button";
  allTracts.disabled = true;
  $("rank-panel").after(downloads);
  downloads.append($("rank-download"), allTracts);
  $("rank-measure").addEventListener("change", () => { renderMapTable(); recordView(); });
  $("map-table-button").addEventListener("click", () => {
    showTable($("map-table").hidden);
    recordView();
    if (!$("map-table").hidden) $("table-layer").focus();
  });
  $("about-map").addEventListener("click", () => {
    if (state.about) closeAbout();
    else {
      state.about = true;
      renderDrawer();
      $("about-heading").focus();
    }
  });
  $("close-drawer").addEventListener("click", closeAbout);
  $("close-place").addEventListener("click", closePlace);
  $("tract").append(option("", "Select a tract"), ...Array.from(tracts.values())
    .sort((a, b) => a.name.localeCompare(b.name, "en", {numeric: true}))
    .map(tract => option(tract.geoid, `${tract.name}${tract.banking_desert ? " · banking desert" : ""}`)));
  $("tract").value = state.tract;
  $("tract").addEventListener("change", event => {
    selectTract(event.target.value);
    if (state.tract) placeOpener = $("tract");
  });
}

function showTable(open) {
  $("map-table").hidden = !open;
  $("workspace").classList.toggle("table-view", open);
  $("map-table-button").setAttribute("aria-expanded", String(open));
  $("map-table-button").textContent = open ? "Back to the map" : "View as table";
  if (open) renderMapTable();
  else mapView?.map.resize();
}

function pointInRing([x, y], ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function segmentDistanceSquared([x, y], [ax, ay], [bx, by]) {
  const dx = bx - ax, dy = by - ay;
  const length = dx * dx + dy * dy;
  const ratio = length ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / length)) : 0;
  return (x - ax - ratio * dx) ** 2 + (y - ay - ratio * dy) ** 2;
}

function withBranchLabels(territory, offices) {
  const branches = new Map(offices.features.filter(({properties}) => properties.category === "cpb_branch")
    .map(({id, geometry}) => [String(id), geometry]));
  const features = territory.features.flatMap(feature => {
    if (feature.properties.kind !== "label") return [feature];
    const geometry = branches.get(feature.properties.branch);
    return geometry ? [{...feature, geometry}] : [];
  });
  return {...territory, features};
}

function tractAt(point) {
  for (const {id, geometry} of data.tracts.features) {
    const polygons = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
    if (polygons.some(([outer, ...holes]) => pointInRing(point, outer) && !holes.some(hole => pointInRing(point, hole)))) return id;
  }
  return "";
}

export function tractSearchCode(text) {
  return text.trim().match(/^(?:(?:census\s+)?tract\s+)?(\d{1,4}\.\d{2}|\d{3,6})$/i)?.[1].replace(".", "");
}

function placeSearch() {
  const input = $("place-search");
  const matches = $("place-matches");
  const kinds = {city: "City", town: "Town", village: "Village", suburb: "Neighborhood", quarter: "Neighborhood",
    neighbourhood: "Neighborhood", hamlet: "Place"};
  const places = data.places.features.map(({properties, geometry}) => ({
    name: properties.name, detail: kinds[properties.kind] ?? "Place", search: fold(properties.name),
    coordinates: geometry.coordinates, tract: null, priority: 0,
  }));
  const offices = data.institutions.features.filter(({properties}) => properties.category !== "cpb_atm" && tracts.has(properties.tract))
    .map(({id, properties, geometry}) => ({
      // Different banks share mall addresses and branch names, so name the bank.
      name: properties.name, detail: `${properties.bank ?? institutions[properties.category].label} · ${properties.address}`,
      search: fold(`${properties.name} ${properties.bank ?? ""} ${properties.address}`), coordinates: geometry.coordinates, tract: properties.tract,
      priority: properties.category === "cpb_branch" ? 1 : 2, branch: String(id),
    }));
  const tractsByCode = new Map(data.tracts.features.map(({id, geometry, properties}) => [tractSearchCode(properties.name),
    {name: properties.name, tract: id, geometry}]));
  input.addEventListener("input", () => {
    matches.replaceChildren();
    const query = fold(input.value);
    if (!query) return;
    const starts = item => item.search.startsWith(query) ? 0 : 1;
    const results = [...places, ...offices].filter(item => item.search.includes(query))
      .sort((a, b) => starts(a) - starts(b) || a.priority - b.priority);
    const exactTract = tractsByCode.get(tractSearchCode(query));
    if (exactTract) results.unshift(exactTract);
    const list = element("ul");
    for (const item of results.slice(0, 8)) {
      const row = element("li");
      const button = element("button", item.name);
      button.type = "button";
      if (item.detail) button.append(element("small", item.detail));
      button.addEventListener("click", () => {
        input.value = "";
        matches.replaceChildren();
        if (!$("map-table").hidden) showTable(false);
        selectTract(item.tract ?? tractAt(item.coordinates), false, item.branch);
        if (mapReady) {
          const center = item.geometry ? blockGeometry(item.geometry).centroid : item.coordinates;
          mapView.map.jumpTo({center, zoom: 13});
        }
        recordView();
        placeOpener = input;
        if (state.tract) focusPlace();
        else input.focus();
      });
      row.append(button);
      list.append(row);
    }
    const count = results.length;
    const status = element("p", count ? `${Math.min(8, count)} of ${count} matches. Choose one to open its census tract.` : "No match. Try a neighborhood, town, branch name or street.");
    status.setAttribute("role", "status");
    matches.append(list, status);
  });
}

// The nearest OSM place name, so planning points read "near Hawaiʻi Kai" rather than as a block group number.
function nearestPlace([lng, lat]) {
  let best, distance = Infinity;
  const scale = Math.cos(lat * Math.PI / 180);
  for (const {properties, geometry: {coordinates: [x, y]}} of data.places.features) {
    const d = ((x - lng) * scale) ** 2 + (y - lat) ** 2;
    if (d < distance) [best, distance] = [properties.name, d];
  }
  return best;
}

function selectTract(id, record = true, branch = "") {
  state.tract = tracts.has(String(id)) ? String(id) : "";
  state.branch = state.tract ? branch : "";
  $("tract").value = state.tract;
  if (mapReady) {
    mapView.focusTerritory("");
    mapView.selectTract(state.tract);
  }
  renderPlace();
  renderDrawer();
  if (record) recordView();
}

let placeOpener;

function focusPlace() {
  const phone = matchMedia("(max-width: 580px)").matches;
  $("place-heading").focus({preventScroll: phone});
  if (phone) $("map").scrollIntoView({block: "start"});
}

function closePlace() {
  selectTract("");
  const opener = placeOpener?.getClientRects().length ? placeOpener : $("place-search");
  opener.focus();
}

function closeAbout() {
  state.about = false;
  renderDrawer();
  $("about-map").focus();
}

function renderDrawer() {
  $("place-panel").hidden = !state.tract;
  $("about-panel").hidden = !state.about;
  $("drawer").hidden = !state.tract && !state.about;
  const frame = document.querySelector(".map-frame");
  const drawerWasOpen = frame.classList.contains("drawer-open");
  if (frame.classList.toggle("drawer-open", !$("drawer").hidden) !== drawerWasOpen && mapReady) {
    mapView.map.resize({layoutResize: true});
  }
  $("about-map").setAttribute("aria-expanded", String(state.about));
  $("about-map").textContent = state.about ? "Hide about" : "About this map";
  if (state.about) renderExplainer();
}

// Map settings live in the query string, so Back steps through them and links reproduce a view.
let defaults, camera, restoring = false, lastSearch, tourRestoredCamera;
function viewSettings() {
  return {
    view: state.view, gaps: state.gaps ? "1" : "", others: state.others ? "1" : "", deserts: state.deserts ? "1" : "",
    mode: state.mode, network: state.network, group: state.group, tract: state.tract,
    ...state.times, need: [...state.need].sort().join(","),
    table: $("map-table").hidden ? "" : "open", tablelayer: state.table, rank: $("rank-measure").value,
    camera: camera?.join(",") ?? "",
  };
}

function currentViewUrl() {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries(viewSettings())) {
    if (value === defaults[key]) url.searchParams.delete(key);
    else url.searchParams.set(key, value);
  }
  return url;
}

function recordView() {
  if (!defaults || restoring || tour?.active) return;
  const url = currentViewUrl();
  if (url.search !== location.search) history.pushState(null, "", url);
  lastSearch = url.search;
}

function mapCamera() {
  const map = mapView.map;
  const {lng, lat} = map.getCenter();
  return [lng, lat, map.getZoom()].map(n => Number(n.toFixed(6)));
}

function recordCamera(event) {
  if (restoring || event?.layoutResize) return;
  const next = mapCamera();
  // The map can emit a moveend when the Tour strip is removed and its canvas resizes.
  if (tourRestoredCamera?.every((value, index) => value === next[index])) return;
  tourRestoredCamera = undefined;
  camera = next;
  recordView();
}

function fitIsland(duration = 0) {
  mapView.map.fitBounds(summary.bounds, {padding: {top: 24, bottom: 30, left: 24, right: 56}, duration});
}

function restoreCamera(animate = false) {
  if (!mapReady) return;
  const map = mapView.map;
  const duration = animate ? 550 : 0;
  if (camera) map.easeTo({center: camera.slice(0, 2), zoom: camera[2], duration});
  else fitIsland(duration);
}

function restoreView(params, {animate = false, branch} = {}) {
  restoring = true;
  $("place-search").value = "";
  $("place-matches").replaceChildren();
  const read = key => params.get(key) ?? defaults[key];
  const allowed = (key, choices) => choices.includes(read(key)) ? read(key) : defaults[key];
  setView(allowed("view", Object.keys(views).filter(key => key !== "territory" || titles.territory)));
  for (const key of ["gaps", "others", "deserts"]) state[key] = read(key) === "1";
  $("gaps-only").checked = state.gaps;
  for (const key of Object.keys(overlays)) $(`show-${key}`).checked = state[key];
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
  state.need = new Set(read("need").split(",").filter(value => Object.hasOwn(summary.need_factors, value)));
  for (const value of Object.keys(summary.need_factors)) $(`factor-${value}`).checked = state.need.has(value);
  const coordinates = read("camera").split(",").map(Number);
  camera = coordinates.length === 3 && coordinates.every(Number.isFinite) && Math.abs(coordinates[0]) <= 180
    && Math.abs(coordinates[1]) < 85 && coordinates[2] >= 8 && coordinates[2] <= 16 ? coordinates : null;
  selectTract(read("tract"), false, branch);
  state.table = allowed("tablelayer", Object.keys(titles));
  $("table-layer").value = state.table;
  $("rank-measure").value = allowed("rank", ["count", "share"]);
  showTable(read("table") === "open");
  restoreCamera(animate);
  update();
  restoring = false;
}

function initializeMapHistory() {
  defaults = viewSettings();
  lastSearch = location.search;
  restoreView(new URLSearchParams(lastSearch));
  $("filters").addEventListener("change", recordView);
  window.addEventListener("popstate", () => {
    tour?.finish();
    if (location.search !== lastSearch) restoreView(new URLSearchParams(location.search));
    lastSearch = location.search;
  });
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    if (scenarioMarkers.picking) whatif?.cancelPicking();
    else if ($("toggle-filters").getClientRects().length && $("toggle-filters").getAttribute("aria-expanded") === "true") {
      $("toggle-filters").setAttribute("aria-expanded", "false");
      $("toggle-filters").focus();
    }
    else if (state.about && ($("about-panel").contains(document.activeElement) || !state.tract)) closeAbout();
    else if (state.tract) closePlace();
  });
  $("reset-map").addEventListener("click", () => {
    tour?.finish();
    whatif?.reset();
    $("toggle-filters").setAttribute("aria-expanded", "false");
    state.about = false;
    restoreView(new URLSearchParams());
    $("territory-branch").value = "";
    recordView();
  });
}

function initializeTour() {
  const [mccullyId, mccully] = [...data.offices].find(([, office]) =>
    office.category === "cpb_branch" && office.name === "McCully Branch") ?? [];
  tour = createTour({
    steps: [
      {params: "mode=drive&drive=10", caption: beyond => `Today: ${beyond} Oʻahu residents are beyond a 10-minute drive to a CPB branch.`},
      {params: "mode=bus&bus=30", caption: beyond => `By bus the gap is wider: ${beyond} residents are more than 30 minutes from a CPB branch.`},
      {params: "mode=bus&bus=30", section: "representation",
        caption: () => "Some groups are left out more than others. Compare the share within reach."},
      {params: "mode=walk&walk=15", demo: "mccully"},
      {params: "mode=drive&drive=10", demo: "ranked"},
    ],
    capture() {
      whatif?.beginPresentation();
      return {params: currentViewUrl().searchParams, branch: state.branch, about: state.about,
        ratioOrder: state.ratioOrder, allGroups: state.allGroups, scroll: window.scrollY,
        search: $("place-search").value, filters: $("toggle-filters").getAttribute("aria-expanded"),
        territory: $("territory-branch").value, opener: placeOpener};
    },
    async apply({params, caption, section, demo}, isCurrent) {
      whatif?.clearPresentationStop();
      state.about = false;
      state.allGroups = false;
      state.ratioOrder = "ascending";
      $("toggle-filters").setAttribute("aria-expanded", "false");
      const settings = new URLSearchParams(params);
      settings.set("network", "cpb");
      settings.set("group", "all_residents");
      if (demo === "mccully" && mccully) settings.set("tract", mccully.tract);
      restoreView(settings, {animate: !demo, branch: demo === "mccully" ? mccullyId : undefined});
      if (section === "representation") $(section).scrollIntoView({block: "start"});
      else window.scrollTo(0, 0);
      if (!demo) return caption($("claim-number").textContent);
      if (demo === "mccully") {
        if (!mccully || !whatif) throw new Error("McCully’s scenario is unavailable.");
        const [scenario, deposits] = await Promise.all([
          whatif.openModeledScenario("remove", `remove-${mccullyId}`, {focus: false}), getDeposits(),
        ]);
        if (!isCurrent()) return "";
        const walk = [...scenario?.result.querySelectorAll("tbody tr") ?? []]
          .find(row => row.cells[0].textContent.startsWith("Walk"))?.cells[1].textContent.split(" ± ")[0];
        if (!walk) throw new Error("McCully’s walking estimate is unavailable.");
        const lead = deposits?.data.branches[mccullyId]?.band === "about" ? "McCully holds about what its location predicts. " : "";
        return `${lead}Closing it would cost ${walk} residents walking access and almost no one driving access.`;
      }
      const ranked = await whatif?.openRankings();
      if (!isCurrent()) return "";
      if (!ranked?.rows.length) throw new Error("The ranked sites are unavailable.");
      const scenario = await whatif.openModeledScenario("add", ranked.rows[0].site_id, {focus: false, ranked: true});
      if (!isCurrent()) return "";
      const gain = $("best-sites-rows").querySelector(".site-gain")?.textContent.match(/^\+([\d,]+)/)?.[1];
      if (!scenario || !gain) throw new Error("The first ranked scenario is unavailable.");
      return `A branch on the Waiʻanae coast would bring ${gain} more residents within a 10-minute drive, more than any other site we modeled.`;
    },
    restore(saved) {
      whatif?.clearPresentationStop();
      state.about = saved.about;
      state.allGroups = saved.allGroups;
      state.ratioOrder = saved.ratioOrder;
      placeOpener = saved.opener;
      $("toggle-filters").setAttribute("aria-expanded", saved.filters);
      $("territory-branch").value = saved.territory;
      restoreView(saved.params, {branch: saved.branch});
      restoring = true;
      whatif?.endPresentation();
      restoreCamera();
      if (mapReady) tourRestoredCamera = mapCamera();
      restoring = false;
      $("place-search").value = saved.search;
      if (saved.search) $("place-search").dispatchEvent(new Event("input"));
      window.scrollTo(0, saved.scroll);
    },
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
  const tract = tracts.get(state.tract);
  if (!tract) return;
  node.append(element("h3", tract.name));
  const landmark = data.places.features.find(({geometry}) => tractAt(geometry.coordinates) === tract.geoid);
  if (landmark) node.append(element("p", `Includes ${landmark.properties.name}`, "muted"));
  const office = data.offices.get(state.branch);
  if (office) {
    node.append(element("p", `${office.name} is in this tract.`));
    if (office.category === "cpb_branch") appendBranchProfile(node, state.branch);
  }
  const coverage = element("div");
  coverage.id = "place-coverage";
  coverage.setAttribute("aria-live", "polite");
  node.append(coverage);
  renderPlaceCoverage();
  if (tract.banking_desert) {
    node.append(element("p", "Banking desert", "tag"));
    node.append(element("p", "This classification uses straight-line distance. The standard limits are 2 miles for urban, 5 for suburban, and 10 for rural tracts.", "muted"));
  }
  node.append(element("p", "± is the survey margin of error at 90% confidence.", "muted"));
  addPairs(node, [
    ["Population", estimate(tract.population, number)], ["Community type", censusTerm(tract.community_type)],
    ["Income level", censusTerm(tract.lmi_status)], ["Rely on tellers (by income)", estimate(tract.teller_reliance.income)],
    ["Rely on tellers (by age)", estimate(tract.teller_reliance.age)],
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

let placeCoverageRequest = 0;
async function renderPlaceCoverage() {
  const output = $("place-coverage");
  if (!output) return;
  const request = ++placeCoverageRequest;
  const {mode, network, group, tract} = state;
  const minute = time();
  const route = `${mode}_${network}_minutes`;
  const context = element("p", `${summary.mode_labels[mode]} · ${minute} min · ${summary.network_labels[network]} · ${titleForGroup(group)}`, "muted");
  output.replaceChildren(context, element("p", "Loading tract coverage…"));
  try {
    const [coverage] = await Promise.all([getTractCoverage(), group !== "all_residents" && getPopulationGroups()]);
    if (request !== placeCoverageRequest || !output.isConnected) return;
    const {within, beyond, unknown} = tractAccess(coverage[group], tract, route, minute, unknownByTract(route, group));
    output.replaceChildren(context);
    addPairs(output, [["Within reach", number(within)], ["Beyond reach", number(beyond)], ["Route unknown", number(unknown)]]);
  } catch (error) {
    if (request === placeCoverageRequest && output.isConnected) {
      output.replaceChildren(context, element("p", `Tract coverage could not load. ${error.message}`));
    }
  }
}

function explainerList(content) {
  const out = element("dl");
  fillExplainer(out, content);
  return out;
}

function renderExplainer() {
  const sections = [[views[state.view].label, explanations[state.view === "reach" ? (state.gaps ? "gaps" : "people") : state.view]]];
  if (state.deserts) sections.push(["Banking deserts", explanations.deserts]);
  sections.push(["Branches and offices", explanations.institutions], ["Place names and roads", explanations.places]);
  $("explanation").replaceChildren(...sections.filter(([, content]) => content).flatMap(([title, content]) =>
    [element("h3", title), explainerList(content)]));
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
  const row = (title, cells, note) => {
    const line = element("div", "", "legend-row");
    line.append(element("strong", title), ...cells);
    if (note) line.append(element("span", note, "legend-note"));
    list.append(line);
  };
  $("branch-map-key").replaceChildren(legendItem("CPB branch", institutions.cpb_branch));
  const marks = [legendItem("CPB branch", institutions.cpb_branch), legendItem("CPB ATM (zoom in)", institutions.cpb_atm)];
  if (showOthers()) marks.push(legendItem("Other bank", institutions.bank), legendItem("Credit union", institutions.credit_union));
  if (state.deserts) marks.push(legendItem("Banking desert tract", desertStyle));
  row("On the map", marks);
  const trip = `${summary.mode_labels[state.mode].toLowerCase()} · ${time()} min`;
  const unit = unitFor(state.group);
  const compact = $("map-key-items");
  $("map-reach-key").hidden = false;
  if (state.view === "reach" && state.gaps) {
    const labels = HEX_BREAKS.map((limit, i) => HEX_BREAKS[i + 1] ? `${number(limit)}–${number(HEX_BREAKS[i + 1] - 1)}` : `${number(limit)}+`);
    const entries = labels.map((label, i) => legendItem(label, {color: hexColors[i], shape: "hex"}));
    compact.replaceChildren(element("strong", "Beyond reach"), ...entries.map(item => item.cloneNode(true)));
    row(`${titleForGroup(state.group)} beyond reach (${trip})`, entries,
      `Each hexagon is about 0.6 mile across and counts ${unit} who can't reach ${state.network === "cpb" ? "a CPB branch" : "any branch"}. Blank means no one, or everyone is within reach.`);
  } else if (state.view === "reach") {
    const keys = state.network === "cpb" ? Object.keys(reachStyles) : ["reached", "outside", "unknown"];
    const short = {reached: state.network === "cpb" ? "CPB" : "Reached", alternate: "Other only", outside: "No branch", unknown: "Unknown"};
    const label = key => state.network === "cpb" ? reachStyles[key].label : anyReachLabels[key];
    compact.replaceChildren(...keys.map(key => {
      const item = legendItem(short[key], reachStyles[key]);
      item.title = label(key);
      return item;
    }));
    row(`Can people reach a branch? (${trip})`, [
      ...keys.map(key => legendItem(key === "unknown" ? `${label(key)} · starting point not linked to the road network` : label(key), reachStyles[key])),
      legendItem("Paler: fewer people in the selected group", {color: reachStyles.reached.color, shape: "fade"}),
    ], "Blank land has no modeled population for the selected group based on the 2020 Census distribution.");
  } else if (state.view === "need") {
    const levels = Math.min(state.need.size, 3);
    const entries = [
      ...needColors.slice(0, levels + 1).map((color, i) => legendItem(i === 3 ? "3 or more" : String(i), {color})),
      legendItem("Some unknown", {color: needUnknownColor}),
    ];
    compact.replaceChildren(element("strong", "Need factors"), ...entries.map(item => item.cloneNode(true)));
    row("Need factors flagged in the tract", entries, "Painted only where people live; paler where fewer live.");
  } else if (state.view === "territory") {
    compact.replaceChildren(legendItem("Branch area", {color: territoryStyle.fill}),
      legendItem("Beyond limit or unknown", {color: territoryStyle.beyond}));
    row(`Nearest CPB branch (${trip})`, [
      legendItem("Area served by one branch", {color: territoryStyle.fill}),
      legendItem("Beyond the time limit or route unknown", {color: territoryStyle.beyond}),
    ], "White lines separate neighboring branches. Point at an area to see its branch.");
  }
  if (scenarioMarkers.sites.length) {
    const {action, picking, sites} = scenarioMarkers;
    const entries = action === "remove" ? [legendItem(picking ? "Selectable branch closure" : "Selected closure", scenarioStyles.remove)]
      : picking ? [legendItem("Existing financial-service site", scenarioStyles.existing_site),
        legendItem("Exploratory point", scenarioStyles.exploratory)]
      : [legendItem(scenarioMarkers.pin ? "Modeled site used for the pin" : "Selected site", scenarioStyles[sites[0].type])];
    row("Scenario sites", entries);
  }
}

function renderMapClaim(rows) {
  const travel = {drive: "drive", walk: "walk", bus: "bus or walk trip"}[state.mode];
  if (state.view === "need") {
    let high = 0, unknown = 0;
    for (const tract of tracts.values()) {
      const score = needScore(tract.need_flags, state.need);
      if (score.unknown) unknown++;
      else if (needClass(score.flagged) === 3) high++;
    }
    $("claim-number").textContent = state.need.size >= 3 ? number(high) : "";
    $("claim-text").textContent = state.need.size >= 3
      ? "census tracts flag three or more of the selected need factors."
      : "Select at least three need factors to see the highest need category.";
    $("claim-detail").textContent = `${number(unknown)} tracts have an unknown value for at least one selected factor and are shown separately.`;
    return;
  }
  if (state.view === "territory") {
    $("claim-number").textContent = "";
    $("claim-text").textContent = `See which CPB branch is nearest within a ${time()}-minute ${travel}.`;
    $("claim-detail").textContent = "Gray areas are beyond the time limit or have unknown routes.";
    return;
  }
  const label = titleForGroup(state.group);
  const group = selectedGroupReach(rows, state.group, label);
  const row = rows.get(state.group);
  const counts = [row?.group_total, row?.group_reached, row?.group_unknown_routing];
  const branch = state.network === "cpb" ? "a CPB branch" : "any bank or credit union branch";
  if (counts.every(Number.isFinite) && (!row.display_status || row.display_status === "show")) {
    const outside = Math.max(0, row.group_total - row.group_reached - row.group_unknown_routing);
    const population = state.group === "all_residents" ? "Oʻahu residents" : `${unitFor(state.group)} in the “${label}” group`;
    $("claim-number").textContent = number(outside);
    $("claim-text").textContent = `${population} are beyond a ${time()}-minute ${travel} to ${branch}.`;
    let detail = `${pct(group.share)} within reach. Excludes ${number(row.group_unknown_routing)} with unknown routes.`;
    // With every bank counted, keep the CPB-only figure in view so the two can be compared without switching back.
    const cpb = state.network === "any" ? getCurves(state.mode, "cpb", time()).get(state.group) : null;
    if (cpb && [cpb.group_total, cpb.group_reached, cpb.group_unknown_routing].every(Number.isFinite)
      && (!cpb.display_status || cpb.display_status === "show")) {
      detail += ` Counting CPB branches only: ${number(Math.max(0, cpb.group_total - cpb.group_reached - cpb.group_unknown_routing))} beyond reach.`;
    }
    $("claim-detail").textContent = detail;
  } else {
    $("claim-number").textContent = "";
    $("claim-text").textContent = `${label} beyond a ${time()}-minute ${travel} to ${branch}: ${statusText[row?.display_status] ?? statusText.unavailable}.`;
    $("claim-detail").textContent = "";
  }
}

// A diverging bar per group from the equal-reach line, as in the deck's job-type chart (slide 13).
function representationScale(groups) {
  const bounds = groups.filter(row => row.display_status === "show" && Number.isFinite(row.representation_ratio))
    .flatMap(row => [row.representation_ratio, row.ratio_low_90, row.ratio_high_90]).filter(Number.isFinite);
  const reach = Math.max(.3, ...bounds.map(value => Math.abs(value - 1) + .1));
  const step = reach <= .4 ? .2 : reach <= 1 ? .25 : .5;
  const half = Math.ceil(reach / step - 1e-9) * step;
  const ticks = [];
  for (let value = -half; value <= half + 1e-9; value += step) ticks.push(Math.round(value * 100) / 100);
  return {position: ratio => `${50 + 50 * (ratio - 1) / half}%`, ticks};
}

function reachLabel(change) {
  return change === 0 ? "Equal reach" : `${Math.round(Math.abs(change) * 100)}% ${change < 0 ? "less" : "more"}`;
}

function renderRepresentation(rows) {
  const headline = new Set(summary.dot_groups);
  const all = orderedRepresentation(rows, state.ratioOrder, titleForGroup);
  const groups = state.allGroups ? all : all.filter(row => headline.has(row.group));
  const {position, ticks} = representationScale(groups);
  $("ratio-heading").setAttribute("aria-sort", state.ratioOrder);
  $("ratio-sort").textContent = state.ratioOrder === "ascending" ? "Sort highest first" : "Sort lowest first";
  $("ratio-all").textContent = state.allGroups ? "Show the main groups only" : `Show all ${all.length} groups`;
  $("ratio-all").setAttribute("aria-pressed", String(state.allGroups));
  $("interval-heading").textContent = `${summary.moe_confidence}% interval`;
  $("representation-context").textContent = `${summary.mode_labels[state.mode]} · ${time()} min · ${summary.network_labels[state.network]}`;
  const body = $("ratio-rows");
  const table = body.parentElement;
  table.parentElement.classList.toggle("fit-groups", groups.length <= 9);
  const axis = element("div", "", "plot plot-scale");
  axis.setAttribute("aria-hidden", "true");
  for (const value of ticks) {
    const tick = element("span", reachLabel(value), value === 0 ? "tick parity-tick" : "tick");
    tick.style.left = position(1 + value);
    axis.append(tick);
  }
  table.tHead.rows[0].cells[1].replaceChildren(element("span", "Reach compared with Oʻahu overall", "sr-only"), axis);
  body.replaceChildren(...groups.map(row => {
    const visible = row.display_status === "show" && Number.isFinite(row.representation_ratio);
    const hasInterval = visible && row.ratio_low_90 != null && row.ratio_high_90 != null;
    const equal = hasInterval && row.ratio_low_90 <= 1 && row.ratio_high_90 >= 1;
    const tone = !visible ? "" : equal ? "equal" : row.representation_ratio < 1 ? "less" : "more";
    const tr = element("tr", "", visible ? tone : "unavailable");
    const name = element("th", titleForGroup(row.group));
    name.scope = "row";
    if (visible) {
      const reference = summary.groups[row.group]?.unit === "households" ? "Oʻahu households overall" : "Oʻahu residents overall";
      let reading;
      if (!hasInterval) {
        reading = "An uncertainty interval is unavailable.";
      } else if (!equal) {
        const direction = row.representation_ratio < 1 ? "lower" : "higher";
        reading = `Estimated reach is about ${pct(Math.abs(1 - row.representation_ratio))} ${direction} than for ${reference}.`;
      } else {
        reading = `The ${summary.moe_confidence}% interval includes equal reach with ${reference}.`;
      }
      name.append(element("p", reading, "sr-only"));
    } else {
      name.append(element("p", statusText[row.display_status] ?? statusText.unavailable, "muted"));
    }
    if (row.lmi_unknown_as_lmi_ratio != null && visible) {
      name.append(element("p", `All unknown income tracts treated as low or moderate income: ${decimal.format(row.lmi_unknown_as_lmi_ratio)}. ${number(row.lmi_unknown_population)} residents in unknown tracts.`, "muted"));
    }
    const chart = element("div", "", "plot");
    chart.setAttribute("aria-hidden", "true");
    const parity = element("i", "", "parity");
    parity.style.left = position(summary.ratio_reference);
    chart.append(parity);
    if (visible) {
      const ratio = row.representation_ratio;
      const bar = element("i", "", "bar");
      bar.style.left = position(Math.min(ratio, 1));
      bar.style.width = `calc(${position(Math.max(ratio, 1))} - ${position(Math.min(ratio, 1))})`;
      chart.append(bar);
      if (hasInterval) {
        const interval = element("i", "", "interval");
        interval.style.left = position(row.ratio_low_90);
        interval.style.width = `calc(${position(row.ratio_high_90)} - ${position(row.ratio_low_90)})`;
        chart.append(interval);
      }
      const label = element("span", equal ? "about equal" : reachLabel(ratio - 1), "value");
      if (ratio < 1) label.style.right = `calc(100% - ${position(Math.min(ratio, row.ratio_low_90 ?? ratio))})`;
      else label.style.left = position(Math.max(ratio, row.ratio_high_90 ?? ratio));
      chart.append(label);
    }
    const chartCell = element("td", "", "chart");
    chartCell.append(chart);
    tr.append(name, chartCell,
      element("td", visible ? decimal.format(row.representation_ratio) : "—", "ratio"),
      element("td", hasInterval ? `${decimal.format(row.ratio_low_90)}–${decimal.format(row.ratio_high_90)}` : "—", "interval"));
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

const tractTableSort = new Map();
let tractPlaceNames;

function makeTractPlaceNames() {
  const names = new Map();
  for (const {properties, geometry} of data.places.features) {
    const tract = tractAt(geometry.coordinates);
    if (tract && !names.has(tract)) names.set(tract, properties.name);
  }
  const degreesPerKm = 1 / 111.32;
  const maxDistance = 3 * degreesPerKm;
  for (const {id, geometry} of data.tracts.features) {
    if (names.has(id)) continue;
    const rings = geometry.type === "Polygon" ? geometry.coordinates : geometry.coordinates.flat();
    let west = Infinity, south = Infinity, east = -Infinity, north = -Infinity;
    for (const ring of rings) {
      for (const [x, y] of ring) {
        west = Math.min(west, x);
        east = Math.max(east, x);
        south = Math.min(south, y);
        north = Math.max(north, y);
      }
    }
    let closest, best = maxDistance ** 2;
    for (const {properties, geometry} of data.places.features) {
      const [x, y] = geometry.coordinates;
      const scale = Math.cos(y * Math.PI / 180);
      const dx = Math.max(west - x, x - east, 0) * scale;
      const dy = Math.max(south - y, y - north, 0);
      if (dx * dx + dy * dy > best) continue;
      for (const ring of rings) {
        for (let i = 1; i < ring.length; i++) {
          const [ax, ay] = ring[i - 1], [bx, by] = ring[i];
          const distance = segmentDistanceSquared([0, 0], [(ax - x) * scale, ay - y], [(bx - x) * scale, by - y]);
          if (distance <= best) [closest, best] = [properties.name, distance];
        }
      }
    }
    if (closest) names.set(id, `near ${closest}`);
  }
  return names;
}

function tractPlace(id) {
  tractPlaceNames ??= makeTractPlaceNames();
  return tractPlaceNames.get(id) ?? "—";
}

function csvDownload(filename, header, rows) {
  const content = [header, ...rows].map(row =>
    row.map(value => '"' + String(value).replaceAll('"', '""') + '"').join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\uFEFF", content], {type: "text/csv;charset=utf-8"}));
  const link = element("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function csvName(title, mode, minute, network, group) {
  const slug = value => value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "");
  return `oahu-${slug(title)}-${mode}-${minute}min-${slug(summary.network_labels[network])}-${slug(titleForGroup(group))}.csv`;
}

let unknownCache;
function unknownByTract(route, group) {
  if (unknownCache?.route === route && unknownCache.group === group) return unknownCache.counts;
  const {counts} = groupCounts(group);
  const unknown = new Map();
  const mask = 1 << data.blocks.routes.indexOf(route);
  Object.entries(data.blocks.rows).forEach(([block, [, , flags]], i) => {
    if (flags & mask) {
      const tract = block.slice(0, 11);
      unknown.set(tract, (unknown.get(tract) ?? 0) + counts[i]);
    }
  });
  unknownCache = {route, group, counts: unknown};
  return unknown;
}

export function tractAccess(coverage, tract, route, minute, unknownCounts) {
  const total = coverage.totals[tract] ?? 0;
  const within = tractReached(coverage.routes[route][tract], minute);
  const unknown = unknownCounts.get(tract) ?? 0;
  return {total, within, beyond: Math.max(0, total - within - unknown), unknown};
}

function renderRanking(route, minute) {
  const group = selectedCoverage[state.group] ? state.group : "all_residents";
  const coverage = selectedCoverage[group];
  const unknown = unknownByTract(route, group);
  const ranked = [];
  for (const tract of tracts.values()) {
    const {total, beyond, unknown: unclassified} = tractAccess(coverage, tract.geoid, route, minute, unknown);
    if (!(total > 0)) continue;
    ranked.push({tract, count: beyond, share: beyond / total, unclassified});
  }
  const measure = $("rank-measure").value;
  ranked.sort((a, b) => b[measure] - a[measure] || a.tract.geoid.localeCompare(b.tract.geoid));
  const label = titleForGroup(group);
  const context = [summary.mode_labels[state.mode], `${minute} min`, summary.network_labels[state.network], label, `ACS ${summary.sources.acs.vintage}`];
  $("rank-context").textContent = context.join(" · ") + ". People with unknown routes are counted separately. Places outside a tract are marked “near”.";
  const everyone = group === "all_residents";
  $("rank-title").textContent = everyone ? "Top 10 census tracts outside branch reach" : `Top 10 census tracts outside branch reach: ${label}`;
  const header = ["Rank", "Census tract", "Place in the tract", everyone ? "Residents beyond reach" : "Beyond reach in this group",
    everyone ? "Share of all residents" : "Share of the group in the tract", "Unknown routes"];
  const rows = ranked.slice(0, 10).map(({tract, count, share, unclassified}, i) =>
    [i + 1, tract.name, tractPlace(tract.geoid), Math.round(count), pct(share), Math.round(unclassified)]);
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
  download.onclick = () => csvDownload(csvName("Top 10", state.mode, minute, state.network, group),
    [...header, "Mode", "Minutes", "Network", "Group", "Population source", "Rank measure"],
    rows.map(row => [...row, context[0], minute, ...context.slice(2), $("rank-measure").selectedOptions[0].text]));
}

async function renderMapTable() {
  if ($("map-table").hidden) return;
  const version = ++tableVersion;
  const out = $("map-table-content");
  const layer = state.table;
  const group = state.group;
  const mode = state.mode;
  const network = state.network;
  const minute = time();
  const route = `${mode}_${network}_minutes`;
  $("tract-download").disabled = true;
  $("rank-download").disabled = true;
  $("rank-download").hidden = layer !== "people";
  $("rank-panel").hidden = layer !== "people";
  if (layer === "people") {
    try {
      const [coverage] = await Promise.all([
        selectedCoverage ?? getTractCoverage(),
        group !== "all_residents" && getPopulationGroups(),
      ]);
      selectedCoverage = coverage;
    } catch (error) {
      if (tableVersion !== version) return;
      $("rank-download").disabled = true;
      $("rank-results").textContent = `Ranked estimates unavailable. ${error.message}`;
      out.textContent = error.message;
      return;
    }
    if (tableVersion !== version || $("map-table").hidden) return;
    renderRanking(route, minute);
    // Give the ranked rows a paint before building the full tract table.
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (tableVersion !== version || $("map-table").hidden) return;
  }
  const tbl = element("table");
  tbl.append(element("caption", `${titles[layer]} by census tract`, "sr-only"));
  const columns = {
    people: [`${titleForGroup(group)} reached`, "Estimate in tract", "Beyond reach", "Route unknown"],
    need: ["Flagged factors", "Factors with unknown status"], deserts: ["Banking desert", "Community type"],
    reach: ["Reachable blocks", "Nearest branch time"], institutions: ["Branches and offices"],
    territory: ["Nearest CPB branches across populated blocks"],
    options: ["No branch", "One branch", "Two branches", "Three or more", "Unknown routes"],
  };
  const branchRows = districtBranchTable(layer, mode, network, minute);
  const names = ["Census tract", "Place in or near the tract", ...columns[layer]];
  const sort = tractTableSort.get(layer) ?? {};
  tractTableSort.set(layer, sort);
  const header = tbl.createTHead().insertRow();
  for (const [column, name] of names.entries()) {
    const cell = element("th");
    cell.scope = "col";
    const control = element("button", name, "secondary");
    control.type = "button";
    control.addEventListener("click", () => {
      sort.descending = sort.column === column && !sort.descending;
      sort.column = column;
      renderRows();
    });
    cell.append(control);
    header.append(cell);
  }
  const body = tbl.createTBody();
  const rows = [];
  const unknown = layer === "people" ? unknownByTract(route, group) : null;
  for (const tract of tracts.values()) {
    let values;
    if (layer === "people") {
      const {within, total, beyond, unknown: unclassified} = tractAccess(selectedCoverage[group], tract.geoid, route, minute, unknown);
      values = [within, total, beyond, unclassified];
    } else if (layer === "need") {
      const counts = needScore(tract.need_flags, state.need);
      values = [counts.flagged, counts.unknown];
    } else if (layer === "reach") {
      values = [summary.reach_by_tract[mode][reachMinute(summary.reach_minutes, minute)]?.[tract.geoid] ?? 0,
        tractTime(tract, `${mode}_cpb_minutes`)];
    } else if (layer === "deserts") {
      values = [tract.banking_desert == null ? "Unknown" : tract.banking_desert ? "Yes" : "No",
        censusTerm(tract.community_type)];
    } else if (layer === "territory") {
      values = [Array.from(branchRows.get(tract.geoid) ?? []).sort().join(", ") || "Unavailable"];
    } else if (layer === "options") {
      values = branchRows.get(tract.geoid) ?? [0, 0, 0, 0, 0];
    } else {
      const categories = showOthers() ? ["cpb_branch", "bank", "credit_union"] : ["cpb_branch"];
      const matches = data.institutions.features.filter(feature =>
        feature.properties.tract === tract.geoid && categories.includes(feature.properties.category));
      values = [matches.map(({properties}) => properties.name).join(", ") || "None"];
    }
    rows.push({tract, values: [tract.name, tractPlace(tract.geoid), ...values]});
  }
  const download = $("tract-download");
  const search = $("tract-table-search");
  function renderRows() {
    const sorted = sort.column == null ? rows : rows.toSorted((a, b) => {
      const x = a.values[sort.column], y = b.values[sort.column];
      const missing = value => ["Unknown", "Unavailable", "—"].includes(value);
      if (missing(x) || missing(y)) return Number(missing(x)) - Number(missing(y));
      const order = typeof x === "number" ? x - y : x.localeCompare(y, "en", {numeric: true});
      return sort.descending ? -order : order;
    });
    for (const [column, cell] of [...header.cells].entries()) {
      if (column === sort.column) cell.setAttribute("aria-sort", sort.descending ? "descending" : "ascending");
      else cell.removeAttribute("aria-sort");
    }
    const query = fold(search.value);
    const filtered = query ? sorted.filter(({values}) => fold(`${values[0]} ${values[1]}`).includes(query)) : sorted;
    body.replaceChildren(...filtered.map(({tract, values}) => {
      const row = element("tr");
      const address = element("th");
      address.scope = "row";
      const control = element("button", tract.name, "secondary");
      control.type = "button";
      control.addEventListener("click", () => {
        showTable(false);
        selectTract(tract.geoid);
        placeOpener = $("map-table-button");
        focusPlace();
      });
      address.append(control);
      row.append(address, ...values.slice(1).map(value => element("td", typeof value === "number" ? number(value) : value)));
      return row;
    }));
    if (!filtered.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = names.length;
      cell.textContent = "No tracts match your search.";
    }
    download.onclick = () => csvDownload(csvName(titles[layer], mode, minute, network, group),
      [...names, "Mode", "Minutes", "Network", "Group"],
      sorted.map(({values}) => [...values.map(value => typeof value === "number" ? Math.round(value) : value),
        summary.mode_labels[mode], minute, summary.network_labels[network], titleForGroup(group)]));
  }
  search.oninput = renderRows;
  renderRows();
  download.disabled = false;
  out.replaceChildren(tbl);
}

function showMapError(message) {
  renderingError = message;
  $("map-message").hidden = false;
  $("map-message").textContent = `Map unavailable. The tract selector and tables are available. ${message}`;
}

let mapFrame, lastView, lastReach, lastHexes, lastNeed, lastDensity, lastOverlays, lastTerritory, lastMarkers;
let statusCache = {key: "", statuses: null};
let firstDrawStarted = false;

function blockStatuses() {
  const key = [state.mode, state.network, time()].join("/");
  if (statusCache.key !== key) {
    const rows = data.blocks.rows;
    statusCache = {key, statuses: blockIds.map(id => dotStatus(rows[id], data.blocks.routes, state.mode, state.network, time()))};
  }
  return statusCache.statuses;
}

function hexFeatures(statuses, counts) {
  const unit = unitFor(state.group);
  blockHexes ??= blockCentroids.map(point => hexKey(point));
  return Array.from(gapsByHex(statuses, counts, blockHexes), ([key, count], i) => ({
    type: "Feature", id: i, geometry: hexPolygon(key),
    properties: {count: Math.round(count), class: hexClass(count),
      name: `About ${number(Math.max(1, Math.round(count)))} ${unit} beyond reach`},
  }));
}

function renderMap() {
  if (!mapReady || renderingError) return;
  cancelAnimationFrame(mapFrame);
  mapFrame = requestAnimationFrame(() => {
    const message = $("map-message");
    if (state.group !== "all_residents" && !data.groups) {
      message.textContent = "Loading the selected population on the map…";
      message.hidden = false;
      getPopulationGroups().then(renderMap).catch(error => {
        if (state.group !== "all_residents" && !renderingError) {
          message.textContent = `The selected population could not load on the map. ${error.message}`;
        }
      });
      return;
    }
    message.hidden = true;
    const viewKey = `${state.view}/${state.gaps}`;
    if (viewKey !== lastView) {
      mapView.setView(state.view, state.gaps);
      lastView = viewKey;
    }
    const {counts, densities} = groupCounts(state.group);
    if (state.view === "reach") {
      const statuses = blockStatuses();
      if (state.gaps) {
        const key = `${statusCache.key}/${state.group}`;
        if (key !== lastHexes) {
          mapView.showHexes(hexFeatures(statuses, counts));
          lastHexes = key;
        }
      } else {
        const key = `${statusCache.key}/${state.group}`;
        if (key !== lastReach) {
          mapView.showReach(statuses, densities);
          lastReach = key;
          lastDensity = state.group;
        }
      }
    }
    if (state.view === "need") {
      const key = [...state.need].sort().join("/");
      if (key !== lastNeed) {
        const scores = new Map(Array.from(tracts.values(), tract => {
          const score = needScore(tract.need_flags, state.need);
          return [tract.geoid, {level: needClass(score.flagged), unknown: score.unknown > 0}];
        }));
        mapView.showNeed(blockTracts, scores);
        lastNeed = key;
      }
      if (lastDensity !== state.group) {
        mapView.showDensity(densities);
        lastDensity = state.group;
        lastReach = undefined;
      }
    }
    const overlayKey = `${showOthers()}/${state.deserts}`;
    if (overlayKey !== lastOverlays) {
      mapView.showOverlays({others: showOthers(), deserts: state.deserts});
      lastOverlays = overlayKey;
    }
    if (lastMarkers !== scenarioMarkers) {
      const {sites, action, selected, pins} = scenarioMarkers;
      mapView.showScenarioSites(sites, action, selected, nearestPlace);
      renderScenarioPins(mapView.map, scenarioPins, pins, (id, coordinates) => whatif?.movePin(id, coordinates));
      lastMarkers = scenarioMarkers;
    }
    const territoryKey = `${state.mode}/${time()}`;
    if (state.view === "territory" && lastTerritory !== territoryKey) {
      data.labeledTerritory ??= withBranchLabels(data.territory, data.institutions);
      mapView.showTerritory(data.labeledTerritory, state.mode, time());
      const select = $("territory-branch");
      if (document.activeElement === select) mapView.focusTerritory(select.value);
      lastTerritory = territoryKey;
    }
    if (!firstDrawStarted) {
      firstDrawStarted = true;
      mapView.map.once("idle", () => {
        performance.mark("access-map-drawn");
        document.body.dataset.mapDrawn = "true";
      });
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
  $("gaps-control").hidden = state.view !== "reach";
  $("need-control").hidden = state.view !== "need";
  // Need reads the selected group's density and the shared institution overlays, but no travel times.
  $("travel-controls").hidden = state.view === "need";
  $("territory-control").hidden = state.view !== "territory";
  const others = $("show-others");
  others.checked = showOthers();
  others.disabled = state.network === "any";
  $("others-note").hidden = !others.disabled;
  const trip = `${summary.mode_labels[state.mode]} · ${time()} min`;
  const group = titleForGroup(state.group);
  const settings = {
    reach: `${trip} · ${summary.network_labels[state.network]} · ${group}`,
    need: group,
    territory: `${trip} · Central Pacific Bank`,
  }[state.view];
  $("map-view-context").textContent = `${views[state.view].label}${state.view === "reach" && state.gaps ? " Gaps only" : ""}`;
  const extras = [showOthers() && "other banks and credit unions", state.deserts && "banking deserts"].filter(Boolean);
  $("visible-layers").textContent = `Oʻahu · ${settings} · ACS ${summary.sources.acs.vintage}${extras.length ? ` · Also: ${extras.join(", ")}` : ""}`;
  $("map-footnote").textContent = `Shading shows where people lived in the 2020 Census, so neighborhoods built since may look empty. Counts are American Community Survey ${summary.sources.acs.vintage} estimates for census tracts, spread across blocks by 2020 population. Travel times start from one point per block.`;
  $("copy-status").textContent = "";
  $("map-url").hidden = true;
  const rows = getCurves(state.mode, state.network, time());
  renderMapClaim(rows);
  if (state.tract) renderPlaceCoverage();
  updateLegend();
  renderRepresentation(rows);
  if (state.about) renderExplainer();
  whatif?.update();
  renderMap();
  renderMapTable();
}

function renderSources() {
  for (const link of document.querySelectorAll('a[href="#sources"]')) {
    link.addEventListener("click", () => { $("sources").open = true; });
  }
  if (location.hash === "#sources") $("sources").open = true;
  getDeposits().then(deposits => {
    if (!deposits) return;
    const validation = [...$("sources").children].find(node => node.textContent.startsWith("Travel times were checked"));
    validation?.after(element("p", deposits.content.sources_line));
  });
  for (const {label, vintage, url} of Object.values(summary.sources)) {
    const row = element("li");
    const link = element("a", label);
    link.href = url;
    row.append(link, document.createTextNode(` · ${vintage}`));
    $("source-list").append(row);
  }
  const osm = element("li");
  const link = element("a", "OpenStreetMap place names and major roads");
  link.href = "https://www.openstreetmap.org/copyright";
  osm.append(link, document.createTextNode(" · place names December 2026 · © OpenStreetMap contributors, ODbL"));
  $("source-list").append(osm);
  const gate = summary.gate_sensitivity.filter(row => row.network === "cpb" && row.mode === "drive");
  $("sensitivity-note").textContent = `Military gate delay: residents of a military installation must drive out through a gate. Share within the drive standard of a Central Pacific Bank branch, by minutes added at the gate: ${gate.map(row =>
    `${row.gate_delay_minutes} min = ${pct(row.coverage)}${row.primary ? " (primary)" : ""}`).join(", ")}.`;
}

function prepareBlocks(territory) {
  blockIds = Object.keys(data.blocks.rows);
  blockTracts = blockIds.map(id => id.slice(0, 11));
  const shapes = territory.features.filter(({properties}) => properties.kind === "block");
  if (shapes.length !== blockIds.length) throw new Error("Block shapes do not match the block table.");
  const geometry = shapes.map(feature => blockGeometry(feature.geometry));
  blockAreas = geometry.map(item => item.areaKm2);
  blockCentroids = geometry.map(item => item.centroid);
  data.blockShapes = {type: "FeatureCollection", features: shapes.map((feature, id) =>
    ({type: "Feature", id, geometry: feature.geometry, properties: {}}))};
}

async function start() {
  const [summaryData, blockData, tractData, deserts, bankData, content, territory, places, roads] = await Promise.all([
    load("./data/summary.json"), load("./data/blocks.json"), load("./data/tracts.geojson"),
    load("./data/deserts.geojson"), load("./data/institutions.geojson"), load("./content/explainers.json"),
    load("./data/whatif/territory.geojson"),
    load("./data/places.geojson"), load("./data/roads.geojson"),
  ]);
  summary = summaryData;
  explanations = content;
  data = {summary, blocks: blockData, tracts: tractData, deserts, institutions: bankData, territory, places, roads};
  data.offices = new Map(bankData.features.map(({id, properties}) => [String(id), properties]));
  tracts = new Map(tractData.features.map(({id, properties}) => [id, properties]));
  getCurves = curveLookup(summary);
  state.times = {...summary.standards};
  prepareBlocks(territory);
  if (blockData.whatif_version) {
    data.branchNames = new Map(bankData.features.map(feature => [feature.id, feature.properties.name]));
    Object.assign(titles, {territory: "Branch territory", options: "Branch options"});
    $("whatif").hidden = $("whatif-nav").hidden = false;
    fillExplainer($("scenario-explainer"), explanations.whatif);
    whatif = createWhatifPanel({blocks: blockData, summary,
      fetchData: (path, bytes) => path === populationGroupsPath ? getPopulationGroups() : load(path, bytes),
      readTimes: () => ({times: state.times, mode: state.mode}),
      placeNear: nearestPlace,
      onPickError(message) { $("pick-banner").querySelector("[role=status]").textContent = message; },
      onMarkers(sites, action, selected, picking, pin, fromMap, pins) {
        scenarioMarkers = {sites, action, selected, picking, pin, pins};
        const pinning = picking && action === "add";
        const results = !picking && fromMap && !!selected;
        const banner = $("pick-banner");
        banner.hidden = !picking && !results;
        banner.querySelector("[role=status]").textContent = pinning
          ? "Click the map, or use the arrow keys on the map and place the pin at its center."
          : picking ? "Select a highlighted branch on the map."
            : pin ? "Pin placed. Focus the pin and use the arrow keys to move it." : "Branch selected.";
        $("drop-center").hidden = $("pin-center").hidden = !pinning;
        $("pick-list").hidden = $("cancel-pick").hidden = !picking;
        $("jump-results").hidden = !results;
        $("map").classList.toggle("pinning", pinning);
        if (picking) {
          if (!$("map-table").hidden) {
            showTable(false);
            recordView();
          }
          $("access-map").scrollIntoView({block: "start"});
          if (pinning && mapReady) mapView.map.getCanvas().focus({preventScroll: true});
          else $("pick-list").focus({preventScroll: true});
        }
        updateLegend();
        renderMap();
      }});
    const dropAtCenter = () => {
      if (!mapReady || !scenarioMarkers.picking || scenarioMarkers.action !== "add") return;
      const {lng, lat} = mapView.map.getCenter();
      whatif.dropPin([lng, lat], true);
      if (!$("jump-results").hidden) $("jump-results").focus();
    };
    $("drop-center").addEventListener("click", dropAtCenter);
    $("map").addEventListener("keydown", event => {
      if (event.key === "Enter" && scenarioMarkers.picking && scenarioMarkers.action === "add") {
        event.preventDefault();
        dropAtCenter();
      }
    });
    $("pick-list").addEventListener("click", () => whatif.cancelPicking("list"));
    $("cancel-pick").addEventListener("click", () => whatif.cancelPicking());
    $("jump-results").addEventListener("click", () => whatif.showResults());
  }
  controls();
  initializeGuide();
  placeSearch();
  initializeMapHistory();
  initializeTour();
  renderPlace();
  renderSources();
  for (const id of ["workspace", "representation", "sources"]) $(id).hidden = false;
  $("load-status").hidden = true;
  update();
  try {
    // A double-click arrives as two clicks; ignore the second so it doesn't undo the first.
    let lastPick = {id: null, at: 0};
    mapView = makeMap(data, id => {
      const at = performance.now();
      if (String(id) === lastPick.id && at - lastPick.at < 500) return;
      lastPick = {id: String(id), at};
      selectTract(String(id) === state.tract ? "" : id);
      if (state.tract) placeOpener = mapView.map.getCanvas();
    }, showMapError, id => !tour?.active && whatif?.chooseOnMap(id),
    coordinates => !tour?.active && (whatif?.dropPin(coordinates) ?? false), branchPopup);
    $("map").addEventListener("scenario-impact", ({detail}) => {
      const key = $("map-impact-key");
      key.hidden = !detail?.blocks.length;
      if (!key.hidden) key.replaceChildren(legendItem(detail.action === "add" ? "Gain access" : "Lose access",
        {color: scenarioImpactColors[detail.action]}));
    });
    mapView.map.cooperativeGestures.enable();
    mapView.map.once("load", () => {
      mapView.map.on("mousemove", "institutions", event => {
        if (state.view !== "territory") profilePopup(event.features[0].id);
      });
      mapView.map.setPaintProperty("territory-outline", "line-width", 2);
      mapView.map.setLayoutProperty("territory-label", "icon-anchor", "bottom");
      mapView.map.setLayoutProperty("territory-label", "icon-offset", [0, -10]);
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

if (typeof document !== "undefined") {
  start().catch(error => { $("load-status").textContent = `Dashboard could not load. ${error.message}`; });
}
