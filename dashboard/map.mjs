import * as maplibre from "./vendor/maplibre-gl.mjs";
import {HEX_BREAKS} from "./model.mjs";
import {scenarioSiteName, territoryLabelFits, TIME_TICKS} from "./whatif-model.mjs";
import {renderRankedPins} from "./whatif.mjs";

// Blue is CPB reach, gold is another bank only, red is no bank and hatched gray is unknown.
export const reachStyles = {
  reached: {color: "#2F6E7E", label: "Reaches a CPB branch"},
  alternate: {color: "#D9A441", label: "Other bank or credit union only"},
  outside: {color: "#A3402B", label: "No branch within reach"},
  unknown: {color: "#8f9296", label: "Route unknown", shape: "hatch"},
};
export const anyReachLabels = {reached: "Reaches a bank or credit union", outside: "No branch within reach", unknown: "Route unknown"};
export const needColors = ["#e3e8cf", "#b5d6b0", "#74b394", "#33806a"];
export const needUnknownColor = "#dedbeb";
export const hexColors = ["#fde0c5", "#f9ae74", "#ec7a3a", "#c4501a", "#85300c"];
export const territoryStyle = {fill: "#b7d5ca", border: "#ffffff", beyond: "#e3dbc9"};
export const desertStyle = {color: "#2f3533", shape: "dash"};
export const scenarioStyles = {
  existing_site: {color: "#006884", shape: "diamond"},
  exploratory: {color: "#713e95", shape: "triangle"},
  remove: {color: "#a3314d", shape: "cross"},
};
export const scenarioImpactColors = {add: "#004c32", remove: "#a00073"};
export const scenarioVeil = {color: "#fffdf4", opacity: .6};
export const institutions = {
  cpb_branch: {label: "Central Pacific Bank branch", color: "#012732", shape: "diamond"},
  cpb_atm: {label: "Central Pacific Bank ATM (zoom in)", color: "#012732", shape: "ring"},
  bank: {label: "Other bank", color: "#5d6468", shape: "square"},
  credit_union: {label: "Credit union", color: "#6b3c7d", shape: "circle"},
};
const asCollection = features => ({type: "FeatureCollection", features});
export const territoryLabelStyle = {size: 14, weight: 700, color: "#012732", halo: "#F6F2E8", haloWidth: 3};
const placeStyles = [
  {size: 15, weight: 700, color: "#012732"}, {size: 14, weight: 700, color: "#012732"},
  {size: 13, weight: 600, color: "#012732"}, {size: 12.5, weight: 600, color: "#012732"},
  {size: 12, weight: 500, color: "#012732"},
];
const PLACE_MINZOOMS = [8, 8, 9, 10.5, 12];
const FONT = 'system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';

function icon(style, size, outline = "#fff") {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const ctx = canvas.getContext("2d");
  const radius = size === "branch" ? 22 : 19;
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
    ctx.strokeStyle = outline;
    ctx.lineWidth = 15;
    ctx.stroke();
    ctx.strokeStyle = style.color;
    ctx.lineWidth = 8;
    ctx.stroke();
  } else {
    // A white halo keeps branches readable on every fill (WCAG 1.4.11).
    ctx.strokeStyle = outline;
    ctx.lineWidth = size === "branch" ? 10 : 6;
    ctx.stroke();
    ctx.fillStyle = style.color;
    ctx.fill();
  }
  return ctx.getImageData(0, 0, 64, 64);
}

function textImage(name, {size, weight, color, halo = "#F6F2E8", haloWidth = 3}, pixelRatio) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const font = `${weight} ${size}px ${FONT}`;
  ctx.font = font;
  const {actualBoundingBoxLeft: left, actualBoundingBoxRight: right,
    actualBoundingBoxAscent: ascent, actualBoundingBoxDescent: descent} = ctx.measureText(name);
  canvas.width = Math.ceil((left + right + 2 * haloWidth) * pixelRatio);
  canvas.height = Math.ceil((Math.max(size, ascent + descent) + 2 * haloWidth) * pixelRatio);
  ctx.scale(pixelRatio, pixelRatio);
  ctx.font = font;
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

