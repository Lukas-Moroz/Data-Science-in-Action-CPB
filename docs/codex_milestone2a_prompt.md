# Codex prompt — Milestone 2a: the Oʻahu access web map (core layers)

You are working in the `Data-Science-in-Action-CPB` repository. Milestone 1 is done: `outputs/access_dashboard/` holds the block-level and tract-level access metrics. Read these before starting:

- `docs/build_doc.md`, especially "Dashboard layout and layers", "Explainer copy and accessibility", "Technology", "Matching the deposit team's dashboard" and the Decisions table. It is the spec.
- `outputs/access_dashboard/run_metadata.json`, for what each output file contains.

## Goal

A static web page that CPB can open in a browser to see who on Oʻahu is underserved or underrepresented by bank branches. **This milestone covers the map, its layers, the time sliders, the place card and the explainers. The what-if tool and the branch-territory views come in Milestone 2b, so do not build them now.**

## Ground rules

- Every number on the page comes from a generated data file, never typed into HTML or JS. Explainer wording can be written by hand, but any number inside it is filled in from data.
- Static files only. It must work from `python -m http.server` inside `dashboard/`, and be deployable to GitHub Pages as-is.
- No third-party basemap or tile service, and no API keys. Draw land from the shoreline-clipped tract shapes already in `data/raw/rq45_boundaries/cb_2023_15_tract_500k.zip`. Vendor a pinned copy of MapLibre GL JS into `dashboard/vendor/` (npm is available) so the page doesn't depend on a CDN.
- Data budget: everything under `dashboard/data/` together stays under 15 MB. Round coordinates to 5 decimals and simplify polygons. Report the final size.
- Oʻahu only. Keep the ʻokina and kahakō in all text (Oʻahu, Mōʻiliʻili, Waiʻanae, Kapiʻolani).
- Keep all existing commands and tests working. Do not commit or push.

## Tasks

### 1. Export step (Python)

Add a CLI subcommand `export-dashboard` that reads `outputs/access_dashboard/` and the cached geography, and writes to `dashboard/data/`.

- **`tracts.geojson`:** shoreline-clipped tract polygons with:
  - population and its margin of error;
  - LMI status (low / moderate / middle / upper / unknown);
  - desert flag and community type;
  - teller-reliance estimates, income-based and age-based, both kept;
  - each M7 factor flag separately (LMI, reliance, poverty, disability, NHPI alone-or-combination);
  - minutes to the nearest CPB branch and to any branch, per mode;
  - group shares with margins of error, for groups whose display_status is "show".
- **`dots.json`:** a dot-density layer of 1 dot per 25 residents, placed at random inside the block polygons from `tl_2020_15_tabblock20.zip`.
  - Use a fixed seed, so the same run gives the same dots.
  - Each dot stores its block id. The page needs the block's nearest travel time per mode and network (CPB, any bank or credit union), so that time sliders can recolour dots in the browser.
    - Store these once per block in a separate `blocks.json`, not on every dot.
    - Store minutes rounded to 0.5, with 61 meaning "over 60 or unreachable", and a separate flag for "route unknown".
  - Also write a separate dot set for each group filter: LMI tract residents, NHPI alone-or-combination, Native Hawaiian alone, age 65+, disability, branch-reliant households (income-based), Hispanic or Latino, Black alone-or-combination, Filipino.
  - Include a group only if its display_status is "show" for all three modes.
  - Allocate each group's dots by block, using the block-level group counts.
- **`reach.geojson`:** for each CPB branch and each mode, the area that branch reaches. Build it as the dissolved union of the block polygons it reaches.
  - Precompute at every 5 minutes from 5 to 60, so the outlines follow the time slider in 5-minute steps.
  - If milestone 1 didn't save per-branch block travel times, add that to the `access` run.
