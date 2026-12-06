import * as maplibre from "./vendor/maplibre-gl.mjs";
import {dotStatus, needScore, reachMinute} from "./model.mjs";
import {optionsForBlock, scenarioSiteTitle, territoryLabelFits, TIME_TICKS} from "./whatif-model.mjs";

export const dotStyles = {
  reached: {color: "#006fa6", shape: "circle"},
  alternate: {color: "#4c5362", shape: "ring"},
  outside: {color: "#ac4b10", shape: "square"},
  unknown: {color: "#591e58", shape: "cross"},
};
export const desertStyle = {color: "#303735", shape: "hatch"};
export const optionStyles = [
  {color: "#89a7bc", shape: "ring"}, {color: "#58839f", shape: "circle"},
  {color: "#345e82", shape: "circle"}, {color: "#173955", shape: "circle"},
];
export const scenarioStyles = {
  existing_site: {color: "#006884", shape: "diamond"},
  exploratory: {color: "#713e95", shape: "triangle"},
  remove: {color: "#a3314d", shape: "cross"},
};
export const institutions = {
  cpb_branch: {label: "Central Pacific Bank branch", color: "#0059b5", shape: "diamond"},
  cpb_atm: {label: "Central Pacific Bank ATM", color: "#007092", shape: "triangle"},
  bank: {label: "Other bank", color: "#535b5b", shape: "square"},
  credit_union: {label: "Credit union", color: "#69397d", shape: "circle"},
};
export const needColors = ["#fcf6dd", "#e5edd0", "#b6dcb7", "#86c8a4", "#5aa88f", "#387b71"];
const asCollection = features => ({type: "FeatureCollection", features});
// MapLibre's symbol index is bounded per source tile. Dense tracts can put
// most of the island's dots in one tile at the initial zoom.
const dotLayers = Array.from({length: 4}, (_, index) => `dots-${index}`);
export const territoryLabelStyle = {size: 14, weight: 700, color: "#142c25", halo: "#fffdf4", haloWidth: 3};

function icon(style, size, outline = "#fff") {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const ctx = canvas.getContext("2d");
  const radius = size === "branch" ? 24 : 21;
  ctx.lineJoin = "round";
  ctx.beginPath();
  if (style.shape === "circle" || style.shape === "ring") {
    ctx.arc(32, 32, radius, 0, 2 * Math.PI);
  } else if (style.shape === "cross") {
    ctx.moveTo(32 - radius, 32);
    ctx.lineTo(32 + radius, 32);
    ctx.moveTo(32, 32 - radius);
    ctx.lineTo(32, 32 + radius);
  } else if (style.shape === "square") {
    ctx.rect(32 - radius, 32 - radius, radius * 2, radius * 2);
  } else {
    const angles = style.shape === "diamond" ? 4 : 3;
    for (let i = 0; i < angles; i++) {
      const angle = i * 2 * Math.PI / angles - Math.PI / 2;
      ctx.lineTo(32 + Math.cos(angle) * radius, 32 + Math.sin(angle) * radius);
    }
    ctx.closePath();
  }
  if (style.shape === "ring" || style.shape === "cross") {
    ctx.strokeStyle = style.color;
    ctx.lineWidth = 9;
    ctx.stroke();
  } else {
    ctx.strokeStyle = outline;
    ctx.lineWidth = size === "branch" ? 7 : 4;
    ctx.stroke();
    ctx.fillStyle = style.color;
    ctx.fill();
  }
  return ctx.getImageData(0, 0, 64, 64);
}

function hatching() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 16;
  const ctx = canvas.getContext("2d");
  ctx.strokeStyle = desertStyle.color;
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  for (const offset of [-16, 0, 16]) {
    ctx.moveTo(offset, 16);
    ctx.lineTo(offset + 16, 0);
  }
  ctx.stroke();
  return ctx.getImageData(0, 0, 16, 16);
}

