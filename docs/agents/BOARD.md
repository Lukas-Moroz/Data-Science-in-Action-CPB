# Task board

Status: `todo` → `doing (<agent>)` → `review` → `done`. Only Claude sets `done`.
Rules: [AGENTS.md](../../AGENTS.md). Gemini: [GEMINI.md](../../GEMINI.md). Reports go in `docs/agents/reports/<id>.md`.

Now: **Codex does C-2** (approved below). **Gemini does G-3**, then G-4 once C-2 is in review. C-7 waits for `data final`.

---

## Gemini (visual review)

### G-1 · Roleplay walkthroughs and clutter ledger · `done` (b70f185 on `dashboard_design_audit`)
Play the six roles in [roleplay.md](roleplay.md) on the current build and produce the clutter ledger and the "Simplest version" section.
- Viewports: R1 and R5 at Presenter (1366×768 @125%), R6 at Projector 1920×1080, R3 at Desktop, R4 at Phone (390×844).
- While you're in Pearl City, Waipahu and ʻAiea, check the **drive, 10 min, CPB** map. Since commit 70f7665, blocks right next to a branch should never be orange or brown, and the new light-purple "Route unknown" blocks should look intentional, not broken. Report any that look wrong, with a screenshot and the place name.
- Done when the ledger covers every visible element on the Map, Who is within reach, What-if and Sources screens, and every role has a timed path.

### G-2 · Q&A drill, timed · `dropped`: C-4 automated it, and G-4 covers the 20-foot readability check
Run [ux_review_prompt.md §3b](../ux_review_prompt.md) as the presenter at Projector 1920×1080. For each question, record the time, the actions taken, whether the answer is visible to the room, and whether text is readable from 20 feet away.
- Done when every question has a time and a pass or fail against its budget, and failures have a screenshot.

### G-3 · Figure legibility · `done` (d0ce502 on `dashboard_design_audit`; Claude applied the fixes in ab8e88b)
Review `outputs/huff/*.png` and `outputs/route_validation/drive_walk_vs_osrm.png` as slides on a projector. Is the takeaway readable in 5 seconds? Is any text too small? Does any color pair fail for color-blind viewers?
- Read the files from the main worktree (`~/Documents/GitHub/Data-Science-in-Action-CPB/outputs/`). Claude is regenerating them now, so numbers may shift by a little; judge the layout, text size and color, not the values.
- For each figure: pass or fail at 1920×1080 viewed from 20 feet, the smallest text in points, and one concrete fix. Don't edit the figures.

### G-4 · Check C-2 and the final data · `todo` (start when C-2b says `review`)
Rebase first (`git rebase access-dashboard`), and use the main server at `127.0.0.1:8765`.
1. Re-run R1, R3 and R5 from [roleplay.md](roleplay.md) at their viewports. For each G-1 finding that C-2 addressed (G1-03 to G1-10), say fixed, partly fixed or not fixed, with a screenshot.
2. Pearl City recheck on **drive, 10 min, CPB**: tract 80.08, just west of Pearl Highlands Branch, should now be blue. Then sweep the whole island at 1920×1080 for any orange or brown block sitting right next to a CPB branch diamond, and list each with the tract and the place name.
3. Readability from 20 feet at Projector 1920×1080: the headline, the legend, the What-if result and the top-10 table. Flag any text below 14 px.
- Report: `docs/agents/reports/G-4.md`, same table format.

---

## Codex (code)

### C-1 · Committed browser smoke test · `done`
Add `dashboard/tests/smoke.mjs`, run with `node dashboard/tests/smoke.mjs [url]` and not picked up by the `*.test.mjs` glob. Use the playwright-core path in AGENTS.md. At 1093×614 @1.25 and 1920×1080:
1. The page loads with no console errors and the map is drawn.
2. The claim card's headline number equals the matching value in `dashboard/data/summary.json` for the default settings.
3. Searching "Waiʻanae" and picking the first match opens a place drawer with a heading.
4. In What-if, dropping a pin near Nānākuli produces a result heading containing "near".
5. Switching Drive → Walk → Bus changes the headline.

Exit non-zero on any failure and print which step failed.
- Files: `dashboard/tests/smoke.mjs` (new), plus one line under Commands in `AGENTS.md`.
- Don't change app code to make a step pass. If a step can't pass, report why.
- Hand-back: [C-1 report](reports/C-1.md).

### C-2 · Apply the approved fixes and cuts · `done` (7bbd2e1, de9e6fb, 04d6dec, edc8823); one follow-up in C-2b
From Gemini's G-1 report (`git show dashboard_design_audit:docs/agents/reports/G-1.md`, screenshots under `docs/agents/reports/screens/` on that branch) and the C-4 drill. One commit per screen, in this order. Run the unit tests and `smoke.mjs` before each commit, and update `qa_drill.mjs` and `smoke.mjs` selectors if a label you were told to change breaks them.

