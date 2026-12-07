export function curveLookup(summary) {
  const entries = new Map();
  const minuteColumn = summary.curve_columns.indexOf("minutes");
  return (mode, network, minute) => {
    const pair = `${mode}/${network}`;
    const cutoff = String(minute);
    const key = `${pair}/${cutoff}`;
    if (!entries.has(key)) {
      const rows = new Map();
      for (const values of summary.curves[pair] ?? []) {
        if (String(values[minuteColumn]) !== cutoff) continue;
        const row = Object.fromEntries(summary.curve_columns.map((name, i) => [name, values[i]]));
        rows.set(row.group, row);
      }
      entries.set(key, rows);
    }
    return entries.get(key);
  };
}

export function routeAt(row, index) {
  return row[2] & (1 << index) ? null : row[1][index];
}

export function dotStatus(row, routes, mode, network, cutoff) {
  const selected = routeAt(row, routes.indexOf(`${mode}_${network}_minutes`));
  if (selected === null) return "unknown";
  if (selected <= cutoff) return "reached";
  if (network === "any") return "outside";
  const other = routeAt(row, routes.indexOf(`${mode}_any_minutes`));
  if (other === null) return "unknown";
  return other <= cutoff ? "alternate" : "outside";
}

export function needScore(flags, enabled) {
  let flagged = 0;
  let unknown = 0;
  for (const key of enabled) {
    if (flags[key] === true) flagged++;
    if (flags[key] == null) unknown++;
  }
  return {flagged, unknown};
}

export function needFactorText(flag, classification, estimate, format) {
  if (flag == null) return "Unknown";
  const label = flag ? "Flagged" : "Not flagged";
  if (classification != null) return `${label} · ${classification}`;
  const [value, moe, status] = estimate ?? [];
  if (!Number.isFinite(value) || !Number.isFinite(moe)) return `${label} · Estimate unavailable`;
  const reliability = status === "too_few_to_measure" ? " (low-reliability estimate)" : "";
  return `${label}${reliability} · ${format(value)} ± ${format(moe)}`;
}

export function selectedGroupReach(rows, group, label) {
  const row = rows.get(group);
  return {
    share: row?.share_reached,
    reached: row?.group_reached,
    displayStatus: row?.display_status,
    coverageLabel: `${group === "all_residents" ? "All residents" : label} within reach`,
  };
}

export function orderedRepresentation(rows, direction, labelFor) {
  const visible = row => row.display_status === "show" && Number.isFinite(row.representation_ratio);
  const byLabel = (left, right) => labelFor(left.group).localeCompare(labelFor(right.group));
  return Array.from(rows.values()).filter(row => row.group !== "all_residents").sort((left, right) => {
    const leftVisible = visible(left);
    const rightVisible = visible(right);
    if (leftVisible !== rightVisible) return leftVisible ? -1 : 1;
    if (!leftVisible) return byLabel(left, right);
    const difference = left.representation_ratio - right.representation_ratio;
    return (direction === "ascending" ? difference : -difference) || byLabel(left, right);
  });
}

export function reachMinute(minutes, slider) {
  return minutes.findLast(value => value <= slider);
}

export function tractReached(events, cutoff) {
  return events?.findLast(([minute]) => minute <= cutoff)?.[1] ?? 0;
}

// Block geometry, group counts and gap hexagons for the block-fill map views.
export const HEX_ORIGIN = [-157.98, 21.45];
export const HEX_SIZE_M = 600; // centre to corner, so hexagons are about 1 km across
const METRES_PER_DEGREE_LAT = 110540;
const metresPerDegreeLon = lat => 111320 * Math.cos(lat * Math.PI / 180);

export function project([lon, lat], origin = HEX_ORIGIN) {
  return [(lon - origin[0]) * metresPerDegreeLon(origin[1]), (lat - origin[1]) * METRES_PER_DEGREE_LAT];
}

export function unproject([x, y], origin = HEX_ORIGIN) {
  return [origin[0] + x / metresPerDegreeLon(origin[1]), origin[1] + y / METRES_PER_DEGREE_LAT];
}

