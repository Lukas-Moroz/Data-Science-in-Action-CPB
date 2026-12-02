# CPB Access Dashboard — Build Doc

As of Dec 1, 2026. Copied from the claude.ai build doc; this file is now the editable version in the repo.

## Purpose and framing

The dashboard is a standing decision aid: it shows which Oʻahu residents are underserved or underrepresented by bank branches, and why, without asking where CPB earns the most deposits. It does not recommend a site.

- **Question:** Who on Oʻahu lacks reasonable access to a bank branch, and which communities are missing from who CPB reaches?
- **What CPB gets:** a web map it can return to for any future opening, closure or relocation question, with a what-if tool to test a location.
- **Place in the presentation:** opens the group talk as a preface. The deposit work (H1–H3) follows and answers the business side.
- **Why it belongs:** CPB's own problem statement asks for "a ranked list of underserved areas" as part of the deliverable (combined deck, slide 2).
- **Scope:** Oʻahu only (Honolulu County, FIPS 15003). Area growth and land-sale finances are out of scope.
- **Build mode:** solo first, structured so the Map / Evidence / Sites dashboard planned in the deposit deck (slide 13) can absorb it later.
- **Rule for every number:** it traces to a source in the register below, or it does not go on a slide.

## Evidence rules

The evidence ranks CPB's own problem statement and federal regulators first. Our own choices count least, and every one of them must be labelled and tested.

| Tier | What counts | Examples | How it may be used |
| --- | --- | --- | --- |
| 1 | CPB-supplied material and federal regulators | CPB use-case deck; FFIEC; FDIC; Federal Reserve; Census Bureau | Definitions and headline numbers |
| 2 | Published research from regulators, agencies or peer review | Fed working papers; Fed district reports; FTA policy | Methods and supporting claims |
| 3 | Reputable nonprofit or industry reports | Aloha United Way ALICE; National CAPACD | Context only, never a scoring input |
| 4 | Our assumptions | A gate delay; a time limit with no published standard | Allowed only if labelled "assumption" and run at several values |

Each claim in the source register carries one status:

- **Verified:** the source page was opened and the exact number or wording found.
- **Needs check:** a source is named but the number has not been confirmed on the page.
- **Assumption:** tier 4, with the values it is tested at.
- **Withdrawn:** said earlier, could not be backed, kept on the list so it is not reused.

## Definitions

Underserved describes a place, underrepresented describes a group, and need is the weight that says whose access matters most. They are three separate statistics and are never added into one score.

| Term | Definition | Unit | Grounding |
| --- | --- | --- | --- |
| Banking desert | No bank or credit union branch inside the tract or within 2 miles (urban), 5 miles (suburban) or 10 miles (rural) of its population center | Tract | Fed Communities definition, based on the 2022 interagency CRA proposal (tier 1) |
| Underserved | A resident with no branch within the access standard for a given mode. Reported twice: CPB only, and any bank or credit union | Person, counted from census blocks | Banking-desert definition, extended to travel modes |
| Underrepresented | A group whose share of residents within reach of CPB is below its share of Oʻahu. Representation ratio = share within reach ÷ share of Oʻahu; below 1 means underrepresented | Group | Our construction from Census counts (tier 4, stated as a formula) |
| Need: LMI | Tract median family income below 50% (low) or 50–80% (moderate) of the area median | Tract | CRA standard definition; FFIEC flags; cited in CPB use-case deck sources (tier 1) |
| Need: branch reliance | Expected share of households whose main way to bank is a teller, from their age and income mix | Tract | FDIC 2023 survey, Table 2.2 (tier 1) |

### Access standard by mode

| Mode | Standard | Grounding | Status |
| --- | --- | --- | --- |
| Straight-line distance | 2 / 5 miles by tract type | Fed Communities banking-desert definition | Headline measure |
| Walk | 15 minutes | FTA treats half a mile as about a 15-minute walk; a 2026 Fed Board paper anchors its densest areas at 0.75 miles, a 15-minute walk at 3 mph | Keep 15 min at 3 mph; test 2 mph |
| Drive | 10 minutes | Matches the deposit model's "within a 10-minute drive" features (deposit deck, slides 6 and 8). No external standard found | Assumption; shown as a curve |
| Bus | 30 minutes | No published standard found | Assumption; shown as a curve from 15 to 60 minutes |

