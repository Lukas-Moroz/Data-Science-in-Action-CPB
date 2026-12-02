"""Offline figures and a self-contained HTML research report."""
from __future__ import annotations

from html import escape
from pathlib import Path
import base64
import os

import numpy as np
import pandas as pd


def write_report(output: Path, trends: pd.DataFrame, predictions: pd.DataFrame,
                 neighbors: pd.DataFrame, rankings: pd.DataFrame, metrics: pd.DataFrame,
                 summary: dict) -> None:
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11,
                         "axes.spines.top": False, "axes.spines.right": False})
    images = []
    def save(fig, name, alt):
        fig.tight_layout()
        path = output / name
        fig.savefig(path, dpi=160, bbox_inches="tight")
        plt.close(fig)
        encoded = base64.b64encode(path.read_bytes()).decode()
        images.append(f'<figure><img src="data:image/png;base64,{encoded}" alt="{escape(alt)}"></figure>')

    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(trends.year, trends.peer_median_index, marker="o", label=f"CPB peers (n={trends.peer_count.iloc[0]})", color="#137c8b")
    ax.plot(trends.year, trends.target_index, marker="o", label="McCully", color="#c45c24")
    ax.set(xlabel="Deposit year", ylabel=f"Deposit index ({trends.year.iloc[0]} = 100)", title="McCully and a fixed cohort of CPB peers")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=.2)
    save(fig, "h2_deposit_trends.png", "Annual indexed deposits for McCully and balanced CPB peers")

    fig, ax = plt.subplots(figsize=(7, 5.5))
    cpb = predictions.bank_id.astype(str).eq("17308")
    for mask, label, color in [(~cpb, "Other banks", "#a3b4be"), (cpb, "CPB", "#137c8b")]:
        ax.scatter(predictions.loc[mask, "predicted_deposits_dollars"] / 1e6,
                   predictions.loc[mask, "deposits_dollars"] / 1e6, label=label, color=color, s=26)
    t = predictions.loc[predictions.branch_id.astype(str).eq("243616")].iloc[0]
    ax.scatter(t.predicted_deposits_dollars / 1e6, t.deposits_dollars / 1e6, marker="*", s=180, color="#c45c24", label="McCully")
    low = min(predictions.deposits_dollars.min(), predictions.predicted_deposits_dollars.min()) / 1e6
    high = max(predictions.deposits_dollars.max(), predictions.predicted_deposits_dollars.max()) / 1e6
    ax.plot([low, high], [low, high], color="#555", linestyle="--", linewidth=1)
    ax.set(xscale="log", yscale="log", xlabel="Held-out geometric deposit estimate ($M, log scale)",
           ylabel="Reported deposits ($M, log scale)", title="Location-model diagnostics")
    ax.legend(frameon=False)
    save(fig, "h2_actual_vs_predicted.png", "Reported versus spatially held-out deposit estimates")

    top = rankings.loc[rankings.site_id.ne("mccully_anchor")].head(12).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 6))
    for pos, row in enumerate(top.itertuples()):
        ax.plot([row.relative_score_p025, row.relative_score_p975], [pos, pos], color="#137c8b", linewidth=2)
        ax.scatter(row.relative_score, pos, color="#137c8b", zorder=3)
    ax.set_yticks(range(len(top)), top.branch_name)
    ax.axvline(1, color="#c45c24", linestyle="--", label="McCully address = 1")
    ax.set(xlabel="Relative location score and 95% block-refit interval",
           title="Candidate screening: highest point estimates")
    ax.legend(frameon=False)
    save(fig, "h3_candidate_comparison.png", "Top candidate relative scores with block bootstrap intervals")

    oahu = rankings.loc[rankings.county_fips.astype(str).eq("15003") & rankings.site_id.ne("mccully_anchor")]
    network = predictions.loc[predictions.county_fips.astype(str).eq("15003")]
    fig, ax = plt.subplots(figsize=(8, 6))
    if len(oahu):
        points = ax.scatter(oahu.longitude, oahu.latitude, c=oahu.relative_score,
                            cmap="viridis", s=35, alpha=.85)
        fig.colorbar(points, ax=ax, label="Relative location score (McCully = 1)")
    ax.scatter(network.longitude, network.latitude, color="#333", marker="+", s=22, label="Modeled full-service branches")
    ax.scatter(t.longitude, t.latitude, color="#c45c24", marker="*", s=180, label="McCully")
    ax.set(xlabel="Longitude", ylabel="Latitude", title="Oʻahu candidate tract centers (no road basemap)")
    ax.set_aspect(1 / np.cos(np.radians(21.4)))
    ax.legend(frameon=False, fontsize=9)
    save(fig, "h3_oahu_candidate_map.png", "Oahu tract centers colored by relative candidate score")

    h2 = summary["h2"]
    settings = summary["settings"]
    ratio = h2["actual_predicted_ratio"]
    adjusted = h2["locally_adjusted_actual_predicted_ratio"]
    local_text = f"{adjusted:.2f}× after dividing by the nearby other-bank geometric mean ratio" if adjusted is not None else "unavailable because there are no nearby other-bank peers"
    top_table = rankings.loc[rankings.site_id.ne("mccully_anchor"), [
        "rank", "branch_name", "county_fips", "relative_score", "relative_score_p025",
        "relative_score_p975", "refit_win_fraction", "features_outside_training_range", "missing_features", "county_seen_in_training",
    ]].head(20).to_html(index=False, float_format=lambda v: f"{v:.3f}", escape=True)
    neighbors_table = neighbors[["branch_name", "bank_name", "distance_km", "actual_predicted_ratio", "used_for_local_benchmark"]].to_html(index=False, float_format=lambda v: f"{v:.3f}", escape=True)
    metric_table = metrics.to_html(index=False, float_format=lambda v: f"{v:,.3f}", escape=True)
    missingness_table = pd.read_csv(output / "feature_missingness.csv").to_html(
        index=False, float_format=lambda v: f"{v:.3f}", escape=True)
    limitations = f"""<ul>
<li>This is a newly fitted screening baseline. It does not reproduce the presentation's road-based model or its Liliha finding.</li>
<li>Distances are straight-line kilometers. Whole census tracts are assigned to centers. The nearest tract center approximates the local tract, and weighted tract median income is not a pooled household median.</li>
<li>The snapshot combines FDIC {settings['deposit_year']}, ACS 2023 five-year estimates and LODES 2022 workplace jobs. Results describe associations with different reference periods. The full-service filter yields {len(predictions)} modeled branches, versus 201 stated in the PDF; its additional exclusions are unavailable.</li>
<li>Spatial grid folds reduce overlap but do not guarantee independence across adjacent blocks. Preprocessing is fitted inside every training partition.</li>
<li>Candidate comparisons withhold McCully's whole grid block, remove its current branch from both candidate and reference competitor counts, and hold bank and age constant. They assume relocation, not an added CPB branch.</li>
<li>Refit win fractions measure model stability; they are not probabilities of business success. Intervals omit future outcomes, source measurement error, model choice and searching many sites. No automatic H3 pass/fail is assigned.</li>
<li>Tract centers can be unbuildable or inaccessible. Review feature extrapolation, leases, access, credit unions, customer origins, relocation costs and deposit retention before a business recommendation.</li>
<li>Exponentiated log estimates are geometric levels, not expected-dollar forecasts. Low deposits relative to a model do not establish operational underperformance.</li>
</ul>"""
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>CPB: McCully and candidate location research</title>
<style>body{{font:16px/1.55 system-ui,sans-serif;max-width:1120px;margin:40px auto;padding:0 22px;color:#19313b}}h1,h2{{line-height:1.2}}figure{{margin:28px 0}}img{{max-width:100%;height:auto}}table{{border-collapse:collapse;font-size:13px;width:100%}}td,th{{padding:8px;border-bottom:1px solid #ccd7dc;text-align:left}}.scroll{{overflow-x:auto}}code{{background:#eef3f5;padding:2px 5px}}</style>
<h1>McCully performance and candidate locations</h1>
<p>Research questions 3 and 4 are interpreted as H2 and H3, the third and fourth bullets on PDF page 5. This report uses downloaded evidence and a reproducible distance-based baseline.</p>
<p>Snapshot: {settings['deposit_year']}. Model rows: {len(predictions)}. Candidate centers: {len(rankings)-1}. Paired spatial refits: {settings['bootstrap']}. Assumed candidate age: {settings['candidate_age']:g} years.</p>
<h2>H2: Does McCully take in less than its location predicts?</h2>
<p>McCully reports ${h2['actual_deposits_dollars']/1e6:,.1f}M against a held-out geometric estimate of ${h2['predicted_deposits_dollars']/1e6:,.1f}M ({ratio:.2f}×). The local diagnostic is {local_text}, using {h2['other_bank_neighbor_count']} other-bank branches within 1 km.</p>
<p>Since {h2['trend_start_year']}, McCully grew {h2['target_growth_pct']:.1f}%, versus {h2['balanced_peer_median_growth_pct']:.1f}% for {h2['balanced_peer_count']} peers with positive deposits every year. The supplied CSV yields {h2['balanced_cohort_count_including_target_if_eligible']} eligible branches including McCully; the PDF states 24, so its cohort cannot be exactly reconstructed.</p>
{images[0]}{images[1]}<div class="scroll">{neighbors_table}</div>
<h2>Model validation</h2><p>Every branch receives a prediction from a model that excluded its spatial grid block. R² is measured on log deposits. The dollar MAE refers to geometric predictions.</p><div class="scroll">{metric_table}</div>
<h2>Missing feature coverage</h2><p>Missing values are imputed using training-partition medians. Radius income requires complete income coverage for tracts with households; a missing value can therefore affect multiple nearby sites. Candidate counts include the McCully reference. ACS margins of error are retained in the tract table but are not propagated into model intervals.</p><div class="scroll">{missingness_table}</div>
<h2>H3: Are there candidate locations that score above McCully?</h2>
<p>Each point estimate compares a hypothetical CPB branch with the same-age branch at McCully's address. Screening scores support further investigation, not a deposit forecast or final site recommendation.</p>
{images[2]}{images[3]}<div class="scroll">{top_table}</div>
<h2>Interpretation and limits</h2>{limitations}
<h2>Reproduce and inspect</h2><p>Run <code>PYTHONPATH=src python -m cpb_analysis run</code> from the repository. See <code>data/raw/manifest.json</code> for downloaded-source provenance and <code>outputs/run_metadata.json</code> for settings, input hashes and package versions. All CSV results and figure PNGs are beside this report.</p>
</html>"""
    (output / "report.html").write_text(html, encoding="utf-8")
