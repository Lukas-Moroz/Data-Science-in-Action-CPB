"""Huff gravity model of branch pull, from the dashboard's block-to-branch travel times.

The access measures ask whether a branch is within reach. The Huff model asks a
different question: given every branch's size and travel time, what share of a
block's residents would a branch be expected to draw? For block i and branch j,

    P_ij = A_j * t_ij^-decay / sum_k A_k * t_ik^-decay

where A is attractiveness and t is travel minutes. Branches beyond the travel
horizon, or with unknown routes, draw nothing. This is a model of likely pull,
not observed customers: no CPB customer data were used to fit it, so the decay
exponent is a planning assumption and is reported at several values.

Attractiveness is branch deposits. Banks use FDIC Summary of Deposits branch
deposits. Credit unions report shares and deposits for the whole institution
(NCUA Acct_018), so each office gets an equal share of its credit union's
total. Main offices book corporate deposits far beyond their walk-in draw, so
attractiveness is capped at a percentile of all branches.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

TICKS_PER_MINUTE = 2
ABOVE_LIMIT, UNKNOWN = 121, 255
DECAYS = (1.0, 2.0, 3.0)
DEFAULT_DECAY = 2.0
CAP_PERCENTILE = 90
MINIMUM_MINUTES = 1.0
MODES = ("drive", "walk", "bus")


def huff_probabilities(minutes, attractiveness, decay, minimum_minutes=MINIMUM_MINUTES):
    """Return the blocks × branches choice probabilities.

    ``minutes`` holds travel times with NaN or inf for branches that cannot be
    reached. Times below ``minimum_minutes`` are raised to it, so a branch on
    the block itself does not take an infinite weight. Rows with no reachable
    branch are all zero.
    """
    minutes = np.asarray(minutes, dtype=float)
    attractiveness = np.asarray(attractiveness, dtype=float)
    if minutes.ndim != 2 or minutes.shape[1] != attractiveness.shape[0]:
        raise ValueError("Travel times must be blocks × branches, matching the attractiveness vector")
    if not np.isfinite(decay) or decay < 0:
        raise ValueError("Decay must be finite and nonnegative")
    if not np.isfinite(attractiveness).all() or (attractiveness < 0).any():
        raise ValueError("Attractiveness must be known and nonnegative")
    reachable = np.isfinite(minutes)
    times = np.where(reachable, np.maximum(minutes, minimum_minutes), 1.0)
    weights = np.where(reachable, attractiveness * times ** -decay, 0.0)
    totals = weights.sum(axis=1, keepdims=True)
    return np.divide(weights, totals, out=np.zeros_like(weights), where=totals > 0)


def decode_minutes(codes):
    """Convert the what-if byte encoding to minutes; codes above 60 minutes or unknown become inf/NaN."""
    codes = np.asarray(codes)
    minutes = codes.astype(float) / TICKS_PER_MINUTE
    minutes[codes == ABOVE_LIMIT] = np.inf
    minutes[codes == UNKNOWN] = np.nan
    return minutes


def branch_attractiveness(root, locations: pd.DataFrame, cap_percentile=CAP_PERCENTILE):
    """Deposits in thousands of dollars for each location row, before and after the cap."""
    root = Path(root)
    sod = pd.DataFrame([row["data"] for row in json.loads((root / "data/raw/fdic_hi_sod_2026.json").read_text())["data"]])
    deposits = sod.assign(UNINUMBR=sod.UNINUMBR.astype(str)).set_index("UNINUMBR").DEPSUMBR.astype(float)
    with zipfile.ZipFile(root / "data/raw/rq45_credit_unions/call-report-data-2026-06.zip") as archive:
        shares = pd.read_csv(archive.open("FS220.txt"), usecols=["CU_NUMBER", "ACCT_018"], dtype={"CU_NUMBER": str},
                             low_memory=False).set_index("CU_NUMBER").ACCT_018.astype(float)
        offices = pd.read_csv(archive.open("Credit Union Branch Information.txt"), usecols=["CU_NUMBER"],
                              dtype={"CU_NUMBER": str}, low_memory=False).CU_NUMBER.value_counts()
    raw = pd.Series(np.nan, index=locations.index)
    banks = locations.institution_type.eq("bank")
    raw[banks] = locations.loc[banks, "destination_id"].map(deposits).to_numpy()
    unions = locations.institution_type.eq("credit_union")
    numbers = locations.loc[unions, "bank_id"].str.removeprefix("ncua_")
    # NCUA reports dollars; FDIC reports thousands.
    raw[unions] = (numbers.map(shares) / numbers.map(offices) / 1000).to_numpy()
    if raw.isna().any():
        missing = locations.loc[raw.isna(), "destination_id"].tolist()
        raise ValueError(f"No deposits found for {len(missing)} branches, e.g. {missing[:3]}")
    cap = float(np.percentile(raw, cap_percentile))
    return raw, raw.clip(upper=cap), cap


def run_huff(root, output=None, decays=DECAYS):
    """Write block shares, branch pull and a summary for each mode and decay to outputs/huff."""
    root = Path(root)
    output = Path(output) if output else root / "outputs/huff"
    routes = np.load(root / "outputs/access_dashboard/whatif_routes.npz")
    locations = pd.read_csv(root / "outputs/access_dashboard/locations.csv", dtype={"destination_id": str, "bank_id": str})
    locations = locations.set_index("destination_id", drop=False).loc[routes["branch_ids"]].reset_index(drop=True)
    blocks = pd.read_csv(root / "outputs/access_dashboard/blocks.csv", usecols=["block_geoid", "population"],
                         dtype={"block_geoid": str})
    if blocks.block_geoid.tolist() != routes["block_ids"].tolist():
        raise ValueError("Block order differs between blocks.csv and the what-if route matrix")
    raw, attractiveness, cap = branch_attractiveness(root, locations)
    cpb = routes["cpb"].astype(bool)
    population = blocks.population.to_numpy(float)
    names = {"sod": "FDIC Summary of Deposits (branch deposits, 2026)", "ncua": "NCUA call report, June 2026 (Acct_018)"}
    shares, pull, summary = {"block_geoid": blocks.block_geoid, "population": population}, locations[
        ["destination_id", "destination_name", "institution_type", "address", "latitude", "longitude"]].copy(), {}
    pull["cpb"] = cpb
    pull["deposits_thousands"] = raw.round(0)
    pull["attractiveness"] = attractiveness.round(0)
    for mode in MODES:
        minutes = decode_minutes(routes[f"branches_{mode}"])
        unknown = np.isnan(minutes).all(axis=1)
        for decay in decays:
            probability = huff_probabilities(minutes, attractiveness.to_numpy(), decay)
            share = probability[:, cpb].sum(axis=1)
            counted = probability.sum(axis=1) > 0
            key = f"{mode}_decay{decay:g}"
            shares[f"cpb_share_{key}"] = np.where(counted, share, np.nan).round(4)
            pull[f"expected_residents_{key}"] = (population @ probability).round(0)
            summary[key] = {
                "mode": mode, "decay": decay,
                "cpb_expected_residents": round(float(population @ share)),
                "cpb_share_of_counted_residents": round(float(population @ share / population[counted].sum()), 4),
                "residents_with_no_branch_in_horizon": round(float(population[~counted & ~unknown].sum())),
                "residents_with_unknown_routes": round(float(population[unknown].sum())),
            }
    bank_deposits = raw[locations.institution_type.eq("bank").to_numpy()]
    output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(shares).to_csv(output / "block_cpb_share.csv", index=False)
    pull.to_csv(output / "branch_pull.csv", index=False)
    meta = {
        "formula": "P_ij = A_j * t_ij^-decay / sum_k A_k * t_ik^-decay, over branches within 60 minutes",
        "attractiveness": f"branch deposits (thousands of dollars), capped at the {CAP_PERCENTILE}th percentile ({cap:,.0f})",
        "credit_unions": "institution shares and deposits split equally across its offices",
        "minimum_minutes": MINIMUM_MINUTES, "decays": list(decays), "default_decay": DEFAULT_DECAY,
        "branches": int(len(locations)), "cpb_branches": int(cpb.sum()),
        "cpb_share_of_oahu_bank_deposits": round(float(raw[cpb].sum() / bank_deposits.sum()), 4),
        "sources": names, "results": summary,
        "caveat": "Modeled pull, not observed customers. No CPB customer data were used, so decay is assumed.",
    }
    (output / "summary.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def plot_huff(root, output=None, decay=DEFAULT_DECAY):
    """Draw prototype figures: CPB's pull against its island average, branch pull, and the decay sensitivity."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import LinearSegmentedColormap, Normalize, TwoSlopeNorm
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from shapely.geometry import shape

    root = Path(root)
    output = Path(output) if output else root / "outputs/huff"
    meta = json.loads((output / "summary.json").read_text())
    shares = pd.read_csv(output / "block_cpb_share.csv", dtype={"block_geoid": str})
    pull = pd.read_csv(output / "branch_pull.csv", dtype={"destination_id": str})
    territory = json.loads((root / "dashboard/data/whatif/territory.geojson").read_text())
    shapes = [feature["geometry"] for feature in territory["features"] if feature["properties"]["kind"] == "block"]
    if len(shapes) != len(shares):
        raise ValueError("Block shapes and Huff shares differ in length")
    names = {feature["id"]: feature["properties"]["name"]
             for feature in json.loads((root / "dashboard/data/institutions.geojson").read_text())["features"]}
    rings, owners = [], []
    for i, geometry in enumerate(shapes):
        for polygon in [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]:
            rings.append(np.asarray(polygon[0]))
            owners.append(i)
    owners = np.asarray(owners)
    # People per km², to fade sparsely settled blocks as the dashboard does.
    area = np.array([shape(g).area for g in shapes]) * 111.32 ** 2 * np.cos(np.radians(21.45))
    density = shares.population.to_numpy() / np.maximum(area, 1e-6)
    alpha = np.interp(np.log10(np.maximum(density, 1)), [0, np.log10(50), np.log10(500), np.log10(3000)], [.08, .3, .7, .95])
    diverging = LinearSegmentedColormap.from_list("pull", ["#a4532b", "#eba66c", "#f3efe2", "#7fb3d8", "#1f5f94"])
    aspect = 1 / np.cos(np.radians(21.45))
    cpb, others = pull[pull.cpb], pull[~pull.cpb]

    blank = "#e3e6ea"  # cool gray, so it never reads as the cream island average
    blank_label = "No residents, no branch within 60 min, or route unknown"

    def base(ax):
        ax.set_facecolor("white")
        ax.add_collection(PolyCollection(rings, facecolors=blank, edgecolors="none"))
        ax.set_aspect(aspect)
        ax.set_xlim(-158.29, -157.64)
        ax.set_ylim(21.245, 21.72)
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_visible(False)

    def blocks(ax, values, average):
        norm = TwoSlopeNorm(vcenter=average, vmin=0, vmax=min(1, 3 * average))
        colors = diverging(norm(np.nan_to_num(values, nan=average)))
        colors[:, 3] = np.where(np.isnan(values), 0, alpha)
        ax.add_collection(PolyCollection(rings, facecolors=colors[owners], edgecolors="none"))
        return norm

    def footer(fig, text):
        fig.text(.01, .005, text, fontsize=11, color="#444", wrap=True)

    note = ("Modeled pull, not observed customers. Attractiveness = branch deposits (FDIC SOD 2026; credit unions: NCUA shares split "
            "evenly by office), capped at the 90th percentile. Blocks fade where few people live.")
    key = f"drive_decay{decay:g}"
    average = meta["results"][key]["cpb_share_of_counted_residents"]
    fig, ax = plt.subplots(figsize=(13.3, 8.4), dpi=150)
    base(ax)
    norm = blocks(ax, shares[f"cpb_share_{key}"].to_numpy(), average)
    ax.scatter(others.longitude, others.latitude, s=7, c="#555", marker="s", linewidths=0, label="Other bank or credit union")
    ax.scatter(cpb.longitude, cpb.latitude, s=48, c="#15191b", marker="D", edgecolors="white", linewidths=1, label="CPB branch")
    bar = fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=diverging), ax=ax, shrink=.5, pad=.01,
                       format=matplotlib.ticker.PercentFormatter(1, decimals=0))
    bar.set_label(f"Modeled chance a resident banks with CPB (island average {average:.0%})", fontsize=12)
    bar.ax.tick_params(labelsize=11)
    ax.set_title(f"Where CPB pulls more, or less, than its island average ({average:.0%})", loc="left", fontsize=19, fontweight="bold", pad=30)
    ax.text(0, 1.005, f"Huff model on drive times, distance decay {decay:g}. Blue: CPB pulls above its average. Orange: competitors pull harder.",
            transform=ax.transAxes, fontsize=13, color="#333", va="bottom")
    handles, _ = ax.get_legend_handles_labels()
    ax.legend(handles=handles + [Patch(facecolor=blank, label=blank_label)], loc="lower left", frameon=True, fontsize=12)
    footer(fig, note)
    fig.savefig(output / f"cpb_share_{key}.png", bbox_inches="tight")
    plt.close(fig)

    column = f"expected_residents_{key}"
    label = cpb.destination_id.map(names).fillna(cpb.address).str.replace("\u2018", "\u02bb").str.replace("\u2019", "\u02bb")
    # The main office's source name is the bank's own name; show its address instead.
    label = label.where(label != "Central Pacific Bank", "Main office, " + cpb.address)
    ranked = cpb.assign(name=label).sort_values(column)
    low, high = (ranked[f"expected_residents_drive_decay{d:g}"] for d in (DECAYS[-1], DECAYS[0]))
    fig, ax = plt.subplots(figsize=(13.3, 7.5), dpi=150)
    ax.barh(ranked.name, ranked[column], color="#3b8cc4")
    upper = np.maximum(np.maximum(low, high), ranked[column]).to_numpy()
    ax.errorbar(ranked[column], ranked.name, xerr=[(ranked[column] - np.minimum(low, high)).clip(0),
                (np.maximum(low, high) - ranked[column]).clip(0)], fmt="none", ecolor="#15191b", capsize=3, lw=1)
    gap = upper.max() * .012
    # Labels sit past the whisker so no line crosses a number.
    for y, (value, end) in enumerate(zip(ranked[column], upper)):
        ax.text(end + gap, y, f"{value:,.0f}", va="center", ha="left", fontsize=11, color="#15191b")
    ax.set_xlim(0, upper.max() * 1.12)
    ax.tick_params(labelsize=11)
    ax.xaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    ax.set_xlabel("Modeled residents drawn (drive)", fontsize=12)
    ax.set_title("Each CPB branch's modeled pull", loc="left", fontsize=19, fontweight="bold", pad=30)
    ax.text(0, 1.01, f"Bars and numbers: decay {decay:g}. Whiskers: range across decay {DECAYS[0]:g} to {DECAYS[-1]:g}.",
            transform=ax.transAxes, fontsize=13, color="#333")
    ax.spines[["top", "right"]].set_visible(False)
    footer(fig, "Modeled pull, not observed customers. Residents are split across all reachable branches by size and drive time.")
    fig.savefig(output / f"cpb_branch_pull_{key}.png", bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, len(DECAYS), figsize=(16, 6.4), dpi=130)
    island_shares = []
    for ax, value in zip(axes, DECAYS):
        base(ax)
        share = meta["results"][f"drive_decay{value:g}"]["cpb_share_of_counted_residents"]
        island_shares.append(share)
        blocks(ax, shares[f"cpb_share_drive_decay{value:g}"].to_numpy(), share)
        ax.scatter(cpb.longitude, cpb.latitude, s=22, c="#15191b", marker="D", edgecolors="white", linewidths=.6)
        label = {1: "slow fade", 3: "fast fade"}.get(value, "default")
        ax.set_title(f"Decay {value:g} ({label})\nCPB island share {share:.1%}", fontsize=15)
    fig.suptitle("Does the assumed distance decay change the picture?", x=.01, y=.99, ha="left", fontsize=19, fontweight="bold")
    fig.text(.01, .875, "Each panel compares blocks with its own island average: "
             + ", ".join(f"{share:.1%}" for share in island_shares) + " for decay "
             + ", ".join(f"{value:g}" for value in DECAYS) + ".", fontsize=13, color="#333")
    # One shared key: each panel's scale is centered on its own average.
    key_ax = fig.add_axes([.12, .1, .38, .03])
    relative = fig.colorbar(matplotlib.cm.ScalarMappable(norm=Normalize(0, 1), cmap=diverging), cax=key_ax,
                            orientation="horizontal", ticks=[0, .5, 1])
    relative.ax.set_xticklabels(["Competitors pull harder", "Panel average", "CPB pulls more"], fontsize=12)
    fig.legend(handles=[Line2D([], [], marker="D", ls="", color="#15191b", markeredgecolor="white", markersize=8, label="CPB branch"),
                        Patch(facecolor=blank, label=blank_label)],
               loc="lower right", bbox_to_anchor=(.99, .05), frameon=False, fontsize=12)
    footer(fig, "Modeled pull, not observed customers. Blocks fade where few people live.")
    fig.subplots_adjust(left=.005, right=.995, top=.76, bottom=.2, wspace=.02)
    fig.savefig(output / "cpb_share_drive_sensitivity.png", bbox_inches="tight")
    plt.close(fig)
