# Task board

Status: `todo` → `doing (<agent>)` → `review` → `done`. Only Claude sets `done`.
Rules: [AGENTS.md](../../AGENTS.md). Gemini: [GEMINI.md](../../GEMINI.md). Reports go in `docs/agents/reports/<id>.md`.

Now: the dashboard is going public at **https://lukas-moroz.github.io/Data-Science-in-Action-CPB/** so CPB staff can use it on their own, from an emailed link or a QR code, with no presenter there.
- **Codex, in order:** finish C-8 (in progress) → C-10 (G-4 polish) → C-11 (G-5 cold-visitor fixes) → C-7 (final runs, last because it captures the finished UI). C-2b and C-9 are done.
- **Gemini:** G-6, after C-11 is pushed. G-4 and G-5 are done.
- The public site redeploys on every push to `access-dashboard`, about 2 minutes later. Only the user decides when to push, so test locally on 127.0.0.1 and treat the public URL as "whatever was last pushed".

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

### G-4 · Check C-2 and the final data · `done` (2246e62 on `dashboard_design_audit`; follow-ups in C-10)
Rebase first (`git rebase access-dashboard`), and use the main server at `127.0.0.1:8765`.
1. Re-run R1, R3 and R5 from [roleplay.md](roleplay.md) at their viewports. For each G-1 finding that C-2 addressed (G1-03 to G1-10), say fixed, partly fixed or not fixed, with a screenshot.
2. Pearl City recheck on **drive, 10 min, CPB**: tract 80.08, just west of Pearl Highlands Branch, should now be blue. Then sweep the whole island at 1920×1080 for any orange or brown block sitting right next to a CPB branch diamond, and list each with the tract and the place name.
3. Readability from 20 feet at Projector 1920×1080: the headline, the legend, the What-if result and the top-10 table. Flag any text below 14 px.
- Report: `docs/agents/reports/G-4.md`, same table format.

### G-5 · Cold visitor on the public link · `done` (847ea88 on `dashboard_design_audit`; fixes approved in C-11)
CPB staff will open the link with no presenter and no explanation. Play two people, using the local build that has C-9 (`127.0.0.1:8765`, in a fresh private window so the first-visit guide appears), and the public URL if it has been pushed:
- **R7 · Branch manager on a phone (390×844), from a QR code on a slide.** Goal: "Is my branch's neighborhood covered, and who isn't?" Time to a first useful answer, and every point where they'd give up: a blank screen while loading, unreadable text, a control they can't find.
- **R8 · SVP at a desk (1366×768 @125%), from a link in an email.** Goal: "Could we use this to decide on a branch?" They try the first-visit guide's suggestions in order. Does each one work as described? Do they understand what blue, orange, brown and lavender mean without the presenter? Do they understand that it's a student project from public data?
- For both: list every word or label they wouldn't understand (jargon such as "Huff", "decay", "MOE", "network") and suggest plain replacements. Don't edit anything.
- Report: `docs/agents/reports/G-5.md`, with timed paths, screenshots and a Top 3 for Codex.

### G-6 · Final cold run on the public link · `todo` (after C-11 is pushed and the site has redeployed)
Repeat R7 (phone) and R8 (desk) from G-5 on **https://lukas-moroz.github.io/Data-Science-in-Action-CPB/**, in fresh private windows. For each G5 finding, say fixed, partly fixed or not fixed, with a screenshot. Then time R7's goal again: how long from opening the link to "how many people in my branch's neighborhood are beyond reach"? Target: under 30 seconds. Report: `docs/agents/reports/G-6.md`.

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

**Data status: `data final (b1139cb)`.** Drive 10 min to CPB: 172,707 beyond reach, 81.9% within reach, 8,930 with unknown routes. Read every number from the screen or `dashboard/data/`; never hard-code one.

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

### C-7 · Final runs on final data · `todo`: start after C-8, so it captures the finished UI
Regenerate everything from C-4 and C-5 against the final data and the C-2 interface, and add one measurement to C-6.
1. Rerun `qa_drill.mjs` and regenerate `docs/presentation/crib_sheet.md` and the drill screenshots. The crib sheet header should name the data-final commit from the line above.
2. Rerun `backup_stills.mjs` from a fresh copy outside the repo, and refresh the nine stills and `offline-proof.json`.
3. Rerun `perf.mjs` three times: as before, with **no network throttling but 4× CPU**, and against the public URL. The talk is served from 127.0.0.1, so the second run is the one that matters on the day. Report both.
4. Add a **"Presenter notes"** block to the top of the crib sheet, generated and not typed. Include:
   - **Q7:** closing McCully loses 0 residents by drive at 10 minutes, because other CPB branches are close. Read and include the walk and bus losses from the What-if result, so the presenter has a non-zero answer.
   - **Q18:** the one-click recovery is "Start over" (C-2 1c).
- Files: the C-4, C-5 and C-6 scripts and outputs, plus your report `docs/agents/reports/C-7.md`. Don't change the app.