const reachColor = ["match", ["coalesce", ["feature-state", "status"], "none"],
  ...Object.entries(reachStyles).flatMap(([key, {color}]) => [key, color]), "rgba(0,0,0,0)"];
const unknownReach = ["==", ["feature-state", "status"], "unknown"];

function unknownHatch() {
  const tile = document.createElement("canvas");
  tile.width = tile.height = 16;
  const context = tile.getContext("2d");
  context.strokeStyle = reachStyles.unknown.color;
  context.lineWidth = 2;
  context.beginPath();
  for (const offset of [0, 16, 32]) {
    context.moveTo(-4, offset + 4);
    context.lineTo(20, offset - 20);
  }
  context.stroke();
  return context.getImageData(0, 0, 16, 16);
}
// Fade blocks where few people (of the selected group) live, so large, nearly
// empty rural blocks don't carry the heaviest ink.
const densityOpacity = ["interpolate", ["linear"], ["coalesce", ["feature-state", "density"], 0],
  0, .1, 50, .28, 500, .62, 3000, .86, 10000, .95];

export function makeMap(data, onTract, showError, onScenario, onPin, branchPopup) {
  const map = new maplibre.Map({
    container: "map",
    canvasContextAttributes: {preserveDrawingBuffer: true},
    style: {version: 8, sources: {}, layers: [{id: "ocean", type: "background", paint: {"background-color": "#DCE6E6"}}]},
    bounds: data.summary.bounds,
    attributionControl: {customAttribution: '<a href="https://www.openstreetmap.org/copyright">Place names, roads and routing © OpenStreetMap contributors</a>'},
    renderWorldCopies: false,
    minZoom: 8,
    maxZoom: 16,
    dragRotate: false,
    pitchWithRotate: false,
  });
  map.touchZoomRotate.disableRotation();
  // Double-clicking is how many people "select"; zoom stays on the +/− buttons, the wheel and pinch.
  map.doubleClickZoom.disable();
  map.addControl(new maplibre.NavigationControl({showCompass: false}), "top-right");
  map.addControl(new maplibre.ScaleControl({unit: "imperial"}), "bottom-right");
  map.on("error", event => showError(event.error?.message ?? "The map could not load."));
  const hover = new maplibre.Popup({closeButton: false, closeOnClick: false, offset: 10});
  const focus = new maplibre.Popup({closeButton: false, closeOnClick: false, offset: 10});
  const container = map.getContainer();
  const rankedPins = [];
  container.addEventListener("ranked-sites", event => renderRankedPins(map, rankedPins, event.detail));
  let current = null, pin = null, pinMove = null, pinPosition = null, currentView = "reach";
  let territoryData, territoryMode, territoryLabels, labelPixelRatio, placePixelRatio;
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
      const image = textImage(name, territoryLabelStyle, pixelRatio);
      if (map.hasImage(id)) map.removeImage(id);
      map.addImage(id, image, {pixelRatio});
      labelSizes.set(branch, [image.width / pixelRatio, image.height / pixelRatio]);
    }
    labelPixelRatio = pixelRatio;
  }
  function refreshPlaceImages() {
    const pixelRatio = map.getPixelRatio();
    if (pixelRatio === placePixelRatio) return;
    for (const {id, properties: {name, rank}} of data.places.features) {
      const key = `place-${id}`;
      if (map.hasImage(key)) map.removeImage(key);
      map.addImage(key, textImage(name, placeStyles[rank], pixelRatio), {pixelRatio});
    }
    placePixelRatio = pixelRatio;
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
  const viewLayers = {
    reach: ["reach-blocks", "reach-unknown"],
    gaps: ["hexes"],
    need: ["need-blocks"],
    territory: ["territory", "territory-beyond", "territory-outline", "territory-label"],
  };
  let impact, framedImpact;
  function frameImpact(features) {
    if (!container.clientWidth || !container.clientHeight) return;
    const bounds = new maplibre.LngLatBounds(impact.coordinates, impact.coordinates);
    for (const {geometry} of features) {
      const rings = geometry.type === "Polygon" ? geometry.coordinates : geometry.coordinates.flat();
      for (const ring of rings) for (const coordinates of ring) bounds.extend(coordinates);
    }
    const banner = document.getElementById("scenario-impact");
    const padding = {top: banner.offsetHeight + 22, bottom: 48, left: 30, right: 56};
    map.fitBounds(bounds, {padding, maxZoom: 13, duration: 550, linear: true});
    framedImpact = impact.key;
  }

  function renderImpact() {
    const source = map.getSource("scenario-impact");
    if (!source) return;
    const visible = !!impact?.available;
    for (const layer of ["scenario-veil", "scenario-impact"]) {
      map.setLayoutProperty(layer, "visibility", visible ? "visible" : "none");
    }
    if (!visible) {
      if (framedImpact) source.setData(blank);
      framedImpact = undefined;
      return;
    }
    if (impact.key === framedImpact) return;
    const features = impact.blocks.map(index => data.blockShapes.features[index]);
    source.setData(asCollection(features));
    map.setPaintProperty("scenario-impact", "fill-color", scenarioImpactColors[impact.action]);
    frameImpact(features);
  }

  container.addEventListener("scenario-impact", event => {
    impact = event.detail;
    renderImpact();
  });
  map.once("load", () => {
    map.addImage("unknown-route-hatch", unknownHatch(), {pixelRatio: 2});
    for (const [key, design] of Object.entries(institutions)) map.addImage(key, icon(design, key === "cpb_branch" ? "branch" : "dot"), {pixelRatio: 2});
    for (const [key, design] of Object.entries(scenarioStyles)) map.addImage(`scenario-${key}`, icon(design, "branch"), {pixelRatio: 2});
    refreshPlaceImages();
    map.addSource("tracts", {type: "geojson", data: data.tracts});
    map.addSource("blocks", {type: "geojson", data: data.blockShapes});
    map.addSource("hexes", {type: "geojson", data: blank});
    map.addSource("deserts", {type: "geojson", data: data.deserts});
    map.addSource("institutions", {type: "geojson", data: data.institutions});
    map.addSource("territory", {type: "geojson", data: blank});
    map.addSource("scenario-sites", {type: "geojson", data: blank});
    map.addSource("scenario-impact", {type: "geojson", data: blank});
    map.addSource("roads", {type: "geojson", data: data.roads});
    map.addSource("places", {type: "geojson", data: data.places});
    map.addLayer({id: "land", type: "fill", source: "tracts", paint: {"fill-color": "#F6F2E8"}});
    map.addLayer({id: "reach-blocks", type: "fill", source: "blocks",
      paint: {"fill-color": reachColor, "fill-opacity": ["case", unknownReach, 0, densityOpacity]}});
    map.addLayer({id: "reach-unknown", type: "fill", source: "blocks",
      paint: {"fill-pattern": "unknown-route-hatch", "fill-opacity": ["case", unknownReach, 1, 0]}});
    map.addLayer({id: "need-blocks", type: "fill", source: "blocks", layout: {visibility: "none"}, paint: {
      "fill-color": ["case", ["boolean", ["feature-state", "needUnknown"], false], needUnknownColor,
        ["match", ["coalesce", ["feature-state", "need"], 0], ...needColors.flatMap((color, index) => [index, color]), needColors[0]]],
      "fill-opacity": densityOpacity,
    }});
    map.addLayer({id: "territory", type: "fill", source: "territory", filter: ["==", ["get", "kind"], "area"],
      layout: {visibility: "none"}, paint: {"fill-color": territoryStyle.fill, "fill-opacity": .95}});
    map.addLayer({id: "territory-beyond", type: "fill", source: "territory", filter: ["==", ["get", "kind"], "block"],
      layout: {visibility: "none"}, paint: {"fill-color": territoryStyle.beyond, "fill-opacity": .95}});
    map.addLayer({id: "territory-outline", type: "line", source: "territory", filter: ["==", ["get", "kind"], "area"],
      layout: {visibility: "none"}, paint: {"line-color": territoryStyle.border, "line-width": 2.4}});
    map.addLayer({id: "hexes", type: "fill", source: "hexes", layout: {visibility: "none"}, paint: {
      "fill-color": ["step", ["get", "count"], hexColors[0], ...HEX_BREAKS.slice(1).flatMap((limit, i) => [limit, hexColors[i + 1]])],
      "fill-opacity": .92, "fill-outline-color": "#fffdf4",
    }});
    map.addLayer({id: "tract-lines", type: "line", source: "tracts", minzoom: 11,
      paint: {"line-color": "#a9b0a3", "line-width": .6, "line-opacity": .7}});
    map.addLayer({id: "roads-minor", type: "line", source: "roads", minzoom: 10.5, filter: ["==", ["get", "kind"], "minor"],
      layout: {"line-join": "round", "line-cap": "round"},
      paint: {"line-color": "#b9ad92", "line-width": ["interpolate", ["linear"], ["zoom"], 10.5, .5, 14, 1.6], "line-opacity": .7}});
    map.addLayer({id: "roads-major", type: "line", source: "roads", filter: ["==", ["get", "kind"], "major"],
      layout: {"line-join": "round", "line-cap": "round"},
      paint: {"line-color": "#a99c7d", "line-width": ["interpolate", ["linear"], ["zoom"], 8, .7, 12, 2, 15, 3.5], "line-opacity": .75}});
    map.addLayer({id: "desert-outline", type: "line", source: "deserts", layout: {visibility: "none"},
      paint: {"line-color": desertStyle.color, "line-width": 1.8, "line-dasharray": [3, 2]}});
    map.addLayer({id: "selected", type: "line", source: "tracts", paint: {
      "line-color": "#0f1b17", "line-width": ["case", ["boolean", ["feature-state", "selected"], false], 3, 0],
    }});
    // MapLibre places symbols from the top layer down, so the biggest places go on top to win
    // collisions, and Honolulu wins within its layer. Names sit just above their point, so branch
    // markers (drawn over them, never hiding them) mostly fall below the text.
    for (const [rank, minzoom] of [...PLACE_MINZOOMS.entries()].reverse()) {
      map.addLayer({id: `places-${rank}`, type: "symbol", source: "places", minzoom,
        filter: ["==", ["get", "rank"], rank],
        layout: {"icon-image": ["concat", "place-", ["to-string", ["id"]]], "icon-overlap": "never",
          "icon-anchor": "bottom", "icon-offset": ["case", ["==", ["get", "name"], "ʻEwa Beach"],
            ["literal", [-8, -12]], ["literal", [0, -4]]], "icon-padding": 3,
          "symbol-sort-key": ["case", ["==", ["get", "name"], "Honolulu"], 0, 1]}});
    }
    map.addLayer({id: "atms", type: "symbol", source: "institutions", minzoom: 12,
      filter: ["==", ["get", "category"], "cpb_atm"],
      layout: {"icon-image": "cpb_atm", "icon-overlap": "always", "icon-ignore-placement": true, "icon-size": .38}});
    map.addLayer({id: "institutions", type: "symbol", source: "institutions",
      filter: ["in", ["get", "category"], ["literal", ["cpb_branch"]]], layout: {
        "icon-image": ["get", "category"], "icon-overlap": "always", "icon-ignore-placement": true,
        "icon-size": ["interpolate", ["linear"], ["zoom"],
          8, ["match", ["get", "category"], "cpb_branch", .5, .36], 12, ["match", ["get", "category"], "cpb_branch", .72, .44]],
        "symbol-sort-key": ["match", ["get", "category"], "cpb_branch", 2, 1],
      }});
    map.addLayer({id: "territory-label", type: "symbol", source: "territory", filter: ["==", ["get", "kind"], "label"],
      layout: {"icon-image": ["concat", "territory-label-", ["get", "branch"]], "icon-overlap": "never", visibility: "none"}});
    map.addLayer({id: "scenario-veil", type: "background", layout: {visibility: "none"},
      paint: {"background-color": scenarioVeil.color, "background-opacity": scenarioVeil.opacity}});
    map.addLayer({id: "scenario-impact", type: "fill", source: "scenario-impact", layout: {visibility: "none"},
      paint: {"fill-color": scenarioImpactColors.add}});
    map.addLayer({id: "scenario-sites", type: "symbol", source: "scenario-sites", layout: {
      "icon-image": ["concat", "scenario-", ["get", "kind"]], "icon-overlap": "always",
      "icon-size": ["case", ["boolean", ["get", "selected"], false], .94, .48],
      "symbol-sort-key": ["case", ["boolean", ["get", "selected"], false], 1, 0],
    }});
    map.on("click", event => {
      const site = map.queryRenderedFeatures(event.point, {layers: ["scenario-sites"]})[0];
      if (site && onScenario(site.properties.site)) return;
      if (onPin([event.lngLat.lng, event.lngLat.lat])) return;
      if (currentView === "territory") {
        const branch = map.queryRenderedFeatures(event.point, {layers: ["institutions"]})
          .find(feature => feature.properties.category === "cpb_branch");
        if (branch) {
          hover.remove();
          focus.setLngLat(branch.geometry.coordinates).setDOMContent(branchPopup(branch.id)).addTo(map);
          return;
        }
      }
      const land = map.queryRenderedFeatures(event.point, {layers: ["land"]})[0];
      onTract(land?.id ?? "", event.lngLat);
    });
    map.on("mouseenter", "land", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "land", () => { map.getCanvas().style.cursor = ""; });
    const hoverLayers = ["scenario-sites", "institutions", "atms", "hexes", "territory"];
    map.on("mousemove", event => {
      const features = map.queryRenderedFeatures(event.point, {layers: hoverLayers.filter(id => map.getLayoutProperty(id, "visibility") !== "none")});
      const feature = hoverLayers.reduce((match, id) => match ?? features.find(item => item.layer.id === id), undefined);
      if (!feature) {
        hover.remove();
        return;
      }
      const where = feature.geometry.type === "Point" ? feature.geometry.coordinates : event.lngLat;
      if (currentView === "territory") {
        const branch = feature.properties.category === "cpb_branch" ? feature.id : feature.properties.branch;
        if (branch) {
          if (focus.isOpen()) hover.remove();
          else hover.setLngLat(where).setDOMContent(branchPopup(branch)).addTo(map);
          return;
        }
      }
      const container = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = feature.properties.name ?? feature.properties.label;
      container.append(title);
      for (const key of ["bank", "address", "source"]) {
        if (!feature.properties[key]) continue;
        const line = document.createElement(key === "source" ? "small" : "div");
        line.textContent = feature.properties[key];
        container.append(line);
      }
      hover.setLngLat(where).setDOMContent(container).addTo(map);
    });
    map.on("mouseout", event => {
      if (!event.originalEvent?.relatedTarget?.closest?.(".branch-popup")) hover.remove();
    });
    map.on("zoomend", fitTerritoryLabels);
    map.on("resize", () => {
      refreshTerritoryLabelImages();
      refreshPlaceImages();
      fitTerritoryLabels();
      if (impact?.available) {
        framedImpact = undefined;
        renderImpact();
      }
    });
    renderImpact();
    saveState();
  });
  const setState = (id, values) => map.setFeatureState({source: "blocks", id}, values);
  return {
    map,
    setView(view, gaps) {
      currentView = view;
      const active = new Set(view === "reach" ? viewLayers[gaps ? "gaps" : "reach"] : viewLayers[view]);
      for (const ids of Object.values(viewLayers)) {
        for (const id of ids) map.setLayoutProperty(id, "visibility", active.has(id) ? "visible" : "none");
      }
      if (view !== "territory") focus.remove();
    },
    showReach(statuses, densities) {
      for (let i = 0; i < statuses.length; i++) setState(i, {status: statuses[i], density: densities[i]});
    },
    showDensity(densities) {
      for (let i = 0; i < densities.length; i++) setState(i, {density: densities[i]});
    },
    showNeed(blockTracts, scores) {
      for (let i = 0; i < blockTracts.length; i++) {
        const score = scores.get(blockTracts[i]);
        setState(i, {need: score?.level ?? 0, needUnknown: score?.unknown ?? false});
      }
    },
    showHexes(features) {
      map.getSource("hexes").setData(asCollection(features));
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
      hover.remove();
      const feature = territoryLabels?.find(({properties}) => properties.branch === branch && properties.mode === territoryMode);
      if (!feature) return;
      const coordinates = feature.geometry.coordinates;
      if (!map.getBounds().contains(coordinates)) map.jumpTo({center: coordinates});
      focus.setLngLat(coordinates).setDOMContent(branchPopup(branch)).addTo(map);
    },
    showScenarioSites(sites, action, selected, placeNear = () => null) {
      hover.remove();
      map.getSource("scenario-sites").setData(asCollection(sites.map(site => ({
        type: "Feature", geometry: {type: "Point", coordinates: site.coordinates},
        properties: {kind: action === "remove" ? "remove" : site.type, name: scenarioSiteName(site, placeNear(site.coordinates)),
          site: site.id, selected: site.id === selected},
      }))));
    },
    // A draggable pin for a proposed branch; dragging it calls onMove with the new coordinates.
    showPin(coordinates, onMove) {
      if (!coordinates) {
        pin?.remove();
        pin = null;
        return;
      }
      if (!pin) {
        const element = document.createElement("div");
        element.className = "branch-pin";
        element.tabIndex = 0;
        element.setAttribute("role", "group");
        element.setAttribute("aria-label", "Proposed branch pin. Drag or use the arrow keys to move it.");
        element.addEventListener("keydown", event => {
          const nudge = {ArrowUp: [0, -12], ArrowDown: [0, 12], ArrowLeft: [-12, 0], ArrowRight: [12, 0]}[event.key];
          if (!nudge) return;
          event.preventDefault();
          event.stopPropagation();
          const pixel = map.project(pinPosition);
          const {lng, lat} = map.unproject([pixel.x + nudge[0], pixel.y + nudge[1]]);
          if (pinMove?.([lng, lat])) pin.setLngLat([lng, lat]);
        });
        element.innerHTML = '<svg viewBox="0 0 28 40" width="28" height="40" aria-hidden="true"><path d="M14 1C7 1 1.5 6.5 1.5 13.5 1.5 23 14 39 14 39s12.5-16 12.5-25.5C26.5 6.5 21 1 14 1z" fill="#012732" stroke="#fff" stroke-width="2"/><circle cx="14" cy="13.5" r="4.5" fill="#fff"/></svg>';
        pin = new maplibre.Marker({element, anchor: "bottom", draggable: true}).setLngLat(coordinates).addTo(map);
        pin.on("dragend", () => {
          const {lng, lat} = pin.getLngLat();
          if (!pinMove?.([lng, lat])) pin.setLngLat(pinPosition);
        });
      } else pin.setLngLat(coordinates);
      pinMove = onMove;
      pinPosition = coordinates;
    },
    showOverlays({others, deserts}) {
      map.setLayoutProperty("desert-outline", "visibility", deserts ? "visible" : "none");
      map.setFilter("institutions", ["in", ["get", "category"],
        ["literal", others ? ["cpb_branch", "bank", "credit_union"] : ["cpb_branch"]]]);
    },
    selectTract(id) {
      if (current) map.removeFeatureState({source: "tracts", id: current}, "selected");
      current = id;
      if (id) map.setFeatureState({source: "tracts", id}, {selected: true});
    },
  };
}
