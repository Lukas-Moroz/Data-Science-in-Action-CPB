# Public input snapshots

The files in `raw/` are part of the repository. Analysis uses these local snapshots
and does not need an API key or network connection. `raw/manifest.json` records the
source URL, observation year, retrieval timestamp, byte sizes and SHA-256 hashes.
Do not add `data/` or `*.gz` to `.gitignore`.

| Input | Snapshot | Use |
| --- | --- | --- |
| [FDIC Summary of Deposits](https://api.fdic.gov/banks/docs) | Hawaii, June 30 2026 | Bank/branch identifiers, location, deposits, opening date and service type |
| [Census Gazetteer](https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/) | Hawaii tracts, 2023 | Tract internal points and land area |
| [ACS 5-year summary files](https://www.census.gov/programs-surveys/acs/data/summary-file.2023.html) | 2019–2023, B01003, B19013, B11001 | Population, median household income, households and margins of error |
| [LODES workplace counts](https://lehd.ces.census.gov/data/lodes/LODES8/hi/wac/) | Hawaii, 2022, S000/JT00 | Total and office-sector jobs at workplace blocks |

The ACS API returned a page requiring an API key when this pipeline was built.
The download command therefore uses the official keyless table-based summary
files. Their complete national contents are kept with gzip compression only
(about 24 MiB in total). The loader reads Hawaii tract records from those files;
it does not rely on an undocumented API, discard the original source, or
substitute a different survey year.

## Definitions and transformations

- FDIC `DEPSUMBR` is thousands of dollars. The normalized `deposits_dollars`
  column multiplies it by 1,000 exactly once. `UNINUMBR` is the branch identifier,
  `CERT` is the bank identifier and `STCNTYBR` is the county FIPS identifier.
- The FDIC snapshot contains 217 records, including 207 service-type 11 and
  7 service-type 12 branches. The loader returns all 217 records and lets the
  analysis apply its explicit full-service filter. The PDF's count of 201
  full-service branches is not reproducible from those service codes alone.
- All ACS variables use the total estimate, line 001. B01003 is population,
  B11001 is households, and B19013 is median household income in 2023 dollars.
  Negative Census special values become missing, never zero. The corresponding
  90% ACS margins of error are retained in `_moe` columns but the baseline model
  does not propagate survey uncertainty. There are 42 tracts with unavailable
  income estimates in this snapshot.
- Gazetteer `INTPTLAT`/`INTPTLONG` are internal points, not guaranteed geometric
  centroids or viable branch sites. ACS and Gazetteer have the same 461 Hawaii
  tract IDs. The file includes some zero-population/water tracts, so candidate
  selection must apply its own explicit eligibility rule.
- LODES8 uses 2020 census block geography. Taking the first 11 digits of the
  15-digit workplace block geocode gives the tract ID. These IDs match the ACS
  and Gazetteer data. No coordinate-based join or crosswalk is needed for this
  aggregation. A tract with no workplace-block record has zero covered jobs.
- `office_jobs = CNS09 + CNS10 + CNS11 + CNS12`: information, finance and
  insurance, real estate/rental/leasing, and professional/scientific/technical
  services. This follows the PDF's office-sector definition. These are industry
  counts, not a count of people in office occupations. `C000` counts all jobs,
  so a person can contribute more than one job. See the [LODES technical
  documentation](https://lehd.ces.census.gov/data/lodes/LODES8/LODESTechDoc8.3.pdf).
- No credit-union locations or road travel-time matrix is included in these
  downloads. The feature module documents the radius approximation it uses.
- The supplied root-level CPB CSV remains the source for its own 2020–2026
  trend analysis. Its missing/closed-branch conventions need separate treatment
  from the annual FDIC cross-section.

## Refresh and verification

From the repository root, after installing the package:

```sh
python -m cpb_analysis.data
python -m cpb_analysis.data --refresh
```

Without `--refresh`, existing files must match the recorded checksums. Refresh
explicitly replaces the pinned snapshots and their manifest entries, so review
the resulting data changes before committing them. Downloads validate content
before replacing a cached file. FDIC responses must include all reported rows;
the loader raises an error instead of silently accepting a truncated response.

The loader performs additional checks for duplicate identifiers, matching tract
coverage and valid LODES block geography. It reports missing/altered files as
errors rather than downloading data implicitly during an analysis run.

The dashboard’s place search uses office names, addresses and containing census tracts from the exported FDIC Summary of Deposits and NCUA member-service offices. Selecting an office shows its tract. A neighborhood may contain several tracts.
