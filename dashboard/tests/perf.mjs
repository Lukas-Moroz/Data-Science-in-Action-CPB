import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {dashboard, defaultURL, dismissGuide, dragSlider, launchChrome, openDashboard} from "./qa_drill.mjs";

const viewport = {width: 1093, height: 614};
const deviceScaleFactor = 1.25;
const cpuRate = 4;
const repetitions = 5;
// Match the Chrome DevTools Fast 4G preset, including its emulation adjustments.
const fast4G = {
  offline: false,
  latency: 60 * 2.75,
  downloadThroughput: 9_000_000 / 8 * 0.9,
  uploadThroughput: 1_500_000 / 8 * 0.9,
  connectionType: "cellular4g",
};
const idleMark = "cpb-perf-map-idle";
const inputMark = "cpb-perf-input";
const budgetMs = 1000;

async function probeMap(page, client) {
  // Inspect the existing instance and listen to its idle event without modifying the module or prototype.
  const objectGroup = "cpb-perf";
  const {result: prototype} = await client.send("Runtime.evaluate", {
    expression: 'import(new URL("vendor/maplibre-gl.mjs", document.baseURI)).then(({Map}) => Map.prototype)',
    awaitPromise: true, objectGroup,
  });
  assert.ok(prototype.objectId, "Could not inspect MapLibre Map.prototype");
  const {objects} = await client.send("Runtime.queryObjects", {prototypeObjectId: prototype.objectId, objectGroup});
  const {result} = await client.send("Runtime.callFunctionOn", {
    objectId: objects.objectId,
    functionDeclaration: `function(idle, input) {
      const map = this.find(candidate => candidate.getContainer().id === "map");
      if (!map) return false;
      map.on("idle", () => performance.mark(idle));
      document.addEventListener("input", () => performance.mark(input), {capture: true});
      return true;
    }`,
    arguments: [{value: idleMark}, {value: inputMark}],
    returnByValue: true,
  });
  assert.equal(result.value, true, "Could not attach the map idle timing probe");
  await client.send("Runtime.releaseObjectGroup", {objectGroup});
  return async action => {
    const start = await page.evaluate(() => performance.now());
    await action();
    await page.waitForFunction(({idle, input, start}) => {
      const lastInput = performance.getEntriesByName(input).at(-1)?.startTime ?? start;
      return (performance.getEntriesByName(idle).at(-1)?.startTime ?? 0) >= Math.max(lastInput, start);
    }, {idle: idleMark, input: inputMark, start});
  };
}

async function time(action) {
  const start = performance.now();
  await action();
  return performance.now() - start;
}

const paint = page => page.evaluate(() =>
  new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));

function durations(page) {
  return page.evaluate(() => {
    const navigation = performance.getEntriesByType("navigation")[0];
    const map = performance.getEntriesByName("access-map-drawn")[0];
    const resources = performance.getEntriesByType("resource")
      .filter(entry => entry.transferSize > 0 && entry.responseEnd <= map.startTime)
      .map(entry => ({
        path: new URL(entry.name).pathname,
        transferBytes: entry.transferSize,
        encodedBytes: entry.encodedBodySize,
        decodedBytes: entry.decodedBodySize,
        ms: Math.round(entry.duration),
        completedAtMs: Math.round(entry.responseEnd),
      }));
    return {
      mapDrawnMs: Math.round(map.startTime),
      headlineMs: Math.round(performance.getEntriesByName("cpb-perf-headline").at(0)?.startTime ?? 0),
      documentResponseMs: Math.round(navigation.responseEnd),
      initialTransferBytes: resources.reduce((sum, item) => sum + item.transferBytes, navigation.transferSize),
      compressedTransferBytes: resources.reduce((sum, item) =>
        sum + (item.encodedBytes < item.decodedBytes ? item.transferBytes : 0),
      navigation.encodedBodySize < navigation.decodedBodySize ? navigation.transferSize : 0),
      largest: resources.sort((a, b) => b.transferBytes - a.transferBytes).slice(0, 5),
    };
  });
}

