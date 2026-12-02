"""Spatially held-out ridge estimates and paired candidate comparisons.

Predictions exponentiate log-dollar estimates without a smearing correction.
They are conditional geometric deposit levels, not expected-dollar forecasts.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .features import LOCATION_FEATURES


def spatial_groups(frame: pd.DataFrame, cell_km: float = 5.0) -> np.ndarray:
    """Approximate 5 km grid blocks, separated by county; not road catchments."""
    if cell_km <= 0:
        raise ValueError("cell_km must be positive")
    east = np.floor(frame.longitude.to_numpy() * 111.32 * np.cos(np.radians(21)) / cell_km)
    north = np.floor(frame.latitude.to_numpy() * 111.32 / cell_km)
    return np.array([f"{c}:{int(x)}:{int(y)}" for c, x, y in zip(frame.county_fips, east, north)])


def make_model(location: bool = True, alpha: float = 10.0) -> Pipeline:
    if alpha <= 0:
        raise ValueError("alpha must be positive")
    numeric = ["branch_age"] + (list(LOCATION_FEATURES) if location else [])
    transform = ColumnTransformer([
        ("numeric", Pipeline([
            ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scale", StandardScaler()),
        ]), numeric),
        ("categories", OneHotEncoder(handle_unknown="ignore", sparse_output=False),
         ["bank_id", "county_fips"]),
    ])
    return Pipeline([("features", transform), ("ridge", Ridge(alpha=alpha))])


def spatial_splits(groups: np.ndarray, folds: int = 5, seed: int = 42):
    """Assign entire grid blocks to folds deterministically for a given seed."""
    unique = np.unique(groups)
    if folds < 2 or len(unique) < folds:
        raise ValueError(f"Need at least {folds} geographic blocks; found {len(unique)}")
    rng = np.random.default_rng(seed)
    rng.shuffle(unique)
    for held_out in np.array_split(unique, folds):
        test = np.flatnonzero(np.isin(groups, held_out))
        train = np.flatnonzero(~np.isin(groups, held_out))
        yield train, test


def cross_validate(frame: pd.DataFrame, *, folds: int = 5, seed: int = 42,
                   cell_km: float = 5.0, alpha: float = 10.0):
    """Return every branch's held-out prediction and baseline/location metrics."""
    if frame.branch_id.duplicated().any():
        raise ValueError("Training requires one observation per branch")
    if (frame.deposits_dollars <= 0).any() or frame.deposits_dollars.isna().any():
        raise ValueError("Training deposits must be positive and nonmissing")
    y = np.log(frame.deposits_dollars.to_numpy(dtype=float))
    groups = spatial_groups(frame, cell_km)
    output = frame.copy().reset_index(drop=True)
    output["spatial_group"] = groups
    metrics = []
    for location, name in [(False, "baseline"), (True, "location")]:
        pred = np.full(len(frame), np.nan)
        for fold, (train, test) in enumerate(spatial_splits(groups, folds, seed)):
            model = make_model(location, alpha)
            model.fit(frame.iloc[train], y[train])
            pred[test] = model.predict(frame.iloc[test])
            output.loc[test, "fold"] = fold
        dollars = np.exp(pred)
        metrics.append({"model": name, "n_branches": len(frame), "n_blocks": len(np.unique(groups)),
                        "r2_log_deposits": float(r2_score(y, pred)),
                        "spearman": float(spearmanr(y, pred).statistic),
                        "mae_dollars_geometric_prediction": float(mean_absolute_error(np.exp(y), dollars))})
        output[f"{name}_predicted_deposits_dollars"] = dollars
        if location:
            output["predicted_deposits_dollars"] = dollars
            output["oof_log_residual"] = y - pred
    output["fold"] = output["fold"].astype(int)
    return output, pd.DataFrame(metrics)


def rank_candidates(training: pd.DataFrame, candidates: pd.DataFrame, *,
                    target_id: str = "243616", n_bootstrap: int = 200,
                    seed: int = 42, cell_km: float = 5.0, alpha: float = 10.0):
    """Paired spatial-block refits relative to McCully's hypothetical address.

    McCully's whole spatial block is withheld from every fit. Each candidate
    and the anchor use the same bank, branch age and relocation inventory.
    Frequencies describe refit stability, NOT a probability of future success.
    """
    if n_bootstrap < 2:
        raise ValueError("n_bootstrap must be at least 2")
    targets = np.flatnonzero(training.branch_id.astype(str).to_numpy() == target_id)
    anchors = np.flatnonzero(candidates.site_id.to_numpy() == "mccully_anchor")
    if len(targets) != 1 or len(anchors) != 1:
        raise ValueError("Exactly one McCully training row and one candidate anchor are required")
    anchor = anchors[0]
    reference = candidates.iloc[anchor]
    if not candidates.bank_id.astype(str).eq(str(reference.bank_id)).all():
        raise ValueError("Candidate and reference scenarios must use the same bank")
    if not np.allclose(candidates.branch_age, reference.branch_age):
        raise ValueError("Candidate and reference scenarios must use the same branch age")
    groups_all = spatial_groups(training, cell_km)
    held_out = groups_all[targets[0]]
    fit = training.loc[groups_all != held_out].reset_index(drop=True)
    groups = spatial_groups(fit, cell_km)
    unique = np.unique(groups)
    if len(unique) < 3:
        raise ValueError("Need at least three training blocks after withholding McCully's block")
    y = np.log(fit.deposits_dollars.to_numpy())
    model = make_model(True, alpha).fit(fit, y)
    logs = model.predict(candidates)
    out = candidates.copy().reset_index(drop=True)
    out["relative_score"] = np.exp(logs - logs[anchor])
    rng = np.random.default_rng(seed)
    draws = np.empty((n_bootstrap, len(candidates)))
    group_indices = {g: np.flatnonzero(groups == g) for g in unique}
    for b in range(n_bootstrap):
        sampled = rng.choice(unique, size=len(unique), replace=True)
        rows = np.concatenate([group_indices[g] for g in sampled])
        fitted = make_model(True, alpha).fit(fit.iloc[rows], y[rows])
        values = fitted.predict(candidates)
        draws[b] = np.exp(values - values[anchor])
    out["relative_score_p025"] = np.quantile(draws, .025, axis=0)
    out["relative_score_p975"] = np.quantile(draws, .975, axis=0)
    out["refit_win_fraction"] = (draws > 1.0).mean(axis=0)
    # A self-comparison is a tie in every refit, not a zero-probability candidate.
    out.loc[anchor, "refit_win_fraction"] = np.nan
    out["missing_features"] = out[list(LOCATION_FEATURES)].apply(
        lambda row: ";".join(row.index[row.isna()]), axis=1)
    out["features_outside_training_range"] = out[list(LOCATION_FEATURES)].apply(
        lambda row: ";".join(c for c in LOCATION_FEATURES
                             if pd.notna(row[c]) and (row[c] < fit[c].min() or row[c] > fit[c].max())), axis=1)
    out["county_seen_in_training"] = out.county_fips.isin(fit.county_fips)
    out["n_refits"] = n_bootstrap
    out["withheld_spatial_group"] = held_out
    out["rank"] = out.relative_score.where(out.site_id.ne("mccully_anchor")).rank(
        method="min", ascending=False).astype("Int64")
    return out.sort_values(["rank", "site_id"], na_position="last").reset_index(drop=True)