**Ground rules.** Change no number, formula or threshold. Keep every caveat sentence's words; you may move one. The only wording changes allowed are the ones quoted below. Claude has already rewritten the Sources panel (8b857f4); leave its text alone. Don't touch `src/`, `dashboard/data/` or `dashboard/content/`.

**1 · Map screen** (`app.mjs`, `index.html`, `styles.css`)
- a. Filter rail (G1-03): a long option in a `<select>` must not collapse the rail at 1440×900. Fix the select to the rail's width and let its text truncate. Where the rail does collapse (narrow screens), the opened "Map filters" panel overlays the map as a drawer instead of pushing the map below the fold, so a change is visible while you make it.
- b. Map scroll (G1-03): turn on MapLibre `cooperativeGestures` so scrolling the page never zooms the map. Pinch, ⌘/Ctrl+scroll and the +/− buttons still zoom. Check that the drill and smoke scripts still pass.
- c. Start over (C-4 Q18, G-1 ledger): rename "Reset map view" to "Start over". One click restores the default settings, clears the selected tract, and clears all What-if scenarios and their markers.
- d. Need view (G1-09): when "Where is need highest?" is active, hide the controls that don't change that map. First confirm in code which state the need layer actually reads; don't guess.
- e. Branch areas (G1-09): draw the borders between branch areas at 2 px so they separate on a projector. Place each branch label at a point inside its largest piece (for example a pole of inaccessibility), not at the centroid, so "Kapolei Branch" doesn't float over Waiʻanae. Keep the single fill color; don't add per-branch colors.
- f. Legend (G1-10): the "CPB branch" diamond entry is visible in every view, including Gaps only.
- g. Footnote and actions above the fold (G1-10, ledger): at 1920×1080 and 1093×614, the map footnote must not be cut off at the bottom, and "View as table" and "Copy map link" should be visible without scrolling. Move them, for example into the bar above the map; keep the footnote's words.
- h. Top navigation order matches the page order (G1-10).