async function measure(browser, url, {coldOnly, networkThrottle}) {
  const context = await browser.newContext({viewport, deviceScaleFactor, serviceWorkers: "block"});
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(60_000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
    const client = await context.newCDPSession(page);
    await client.send("Emulation.setCPUThrottlingRate", {rate: cpuRate});
    await client.send("Network.enable");
    await client.send("Network.setCacheDisabled", {cacheDisabled: true});
    if (networkThrottle) await client.send("Network.emulateNetworkConditions", fast4G);
    await page.addInitScript(() => {
      const observer = new MutationObserver(() => {
        const headline = document.getElementById("claim-number");
        if (!headline?.textContent || !headline.getClientRects().length) return;
        performance.mark("cpb-perf-headline");
        observer.disconnect();
      });
      observer.observe(document, {subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"]});
    });

    const cold = await time(() => openDashboard(page, url));
    const loadDetails = await durations(page);
    if (coldOnly) {
      assert.deepEqual(errors, [], "Browser errors during cold load");
      return {cold, loadDetails};
    }
    await dismissGuide(page);
    const render = await probeMap(page, client);
    const ui = dashboard(page);
    const headline = page.locator("#claim-number");
    const drive = ui.radio("Drive");
    assert.equal(await drive.isChecked(), true, "Expected the default Drive view");
    const walk = ui.radio("Walk");
    const bus = ui.radio("Bus");
    await walk.scrollIntoViewIfNeeded();
    let prior = await headline.innerText();
    const modes = await time(async () => {
      for (const mode of [walk, bus]) {
        await render(() => mode.check());
        const current = await headline.innerText();
        assert.notEqual(current, prior, "Mode switch did not change the headline");
        prior = current;
      }
    });

    await render(() => drive.check());
    const slider = page.getByRole("slider", {name: "Drive time limit"});
    await slider.scrollIntoViewIfNeeded();
    assert.equal(await slider.inputValue(), "10", "Expected the requested 10-minute starting cutoff");
    const drag = await time(() => render(() => dragSlider(page, slider, 30)));

    await ui.button("Start over").click();
    await ui.search.fill("Nānākuli");
    await ui.placeOption("Nānākuli").click();
    await ui.button("Clear selection").click();
    await ui.nav("What-if").scrollIntoViewIfNeeded();
    const whatif = await time(async () => {
      await ui.nav("What-if").click();
      await ui.button("Test a new site").click();
      await ui.button("Drop a pin on the map").click();
      await ui.button("Place pin at map center").click();
      const heading = ui.whatif.getByRole("heading", {name: /New branch at the pin.*near Nānākuli/});
      await heading.waitFor({state: "visible"});
      await ui.whatif.locator(".scenario-claim").waitFor({state: "visible"});
      await paint(page);
    });

    await ui.button("Clear all scenarios").click();
    await ui.button("Start over").click();
    const tableButton = ui.button("View as table");
    await tableButton.scrollIntoViewIfNeeded();
    const table = await time(async () => {
      await tableButton.click();
      await ui.ranking.getByRole("row").nth(10).waitFor({state: "visible"});
      await paint(page);
    });
    assert.deepEqual(errors, [], "Browser errors under throttling");
    return {cold, modes, drag, whatif, table, loadDetails};
  } finally {
    await context.close();
  }
}

async function main() {
  const args = process.argv.slice(2);
  const url = new URL(args.find(arg => !arg.startsWith("--")) ?? defaultURL).href;
  const coldOnly = args.includes("--cold-only");
  const networkThrottle = args.includes("--no-network-throttle") ? null : fast4G;
  const board = await readFile(new URL("../../docs/agents/BOARD.md", import.meta.url), "utf8");
  const dataStatus = board.match(/Data status: `([^`]+)`/)?.[1] ?? "unknown";
  const browser = await launchChrome();
  const runs = [];
  try {
    for (let run = 1; run <= repetitions; run++) {
      try {
        const result = await measure(browser, url, {coldOnly, networkThrottle});
        runs.push(result);
        const labels = {cold: "load", modes: "modes", drag: "drag", whatif: "What-if", table: "table"};
        console.error(`Run ${run}/${repetitions}: ${Object.entries(labels).filter(([name]) => name in result)
          .map(([name, label]) => `${label} ${(result[name] / 1000).toFixed(2)} s`).join(", ")}`);
      } catch (error) {
        throw new Error(`Run ${run}/${repetitions}: ${error.message}`, {cause: error});
      }
    }
    const metrics = (coldOnly ? ["cold"] : ["cold", "modes", "drag", "whatif", "table"]).map(name => {
      const median = runs.map(run => run[name]).sort((a, b) => a - b)[Math.floor(repetitions / 2)];
      return {name, medianMs: Math.round(median), overBudget: median > budgetMs};
    });
    console.log(JSON.stringify({url, dataStatus, browser: browser.version(), platform: process.platform,
      viewport, deviceScaleFactor, cpuRate, fast4G: networkThrottle, budgetMs, metrics, runs}, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
