import assert from "node:assert/strict";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {homedir} from "node:os";
import {join} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";

export const presentation = fileURLToPath(new URL("../../docs/presentation/", import.meta.url));
export const defaultURL = "http://127.0.0.1:8765/";
const normalize = value => value.replace(/\s+/g, " ").trim();
const amount = text => Number(text.match(/[\d,]+/)?.[0].replaceAll(",", ""));
const format = new Intl.NumberFormat("en-US");

export async function launchChrome() {
  const path = join(homedir(), ".bun/install/cache/playwright-core@1.58.2@@@1/index.mjs");
  const {chromium} = await import(pathToFileURL(path).href);
  return chromium.launch({
    executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
  });
}

export async function openDashboard(page, url) {
  const response = await page.goto(url);
  assert.ok(response?.ok(), `Dashboard returned HTTP ${response?.status()}`);
  await page.waitForFunction(() => document.body.dataset.mapDrawn === "true");
}

export async function dismissGuide(page) {
  const guide = page.getByRole("complementary", {name: "Try these"});
  if (await guide.isVisible()) await guide.getByRole("button", {name: "Got it", exact: true}).click();
}

export function dashboard(page) {
  const button = name => page.getByRole("button", {name, exact: typeof name === "string"});
  const radio = name => page.getByRole("radio", {name, exact: true});
  const combo = name => page.getByRole("combobox", {name, exact: typeof name === "string"});
  const nav = name => page.getByRole("navigation", {name: "Dashboard sections"}).getByRole("link", {name, exact: true});
  const search = page.getByRole("searchbox", {name: "Find a place or branch"});
  const matches = page.locator("#place-matches");
  return {button, radio, combo, nav, search, matches,
    place: page.getByRole("region", {name: "Place card", exact: true}),
    whatif: page.getByRole("region", {name: /^What if Central Pacific Bank/}),
    ranking: page.getByRole("region", {name: /^Top 10 census tracts outside branch reach/}),
    claim: page.locator(".claim-card"),
    rankContext: page.locator("#rank-context"),
    placeOption: name => matches.getByRole("button", {name: new RegExp(`^${name}(?:\\s|$)`, "i")}).first(),
  };
}

async function text(locator) {
  await locator.waitFor({state: "visible"});
  return normalize(await locator.innerText());
}

export async function dragSlider(page, slider, target) {
  await slider.scrollIntoViewIfNeeded();
  const box = await slider.boundingBox();
  const {min, max, value} = await slider.evaluate(input => ({
    min: Number(input.min), max: Number(input.max), value: Number(input.value),
  }));
  // Chrome's native range thumb is 16 CSS pixels wide.
  const x = value => box.x + 8 + (box.width - 16) * (value - min) / (max - min);
  const y = box.y + box.height / 2;
  await page.mouse.move(x(value), y);
  await page.mouse.down();
  await page.mouse.move(x(target), y, {steps: Math.abs(target - value)});
  await page.mouse.up();
  assert.equal(Number(await slider.inputValue()), target, "Drag did not reach the requested cutoff");
}

const budgets = new Set([1, 2, 3, 4, 5, 6, 7, 8, 13, 15]);
const ordered = Array.from({length: 18}, (_, index) => index + 1);
const shuffled = [11, 3, 16, 1, 8, 13, 10, 5, 18, 2, 14, 6, 9, 4, 15, 17, 7, 12];

