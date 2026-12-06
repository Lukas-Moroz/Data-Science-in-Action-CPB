# Oʻahu Bank Access usability review

## Issue log

| ID | Severity | Scenario | What Pat did | Expected | Actual | Evidence | Likely cause | Proposed fix | Owner | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| X-01 | Blocker | S4, S10 | I clicked land, water, Escape and Back. | Clear my selection, restore the map and revisit it. | Water and Escape kept my tract. Back left the site. The unnamed workaround is the first tract option. | [Screenshot](screens/X-S4-stuck.png) | map.mjs:213, app.mjs:207 | Clear and reset controls, recoverable map URL. | Codex | claimed by X |
| X-02 | Blocker | S1, S2, S8, S11 | I changed the network, then the group and mode. | Read how many are beyond reach and how many routes are unknown for that group. | I saw reached counts only and an island-wide unknown beside the group estimate. | [Screenshot](screens/X-S8-bus.png) | app.mjs:346 | Give a sourced gap sentence with group-specific unknowns. | Codex | open |
| X-03 | Blocker | S3 | I typed Kalihi, Makiki and Mōʻiliʻili in the place list. | Find the places I know. | All three left me at Select a tract. | [Screenshot](screens/X-S3-names.png) | app.mjs:200 | Choose an authoritative tract-to-neighborhood crosswalk and treatment of boundaries. | Codex | needs decision |
| X-04 | Blocker | S6 | I tried McCully and typed Waipio in the site list. | Check the deck comparison. | I landed on Waipahu. No matching Waipiʻo scenario or distance comparison. | [Screenshot](screens/X-S6-deck.png) | index.html:100 | Identify the deck baseline, threshold and result at point of comparison. | Codex | open |
| X-05 | Blocker | S9 | I opened View as table. | Take a ranked top ten into Excel. | The table starts at tract 20.03 and lists reached counts in file order. | [Screenshot](screens/X-S9-table.png) | app.mjs:459 | Offer a ranked tract table with a defined measure and CSV. Neighborhood naming depends on X-03. | Codex | open |
| X-06 | Major | S7 | I opened Representation and found 0.74. | Know what I can say about Native Hawaiian residents. | The line and interval have no plain-language reading. | [Screenshot](screens/X-S7-ratio.png) | app.mjs:373 | Interpret relative representation and uncertainty next to each shown ratio. | Codex | open |
| X-07 | Major | S5 | I started a scenario with the keyboard. | Choose the action first, then read one closure sentence. | Focus skipped Action, and I had to assemble the answer from three columns. | [Screenshot](screens/X-S5-close.png) | whatif-panel.mjs:198,273 | Start at Action and summarize the selected travel mode. | Codex | open |
| X-08 | Major | S10, S12 | I turned on Need, Reach and Territory and took a screenshot. | Tell which overlays and settings I am sharing. | Territory turned off People. The legend is below the visible map. | [Screenshot](screens/X-S12-layers.png) | app.mjs:133,576 | Label active overlays, network, group and data vintage in the map frame. | Codex | open |

## Codex · Pat Kealoha

Chromium, local static site. The laptop tests used 1366×768-equivalent viewports at 125% and 150% (CSS viewport divided by zoom and matching device scale). The conference display used 1920×1080 at 100%. Times estimate Pat’s reading and decision time. Each scenario starts at the default view. Screenshot paths are relative to this log.

### First pass

Action counts omit reloads and count each typed name as one entry. Native select choices count as one selection. Ideal counts assume the same starting page. Confidence runs from 1 to 5.

