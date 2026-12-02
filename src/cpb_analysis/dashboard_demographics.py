"""ACS definitions and allocation of tract characteristics to Census blocks."""
from __future__ import annotations

from dataclasses import dataclass
import gzip
import json

import numpy as np
import pandas as pd

from .dashboard_sources import COUNTY
from .need import ACCESS_TABLES, DEFINITIONS, validate_demographics

FDIC_TABLE = ("https://www.fdic.gov/household-survey/"
              "2023-fdic-national-survey-unbanked-and-underbanked-households-report")
# FDIC 2023 National Survey of Unbanked and Underbanked Households, Table 2.2:
# bank teller as the primary method among banked households.
INCOME_BANDS = ((2, 3), (4, 5, 6), (7, 8, 9, 10), (11, 12), (13, 14, 15, 16, 17))
INCOME_RATES = (.274, .278, .214, .157, .082)
AGE_BANDS = (("B19037", (2,)), ("B25007", (4, 14)), ("B25007", (5, 15)),
             ("B25007", (6, 16)), ("B25007", (7, 8, 17, 18)), ("B19037", (53,)))
AGE_RATES = (.055, .046, .064, .103, .158, .304)
GROUP_RACES = {
    "white": "White", "black": "Black or African American", "aian": "American Indian or Alaska Native",
    "asian": "Asian", "nhpi": "Native Hawaiian or Other Pacific Islander", "other_race": "Some other race",
}
ALLOCATION_METHOD = "2020 P1 block population share within the ACS source geography"


@dataclass(frozen=True)
class Group:
    key: str
    label: str
    table: str
    unit: str = "people"
    geography: str = "tract"


def _read_counties_tracts(raw, table, year):
    path = raw / f"acsdt5y{year}-{table.lower()}.dat.gz"
    keep = (f"1400000US{COUNTY}".encode(), f"1500000US{COUNTY}".encode(), f"0500000US{COUNTY}|".encode())
    with gzip.open(path, "rb") as stream:
        header = stream.readline().decode("utf-8-sig").rstrip().split("|")
        if header[0] != "GEO_ID":
            raise ValueError(f"Expected GEO_ID first in {path}")
        rows = [line.decode("utf-8").rstrip("\r\n").split("|") for line in stream if line.startswith(keep)]
    frame = pd.DataFrame(rows, columns=header).set_index("GEO_ID")
    if frame.empty or frame.index.has_duplicates:
        raise ValueError(f"Missing or duplicate Honolulu County ACS records in {table}")
    return frame


def _counts(frame, table, lines, stat):
    values = frame[[f"{table}_{stat}{line:03d}" for line in lines]].apply(pd.to_numeric, errors="coerce")
    return values.where(values >= 0)


def _count_pair(frame, table, lines):
    estimates = _counts(frame, table, lines, "E").sum(axis=1, min_count=len(lines))
    moes = _counts(frame, table, lines, "M")
    if len(lines) == 1:
        return estimates, moes.iloc[:, 0]
    return estimates, np.sqrt(moes.pow(2).sum(axis=1, min_count=len(lines)))


def _scope(frame, geography):
    prefix = {"tract": "140", "block_group": "150", "county": "050"}[geography] + f"0000US{COUNTY}"
    chosen = frame.loc[frame.index.str.startswith(prefix)].copy()
    chosen.index = chosen.index.str[9:].rename({"tract": "geoid", "block_group": "block_group_geoid",
                                               "county": "county_fips"}[geography])
    return chosen


def branch_reliance(tables, income_rates=INCOME_RATES, age_rates=AGE_RATES):
    """Expected teller-primary households and 90% MOEs under each FDIC model."""
    output = {}
    for name, bands, rates in (
        ("income", [("B19001", band) for band in INCOME_BANDS], income_rates),
        ("age", AGE_BANDS, age_rates),
    ):
        estimates, moes = zip(*[_count_pair(tables[table], table, lines) for table, lines in bands])
        rate = np.asarray(rates, dtype=float)
        if rate.shape != (len(bands),) or not np.isfinite(rate).all() or ((rate < 0) | (rate > 1)).any():
            raise ValueError(f"FDIC {name} rates must be {len(bands)} probabilities")
        expected = pd.concat(estimates, axis=1).mul(rate).sum(axis=1, min_count=len(bands))
        expected_moe = np.sqrt(pd.concat(moes, axis=1).mul(rate).pow(2).sum(axis=1, min_count=len(bands)))
        households = pd.concat(estimates, axis=1).sum(axis=1, min_count=len(bands))
        output[f"reliant_{name}"] = expected
        output[f"reliant_{name}_moe"] = expected_moe
        output[f"reliance_{name}_rate"] = expected.div(households.where(households > 0))
    return pd.DataFrame(output)