### C-2b · Give the map its height back at 1093×614 · `done` (56cbc64)
After C-2, the presenter view at 1093×614 stacks the context line, the CPB key, the action buttons, the claim card and the 3-line footnote above the map. The map is left a strip about 300 px tall, with the legend below the fold ([screenshot](reports/screens/C-2-map-1093x614.png)). The map is what the room looks at, so:
- Put Start over, About this map, View as table, Copy map link and the Sources link on **one row**, with the CPB branch key inline in the context line or in the legend, not on a row of its own.
- Move the map footnote **below the map**, keeping its words. It may fall below the fold at 1093×614; at 1920×1080 it must be fully visible.
- Keep the claim card (headline, "within reach" and the unknown-routes line) directly above the map.
- Done when, at 1093×614, the map canvas starts no lower than y = 270 px and runs to the bottom of the viewport, and at 1920×1080 the whole island, the legend and the footnote are visible without scrolling. Include before and after screenshots at both sizes.
- Also update the selectors in `backup_stills.mjs` and `perf.mjs` for the new C-2 labels (your C-2 report flagged them), so C-7 can run cleanly.
- Files: `dashboard/app.mjs`, `index.html`, `styles.css`, the two scripts, and `docs/agents/reports/C-2b.md`.

### C-9 · First-visit guide and student-project note · `done` (94eb25a); the 1093×614 fit goes to C-10
CPB staff will open the public link alone. Give them a 20-second start.
1. **Header note.** Change the header subtitle to: `UH Data in Action student project · for Central Pacific Bank`. At the end of the Sources panel, add: `Built by University of Hawaiʻi students from public data. Not an official Central Pacific Bank tool. Figures are estimates.`
2. **First-visit guide.** A small dismissible panel over the map on the first visit (remember the dismissal in `localStorage`; no network). Reopen it from a "How to use" button next to About this map. Don't show it when the URL already carries shared settings (a copied map link), so the presenter's links open straight to the view. It must not cover the headline number. Text, exactly:
   - Title: `Try these`
   - `See who is beyond reach: the number above the map counts residents beyond a 10-minute drive to a CPB branch. Turn on Gaps only to see where they live.`
   - `Find a neighborhood: type a place or a branch in Find a place or branch.`
   - `Change the trip: pick Walk or Bus, or move the time limit.`
   - `See who is left out: open Who is within reach to compare groups such as seniors, low- and moderate-income residents and Native Hawaiians.`
   - `Test a branch: in What-if, choose Test a new site and drop a pin, or Test closing a branch.`
   - Button: `Got it`
   If a control's name above doesn't match the page exactly, use the page's name and say so in your report; don't rename the control.
3. **Phone.** At 390×844 the guide fits the screen without scrolling inside it, and Got it is reachable with a thumb.
- Update `smoke.mjs` and `qa_drill.mjs` to dismiss the guide (or open the page with a shared-settings URL) so they keep passing. Add a smoke step: a fresh context shows the guide; after Got it and a reload it stays hidden.
- Files: `dashboard/app.mjs`, `index.html`, `styles.css`, the two scripts, and `docs/agents/reports/C-9.md` with screenshots at 390×844, 1093×614 and 1920×1080.

### C-8 · Speed on the public link · `doing (Codex)`: paused when Codex hit its usage limit. Uncommitted edits to `app.mjs`, `index.html`, `model.mjs` and `perf.mjs` are in the main worktree. Codex: pick up from them. Everyone else: leave them alone; the local server is showing them, so screenshots taken now include half-finished C-8 changes. Baseline so far: map drawn in a median 14.0 s on the plain local server and 4.8 s with gzip.
C-6 measured a 13.5 s cold load at 4× CPU on Fast 4G, against the local Python server, which doesn't compress files. GitHub Pages compresses JSON, so measure the real thing first.
1. Run `perf.mjs` against the public URL (once it has been pushed) and against 127.0.0.1: cold load to map drawn, Fast 4G and 4× CPU, five runs, median. Record the bytes transferred and how many of them were compressed.
2. If the public cold load is over **5 s**, cut it. Start with C-6's list: load only what the default map needs first; fetch territory, other modes' curves and the What-if inventory after the map is drawn or when first needed; render the top-10 rows before the full table. A phone visitor should see the map and the headline before anything else loads.
3. **Data packaging is Claude's.** If splitting `summary.json` or another data file would help, write the proposal (which keys go where, expected sizes) in your report, and Claude will change the export. Don't edit `src/` or `dashboard/data/`.
4. Re-measure after each change, both locally and on the public URL. Every number on screen must stay identical: the dashboard tests, `smoke.mjs` and `qa_drill.mjs` must pass unchanged.
- Files: `dashboard/*.mjs`, `index.html`, `perf.mjs`, and `docs/agents/reports/C-8.md`.

