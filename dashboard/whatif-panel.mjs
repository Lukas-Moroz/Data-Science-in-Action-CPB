import {computeScenario, decodeSite, nearestSite, SCENARIO_MODES, scenarioMapSites, scenarioSiteName} from "./whatif-model.mjs";

const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});
const decimal = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 1});
const withheld = "Too few residents to measure reliably";
const impact = {lmi_residents: "Residents of low- or moderate-income tracts",
  reliant_income: "Teller-reliant households (income)", reliant_age: "Teller-reliant households (age)"};

const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
};

function button(label, onClick) {
  const control = node("button", label, "secondary");
  control.type = "button";
  control.addEventListener("click", onClick);
  return control;
}

function formatted(pair, format = number, signed = false) {
  if (pair[0] == null) return "Unavailable";
  const prefix = signed && pair[0] > 0 ? "+" : "";
  return `${prefix}${format.format(pair[0])}${pair[1] == null ? "" : ` ± ${format.format(pair[1])}`}`;
}

function sortableTable(caption, columns, rows, sort) {
  const container = node("div", null, "table-scroll");
  container.tabIndex = 0;
  container.setAttribute("aria-label", caption);
  const table = node("table");
  table.append(node("caption", caption, "sr-only"));
  const headers = table.createTHead().insertRow();
  const body = table.createTBody();
  let key = sort.key, reverse = sort.reverse;
  function renderBody() {
    const column = columns.find(candidate => candidate.key === key);
    const sorted = column ? [...rows].sort((a, b) => {
      const first = a[key], second = b[key];
      if (first == null || second == null) return Number(first == null) - Number(second == null);
      const order = typeof first === "number" ? first - second : String(first).localeCompare(second);
      return reverse ? -order : order;
    }) : rows;
    for (const cell of headers.cells) {
      if (cell.dataset.key === key) cell.setAttribute("aria-sort", reverse ? "descending" : "ascending");
      else cell.removeAttribute("aria-sort");
    }
    body.replaceChildren(...sorted.map(row => {
      const tr = node("tr", null, row.hidden ? "unavailable" : null);
      for (const [i, item] of columns.entries()) {
        const cell = node(i === 0 ? "th" : "td", item.format(row));
        if (i === 0) cell.scope = "row";
        tr.append(cell);
      }
      return tr;
    }));
  }
  for (const column of columns) {
    const header = node("th");
    header.scope = "col";
    header.dataset.key = column.key;
    header.append(button(column.label, () => {
      reverse = key === column.key ? !reverse : false;
      key = column.key;
      Object.assign(sort, {key, reverse});
      renderBody();
    }));
    headers.append(header);
  }
  renderBody();
  container.append(table);
  return container;
}

// Pins farther than this from every modeled site are refused; past PIN_ROUGH_KM results are flagged as rough.
const PIN_LIMIT_KM = 3;
const PIN_ROUGH_KM = 1;
const distanceText = km => {
  const miles = km / 1.609344;
  return miles < .1 ? `about ${Math.max(50, Math.round(miles * 5280 / 50) * 50)} feet` : `${miles.toFixed(1)} miles`;
};

const lowReliability = (pair, data) => pair[0] != null && pair[1] != null &&
  pair[1] > data.relative_error_limit * data.moe_z * Math.abs(pair[0]);

