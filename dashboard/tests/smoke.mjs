import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {homedir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";

const viewports = [
  {width: 1093, height: 614, scale: 1.25},
  {width: 1920, height: 1080, scale: 1},
];
const modes = ["Drive", "Walk", "Bus"];
const timeout = 20_000;
const integers = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});

function expectedHeadline(summary, mode, minutes = summary.standards[mode]) {
  const columns = summary.curve_columns;
  const values = summary.curves[`${mode}/cpb`].find(row =>
    row[columns.indexOf("group")] === "all_residents" && row[columns.indexOf("minutes")] === minutes);
  assert.ok(values, `No CPB all-residents estimate for ${mode} at ${minutes} minutes`);
  const [total, reached, unknown] = ["group_total", "group_reached", "group_unknown_routing"]
    .map(column => values[columns.indexOf(column)]);
  assert.ok([total, reached, unknown].every(Number.isFinite), `Incomplete ${mode} estimate in summary.json`);
  return integers.format(total - reached - unknown);
}

async function runViewport(browser, url, summary, {width, height, scale}) {
  const label = `${width}×${height} @${scale}x`;
  const page = await browser.newPage({viewport: {width, height}, deviceScaleFactor: scale});
  page.setDefaultTimeout(timeout);
  const errors = [];
  page.on("console", message => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", error => errors.push(error.message));

  async function step(name, action) {
    try {
      await action();
      assert.deepEqual(errors, [], "Browser errors");
      console.log(`PASS [${label}] ${name}`);
    } catch (error) {
      const browserErrors = errors.length ? `\nBrowser errors: ${errors.join("\n")}` : "";
      throw new Error(`[${label}] ${name}\n${error.message}${browserErrors}`, {cause: error});
    }
  }

  const headline = page.locator("#claim-number");
  const search = page.getByRole("searchbox", {name: "Find a place or branch"});
  const matches = page.locator("#place-matches").getByRole("button");
  const modeControl = mode => page.getByRole("radio", {name: mode, exact: true});

  try {
    await step("1. Load the dashboard and draw the map", async () => {
      const response = await page.goto(url, {timeout});
      assert.ok(response?.ok(), `Dashboard returned HTTP ${response?.status() ?? "unknown"}`);
      await page.waitForFunction(() => document.body.dataset.mapDrawn === "true");
    });

    await step("First visit. Dismiss the guide and check that it stays hidden", async () => {
      const guide = page.getByRole("complementary", {name: "Try these"});
      if (new URL(url).search || new URL(url).hash === "#access-map") {
        assert.equal(await guide.isVisible(), false, "A shared view opened the welcome guide");
        return;
      }
      await guide.waitFor({state: "visible"});
      await guide.getByRole("button", {name: "Got it", exact: true}).click();
      await page.reload({timeout});
      await page.waitForFunction(() => document.body.dataset.mapDrawn === "true");
      assert.equal(await guide.isVisible(), false, "The guide reopened after dismissal and reload");
    });

    await step("2. Match the default headline to summary.json", async () => {
      assert.ok(await modeControl("Drive").isChecked(), "Expected Drive to be selected on load");
      assert.equal(await page.locator("#network").inputValue(), "cpb");
      assert.equal(await page.locator("#group").inputValue(), "all_residents");
      assert.equal(await headline.innerText(), expectedHeadline(summary, "drive"));
    });

    await step("Tour. Verify all five stops and return to the original settings", async () => {
      const button = name => page.getByRole("button", {name, exact: true});
      const tour = page.getByRole("complementary", {name: "Dashboard tour"});
      const progress = tour.locator("#tour-progress");
      await modeControl("Walk").check();
      const initialUrl = page.url();
      await button("How to use").click();
      await button("New here? Take the 1-minute tour.").click();
      await tour.getByText(/Today: .*10-minute drive/).waitFor();
      assert.equal(await progress.innerText(), "1 of 5");
      assert.ok(await modeControl("Drive").isChecked());
      assert.equal(await headline.innerText(), expectedHeadline(summary, "drive", 10));
      await page.keyboard.press("ArrowRight");
      await tour.getByText(/By bus the gap is wider: .*30 minutes/).waitFor();
      assert.equal(await progress.innerText(), "2 of 5");
      assert.ok(await modeControl("Bus").isChecked());
      assert.ok(!await page.locator("#gaps-only").isChecked());
      assert.equal(await headline.innerText(), expectedHeadline(summary, "bus", 30));
      await tour.getByRole("button", {name: "Next", exact: true}).click();
      await page.locator("#representation").getByRole("complementary", {name: "Dashboard tour"}).waitFor();
      assert.equal(await progress.innerText(), "3 of 5");
      assert.ok(await modeControl("Bus").isChecked());
      assert.equal(await page.locator("#time-bus").inputValue(), "30");
      await page.keyboard.press("ArrowRight");
      await tour.getByText(/Closing (it|McCully Branch) would cost .* residents walking access/).waitFor();
      assert.equal(await progress.innerText(), "4 of 5");
      assert.ok(await modeControl("Walk").isChecked());
      assert.equal(await page.locator("#time-walk").inputValue(), "15");
      assert.match(await page.locator("#place-content").innerText(), /McCully Branch is in this tract/);
      assert.match(await page.locator("#scenario-impact-text").innerText(), /^−[\d,]+ ± [\d,]+ residents/);
      await page.keyboard.press("ArrowRight");
      await tour.getByText(/A branch on the Waiʻanae coast would bring/).waitFor();
      assert.equal(await progress.innerText(), "5 of 5");
      assert.ok(await modeControl("Drive").isChecked());
      const gain = await page.locator("#best-sites-rows .site-gain").first().textContent();
      assert.match(await page.locator("#scenario-impact-text").innerText(), new RegExp(gain.replace(/[+]/g, "\\+")));
      await page.keyboard.press("ArrowLeft");
      await tour.getByText(/Closing (it|McCully Branch) would cost/).waitFor();
      assert.equal(await progress.innerText(), "4 of 5");
      await tour.getByRole("button", {name: "Close", exact: true}).click();
      await tour.waitFor({state: "hidden"});
      assert.ok(await modeControl("Walk").isChecked());
      assert.equal(page.url(), initialUrl, "The tour changed the original shared URL");
      assert.equal(await page.locator("#scenario-grid article").count(), 0, "Tour scenarios leaked into the prior view");
      await button("Start over").click();
    });

    await step("3. Search Waiʻanae and open the first result", async () => {
      await search.fill("Waiʻanae");
      await matches.first().click();
      const heading = page.getByRole("heading", {name: "Place card", exact: true});
      await heading.waitFor({state: "visible"});
      assert.notEqual(await page.locator("#tract").inputValue(), "", "The drawer has no selected tract");
      await page.getByRole("button", {name: "Clear selection", exact: true}).click();
    });

    await step("4. Drop a What-if pin near Nānākuli", async () => {
      // Use place search to center the map without viewport-specific click coordinates.
      await search.fill("Nānākuli");
      await page.locator("#place-matches").getByRole("button", {name: /^Nānākuli\b/i}).first().click();
      await page.getByRole("button", {name: "Clear selection", exact: true}).click();
      await page.getByRole("button", {name: "Test a new site", exact: true}).click();
      await page.getByRole("button", {name: "Drop a pin on the map", exact: true}).click();
      await page.getByRole("button", {name: "Place pin at map center", exact: true}).click();
      const result = page.locator(".scenario-result").getByRole("heading", {level: 4}).first();
      await result.waitFor({state: "visible"});
      assert.match(await result.innerText(), /\bnear Nānākuli\b/i);
    });

    await step("5. Switch Drive → Walk → Bus and check the headline", async () => {
      const filters = page.getByRole("button", {name: "Map filters", exact: true});
      if (await filters.isVisible() && await filters.getAttribute("aria-expanded") === "false") {
        await filters.click();
      }
      let previous;
      for (const mode of modes) {
        await modeControl(mode).check();
        const actual = await headline.innerText();
        assert.equal(actual, expectedHeadline(summary, mode.toLowerCase()), `${mode} headline`);
        assert.notEqual(actual, previous, `The headline stayed the same after switching to ${mode}`);
        previous = actual;
      }
    });

    await step("Ranked sites. Load row 1 and match its gain to the map banner", async () => {
      await page.locator("#whatif-nav").click();
      const first = page.locator("#best-sites-rows button").first();
      const gain = await first.locator(".site-gain").innerText();
      assert.ok(Number(gain.match(/\+([\d,]+)/)?.[1].replaceAll(",", "")) > 0);
      await first.click();
      await page.waitForFunction(gain => document.getElementById("scenario-impact-text").textContent.includes(gain), gain);
      assert.ok(await modeControl("Drive").isChecked());
      assert.equal(await page.locator("#time-drive").inputValue(), "10");
    });
  } finally {
    await page.close();
  }
}

async function main() {
  const url = new URL(process.argv[2] ?? "http://127.0.0.1:8765/").href;
  const summary = JSON.parse(await readFile(new URL("../data/summary.json", import.meta.url), "utf8"));
  const playwright = join(homedir(), ".bun/install/cache/playwright-core@1.58.2@@@1/index.mjs");
  const {chromium} = await import(pathToFileURL(playwright).href);
  const browser = await chromium.launch({
    executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"],
  });
  try {
    for (const viewport of viewports) {
      try {
        await runViewport(browser, url, summary, viewport);
      } catch (error) {
        console.error(`FAIL ${error.message}`);
        process.exitCode = 1;
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(`FAIL smoke test setup or browser cleanup\n${error.message}`);
  process.exitCode = 1;
});