def load_access_demographics(root, year, income_rates=INCOME_RATES, age_rates=AGE_RATES):
    raw = validate_demographics(root, year, ACCESS_TABLES)
    all_tables = {table: _read_counties_tracts(raw, table, year) for table in ACCESS_TABLES}
    tracts = {table: _scope(frame, "tract") for table, frame in all_tables.items()}
    base = tracts["B01003"].index
    detailed = ("B02015", "B02016")
    for table, frame in tracts.items():
        if table not in detailed and set(frame.index) != set(base):
            raise ValueError(f"{table} and B01003 differ in Honolulu County tract coverage")
    output = pd.DataFrame(index=base)

    def add_pair(target, name, frame, table, lines):
        target[name], target[f"{name}_moe"] = _count_pair(frame, table, lines)

    add_pair(output, "population", tracts["B01003"], "B01003", [1])
    add_pair(output, "households", tracts["B11001"], "B11001", [1])
    add_pair(output, "median_household_income", tracts["B19013"], "B19013", [1])
    groups = [Group("all_residents", "All residents", "B01003")]
    for line, (key, label) in enumerate(GROUP_RACES.items(), 2):
        name = f"{key}_alone"
        add_pair(output, name, tracts["B02001"], "B02001", [line])
        groups.append(Group(name, f"{label} alone", "B02001"))
        source = f"B020{line + 6:02d}"
        name = f"{key}_alone_or_combination"
        add_pair(output, name, tracts[source], source, [1])
        groups.append(Group(name, f"{label} alone or in combination", source))
    for key, label, table, line in (("two_or_more_races", "Two or more races", "B02001", 8),
                                    ("hispanic_or_latino", "Hispanic or Latino", "B03002", 12)):
        add_pair(output, key, tracts[table], table, [line])
        groups.append(Group(key, label, table))
    # "Two or more races" is already a multiracial category; B02008–B02013
    # publish six single-race responses counted alone or with other races.
    for key, (table, lines, denominator) in DEFINITIONS.items():
        if key == "nhpi":
            continue
        add_pair(output, key, tracts[table], table, lines)
        add_pair(output, f"{key}_denominator", tracts[table], table, [denominator])
        output[f"{key}_rate"] = output[key].div(output[f"{key}_denominator"].where(lambda x: x > 0))

    groups += [Group("age65_plus", "Residents age 65 and older", "B01001"),
               Group("disability", "Residents with a disability", "B18101"),
               Group("lmi_residents", "Residents of LMI tracts", "FFIEC 2026"),
               Group("limited_english", "Limited-English-speaking households", "C16002", "households")]
    output["nhpi_combination_share"] = output.nhpi_alone_or_combination.div(output.population.where(lambda x: x > 0))
    output = output.join(branch_reliance(tracts, income_rates, age_rates))
    geography_data, availability = {}, {}
    for table in detailed:
        scoped = {geo: _scope(all_tables[table], geo) for geo in ("block_group", "tract", "county")}
        populated = output.index[output.population.gt(0)]
        if set(populated).issubset(scoped["tract"].index):
            geography = "tract"
        elif len(scoped["block_group"]):
            geography = "block_group"
        elif len(scoped["county"]):
            geography = "county"
        else:
            raise ValueError(f"No usable Honolulu County geography for {table}")
        availability[table] = {"published_at_tract_level": bool(len(scoped["tract"])),
                               "tract_rows": len(scoped["tract"]), "county_rows": len(scoped["county"]),
                               "block_group_rows": len(scoped["block_group"]), "geography_used": geography}
        variables = json.loads((raw / f"{table}_metadata.json").read_text())["variables"]
        target = output if geography == "tract" else geography_data.setdefault(
            geography, pd.DataFrame(index=scoped[geography].index))
        for code, item in sorted(variables.items()):
            if not code.startswith(f"{table}_") or not code.endswith("E") or code.endswith("_001E"):
                continue
            key = code[:-1].lower()
            label = item["label"].split("!!")[-1].strip(":")
            add_pair(target, key, scoped[geography], table, [int(code[-4:-1])])
            groups.append(Group(key, f"{label} ({'Asian' if table == 'B02015' else 'Pacific Islander'} alone)",
                                table, geography=geography))
    return output.sort_index(), groups, geography_data, availability


def allocate_blocks(blocks, census, columns, geography="geoid"):
    """Allocate a count or its MOE using 2020 residents' shares in the source area."""
    if blocks.block_geoid.duplicated().any() or census.index.has_duplicates:
        raise ValueError("Block and ACS geography IDs must be unique")
    if not set(blocks[geography]).issubset(census.index):
        raise ValueError(f"2020 populated blocks lack matching ACS geographies: {geography}")
    result = blocks.join(census[columns], on=geography, validate="many_to_one")
    total = result.groupby(geography).population_2020.transform("sum")
    if (result.population_2020 <= 0).any():
        raise ValueError("Block allocation requires populated 2020 blocks")
    allocated = result[columns].mul(result.population_2020 / total, axis=0)
    return pd.concat([blocks, allocated], axis=1)
