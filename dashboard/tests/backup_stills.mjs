import assert from "node:assert/strict";
import {mkdir, readFile, writeFile} from "node:fs/promises";
import {join} from "node:path";
import {dashboard, defaultURL, dismissGuide, dragSlider, launchChrome, openDashboard, presentation} from "./qa_drill.mjs";

const stillSize = {width: 1920, height: 1080};
const folder = join(presentation, "backup");
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});

async function offlineContext(browser, viewport, scale, blocked) {
  const context = await browser.newContext({viewport, deviceScaleFactor: scale, serviceWorkers: "block"});
  const onLoopback = address => new URL(address).hostname === "127.0.0.1";
  await context.route("**/*", route => {
    const request = route.request();
    if (onLoopback(request.url())) return route.continue();
    blocked.add(`${request.resourceType()}: ${request.url()}`);
    return route.abort();
  });
  await context.routeWebSocket("**/*", route => {
    if (onLoopback(route.url())) route.connectToServer();
    else {
      blocked.add(`websocket: ${route.url()}`);
      route.close();
    }
  });
  return context;
}

function readErrors(page) {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => {
    if (message.type() === "error") errors.push(message.text());
  });
  return errors;
}

async function findPlace(ui, name) {
  await ui.search.fill(name);
  await ui.placeOption(name).click();
  await ui.place.getByRole("heading", {name: "Place card", exact: true}).waitFor({state: "visible"});
}

async function startScenario(ui, label = "Test a new site") {
  await ui.nav("What-if").click();
  await ui.button(label).click();
  const card = ui.whatif.getByRole("article").last();
  await card.getByRole("combobox", {name: "Action", exact: true}).waitFor();
  return card;
}

async function addPin(ui) {
  await findPlace(ui, "Nānākuli");
  await ui.button("Clear selection").click();
  const card = await startScenario(ui);
  await card.getByRole("button", {name: "Drop a pin on the map", exact: true}).click();
  await ui.button("Place pin at map center").click();
  const heading = card.locator(".scenario-result").getByRole("heading", {level: 4});
  await heading.first().waitFor({state: "visible"});
  assert.match(await heading.first().innerText(), /\bnear Nānākuli\b/i);
  return card;
}

function expectedHeadline(summary, mode) {
  const index = Object.fromEntries(summary.curve_columns.map((column, position) => [column, position]));
  const row = summary.curves[`${mode}/cpb`].find(item =>
    item[index.group] === "all_residents" && item[index.minutes] === summary.standards[mode]);
  assert.ok(row, `No default ${mode} row in the served summary`);
  return number.format(row[index.group_total] - row[index.group_reached] - row[index.group_unknown_routing]);
}

async function smoke(page, url) {
  const errors = readErrors(page);
  const ui = dashboard(page);
  const claimNumber = page.locator("#claim-number");
  await openDashboard(page, url);
  await dismissGuide(page);
  assert.deepEqual(errors, [], "Browser errors loading the offline map");
  const summary = await page.evaluate(async () => {
    const response = await fetch(new URL("data/summary.json", document.baseURI));
    if (!response.ok) throw new Error(`Could not read summary.json: HTTP ${response.status}`);
    return response.json();
  });
  assert.equal(await claimNumber.innerText(), expectedHeadline(summary, "drive"));
  await findPlace(ui, "Waiʻanae");
  await ui.button("Clear selection").click();
  await addPin(ui);
  const filters = ui.button("Map filters");
  if (await filters.isVisible() && await filters.getAttribute("aria-expanded") === "false") await filters.click();
  let previous;
  for (const mode of ["Drive", "Walk", "Bus"]) {
    await ui.radio(mode).check();
    const actual = await claimNumber.innerText();
    assert.equal(actual, expectedHeadline(summary, mode.toLowerCase()));
    assert.notEqual(actual, previous, `The headline did not change after switching to ${mode}`);
    previous = actual;
  }
  assert.deepEqual(errors, [], "Browser errors running the offline smoke steps");
}