function drill(page, context, save) {
  const ui = dashboard(page);
  const {button, radio, combo, nav, place, whatif, ranking, claim} = ui;
  const about = page.getByRole("region", {name: "About this map", exact: true});
  const representation = page.getByRole("region", {name: "Who is within reach?", exact: true});
  const sources = page.locator("#sources");
  const gap = page.locator("#gap-claim");
  const settings = async () => {
    const mode = await page.getByRole("group", {name: "Travel", exact: true}).getByRole("radio", {checked: true}).inputValue();
    const modeName = mode[0].toUpperCase() + mode.slice(1);
    const time = await page.getByRole("slider", {name: `${modeName} time limit`}).inputValue();
    const network = await combo("Branches that count").locator("option:checked").textContent();
    const group = await combo("People").locator("option:checked").textContent();
    return `${modeName} · ${time} min · ${network} · ${group}`;
  };
  let path, actions, answerStatus, captured, question, started, captureTime, presenter;

  function act(label, count = 1) {
    path.push(label);
    actions += count;
  }
  async function frame(locator, label) {
    const box = await locator.boundingBox();
    if (!box || box.y < 0 || box.y + Math.min(box.height, 150) > page.viewportSize().height) {
      await locator.evaluate(element => element.scrollIntoView({block: "start"}));
      act(label);
    }
  }
  async function click(control, label) {
    await control.waitFor({state: "visible"});
    await frame(control, "Scroll");
    await control.click();
    act(label);
  }
  async function press(control, key, label = key) {
    await frame(control, "Scroll");
    await control.press(key);
    act(label);
  }
  async function select(control, label, description = label) {
    if (normalize(await control.locator("option:checked").textContent() ?? "") === label) return;
    await frame(control, "Scroll");
    await control.selectOption({label});
    act(description, 2); // Open the native menu and choose its option.
  }
  async function setRadio(name) {
    if (!await radio(name).isChecked()) await click(radio(name), name);
  }
  async function closePlace() {
    if (await place.isVisible()) await click(button("Clear selection"), "Clear selection");
  }
  async function clearScenarios() {
    if (await button("Clear all scenarios").isVisible()) {
      await click(button("Clear all scenarios"), "Clear scenarios");
    }
  }
  async function map() {
    const back = button("Back to the map");
    if (await back.isVisible()) await click(back, "Back to the map");
    const header = page.getByRole("region", {name: "Branch reach across Oʻahu", exact: true});
    await frame(header, "Scroll to map");
  }
  async function reset() {
    await map();
    await click(button("Start over"), "Start over");
  }
  async function standard({network = "Central Pacific Bank", preservePlace = false} = {}) {
    await map();
    if (await radio("Drive").isChecked() &&
      (await page.getByRole("slider", {name: "Drive time limit"}).getAttribute("aria-valuetext"))?.includes("Access standard") &&
      await radio("Who can reach a branch?").isChecked() &&
      await combo("People").inputValue() === "all_residents") {
      await select(combo("Branches that count"), network);
      if (!preservePlace) await closePlace();
    } else {
      await reset();
      await select(combo("Branches that count"), network);
    }
  }
  async function find(name) {
    await map();
    await click(ui.search, "Focus place search");
    if (await ui.search.inputValue()) {
      await press(ui.search, process.platform === "darwin" ? "Meta+a" : "Control+a", "Select existing search");
      await press(ui.search, "Backspace");
    }
    await ui.search.pressSequentially(name);
    act(`Type ${name}`, [...name].length);
    await click(ui.placeOption(name), `Open ${name}`);
    await place.waitFor({state: "visible"});
  }
  async function visibleClaim() {
    await frame(claim, "Scroll to headline");
    return text(claim);
  }
  async function openAbout() {
    await map();
    if (!await about.isVisible()) await click(button("About this map"), "About this map");
    await frame(about.getByRole("heading", {name: "About this map", exact: true}), "Scroll to definitions");
  }
  async function openSources() {
    if (!await sources.evaluate(element => element.open)) {
      await click(nav("Sources"), "Sources");
    }
    await frame(sources.getByText("Sources and assumptions", {exact: true}), "Scroll to sources");
  }
  async function shot(suffix = "") {
    const start = performance.now();
    await save(question, suffix);
    captureTime += performance.now() - start;
    captured = !suffix;
  }
  function partial(reason) { answerStatus = `Partial — ${reason}`; }
  function unavailable(reason) { answerStatus = `Cannot answer — ${reason}`; }
  async function population() {
    return text(place.getByText("Population", {exact: true}).locator("xpath=following-sibling::dd[1]"));
  }
  async function addScenario(action = "Test a new site") {
    await click(button(action), action);
    const card = whatif.getByRole("article").last();
    await card.getByRole("combobox", {name: "Action", exact: true}).waitFor();
    return card;
  }
  async function driveOutcome(card) {
    const table = card.getByRole("table", {name: "Scenario outcomes by travel mode"});
    const row = table.getByRole("row").filter({hasText: /^Drive/});
    await row.waitFor({state: "visible"});
    return (await row.getByRole("cell").allTextContents()).map(normalize);
  }

  const questions = {
    async 1() {
      await standard();
      return `${await visibleClaim()} (${await settings()}.)`;
    },
    async 2() {
      await standard({network: "Any bank or credit union"});
      const shown = await visibleClaim();
      const compare = shown.match(/Counting CPB branches only: ([\d,]+) beyond reach/i);
      const any = amount(await text(page.locator("#claim-number")));
      if (!compare || !Number.isFinite(any)) {
        partial("The visible claim does not give both network counts");
        return `${shown} (${await settings()}.)`;
      }
      return `${shown} The CPB-only gap exceeds the any-institution gap by ${format.format(amount(compare[1]) - any)}. (${await settings()}.)`;
    },
    async 3() {
      const answers = [];
      for (const name of ["Waiʻanae", "Waimānalo"]) {
        await find(name);
        const tract = await text(place.getByRole("heading", {name: /^Census tract/}));
        answers.push(`The tract selected for ${name} (${tract}) has an estimated population of ${await population()}`);
        if (name === "Waiʻanae") await shot("-Waiʻanae");
      }
      return `${answers.join(". ")}. These are tract populations. (${await settings()}.)`;
    },
    async 4() {
      await map();
      await setRadio("Who can reach a branch?");
      const note = page.getByText(/Blank land has no modeled population/);
      await frame(note, "Scroll to the legend note");
      return `${await text(note)} ${await text(page.getByText(/Paler: fewer people/))}. (${await settings()}.)`;
    },
    async 5() {
      await standard();
      const slider = page.getByRole("slider", {name: "Drive time limit"});
      const note = await slider.getAttribute("aria-describedby");
      assert.ok(note, "Drive slider has no explanation");
      const standardNote = await text(page.locator(`[id="${note}"]`));
      await frame(slider, "Scroll to the time slider");
      await dragSlider(page, slider, 15);
      act("Drag drive limit to 15 minutes");
      const answer = `${standardNote} At the longer cutoff, ${await visibleClaim()} (${await settings()}.)`;
      await shot();
      await reset();
      return answer;
    },
    async 6() {
      await standard();
      await setRadio("Bus");
      await select(combo("People"), "Residents age 65 and older", "Choose residents age 65 and older");
      const answer = `${await visibleClaim()} (${await settings()}.)`;
      await shot();
      await reset();
      return answer;
    },
    async 7() {
      await standard();
      if (await whatif.getByRole("article").count() >= 3) await clearScenarios();
      await click(nav("What-if"), "What-if");
      const card = await addScenario("Test closing a branch");
      const branches = card.getByRole("combobox", {name: "Branch to remove", exact: true});
      const label = normalize(await branches.getByRole("option", {name: /McCully/i}).first().textContent());
      await select(branches, label, "Select McCully Branch");
      const claim = card.locator(".scenario-claim");
      const sentence = await text(claim);
      const caveat = await text(whatif.locator("#scenario-unknown"));
      const table = card.getByRole("table", {name: "Scenario outcomes by travel mode"});
      const outcomes = await table.getByRole("row").filter({hasText: /^(Drive|Walk|Bus)/}).evaluateAll(rows => rows.map(row => ({
        mode: row.cells[0].innerText, loss: row.cells[1].innerText, noBranch: row.cells[2].innerText,
      })));
      const noBank = outcomes.map(row => `${row.mode} · ${row.noBranch}`);
      presenter = {outcomes, caveat};
      await frame(card.getByRole("heading", {name: /McCully/i}), "Scroll to the McCully result");
      return `${sentence} No bank left in reach: ${noBank.join(", ")}. ${caveat} (${await settings()}.)`;
    },
    async 8() {
      await standard();
      await clearScenarios();
      await click(nav("What-if"), "What-if");
      const candidates = [];
      for (const [name, optionName] of [["Nānākuli", /^Near Nānākuli\b/i],
        ["Waimānalo", /^Near Waim[aā]nalo\b/i]]) {
        const card = await addScenario();
        await click(card.getByText("Or pick from the list of modeled sites", {exact: true}), "Open modeled sites");
        const sites = card.getByRole("combobox", {name: /choose a modeled site from the list/i});
        const option = sites.getByRole("option", {name: optionName}).first();
        const label = await option.textContent();
        await select(sites, label, `Select the first planning point near ${name}`);
        await click(card.getByText("Or pick from the list of modeled sites", {exact: true}), "Close modeled sites");
        await card.getByRole("table", {name: "Scenario outcomes by travel mode"}).waitFor();
        const [gain, first] = await driveOutcome(card);
        candidates.push({name, gain, first});
      }
      const [winner, other] = candidates.toSorted((a, b) => amount(b.gain) - amount(a.gain));
      await frame(whatif.getByRole("table", {name: "Scenario outcomes by travel mode"}).first(), "Scroll to both result tables");
      const comparison = amount(winner.gain) === amount(other.gain)
        ? "The candidates tie on the estimated gain." : `The point near ${winner.name} ranks higher on modeled CPB access gained.`;
      const values = candidates.map(({name, gain, first}) =>
        `${name} shows ${gain} residents gaining CPB access and ${first} gaining their first branch`);
      const caveat = await text(whatif.locator("#scenario-unknown"));
      return `${values.join(". ")}. ${comparison} ${caveat} These exploratory points are block-group population centers without identified branch sites. (${await settings()}.)`;
    },
    async 9() {
      await standard();
      await setRadio("Which branch serves where?");
      await find("Kapolei");
      const canvas = page.locator("canvas.maplibregl-canvas");
      await frame(canvas, "Scroll to the map");
      const box = await canvas.boundingBox();
      await canvas.hover({position: {x: Math.floor(box.width / 2), y: Math.floor(box.height / 2)}});
      path.push("Point at the Kapolei map center");
      const popup = page.locator(".maplibregl-popup-content").first();
      if (await popup.isVisible()) {
        return `At the Kapolei search point, the map identifies ${await text(popup)}. Territory shows the nearest CPB branch for the location under the pointer. (${await settings()}.)`;
      }
      unavailable("No branch name appeared at the Kapolei search point");
      return `The territory view distinguishes areas that are beyond the time limit or have unknown routes. I cannot name a branch for this search point from the screen. (${await settings()}.)`;
    },
    async 10() {
      await standard({preservePlace: true});
      await click(nav("Who is within reach"), "Who is within reach");
      const row = representation.getByRole("row").filter({has: page.getByRole("rowheader", {name: /^Native Hawaiian alone\b/})});
      if (!await row.isVisible()) await click(button(/^Show all \d+ groups$/), "Show all groups");
      await frame(row, "Scroll to Native Hawaiian alone");
      const [ratio, interval] = await row.getByRole("cell").allTextContents();
      const interpretation = await text(row.getByRole("rowheader").locator("p"));
      return `For Native Hawaiian alone, the reach ratio is ${ratio}, with a survey range of ${interval}. ${interpretation} (${await settings()}.)`;
    },
    async 11() {
      await map();
      const deserts = page.getByRole("checkbox", {name: "Banking deserts (outline)", exact: true});
      if (!await deserts.isChecked()) await click(deserts, "Show banking deserts");
      await openAbout();
      const definition = about.getByText(/^See census tracts without a branch/);
      await frame(definition, "Scroll to the banking desert definition");
      return `${await text(definition)} ${await text(about.getByText(/^A dashed outline marks/))} Source is the ${await text(about.getByRole("link", {name: /Fed Communities Banking Deserts Dashboard/}))}. (${await settings()}.)`;
    },
    async 12() {
      await openSources();
      const definition = await text(sources.getByText(/^Reach estimates count bank and credit union branches/));
      return `${definition.match(/^.*?ATMs are excluded\./)?.[0] ?? definition} The current network is ${await combo("Branches that count").locator("option:checked").textContent()}. (${await settings()}.)`;
    },
    async 13() {
      await openSources();
      const entries = await sources.getByRole("listitem").allTextContents();
      const years = entries.find(value => /American Community Survey/i.test(value));
      const routeSources = entries.filter(value => /OpenStreetMap|TheBus/i.test(value));
      assert.ok(years && routeSources.length, "Missing source or vintage");
      const margin = await text(sources.getByText(/^± is the survey margin of error/));
      return `Population estimates use ${normalize(years)}. Routes use ${routeSources.map(normalize).join(" and ")}. ${margin} (${await settings()}.)`;
    },
    async 14() {
      await openSources();
      const note = await text(sources.getByText(/^Reach estimates count bank and credit union branches/));
      return `${note.match(/Drive times[^.]+\./)?.[0] ?? note} (${await settings()}.)`;
    },
    async 15() {
      await standard();
      await click(button("View as table"), "View as table");
      const rows = ranking.getByRole("row");
      await rows.nth(10).waitFor({state: "visible"});
      assert.equal(await rows.count(), 11, "Expected ten ranked areas and a header");
      await frame(ranking.getByRole("heading"), "Scroll to the top-ten list");
      const locations = [];
      for (const row of (await rows.all()).slice(1)) {
        const [, tract, name, count] = await row.getByRole("cell").allTextContents();
        locations.push(`${name === "—" ? tract : `${name} (${tract})`} ${count}`);
      }
      if (locations.some(value => value.startsWith("Census tract"))) partial("Some tracts have no place label");
      await button("Download top 10 as CSV").waitFor({state: "visible"});
      return `The top ten by estimated residents beyond reach are ${locations.join(", ")}. Unknown routes are separate. Choose Download top 10 as CSV. (${await settings()}.)`;
    },
    async 16() {
      const original = await settings();
      const tableWasOpen = await button("Back to the map").isVisible();
      const initialClaim = await text(gap);
      if (!await page.getByRole("region", {name: "Branch reach across Oʻahu", exact: true}).isVisible()) await map();
      await click(button("Copy map link"), "Copy map link");
      await page.getByText(/Map link copied|Copy the selected map link/).waitFor();
      const fallback = page.getByRole("textbox", {name: "Map link to copy"});
      const link = await fallback.isVisible() ? await fallback.inputValue() : await page.evaluate(() => navigator.clipboard.readText());
      const popupReady = context.waitForEvent("page");
      await page.evaluate(url => window.open(url, "_blank"), link);
      act("Open the link in a new window");
      const shared = await popupReady;
      try {
        await shared.waitForFunction(() => document.body.dataset.mapDrawn === "true");
        assert.equal(await text(shared.locator("#gap-claim")), initialClaim);
        assert.equal(await dashboard(shared).button("Back to the map").isVisible(), tableWasOpen);
        if (tableWasOpen) await dashboard(shared).ranking.getByRole("row").nth(10).waitFor();
        const originalContext = await text(page.locator("#visible-layers"));
        assert.equal(await text(shared.locator("#visible-layers")), originalContext);
        if (tableWasOpen) {
          assert.deepEqual(await dashboard(shared).ranking.getByRole("row").allTextContents(),
            await ranking.getByRole("row").allTextContents());
        }
        await save(question, "-reopened", shared);
      } finally {
        await shared.close();
      }
      return `This link reopens the checked map settings${tableWasOpen ? " and ranking" : ""}: ${link}. (${original}.)`;
    },
    async 17() {
      await openAbout();
      await openSources();
      return `I would compare definitions, the survey and routing sources, and the caveats in About this map and Sources and assumptions. (${await settings()}.)`;
    },
    async 18() {
      await standard();
      await find("Kalihi"); // Deliberately select the wrong place.
      const recover = button("Start over");
      await frame(recover, "Bring reset into view");
      const control = await text(recover);
      const cameraZoom = () => Number(new URL(page.url()).searchParams.get("camera")?.split(",").at(-1) ?? 0);
      const selectedZoom = cameraZoom();
      const before = actions;
      await click(recover, `Recover with ${control}`);
      if (actions - before !== 1 || await place.isVisible() || cameraZoom() >= selectedZoom) {
        partial("One reset did not restore the island view");
        return `I tried Start over. I would check the visible map before making another claim. (${await settings()}.)`;
      }
      const scenarioLeft = await page.getByText("Scenario sites", {exact: true}).isVisible();
      if (scenarioLeft) partial("Reset reopens the island view, but scenario markers remain");
      else presenter = {control};
      return `Start over clears the wrong tract and restores the island view in one action.${scenarioLeft ? " The scenario markers are still shown." : ""} (${await settings()}.)`;
    },
  };

  return async id => {
    question = id;
    path = [];
    actions = 0;
    answerStatus = "Answered";
    captured = false;
    captureTime = 0;
    presenter = undefined;
    started = performance.now();
    const answer = await questions[id]();
    const seconds = (performance.now() - started - captureTime) / 1000;
    if (!captured) await shot();
    const [maxActions, maxSeconds] = budgets.has(id) ? [3, 20] : [6, 45];
    return {id, path: path.join(" → ") || "Read the default headline", actions, seconds, maxActions, maxSeconds,
      within: actions <= maxActions && seconds <= maxSeconds, status: answerStatus, answer, presenter};
  };
}