The FTA figure is a transit-stop standard, borrowed by analogy, not a banking rule. Say so on the slide.

### Why branch reliance belongs in need

Among banked households, the share naming a teller as their main way to bank falls steadily with income (FDIC 2023, Table 2.2).

| Household group | Teller is main method (%) |
| --- | --- |
| Income under $15,000 | 27.4 |
| $15,000–$30,000 | 27.8 |
| $30,000–$50,000 | 21.4 |
| $50,000–$75,000 | 15.7 |
| $75,000 or more | 8.2 |
| Aged 65 or older | 30.4 |
| Disabled, aged 25–64 | 18.4 |
| Native Hawaiian or Other Pacific Islander | 14.2 |
| All banked households | 15.1 |

FDIC notes that "primary method" is not visit frequency. The defensible wording is "more likely to rely on a teller," not "visit branches more."

### Groups measured for representation

Every minority or underrepresented group the Census publishes for Oʻahu tracts gets its own representation ratio. A ratio is shown only where the estimate is reliable enough.

On Oʻahu no race group is a majority: Asian alone is the largest at 42.6%, White alone is 18.8%, NHPI alone 9.9%, and two or more races 24.4% (ACS 2019–2023, table B02001). The mainland meaning of "minority" (everyone except non-Hispanic White) would cover over 80% of residents. So each group is measured on its own, never as one "minority" total.

| Family | Groups | Census table | Status |
| --- | --- | --- | --- |
| Race, alone | White, Black, American Indian or Alaska Native, Asian, NHPI, some other race, two or more races | B02001 | In repo |
| Race, alone or in combination | Same groups, counting multiracial residents in each group they report | B02008–B02013 | To download |
| Ethnicity | Hispanic or Latino | B03002 | To download |
| Detailed Asian | Filipino, Japanese, Chinese, Korean, Vietnamese and others | B02015 | To download; tract availability to confirm |
| Detailed Pacific Islander | Native Hawaiian, Samoan, Marshallese, Chuukese and others | B02016 | To download; tract availability to confirm |
| Other groups | Age 65+, disability, LMI tract residents, limited-English households | B01001, B18101, FFIEC, C16002 | In repo except FFIEC; limited English shown only for areas larger than a tract |

NHPI is the lead group on the slides. The dashboard shows every group.

## Data inventory

Most inputs are already in the repo. The gaps are newer Census data, LMI flags, block-level population and CPB's ATM list.

| Dataset | Vintage | Geography | Use | Status |
| --- | --- | --- | --- | --- |
| ACS 5-year detailed tables | 2019–2023 in repo; 2020–2024 released Jan 2026 | Tract | Population, income, age, disability, vehicles, race | Upgrade to 2020–2024 |
| ACS NHPI alone or in combination (B02012) | 2020–2024 | Tract | NHPI toggle: alone vs alone-or-in-combination | To download |
| Census 2020 block population | 2020 | Block | Where people live, for distances and the dot map | To download |
| FFIEC census flat file | 2026 | Tract | LMI income level flags | To download by hand (site blocks automated fetch) |
| FDIC Summary of Deposits | June 2026 | Branch | Bank branch locations | In repo |
| NCUA credit union offices | June 2026 | Office | Credit union locations | In repo; 15 Oʻahu addresses unmatched |
| CPB branches and ATMs | Current | Location | CPB layer and ATM toggle | Collect from CPB's public locator (see note) |
| OpenStreetMap roads | Archived extract | Road segment | Drive and walk times | In repo; base roads need a fix |
| TheBus GTFS | Current feed | Stop and trip | Bus times | In repo |
| LODES workplace jobs | 2022 | Block | Daytime population context | In repo; 2023 available |
| FDIC 2023 household survey | 2023 | National, state, metro | Branch-reliance weights; unbanked context | Verified tables |
| Honolulu assessed land values | Current year | Parcel | Optional land-cost layer | To confirm on city open data |

**CPB location list:** collected from CPB's public branch and ATM locator for this non-commercial student project. FDIC already supplies CPB's branch locations, so the locator is needed mainly for ATMs. The Institutions layer cites the locator and the date the list was collected.

