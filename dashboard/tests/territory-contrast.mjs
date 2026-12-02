// Run with headless Chrome after installing Playwright. Set PLAYWRIGHT_MODULE
// to load an existing playwright-core installation and CHROME_PATH if needed.
// An optional first argument writes the verified 1× screenshot to that path.
import assert from "node:assert/strict";
import {once} from "node:events";
import {readFile, writeFile} from "node:fs/promises";
import {createServer} from "node:http";
import {extname, resolve, sep} from "node:path";
import {fileURLToPath} from "node:url";

const {chromium} = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
const dashboard = fileURLToPath(new URL("../", import.meta.url));
const types = {".html": "text/html", ".mjs": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".geojson": "application/geo+json"};
const server = createServer(async (request, response) => {
  try {
    const {pathname} = new URL(request.url, "http://127.0.0.1");
    const path = resolve(dashboard, "." + decodeURIComponent(pathname === "/" ? "/index.html" : pathname));
    if (!path.startsWith(resolve(dashboard) + sep)) throw new Error("Outside the dashboard");
    const body = await readFile(path);
    response.writeHead(200, {"Content-Type": types[extname(path)] ?? "application/octet-stream"}).end(body);
  } catch {
    response.writeHead(404).end();
  }
});

function settleMap() {
  return new Promise((resolve, reject) => {
    const map = globalThis.contrastMap;
    const timeout = setTimeout(() => reject(new Error("The territory map did not settle")), 15000);
    map.once("idle", () => {
      clearTimeout(timeout);
      resolve();
    });
    map.triggerRepaint();
  });
}

