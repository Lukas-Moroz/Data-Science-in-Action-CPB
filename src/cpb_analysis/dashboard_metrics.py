"""Block-based banking access metrics and approximate ACS uncertainty."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .dashboard_sources import point_membership
from .geo import haversine_km
from .routing import KM_PER_MILE

MOE_Z = 1.645
RELATIVE_ERROR_LIMIT = .40
DESERT_MILES = {"urban": 2.0, "suburban": 5.0, "rural": 10.0}


def relative_error(estimate, moe, z=MOE_Z):
    estimate, moe = np.asarray(estimate, dtype=float), np.asarray(moe, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where((estimate == 0) & (moe == 0), 0, moe / (z * estimate))


def reliability_flag(estimate, moe, limit=RELATIVE_ERROR_LIMIT, z=MOE_Z):
    errors = relative_error(estimate, moe, z)
    result = pd.array(np.atleast_1d(errors > limit), dtype="boolean")
    result[np.atleast_1d(np.isnan(errors))] = pd.NA
    return result[0] if errors.ndim == 0 else result


def _display_status(group_total, aggregate_high_relative_error):
    if pd.isna(group_total):
        return pd.NA
    if group_total == 0:
        return "no_residents"
    if pd.isna(aggregate_high_relative_error):
        return pd.NA
    return "too_few_to_measure" if aggregate_high_relative_error else "show"


def representation_ratio(group_reached, population_reached, group_total, population_total):
    if (population_reached > 0 and group_total > 0 and population_total > 0
            and np.isfinite([group_reached, group_total, population_reached, population_total]).all()):
        return (group_reached / population_reached) / (group_total / population_total)
    return np.nan


def is_banking_desert(distance_miles, inside_tract, category, limits=DESERT_MILES):
    if inside_tract:
        return False
    if pd.isna(distance_miles):
        return pd.NA
    return distance_miles > limits[category]


def weighted_centers(blocks, keys):
    weighted = blocks[["latitude", "longitude"]].mul(blocks.population_2020, axis=0)
    weights = blocks.population_2020.groupby(keys).sum()
    return weighted.groupby(keys).sum().div(weights, axis=0)


def banking_deserts(blocks, tracts, branches, tract_shapes, city_shapes, urban_fraction, limits):
    centers = weighted_centers(blocks, blocks.geoid).reindex(tracts.index)
    known = centers.latitude.notna()
    output = centers.rename(columns={"latitude": "center_latitude", "longitude": "center_longitude"})
    inside_city = point_membership(blocks, city_shapes).notna()
    block_pop = blocks.population_2020
    fraction = (block_pop.where(inside_city, 0).groupby(blocks.geoid).sum() / block_pop.groupby(blocks.geoid).sum())
    output["principal_city_population_fraction"] = fraction
    output["community_type"] = pd.Series(pd.NA, index=output.index, dtype="string")
    output.loc[known, "community_type"] = np.where(fraction.reindex(output.index[known]) > urban_fraction,
                                                  "urban", "suburban")
    branch_tracts = set(point_membership(branches, tract_shapes).dropna())
    output["has_branch_inside_tract"] = output.index.isin(branch_tracts)
    output["nearest_branch_straight_line_miles"] = np.nan
    output.loc[known, "nearest_branch_straight_line_miles"] = haversine_km(
        centers.loc[known], branches[["latitude", "longitude"]]).min(axis=1) / KM_PER_MILE
    output["cutoff_miles"] = output.community_type.map(limits)
    output["banking_desert"] = pd.array([
        is_banking_desert(distance, inside, category, limits)
        for distance, inside, category in output[["nearest_branch_straight_line_miles",
                                                 "has_branch_inside_tract", "community_type"]].itertuples(index=False)
    ], dtype="boolean")
    output["population_2020"] = block_pop.groupby(blocks.geoid).sum().reindex(output.index, fill_value=0)
    output["population"] = tracts.population
    output["population_moe"] = tracts.population_moe
    output["desert_population"] = tracts.population.where(output.banking_desert, 0).where(output.banking_desert.notna())
    output["desert_population_moe"] = tracts.population_moe.where(output.banking_desert, 0).where(
        output.banking_desert.notna())
    return output


def need_agreement(tracts, quintile=.8, reliance_model="income"):
    eligible = tracts.population.gt(0)
    rates = {"branch_reliance": f"reliance_{reliance_model}_rate", "poverty": "poverty_rate",
             "disability": "disability_rate", "nhpi": "nhpi_combination_share"}
    output = pd.DataFrame({"lmi_flag": tracts.lmi}, index=tracts.index)
    cutoffs = {}
    for factor, column in rates.items():
        valid = eligible & tracts[column].notna()
        cutoff = tracts.loc[valid, column].quantile(quintile)
        cutoffs[column] = cutoff
        output[f"{factor}_flag"] = tracts[column].ge(cutoff).astype("boolean").where(valid)
    output["need_factors_available"] = output.notna().sum(axis=1)
    factor_columns = [f"{name}_flag" for name in ("lmi", *rates)]
    output["need_agreement_minimum"] = output[factor_columns].sum(axis=1, min_count=1).astype("Int64")
    output["need_agreement_maximum"] = output.need_agreement_minimum + (len(factor_columns) - output.need_factors_available)
    output["need_agreement"] = output.need_agreement_minimum.where(output.need_factors_available.eq(len(factor_columns)))
    return output, cutoffs


def _weighted_count(weights, counts):
    return np.where(weights == 0, 0, weights * counts).sum(axis=-1)


def _weighted_moe(weights, moes):
    return np.sqrt(_weighted_count(weights ** 2, moes ** 2))


def _shares_for_selection(blocks, selection, index, geography):
    selected = blocks.population_2020.where(selection, 0).groupby(blocks[geography]).sum()
    total = blocks.groupby(geography).population_2020.sum()
    return (selected / total).reindex(index, fill_value=0).to_numpy()


def tract_access(blocks, tracts, times, threshold, error_limit, z):
    output = pd.DataFrame(index=tracts.index)
    selections = {"reached": times <= threshold, "underserved": times > threshold,
                  "unknown": np.isnan(times)}
    weight = {key: _shares_for_selection(blocks, selected, tracts.index, "geoid")
              for key, selected in selections.items()}
    for status, weights in weight.items():
        for key in ("population", "lmi_residents", "reliant_income", "reliant_age"):
            if status == "reached" and key != "population":
                continue
            name = f"{status}_{key}"
            output[name] = np.where(weights == 0, 0.0, tracts[key] * weights)
            output[f"{name}_moe"] = np.where(weights == 0, 0.0, tracts[f"{key}_moe"] * weights)
            if key == "lmi_residents":
                output.loc[tracts.lmi.isna(), [name, f"{name}_moe"]] = np.nan
            output[f"{name}_high_relative_error"] = reliability_flag(output[name], output[f"{name}_moe"], error_limit, z)
    return output


def _window_weights(blocks, travel, thresholds, census, geography):
    times = np.asarray(travel)
    place = census.index.get_indexer(blocks[geography])
    if (place < 0).any():
        raise ValueError(f"Missing ACS source areas for {geography}")
    weights = blocks.population_2020.to_numpy()
    total = np.bincount(place, weights=weights, minlength=len(census))
    def fraction(selected):
        subtotal = np.bincount(place[selected], weights=weights[selected], minlength=len(census))
        return np.divide(subtotal, total, out=np.zeros_like(total), where=total != 0)
    return (np.array([fraction(times <= cutoff) for cutoff in thresholds]), fraction(np.isnan(times)))


def _reference_count(group):
    return "households" if group.unit == "households" else "population"


def _ratio_moe(rr, reached, count_total, reference_reached, reference_total, group_weights,
               reference_weights, group_moes, reference_moes, group_membership=None):
    if not np.isfinite(rr):
        return np.nan
    grad_group = reference_total / reference_reached * (group_weights - reached / count_total) / count_total
    grad_reference = (reached / count_total) / reference_reached * (
        1 - reference_total / reference_reached * reference_weights)
    if group_membership is not None:
        # LMI counts and the reference use the same ACS B01003 estimates.
        return _weighted_moe(grad_reference + grad_group * group_membership, reference_moes)
    return np.hypot(_weighted_moe(grad_group, group_moes), _weighted_moe(grad_reference, reference_moes))


def group_access(blocks, tracts, extra, groups, travel, thresholds, standard, error_limit, z):
    """Return M5 and M6 records using shared ACS observations for numerator/denominator."""
    full_thresholds = np.union1d(thresholds, standard)
    tract_weights, tract_unknown = _window_weights(blocks, travel, full_thresholds, tracts, "geoid")
    additional_weights = {}
    if "block_group" in extra:
        additional_weights["block_group"] = _window_weights(
            blocks, travel, full_thresholds, extra["block_group"], "block_group_geoid")
    curve_rows, ratio_rows = [], []
    for group in groups:
        ref = _reference_count(group)
        key = "population" if group.key == "all_residents" else group.key
        table = tracts if group.geography == "tract" else extra[group.geography]
        estimates, moes = (table[col].to_numpy(dtype=float) for col in (key, f"{key}_moe"))
        refs, ref_moes = (tracts[col].to_numpy(dtype=float) for col in (ref, f"{ref}_moe"))
        reference_total = refs.sum()
        reference_total_moe = _weighted_moe(np.ones(len(refs)), ref_moes)
        lmi_group = group.key == "lmi_residents"
        lmi_membership = None
        lmi_unknown_population = np.nan
        lmi_unknown_reached = np.full(len(full_thresholds), np.nan) if lmi_group else None
        if lmi_group and tracts.ffiec_income_level.notna().any():
            lmi_membership = tracts.lmi.fillna(False).to_numpy(dtype=bool)
            unknown_membership = tracts.ffiec_income_level.eq("unknown").fillna(False).to_numpy(dtype=bool)
            estimates = np.where(lmi_membership, refs, 0.0)
            moes = np.where(lmi_membership, ref_moes, 0.0)
            unknown_counts = np.where(unknown_membership, refs, 0.0)
            lmi_unknown_population = unknown_counts.sum()
            lmi_unknown_reached = _weighted_count(tract_weights, unknown_counts)
        if group.geography == "county":
            count_total, count_moe = estimates[0], moes[0]
            counts = np.full(len(full_thresholds), np.nan)
            count_moes = counts.copy()
            weights = np.zeros((len(full_thresholds), len(estimates)))
            unknown = count_total
        else:
            weights, unknown_weights = additional_weights.get(group.geography, (tract_weights, tract_unknown))
            count_total = estimates.sum()
            count_moe = _weighted_moe(np.ones(len(moes)), moes)
            counts = _weighted_count(weights, estimates)
            count_moes = _weighted_moe(weights, moes)
            unknown = _weighted_count(unknown_weights, estimates)
        census_available = group.geography != "county" and np.isfinite(count_total)
        source_errors = relative_error(estimates, moes, z)
        reference_errors = relative_error(refs, ref_moes, z)
        # Distinguish uncertainty in the aggregates from flags on their inputs.
        # Each tract contributes to the Oʻahu denominator even if none reaches a branch.
        input_flag = bool((source_errors > error_limit).any() or (reference_errors > error_limit).any())
        common = {"group": group.key, "group_label": group.label, "source_table": group.table,
                  "source_geography": group.geography, "unit": group.unit,
                  "group_total": count_total, "group_total_moe": count_moe,
                  "group_unknown_routing": unknown,
                  "any_tract_input_high_error": input_flag if np.isfinite(count_total) else pd.NA,
                  "status": ("county_totals_only" if group.geography == "county"
                             else "ok" if census_available else "missing_demographics")}
        if lmi_group and lmi_membership is None:
            counts[:] = np.nan
            count_moes[:] = np.nan
            unknown = np.nan
            common["group_unknown_routing"] = unknown
        highest_errors = np.fmax(relative_error(counts, count_moes, z), relative_error(count_total, count_moe, z))
        aggregate_flags = pd.array(highest_errors > error_limit, dtype="boolean")
        aggregate_flags[np.isnan(highest_errors) | (not census_available)] = pd.NA
        for i, cutoff in enumerate(full_thresholds):
            share = counts[i] / count_total if census_available and count_total > 0 else np.nan
            share_max = (counts[i] + unknown) / count_total if census_available and count_total > 0 else np.nan
            flag = aggregate_flags[i]
            row = {**common, "minutes": cutoff, "group_reached": counts[i], "group_reached_moe": count_moes[i],
                   "share_reached": share, "share_reached_possible_max": share_max,
                   "aggregate_high_relative_error": flag,
                   "display_status": _display_status(count_total, flag) if group.key != "all_residents" else pd.NA}
            is_curve = cutoff in thresholds
            is_ratio = cutoff == standard and group.key != "all_residents"
            if group.key == "all_residents":
                if is_curve:
                    curve_rows.append(row)
                continue
            reference_reached = _weighted_count(tract_weights[i], refs)
            reference_reached_moe = _weighted_moe(tract_weights[i], ref_moes)
            rr = representation_ratio(counts[i], reference_reached, count_total, reference_total)
            moe = _ratio_moe(rr, counts[i], count_total, reference_reached, reference_total,
                             weights[i], tract_weights[i], moes, ref_moes, lmi_membership)
            ref_flags = reliability_flag([reference_reached, reference_total],
                                         [reference_reached_moe, reference_total_moe],
                                         error_limit, z)
            ratio_flag = reliability_flag(rr, moe, error_limit, z)
            aggregate_flag = (pd.array([flag, ratio_flag, *ref_flags], dtype="boolean").any()
                              if np.isfinite(rr) else pd.NA)
            if lmi_group:
                row.update(lmi_unknown_population=lmi_unknown_population,
                           lmi_unknown_as_lmi_ratio=representation_ratio(
                               counts[i] + lmi_unknown_reached[i], reference_reached,
                               count_total + lmi_unknown_population, reference_total))
            interval = {"representation_ratio": rr, "representation_ratio_moe": moe,
                        "ratio_low_90": max(0, rr - moe) if np.isfinite(moe) else np.nan,
                        "ratio_high_90": rr + moe}
            if is_curve:
                curve_flag = aggregate_flag if pd.notna(aggregate_flag) else flag
                curve_rows.append({**row, **interval, "aggregate_high_relative_error": curve_flag,
                                   "display_status": _display_status(count_total, curve_flag)})
            if is_ratio:
                ratio_rows.append({**row, **interval, "reference_reached": reference_reached,
                                   "reference_reached_moe": reference_reached_moe, "reference_total": reference_total,
                                   "aggregate_high_relative_error": aggregate_flag,
                                   "display_status": _display_status(count_total, aggregate_flag)})
    return pd.DataFrame(ratio_rows), pd.DataFrame(curve_rows)
