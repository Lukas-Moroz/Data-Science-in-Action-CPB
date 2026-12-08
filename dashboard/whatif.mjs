import {Marker} from "./vendor/maplibre-gl.mjs";

const offsets = {ArrowUp: [0, -12], ArrowDown: [0, 12], ArrowLeft: [-12, 0], ArrowRight: [12, 0]};
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 0});

export function scenarioEstimateText([estimate, moe], action) {
  const sign = !estimate ? "" : action === "add" ? "+" : "−";
  return `${sign}${number.format(estimate)}${moe == null ? "" : ` ± ${number.format(moe)}`}`;
}

export function showRankedSites(rows) {
  document.getElementById("map").dispatchEvent(new CustomEvent("ranked-sites", {detail: rows}));
}

export function renderRankedPins(map, markers, rows) {
  for (const marker of markers.splice(0)) marker.remove();
  for (const {rank, place, coordinates} of rows) {
    const pin = document.createElement("span");
    pin.className = "ranked-site-pin";
    pin.textContent = rank;
    pin.title = `${rank}. ${place}`;
    pin.setAttribute("role", "img");
    pin.setAttribute("aria-label", pin.title);
    markers.push(new Marker({element: pin}).setLngLat(coordinates).addTo(map));
  }
}

export function showScenarioImpact(impact) {
  const banner = document.getElementById("scenario-impact");
  const link = document.getElementById("scenario-impact-details");
  banner.hidden = !impact;
  if (impact) {
    document.getElementById("scenario-impact-text").textContent = impact.text;
    link.href = `#${impact.result.id}`;
    link.onclick = event => {
      event.preventDefault();
      impact.result.focus();
      impact.result.scrollIntoView({block: "start"});
    };
  } else {
    document.getElementById("scenario-impact-text").textContent = "";
    link.onclick = null;
  }
  document.getElementById("map").dispatchEvent(new CustomEvent("scenario-impact", {detail: impact}));
}

export function renderScenarioPins(map, markers, pins, onMove) {
  const visible = new Set(pins.map(({id}) => id));
  for (const [id, {marker}] of markers) {
    if (visible.has(id)) continue;
    marker.remove();
    markers.delete(id);
  }
  for (const {id, number, coordinates} of pins) {
    if (!markers.has(id)) {
      const element = document.createElement("button");
      element.type = "button";
      element.className = "branch-pin";
      element.addEventListener("click", event => event.stopPropagation());
      const marker = new Marker({element, anchor: "bottom", draggable: true}).setLngLat(coordinates).addTo(map);
      const entry = {marker, element, coordinates};
      function move(next) {
        if (onMove(id, next)) entry.coordinates = next;
        marker.setLngLat(entry.coordinates);
      }
      element.addEventListener("keydown", event => {
        const offset = offsets[event.key];
        if (!offset) return;
        event.preventDefault();
        event.stopPropagation();
        const point = map.project(entry.coordinates);
        const {lng, lat} = map.unproject([point.x + offset[0], point.y + offset[1]]);
        move([lng, lat]);
      });
      marker.on("dragend", () => {
        const {lng, lat} = marker.getLngLat();
        move([lng, lat]);
      });
      markers.set(id, entry);
    }
    const entry = markers.get(id);
    entry.coordinates = coordinates;
    entry.marker.setLngLat(coordinates);
    entry.element.textContent = number;
    entry.element.setAttribute("aria-label", `Proposed branch pin ${number}. Drag or use the arrow keys to move it.`);
  }
}