**Reliability of tract estimates on Oʻahu** (median relative error = margin of error ÷ 1.645 ÷ estimate):

| Variable | Median tract error (%) | Tracts above 40% (%) |
| --- | --- | --- |
| Age 65+ | 16 | 5 |
| Disability | 23 | 7 |
| Poverty | 39 | 47 |
| No vehicle | 50 | 57 |
| No internet | 51 | 65 |
| NHPI alone | 53 | 69 |
| Limited English | 64 | 66 |

Variables with high error are shown with a reliability flag, or only for areas larger than a tract.

## Metrics

Every metric is a count of people or a ratio built from counts, so each one can be traced back to the Census and the branch lists.

| # | Metric | What it counts | Unit | Answers |
| --- | --- | --- | --- | --- |
| M1 | Desert population | Residents in banking-desert tracts, any bank or credit union | People | Where is there no banking nearby at all? |
| M2 | CPB-underserved population | Residents beyond the access standard from every CPB branch, per mode | People | Where does CPB in particular not reach? |
| M3 | Underserved LMI residents | M2, limited to LMI tracts | People | Are the gaps falling on lower-income areas? |
| M4 | Underserved branch-reliant households | Households beyond the standard × their FDIC teller-reliance rate | Households | How many who depend on tellers are cut off? |
| M5 | Representation ratio | A group's share within reach ÷ its share of Oʻahu, per mode, for every group in the groups table | Ratio (1 = fair) | Which groups are missing from CPB's reach? |
| M6 | Access curve | Share of residents reaching a branch within t minutes, t = 5 to 60 | % by minute | Do the results depend on the time limit we chose? |
| M7 | Need agreement | How many need definitions flag a tract (LMI, reliance, poverty, disability, NHPI) | 0–5 | Is this tract high-need under every reasonable definition? |
| M8 | What-if effect | Change in M2–M5 when a hypothetical CPB branch is added at, or removed from, a chosen point | People or ratio | What would opening or closing a branch here change? |
| M9 | Branch territory and options | Each block's nearest CPB branch by travel time, and the number of branches within T (0, 1, 2, 3+) | Branch; count | How far does each branch's reach extend, and who depends on a single branch? |

### Representation ratio

```latex
RR_{g,m} = \frac{P_{g,m}^{\text{reached}} / P_{m}^{\text{reached}}}{P_{g} / P}
```

Here g is a group, m a travel mode, P a population count, and "reached" means within the access standard of a CPB branch. Example from current outputs: NHPI residents are 9.9% of Oʻahu but 8.2% of those within a 10-minute drive of CPB, so RR = 0.83.

### Uncertainty shown with each number

- Census counts carry their margin of error as a low–high range.
- What-if results report how much they change across the time limits, need definitions and resampled Census values.
- Any value built from a variable above 40% error carries a visible reliability flag.

### What-if method

The what-if tool counts who gains or loses a branch within the access standard when CPB adds or removes one location. Both directions come from published definitions, and no weights are involved.