| Scenario and goal | What I tried, expected and found | Actions / ideal · estimated time | Completed · grade · confidence | My meeting sentence |
| --- | --- | --- | --- | --- |
| S1 · Get a headline | Tab to the skip link. I can read the mode, minutes and bank above the figures without scrolling. | 1 key / 0 · 20 s | Yes · A · 5 | Within a modeled 10-minute drive, CPB reaches an estimated 801,459 Oʻahu residents, with 7,569 residents’ routes unknown. |
| S2 · Compare the gaps | Read CPB, select Any bank or credit union, read again. Both headlines answer the reverse question. | 1 choice / 1 · 40 s | Partly · D · 2 | I can quote 80.1% and 90.9% reached at a 10-minute drive, but I cannot give the two counts outside reach. |
| S3 · Find my neighborhoods | Open tract list, type Kalihi, Makiki and Mōʻiliʻili, Escape. No match and no neighborhood labels to guide me. | 1 click + 3 entries + Escape / 3 entries · 40 s | No · F · 1 | I need an analyst to tell me which tracts make up these neighborhoods. |
| S4 · Undo my mistake | Click land twice, water, Escape, Back. Back takes me out. Reopen, choose Walk, advance time one step, toggle Need, double-click to zoom and drag across the map. No visible recovery. | 8 clicks incl. double-click + 2 keys + Back + drag / 2 · 60 s | No · F · 1 | I would reopen the dashboard before quoting anything. |
| S5 · Close McCully | Tab ×4, Enter, Tab, Enter. Focus landed on the site. On retry Shift-Tab, R, Tab, type McCully, Tab twice, Enter to discard. The walking row answers the question once I line up the headings. | 15 navigation/selection keys or entries / 5 · 55 s | Yes · C · 4 | At 15 minutes on foot an estimated 15,442 ± 1,091 residents lose CPB access after closure, with zero estimated to lose access to every branch and 2,607 residents’ routes unknown. |
| S6 · Verify Waipiʻo | Same keyboard entry, Tab, type McCully, Shift-Tab twice, Enter, Tab, type Waipio. I landed on Waipahu. The tool offers independent scenarios and gives no deck comparison. | 15 keys or entries / 1 · 50 s | No · F · 1 | I cannot use the Waipahu result to verify a move to Waipiʻo. |
| S7 · Understand Native Hawaiian access | Click Representation. I found Native Hawaiian alone, but 0.74 could easily be read as 74% reached. | 1 click / 1 · 35 s | Partly · C · 3 | At a 10-minute CPB drive, Native Hawaiian alone has a ratio of 0.74 with a 90% interval of 0.70–0.78. I need help explaining the comparison. |
| S8 · Count older residents outside bus reach | Choose Bus and Residents age 65 and older. Bus defaults to 30 minutes. I get the count reached and a different population’s unknowns. | 2 choices / 2 · 35 s | Partly · D · 2 | CPB reaches an estimated 117,639 older residents by bus in 30 minutes, but I cannot say how many are beyond reach. |
| S9 · Take the top ten to Excel | Click View as table and scroll to it. I looked for rank, a place name and download. The first column selects the tract. | 1 click + scroll / 2 · 40 s | No · F · 1 | I cannot call the first ten rows the most underserved. |
| S10 · Share this view | Select Any bank or credit union, screenshot, inspect the address. Full viewport shows group and survey date, but the address is still the starting page. | 1 choice + screenshot / 2 · 25 s | Partly · D · 2 | The image shows 910,516 residents reached within a 10-minute drive of any bank or credit union, with 7,569 unknown, but the URL opens CPB. |
| S11 · Explain 80.1% | Read the ACS vintage and unknown count, click Sources, then Sources and assumptions. The link landed on a closed panel. | 2 clicks / 1 · 35 s | Yes · C · 3 | CPB reaches 80.1% of residents within a modeled 10-minute drive using 2020–2024 ACS estimates, and the result depends on the gate delay. |
| S12 · Read the crowded map | Turn on Need, Reach and Territory. Scroll to the map then read the legend below it. People turned off and the layers compete for space. | 3 toggles + scroll / 3 · 40 s | Partly · D · 2 | I cannot attach a resident count to a colored territory from this screenshot. |

| Principle | Before / 5 | What I noticed |
| --- | ---: | --- |
| Forgiveness | 1 | Back left the dashboard after my tract click. |
| Findability | 2 | I found McCully in a removal list, but Makiki had no place entry. |
| Claims | 2 | The two network percentages are clear. Neither tells me the gap count. |
| Visible state | 3 | The map header gives the travel settings. Layers and group sit elsewhere. |
| Plain language | 3 | I could read the closure headings but needed help interpreting the ratio. |
| Readability at zoom | 4 | The headline fit both laptop views with no page-wide overflow. The map occupies less of the screen at 150%. |
| Trust | 2 | Typing Waipio selected Waipahu and the distance change had no explanation. |
| Shareability | 2 | The picture kept some context but the address lost my selected network. |
