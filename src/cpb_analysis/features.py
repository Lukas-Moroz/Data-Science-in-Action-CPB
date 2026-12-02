"""Reproducible radial proxies for the presentation's location features.

These use whole tracts assigned to their centroids, not drive-time catchments.
The nearest tract centroid is a proxy for the containing tract. Features never
read deposits. Suppressed or missing source values remain missing for a model
to impute using only its training partition.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .geo import haversine_km

LOCATION_FEATURES = [
    "log_office_jobs_radius",
    "log_population_radius",
    "log_mean_tract_income_radius",
    "log_nearest_tract_income",
    "log_nearest_other_branch_km",
    "log_jobs_radius",
    "log_other_cpb_branches_radius",
    "log_other_bank_branches_radius",
]
BASELINE_NUMERIC = ["branch_age"]
CATEGORICAL_FEATURES = ["bank_id", "county_fips"]


def _require(frame: pd.DataFrame, names: list[str], label: str) -> None:
    missing = set(names) - set(frame.columns)
    if missing:
        raise ValueError(f"{label} is missing columns: {sorted(missing)}")


def _nonnegative(values: pd.Series) -> np.ndarray:
    numbers = pd.to_numeric(values, errors="coerce").to_numpy(dtype=float)
    return np.where(np.isfinite(numbers) & (numbers >= 0), numbers, np.nan)


def _sum_known(values: np.ndarray) -> float:
    # An empty centroid catchment contains zero measured tract totals. A missing
    # observation in a nonempty catchment is not evidence for a zero total.
    return float(values.sum()) if np.isfinite(values).all() else np.nan


def build_features(
    sites: pd.DataFrame,
    branches: pd.DataFrame,
    tracts: pd.DataFrame,
    radius_km: float = 4.0,
    bank_radius_km: float = 2.0,
    cpb_bank_id: str = "17308",
) -> pd.DataFrame:
    """Add eight log1p location features and age to a copy of ``sites``.

    The demographic, income and CPB catchments use ``radius_km``; all-bank
    counts use ``bank_radius_km``. Distances exclude records in other counties.
    A county can include several islands, so this is not a connectivity test.
    Exclusion of the focal branch uses its ID, preserving colocated rivals.

    Income is a household-weighted mean of tract medians, not a pooled median.
    If any positive-household tract lacks income, that aggregate is missing.
    If household counts are unavailable, aggregate income is missing. No
    spatial or statistical imputation takes place here.

    For relocation scenarios, callers must remove the closing branch from
    ``branches`` for BOTH the candidate sites and the reference address.
    """
    if not np.isfinite(radius_km) or radius_km <= 0:
        raise ValueError("radius_km must be finite and positive.")
    if not np.isfinite(bank_radius_km) or bank_radius_km <= 0:
        raise ValueError("bank_radius_km must be finite and positive.")
    common = ["latitude", "longitude", "county_fips"]
    _require(sites, common + ["branch_id", "year", "opened_year"], "sites")
    _require(branches, common + ["branch_id", "bank_id"], "branches")
    _require(
        tracts,
        common + ["population", "median_household_income", "jobs", "office_jobs"],
        "tracts",
    )
    result = sites.copy()
    ages = pd.to_numeric(sites["year"], errors="coerce") - pd.to_numeric(
        sites["opened_year"], errors="coerce"
    )
    result["branch_age"] = ages.where(ages >= 0)
    tract_distance = haversine_km(
        sites[["latitude", "longitude"]], tracts[["latitude", "longitude"]]
    )
    branch_distance = haversine_km(
        sites[["latitude", "longitude"]], branches[["latitude", "longitude"]]
    )
    site_counties = sites["county_fips"].astype(str).to_numpy()
    tract_counties = tracts["county_fips"].astype(str).to_numpy()
    branch_counties = branches["county_fips"].astype(str).to_numpy()
    tract_distance[site_counties[:, None] != tract_counties[None, :]] = np.inf
    branch_distance[site_counties[:, None] != branch_counties[None, :]] = np.inf
    same_branch = (
        sites["branch_id"].astype(str).to_numpy()[:, None]
        == branches["branch_id"].astype(str).to_numpy()[None, :]
    )
    branch_distance[same_branch] = np.inf
    cpb_mask = branches["bank_id"].astype(str).eq(str(cpb_bank_id)).to_numpy()
    quantities = {
        name: _nonnegative(tracts[name])
        for name in ("population", "jobs", "office_jobs", "median_household_income")
    }
    households = (
        _nonnegative(tracts["households"])
        if "households" in tracts
        else np.full(len(tracts), np.nan)
    )
    rows = []
    for i in range(len(sites)):
        inside = tract_distance[i] <= radius_km + 1e-9
        area_income = quantities["median_household_income"][inside]
        area_households = households[inside]
        positive_households = area_households > 0
        if (
            len(area_households)
            and np.isfinite(area_households).all()
            and area_households.sum() > 0
            and np.isfinite(area_income[positive_households]).all()
        ):
            mean_income = float(
                np.average(
                    area_income[positive_households],
                    weights=area_households[positive_households],
                )
            )
        else:
            mean_income = np.nan
        if len(tracts) and np.isfinite(tract_distance[i]).any():
            nearest_income = quantities["median_household_income"][
                np.argmin(tract_distance[i])
            ]
        else:
            nearest_income = np.nan
        nearest_branch = branch_distance[i].min() if len(branches) else np.inf
        if not np.isfinite(nearest_branch):
            nearest_branch = np.nan
        rows.append(
            [
                _sum_known(quantities["office_jobs"][inside]),
                _sum_known(quantities["population"][inside]),
                mean_income,
                nearest_income,
                nearest_branch,
                _sum_known(quantities["jobs"][inside]),
                float(((branch_distance[i] <= radius_km + 1e-9) & cpb_mask).sum()),
                float((branch_distance[i] <= bank_radius_km + 1e-9).sum()),
            ]
        )
    values = np.asarray(rows, dtype=float).reshape(len(sites), len(LOCATION_FEATURES))
    result[LOCATION_FEATURES] = np.log1p(values)
    return result


def make_candidates(
    branches: pd.DataFrame,
    tracts: pd.DataFrame,
    target_id: str = "243616",
    candidate_age: float = 10.0,
) -> pd.DataFrame:
    """Return populated tract centroids and a matched McCully reference.

    Every row represents the same bank, snapshot year and assumed branch age.
    This isolates location differences rather than confounding them with age.
    Centroids are screening locations, not available or buildable parcels.
    ``mccully_anchor`` identifies the target's existing coordinates.
    """
    if not np.isfinite(candidate_age) or candidate_age < 0:
        raise ValueError("candidate_age must be finite and nonnegative.")
    _require(
        branches,
        ["branch_id", "bank_id", "bank_name", "county_fips", "latitude", "longitude", "year"],
        "branches",
    )
    _require(tracts, ["geoid", "county_fips", "latitude", "longitude", "population"], "tracts")
    targets = branches.loc[branches["branch_id"].astype(str).eq(str(target_id))]
    if len(targets) != 1:
        raise ValueError(f"Expected one target branch {target_id}; found {len(targets)}.")
    target = targets.iloc[0]
    if branches["year"].nunique() != 1:
        raise ValueError("Candidate generation requires a single branch snapshot year.")
    selected = tracts.loc[pd.to_numeric(tracts["population"], errors="coerce").gt(0)].copy()
    if selected["geoid"].duplicated().any():
        raise ValueError("Candidate tracts must have unique geoids.")
    candidates = selected[["geoid", "county_fips", "latitude", "longitude"]].copy()
    candidates["geoid"] = candidates["geoid"].astype(str)
    candidates["site_id"] = "tract_" + candidates["geoid"]
    candidates["branch_id"] = "candidate_" + candidates["geoid"]
    candidates["branch_name"] = "Census tract " + candidates["geoid"]
    candidates["bank_id"] = str(target["bank_id"])
    candidates["bank_name"] = target["bank_name"]
    candidates["year"] = int(target["year"])
    candidates["opened_year"] = int(target["year"]) - candidate_age
    anchor = {
        "geoid": pd.NA,
        "site_id": "mccully_anchor",
        "branch_id": str(target_id),
        "branch_name": "McCully reference address",
        "bank_id": str(target["bank_id"]),
        "bank_name": target["bank_name"],
        "county_fips": str(target["county_fips"]),
        "latitude": target["latitude"],
        "longitude": target["longitude"],
        "year": int(target["year"]),
        "opened_year": int(target["year"]) - candidate_age,
    }
    return pd.concat([pd.DataFrame([anchor]), candidates], ignore_index=True)
