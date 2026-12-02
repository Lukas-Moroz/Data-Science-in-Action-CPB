# CPB branch access: RQ4 and RQ5

Code for the questions in **`CPB_Branch_Recommendation_Combined.pptx.pdf`, pages 15–18**:

- **RQ4 — Who has the weakest branch access?** Compare access across tract need and Native Hawaiian and Other Pacific Islander (NHPI) population.
- **RQ5 — Who does McCully reach that others don't?** Measure unique coverage, rank alternative sites by additional reach, and compare coverage from one to three sites.

This supplied PowerPoint export contains RQ4/RQ5. The editable `.pptx` files are older and stop at H3. The newer `Mid-data-in-action presentation.pdf` is excluded. Original presentations are unchanged.

## Run

Requires Python 3.10+. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install .

# All research inputs are saved locally; analysis requires no network.
PYTHONPATH=src python -m cpb_analysis run
PYTHONPATH=src python -m unittest discover -s tests -v
```

Open **[outputs/rq45/report.html](outputs/rq45/report.html)** for the offline report. It embeds its images and can be shared as one file. Separate PNGs can be inserted into PowerPoint. CSVs contain every tract and candidate, not just plotted subsets.

To download the sources into a fresh checkout or validate an existing cache:

```bash
PYTHONPATH=src python -m cpb_analysis download
# Explicitly replace snapshots; review the resulting changes.
PYTHONPATH=src python -m cpb_analysis download --refresh
```

**All downloaded data stays in `data/raw/`.** Source archives, complete national ACS tables compressed with gzip, geocoding requests/responses, and provenance manifests are versionable and are not ignored. Each source file is below 100 MiB, although the complete data directory is sizeable. Manifests retain URLs, dates, byte sizes and checksums.

The `cpb-analysis` console command is also installed. `PYTHONPATH=src` uses local code changes without reinstalling. When running elsewhere, supply `--repo /absolute/repository/path` before the subcommand.

## RQ4: access equity

The binary **two-step floating catchment area** calculation:

1. Divide each branch's one supply unit by all residents within its travel-time catchment.
2. Sum those branch contributions for each tract and scale to 10,000 residents.

This measures competition-adjusted branch availability under equal-capacity assumptions. Outputs also include reachable branch counts, coverage and nearest travel time. Three networks are kept separate: CPB, all FDIC full-service banks, and banks plus mapped NCUA member-service offices. Credit-union membership eligibility and operating hours are not modeled.

The **need index** is the equal-weight mean of statewide percentile ranks for poverty, households without vehicles, households without internet, limited-English households, disability and age 65+. All six components are required; missing values never become zero. Statewide tract quintiles remain fixed when comparing Oʻahu modes. These are screening assumptions, not ALICE classifications or probabilities of being unbanked. Race does not enter the need index.

Population-weighted equity comparisons use the highest versus lowest need quintile and NHPI versus other residents. NHPI uses the ACS **race-alone** definition, excluding multiracial NHPI people. Group populations weight tract-level access scores; the comparisons are ecological associations, not individual travel estimates.

The 95% intervals resample approximately 5 km spatial blocks with access scores and quintile labels held fixed. They do not propagate ACS measurement error, routing error, index-weight choices or recomputed catchment competition. No hypothesis is automatically declared proved.

## RQ5: McCully and alternative locations

McCully-only reach means a tract can reach McCully but no alternative in the named network. CPB-only and competitor-inclusive results answer different questions and are reported separately.

Every relocation scenario uses **the same CPB network with McCully removed**. Each candidate and the McCully reference is then added to that base. Rankings report newly covered residents, residents in the highest-need quintile, and differences from restoring McCully. Candidate tract internal points are not verified parcels. Reach is potential geographic coverage, not actual customers or deposits retained.

The one-to-three-site coverage curves greedily maximize either population or highest-need population. Exact coverage unions prevent double counting. McCully's reference address is eligible. Greedy selection is a screening heuristic, not proof of the optimal site set.

An optional deposits-versus-reach chart accepts externally validated scores:

```bash
PYTHONPATH=src python -m cpb_analysis run --deposit-scores path/to/scores.csv
```

Supply unique `site_id` and positive numeric `relative_score` columns. IDs are `tract_<11-digit GEOID>` or `mccully_anchor`. Unmatched scores remain missing. No original fitted deposit model was supplied, so the default run ranks geographic reach only.

## Routing and scenarios

The runnable routing analysis covers **Oʻahu**, matching the road extract and TheBus network. Statewide ACS inputs remain available for extensions. Tract residents share one origin point, which can miss within-tract variation and small McCully-only catchments. The point is the Census Gazetteer internal point, except for tracts whose internal point is more than the snap limit (500 m) from the road network, typically large rural tracts whose point falls in mountains or unroaded land. Those 27 tracts use the in-tract road node nearest the median of the tract's own road nodes, a proxy for where residents live. `routing_origin_audit.csv` records `origin_point_source` and `origin_shift_km` (median 3 km). Candidate sites use the same points.

| Mode | Default access budget | Calculation |
| --- | --- | --- |
| Drive | 10 minutes | Directed OSM road graph; posted or declared road-class speeds |
| Walk | 15 minutes | OSM walking graph; 4.8 km/h, or 2.4 km/h on steps |
| Bus or walk | 30 minutes | GTFS calendar and scheduled connections, waiting, transfers, and direct-walk fallback |

The pinned transit scenario is **2026-11-24 at 10:00 Pacific/Honolulu**, independent of execution date. It includes buses and excludes Skyline rail. Defaults are a 90-minute journey horizon, 20 minutes per access/egress walk, five minutes per transfer walk, a two-minute boarding buffer, and 500 m maximum endpoint snap. Endpoint connectors are straight-line walks. The mode budgets are configurable assumptions, not estimated travel preferences.

Drive estimates omit congestion, signals and turn restrictions. Routing also omits node barriers, wheelchair profiles, fares and real-time disruption. Stops and tract points can be inaccessible despite appearing nearby.

```bash
# Change budgets without rebuilding compatible routes.
PYTHONPATH=src python -m cpb_analysis run --drive-minutes 15 --walk-minutes 20 --bus-minutes 45
# Another scheduled departure; routes rebuild automatically.
PYTHONPATH=src python -m cpb_analysis run --service-date 2026-11-25 --departure-time 12:00:00
# Road-only analysis.
PYTHONPATH=src python -m cpb_analysis run --modes drive,walk
```

Unknown snaps are `NaN`; disconnected or over-horizon routes are `inf`. The pipeline excludes unknown origin/destination snaps across every selected mode to preserve a common cohort, and records excluded population and branch IDs. Unmatched credit-union addresses are audited separately. Any omissions can bias equity and overstate unique coverage; review the audits. With the road-anchored points, all 322 populated Oʻahu tracts (1,003,666 residents) are routed.

Travel caches require matching source manifests, coordinates, IDs, routing code and settings. `--rebuild-travel` forces recomputation. Runs overwrite `outputs/rq45/`; save a copy before comparing scenarios.

## Sources and outputs

Sources are FDIC June 2026, NCUA June 2026, archived Census address geocodes, ACS 2019–2023 detailed tables, Census 2023 Gazetteer/TIGER boundaries (shoreline-clipped cartographic shapes for maps), an archived Oʻahu OSM extract, and TheBus GTFS. See [data/RQ45_SOURCES.md](data/RQ45_SOURCES.md) for exact definitions and links. © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright); transit schedules from [TheBus](https://www.thebus.org/transitdata/).

| Output under `outputs/rq45/` | Purpose |
| --- | --- |
| `report.html`, `*.png` | Offline report and presentation figures |
| `rq4_tract_access.csv` | Tract access by mode and network |
| `rq4_need_quintiles.csv` | Population-weighted group summaries |
| `rq4_equity_gaps.csv` | Equity differences and intervals |
| `rq5_mccully_unique_reach.csv` | McCully-only population by mode/network |
| `rq5_mccully_catchments.csv` | Tract-level coverage classifications |
| `rq5_candidate_reach.csv` | All candidate gains versus the reference |
| `rq5_high_need_sites.csv` | H5 shortlist: candidates located in highest-need tracts |
| `rq5_coverage_curves.csv` | Zero-to-three-site coverage without double counting |
| `routing_*_audit.csv` | Included/excluded route snaps |
| `credit_union_geocode_audit.csv` | Source offices and geocoding outcomes |
| `run_metadata.json`, `summary.json` | Settings, source/code hashes, source questions and results |

Start at [rq45.py](src/cpb_analysis/rq45.py). Core calculations are in [access.py](src/cpb_analysis/access.py), travel times in [routing.py](src/cpb_analysis/routing.py), and need definitions in [need.py](src/cpb_analysis/need.py). Normalized inputs and travel matrices are in `data/processed/rq45/`.

The separate `deposits` command and `outputs/deposit_baseline/` retain exploratory H2/H3 work. They are not inputs to the RQ4/RQ5 results.