**2 · Table view** (`app.mjs`, plus `styles.css` if needed)
- a. Place column (C-4 Q15, G1-07): never use an institution name ("Shipyard Branch" is a credit union). Use the first place inside the tract. If there is none, use the nearest place within 3 km of the tract as "near X". Otherwise "—". Place names are now spelled with the ʻokina and kahakō (65b69fe), so don't strip them.
- b. Exports (G1-07): add "Download all tracts as CSV" for the active layer, next to the top-10 download. Files get readable names (the group's label, not `b02016_002`) and include columns for mode, minutes, network and group, plus the banking-desert flag and the need-factor count where the layer has them.
- c. Sorting (G1-07): the tract table's column headers sort, the same way the What-if tables already do.

**3 · Who is within reach** (`app.mjs`, `styles.css`)
- a. One scale header (G1-06, G1-10): show `0.5× · 1× (equal) · 1.5×` once in the table head; rows draw only the dot, interval and 1× line. Fix the missing `×` on 1.5.
- b. No inner scroll box when 9 or fewer rows show. At 390×844 the table fits its container: no clipped header, and the 1× line is visible.

**4 · What-if** (`whatif-panel.mjs`, `whatif.mjs` if needed, `styles.css`)
- a. Headline (G1-04, C-4 Q7): the result sentence gives all three modes in one sentence, using the computed values, for example "Closing McCully: [drive] lose CPB access within a 10-minute drive, [walk] within a 15-minute walk, [bus] within 30 minutes by bus." No new figures, only the ones already in the table.
- b. Labels: "Lose only CPB branch" becomes "Lose CPB access"; "No branch left" becomes "No bank left in reach"; "First branch access" becomes "First bank in reach".
- c. Start (G1-04): replace "Start a scenario" with two buttons, "Test a new site" and "Test closing a branch", that open a scenario with that action already set. Sort the closure list alphabetically.
- d. Pins (G1-05): keep every scenario's pin on the map, numbered to match its card. When "Place pin at map center" fails, the message says what to do: "Move the map so its center is over a neighborhood, then try again."
- e. Cards (G1-05, C-4 Q8): show the island-wide "unknown routes" line once above the cards, not in each card. Shorten the pin note to "Rough match · 0.6 mi to the nearest modeled point", with the distance computed as now. Cards in one row line up mode by mode. Three cards fit side by side at 1093×614, or scroll sideways, rather than wrapping a third card to a new row.
- f. Change by group (G1-05): sort by the size of the change, largest first, with low-reliability rows after reliable ones. Show the top 8 rows and a "Show all groups" toggle.
- g. Modeled site list (ledger): put the long list behind an "Or pick from the list of modeled sites" disclosure. Don't offer existing CPB branches as sites to add. Label block-group entries with their place name ("near Waiʻanae") instead of `Block group 15003…`.

**Not approved, so leave these:** cutting "Pick a census tract" (it's the keyboard path), per-branch territory colors, and anything that changes a number.
- Files: `dashboard/app.mjs`, `whatif-panel.mjs`, `whatif.mjs`, `index.html`, `styles.css`, the drill and smoke scripts, and `docs/agents/reports/C-2.md`. Screenshots of each screen at 1093×614 and 1920×1080 go in the report.

### C-3 · Snap blocks to the connected road network · `done` (c27445e). Claude implemented it, and private roads are now exit-only too
Root cause of the Pearl City fault: `snap_points` attaches each block to its nearest road node even when that node sits on a fragment cut off from the island network. Cross-mode checks (70f7665) now mark those blocks "unknown" instead of wrongly "beyond reach", but about 27,000 residents remain unknown. The fix is to snap only to nodes in each mode graph's largest connected component (strongly connected for drive, weakly for walk), keeping `max_snap_km`. Claude re-runs the pipeline and signs off on the numbers. Don't start until this says `todo`.

---

### Ground rules for C-4 to C-6
- **The data is changing.** Claude is rerunning the pipeline with the road-network fix, so the numbers in `dashboard/data/` will change. Build and debug against whatever is there now, then do a final run when the line below says `data final`. Read every number from the screen or from `dashboard/data/`; never hard-code one.
- **Don't change the app** (`dashboard/*.mjs`, `index.html`, `styles.css`, `content/`). Gemini's G-1 audit will lead to UI cuts in C-2, so select elements by role and accessible name, as C-1 does, to survive those changes. If a task can't be done without an app change, write it up in your report instead.
- Don't run the pipeline, and don't touch `src/` or `dashboard/data/`.

**Data status: `rerunning`.** Gemini's audit led Claude to one more snapping fix (f923233): a private complex mapped without its link to a public street trapped about 4,800 residents. The pipeline is rerunning; this line will say `data final (<commit>)` when it's done. C-2 doesn't depend on the data, so start it now.

### C-4 · Automated Q&A drill and crib sheet · `done` (1708573); final rerun in C-7
Script the presenter's answers to [ux_review_prompt.md §3b](../ux_review_prompt.md) Q1–Q18, in `dashboard/tests/qa_drill.mjs`.
- Run at 1920×1080 and 1280×720. Load the page once and don't reload between questions; carry-over is part of the test. Count every click, keystroke and drag as one action, and time each answer.
- For each question: the shortest path, the actions and seconds against the budget (★: 3 actions and 20 s; others: 6 and 45 s), and a screenshot at the moment of answering, saved to `docs/presentation/drill/Q<n>-<viewport>.png`.
- Write `docs/presentation/crib_sheet.md`, generated by the script and not by hand. One line per question: the path, then the sentence the presenter says, with the numbers read off the screen at that moment and the mode, time, network and group they belong to.
- Q17 and Q18 are judgment questions. Script the recovery in Q18 (a wrong click, then back to the island view in one action) and only the navigation to the definitions for Q17.
- A question the dashboard can't answer, or one over budget, isn't a script failure: record it in the crib sheet and the report. The script exits non-zero only when it breaks, for example a missing element or a browser error.
- Files: `dashboard/tests/qa_drill.mjs` (new), `docs/presentation/` (new), and your report.

### C-5 · Presentation backup kit · `done` (a1a994f); final rerun in C-7
The presentation shouldn't depend on Wi-Fi, or on this laptop.
1. **Offline proof:** load the dashboard with every request to anything other than `127.0.0.1` blocked, then run the C-1 smoke steps. List any request that was blocked (fonts, tiles, scripts).
2. **Backup stills:** `dashboard/tests/backup_stills.mjs` saves 1920×1080 screenshots of the views the talk relies on to `docs/presentation/backup/`:
   - the default headline view;
   - any bank;
   - walk at 15 minutes;
   - bus for residents 65 and over;
   - the "Where is need highest?" view;
   - the "Which branch serves where?" view;
   - the McCully removal result;
   - a pin-drop result;
   - the top-10 table.
   Name them in talk order (`01-headline.png`, …).
3. **USB instructions:** `docs/presentation/README.md` says how to run the dashboard from a copied folder on another machine (`python3 -m http.server --bind 127.0.0.1 --directory dashboard 8765`). Test it from a fresh copy outside the repo, for example in `/tmp`. Note that opening `index.html` directly doesn't work, and why.
- Files: `dashboard/tests/backup_stills.mjs` (new), `docs/presentation/` (new), and your report.

### C-6 · Performance on the presenting laptop · `done` (8d10e4b); one more measurement in C-7
Measure with Chrome DevTools throttling: 4× CPU slowdown, plus "Fast 4G" for the network, at 1093×614 @1.25. Time each of these, five runs, median:
- a cold load until the map is drawn;
- Drive → Walk → Bus;
- dragging the time slider from 10 to 30;
- opening What-if and dropping a pin;
- opening the top-10 table.

Flag anything over 1 second and name the likely cause (data size, rendering, layout). Suggest fixes, but **don't implement them**. Claude will schedule them after C-2.
- Files: `dashboard/tests/perf.mjs` (new) and your report.

---

### C-7 · Final runs on final data · `on hold`: start after C-2 is done and this board says `data final`
Regenerate everything from C-4 and C-5 against the final data and the C-2 interface, and add one measurement to C-6.
1. Rerun `qa_drill.mjs` and regenerate `docs/presentation/crib_sheet.md` and the drill screenshots. The crib sheet header should name the data-final commit from the line above.
2. Rerun `backup_stills.mjs` from a fresh copy outside the repo, and refresh the nine stills and `offline-proof.json`.
3. Rerun `perf.mjs` twice: as before, and with **no network throttling but 4× CPU**. The talk is served from 127.0.0.1, so the second run is the one that matters on the day. Report both.
4. Add a **"Presenter notes"** block to the top of the crib sheet, generated and not typed. Include:
   - **Q7:** closing McCully loses 0 residents by drive at 10 minutes, because other CPB branches are close. Read and include the walk and bus losses from the What-if result, so the presenter has a non-zero answer.
   - **Q18:** the one-click recovery is "Start over" (C-2 1c).
- Files: the C-4, C-5 and C-6 scripts and outputs, plus your report `docs/agents/reports/C-7.md`. Don't change the app.

### C-2b · Give the map its height back at 1093×614 · `todo` (do now)
After C-2, the presenter view at 1093×614 stacks the context line, the CPB key, the action buttons, the claim card and the 3-line footnote above the map. The map is left a strip about 300 px tall, with the legend below the fold ([screenshot](reports/screens/C-2-map-1093x614.png)). The map is what the room looks at, so:
- Put Start over, About this map, View as table, Copy map link and the Sources link on **one row**, with the CPB branch key inline in the context line or in the legend, not on a row of its own.
- Move the map footnote **below the map**, keeping its words. It may fall below the fold at 1093×614; at 1920×1080 it must be fully visible.
- Keep the claim card (headline, "within reach" and the unknown-routes line) directly above the map.
- Done when, at 1093×614, the map canvas starts no lower than y = 270 px and runs to the bottom of the viewport, and at 1920×1080 the whole island, the legend and the footnote are visible without scrolling. Include before and after screenshots at both sizes.
- Also update the selectors in `backup_stills.mjs` and `perf.mjs` for the new C-2 labels (your C-2 report flagged them), so C-7 can run cleanly.
- Files: `dashboard/app.mjs`, `index.html`, `styles.css`, the two scripts, and `docs/agents/reports/C-2b.md`.

### C-2 candidates from C-4: merged into C-2 above, except performance
- **Q18:** Reset map view should also clear What-if markers, or the presenter needs one obvious "Start over".
- **Q15:** tract names in the ranking. "Shipyard Branch" (tract 74.00) is not a neighborhood, and "Laie" lacks its ʻokina (Lāʻie). Names should come from neighborhood places only.
- **Q13:** "What ± means" belongs in Sources too, not only in the place card.
- **Q5 and Q6:** 4 actions against a budget of 3. Look for a shortcut, for example a visible 15-minute preset, or a single "65+ by bus" link.
- **Q9:** 10 actions against a budget of 6 to identify the branch serving Kapolei.
- **Q8:** the What-if result repeats the island-wide "16,210 with unknown routes" line, which is clutter in a site comparison.
- **Performance:** `summary.json` is 5.5 MB and `territory.geojson` 2.2 MB on first load. Defer them after C-2.

---

## Claude (lead)

- **Route validation against OSRM**: `done` (28d40c8, results in c27445e). This compares the dashboard's drive and walk times with the free public OSRM server on 300 sampled blocks. Files: `src/cpb_analysis/route_validation.py`, `tests/test_route_validation.py`, `validate-routes` in `cli.py`, `outputs/route_validation/`. Others: don't touch these files.
- G-1 reviewed; C-2 approved above. Snapping fix f923233 and Hawaiian place names 65b69fe; Sources wording 8b857f4.
- Rerunning the pipeline; then set `data final` and refresh the Sources validation sentence if the OSRM figures moved.

## Waiting on the user

- **C-3** approved by the user: "whatever makes the scans and sliders as accurate as possible regardless of the numbers."
- **iCloud duplicates** (user: leave them for now): 954 untracked `* 2.*` files in `dashboard/data/` and `outputs/`. They're safe to delete, since git already holds every real file, but that's your call. The repo lives in iCloud-synced Documents, which is what keeps creating them.
- **Pushing**: only when the user asks. Last push: Dec 6.
