# Codex prompt — Milestone 2b: what-if tool and branch territory

You are working in the `Data-Science-in-Action-CPB` repository. Milestone 2a, the web map in `dashboard/`, must be finished before starting this.

Read these sections of `docs/build_doc.md` first:

- "What-if method": the formulas are the spec.
- "Branch territory instead of branch pull".
- The Decisions table.

## Goal

Two additions to the web map:

1. A **what-if tool**: add a CPB branch at a precomputed point, or remove an existing CPB branch, and see who gains or loses access.
2. **Branch territory and options views**: which CPB branch is each resident's nearest, and how many branches each resident can reach within the slider time.

No composite score, no automatic ranking, no deposits, no distance-decay model.

## Ground rules

- Same as Milestone 2a:
  - every number comes from generated data or from the formulas below, computed in the browser;
  - static files only;
  - Oʻahu only;
  - ʻokina and kahakō kept;
  - do not commit or push.
- Travel direction is resident → branch, the same as Milestone 1. Use the primary 0-minute gate delay.
- Initial page load still under 15 MB. Per-candidate files may load on demand and don't count toward that limit; report their total size separately.

## Tasks

### 1. Candidate points (Python, in `export-dashboard` or a new `whatif` step)

- **Existing financial-service sites:** every bank and credit union branch location and every CPB ATM location already in `institutions.geojson`.
  - Type: `existing_site`.
  - Label: "Existing bank or credit union site" or "CPB ATM site", plus the address.
- **Exploratory points:** the population-weighted center of every 2020 block group on Oʻahu, from block populations.
  - Type: `exploratory`.
  - Label: "Exploratory point, not a verified site".
- Merge candidates within 50 m of each other, keeping `existing_site` over `exploratory`.
- **Removals:** every current CPB branch (FDIC coordinates).

### 2. Travel times

- For each candidate and each CPB branch, compute the travel time from every populated block, per mode (drive, walk, bus), with the Milestone 1 routing.
- Write one compact binary file per site under `dashboard/data/whatif/<site_id>.bin`:
  - uint8 minutes at 0.5-minute resolution;
  - 0–120 means 0–60 minutes;
  - 121 means "over 60 or unreachable";
  - 255 means "route unknown";
  - blocks in the same order as `blocks.json`.
- Document the format in `dashboard/data/whatif/README.md`.
- Add to `blocks.json`, per mode, for both the CPB network and the any-bank-or-credit-union network:
  - the three smallest branch travel times;
  - the id of the nearest branch.

  This lets a removal be computed exactly: if the removed branch is a block's nearest, its new nearest time is its second-smallest. It also gives the options count at any slider time, capped at 3+.

### 3. Block-level group counts

- Export block-level counts, with margins of error, for every group whose display_status is "show" in all three modes, plus LMI residents and branch-reliant households (income-based and age-based).
- In the browser, combine margins of error with the same approximate formula Python uses in Milestone 1.

### 4. What-if panel (bottom of the page)

- **Choose "Add a branch" or "Remove a branch".**
  - Add: candidate markers appear, styled by type, and `exploratory` points carry their label on hover and in the results.
  - Remove: the CPB branches become selectable.
- **Up to three scenarios side by side.** Each is one add or one remove against today's network.
- **Outputs at the current slider time T, for each mode.** Use exactly the table in the build doc:
  - residents gaining CPB access, and how many of them had no branch of any kind;
  - residents losing their only CPB branch, and how many are left with no branch of any kind;
  - the change per group: the count and the new representation ratio, each with its margin of error;
  - the change in LMI-underserved and branch-reliant-underserved residents (M3, M4).
- **Display rule:** a group's change is shown only if that group's display_status is "show" for that mode. Otherwise show "too few residents to measure reliably".
- Results can be sorted by any single column. No total or combined score.
- Put a four-part explainer for the what-if tool in `explainers.json` (What this shows / Where it comes from / How to read it / Watch out for).
  - Cite Church and ReVelle (1974) for additions.
  - Cite the Philadelphia Fed potential-desert definition for removals.
  - "Watch out for" must say that existing sites show a kind of place is plausible, not that a property is available, and that exploratory points are not sites.

### 5. Territory and options views (layer toggles)

- **Territory:** dissolve blocks by their nearest CPB branch for the selected mode, using the nearest-branch id.
  - Draw outlines with the branch name as a label.
  - Use light fills from a colour-blind-safe qualitative palette, with adjacent territories in different colours (graph colouring is fine).
  - Hovering shows the branch name.
  - Precompute the polygons per mode. Because the nearest-branch id doesn't change with the slider, only the "beyond the slider time" area changes: shade it neutral grey.
- **Options:** dots coloured by the number of CPB branches within the slider time (0, 1, 2, 3+), using a sequential palette with a text legend.
  - Add a network switch so the same view can count any bank or credit union.
  - The "1" class carries the note: "would lose access if this branch closed".

### 6. Tests

- **Python:**
  - Gain and Loss on a toy network match brute-force recomputation;
  - removal by second-smallest time equals recomputing the network without that branch, for all real CPB branches at the primary standards;
  - candidate merging;
  - the binary file format round-trips.
- **Node (`node --test`):**
  - a fixture of 3 additions and 2 removals (one of them Mōʻiliʻili) computed by Python at the default slider times; the browser functions must reproduce every number;
  - the options count at T = 5, 15 and 30;
  - the territory id for 3 sample blocks.

## When you finish

Stop and report:

1. Files added or changed, the initial-load data size, and the total on-demand what-if size.
2. Screenshots:
   - removing Mōʻiliʻili (drive and walk);
   - adding a branch at one existing site on the Waiʻanae coast;
   - the territory view by drive;
   - the options view by walk.
3. For the Mōʻiliʻili removal at the default times: residents losing their only CPB branch, and how many have no branch of any kind left, per mode. Compare these with Milestone 1 / RQ5. Earlier work found McCully-only reach of 0 by drive, 8,363 by walk and 0 by bus at tract level.
4. Anything you couldn't do or had to change, and why.
5. Python and Node test results.