async function steadyFrame(page, name, anchor) {
  if (anchor) await anchor.evaluate(element => element.scrollIntoView({block: "start"}));
  // Give queued map source updates time to finish, then require two identical frames.
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await page.locator("#map-message").waitFor({state: "hidden"});
  const deadline = performance.now() + 8000;
  let previous;
  while (performance.now() < deadline) {
    const png = await page.screenshot({animations: "disabled"});
    if (png.equals(previous ?? Buffer.alloc(0))) {
      await writeFile(join(folder, name + ".png"), png);
      console.log(`Saved ${name}.png`);
      return;
    }
    previous = png;
  }
  throw new Error(`${name}: the viewport did not stabilize for a screenshot`);
}

async function stills(page, url) {
  const errors = readErrors(page);
  const ui = dashboard(page);
  const mapHeading = ui.claim;
  const mapShot = name => steadyFrame(page, name,
    page.getByRole("region", {name: "Branch reach across Oʻahu", exact: true}));
  const reset = () => ui.button("Start over").click();
  await openDashboard(page, url);
  await dismissGuide(page);
  await steadyFrame(page, "01-headline");
  await ui.combo("Branches that count").selectOption({label: "Any bank or credit union"});
  await mapShot("02-any-bank");
  await reset();
  await ui.radio("Walk").check();
  const walk = page.getByRole("slider", {name: "Walk time limit"});
  if (await walk.inputValue() !== "15") await dragSlider(page, walk, 15);
  await mapShot("03-walk-15-min");
  await reset();
  await ui.radio("Bus").check();
  await ui.combo("People").selectOption({label: "Residents age 65 and older"});
  await mapShot("04-bus-65-plus");
  await reset();
  await ui.radio("Where is need highest?").check();
  await mapShot("05-need");
  await ui.radio("Which branch serves where?").check();
  await mapShot("06-territory");
  await reset();

  const closure = await startScenario(ui, "Test closing a branch");
  const branches = closure.getByRole("combobox", {name: "Branch to remove", exact: true});
  const branch = await branches.getByRole("option", {name: /McCully/i}).first().textContent();
  await branches.selectOption({label: branch});
  await closure.locator(".scenario-claim").waitFor({state: "visible"});
  await steadyFrame(page, "07-mccully-removal", closure.getByRole("heading", {name: /McCully/i}));
  await ui.button("Clear all scenarios").click();
  const pin = await addPin(ui);
  await steadyFrame(page, "08-pin-drop", pin.getByRole("heading", {name: /New branch at the pin/}));
  await ui.button("Clear all scenarios").click();
  await reset();
  await ui.button("View as table").click();
  await ui.ranking.getByRole("row").nth(10).waitFor({state: "visible"});
  await steadyFrame(page, "09-top-10", ui.ranking.getByRole("heading"));
  await mapHeading.waitFor({state: "visible"});
  assert.deepEqual(errors, [], "Browser errors capturing the backup stills");
}

async function main() {
  const url = new URL(process.argv[2] ?? defaultURL);
  assert.equal(url.hostname, "127.0.0.1", "Use a loopback URL with 127.0.0.1 for the offline check");
  const board = await readFile(new URL("../../docs/agents/BOARD.md", import.meta.url), "utf8");
  const dataStatus = board.match(/Data status: `([^`]+)`/)?.[1] ?? "unknown";
  const blocked = new Set();
  const smokeViewports = [];
  const browser = await launchChrome();
  await mkdir(folder, {recursive: true});
  try {
    for (const [viewport, scale] of [[{width: 1093, height: 614}, 1.25], [stillSize, 1]]) {
      const context = await offlineContext(browser, viewport, scale, blocked);
      try {
        await smoke(await context.newPage(), url.href);
        const label = `${viewport.width}×${viewport.height} @${scale}×`;
        smokeViewports.push(label);
        console.log(`Offline C-1 steps passed at ${label}`);
      } finally {
        await context.close();
      }
    }
    const context = await offlineContext(browser, stillSize, 1, blocked);
    try {
      await stills(await context.newPage(), url.href);
    } finally {
      await context.close();
    }
    await writeFile(join(folder, "offline-proof.json"), JSON.stringify({
      url: url.href, dataStatus, smokeViewports, blockedRequests: [...blocked].sort(),
    }, null, 2) + "\n");
  } finally {
    console.log(blocked.size ? `Blocked requests:\n${[...blocked].sort().join("\n")}` : "Blocked non-loopback requests: none");
    await browser.close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