const cell = value => String(value).replaceAll("|", "\\|");
function cribSheet(results, dataStatus) {
  const closure = results.find(row => row.id === 7 && row.presenter)?.presenter;
  const recovery = results.find(row => row.id === 18 && row.presenter)?.presenter;
  assert.ok(closure?.outcomes.length === 3, "Missing three-mode McCully outcomes for the presenter notes");
  assert.ok(recovery?.control, "Missing the one-click recovery for the presenter notes");
  const [drive, walk, bus] = closure.outcomes;
  const nearby = drive.mode === "Drive · 10 min" && amount(drive.loss) === 0 ? " Other CPB branches are close." : "";
  return [
    "# Presenter crib sheet",
    "",
    `Generated by ` + "`dashboard/tests/qa_drill.mjs`" + `. Board data status at capture was **${dataStatus}**.`,
    "",
    "## Presenter notes",
    "",
    `- **Q7 · Closing McCully Branch.** An estimated ${drive.loss} residents would lose CPB access (${drive.mode}).${nearby} The estimated losses are ${walk.loss} (${walk.mode}) and ${bus.loss} (${bus.mode}). ${closure.caveat}`,
    `- **Q18 · One-click recovery.** Use **${recovery.control}** to clear the wrong tract and return to the island view. The rehearsal action total includes deliberately opening the wrong tract.`,
    "",
    "Each path is the shortest observed path among the best available answers. A native menu selection counts as two actions. Typing counts by character. Recorded times are browser automation times and exclude spoken delivery.",
    "",
    "| Question | Path | What to say | Budget and availability |",
    "| --- | --- | --- | --- |",
    ...ordered.map(id => {
      const best = results.filter(row => row.id === id).sort((a, b) =>
        Number(b.status === "Answered") - Number(a.status === "Answered") ||
        a.actions - b.actions || a.seconds - b.seconds)[0];
      return `| Q${id} | ${cell(best.path)} | ${cell(best.answer)} | ${cell(best.status)}. ${best.actions}/${best.maxActions} actions, ${best.seconds.toFixed(2)}/${best.maxSeconds} s (${best.within ? "within" : "over"} budget). |`;
    }),
    "",
  ].join("\n");
}