async function checkContrast(page, url, scale) {
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(url);
  await page.waitForFunction(() => document.body.dataset.mapDrawn === "true");
  await page.evaluate(async () => {
    const {Map} = await import("/vendor/maplibre-gl.mjs");
    const getSource = Map.prototype.getSource;
    Map.prototype.getSource = function (id) {
      if (id === "territory") globalThis.contrastMap = this;
      return getSource.call(this, id);
    };
  });
  await page.getByLabel("Branch territory", {exact: true}).check();
  await page.waitForFunction(() => globalThis.contrastMap?.queryRenderedFeatures({layers: ["territory-label"]}).length > 0);
  await page.evaluate(settleMap);
  const labels = await page.evaluate(() => {
    const map = globalThis.contrastMap;
    const canvas = map.getCanvas().getBoundingClientRect();
    const visible = new Map();
    for (const feature of map.queryRenderedFeatures({layers: ["territory-label"]})) {
      const {branch, name} = feature.properties;
      const {data, pixelRatio} = map.getImage("territory-label-" + branch);
      const center = map.project(feature.geometry.coordinates);
      visible.set(branch, {name, x: center.x + canvas.left + scrollX, y: center.y + canvas.top + scrollY,
        width: data.width / pixelRatio, height: data.height / pixelRatio, pixelRatio});
    }
    return [...visible.values()];
  });
  if (!labels.some(label => label.name === "Kāneʻohe Branch")) {
    const diagnostics = await page.evaluate(() => {
      const map = globalThis.contrastMap;
      const feature = map.querySourceFeatures("territory").find(({properties}) =>
        properties.kind === "label" && properties.mode === "drive" && properties.name === "Kāneʻohe Branch");
      const {data, pixelRatio} = map.getImage("territory-label-" + feature.properties.branch);
      return {width: data.width / pixelRatio, filter: map.getFilter("territory-label"), zoom: map.getZoom()};
    });
    assert.fail("The Kāneʻohe label must be visible at the preview size. " + JSON.stringify(diagnostics));
  }
  const screenshot = await page.screenshot({fullPage: true, animations: "disabled"});
  await page.evaluate(() => globalThis.contrastMap.setLayoutProperty("territory-label", "visibility", "none"));
  await page.evaluate(settleMap);
  const reference = await page.screenshot({fullPage: true, animations: "disabled"});
  await page.evaluate(() => {
    const map = globalThis.contrastMap;
    for (const {id, type} of map.getStyle().layers) {
      if (type === "symbol" || type === "line" || id === "deserts") map.setLayoutProperty(id, "visibility", "none");
    }
  });
  await page.evaluate(settleMap);
  const fills = await page.screenshot({fullPage: true, animations: "disabled"});
  assert.deepEqual(errors, []);

  const measurements = await page.evaluate(async ({labels, scale, screenshot, reference, fills}) => {
    async function decode(base64) {
      const image = new Image();
      image.src = "data:image/png;base64," + base64;
      await image.decode();
      const canvas = new OffscreenCanvas(image.width, image.height);
      const context = canvas.getContext("2d");
      context.drawImage(image, 0, 0);
      return context.getImageData(0, 0, image.width, image.height);
    }
    const [foreground, background, fillOnly] = await Promise.all([decode(screenshot), decode(reference), decode(fills)]);
    if ([background, fillOnly].some(frame => frame.width !== foreground.width || frame.height !== foreground.height))
      throw new Error("Screenshot sizes differ");
    const {width, height} = foreground;
    const rgb = ({data}, x, y) => Array.from(data.subarray(4 * (y * width + x), 4 * (y * width + x) + 3));
    const linear = Array.from({length: 256}, (_, i) => {
      const channel = i / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
    const luminance = ([r, g, b]) => 0.2126 * linear[r] + 0.7152 * linear[g] + 0.0722 * linear[b];

    return labels.map(label => {
      const {name, x, y, pixelRatio} = label;
      const left = Math.max(0, Math.floor((x - label.width / 2 - 2) * scale));
      const right = Math.min(width, Math.ceil((x + label.width / 2 + 2) * scale));
      const top = Math.max(0, Math.floor((y - label.height / 2 - 2) * scale));
      const bottom = Math.min(height, Math.ceil((y + label.height / 2 + 2) * scale));
      let darkest = Infinity, samples = [];
      for (let row = top; row < bottom; row++) {
        for (let col = left; col < right; col++) {
          const ink = rgb(foreground, col, row);
          const shade = luminance(ink);
          // Pixels unchanged from the reference belong to the map, not the text.
          if (shade > darkest || shade >= luminance(rgb(background, col, row))) continue;
          if (shade < darkest) {
            darkest = shade;
            samples = [];
          }
          samples.push({ink, col, row});
        }
      }
      let result = {name, pixelRatio, contrast: 0};
      for (const {ink, col, row} of samples) {
        // Sample the actual map fill beneath each darkest stroke pixel with
        // pins, outlines and hatching hidden in the fill-only control.
        const fill = rgb(fillOnly, col, row);
        const contrast = (luminance(fill) + 0.05) / (darkest + 0.05);
        if (!result.ink || contrast < result.contrast) result = {name, pixelRatio, ink, fill, contrast};
      }
      return result;
    });
  }, {labels, scale, screenshot: screenshot.toString("base64"), reference: reference.toString("base64"),
    fills: fills.toString("base64")});
  return {screenshot, measurements};
}

server.listen(0, "127.0.0.1");
try {
  await once(server, "listening");
  const url = "http://127.0.0.1:" + server.address().port;
  const browser = await chromium.launch(process.env.CHROME_PATH
    ? {executablePath: process.env.CHROME_PATH} : {channel: "chrome"});
  try {
    let preview;
    for (const scale of [1, 2]) {
      const page = await browser.newPage({viewport: {width: 1500, height: 1020}, deviceScaleFactor: scale});
      const {screenshot, measurements} = await checkContrast(page, url, scale);
      await page.close();
      console.log(JSON.stringify({scale, measurements}, null, 2));
      for (const {name, pixelRatio, contrast} of measurements) {
        assert.ok(contrast >= 4.5, name + " at " + scale + "× has " + contrast.toFixed(2) + ":1 contrast");
        assert.equal(pixelRatio, scale, name + " image and display pixel ratios differ");
      }
      if (scale === 1) preview = screenshot;
    }
    if (process.argv[2]) await writeFile(process.argv[2], preview);
  } finally {
    await browser.close();
  }
} finally {
  await new Promise(resolve => server.close(resolve));
}
