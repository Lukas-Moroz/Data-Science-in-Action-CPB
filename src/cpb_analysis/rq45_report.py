"""Static research figures and a portable offline RQ4/RQ5 report."""
from __future__ import annotations

import base64
from html import escape
import json
import os

import numpy as np
import pandas as pd

from .boundaries import load_display_boundaries

MODE_LABELS = {"drive": "Drive", "walk": "Walk", "bus": "Bus or walk"}


def write_rq45_report(root, frames, summary, cohort):
    output = root / "outputs/rq45"
    os.environ.setdefault("MPLCONFIGDIR", str(root / ".cache/matplotlib"))
    os.environ.setdefault("XDG_CACHE_HOME", str(root / ".cache"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch, Patch
    from matplotlib.lines import Line2D
    from matplotlib.collections import PatchCollection
    from matplotlib.path import Path as PlotPath

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                         "axes.spines.top": False, "axes.spines.right": False})
    boundaries = load_display_boundaries(root, county_fips="15003")
    modes = summary["modes"]
    thresholds = summary["threshold_minutes"]
    images = {}

    def save(fig, name, alt, bottom_pad=0):
        fig.tight_layout(rect=(0, bottom_pad, 1, 1))
        path = output / f"{name}.png"
        fig.savefig(path, dpi=155, bbox_inches="tight")
        plt.close(fig)
        images[name] = f'<figure><img src="data:image/png;base64,{base64.b64encode(path.read_bytes()).decode()}" alt="{escape(alt)}"><figcaption>{escape(alt)}</figcaption></figure>'

    def map_tracts(ax, colors):
        patches, facecolors = [], []
        for feature in boundaries["features"]:
            props = feature["properties"]
            geoid = str(props.get("GEOID", props.get("geoid", "")))
            geometry = feature["geometry"]
            polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
            for polygon in polygons:
                # Preserve holes: coastal water tracts can surround the entire
                # island. Filling only their outer ring hides the land tracts.
                vertices, codes = [], []
                for ring_index, coordinates in enumerate(polygon):
                    ring = np.asarray(coordinates, dtype=float)
                    area = np.sum(ring[:-1, 0] * ring[1:, 1] - ring[1:, 0] * ring[:-1, 1])
                    if (area > 0) != (ring_index == 0):
                        ring = ring[::-1]
                    vertices.extend(ring)
                    codes.extend([PlotPath.MOVETO] + [PlotPath.LINETO] * (len(ring)-2) + [PlotPath.CLOSEPOLY])
                patches.append(PathPatch(PlotPath(vertices, codes)))
                facecolors.append(colors.get(geoid, "#eeeeee"))
        ax.add_collection(PatchCollection(patches, facecolor=facecolors, edgecolor="white", linewidth=.25))
        ax.set(xlim=(-158.30, -157.63), ylim=(21.22, 21.73), xlabel="Longitude", ylabel="Latitude")
        ax.set_aspect(1 / np.cos(np.radians(21.4)))

    all_access = frames["rq4_tract_access"]
    access = all_access.loc[all_access.network.eq("banks_and_credit_unions")]
    palette = {"Higher need, lower access": "#8e2943", "Higher need, higher access": "#c9a0b3",
               "Lower need, lower access": "#94b4cb", "Lower need, higher access": "#22676b"}
    fig, axes = plt.subplots(1, len(modes), figsize=(6 * len(modes), 5.3), squeeze=False)
    for ax, mode in zip(axes[0], modes):
        selected = access.loc[access["mode"].eq(mode)].set_index("geoid")
        cutoff = selected.access_score_per_10000.median()
        colors = {}
        for geoid, row in selected.iterrows():
            if pd.isna(row.need_quintile):
                continue
            need_label = "Higher need" if row.need_quintile >= 4 else "Lower need"
            access_label = "lower access" if row.access_score_per_10000 <= cutoff else "higher access"
            colors[str(geoid)] = palette[f"{need_label}, {access_label}"]
        map_tracts(ax, colors)
        ax.set_title(f"{MODE_LABELS[mode]} ({thresholds[mode]:g} min)")
    fig.legend(handles=[Patch(color=c, label=n) for n, c in palette.items()] + [Patch(color="#eeeeee", label="Missing / excluded")],
               loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, 0))
    save(fig, "rq4_need_access_map", "Need × access, banks and mapped credit unions. Higher need = statewide quintiles 4–5; lower access = at or below the analyzed-tract median within each mode.", .13)

    q = frames["rq4_need_quintiles"]
    q = q.loc[q.network.eq("banks_and_credit_unions")]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.7))
    for mode in modes:
        selected = q.loc[q["mode"].eq(mode)].sort_values("need_quintile")
        label = f"{MODE_LABELS[mode]} ({thresholds[mode]:g} min)"
        axes[0].plot(selected.need_quintile, selected.mean_access_score_per_10000, marker="o", label=label)
        axes[1].plot(selected.need_quintile, selected.mean_nearest_minutes_among_finite_routes, marker="o", label=MODE_LABELS[mode])
    axes[0].set(ylabel="Competition-adjusted branches per 10,000 people", title="Access by tract need")
    axes[1].set(ylabel="Mean nearest branch travel time (minutes)", title="Travel time among finite routes")
    for ax in axes:
        ax.set(xlabel="Statewide tract need quintile (5 = highest)", xticks=range(1, 6))
        ax.legend(frameon=False, fontsize=8)
        ax.grid(axis="y", alpha=.2)
    save(fig, "rq4_access_by_need", f"Population-weighted access and travel-time summaries. Finite-route means omit journeys exceeding the {summary['max_journey_minutes']:g}-minute routing horizon; see the CSV for omitted population shares.")

    catchments = frames["rq5_mccully_catchments"]
    reference_site = frames["rq5_candidate_reach"].loc[lambda d: d.is_reference].iloc[0]
    fig, axes = plt.subplots(1, len(modes), figsize=(6 * len(modes), 5.3), squeeze=False)
    for ax, mode in zip(axes[0], modes):
        selected = catchments.loc[catchments["mode"].eq(mode) & catchments.network.eq("cpb")]
        colors = {str(row.geoid): ("#c55233" if row.target_only else "#1d7d89" if row.target_reachable else "#dce4e7")
                  for row in selected.itertuples()}
        map_tracts(ax, colors)
        ax.scatter(reference_site.longitude, reference_site.latitude, marker="*", s=85, c="#222222", zorder=3)
        ax.set(xlim=(reference_site.longitude-.09, reference_site.longitude+.07),
               ylim=(reference_site.latitude-.035, reference_site.latitude+.065))
        ax.set_title(f"{MODE_LABELS[mode]} ({thresholds[mode]:g} min)")
    fig.legend(handles=[Patch(color="#c55233", label="McCully only"), Patch(color="#1d7d89", label="McCully + other CPB"),
                        Patch(color="#dce4e7", label="Outside McCully catchment")],
               loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, 0))
    save(fig, "rq5_mccully_catchments", "Closeup of McCully's reach within the CPB network. Each tract's residents are assigned to one internal point; colors do not describe every individual household's journey. Gray tracts are outside the analyzed cohort.", .10)

    # Network-wide catchments: how many branches can each tract reach?
    destinations = pd.read_csv(root / "data/processed/rq45/destinations.csv", dtype={"bank_id": str})
    branches = destinations.loc[destinations.destination_type.eq("branch")]
    cpb_branches = branches.loc[branches.bank_id.eq("17308")]
    other_banks = branches.loc[branches.institution_type.eq("bank") & ~branches.bank_id.eq("17308")]
    credit_unions = branches.loc[branches.institution_type.eq("credit_union")]
    bins = [(0, 0, "No branch reachable", "#e4d3c8"), (1, 1, "1 branch", "#bfe0dd"),
            (2, 3, "2–3 branches", "#7fc0bf"), (4, 9, "4–9 branches", "#3a9097"),
            (10, 10**6, "10+ branches", "#14505a")]
    reach_rows = [("cpb", "CPB branches", cpb_branches),
                  ("banks_and_credit_unions", "All banks + credit unions", branches)]

    def reach_figure(name, xlim, ylim, alt, size):
        fig, axes = plt.subplots(len(reach_rows), len(modes), figsize=(size[0] * len(modes), size[1] * len(reach_rows)), squeeze=False)
        for row_axes, (network, label, points) in zip(axes, reach_rows):
            for ax, mode in zip(row_axes, modes):
                selected = all_access.loc[all_access["mode"].eq(mode) & all_access.network.eq(network)]
                colors = {}
                for tract in selected.itertuples():
                    count = int(tract.accessible_branch_count)
                    colors[str(tract.geoid)] = next(c for lo, hi, _, c in bins if lo <= count <= hi)
                map_tracts(ax, colors)
                ax.set(xlim=xlim, ylim=ylim, xlabel="", ylabel="")
                ax.set_xticks([]); ax.set_yticks([])
                ax.spines[["left", "bottom"]].set_visible(False)
                if network == "cpb":
                    ax.scatter(points.longitude, points.latitude, marker="o", s=34, c="#e0661f", edgecolor="white", linewidth=.8, zorder=4)
                else:
                    ax.scatter(other_banks.longitude, other_banks.latitude, marker="o", s=7, c="#37474f", alpha=.75, linewidth=0, zorder=3)
                    ax.scatter(credit_unions.longitude, credit_unions.latitude, marker="D", s=9, c="#7b3f9d", alpha=.85, linewidth=0, zorder=3)
                    ax.scatter(cpb_branches.longitude, cpb_branches.latitude, marker="o", s=26, c="#e0661f", edgecolor="white", linewidth=.7, zorder=4)
                covered = selected.loc[selected.accessible_branch_count.gt(0), "population"].sum() / selected.population.sum()
                ax.set_title(f"{label} · {MODE_LABELS[mode]} ({thresholds[mode]:g} min)\n{covered:.0%} of residents reach ≥1 branch", fontsize=10)
        handles = [Patch(color=c, label=l) for _, _, l, c in bins] + [Patch(color="#eeeeee", label="Excluded")]
        handles += [Line2D([], [], marker="o", ls="", c="#e0661f", mec="white", ms=7, label="CPB branch"),
                    Line2D([], [], marker="o", ls="", c="#37474f", ms=4, label="Other bank"),
                    Line2D([], [], marker="D", ls="", c="#7b3f9d", ms=4, label="Credit union")]
        fig.legend(handles=handles, loc="lower center", ncol=8, frameon=False, bbox_to_anchor=(.5, 0), fontsize=9)
        save(fig, name, alt, .06)

    reach_alt = ("Number of branches each tract can reach within the mode's travel budget, for the CPB network (top) and every FDIC bank and mapped NCUA credit-union office (bottom). "
                 "Tracts are shaded by reachable branch count using each tract's single internal point; points mark branch locations. Percentages are shares of the analyzed cohort's residents.")
    reach_figure("rq5_network_reach_island", (-158.30, -157.63), (21.22, 21.73), "Island-wide. " + reach_alt, (5, 4.2))
    reach_figure("rq5_network_reach_honolulu", (-157.98, -157.72), (21.24, 21.42), "Urban Honolulu close-up. " + reach_alt, (6, 4.6))

    ranks = frames["rq5_candidate_reach"]
    fig, axes = plt.subplots(1, len(modes), figsize=(6 * len(modes), 5), squeeze=False)
    for ax, mode in zip(axes[0], modes):
        selected = ranks.loc[ranks["mode"].eq(mode)]
        top = selected.loc[~selected.is_reference].nlargest(8, "new_population").iloc[::-1]
        ax.barh(top.branch_name, top.new_population, color="#247b86", label="All newly covered residents")
        ax.barh(top.branch_name, top.new_high_need_population, color="#c55233", label="Residents in highest-need tracts")
        reference = selected.loc[selected.is_reference, "new_population"].iloc[0]
        ax.axvline(reference, c="#222222", ls="--", label="Restore McCully")
        ax.set(title=MODE_LABELS[mode], xlabel="Additional residents reached")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, 0))
    save(fig, "rq5_candidate_reach", "Top tract centers by additional CPB reach after removing McCully. The reference restores McCully to the same base network. Orange marks residents of statewide need quintile 5.", .10)

    curves = frames["rq5_coverage_curves"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))
    for ax, objective, column, title in zip(axes, ["population", "high_need_population"],
                                          ["cumulative_new_population", "cumulative_new_high_need_population"],
                                          ["Maximize population reached", "Maximize highest-need population reached"]):
        for mode in modes:
            selected = curves.loc[curves["mode"].eq(mode) & curves.objective.eq(objective)]
            ax.plot(selected.sites_added, selected[column], marker="o", label=MODE_LABELS[mode])
        ax.set(title=title, xlabel="Sites added to CPB network excluding McCully", ylabel="Cumulative additional residents", xticks=[0, 1, 2, 3])
        ax.legend(frameon=False)
        ax.grid(axis="y", alpha=.2)
    save(fig, "rq5_coverage_curve", "Greedy one-to-three-site screening with exact coverage unions. McCully's reference address is an eligible site. The heuristic is not proof of a globally optimal site set.")

    if "rq5_deposits_and_reach" in frames:
        fig, ax = plt.subplots(figsize=(8, 5))
        for mode in modes:
            selected = frames["rq5_deposits_and_reach"].loc[lambda d: d["mode"].eq(mode)]
            ax.scatter(selected.relative_score, selected.new_population, s=14, alpha=.65, label=MODE_LABELS[mode])
        ax.set(xlabel="Supplied relative deposit score", ylabel="Additional CPB residents reached", title="Deposits and reach")
        ax.legend(frameon=False)
        save(fig, "rq5_deposits_reach", "Matched, externally supplied deposit scores and marginal reach. Unmatched sites remain missing in the CSV.")

    def table(frame):
        return '<div class="scroll">' + frame.to_html(index=False, escape=True, na_rep="Unavailable", float_format=lambda x: f"{x:,.2f}") + '</div>'

    unique = frames["rq5_mccully_unique_reach"][["mode", "network", "target_reachable_population", "target_only_population", "target_only_high_need_population"]]
    gaps = frames["rq4_equity_gaps"].loc[lambda d: d.network.eq("banks_and_credit_unions"),
        ["mode", "contrast", "metric", "estimate", "ci_low", "ci_high", "interval_status"]]
    top = ranks.loc[~ranks.is_reference].groupby("mode", sort=False).head(10)[[
        "mode", "rank", "site_id", "latitude", "longitude", "new_population", "new_high_need_population", "additional_population_vs_reference"]]
    high_need_top = frames["rq5_high_need_sites"].groupby("mode", sort=False).head(5)[[
        "mode", "rank_among_high_need_sites", "site_id", "new_population",
        "new_high_need_population", "additional_population_vs_reference"]]
    source_name = escape(summary["source"])
    limitations = [
        "Results cover Oʻahu and the common routed tract cohort, not all Hawaiʻi. Inputs outside the archived Oʻahu road extract fail validation.",
        "All residents in a tract share one origin point. It is the Census Gazetteer internal point, except for tracts whose point lies more than the snap limit from the road network (typically large rural tracts); those use an in-tract road node near the median of the tract's road nodes as a proxy for where residents live. This can miss within-tract access differences and small McCully-only catchments. These counts are potential geographic reach, not actual customers or deposits retained.",
        "The need index is the equal-weight mean of statewide percentile ranks for poverty, no vehicle, no internet, limited English, disability and age 65+. It is a screening assumption, not an ALICE classification or a probability of being unbanked. Race does not enter the need score.",
        "NHPI uses the ACS race-alone definition. Multiracial NHPI people are not included in that group. Group-weighted tract comparisons are ecological associations, not individual travel estimates.",
        "The access score assumes equal branch capacity and shares each reachable branch among residents in its catchment. It does not model staffing, opening hours, eligibility for credit-union membership or demand from commuters.",
        "Drive times use OSM roads and posted or assumed free-flow speeds. Walking and endpoint connectors use assumed speeds. Turn restrictions, traffic, node barriers and wheelchair accessibility are not modeled.",
        "Bus-or-walk results use one scheduled departure, actual GTFS waiting and transfers, and bounded walks. They exclude Skyline rail, real-time delays and guaranteed connections. The 10-, 15- and 30-minute default mode budgets are scenarios, not estimated travel preferences.",
        "Any origin or branch that cannot be snapped to the road network is excluded across every mode to preserve a common comparison cohort. Credit unions without matched coordinates are excluded separately. Such exclusions can overstate McCully-only reach and affect equity comparisons; inspect both audit files.",
        "Bootstrap intervals resample geographic blocks with access scores and need quintiles held fixed. They do not include Census survey margins of error, routing error or alternate need-index weights. No hypothesis is automatically declared proved.",
        "New-reach rankings hold the remaining CPB network fixed after removing McCully. Candidate internal points are not verified parcels, and the greedy coverage curve ignores costs, leases and cannibalization.",
    ]
    optional = images.get("rq5_deposits_reach", "<p>The deposits × reach chart is available with <code>--deposit-scores</code>. No original fitted deposit model or matching candidate scores were supplied, so this run ranks geographic reach only.</p>")
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>RQ4 and RQ5: branch access and McCully reach</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;max-width:1280px;margin:36px auto;padding:0 22px;color:#17343e}}h1,h2{{line-height:1.2}}figure{{margin:30px 0}}img{{width:100%;height:auto}}figcaption{{font-size:13px;color:#45616b}}table{{border-collapse:collapse;font-size:12px;width:100%}}td,th{{padding:7px;border-bottom:1px solid #c9d6da;text-align:left}}.scroll{{overflow-x:auto}}code{{background:#edf3f5;padding:2px 5px}}</style>
<h1>Branch access equity and McCully's unique reach</h1>
<p>RQ4: Who has the weakest branch access? RQ5: Who does McCully reach that other branches don't?</p>
<p>Source: <strong>{source_name}</strong>, PowerPoint export pages 15–18. The newer Mid-data PDF is excluded. Analysis geography: Oʻahu. Census 2019–2023 estimates, FDIC June 2026 and NCUA June 2026 branches. Bus scenario: {summary['service_date']} at {summary['departure_time_hawaii']} Pacific/Honolulu.</p>
<p>The common routed cohort contains <strong>{summary['tracts_analyzed']:,} tracts and {summary['population_analyzed']:,.0f} residents</strong>. Unknown snaps exclude {summary['excluded_population_unknown_snaps']:,.0f} residents from this comparison. {summary['credit_union_geocodes_oahu_unmatched']} Oʻahu credit-union offices lack matched geocodes. Modeled institutions: {summary['network_branch_counts']['banks']} bank branches and {summary['network_branch_counts']['banks_and_credit_unions']-summary['network_branch_counts']['banks']} credit-union offices.</p>
<h2>RQ4: Access and tract need</h2>
<p>A branch serving many reachable residents contributes less access per person. The score sums those competition-adjusted contributions across every branch reachable from a tract. The tables also report unadjusted branch counts and nearest travel times.</p>
{images['rq4_need_access_map']}{images['rq4_access_by_need']}
<h2>RQ4: Equity gaps</h2><p>Differences are highest-minus-lowest need and NHPI-minus-other population-weighted tract access. Negative access-score differences indicate lower access for the first group. Coverage differences use fractions, so 0.10 means 10 percentage points. Intervals describe spatial resampling stability.</p>{table(gaps)}
<h2>Reach of the CPB network versus every bank and credit union</h2><p>Each tract is shaded by how many branches it can reach within the scenario's travel budget. Top row: CPB only. Bottom row: all FDIC full-service bank branches and mapped NCUA credit-union offices.</p>{images['rq5_network_reach_honolulu']}{images['rq5_network_reach_island']}
<h2>RQ5: What rebuilding McCully protects</h2><p>“McCully only” means reachable at the selected threshold with no alternative in the named network. CPB-only coverage and coverage considering every modeled bank or credit union answer different questions.</p>{table(unique)}{images['rq5_mccully_catchments']}
<h2>RQ5: Where another site adds reach</h2>{images['rq5_candidate_reach']}{table(top)}
<h2>H5: Candidates located in highest-need tracts</h2><p>This shortlist restricts sites to statewide need quintile 5. A site's own tract need differs from the number of high-need residents it reaches. Positive additional population versus the reference means the site adds more geographic reach than restoring McCully under the same scenario.</p>{table(high_need_top)}
{images['rq5_coverage_curve']}{optional}
<h2>Assumptions and limits</h2><ul>{''.join('<li>'+escape(item)+'</li>' for item in limitations)}</ul>
<h2>Reproduce and inspect</h2><p>Run <code>PYTHONPATH=src python -m cpb_analysis run</code> from the repository. The run is offline and reuses travel matrices only when inputs, routing code and settings match their recorded hashes. CSVs, audits, metadata and PNG figures are beside this report. Raw sources and provenance manifests are retained under <code>data/raw/</code>.</p>
<p>Road data © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors, ODbL</a>. Schedules from <a href="https://www.thebus.org/transitdata/">TheBus GTFS</a>. Tract boundaries and demographics from the U.S. Census Bureau. Branch data from FDIC and NCUA.</p>
</html>'''
    (output / "report.html").write_text(html, encoding="utf-8")
