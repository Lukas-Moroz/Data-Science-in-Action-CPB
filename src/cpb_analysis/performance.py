"""Descriptive H2 checks for McCully and its surrounding bank branches.

Ratios and nearby residuals diagnose a model's errors; they do not identify
the cause of those errors or the deposits a relocation would retain.
"""

from __future__ import annotations

from pathlib import Path
import re

import numpy as np
import pandas as pd

from .geo import haversine_km


def load_cpb_history(path: str | Path) -> pd.DataFrame:
    """Read the supplied wide CPB history, converting $thousands to dollars.

    Reported zero deposits remain zero and receive a ``reported_zero`` status.
    They must not be treated as confirmed closures or missing observations.
    Blank deposit cells remain missing, rather than being replaced by zero.
    """
    source = pd.read_csv(path, dtype=str)
    source.columns = source.columns.str.strip()
    source = source.loc[:, ~source.columns.str.startswith("Unnamed:")]
    rename = {
        "UNINUMBR": "branch_id",
        "NAMEBR": "branch_name",
        "CERT": "bank_id",
        "STCNTYBR": "county_fips",
        "SIMS_LATITUDE": "latitude",
        "SIMS_LONGITUDE": "longitude",
    }
    missing = set(rename) - set(source)
    if missing:
        raise ValueError(f"CPB history is missing columns: {sorted(missing)}")
    year_columns = sorted(c for c in source if re.fullmatch(r"\d{4} DEPSUMBR", c))
    if len(year_columns) < 2:
        raise ValueError("CPB history needs at least two annual DEPSUMBR columns")
    source = source.rename(columns=rename)
    for column in ("branch_id", "bank_id", "county_fips"):
        source[column] = source[column].str.strip().str.replace(r"\.0$", "", regex=True)
        if source[column].isna().any() or source[column].eq("").any():
            raise ValueError(f"CPB history has a missing {column}")
    source["county_fips"] = source["county_fips"].str.zfill(5)
    if source["branch_id"].duplicated().any():
        raise ValueError("CPB history contains duplicate branch IDs")
    for column in ("latitude", "longitude"):
        source[column] = pd.to_numeric(source[column], errors="raise")
    history = source.melt(
        id_vars=list(rename.values()),
        value_vars=year_columns,
        var_name="year",
        value_name="deposits_dollars",
    )
    history["year"] = history["year"].str[:4].astype(int)
    history["deposits_dollars"] = pd.to_numeric(
        history["deposits_dollars"].str.replace(",", "", regex=False).str.strip(),
        errors="raise",
    ) * 1000.0
    if history["deposits_dollars"].lt(0).any():
        raise ValueError("CPB history contains negative deposits")
    history["deposit_status"] = np.select(
        [history["deposits_dollars"].isna(), history["deposits_dollars"].eq(0)],
        ["missing", "reported_zero"],
        default="positive",
    )
    return history.sort_values(["branch_id", "year"]).reset_index(drop=True)