async function main() {
  const url = new URL(process.argv[2] ?? defaultURL).href;
  const board = await readFile(new URL("../../docs/agents/BOARD.md", import.meta.url), "utf8");
  const dataStatus = board.match(/Data status: `([^`]+)`/)?.[1] ?? "unknown";
  const output = process.env.CPB_DRILL_OUTPUT || presentation;
  const browser = await launchChrome();
  const results = [];
  try {
    for (const viewport of [{width: 1920, height: 1080}, {width: 1280, height: 720}]) {
      const size = `${viewport.width}x${viewport.height}`;
      for (const [orderName, order] of [["ordered", ordered], ["shuffled", shuffled]]) {
        const folder = join(output, "drill", orderName === "ordered" ? "" : "shuffled");
        await mkdir(folder, {recursive: true});
        const context = await browser.newContext({viewport, permissions: ["clipboard-read", "clipboard-write"]});
        const errors = [];
        context.on("page", page => {
          page.on("pageerror", error => errors.push(error.message));
          page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
        });
        try {
          const page = await context.newPage();
          page.setDefaultTimeout(12_000);
          await openDashboard(page, url);
          await dismissGuide(page);
          const run = drill(page, context, (id, suffix, target = page) =>
            target.screenshot({path: join(folder, `Q${id}-${size}${suffix}.png`), timeout: 30_000}));
          for (const id of order) {
            try {
              const row = await run(id);
              assert.deepEqual(errors, [], "Browser errors");
              results.push({...row, viewport: size, order: orderName});
              console.log(`${size} ${orderName} Q${id} · ${row.actions}/${row.maxActions} actions · ${row.seconds.toFixed(2)}/${row.maxSeconds} s · ${row.status}`);
            } catch (error) {
              throw new Error(`${size} ${orderName} Q${id}: ${error.message}`, {cause: error});
            }
          }
        } finally {
          await context.close();
        }
      }
    }
    await writeFile(join(output, "crib_sheet.md"), cribSheet(results, dataStatus));
    await writeFile(join(output, "drill", "results.json"), JSON.stringify({dataStatus, results}, null, 2) + "\n");
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(error => { console.error(error.message); process.exitCode = 1; });
}