function ringStats(ring) {
  let area = 0, cx = 0, cy = 0;
  const points = ring.map(point => project(point));
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const cross = points[j][0] * points[i][1] - points[i][0] * points[j][1];
    area += cross;
    cx += (points[j][0] + points[i][0]) * cross;
    cy += (points[j][1] + points[i][1]) * cross;
  }
  return {area: area / 2, cx, cy};
}

/** Area in km² and an area-weighted centroid for a Polygon or MultiPolygon. */
export function blockGeometry(geometry) {
  const polygons = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  let area = 0, cx = 0, cy = 0;
  for (const [outer, ...holes] of polygons) {
    const shell = ringStats(outer);
    const sign = Math.sign(shell.area) || 1;
    area += Math.abs(shell.area);
    cx += sign * shell.cx;
    cy += sign * shell.cy;
    for (const hole of holes) {
      const cut = ringStats(hole);
      const holeSign = Math.sign(cut.area) || 1;
      area -= Math.abs(cut.area);
      cx -= holeSign * cut.cx;
      cy -= holeSign * cut.cy;
    }
  }
  const centroid = area > 0 ? unproject([cx / (6 * area), cy / (6 * area)])
    : polygons[0][0].reduce(([x, y], [lon, lat], _, all) => [x + lon / all.length, y + lat / all.length], [0, 0]);
  return {areaKm2: area / 1e6, centroid};
}

/** Pointy-top axial hexagon key for a lon/lat point. */
export function hexKey(point, size = HEX_SIZE_M) {
  const [x, y] = project(point);
  const q = (Math.sqrt(3) / 3 * x - y / 3) / size;
  const r = (2 / 3 * y) / size;
  const s = -q - r;
  let rq = Math.round(q), rr = Math.round(r);
  const rs = Math.round(s);
  const dq = Math.abs(rq - q), dr = Math.abs(rr - r), ds = Math.abs(rs - s);
  if (dq > dr && dq > ds) rq = -rr - rs;
  else if (dr > ds) rr = -rq - rs;
  return `${rq},${rr}`;
}

export function hexPolygon(key, size = HEX_SIZE_M) {
  const [q, r] = key.split(",").map(Number);
  const cx = size * Math.sqrt(3) * (q + r / 2);
  const cy = size * 1.5 * r;
  const ring = Array.from({length: 7}, (_, i) => {
    const angle = Math.PI / 180 * (60 * (i % 6) - 30);
    return unproject([cx + size * Math.cos(angle), cy + size * Math.sin(angle)]).map(n => Number(n.toFixed(5)));
  });
  return {type: "Polygon", coordinates: [ring]};
}

/**
 * Estimated count of the selected group in each block, in blocks.json order.
 * All residents use the exported block population; other groups spread each
 * tract estimate by the block's allocation fraction (whatif/groups.json).
 */
export function groupBlockCounts(blocks, groups, key) {
  const rows = Object.values(blocks.rows);
  if (key === "all_residents") return rows.map(row => row[0]);
  const estimates = groups.groups[key]?.estimates;
  if (!estimates) return null;
  return groups.block_tract.map((tract, i) => (estimates[tract]?.[0] ?? 0) * groups.fractions[i]);
}

export const isBeyondReach = status => status === "outside" || status === "alternate";

/** Sum the selected group beyond reach into hexagons. Unknown routes stay out, as in the headline. */
export function gapsByHex(statuses, counts, keys) {
  const sums = new Map();
  for (let i = 0; i < statuses.length; i++) {
    if (!isBeyondReach(statuses[i]) || !(counts[i] > 0)) continue;
    sums.set(keys[i], (sums.get(keys[i]) ?? 0) + counts[i]);
  }
  return sums;
}

export const HEX_BREAKS = [1, 50, 200, 500, 1000];
export const hexClass = count => HEX_BREAKS.findLastIndex(limit => count >= limit);
export const needClass = flagged => Math.min(flagged, 3);