export function createWhatifPanel({blocks, summary, fetchData, onMarkers, onPickError, readTimes, placeNear = () => null}) {
  const siteTitle = site => scenarioSiteName(site, placeNear(site.coordinates));
  const grid = document.getElementById("scenario-grid");
  const startButton = document.getElementById("scenario-add");
  const notice = document.getElementById("scenario-status");
  const resetButton = document.getElementById("scenario-reset");
  const scenarios = [];
  const binary = new Map();
  let sources, active, picking = false, resetVersion = 0;

  function sites(scenario) {
    return sources.index[scenario.action === "add" ? "additions" : "removals"];
  }

  function highlight(scenario, chooseOnMap = false) {
    active?.mapButton.setAttribute("aria-pressed", "false");
    active = scenario;
    picking = chooseOnMap;
    active?.mapButton.setAttribute("aria-pressed", String(picking));
    // Adding drops a pin anywhere, so the cloud of modeled sites stays hidden while picking.
    const pinning = picking && scenario?.action === "add";
    onMarkers(pinning ? [] : scenarioMapSites(scenario ? sites(scenario) : [], scenario?.site, picking),
      scenario?.action, scenario?.site, picking, scenario?.pin?.coordinates ?? null, !!scenario?.fromMap);
  }

  function labelControls(scenario) {
    const adding = scenario.action === "add";
    scenario.mapButton.textContent = adding ? "Drop a pin on the map" : "Choose on map";
    scenario.siteLabel.firstChild.textContent = adding ? "Or choose a modeled site from the list" : "Branch to remove";
  }

  function placePin(scenario, coordinates) {
    if (!scenario || scenario.action !== "add") return false;
    const match = nearestSite(sites(scenario), coordinates);
    if (!match || match.km > PIN_LIMIT_KM) {
      const message = "That spot is too far from any modeled site. Try nearer a road or town.";
      notice.textContent = message;
      onPickError(message);
      return false;
    }
    scenario.fromMap = true;
    scenario.pin = {coordinates, km: match.km, place: placeNear(coordinates)};
    chooseSite(scenario, match.site.id, true);
    notice.textContent = `Pin dropped${scenario.pin.place ? ` near ${scenario.pin.place}` : ""}. Drag it to try another spot.`;
    return true;
  }

  function fillSites(scenario) {
    const placeholder = node("option", scenario.action === "add" ? "Choose an addition site" : "Choose a branch to remove");
    placeholder.value = "";
    const groups = new Map();
    const titled = sites(scenario).map(site => [siteTitle(site), site]);
    // Exploratory points sort by place name; listed sites keep their source order.
    titled.sort(([a, x], [b, y]) => x.type === "exploratory" && y.type === "exploratory" ? a.localeCompare(b) : 0);
    for (const [title, site] of titled) {
      const key = site.label ?? "Central Pacific Bank branches";
      if (!groups.has(key)) {
        const group = node("optgroup");
        group.label = key;
        groups.set(key, group);
      }
      const option = node("option", title);
      option.value = site.id;
      groups.get(key).append(option);
    }
    scenario.select.replaceChildren(placeholder, ...groups.values());
    scenario.select.value = scenario.site;
  }

  function renderMode(scenario, mode, minute, answer, population) {
    const section = node("details");
    section.open = scenario.expanded.has(mode);
    section.addEventListener("toggle", () => {
      if (section.open) scenario.expanded.add(mode);
      else scenario.expanded.delete(mode);
    });
    section.append(node("summary", `${summary.mode_labels[mode]} · ${minute} min · ${formatted(answer.affected)} ${scenario.action === "add" ? "gain access" : "lose access"}`));
    const adding = scenario.action === "add";
    const gate = summary.gate_sensitivity.filter(row => row.network === "cpb" && row.mode === "drive");
    if (mode === "drive" && gate.length) {
      section.append(node("p", `At the drive standard, baseline coverage across the gate-delay checks is ${percent.format(Math.min(...gate.map(row => row.coverage)))} to ${percent.format(Math.max(...gate.map(row => row.coverage)))}.`, "muted"));
    }
    section.append(node("h4", "Underserved before and after"));
    const impactRows = Object.entries(answer.underserved).map(([key, values]) => {
      const visible = answer.groups[key].display_status === "show";
      return {group: impact[key], hidden: !visible, values,
        before: visible ? values.before[0] : null, after: visible ? values.after[0] : null,
        change: visible ? values.change[0] : null};
    });
    const impactColumns = [{key: "group", label: "Group", format: row => row.group}, ...[
      ["before", "Before"], ["after", "After"], ["change", "Change"],
    ].map(([key, label]) => ({key, label, format: row => row.hidden ? withheld :
      formatted(row.values[key], number, key === "change")}))];
    section.append(sortableTable("Underserved estimates before and after", impactColumns, impactRows,
      scenario.sorts[`${mode}-impact`] ??= {}));
    section.append(node("h4", "Change by group"));
    const groupRows = Object.entries(answer.groups).map(([key, value]) => {
      const visible = value.display_status === "show";
      return {group: population.groups[key].label, hidden: !visible, countPair: value.count, ratioPair: value.ratio,
        count: visible ? value.count[0] : null, ratio: visible ? value.ratio[0] : null,
        status: visible ? (lowReliability(value.count, population) || lowReliability(value.ratio, population)
          ? "Low-reliability estimate" : "Shown") : withheld};
    }).sort((a, b) => a.group.localeCompare(b.group));
    const columns = [{key: "group", label: "Group", format: row => row.group},
      {key: "count", label: adding ? "Gain ± MOE" : "Loss ± MOE",
        format: row => row.hidden ? "—" : formatted(row.countPair)},
      {key: "ratio", label: "New ratio ± MOE", format: row => row.hidden ? "—" : formatted(row.ratioPair, decimal)},
      {key: "status", label: "Reliability", format: row => row.status}];
    section.append(sortableTable("Group changes and new representation ratios", columns, groupRows,
      scenario.sorts[`${mode}-groups`] ??= {}));
    return section;
  }

  async function render(scenario) {
    if (!scenario.site) {
      scenario.result.replaceChildren();
      return;
    }
    const {index, population} = sources;
    const site = sites(scenario).find(row => row.id === scenario.site);
    if (!site) return;
    const request = ++scenario.request;
    let promise = binary.get(site.id);
    if (!promise) {
      promise = fetchData(`./data/whatif/${encodeURIComponent(site.id)}.bin`, true);
      binary.set(site.id, promise);
      promise.catch(() => binary.delete(site.id));
    }
    try {
      const buffer = await promise;
      if (scenario.site !== site.id || scenario.request !== request || !scenarios.includes(scenario)) return;
      const {times, mode: selectedMode} = readTimes();
      const adding = scenario.action === "add";
      const answers = SCENARIO_MODES.map(mode => {
        const minutes = times[mode];
        const key = `${site.id}/${mode}/${minutes}`;
        if (!scenario.cache.has(key)) {
          scenario.cache.set(key, computeScenario(blocks, population, decodeSite(buffer, index, mode),
            {action: scenario.action, branch: site.branch, mode, minutes}));
        }
        return {mode, minutes, result: scenario.cache.get(key)};
      });
      const baselines = answers.map(({mode, minutes, result}, order) => ({
        mode: order, modeLabel: `${summary.mode_labels[mode]} · ${minutes} min`,
        affected: result.affected[0], noBranch: result.no_branch[0], unknown: result.route_unknown[0], result,
      }));
      const headlines = sortableTable("Scenario outcomes by travel mode", [
        {key: "mode", label: "Mode", format: row => row.modeLabel},
        {key: "affected", label: adding ? "Gain CPB access" : "Lose only CPB branch",
          format: row => formatted(row.result.affected)},
        {key: "noBranch", label: adding ? "First branch access" : "No branch left",
          format: row => formatted(row.result.no_branch)},
        {key: "unknown", label: "Unknown routes", format: row => formatted(row.result.route_unknown)},
      ], baselines, scenario.sorts.headline ??= {});
      const current = answers.find(answer => answer.mode === selectedMode);
      const {affected, no_branch, route_unknown} = current.result;
      const action = adding ? "gain" : "lose";
      const travel = {drive: "drive", walk: "walk", bus: "bus or walk trip"}[selectedMode];
      const change = adding ? "gain access to their first branch" : "have no bank or credit union branch left within reach";
      const claim = `Within a ${current.minutes}-minute ${travel}, an estimated ${number.format(affected[0])} Oʻahu residents would ${action} CPB access, and ${number.format(no_branch[0])} would ${change}.`;
      const pin = scenario.pin;
      const heading = pin ? `New branch at the pin${pin.place ? `, near ${pin.place}` : ""}` : siteTitle(site);
      const match = pin ? [node("p", `Travel times come from the nearest modeled site, ${distanceText(pin.km)} from the pin: ${siteTitle(site)}.${
        pin.km > PIN_ROUGH_KM ? " That is far from the pin, so treat these results as rough." : ""}`, "muted")] : [];
      scenario.result.replaceChildren(node("h4", heading), ...match, node("p", claim, "scenario-claim"),
        node("p", `Routes are unknown for ${formatted(route_unknown)} residents island-wide. The ± figures give survey margins of error.`, "muted"),
        headlines, ...answers.map(({mode, minutes, result}) => renderMode(scenario, mode, minutes, result, population)));
      if (!picking) notice.textContent = "Scenario results updated.";
    } catch (error) {
      if (request === scenario.request && scenarios.includes(scenario)) scenario.result.textContent = error.message;
    }
  }

  function chooseSite(scenario, id, keepPin = false) {
    if (!scenario || (id && !sites(scenario).some(item => item.id === id))) return;
    if (!keepPin) scenario.pin = null;
    scenario.select.value = id;
    scenario.site = id;
    highlight(scenario);
    if (id) {
      scenario.result.replaceChildren(node("p", "Loading site travel times…", "muted"));
      scenario.expanded.clear();
    } else notice.textContent = "";
    render(scenario);
  }

  function addScenario() {
    if (scenarios.length >= sources.index.scenario_limit) return;
    const card = node("article", null, "scenario-card");
    const action = node("select"), select = node("select");
    const scenario = {card, select, action: "add", site: "", pin: null, request: 0,
      sorts: {}, cache: new Map(), expanded: new Set()};
    for (const [value, label] of [["add", "Add a branch"], ["remove", "Remove a branch"]]) {
      const option = node("option", label);
      option.value = value;
      action.append(option);
    }
    const field = (label, control) => {
      const wrapper = node("label", label, "field");
      wrapper.append(control);
      return wrapper;
    };
    const actions = node("div", null, "scenario-actions");
    scenario.mapButton = button("Drop a pin on the map", () => {
      const selecting = active !== scenario || !picking;
      highlight(scenario, selecting);
      if (selecting) document.getElementById("access-map").scrollIntoView();
      notice.textContent = !selecting ? "" : scenario.action === "add"
        ? "Click the map where the new branch would go." : "Select a highlighted branch to close.";
    });
    scenario.mapButton.setAttribute("aria-pressed", "false");
    scenario.mapButton.setAttribute("aria-controls", "map");
    actions.append(scenario.mapButton, button("Discard scenario", () => {
      scenarios.splice(scenarios.indexOf(scenario), 1);
      card.remove();
      if (active === scenario) highlight(scenarios.findLast(item => item.site));
      startButton.disabled = false;
      resetButton.hidden = !scenarios.length;
      startButton.textContent = scenarios.length ? "Add another scenario" : "Start a scenario";
      startButton.focus();
      notice.textContent = "Scenario discarded.";
    }));
    scenario.result = node("div", null, "scenario-result");
    scenario.result.tabIndex = -1;
    action.addEventListener("change", () => {
      scenario.action = action.value;
      scenario.site = "";
      scenario.fromMap = false;
      labelControls(scenario);
      fillSites(scenario);
      chooseSite(scenario, "");
    });
    select.addEventListener("change", () => {
      scenario.fromMap = false;
      chooseSite(scenario, select.value);
    });
    scenario.siteLabel = field("Or choose a modeled site from the list", select);
    card.append(node("h3", "Branch scenario"), field("Action", action), actions, scenario.siteLabel, scenario.result);
    scenarios.push(scenario);
    grid.append(card);
    resetButton.hidden = false;
    startButton.textContent = "Add another scenario";
    fillSites(scenario);
    highlight(active);
    startButton.disabled = scenarios.length >= sources.index.scenario_limit;
    action.focus();
  }

  function reset(focus = false) {
    resetVersion++;
    scenarios.length = 0;
    grid.replaceChildren();
    highlight(null);
    resetButton.hidden = true;
    startButton.disabled = false;
    startButton.textContent = "Start a scenario";
    notice.textContent = "All scenarios cleared.";
    if (focus) startButton.focus();
  }
  resetButton.addEventListener("click", () => reset(true));

  startButton.addEventListener("click", async () => {
    const version = resetVersion;
    if (!sources) {
      startButton.disabled = true;
      notice.textContent = "Loading scenario inventory…";
      try {
        const [index, population] = await Promise.all([fetchData("./data/whatif/index.json"),
          fetchData("./data/whatif/groups.json")]);
        if (index.version !== blocks.whatif_version || index.blocks !== Object.keys(blocks.rows).length) {
          throw new Error("Scenario data do not match the dashboard release.");
        }
        sources = {index, population};
        if (version !== resetVersion) return;
        startButton.textContent = "Add another scenario";
        notice.textContent = `Compare up to ${index.scenario_limit} independent scenarios.`;
      } catch (error) {
        if (version !== resetVersion) return;
        notice.textContent = error.message;
        startButton.disabled = false;
        return;
      }
    }
    addScenario();
  });

  return {
    reset,
    dropPin(coordinates) {
      if (!picking || active?.action !== "add") return false;
      placePin(active, coordinates);
      return true;
    },
    movePin(coordinates) { return placePin(active, coordinates); },
    chooseOnMap(id) {
      if (!picking || active?.action === "add") return false;
      active.fromMap = true;
      chooseSite(active, id);
      return true;
    },
    cancelPicking(focus = "button") {
      if (!picking) return;
      highlight(active, false);
      notice.textContent = "Choosing on the map was cancelled.";
      if (focus === "list") active?.select.focus();
      if (focus === "button") active?.mapButton.focus();
    },
    showResults() { active?.result.focus(); },
    update() { for (const scenario of scenarios) render(scenario); },
  };
}
