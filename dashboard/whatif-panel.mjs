import {computeScenario, decodeSite, nearestSite, SCENARIO_MODES, scenarioImpact, scenarioMapSites, scenarioSiteName} from "./whatif-model.mjs";
import {scenarioEstimateText, showRankedSites, showScenarioImpact} from "./whatif.mjs";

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

function sortableTable(caption, columns, rows, sort, limit) {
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
      if (limit && a.priority !== b.priority) return a.priority - b.priority;
      const first = a[key], second = b[key];
      if (first == null || second == null) return Number(first == null) - Number(second == null);
      const order = typeof first === "number" ? first - second : String(first).localeCompare(second);
      return reverse ? -order : order;
    }) : rows;
    for (const cell of headers.cells) {
      if (cell.dataset.key === key) cell.setAttribute("aria-sort", reverse ? "descending" : "ascending");
      else cell.removeAttribute("aria-sort");
    }
    const shown = limit && !sort.showAll ? sorted.slice(0, limit) : sorted;
    body.replaceChildren(...shown.map(row => {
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
  if (!limit || rows.length <= limit) return container;
  const toggleLabel = () => sort.showAll ? `Show top ${limit}` : "Show all groups";
  const toggle = button(toggleLabel(), () => {
    sort.showAll = !sort.showAll;
    toggle.setAttribute("aria-expanded", String(sort.showAll));
    toggle.textContent = toggleLabel();
    renderBody();
  });
  toggle.setAttribute("aria-expanded", String(!!sort.showAll));
  const section = node("div");
  section.append(container, toggle);
  return section;
}

// Pins farther than this from every modeled site are refused; past PIN_ROUGH_KM results are flagged as rough.
const PIN_LIMIT_KM = 3;
const PIN_ROUGH_KM = 1;
const distanceText = km => {
  const miles = km / 1.609344;
  return miles < .1 ? `about ${Math.max(50, Math.round(miles * 5280 / 50) * 50)} ft` : `${miles.toFixed(1)} mi`;
};

const lowReliability = (pair, data) => pair[0] != null && pair[1] != null &&
  pair[1] > data.relative_error_limit * data.moe_z * Math.abs(pair[0]);

export function createWhatifPanel({blocks, summary, fetchData, onMarkers, onPickError, readTimes, placeNear = () => null}) {
  const siteTitle = site => {
    const place = placeNear(site.coordinates);
    return site.type === "exploratory" && place ? `Near ${place}` : scenarioSiteName(site, place);
  };
  const grid = document.getElementById("scenario-grid");
  const scrollHint = document.getElementById("scenario-scroll-hint");
  const showScrollHint = () => {
    const overflow = grid.scrollWidth - grid.clientWidth;
    scrollHint.hidden = !grid.clientWidth || overflow < 2;
    const atEnd = overflow - grid.scrollLeft < 2;
    scrollHint.classList.toggle("at-end", atEnd);
    scrollHint.textContent = atEnd ? "← Scroll for more" : "Scroll for more →";
  };
  grid.addEventListener("scroll", showScrollHint, {passive: true});
  new ResizeObserver(showScrollHint).observe(grid);
  const addButton = document.getElementById("scenario-add");
  const closeButton = document.getElementById("scenario-remove");
  const startButtons = [addButton, closeButton];
  const notice = document.getElementById("scenario-status");
  const resetButton = document.getElementById("scenario-reset");
  const unknownNote = document.getElementById("scenario-unknown");
  const scenarios = [];
  const binary = new Map();
  const ranked = document.getElementById("best-sites");
  const rankedButtons = new Map();
  let sources, indexTask, inventoryTask, rankingsTask, rankings, active, picking = false, resetVersion = 0, nextId = 0;
  let rankedPinsVisible = false, hoveredRank, focusedRank, rankedScenario;
  let presented;
  const getIndex = () => indexTask ??= fetchData("./data/whatif/index.json").catch(error => {
    indexTask = undefined;
    throw error;
  });

  function updateRankedStandard() {
    if (!rankings) return;
    const {mode, times} = readTimes();
    document.getElementById("best-sites-standard").hidden = mode === rankings.standard.mode && times[mode] === rankings.standard.minutes;
  }

  function updateRankedPins() {
    const visible = !!rankings && !!(hoveredRank || focusedRank || rankedScenario);
    if (visible === rankedPinsVisible) return;
    rankedPinsVisible = visible;
    showRankedSites(visible ? rankings.rows : []);
  }

  async function openRankings() {
    if (rankings) return rankings;
    try {
      rankingsTask ??= Promise.all([fetchData("./data/best_sites.json"), fetchData("./content/explainers.json"), getIndex()]);
      const [rankingData, {best_sites: copy}, index] = await rankingsTask;
      if (!rankings) {
        const coordinates = new Map(index.additions.map(site => [site.id, site.coordinates]));
        rankings = {...rankingData, rows: rankingData.rows.map(row => ({...row, coordinates: coordinates.get(row.site_id)}))};
        for (const key of ["title", "note", "military", "jobs"]) {
          document.getElementById(`best-sites-${key}`).textContent = copy[key].replace("{military}", number.format(rankings.military_beyond));
        }
        document.getElementById("best-sites-caveat").textContent = copy.watch;
        const rows = document.getElementById("best-sites-rows");
        for (const row of rankings.rows) {
          const item = node("li");
          const select = button("", () => chooseRankedSite(row));
          select.classList.add("ranked-site");
          select.setAttribute("aria-describedby", "best-sites-jobs");
          select.addEventListener("pointerenter", () => { hoveredRank = select; updateRankedPins(); });
          select.addEventListener("pointerleave", () => {
            if (hoveredRank === select) hoveredRank = null;
            updateRankedPins();
          });
          select.addEventListener("focus", () => { focusedRank = select; updateRankedPins(); });
          select.addEventListener("blur", () => {
            if (focusedRank === select) focusedRank = null;
            updateRankedPins();
          });
          const place = node("span");
          place.append(node("strong", row.place), node("small", row.address ?? "Exploratory point", "muted"));
          select.append(node("span", row.rank, "site-rank"), place,
            node("strong", `${scenarioEstimateText([row.gain, row.gain_moe], "add")} residents`, "site-gain"),
            node("span", `${number.format(row.office_jobs_10min)} office jobs within 10 min`, "site-jobs"));
          rankedButtons.set(row.site_id, select);
          item.append(select);
          rows.append(item);
        }
        ranked.hidden = false;
        updateRankedStandard();
        syncStartButtons();
      }
      return rankings;
    } catch (error) {
      rankingsTask = undefined;
      notice.textContent = `Ranked sites could not load. ${error.message}`;
    }
  }

  function useRankingStandard() {
    const {mode, minutes} = rankings.standard;
    const radio = document.querySelector(`#mode-options input[value="${mode}"]`);
    if (!radio.checked) radio.click();
    for (const [id, value, type] of [[`time-${mode}`, String(minutes), "input"],
      ["network", "cpb", "change"], ["group", "all_residents", "change"]]) {
      const control = document.getElementById(id);
      if (control.value === value) continue;
      control.value = value;
      control.dispatchEvent(new Event(type, {bubbles: true}));
    }
    if (!document.getElementById("map-table").hidden) document.getElementById("map-table-button").click();
  }

  async function chooseRankedSite(row) {
    useRankingStandard();
    const scenario = await openModeledScenario("add", row.site_id, {ranked: true});
    if (scenarios.includes(scenario)) document.getElementById("access-map").scrollIntoView({block: "start"});
  }

  document.getElementById("whatif-nav").addEventListener("click", openRankings);
  const rankingObserver = new IntersectionObserver(entries => {
    if (!presented && entries.some(entry => entry.isIntersecting)) openRankings();
  });
  rankingObserver.observe(ranked.parentElement);

  function sites(scenario) {
    return sources.index[scenario.action === "add" ? "additions" : "removals"];
  }

  function refreshUnknown() {
    const {times, mode} = readTimes();
    const groups = new Map();
    for (const [i, scenario] of scenarios.entries()) {
      const answer = scenario.answers?.find(result => result.mode === mode && result.minutes === times[mode]);
      if (!answer) continue;
      const count = formatted(answer.result.route_unknown);
      if (!groups.has(count)) groups.set(count, []);
      groups.get(count).push(i + 1);
    }
    unknownNote.hidden = groups.size === 0;
    const lines = Array.from(groups, ([count, cards]) => {
      const prefix = groups.size > 1 ? `Branch scenario ${cards.join(", ")}. ` : "";
      return `${prefix}Routes are unknown for ${count} residents island-wide.`;
    });
    unknownNote.textContent = lines.length
      ? `${summary.mode_labels[mode]} · ${times[mode]} min. ${lines.join(" ")} The ± figures give survey margins of error.` : "";
  }

  function syncStartButtons(loading = false) {
    for (const control of startButtons) control.disabled = loading ||
      !!sources && scenarios.length >= sources.index.scenario_limit;
    for (const [site, control] of rankedButtons) {
      control.disabled = loading || !!sources && scenarios.length >= sources.index.scenario_limit &&
        !scenarios.some(scenario => scenario.site === site && scenario.action === "add");
    }
  }

  function publishImpact() {
    const {times, mode} = readTimes();
    const minutes = times[mode];
    const answer = active?.answers?.find(row => row.mode === mode && row.minutes === minutes);
    if (!answer || picking) {
      showScenarioImpact(null);
      return;
    }
    const group = document.getElementById("group").value;
    const impact = scenarioImpact(answer.result, sources.population, group);
    const site = sites(active).find(row => row.id === active.site);
    const prefix = scenarios.length > 1 ? `Scenario ${scenarios.indexOf(active) + 1} · ` : "";
    const groupLabel = group === "all_residents" ? "" : ` · ${summary.groups[group].label}`;
    const trip = mode === "bus" ? "bus ride" : mode;
    const text = impact
      ? `${prefix}${scenarioEstimateText(impact.estimate, active.action)} ${impact.unit === "households" ? "households" : "residents"} within a ${minutes}-minute ${trip} of CPB${groupLabel}`
      : `${prefix}${withheld}${groupLabel}`;
    const coordinates = active.pin?.coordinates ?? site.coordinates;
    showScenarioImpact({text, result: active.result, action: active.action, blocks: impact?.blocks ?? [],
      available: !!impact, coordinates, key: [active.id, active.site, mode, minutes, group, ...coordinates].join("/")});
  }

  function highlight(scenario, chooseOnMap = false, showRanking = true) {
    active?.mapButton.setAttribute("aria-pressed", "false");
    active = scenario;
    picking = chooseOnMap;
    rankedScenario = showRanking && !picking && scenario?.rankedSite ? scenario : null;
    updateRankedPins();
    active?.mapButton.setAttribute("aria-pressed", String(picking));
    // Adding drops a pin anywhere, so the cloud of modeled sites stays hidden while picking.
    const pinning = picking && scenario?.action === "add";
    const pins = [];
    for (const [i, card] of scenarios.entries()) {
      card.heading.textContent = `Branch scenario ${i + 1}`;
      if (card.pin) pins.push({id: card.id, number: i + 1, coordinates: card.pin.coordinates});
    }
    refreshUnknown();
    onMarkers(pinning ? [] : scenarioMapSites(scenario ? sites(scenario) : [], scenario?.site, picking),
      scenario?.action, scenario?.site, picking, scenario?.pin?.coordinates ?? null, !!scenario?.fromMap, pins);
    publishImpact();
  }

  function labelControls(scenario) {
    const adding = scenario.action === "add";
    scenario.mapButton.textContent = adding ? "Drop a pin on the map" : "Choose on map";
    scenario.siteLabel.firstChild.textContent = adding ? "Or choose a modeled site from the list" : "Branch to remove";
    scenario.siteField.replaceChildren(adding ? scenario.siteDisclosure : scenario.siteLabel);
    if (adding) scenario.siteDisclosure.append(scenario.siteLabel);
  }

  function placePin(scenario, coordinates, atCenter = false) {
    if (!scenario || scenario.action !== "add") return false;
    const match = nearestSite(sites(scenario), coordinates);
    if (!match || match.km > PIN_LIMIT_KM) {
      const message = atCenter ? "Move the map so its center is over a neighborhood, then try again."
        : "That spot is too far from any modeled site. Try nearer a road or town.";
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
    const titled = sites(scenario).filter(site => !sources.openCPB.has(site.id) &&
      !site.merged_sites?.some(id => sources.openCPB.has(id))).map(site => [siteTitle(site), site])
      .sort(([a], [b]) => a.replaceAll("ʻ", "").localeCompare(b.replaceAll("ʻ", ""), "en"));
    const counts = new Map();
    for (const [title, site] of titled) {
      const key = site.label ?? "Central Pacific Bank branches";
      if (!groups.has(key)) {
        const group = node("optgroup");
        group.label = key;
        groups.set(key, group);
      }
      const occurrence = (counts.get(title) ?? 0) + 1;
      counts.set(title, occurrence);
      const option = node("option", occurrence > 1 ? `${title} (${occurrence})` : title);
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
    section.append(node("p", `Routes are unknown for ${formatted(answer.route_unknown)} residents island-wide.`, "muted"));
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
      const low = lowReliability(value.count, population) || lowReliability(value.ratio, population);
      return {group: population.groups[key].label, hidden: !visible, countPair: value.count, ratioPair: value.ratio,
        count: visible && value.count[0] != null ? Math.abs(value.count[0]) : null,
        ratio: visible ? value.ratio[0] : null,
        priority: visible ? Number(low) : 2, status: visible ? (low ? "Small sample, use with caution" : "Shown") : withheld};
    }).sort((a, b) => a.group.localeCompare(b.group));
    const columns = [{key: "group", label: "Group", format: row => row.group},
      {key: "count", label: adding ? "Gain ± MOE" : "Loss ± MOE",
        format: row => row.hidden ? "—" : formatted(row.countPair)},
      {key: "ratio", label: "New ratio ± MOE", format: row => row.hidden ? "—" : formatted(row.ratioPair, decimal)},
      {key: "status", label: "Reliability", format: row => row.status}];
    section.append(sortableTable("Group changes and new representation ratios", columns, groupRows,
      scenario.sorts[`${mode}-groups`] ??= {key: "count", reverse: true}, 8));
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
      const {times} = readTimes();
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
      scenario.answers = answers;
      refreshUnknown();
      const baselines = answers.map(({mode, minutes, result}, order) => ({
        mode: order, modeLabel: `${summary.mode_labels[mode]} · ${minutes} min`,
        affected: result.affected[0], noBranch: result.no_branch[0], result,
      }));
      const headlines = sortableTable("Scenario outcomes by travel mode", [
        {key: "mode", label: "Mode", format: row => row.modeLabel},
        {key: "affected", label: adding ? "Gain CPB access" : "Lose CPB access",
          format: row => formatted(row.result.affected)},
        {key: "noBranch", label: adding ? "First bank in reach" : "No bank left in reach",
          format: row => formatted(row.result.no_branch)},
      ], baselines, scenario.sorts.headline ??= {});
      const [drive, walk, bus] = answers;
      const affected = answer => number.format(answer.result.affected[0]);
      const action = adding ? "Opening a branch" : `Closing ${site.name.split(" · ")[0]}`;
      const verb = adding ? "gain" : "lose";
      const claim = `${action}: an estimated ${affected(drive)} Oʻahu residents would ${verb} CPB access within a ${drive.minutes}-minute drive, ${affected(walk)} within a ${walk.minutes}-minute walk, and ${affected(bus)} within ${bus.minutes} minutes by bus.`;
      const pin = scenario.pin;
      const heading = pin ? `New branch at the pin${pin.place ? `, near ${pin.place}` : ""}` : siteTitle(site);
      const match = node("p", pin ? `Rough match · ${distanceText(pin.km)} to the nearest modeled point.${
        pin.km > PIN_ROUGH_KM ? " That is far from the pin, so treat these results as rough." : ""}` : "", "muted scenario-match");
      if (!pin) match.setAttribute("aria-hidden", "true");
      headlines.classList.add("scenario-outcomes");
      scenario.result.replaceChildren(node("h4", heading), match, node("p", claim, "scenario-claim"),
        headlines, ...answers.map(({mode, minutes, result}) => renderMode(scenario, mode, minutes, result, population)));
      scenario.showImpact.hidden = false;
      if (scenario === active) publishImpact();
      if (!picking) notice.textContent = "Scenario results updated.";
    } catch (error) {
      if (request === scenario.request && scenarios.includes(scenario)) scenario.result.textContent = error.message;
    }
  }

  function chooseSite(scenario, id, keepPin = false) {
    if (!scenario || (id && !sites(scenario).some(item => item.id === id))) return;
    if (!keepPin) scenario.pin = null;
    if (scenario.rankedSite !== id || scenario.action !== "add") scenario.rankedSite = undefined;
    scenario.select.value = id;
    scenario.site = id;
    scenario.answers = null;
    scenario.showImpact.hidden = true;
    highlight(scenario);
    if (id) {
      scenario.result.replaceChildren(node("p", "Loading site travel times…", "muted"));
      scenario.expanded.clear();
    } else notice.textContent = "";
    return render(scenario);
  }

  function addScenario(initialAction, focus) {
    if (scenarios.length >= sources.index.scenario_limit) return;
    const card = node("article", null, "scenario-card");
    const action = node("select"), select = node("select");
    const scenario = {id: ++nextId, card, select, action: initialAction, site: "", pin: null, request: 0,
      sorts: {}, cache: new Map(), expanded: new Set()};
    for (const [value, label] of [["add", "Add a branch"], ["remove", "Remove a branch"]]) {
      const option = node("option", label);
      option.value = value;
      action.append(option);
    }
    action.value = initialAction;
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
    scenario.showImpact = button("Show on map", () => {
      if (!document.getElementById("map-table").hidden) document.getElementById("map-table-button").click();
      highlight(scenario);
      document.getElementById("map").scrollIntoView({block: "start"});
    });
    scenario.showImpact.hidden = true;
    actions.append(scenario.mapButton, scenario.showImpact, button("Discard scenario", () => {
      scenarios.splice(scenarios.indexOf(scenario), 1);
      card.remove();
      showScrollHint();
      highlight(active === scenario ? null : active, active !== scenario && picking);
      syncStartButtons();
      resetButton.hidden = !scenarios.length;
      (scenario.action === "add" ? addButton : closeButton).focus();
      notice.textContent = "Scenario discarded.";
    }));
    scenario.result = node("div", null, "scenario-result");
    scenario.result.id = `scenario-result-${scenario.id}`;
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
    scenario.siteDisclosure = node("details");
    scenario.siteDisclosure.append(node("summary", "Or pick from the list of modeled sites"));
    scenario.siteField = node("div", null, "scenario-site");
    scenario.heading = node("h3");
    labelControls(scenario);
    card.append(scenario.heading, field("Action", action), actions, scenario.siteField, scenario.result);
    scenarios.push(scenario);
    grid.append(card);
    showScrollHint();
    resetButton.hidden = false;
    fillSites(scenario);
    highlight(active);
    syncStartButtons();
    if (focus) action.focus();
    showScrollHint();
    return scenario;
  }

  function reset(focus = false) {
    resetVersion++;
    scenarios.length = 0;
    grid.replaceChildren();
    showScrollHint();
    hoveredRank = focusedRank = null;
    highlight(null);
    resetButton.hidden = true;
    syncStartButtons();
    notice.textContent = "All scenarios cleared.";
    if (focus) addButton.focus();
  }
  resetButton.addEventListener("click", () => reset(true));

  async function startScenario(action, focus = true) {
    const version = resetVersion;
    if (!sources) {
      syncStartButtons(true);
      notice.textContent = "Loading scenario inventory…";
      try {
        inventoryTask ??= Promise.all([fetchData("./data/whatif/index.json"), fetchData("./data/whatif/groups.json")])
          .then(([index, population]) => {
            if (index.version !== blocks.whatif_version || index.blocks !== Object.keys(blocks.rows).length) {
              throw new Error("Scenario data do not match the dashboard release.");
            }
            return {index, population, openCPB: new Set(index.removals.map(site => `add-${site.branch}`))};
          });
        sources = await inventoryTask;
        if (version !== resetVersion) return;
        notice.textContent = `Compare up to ${sources.index.scenario_limit} independent scenarios.`;
      } catch (error) {
        inventoryTask = undefined;
        if (version !== resetVersion) return;
        notice.textContent = error.message;
        syncStartButtons();
        return;
      }
    }
    return addScenario(action, focus);
  }

  async function openModeledScenario(action, id, {focus = true, ranked = false} = {}) {
    const existing = scenarios.find(scenario => scenario.action === action && scenario.site === id);
    if (existing) {
      if (ranked) existing.rankedSite = id;
      highlight(existing);
      return existing;
    }
    const scenario = await startScenario(action, focus);
    if (!scenario || !scenarios.includes(scenario)) return null;
    if (ranked) scenario.rankedSite = id;
    await chooseSite(scenario, id);
    syncStartButtons();
    return scenario;
  }

  addButton.addEventListener("click", () => startScenario("add"));
  closeButton.addEventListener("click", () => startScenario("remove"));

  return {
    reset,
    openModeledScenario,
    openRankings,
    beginPresentation() {
      presented = {cards: [...scenarios], active, picking, scroll: grid.scrollLeft};
    },
    clearPresentationStop() {
      reset();
      notice.textContent = "";
    },
    endPresentation() {
      reset();
      scenarios.push(...presented.cards);
      grid.replaceChildren(...scenarios.map(scenario => scenario.card));
      grid.scrollLeft = presented.scroll;
      resetButton.hidden = !scenarios.length;
      highlight(presented.active, presented.picking, false);
      syncStartButtons();
      showScrollHint();
      notice.textContent = "";
      presented = undefined;
    },
    dropPin(coordinates, atCenter) {
      if (!picking || active?.action !== "add") return false;
      placePin(active, coordinates, atCenter);
      return true;
    },
    movePin(id, coordinates) { return placePin(scenarios.find(scenario => scenario.id === id), coordinates); },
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
      if (focus === "list" && active) {
        if (active.action === "add") active.siteDisclosure.open = true;
        active.select.focus();
      }
      if (focus === "button") active?.mapButton.focus();
    },
    showResults() { active?.result.focus(); },
    update() {
      updateRankedStandard();
      if (active) publishImpact();
      for (const scenario of scenarios) render(scenario);
    },
  };
}