function branchLabel(name, pixelRatio) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const {size, weight, color, halo, haloWidth} = territoryLabelStyle;
  const font = `${weight} ${size}px system-ui`;
  ctx.font = font;
  ctx.textAlign = "left";
  const {actualBoundingBoxLeft: left, actualBoundingBoxRight: right,
    actualBoundingBoxAscent: ascent, actualBoundingBoxDescent: descent} = ctx.measureText(name);
  canvas.width = Math.ceil((left + right + 2 * haloWidth) * pixelRatio);
  canvas.height = Math.ceil((Math.max(size, ascent + descent) + 2 * haloWidth) * pixelRatio);
  ctx.scale(pixelRatio, pixelRatio);
  ctx.font = font;
  ctx.textAlign = "left";
  ctx.strokeStyle = halo;
  ctx.lineWidth = 2 * haloWidth;
  ctx.lineJoin = "round";
  ctx.fillStyle = color;
  const x = (canvas.width / pixelRatio + left - right) / 2;
  const baseline = (canvas.height / pixelRatio + ascent - descent) / 2;
  ctx.strokeText(name, x, baseline);
  ctx.fillText(name, x, baseline);
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}

export function makeMap(data, onTract, showError, onScenario = () => {}) {
  const map = new maplibre.Map({
    container: "map",
    style: {version: 8, sources: {}, layers: [{id: "ocean", type: "background", paint: {"background-color": "#d9ecee"}}]},
    bounds: data.summary.bounds,
    fitBoundsOptions: {padding: 34, duration: 0},
    attributionControl: {customAttribution: '<a href="https://www.openstreetmap.org/copyright">Routing © OpenStreetMap contributors</a>'},
    renderWorldCopies: false,
    minZoom: 8,
    maxZoom: 16,
    dragRotate: false,
    pitchWithRotate: false,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibre.NavigationControl({showCompass: false}), "top-right");
  map.addControl(new maplibre.ScaleControl({unit: "imperial"}), "bottom-left");
  map.on("error", event => showError(event.error?.message ?? "The map could not load."));
  const hover = new maplibre.Popup({closeButton: false, closeOnClick: false, offset: 10});
  const focus = new maplibre.Popup({closeButton: false, closeOnClick: false, offset: 10});
  let current = null;
  let territoryData, territoryMode, territoryLabels, labelPixelRatio;
  const labelSizes = new Map();
  const labelImage = branch => `territory-label-${branch}`;
  const territoryFilter = (kind, mode) => ["all", ["==", ["get", "kind"], kind], ["==", ["get", "mode"], mode]];
  function refreshTerritoryLabelImages() {
    const pixelRatio = map.getPixelRatio();
    if (!territoryLabels || pixelRatio === labelPixelRatio) return;
    labelSizes.clear();
    for (const {properties: {branch, name}} of territoryLabels) {
      if (labelSizes.has(branch)) continue;
      const id = labelImage(branch);
      const image = branchLabel(name, pixelRatio);
      if (map.hasImage(id)) map.removeImage(id);
      map.addImage(id, image, {pixelRatio});
      labelSizes.set(branch, [image.width / pixelRatio, image.height / pixelRatio]);
    }
    labelPixelRatio = pixelRatio;
  }
  function fitTerritoryLabels() {
    if (!territoryMode) return;
    const branches = territoryLabels.filter(({properties}) => {
      const [width, height] = labelSizes.get(properties.branch);
      return properties.mode === territoryMode && territoryLabelFits(properties, width, height, map.getZoom());
    }).map(({properties}) => properties.branch);
    map.setFilter("territory-label", [...territoryFilter("label", territoryMode),
      ["in", ["get", "branch"], ["literal", branches]]]);
  }
  const blank = asCollection([]);
  const saveState = () => { document.body.dataset.mapReady = "true"; };
  map.once("load", () => {
    for (const [key, design] of Object.entries(dotStyles)) map.addImage(`dot-${key}`, icon(design, "dot"), {pixelRatio: 2});
    for (const [key, design] of optionStyles.entries()) map.addImage(`dot-option-${key}`, icon(design, "dot"), {pixelRatio: 2});
    for (const [key, design] of Object.entries(institutions)) map.addImage(key, icon(design, "branch"), {pixelRatio: 2});
    for (const [key, design] of Object.entries(scenarioStyles)) map.addImage(`scenario-${key}`, icon(design, "branch"), {pixelRatio: 2});
    map.addImage("desert-hatch", hatching(), {pixelRatio: 2});
    map.addSource("tracts", {type: "geojson", data: data.tracts});
    for (const id of dotLayers) map.addSource(id, {type: "geojson", data: blank});
    map.addSource("deserts", {type: "geojson", data: data.deserts});
    map.addSource("reach", {type: "geojson", data: blank});
    map.addSource("institutions", {type: "geojson", data: data.institutions});
    map.addSource("territory", {type: "geojson", data: blank});
    map.addSource("scenario-sites", {type: "geojson", data: blank});
    map.addLayer({id: "land", type: "fill", source: "tracts",
      paint: {"fill-color": "#faf6e8", "fill-outline-color": "#b3baad"}});
    map.addLayer({id: "need", type: "fill", source: "tracts", paint: {
      "fill-color": ["case", ["boolean", ["feature-state", "needUnknown"], false], "#dedbeb",
        ["match", ["coalesce", ["feature-state", "need"], 0],
          ...needColors.flatMap((color, index) => [index, color]), needColors[0]]],
      "fill-opacity": .78,
    }});
    map.addLayer({id: "territory", type: "fill", source: "territory", filter: ["==", ["get", "kind"], "area"],
      paint: {"fill-color": ["get", "color"], "fill-opacity": .83}});
    map.addLayer({id: "territory-beyond", type: "fill", source: "territory", filter: ["==", ["get", "kind"], "block"],
      paint: {"fill-color": "#c2c6c5", "fill-opacity": .95}});
    map.addLayer({id: "territory-outline", type: "line", source: "territory", filter: ["==", ["get", "kind"], "area"],
      paint: {"line-color": "#4b5f59", "line-width": 1.05}});
    for (const id of dotLayers) map.addLayer({id, type: "symbol", source: id, layout: {
      "icon-image": ["concat", "dot-", ["get", "status"]], "icon-overlap": "always",
      "icon-size": ["interpolate", ["linear"], ["zoom"], 8, .105, 11, .17, 15, .30],
    }});
    map.addLayer({id: "deserts", type: "fill", source: "deserts",
      paint: {"fill-pattern": "desert-hatch", "fill-opacity": .78}});
    map.addLayer({id: "desert-outline", type: "line", source: "deserts",
      paint: {"line-color": desertStyle.color, "line-width": 1.35}});
    map.addLayer({id: "reach", type: "line", source: "reach", paint: {
      "line-color": "#145fd5", "line-width": 1.25, "line-opacity": .55,
    }});
    map.addLayer({id: "institutions", type: "symbol", source: "institutions", layout: {
      "icon-image": ["get", "category"], "icon-overlap": "always", "icon-ignore-placement": true,
      "icon-size": ["match", ["get", "category"], "cpb_branch", .65, "cpb_atm", .47, .50],
    }});
    map.addLayer({id: "territory-label", type: "symbol", source: "territory", filter: ["==", ["get", "kind"], "label"],
      layout: {"icon-image": ["concat", "territory-label-", ["get", "branch"]], "icon-overlap": "never"}});
    map.addLayer({id: "scenario-sites", type: "symbol", source: "scenario-sites", layout: {
      "icon-image": ["concat", "scenario-", ["get", "kind"]], "icon-overlap": "always",
      "icon-size": ["case", ["boolean", ["get", "selected"], false], .94, .48],
      "symbol-sort-key": ["case", ["boolean", ["get", "selected"], false], 1, 0],
    }});
    map.addLayer({id: "selected", type: "line", source: "tracts", paint: {
      "line-color": "#163228", "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 2.5, 0],
    }});
    map.on("click", event => {
      const site = map.queryRenderedFeatures(event.point, {layers: ["scenario-sites"]})[0];
      if (site && onScenario(site.properties.site)) return;
      const land = map.queryRenderedFeatures(event.point, {layers: ["land"]})[0];
      onTract(land?.id ?? "");
    });
    map.on("mouseenter", "land", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "land", () => { map.getCanvas().style.cursor = ""; });
    const hoverLayers = ["scenario-sites", "institutions", "territory"];
    map.on("mousemove", event => {
      const features = map.queryRenderedFeatures(event.point, {layers: hoverLayers});
      const feature = hoverLayers.reduce((match, id) => match ?? features.find(item => item.layer.id === id), undefined);
      if (!feature) {
        hover.remove();
        return;
      }
      const container = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = feature.properties.name;
      container.append(title);
      if (feature.properties.address) {
        const address = document.createElement("div");
        address.textContent = feature.properties.address;
        container.append(address);
      }
      if (feature.properties.source) {
        const source = document.createElement("small");
        source.textContent = feature.properties.source;
        container.append(source);
      }
      const where = feature.geometry.type === "Point" ? feature.geometry.coordinates : event.lngLat;
      hover.setLngLat(where).setDOMContent(container).addTo(map);
    });
    map.on("mouseout", () => hover.remove());
    map.on("zoomend", fitTerritoryLabels);
    map.on("resize", () => {
      refreshTerritoryLabelImages();
      fitTerritoryLabels();
    });
    saveState();
  });
  return {
    map,
    showDots(key, mode, network, minute, options) {
      const dots = data.dots.groups[key] ?? [];
      const batches = dotLayers.map(() => []);
      for (const [index, [lon, lat, id]] of dots.entries()) {
        const block = data.blocks.rows[data.dots.block_ids[id]];
        const value = options ? optionsForBlock(block, data.blocks, mode, network, minute) : null;
        const status = options ? (value == null ? "unknown" : `option-${value}`) :
          dotStatus(block, data.blocks.routes, mode, network, minute);
        batches[index % dotLayers.length].push({
          type: "Feature", geometry: {type: "Point", coordinates: [lon, lat]},
          properties: {status},
        });
      }
      dotLayers.forEach((id, index) => map.getSource(id).setData(asCollection(batches[index])));
    },
    showNeed(enabled) {
      for (const {id, properties} of data.tracts.features) {
        const score = needScore(properties.need_flags, enabled);
        map.setFeatureState({source: "tracts", id}, {need: score.flagged, needUnknown: score.unknown > 0});
      }
    },
    showReach(geojson, mode, minute) {
      const cutoff = reachMinute(data.summary.reach_minutes, minute);
      const cases = new Set(data.summary.reach_cases.flatMap(([, caseMode, minutes], i) =>
        caseMode === mode && minutes === cutoff ? [i] : []));
      map.getSource("reach").setData(asCollection(geojson.features.filter(feature =>
        data.summary.reach_memberships[feature.properties.membership].some(value => cases.has(value)))));
    },
    showTerritory(geojson, mode, minute) {
      if (territoryData !== geojson) {
        territoryLabels = geojson.features.filter(({properties}) => properties.kind === "label");
        labelPixelRatio = undefined;
        refreshTerritoryLabelImages();
        map.getSource("territory").setData(geojson);
        territoryData = geojson;
      }
      territoryMode = mode;
      map.setFilter("territory", territoryFilter("area", mode));
      map.setFilter("territory-outline", territoryFilter("area", mode));
      fitTerritoryLabels();
      map.setFilter("territory-beyond", ["all", ["==", ["get", "kind"], "block"],
        [">", ["number", ["get", mode], 255], minute * TIME_TICKS]]);
    },
    focusTerritory(branch) {
      focus.remove();
      const feature = territoryLabels?.find(({properties}) => properties.branch === branch && properties.mode === territoryMode);
      if (!feature) return;
      const coordinates = feature.geometry.coordinates;
      if (!map.getBounds().contains(coordinates)) map.jumpTo({center: coordinates});
      focus.setLngLat(coordinates).setText(feature.properties.name).addTo(map);
    },
    showScenarioSites(sites, action, selected) {
      hover.remove();
      map.getSource("scenario-sites").setData(asCollection(sites.map(site => ({
        type: "Feature", geometry: {type: "Point", coordinates: site.coordinates},
        properties: {kind: action === "remove" ? "remove" : site.type, name: scenarioSiteTitle(site),
          site: site.id, selected: site.id === selected},
      }))));
    },
    showLayers(layers, categories) {
      for (const [layer, enabled] of Object.entries(layers)) {
        if (layer === "options" || layer === "territory") continue;
        for (const id of layer === "people" ? dotLayers : [layer]) {
          map.setLayoutProperty(id, "visibility", (enabled || (layer === "people" && layers.options)) ? "visible" : "none");
        }
      }
      for (const id of ["territory", "territory-beyond", "territory-outline", "territory-label"]) {
        map.setLayoutProperty(id, "visibility", layers.territory ? "visible" : "none");
      }
      map.setLayoutProperty("desert-outline", "visibility", layers.deserts ? "visible" : "none");
      map.setFilter("institutions", ["in", ["get", "category"], ["literal", categories]]);
    },
    selectTract(id) {
      if (current) map.removeFeatureState({source: "tracts", id: current}, "selected");
      current = id;
      if (id) map.setFeatureState({source: "tracts", id}, {selected: true});
    },
  };
}