- **Adding a branch** is the coverage question in the maximal covering location model ([Church and ReVelle, 1974](https://link.springer.com/doi/10.1007/BF01942293)): how many people newly fall within a fixed service standard of a new facility.
- **Removing a branch** generalises the Fed's "potential banking desert": a tract that becomes a desert if one branch closes ([Philadelphia Fed, 2026](https://www.philadelphiafed.org/-/media/FRBP/Assets/Community-Development/Reports/older-adults-banking-deserts.pdf)). Here it is counted per resident: people whose only branch within the standard is the one removed.
- **Number of options** follows the Fed Board paper, which measures distance to the nearest *and* third-nearest branch "to capture banking options" ([Adams and Sherlund](https://www.federalreserve.gov/econres/feds/wheres-the-bank-banking-access-in-the-era-of-branch-consolidation.htm)).

For block b with population P_b, travel time t_bj to branch j, network N, and standard T for a mode:

```latex
\text{Covered}_b(N) = \mathbf{1}\left[\min_{j \in N} t_{bj} \le T\right]
```

```latex
\text{Gain}(s) = \sum_b P_b \, \mathbf{1}[t_{bs} \le T] \, \big(1 - \text{Covered}_b(N)\big)
```

```latex
\text{Loss}(k) = \sum_b P_b \, \mathbf{1}[t_{bk} \le T] \, \big(1 - \text{Covered}_b(N \setminus \{k\})\big)
```

```latex
\text{Options}_b = \left|\{\, j \in N : t_{bj} \le T \,\}\right|
```

The same sums run with any group count in place of P_b, so M2–M5 can be recomputed after the change.

**What the tool reports for one add or remove, per mode, at the slider's time T:**

| Output | Meaning |
| --- | --- |
| Residents gaining CPB access | Gain(s) for the CPB network |
| ... of whom had no branch of any kind | Gain(s) for the any-bank-or-credit-union network: first access to banking at all |
| Residents losing their only CPB branch | Loss(k) for the CPB network |
| ... who are left with no branch of any kind | Loss(k) for the any-branch network: new desert residents |
| Change per group | Each group's gain or loss count, and its new representation ratio, with margins of error and the display rule |
| Change in LMI and branch-reliant underserved | M3 and M4 before and after |

No composite score and no automatic ranking. A reader may sort by any single column.

**Where a branch can be placed:** the browser can't route, so additions are limited to precomputed points.

1. **Existing bank, credit union and CPB ATM sites.** These are places already used for financial services. That shows the kind of site is plausible, not that a property is available.
2. **The population center of every block group.** Labelled "exploratory point, not a verified site."

Removals cover each existing CPB branch.

**Uncertainty:** group counts carry their margins of error. The time slider shows how results change with T. The gate-delay range from the sensitivity file is stated alongside drive results.

### Branch territory instead of branch pull

The Huff model needs a distance-decay setting, and no published value for bank branches was found. Picking one would be an unsupported assumption. Two parameter-free views answer the same question ("how far does each branch's reach extend?"):

- **Nearest-branch territory:** each block is shaded by its nearest CPB branch by travel time. The deposit team's slide 17 sketch uses the same idea.
- **Options count:** each block shows 0, 1, 2 or 3+ branches within T, using the Options formula above. One option marks residents who would become underserved if that branch closed.

Status: accepted Dec 1, 2026, replacing the Huff branch-pull model. Huff can return later if a published distance-decay value for bank branches is found.

## Dashboard layout and layers

The map of Oʻahu is the main view. Layers stack on it, a side card breaks down any place you click, and need factors are combined by counting how many agree, not by weighting them.

```text
+----------------+  +--------------------------------------+  +------------------+
| Lens builder   |  | Oʻahu map (main view), layers stacked |  | Place card       |
|                |  |                                      |  | Click a tract:   |
| Need factors:  |  | [ People: dot density, base layer ]  |  | LMI status       |
| LMI, reliance, |  | [ Branches and ATMs: 4 shapes     ]  |  | teller reliance  |
| poverty,       |  | [ Reach: drive, walk or bus       ]  |->| desert status    |
| disability,    |->| [ Banking deserts: hatched        ]  |  | minutes to CPB   |
| NHPI           |  | [ Need lens: agreement, 0 to 5    ]  |  | group shares ±   |
|                |  | [ Branch territory (toggle)       ]  |  +------------------+
| Travel mode:   |  | [ Land cost (low priority)        ]  |  | About this layer |
| drive/walk/bus |  |                                      |  | What, source,    |
| Institutions,  |  |                                      |  | how to read,     |
| toggles        |  |                                      |  | caveat           |
+----------------+  +--------------------------------------+  +------------------+
                                     |
                                     v
+----------------------------------------------------------------------------------+
| What-if: add or remove a CPB branch at a chosen point; see the change in          |
| underserved people and representation ratios; compare up to three points         |
+----------------------------------------------------------------------------------+
```

Controls sit on the left, the map in the middle, explanations on the right, and the what-if tool underneath.

### Layers

| Layer | How it is drawn | Why this and not a heat map |
| --- | --- | --- |
| People | Dot density: 1 dot ≈ 25 residents, placed by census block. Colour = reached by CPB / reached only by other banks or credit unions / nothing in reach. Filter: all residents or any group in the groups table, plus branch-reliant households | Shows people, not land. Large, empty tracts (North Shore, Waiʻanae ridges) stop dominating the picture |
| Institutions | Points with a distinct shape and colour each: CPB, other bank, credit union, ATM. Each toggles on or off | Shape plus colour stays readable for colour-blind viewers |
| Reach | Outline of the area each branch reaches by drive, walk or bus; pick one mode at a time | Makes McCully's walk-only reach visible without exaggerated distance |
| Banking deserts | Hatched outline around desert tracts | Hatching keeps the dots underneath visible |
| Need lens | Tracts shaded by need agreement (M7) for the factors ticked in the lens builder | A count of agreeing definitions avoids picking weights |
| Branch territory (toggle) | Each dot takes the colour of its nearest CPB branch by travel time. An options view shows 0, 1, 2 or 3+ branches within the slider time | No distance-decay setting to invent; matches the deposit team's nearest-branch sketch (slide 17) |
| Land cost (toggle, low priority) | Equal-area hexagons, 5 classes of median assessed land value per sq ft on commercially zoned parcels; grey where none | Equal-area cells remove the tract-size bias; labelled "assessed value, not market price or build cost" |

### Panels

- **Lens builder (left):** tick need factors and travel mode. The map and counts update; nothing is summed behind the scenes.
- **Place card (right):** for a clicked tract, every factor listed separately: LMI status, teller-reliance estimate, desert status, minutes to the nearest CPB branch by each mode, group shares and their margins of error.
- **About this layer (right, under the card):** the explainer for whatever layer is active (standards in the next section).
- **What-if (bottom):** pick a point to add or remove a CPB branch and see M8. Up to three points side by side. Mōʻiliʻili is a worked example, not the purpose.

### Technology

A static web map page, so CPB can open it in a browser with nothing to install.

- **Data:** the existing Python pipeline (`src/cpb_analysis`) precomputes every layer and writes GeoJSON files.
- **Map:** MapLibre GL JS. It draws with WebGL, which handles the roughly 40,000 dots the People layer needs (1,003,666 residents at 25 per dot).
- **What-if:** limited to precomputed candidate points (a regular grid plus existing branch addresses). Travel times come from the Python routing ahead of time, because the browser cannot route on its own.
- **Hosting:** any static host, such as GitHub Pages, from one `dashboard/` folder.
- **Time sliders:** one per mode, 5–60 minutes, defaulting to the access standards. Dots recolour from each block's nearest travel time. Coverage and representation numbers come from the precomputed access curves, already calculated at every minute from 5 to 60.
- **Street context (later):** draw major roads from the OpenStreetMap extract the routing already uses, so no tile service is needed. For now the map uses Census shapes only.

### Matching the deposit team's dashboard

Their live "McCully Branch Study" page ([slide figures repo](https://github.com/KantaS12/cpb-slide-figures)) has Map / Evidence / Sites tabs, a dark green header, and a branch card with large numbers, each followed by its source and date. Reuse these where it costs nothing, so the access map can later become a fourth tab:

- The same point colours: CPB branch blue, other bank grey.
- Their stat-card pattern (number, label, source and date), which already matches the explainer template.
- No other design work to match; their figures are reference only.

## Explainer copy and accessibility

Every layer, chart and number carries a short explainer in the same four parts, so a CPB reader never has to ask where a number came from.

### Explainer template

1. **What this shows:** one sentence in plain words.
2. **Where it comes from:** dataset, year and publisher, linked.
3. **How to read it:** what each colour, shape or size means, and what counts as high or low.
4. **Watch out for:** the main limitation, in one sentence.

Example, People layer:

> **What this shows:** where Oʻahu residents live, and whether a bank branch is within reach. **Where it comes from:** 2020 Census block counts (U.S. Census Bureau); branch lists from FDIC (June 2026) and NCUA (June 2026). **How to read it:** each dot is about 25 people. Teal = within reach of CPB; grey = reachable only by another bank or credit union; orange = nothing in reach. **Watch out for:** dots are spread at random within each block, so a single dot is not a real household.

### Accessibility requirements

- Target WCAG 2.1 AA: text contrast at least 4.5:1, every control usable by keyboard, visible focus.
- Colour is never the only signal: institutions differ by shape, deserts by hatching, and every map state has a text label.
- A colour-blind-safe palette, checked in light and dark themes.
- Every map and chart has a "view as table" button listing the same numbers for screen-reader users.
- Text at least 14 px, plain words, no unexplained acronyms. LMI, CRA and NHPI are spelled out on first use in each panel.
- Hawaiian place names keep the ʻokina and kahakō (Oʻahu, Mōʻiliʻili, Waiʻanae).

## Source register

Fifteen claims are verified against their source, five still need a check, two are labelled assumptions, and four earlier statements are withdrawn.

| Claim | Source | Status |
| --- | --- | --- |
| Hawaiʻi unbanked rate 3.5% in 2023 (90% CI 2.1–6.0); U.S. 4.2% | [FDIC 2023 survey, Appendix Table A.3](https://fdic.gov/household-survey/2023-fdic-national-survey-unbanked-and-underbanked-households-appendix-tables) | Verified |
| Urban Honolulu metro unbanked rate 3.7% (90% CI 2.1–6.5) | [FDIC 2023 survey, Appendix Table A.4](https://fdic.gov/household-survey/2023-fdic-national-survey-unbanked-and-underbanked-households-appendix-tables) | Verified |
| NHPI households unbanked 4.8% nationally (90% CI 1.8–12.1) | [FDIC 2023 survey, Appendix Table A.2](https://fdic.gov/household-survey/2023-fdic-national-survey-unbanked-and-underbanked-households-appendix-tables) | Verified |
| Teller as main banking method by income, age, disability and race (Definitions table) | [FDIC 2023 survey report, Table 2.2](https://www.fdic.gov/household-survey/2023-fdic-national-survey-unbanked-and-underbanked-households-report) | Verified |
| "Primary method" does not measure how often a method is used | [FDIC 2023 survey report, footnote 27](https://www.fdic.gov/household-survey/2023-fdic-national-survey-unbanked-and-underbanked-households-report) | Verified |
| Nearly one-third of banked adults 65+ rely mainly on a teller; people with disabilities, lower incomes or in rural areas are more likely to bank in person | [Philadelphia Fed, Older Adults and Banking Deserts (May 2026)](https://www.philadelphiafed.org/-/media/FRBP/Assets/Community-Development/Reports/older-adults-banking-deserts.pdf) | Verified |
| Banking desert = no branch within 2 / 5 / 10 miles (urban / suburban / rural); urban = in a metro's principal city | [Fed Communities, Banking Deserts](https://fedcommunities.org/data/banking-deserts/) | Verified |
| Desert definition is based on "very low branch access" in the 2022 interagency CRA proposal (final rule not checked) | [Fed Communities, Banking Deserts FAQ](https://fedcommunities.org/data/banking-deserts/) | Verified |
| Half a mile is about a 15-minute walk; FTA sets a half-mile pedestrian catchment around transit stops | [FTA policy statement, 76 FR 52046 (Aug 19, 2011)](https://www.govinfo.gov/content/pkg/FR-2011-08-19/html/2011-21273.htm) | Verified |
| 0.75 miles = a 15-minute walk at 3 mph; census blocks measure branch distance better than tracts; LMI = below 50% / 50–80% of area median family income | [Adams and Sherlund, "Where's the Bank?", Fed Board FEDS 2025-086 (rev. 2026)](https://www.federalreserve.gov/econres/feds/wheres-the-bank-banking-access-in-the-era-of-branch-consolidation.htm) | Verified |
| CPB locator lists branches and ATMs; site terms limit use to personal, non-commercial purposes | [CPB locations](https://www.cpb.bank/locations/), [terms of use](https://www.cpb.bank/terms-of-use/) | Verified |
| No race group is a majority on Oʻahu: Asian alone 42.6%, two or more races 24.4%, White alone 18.8%, NHPI alone 9.9% | ACS 2019–2023 table B02001, Honolulu County, computed from the file in `data/raw/rq45_demographics/` | Verified |
| 41% of Hawaiʻi households are in poverty or below the ALICE line | CPB use-case deck, slide 15, citing Aloha United Way ALICE 2024 | Needs check |
| ACS 2020–2024 5-year estimates were released Jan 29, 2026 | [Census Bureau press release](https://www.census.gov/newsroom/press-releases/2026/embargo-acs-5-year-estimates.html) | Needs check |
| All of Oʻahu is one metro area (Urban Honolulu), so no tract is rural under the desert definition | Census metro delineation files | Needs check |
| Relative error above 40% marks a low-reliability estimate | Common practice; source to confirm | Needs check |
| Adding a facility to cover the most people within a service standard is the maximal covering location problem | [Church and ReVelle, Papers of the Regional Science Association 32: 101–118 (1974)](https://link.springer.com/doi/10.1007/BF01942293) | Verified |
| A potential banking desert is a tract that becomes a desert if one branch closes | [Philadelphia Fed, Older Adults and Banking Deserts (May 2026)](https://www.philadelphiafed.org/-/media/FRBP/Assets/Community-Development/Reports/older-adults-banking-deserts.pdf) | Verified |
| The Fed Board paper measures the third-nearest branch to capture banking options | [Adams and Sherlund, FEDS 2025-086](https://www.federalreserve.gov/econres/feds/wheres-the-bank-banking-access-in-the-era-of-branch-consolidation.htm) | Verified |
| Huff model: Huff, "Defining and Estimating a Trading Area," Journal of Marketing 28(3), 1964 | Not used for now; publisher page blocked automated access | Needs check |
| 10-minute drive and 30-minute bus limits | Ours; drive matches the deposit model. Shown as curves | Assumption |
| Base residents drive out with no gate delay; people from outside cannot drive through bases | Ours: gate checks happen on entry. 3- and 10-minute exit delays kept as sensitivity | Assumption |
| "Banked low-income people use branches more" | Replaced by the FDIC wording: more likely to rely on a teller | Withdrawn |
| "Half a mile (about 10 minutes) is the usual distance for walking to a bus stop" | Replaced by the FTA figure: half a mile is about 15 minutes | Withdrawn |
| "Military pay is by direct deposit, so service members are almost all banked" | DoD regulation could not be reached; do not use until sourced | Withdrawn |
| "Micronesian and Marshallese (COFA) residents are documented as underbanked in Hawaiʻi" | No source found yet; do not use until sourced | Withdrawn |

## Open questions and build order

Data housekeeping comes first, because every later number depends on counting people correctly.

### Build order

1. **Housekeeping:** ACS 2020–2024, block populations, FFIEC LMI flags, race and ethnicity tables for every group, base-road fix, CPB ATM list.
2. **Core metrics M1–M7** at block level, checked against the current tract-level outputs.
3. **Robustness:** access curves, alternative need definitions, resampled Census values.
4. **What-if M8:** travel times for the candidate grid and branch addresses, then add/remove effects.
5. **Dashboard prototype:** Oʻahu web map with People and Institutions layers and their explainers.
6. **Remaining layers and panels:** Reach, Deserts, Need lens, Place card, What-if.
7. **Branch territory and options views.**
8. **Accessibility pass:** contrast, keyboard use, "view as table" on every view.
9. **Preface slides,** built only from verified rows of the source register.
10. **If time allows:** land cost toggle.

### Decisions

| Date | Decision |
| --- | --- |
| Dec 1, 2026 | The dashboard is a standing decision aid, independent of where the next branch goes; Mōʻiliʻili is a worked example |
| Dec 1, 2026 | Representation ratios cover every minority or underrepresented group with reliable Census data, not only NHPI |
| Dec 1, 2026 | Delivered as a static web map page |
| Dec 1, 2026 | Land cost (assessed value) stays, as a low-priority toggle |
| Dec 1, 2026 | ATM locations come from CPB's public locator |
| Dec 1, 2026 | Branch pull (Huff) replaced by nearest-branch territory and options count: no unsourced distance-decay setting, no deposits |
| Dec 1, 2026 | A group's representation ratio is shown only when its combined estimate passes the 40% relative-error check; otherwise "too few residents to measure reliably" |
| Dec 1, 2026 | Military base residents exit with no gate delay; no through-trips across bases; 3 and 10 minutes are sensitivity only |

### Open questions

- [ ] Collect Oʻahu ATM locations from the CPB locator and record the date collected.
- [ ] Confirm the detailed Asian (B02015) and Pacific Islander (B02016) tables are published at tract level for Honolulu County.