- **`deserts.geojson`:** outlines of the banking-desert tracts.
- **`institutions.geojson`:** CPB branches (FDIC coordinates), CPB ATMs (locator), other banks, and credit unions, each with its name, address, type and source.
- **`summary.json`:** island-wide coverage by mode and network, the representation table at the primary standards (with display_status, the 90% interval, and the LMI unknown-tract bound), the sensitivity range for the gate delay, and the source list with vintages.
- Add Python tests for:
  - dot count per block within ±1 of population ÷ 25;
  - group dots summing to the group total ÷ 25 (±1 per block);
  - every dot falling inside its block polygon;
  - the data budget.

### 2. The page (`dashboard/index.html`, plain JS, no framework required)

Layout follows the build doc wireframe:

- **Header:** a dark green bar with the title "Oʻahu Bank Access" and the subtitle "UH Data in Action · Central Pacific Bank".
- **Lens builder (left panel):**
  - travel mode (drive, walk, bus), each with a time slider from 5 to 60 minutes;
    - Defaults: drive 10, walk 15, bus 30.
    - Moving a slider recolours dots from `blocks.json`. It also updates every coverage and representation number, read from the precomputed access curves (`access_curves.csv` exported into `summary.json` or its own file). Nothing is recomputed in the browser.
    - Label the default position "access standard" and say where each standard comes from;
  - network for the status colours (CPB, or any bank or credit union);
  - group filter for the dots;
  - need factors to tick for the need lens;
  - layer toggles.
- **Map (centre):** layers stacked in this order:
  1. land
  2. need lens (tracts shaded by how many ticked factors flag them, 0–5)
  3. dots
  4. desert hatching
  5. reach outlines (one mode at a time)
  6. institutions

  Institutions use a different shape per type (CPB branch, CPB ATM, other bank, credit union) as well as colour. CPB is blue and other banks are grey, matching the deposit team's dashboard.
- **Place card (right):** click a tract to see every factor listed separately, each with its margin of error. Any value whose display_status isn't "show" appears as "too few residents to measure reliably" instead of a number.
- **About this layer (right, under the card):** the four-part explainer (What this shows / Where it comes from / How to read it / Watch out for) for the active layer. Write the explainer text in `dashboard/content/explainers.json`, following the build doc template and its People-layer example. Sources link to the URLs in the build doc's source register.
- **Representation table (below the map):** one row per group showing the ratio, its 90% interval and display_status for the selected mode and network.
  - Sort by ratio.
  - Draw each ratio as a point with an interval line against a reference line at 1.0.
  - Grey out groups marked "too few to measure", labelled in words.
  - Show the LMI row with its unknown-tract bound.

### 3. Accessibility (WCAG 2.1 AA target)

- Text contrast at least 4.5:1, and all controls usable by keyboard with a visible focus outline.
- Colour is never the only signal: shapes for institutions, hatching for deserts, and a text legend for every layer.
- A colour-blind-safe palette for the three dot statuses. Check it with a simulator and note which one you used.
- A "View as table" button for the map that lists the active layer's numbers by tract for screen-reader users.
- Body text at least 14 px. Spell out LMI, NHPI and CRA on first use in each panel.

### 4. Checks

- Add a Node-based test (`dashboard/tests/`, runnable with `node --test`). It should:
  - load `summary.json` and confirm the CPB drive, walk and bus coverage shown on the page equals the Python output, at the default slider positions and at 5, 20 and 45 minutes;
  - recolour dots from `blocks.json` at a slider value, and confirm the share of population reached equals the access curve at that minute;
  - confirm the need-lens count for three sample tracts matches the Python flags.
- Open the page with `python -m http.server` and report any console errors.

## When you finish

Stop and report:

1. Files added or changed.
2. Final data size and page load time on a local server.
3. Screenshots of the page with:
   - the drive / CPB view and all residents;
   - the walk view filtered to Native Hawaiian alone;
   - the place card for one desert tract.
4. Anything in the spec you couldn't do or had to change, and why.
5. Test results for both Python and Node.
