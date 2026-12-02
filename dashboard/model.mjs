export function curveLookup(summary) {
  const entries = new Map();
  for (const [key, values] of Object.entries(summary.curves)) {
    for (const valuesForGroup of values) {
      const row = Object.fromEntries(summary.curve_columns.map((name, i) => [name, valuesForGroup[i]]));
      const index = `${key}/${row.minutes}`;
      if (!entries.has(index)) entries.set(index, new Map());
      entries.get(index).set(row.group, row);
    }
  }
  return (mode, network, minute) => entries.get(`${mode}/${network}/${minute}`) ?? new Map();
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
