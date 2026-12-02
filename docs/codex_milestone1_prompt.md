# Codex prompt — Milestone 1: data housekeeping and core access metrics

You are working in the `Data-Science-in-Action-CPB` repository. Read `docs/build_doc.md` first: it is the spec. Then read `README.md` and `src/cpb_analysis/rq45.py`, `access.py`, `routing.py` and `need.py`.

## Goal

Build the data layer for an Oʻahu bank-access web map. Count residents as accurately as possible with the newest data, then compute metrics M1–M7 from the build doc. **This milestone produces data files and tests only. Do not build the web map yet.**

## Ground rules

- Oʻahu only (Honolulu County, FIPS 15003).
- Every downloaded source goes through the existing `download` pattern: cached under `data/raw/<source>/` with a `manifest.json` recording URL, retrieval time, bytes and sha256. `run`-style commands must work offline from the cache.
- Never turn missing values into zeros. Never invent data. If a source can't be fetched, fail with a clear message saying where to put the file by hand.
- Every assumption gets a named, configurable parameter and is written to the run metadata.
- Keep the existing `run` (RQ4/RQ5) and `deposits` commands and their tests working. Write new outputs to `outputs/access_dashboard/`. Do not overwrite `outputs/rq45/` or touch the presentation files.
- Use the existing virtualenv: `.venv/bin/python`. Tests run with `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v`.
- Keep the ʻokina and kahakō in user-facing text (Oʻahu, Mōʻiliʻili, Waiʻanae).
- Do not commit or push. Leave changes for review.

## Tasks

### 1. Newer and more complete Census data

- Move the ACS year from 2019–2023 to 2020–2024 (`YEAR` in `need.py` becomes a parameter, default 2024). Keep the existing tables.
- Add race and ethnicity tables for every group: B02008–B02013 (race alone or in combination), B03002 (Hispanic or Latino), B02015 (detailed Asian), B02016 (detailed Pacific Islander).
- Check whether B02015 and B02016 are published at tract level for Honolulu County. Record the answer in the run metadata. If they aren't, use the smallest geography that is published and say so.
- Add B19037 (age of householder by household income) and B19001 (household income) for the branch-reliance metric.
- Add 2020 Census block population for Honolulu County (2020 redistricting data, table P1), plus block internal points from TIGER `tabblock20`.

### 2. LMI flags

- The FFIEC census flat file (2026) blocks automated downloads. Write a loader that reads it from `data/raw/ffiec/` when present. If the file is missing, fail with instructions telling the user where to download it and where to place it.
- LMI = tract income level low (below 50% of area median family income) or moderate (50–80%).

### 3. Military base roads

- `routing.py` drops roads tagged `access=private` (`DENIED`, around line 43), so base residents can't drive or walk out. About 25 tracts (~69,000 people) are currently unreachable by car. `outputs/rq45/rq4_tract_access.csv` lists them: drive mode, CPB network, infinite nearest time.
- Change routing so trips that **start** inside a restricted area can use its private roads to get out, through a gate delay parameter (default 3 minutes; also run 0 and 10). Trips **from outside** still can't enter. Branches located inside a base serve only that base's residents.
- Write an audit CSV listing each formerly unreachable tract, its old and new nearest travel time, and whether it is a base. Some of these tracts may not be bases (for example tract 15003004500); flag those separately rather than forcing them through.

### 4. CPB branches and ATMs

- Collect Oʻahu branch and ATM entries from https://www.cpb.bank/locations/ into `data/raw/cpb_locations/`, with the collection date in the manifest.
- Geocode the addresses the same way `credit_unions.py` does, and write an audit of unmatched addresses.
- Cross-check CPB branches against the FDIC branch list already in the repo and report any mismatches.

### 5. Block-level people

- Origins = 2020 populated blocks (internal points), not tract points.
- ACS characteristics exist only at tract or block-group level. Allocate them to blocks in proportion to block population (an assumption; name it in the metadata). A test must check that block totals add back up to tract totals.
- Routing cost: drive and walk can run one reverse search per destination (about 221 banks and credit unions, plus CPB ATMs). Bus is costlier. If per-block bus routing is too slow, aggregate blocks to block groups for bus only and record that choice.

### 6. Metrics M1–M7

Implement them exactly as defined in `docs/build_doc.md` (Metrics section):

- **M1 banking deserts:** Fed Communities definition, no bank or credit union within 2 miles (urban) or 5 miles (suburban) of the tract's population-weighted center, computed from block populations, straight-line distance.
  - Urban = tract mainly inside the metro area's principal city. Make the principal-city geography a configurable input, record which file was used, and record whether any Oʻahu tract counts as rural.
- **M2 CPB-underserved:** residents beyond the access standard from every CPB branch, per mode. Defaults: walk 15 min at 3 mph, drive 10 min, bus 30 min. Also report the "any bank or credit union" version.
- **M3:** M2 restricted to LMI tracts.
- **M4 branch-reliant households:** apply FDIC 2023 Table 2.2 teller-as-primary-method rates to households.
  - Rates by income: under $15k 27.4%, $15–30k 27.8%, $30–50k 21.4%, $50–75k 15.7%, $75k+ 8.2%.
  - Rates by householder age: 15–24 5.5%, 25–34 4.6%, 35–44 6.4%, 45–54 10.3%, 55–64 15.8%, 65+ 30.4%.
  - Compute an income-based estimate and an age-based estimate separately and report both. Don't combine them into a joint model. Cite the table in the code.
- **M5 representation ratio:** for every group in the build doc's groups table, per mode. Formula: (the group's population within reach ÷ total population within reach) ÷ (the group's Oʻahu population ÷ total Oʻahu population).
  - Propagate ACS margins of error approximately.
  - Flag any value built from an estimate whose relative error (MOE ÷ 1.645 ÷ estimate) is above 0.40.
- **M6 access curves:** the share of residents within t minutes of a CPB branch, and of any bank or credit union, for t = 5…60 in 1-minute steps, per mode, overall and for each group.
- **M7 need agreement:** for each tract, count how many factors flag it:
  - LMI (FFIEC);
  - top Oʻahu quintile of branch reliance;
  - top quintile of poverty rate;
  - top quintile of disability rate;
  - top quintile of NHPI share (alone or in combination).

  Make the quintile threshold a parameter.

### 7. Command and outputs

- Add a CLI subcommand `access` that runs tasks 5–6 offline and writes to `outputs/access_dashboard/`:
  - `blocks.csv`
  - `tract_metrics.csv`
  - `representation.csv`
  - `access_curves.csv`
  - `deserts.csv`
  - `base_roads_audit.csv`
  - `run_metadata.json`, with every parameter, source manifest hash and assumption
- Extend `download` to fetch the new sources.

### 8. Tests

Add unit tests for:

- block allocation conserving tract totals;
- the representation ratio on a toy example (an RR of 0.83 must come out as 0.83);
- desert classification at the 2- and 5-mile boundaries;
- FDIC rate mapping from ACS income and age bands;
- gate-delay routing (an origin inside a restricted area can leave; an origin outside can't enter);
- reliability flags.

## When you finish

Stop and report:

1. What you changed, file by file.
2. Headline numbers, compared with the current tract-level results:
   - CPB coverage was 77.6% by drive, 14.6% by walk and 51.7% by bus.
   - The NHPI representation ratio by drive was 0.83.
3. What is unresolved: the FFIEC file, B02015/B02016 availability, the principal-city source, any CPB addresses that didn't geocode.
4. Run time of the `access` command, and any shortcut you took for bus.
