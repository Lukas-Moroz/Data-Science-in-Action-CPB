"""Independent Python scenario calculations used for provenance and browser fixtures."""
from __future__ import annotations

import numpy as np

from .dashboard_metrics import (
    _ratio_moe, _weighted_count, _weighted_moe, representation_ratio,
)
from .whatif_routes import RESOLUTION, UNKNOWN


def coverage_changes(cpb_times, any_times, choice, minutes, *, remove_index=None, cpb_ids=None, any_ids=None):
    """Return status and definite gain/loss masks for a single independent scenario."""
    limit = minutes * RESOLUTION
    cpb_before, any_before = cpb_times[:, 0], any_times[:, 0]
    if remove_index is None:
        # A known reachable route certifies access even when the other time is unknown.
        cpb_after = np.minimum(cpb_before, choice)
        any_after = np.minimum(any_before, choice)
    else:
        cpb_after = np.where(cpb_ids == remove_index, cpb_times[:, 1], cpb_before)
        any_after = np.where(any_ids == remove_index, any_times[:, 1], any_before)

    def covered(values):
        return values <= limit

    def unknown_after(before, after):
        # For additions an unknown alternative keeps the outcome uncertain
        # only if neither route certifies reach.
        unknown = after == UNKNOWN
        if remove_index is None:
            unknown |= ~covered(after) & ((before == UNKNOWN) | (choice == UNKNOWN))
        return unknown

    reached_before, reached_after = covered(cpb_before), covered(cpb_after)
    missing_before, missing_after = cpb_before == UNKNOWN, unknown_after(cpb_before, cpb_after)
    if remove_index is None:
        changed = ~missing_before & ~reached_before & reached_after
        no_branch = changed & (any_before != UNKNOWN) & ~covered(any_before)
    else:
        changed = reached_before & ~missing_after & ~reached_after
        no_branch = changed & (any_after != UNKNOWN) & ~covered(any_after)
    return {
        "changed": changed, "no_branch": no_branch, "unknown": missing_before | missing_after,
        "reached": reached_after,
        "underserved_before": ~missing_before & ~reached_before,
        "underserved_after": ~missing_after & ~reached_after,
    }


def scenario_results(groups, block_tract, fraction, masks, mode, minutes):
    """Apply Milestone 1 shared-tract error propagation to a scenario's block masks."""
    tract_count = len(groups["tract_ids"])
    group_data = groups["groups"]
    weights = {name: np.bincount(block_tract[mask], weights=fraction[mask], minlength=tract_count)
               for name, mask in masks.items()}

    def pairs(key):
        result = np.asarray(group_data[key]["estimates"], dtype=float)
        return result[:, 0], result[:, 1]

    def count(key, which):
        selection = weights[which] if isinstance(which, str) else which
        values, moes = pairs(key)
        return [float(_weighted_count(selection, values)), float(_weighted_moe(selection, moes))]

    affected = count("population", "changed")
    no_branch = count("population", "no_branch")
    unknown = count("population", "unknown")
    underserved = {}
    for key in ("lmi_residents", "reliant_income", "reliant_age"):
        before = count(key, "underserved_before")
        after = count(key, "underserved_after")
        delta = count(key, weights["underserved_after"] - weights["underserved_before"])
        underserved[key] = {"before": before, "after": after, "change": delta}
    reached = weights["reached"]
    lmi = np.asarray(groups["lmi_membership"], dtype=bool)
    changes = {}
    for key, group in group_data.items():
        if key in ("population", "households"):
            continue
        values, moes = pairs(key)
        ref, ref_moe = pairs("households" if group["unit"] == "households" else "population")
        reached_group = _weighted_count(reached, values)
        reached_total = _weighted_count(reached, ref)
        rr = representation_ratio(reached_group, reached_total, values.sum(), ref.sum())
        moe = _ratio_moe(rr, reached_group, values.sum(), reached_total, ref.sum(), reached, reached,
                         moes, ref_moe, lmi if key == "lmi_residents" else None)
        changes[key] = {"count": count(key, "changed"), "ratio": [float(rr), float(moe)],
                        "display_status": group["status"][mode].get(str(minutes))}
    return {"affected": affected, "no_branch": no_branch, "route_unknown": unknown,
            "underserved": underserved, "groups": changes}