### C-10 · Polish from G-4 · `todo` (after C-8, before C-7)
From Gemini's G-4 report (`git show dashboard_design_audit:docs/agents/reports/G-4.md`) and anything G-5 adds that Claude approves here.
1. **1093×614 top bar (G4-02).** C-9's How to use button wrapped the bar onto two rows. Get all six actions and the CPB key back on one row; shorten "Sources and assumptions" to "Sources" in the bar if needed (the panel keeps its full title). The first-visit guide's Got it button must be fully visible at 1093×614 (it ends at y=637 now).
2. **Legend (G4-02).** Add `◆ CPB branch` under ON THE MAP in the legend, next to the ATM entry.
3. **Branch areas (G4-01).** Kapolei Branch's area really does run up the Waiʻanae coast, since that coast has no CPB branch, so an interior point lands near Mākaha. Anchor each branch's label and its "Find a branch's area" popup **at the branch itself** instead. Opening a place card closes the branch popup, so two are never open together.
4. **What-if (G4-04).** A visible cue when a card runs past the right edge (a fade and "Scroll for more →"). Drop the per-card "Unknown routes" column, since the shared note above the cards already gives it; keep it in the expanded breakdowns. Sort branch names ignoring the ʻokina, so ʻEwa sorts under E. The groups toggle reads "Show all groups" / "Show top 8".
5. **Small text and selects (G4-03, G4-05).** Search-result details and hints go from 12 to 14 px, and the map scale bar from 10 to 12 px. Remove the duplicate dropdown arrow on selects (`appearance: none` on the ones with a custom chevron).
- Files: `dashboard/app.mjs`, `whatif-panel.mjs`, `index.html`, `styles.css`, the drill and smoke scripts if labels change, and `docs/agents/reports/C-10.md` with screenshots at 1093×614 and 1920×1080.

### C-11 · Cold-visitor fixes from G-5 · `todo` (after C-10)
From Gemini's G-5 report (`git show dashboard_design_audit:docs/agents/reports/G-5.md`). A branch manager on a phone took 62–85 s to learn how many people in their neighborhood are beyond reach. Target: under 30 s.
1. **Place card answers "is my neighborhood covered?" (G5-02).** At the top of the place card, for the current mode, time, network and group: `Within reach`, `Beyond reach` and `Route unknown`, each a count of residents in this tract, with ± where the table has it. Take the values from the same source as the tract table, so the card and the table row always agree; add a unit test for that. When the search result was a branch, show its name on the card ("Kalihi Branch is in this tract").
2. **Search order (G5-04).** When two results match equally well, CPB branches come before other banks and credit unions, so "Kāneʻohe" lists Kāneʻohe Branch above competitors.
3. **Phone layout (G5-01, G5-04).** On a phone, selecting a place keeps the map in view with the card below it, rather than scrolling the map off the top. "Map filters" shows every control (no clipped People select); scroll the drawer itself if needed. "View as table" scrolls sideways inside its own box instead of widening the page. Drop the duplicate "Sources and assumptions" button from the action row on phones, since the top nav has Sources. On a phone the guide shows the top of the map above it, or sits below the map; Got it stays thumb-reachable.
4. **Tract table filter (G5-04).** A text box above the tract table filters rows by tract number or place name.
5. **Color key in view (G5-03).** A compact one-line key overlaid at the map's bottom-left, with the four reach colors and short labels, visible at 1093×614 and on a phone without scrolling. The full legend stays below the map. In the full legend, the Route unknown entry adds: `starting point not linked to the road network`.
6. **Wording.** Exactly these; nothing else:
   - Guide, bullet 1: `...Turn on Gaps only (on a phone, under Map filters) to see where they live.`
   - Guide, bullet 3: `Change the trip: pick Walk or Bus, or move the time limit (on a phone, under Map filters).`
   - Guide, bullet 4: `See who is left out: open Who is within reach to compare groups such as residents 65 and older, residents of low- or moderate-income tracts and Native Hawaiians.`
   - Hexagon note in the legend (`app.mjs`): `about 1 km across` becomes `about 0.6 mile across`. Claude will change the same phrase in `content/explainers.json`.
   - What-if status `Low-reliability estimate` becomes `Small sample, use with caution`.
   - The place card shows each percentage with the same rounding everywhere: G-5 saw 19.4% ± 5.4% under Need and 19% ± 5.3% under Population groups for the same tract. Use one formatter. If the two really are different estimates, say so in the report instead.
- **Not approved, leave as is:** renaming Gaps only, Route unknown, ±, Census tract or the Sources citations; the "deposit team" note (the audience is CPB, and the user has confirmed it).
- Files: `dashboard/app.mjs`, `whatif-panel.mjs`, `map.mjs`, `index.html`, `styles.css`, tests, the drill and smoke scripts if labels change, and `docs/agents/reports/C-11.md` with screenshots at 390×844 and 1093×614.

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
- Data final at b1139cb; Sources validation sentence updated to 95%.

## Waiting on the user

- **C-3** approved by the user: "whatever makes the scans and sliders as accurate as possible regardless of the numbers."
- **iCloud duplicates** (user: leave them for now): 954 untracked `* 2.*` files in `dashboard/data/` and `outputs/`. They're safe to delete, since git already holds every real file, but that's your call. The repo lives in iCloud-synced Documents, which is what keeps creating them.
- **Pushing**: only when the user asks. Last push: Dec 6.