def build_trend_summary(
    history: pd.DataFrame, target_id: str = "243616"
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return annual indexed trends and per-branch start/end growth.

    The peer median excludes the target and includes only branches reporting
    positive deposits in *every* year. Each branch is indexed to 100 in the
    first year before the median is calculated. A second median includes the
    target when eligible, for comparison with the presentation's cohort.
    ``growth_pct`` uses percentage units, e.g. 2 means a two percent increase.
    """
    if history.empty:
        raise ValueError("CPB history is empty")
    history = history.copy()
    history["branch_id"] = history["branch_id"].astype(str)
    if history.duplicated(["branch_id", "year"]).any():
        raise ValueError("CPB history contains duplicate branch/year observations")
    years = sorted(history["year"].unique().tolist())
    if len(years) < 2 or years != list(range(years[0], years[-1] + 1)):
        raise ValueError("Trend analysis requires at least two consecutive annual observations")
    if target_id not in history["branch_id"].values:
        raise ValueError(f"Target branch {target_id} is absent from CPB history")
    values = history.pivot(index="branch_id", columns="year", values="deposits_dollars")
    if values.lt(0).any().any():
        raise ValueError("CPB history contains negative deposits")
    first, last = years[0], years[-1]
    balanced = values.gt(0).all(axis=1)
    eligible = values.index[balanced]
    peers = eligible[eligible != target_id]
    indexed = values.div(values[first].where(values[first] > 0), axis=0) * 100.0
    target = values.loc[target_id]
    annual = pd.DataFrame({
        "year": years,
        "reference_year": first,
        "target_deposits_dollars": target.reindex(years).to_numpy(),
        "target_index": indexed.loc[target_id].reindex(years).to_numpy(),
        "peer_median_index": indexed.loc[peers, years].median(axis=0).to_numpy(),
        "balanced_cohort_median_index": indexed.loc[eligible, years].median(axis=0).to_numpy(),
        "peer_count": len(peers),
        "balanced_cohort_count": len(eligible),
    })
    metadata = history.drop_duplicates("branch_id").set_index("branch_id")
    growth = pd.DataFrame(index=values.index)
    growth["branch_name"] = metadata["branch_name"]
    growth["start_year"] = first
    growth["end_year"] = last
    growth["start_deposits_dollars"] = values[first]
    growth["end_deposits_dollars"] = values[last]
    growth["complete_positive_history"] = balanced
    growth["included_in_peer_median"] = balanced & (values.index != target_id)
    growth["growth_pct"] = (values[last].div(values[first]) - 1.0).mul(100).where(
        values[first].gt(0) & values[last].gt(0)
    )
    growth["reported_zero_years"] = values.eq(0).sum(axis=1)
    growth["missing_years"] = values.isna().sum(axis=1)
    return annual, growth.reset_index()


def analyze_performance(
    predictions: pd.DataFrame,
    history: pd.DataFrame,
    target_id: str = "243616",
    neighbor_radius_km: float = 1.0,
) -> tuple[dict, pd.DataFrame]:
    """Return a JSON-safe H2 summary and all branches within the target radius.

    Supply one held-out prediction per branch for a single deposit year, in
    dollars. The caller is responsible for ensuring predictions are out of
    fold. Nearby residual adjustment uses the geometric mean actual/predicted
    ratio of other banks only, without re-fitting the target's prediction.
    If no other-bank neighbors exist, adjusted measures are ``None``.
    """
    required = {
        "branch_id", "bank_id", "branch_name", "year", "latitude", "longitude",
        "deposits_dollars", "predicted_deposits_dollars",
    }
    missing = required - set(predictions)
    if missing:
        raise ValueError(f"Predictions are missing columns: {sorted(missing)}")
    if not np.isfinite(neighbor_radius_km) or neighbor_radius_km <= 0:
        raise ValueError("Neighbor radius must be positive and finite")
    frame = predictions.copy()
    frame["branch_id"] = frame["branch_id"].astype(str)
    frame["bank_id"] = frame["bank_id"].astype(str)
    if frame["branch_id"].duplicated().any() or frame["year"].nunique() != 1:
        raise ValueError("Predictions must contain one row per branch in a single year")
    numeric = frame[["deposits_dollars", "predicted_deposits_dollars"]].to_numpy(dtype=float)
    if not np.isfinite(numeric).all() or not (numeric > 0).all():
        raise ValueError("Performance comparisons require finite, positive deposits and predictions")
    coordinates = frame[["latitude", "longitude"]].to_numpy(dtype=float)
    if not np.isfinite(coordinates).all():
        raise ValueError("Performance comparisons require finite branch coordinates")
    frame["actual_predicted_ratio"] = frame["deposits_dollars"] / frame["predicted_deposits_dollars"]
    frame["log_residual"] = np.log(frame["actual_predicted_ratio"])
    matches = frame.loc[frame["branch_id"].eq(target_id)]
    if len(matches) != 1:
        raise ValueError(f"Target branch {target_id} must have exactly one prediction")
    target = matches.iloc[0]
    frame["distance_km"] = haversine_km(
        coordinates, np.array([[target["latitude"], target["longitude"]]], dtype=float)
    )[:, 0]
    frame["is_target"] = frame["branch_id"].eq(target_id)
    frame["is_cpb"] = frame["bank_id"].eq(target["bank_id"])
    neighbors = frame.loc[frame["distance_km"].le(neighbor_radius_km)].copy()
    neighbors["used_for_local_benchmark"] = ~neighbors["is_cpb"]
    local_peers = neighbors.loc[neighbors["used_for_local_benchmark"]]
    peer_ratio = float(np.exp(local_peers["log_residual"].mean())) if len(local_peers) else None
    ratio = float(target["actual_predicted_ratio"])
    cpb = frame.loc[frame["is_cpb"]]
    annual, growth = build_trend_summary(history, target_id)
    target_growth = growth.loc[growth["branch_id"].eq(target_id), "growth_pct"].iloc[0]
    last = annual.iloc[-1]
    summary = {
        "target_branch_id": target_id,
        "target_branch_name": str(target["branch_name"]),
        "prediction_year": int(target["year"]),
        "actual_deposits_dollars": float(target["deposits_dollars"]),
        "predicted_deposits_dollars": float(target["predicted_deposits_dollars"]),
        "actual_predicted_ratio": ratio,
        "cpb_branch_count": len(cpb),
        "cpb_rank_highest_ratio_first": int(1 + cpb["actual_predicted_ratio"].gt(ratio).sum()),
        "cpb_median_actual_predicted_ratio": float(cpb["actual_predicted_ratio"].median()),
        "all_branch_count": len(frame),
        "all_branch_ratio_percentile_midrank": float(100 * (
            frame["actual_predicted_ratio"].lt(ratio).sum()
            + 0.5 * frame["actual_predicted_ratio"].eq(ratio).sum()
        ) / len(frame)),
        "neighbor_radius_km": float(neighbor_radius_km),
        "other_bank_neighbor_count": len(local_peers),
        "other_bank_neighbor_geometric_mean_ratio": peer_ratio,
        "locally_adjusted_actual_predicted_ratio": ratio / peer_ratio if peer_ratio is not None else None,
        "all_other_bank_neighbors_below_prediction": bool(local_peers["actual_predicted_ratio"].lt(1).all()) if len(local_peers) else None,
        "trend_start_year": int(annual["year"].min()),
        "trend_end_year": int(annual["year"].max()),
        "target_growth_pct": float(target_growth) if pd.notna(target_growth) else None,
        "balanced_peer_count": int(last["peer_count"]),
        "balanced_peer_median_growth_pct": float(last["peer_median_index"] - 100) if pd.notna(last["peer_median_index"]) else None,
        "balanced_cohort_count_including_target_if_eligible": int(last["balanced_cohort_count"]),
        "balanced_cohort_median_growth_pct": float(last["balanced_cohort_median_index"] - 100) if pd.notna(last["balanced_cohort_median_index"]) else None,
        "interpretation": "Descriptive model diagnostics; nearby residuals may reflect omitted local factors. These comparisons do not establish branch management performance or a causal relocation benefit.",
    }
    return summary, neighbors.sort_values(["distance_km", "branch_id"]).reset_index(drop=True)
