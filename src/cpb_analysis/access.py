"""RQ4 access equity and RQ5 marginal branch reach.

Travel matrices must describe one explicitly named travel mode and scenario.
Values are minutes, +inf means unreachable or no route within the documented
routing horizon, and NaN means unknown. Unknown travel times raise instead of
silently becoming no access. Thresholds must not exceed that routing horizon.
The functions also accept clearly labelled proxy matrices, but never generate
or label straight-line distances as measured drive, walk, or bus travel times.

Access uses the binary two-step floating catchment area (2SFCA) method: one
unit of branch supply is divided among all residents in its catchment, then a
tract receives the sum of the ratios of branches it can reach. It is a branch
availability measure, not observed service quality or actual customer choice.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _tracts(tracts: pd.DataFrame) -> pd.DataFrame:
    required = {"geoid", "population"}
    if not required.issubset(tracts):
        raise ValueError(f"Tracts are missing {sorted(required - set(tracts))}")
    out = tracts.copy().reset_index(drop=True)
    out["geoid"] = out.geoid.astype(str)
    if out.geoid.duplicated().any():
        raise ValueError("Tract geoids must be unique")
    population = pd.to_numeric(out.population, errors="raise").to_numpy(dtype=float)
    if not np.isfinite(population).all() or (population < 0).any():
        raise ValueError("Population must be finite, known and nonnegative")
    out["population"] = population
    if "need_index" in out:
        need = pd.to_numeric(out.need_index, errors="raise")
        if ((need.dropna() < 0) | (need.dropna() > 1)).any():
            raise ValueError("need_index must be between zero and one, or missing")
        out["need_index"] = need
    else:
        out["need_index"] = np.nan
    if "need_quintile" in out:
        quintiles = pd.to_numeric(out.need_quintile, errors="raise")
        if not quintiles.dropna().isin([1, 2, 3, 4, 5]).all():
            raise ValueError("need_quintile must contain 1 through 5, or missing")
        out["need_quintile"] = quintiles.astype("Int64")
    else:
        out["need_quintile"] = population_weighted_quintiles(out.need_index, population)
    if "nhpi_share" in out:
        nhpi = pd.to_numeric(out.nhpi_share, errors="raise")
        if ((nhpi.dropna() < 0) | (nhpi.dropna() > 1)).any():
            raise ValueError("nhpi_share must be between zero and one, or missing")
        out["nhpi_share"] = nhpi
    else:
        out["nhpi_share"] = np.nan
    return out


def population_weighted_quintiles(values, weights) -> pd.Series:
    """Population quintiles with ties kept together and missing values unranked.

    A supplied need_quintile column always takes precedence in public functions,
    allowing statewide quintiles to be retained when analyzing only Oahu.
    When derived here, thresholds describe only the supplied population scope.
    Large ties can leave some quintiles empty; no tract is split into groups.
    """
    values = np.asarray(values, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if values.shape != weights.shape or values.ndim != 1:
        raise ValueError("Quintile values and weights must be matching vectors")
    if not np.isfinite(weights).all() or (weights < 0).any():
        raise ValueError("Quintile weights must be finite and nonnegative")
    result = pd.Series(pd.NA, index=range(len(values)), dtype="Int64")
    valid = np.isfinite(values) & (weights > 0)
    if not valid.any():
        return result
    order = np.argsort(values[valid], kind="stable")
    sorted_values = values[valid][order]
    cumulative = np.cumsum(weights[valid][order])
    edges = sorted_values[np.searchsorted(cumulative, cumulative[-1] * np.array([.2, .4, .6, .8]))]
    result.loc[valid] = np.searchsorted(edges, values[valid], side="left") + 1
    return result


def _matrix(times, tracts: pd.DataFrame, column_ids=None) -> np.ndarray:
    if isinstance(times, pd.DataFrame):
        table = times.copy()
        table.index = table.index.astype(str)
        table.columns = table.columns.astype(str)
        if table.index.duplicated().any() or table.columns.duplicated().any():
            raise ValueError("Travel matrix labels must be unique")
        if set(table.index) != set(tracts.geoid):
            raise ValueError("Travel matrix origins must exactly match tract geoids")
        if column_ids is not None:
            ids = [str(value) for value in column_ids]
            if len(ids) != len(set(ids)) or set(table.columns) != set(ids):
                raise ValueError("Travel matrix destinations must exactly match supplied IDs")
            table = table.loc[tracts.geoid, ids]
        else:
            table = table.loc[tracts.geoid]
        values = table.to_numpy(dtype=float)
    else:
        values = np.asarray(times, dtype=float)
    if values.ndim != 2 or values.shape[0] != len(tracts):
        raise ValueError("Travel matrix must have one row per tract and one column per destination")
    if column_ids is not None:
        ids = [str(value) for value in column_ids]
        if len(ids) != len(set(ids)) or values.shape[1] != len(ids):
            raise ValueError("Destination IDs must be unique and match matrix columns")
    if np.isnan(values).any():
        raise ValueError("Unknown (NaN) travel times must be resolved or explicitly excluded; +inf is only for unreachable or documented over-horizon routes")
    if (values < 0).any() or np.isneginf(values).any():
        raise ValueError("Travel times must be nonnegative minutes or +inf")
    return values


def _threshold(value: float) -> float:
    if not np.isfinite(value) or value < 0:
        raise ValueError("Travel threshold must be finite and nonnegative")
    return float(value)


def _mean(values, weights) -> float:
    values, weights = np.asarray(values, float), np.asarray(weights, float)
    valid = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    return float(np.average(values[valid], weights=weights[valid])) if valid.any() else np.nan


def compute_access(travel_minutes, tracts: pd.DataFrame, branch_ids,
                   threshold_minutes: float = 15.0, supply=None) -> pd.DataFrame:
    """Return 2SFCA scores, counts and nearest times for each tract.

    The default supply of one per branch assumes equal capacity. All competing
    residents in the provided tract universe enter catchment denominators;
    callers must not filter tracts to a high-need group before calculating it.
    Zero population is permitted. Empty destination networks yield zero access
    and nearest time +inf. Input branch IDs are stable IDs, not branch names.
    """
    out = _tracts(tracts)
    times = _matrix(travel_minutes, out, branch_ids)
    threshold = _threshold(threshold_minutes)
    supply = np.ones(times.shape[1]) if supply is None else np.asarray(supply, dtype=float)
    if supply.shape != (times.shape[1],) or not np.isfinite(supply).all() or (supply <= 0).any():
        raise ValueError("Supply must contain one finite, positive capacity proxy per branch")
    reachable = times <= threshold
    demand = reachable.T @ out.population.to_numpy()
    ratios = np.divide(supply, demand, out=np.zeros_like(supply), where=demand > 0)
    out["access_score_per_10000"] = reachable @ ratios * 10000
    out["accessible_branch_count"] = reachable.sum(axis=1)
    out["covered"] = reachable.any(axis=1)
    out["nearest_travel_minutes"] = times.min(axis=1) if times.shape[1] else np.inf
    out["threshold_minutes"] = threshold
    return out


def spatial_block_ids(tracts: pd.DataFrame, cell_km: float = 5.0) -> np.ndarray:
    """Approximate geographic blocks for descriptive spatial resampling."""
    if not np.isfinite(cell_km) or cell_km <= 0:
        raise ValueError("cell_km must be positive and finite")
    required = {"latitude", "longitude", "county_fips"}
    if not required.issubset(tracts):
        raise ValueError("Supply explicit block IDs or tract latitude, longitude and county_fips")
    coords = tracts[["latitude", "longitude"]].to_numpy(dtype=float)
    if not np.isfinite(coords).all():
        raise ValueError("Spatial blocks require known coordinates")
    x = np.floor(coords[:, 1] * 111.32 * np.cos(np.radians(21)) / cell_km).astype(int)
    y = np.floor(coords[:, 0] * 111.32 / cell_km).astype(int)
    return np.array([f"{county}:{a}:{b}" for county, a, b in zip(tracts.county_fips, x, y)])


def summarize_equity(access_frame: pd.DataFrame, blocks=None,
                     n_bootstrap: int = 500, seed: int = 42):
    """Return population-weighted quintile summaries and two equity contrasts.

    NHPI/other access averages weight tract scores by estimated group population
    (total population times race-alone share), not individual travel behavior.
    Missing race shares are excluded from BOTH race groups. Highest-minus-lowest
    need and NHPI-minus-other differences are descriptive associations.

    Confidence intervals resample spatial blocks, keeping access scores and
    full-sample quintile definitions fixed. They do not propagate ACS margins
    of error, routing uncertainty or catchment/model choices. An interval is
    withheld unless at least 90% of refits contain both comparison groups.
    """
    frame = _tracts(access_frame)
    required = {"access_score_per_10000", "covered", "nearest_travel_minutes"}
    if not required.issubset(frame):
        raise ValueError("Equity summaries require output from compute_access")
    if n_bootstrap < 2:
        raise ValueError("n_bootstrap must be at least two")
    population = frame.population.to_numpy()
    quintile = frame.need_quintile.to_numpy(dtype=float, na_value=np.nan)
    rows = []
    for q in range(1, 6):
        selected = quintile == q
        weights = population[selected]
        times = frame.loc[selected, "nearest_travel_minutes"].to_numpy()
        rows.append({
            "need_quintile": q,
            "tract_count": int(selected.sum()),
            "population": float(weights.sum()),
            "mean_access_score_per_10000": _mean(frame.loc[selected, "access_score_per_10000"], weights),
            "covered_population_fraction": _mean(frame.loc[selected, "covered"], weights),
            "mean_nearest_minutes_among_finite_routes": _mean(times, weights),
            "unreachable_or_over_horizon_population_fraction": _mean(np.isinf(times), weights),
        })
    groups = spatial_block_ids(frame) if blocks is None else np.asarray(blocks)
    if groups.shape != (len(frame),) or pd.isna(groups).any():
        raise ValueError("Each tract requires one nonmissing spatial block ID")
    groups = groups.astype(str)
    unique, inverse = np.unique(groups, return_inverse=True)
    nhpi_share = frame.nhpi_share.to_numpy(dtype=float)
    race_known = np.isfinite(nhpi_share)
    contrasts = {
        "highest_need_minus_lowest_need": (population * (quintile == 5), population * (quintile == 1)),
        "nhpi_minus_other_residents": (
            population * np.where(race_known, nhpi_share, 0),
            population * np.where(race_known, 1 - nhpi_share, 0)),
    }
    metrics = ["access_score_per_10000", "covered"]
    rng = np.random.default_rng(seed)
    multipliers = np.zeros((n_bootstrap, len(frame)))
    if len(unique) >= 2:
        for draw in range(n_bootstrap):
            counts = np.bincount(rng.integers(0, len(unique), len(unique)), minlength=len(unique))
            multipliers[draw] = counts[inverse]
    result = []
    for name, (left, right) in contrasts.items():
        for metric in metrics:
            values = frame[metric].to_numpy(dtype=float)
            estimate = _mean(values, left) - _mean(values, right)
            samples = np.array([_mean(values, left * weight) - _mean(values, right * weight)
                                for weight in multipliers])
            valid = samples[np.isfinite(samples)]
            sufficient = len(unique) >= 2 and len(valid) >= max(2, int(np.ceil(.9 * n_bootstrap)))
            lo, hi = np.quantile(valid, [.025, .975]) if sufficient else (np.nan, np.nan)
            result.append({
                "contrast": name, "metric": metric, "estimate": estimate,
                "ci_low": lo, "ci_high": hi, "n_bootstrap": n_bootstrap,
                "valid_refits": len(valid), "spatial_blocks": len(unique),
                "left_group_population": float(left.sum()), "right_group_population": float(right.sum()),
                "missing_need_population": float(population[~np.isfinite(quintile)].sum()),
                "missing_nhpi_population": float(population[~race_known].sum()),
                "interval_status": "available" if sufficient else "insufficient_comparison_groups_or_blocks",
            })
    return pd.DataFrame(rows), pd.DataFrame(result)


def _coverage_weights(tracts: pd.DataFrame):
    population = tracts.population.to_numpy()
    high = tracts.need_quintile.eq(5).fillna(False).to_numpy(dtype=bool)
    known = tracts.need_quintile.notna().to_numpy()
    return population, population * high, population * known


def evaluate_unique_reach(travel_minutes, tracts: pd.DataFrame, branch_ids,
                          target_id: str = "243616", threshold_minutes: float = 15.0):
    """Return tract-level McCully-only reach and population totals.

    The supplied destinations define alternatives: pass CPB only for unique CPB
    reach, or all banks for unique bank reach. Output never treats the two as
    interchangeable. This counterfactual measures coverage, not actual patrons
    or deposits retained after closing or relocating a branch.
    """
    out = _tracts(tracts)
    ids = [str(value) for value in branch_ids]
    times = _matrix(travel_minutes, out, ids)
    if ids.count(str(target_id)) != 1:
        raise ValueError("Exactly one target branch must be in the network")
    threshold = _threshold(threshold_minutes)
    reachable = times <= threshold
    target_index = ids.index(str(target_id))
    target_reachable = reachable[:, target_index]
    alternatives = np.delete(reachable, target_index, axis=1).any(axis=1)
    unique = target_reachable & ~alternatives
    out["target_reachable"] = target_reachable
    out["alternative_reachable"] = alternatives
    out["target_only"] = unique
    out["covered_before_removal"] = reachable.any(axis=1)
    out["covered_after_removal"] = alternatives
    population, high, known_need = _coverage_weights(out)
    summary = {
        "target_id": str(target_id), "threshold_minutes": threshold,
        "network_branch_count": len(ids), "population": float(population.sum()),
        "high_need_population": float(high.sum()),
        "known_need_population": float(known_need.sum()),
        "target_reachable_population": float(population[target_reachable].sum()),
        "target_only_population": float(population[unique].sum()),
        "target_only_high_need_population": float(high[unique].sum()),
        "target_only_missing_need_population": float((population - known_need)[unique].sum()),
        "covered_before_population": float(population[reachable.any(axis=1)].sum()),
        "covered_after_population": float(population[alternatives].sum()),
        "target_only_tract_count": int(unique.sum()),
    }
    return out, summary


def _candidate_reach(base_times, candidate_times, tracts, candidate_ids, threshold_minutes):
    frame = _tracts(tracts)
    base = _matrix(base_times, frame)
    ids = [str(value) for value in candidate_ids]
    candidates = _matrix(candidate_times, frame, ids)
    threshold = _threshold(threshold_minutes)
    return frame, ids, (base <= threshold).any(axis=1), candidates <= threshold


def rank_new_reach(base_travel_minutes, candidate_travel_minutes, tracts: pd.DataFrame,
                   candidate_ids, threshold_minutes: float = 15.0,
                   reference_id: str | None = "mccully_anchor") -> pd.DataFrame:
    """Rank population newly covered relative to the provided fixed network.

    For relocation, callers remove McCully from the base network and include its
    address as reference_id among candidates. All candidates and the reference
    use the same mode, threshold and base network. No deposit score is inferred.
    """
    frame, ids, baseline, reaches = _candidate_reach(
        base_travel_minutes, candidate_travel_minutes, tracts, candidate_ids, threshold_minutes)
    if reference_id is not None and str(reference_id) not in ids:
        raise ValueError("The McCully reference must be among the candidate IDs")
    population, high, known = _coverage_weights(frame)
    added = reaches & ~baseline[:, None]
    result = pd.DataFrame({
        "site_id": ids,
        "baseline_covered_population": float(population[baseline].sum()),
        "new_population": added.T @ population,
        "new_high_need_population": added.T @ high,
        "new_missing_need_population": added.T @ (population - known),
        "new_tract_count": added.sum(axis=0),
        "total_covered_population": float(population[baseline].sum()) + added.T @ population,
        "threshold_minutes": float(threshold_minutes),
    })
    result["is_reference"] = result.site_id.eq(str(reference_id)) if reference_id is not None else False
    if reference_id is not None:
        reference = result.loc[result.is_reference].iloc[0]
        result["additional_population_vs_reference"] = result.new_population - reference.new_population
        result["additional_high_need_population_vs_reference"] = result.new_high_need_population - reference.new_high_need_population
    result["rank"] = result.new_population.where(~result.is_reference).rank(method="min", ascending=False).astype("Int64")
    return result.sort_values(["rank", "site_id"], na_position="last").reset_index(drop=True)


def greedy_coverage(base_travel_minutes, candidate_travel_minutes, tracts: pd.DataFrame,
                     candidate_ids, threshold_minutes: float = 15.0,
                     max_sites: int = 3, objective: str = "population") -> pd.DataFrame:
    """Greedy 0..K coverage curve with exact unions and no double counting.

    This is a heuristic for maximum coverage, not a proof of the optimal set.
    Ties use lexical site IDs, so results do not depend on input column order.
    The caller controls whether the McCully reference is an eligible site.
    Selection stops if no candidate improves the chosen objective.
    """
    if max_sites < 0 or int(max_sites) != max_sites:
        raise ValueError("max_sites must be a nonnegative integer")
    if objective not in {"population", "high_need_population"}:
        raise ValueError("objective must be population or high_need_population")
    frame, ids, baseline, reaches = _candidate_reach(
        base_travel_minutes, candidate_travel_minutes, tracts, candidate_ids, threshold_minutes)
    population, high, _ = _coverage_weights(frame)
    weights = population if objective == "population" else high
    covered = baseline.copy()
    baseline_population, baseline_high = population[baseline].sum(), high[baseline].sum()
    rows = [{"sites_added": 0, "site_id": None, "objective": objective,
             "marginal_population": 0.0, "marginal_high_need_population": 0.0,
             "cumulative_new_population": 0.0, "cumulative_new_high_need_population": 0.0,
             "total_covered_population": float(baseline_population),
             "total_covered_high_need_population": float(baseline_high),
             "threshold_minutes": float(threshold_minutes)}]
    remaining = set(range(len(ids)))
    for step in range(1, min(int(max_sites), len(ids)) + 1):
        gains = (~covered[:, None] & reaches).T @ weights
        chosen = min(remaining, key=lambda j: (-gains[j], ids[j]))
        if gains[chosen] <= 0:
            break
        newly = reaches[:, chosen] & ~covered
        covered |= reaches[:, chosen]
        rows.append({"sites_added": step, "site_id": ids[chosen], "objective": objective,
                     "marginal_population": float(population[newly].sum()),
                     "marginal_high_need_population": float(high[newly].sum()),
                     "cumulative_new_population": float(population[covered & ~baseline].sum()),
                     "cumulative_new_high_need_population": float(high[covered & ~baseline].sum()),
                     "total_covered_population": float(population[covered].sum()),
                     "total_covered_high_need_population": float(high[covered].sum()),
                     "threshold_minutes": float(threshold_minutes)})
        remaining.remove(chosen)
    return pd.DataFrame(rows)
