# RQ4 and RQ5 evidence

The research definitions are on pages 15–16 of the supplied
`CPB_Branch_Recommendation_Combined.pptx.pdf` PowerPoint export: access equity
and McCully's unique reach. The unrelated newer mid-project PDF is excluded.

## ACS need and equity indicators

`src/cpb_analysis/need.py` downloads the official **2019–2023 ACS five-year**
summary files and Census variable dictionaries into `raw/rq45_demographics/`.
All complete national summary files remain in the repository with gzip
compression only. Loading selects Hawaii census-tract rows and does not access
the network. The local manifest records exact URLs, retrieval times, original
and stored SHA-256 hashes, sizes and survey period.

Official sources:
[2023 table-based summary files](https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/)
and [ACS five-year API variable metadata](https://api.census.gov/data/2023/acs/acs5/groups.html).
The keyless summary files avoid depending on a user's Census API key.

| Output | Numerator | Denominator / universe |
| --- | --- | --- |
| `poverty_rate` | B17001_002E | B17001_001E: population for whom poverty status is determined |
| `no_vehicle_rate` | B08201_002E | B08201_001E: households |
| `no_internet_rate` | B28002_013E | B28002_001E: households |
| `limited_english_rate` | C16002_004E + 007E + 010E + 013E | C16002_001E: households |
| `disability_rate` | B18101_004E + 007E + 010E + 013E + 016E + 019E + 023E + 026E + 029E + 032E + 035E + 038E | B18101_001E: civilian noninstitutionalized population |
| `age65_plus_rate` | B01001_020E through 025E + 044E through 049E | B01001_001E: total population |
| `nhpi_share` | B02001_006E | B02001_001E: total population |

The table definitions were checked against the downloaded Census dictionaries.
The national summary-file column syntax is `B17001_E002`; the dictionary/API
syntax in the table above is `B17001_002E`. These refer to the same estimate.
The corresponding `M` variables contain ACS 90% margins of error.

`nhpi_share` is explicitly **Native Hawaiian and Other Pacific Islander alone**.
It excludes people who report NHPI together with another race and therefore
does not represent every Native Hawaiian or Pacific Islander resident. It is a
tract-level population share for an ecological comparison, not an individual
classification or measure of financial need. Race never enters the need index.

## Need index assumptions

The six non-race rates receive equal weights. Among tracts with all six rates,
each rate becomes an unweighted statewide percentile rank. The mean of those
six ranks is `need_index`, between 0 and 1. Higher values indicate more of the
selected potential barriers to replacing physical branch access. Tracts are
then assigned `need_quintile` using percentile ranks of the index, with average
ranks for ties. Tied tracts stay together, so fifths may differ in size.

Poverty represents economic constraints; unavailable vehicles, internet and
limited household English represent different access barriers. Disability and
age 65+ are included as explicit screening assumptions. This index is neither
an estimate of unbanked households nor an ALICE classification. The supplied
income field can be inspected separately; it is not also included in the index,
which would partly double-count poverty.

Missing or suppressed estimates remain missing. A zero denominator produces a
missing rate. The index requires all six rates and reports
`need_component_count`; there is no imputation and no silent change of weights.
Count numerators and their denominators are retained for auditing. For a sum,
the saved count MOE uses the root sum of squared component MOEs, an approximation
that omits unavailable covariances. Survey uncertainty is not propagated into
the index or downstream access estimates. A bootstrap interval over tracts
must not be described as incorporating ACS survey measurement uncertainty.

To download or verify the cached demographic inputs:

```bash
PYTHONPATH=src python -m cpb_analysis.need
```

`--refresh` explicitly replaces cached snapshots. Download content is checked
before a completed cache file replaces the previous version. A missing or
altered verified source fails loading rather than silently contacting a server.

## Branches and geocoding

The base FDIC source is the archived June 2026 Hawaii Summary of Deposits.
RQ4/RQ5 retain full-service types 11, 12 and 13, regardless of deposit amounts.
The [official NCUA June 2026 quarterly ZIP](https://ncua.gov/files/publications/analysis/call-report-data-2026-06.zip)
is retained in `raw/rq45_credit_unions/`. Its branch table has 164 Hawaii offices
with `MemberServices=1`. The Census batch geocoder matched 137, including 77
of 92 Oʻahu offices. All requests, responses, match types and exclusions remain
in the repository. An address-range geocode is not a surveyed entrance point.
Membership restrictions, capacity and branch hours are not modeled.

## Roads, transit and boundaries

- Roads: © [OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright).
  The Overpass query and full compressed response are in `raw/rq45_routing/`.
  The bounding box is latitude 21.20–21.75, longitude −158.32–−157.60.
- Transit: [TheBus official GTFS](https://www.thebus.org/transitdata/production/google_transit.zip),
  retained intact. The pinned analysis departs on 2026-11-24 at 10:00 Hawaii time.
  The feed covers 2026-11-22 through 2027-03-06. Bus routes only; rail is excluded.
  Refreshing the feed changes its date coverage; a date without service fails
  explicitly rather than producing a false no-access result.
- Shapes: [2023 Census Hawaii tract TIGER/Line ZIP](https://www2.census.gov/geo/tiger/TIGER2023/TRACT/tl_2023_15_tract.zip),
  retained in `raw/rq45_boundaries/`. Its 461 tract IDs match the Gazetteer.
- Map shapes: [2023 Census Hawaii cartographic tract ZIP (1:500,000)](https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_15_tract_500k.zip),
  retained in `raw/rq45_boundaries/`. Clipped to the shoreline and used for drawing maps only. TIGER/Line shapes extend
  over coastal water, which misaligns maps with the island. It omits water-only tracts; none are analyzed.
  Native NAD83 coordinates are used for regional display, not navigation.

Drive speeds use parseable OSM maxspeed tags or explicit road-class defaults.
Walking is 4.8 km/h (steps 2.4 km/h). Endpoint connectors are straight-line walks,
limited to 500 m. The bus calculation includes scheduled waiting, connections,
up to 20 minutes per access/egress walk, five minutes per transfer walk and a
two-minute boarding buffer, with a direct-walking fallback. No traffic, signal
delays, turn restrictions, node barriers, wheelchair profile, fares or real-time
service disruptions are modeled. Limits and speed defaults are recorded in the
run metadata and routing source. The result is a transparent research scenario,
not a navigation service.

## Interpretation

The final analysis uses the same successfully snapped tract cohort across all
selected modes. Excluded residents and branches are listed in the routing
audits. Tract-level observations share one internal point, so within-tract
variation and small unique catchments can be missed. Unknown routes remain
separate from disconnected or over-horizon routes. Retained 90% ACS margins of
error are not propagated into bootstrap intervals. Neither the hypotheses nor
the report establish a causal benefit of relocation.

The access calculation adapts the binary two-step floating catchment method
from the spatial-accessibility literature to branch locations with equal supply.
See the [authors' description of 2SFCA and its limitations](https://www.niu.edu/landform/papers/jhap741_e2sfca.pdf).
The implemented binary threshold does not apply distance-decay weights.
