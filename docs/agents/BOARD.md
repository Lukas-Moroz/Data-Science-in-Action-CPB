# Task board

Status: `todo` → `doing (<agent>)` → `review` → `done`. Only Claude sets `done`.
Rules: [AGENTS.md](../../AGENTS.md). Gemini: [GEMINI.md](../../GEMINI.md). Reports go in `docs/agents/reports/<id>.md`.

Order: G-1 first, since its clutter ledger decides what C-2 builds. C-1 and G-2 can run alongside it.

---

## Gemini (visual review)

### G-1 · Roleplay walkthroughs and clutter ledger · `todo`
Play the six roles in [roleplay.md](roleplay.md) on the current build and produce the clutter ledger and the "Simplest version" section.
- Viewports: R1 and R5 at Presenter (1366×768 @125%), R6 at Projector 1920×1080, R3 at Desktop, R4 at Phone (390×844).
- While you're in Pearl City, Waipahu and ʻAiea, check the **drive, 10 min, CPB** map. Since commit 70f7665, blocks right next to a branch should never be orange or brown, and the new light-purple "Route unknown" blocks should look intentional, not broken. Report any that look wrong, with a screenshot and the place name.
- Done when the ledger covers every visible element on the Map, Who is within reach, What-if and Sources screens, and every role has a timed path.

### G-2 · Q&A drill, timed · `todo`
Run [ux_review_prompt.md §3b](../ux_review_prompt.md) as the presenter at Projector 1920×1080. For each question, record the time, the actions taken, whether the answer is visible to the room, and whether text is readable from 20 feet away.
- Done when every question has a time and a pass or fail against its budget, and failures have a screenshot.

### G-3 · Figure legibility · `todo` (the route-validation figure is ready)
Review `outputs/huff/*.png` and `outputs/route_validation/drive_walk_vs_osrm.png` as slides on a projector. Is the takeaway readable in 5 seconds? Is any text too small? Does any color pair fail for color-blind viewers?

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

### C-2 · Apply the approved cuts · `blocked` on G-1 and Claude's review
Claude will list the approved ledger rows here. Implement them as one commit per screen.

### C-3 · Snap blocks to the connected road network · `done` (c27445e). Claude implemented it, and private roads are now exit-only too
Root cause of the Pearl City fault: `snap_points` attaches each block to its nearest road node even when that node sits on a fragment cut off from the island network. Cross-mode checks (70f7665) now mark those blocks "unknown" instead of wrongly "beyond reach", but about 27,000 residents remain unknown. The fix is to snap only to nodes in each mode graph's largest connected component (strongly connected for drive, weakly for walk), keeping `max_snap_km`. Claude re-runs the pipeline and signs off on the numbers. Don't start until this says `todo`.

---

### Ground rules for C-4 to C-6
- **The data is changing.** Claude is rerunning the pipeline with the road-network fix, so the numbers in `dashboard/data/` will change. Build and debug against whatever is there now, then do a final run when the line below says `data final`. Read every number from the screen or from `dashboard/data/`; never hard-code one.
- **Don't change the app** (`dashboard/*.mjs`, `index.html`, `styles.css`, `content/`). Gemini's G-1 audit will lead to UI cuts in C-2, so select elements by role and accessible name, as C-1 does, to survive those changes. If a task can't be done without an app change, write it up in your report instead.
- Don't run the pipeline, and don't touch `src/` or `dashboard/data/`.

**Data status: `data final`** as of c27445e. Do the final runs of C-4 and C-5 against this data.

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

### C-7 · Final runs on final data · `todo` (do now)
The data is final as of c27445e: the road-network fix changed the headline numbers. Regenerate everything from C-4 and C-5, and add one measurement to C-6.
1. Rerun `qa_drill.mjs` and regenerate `docs/presentation/crib_sheet.md` and the drill screenshots. The crib sheet header should say `data final (c27445e)`.
2. Rerun `backup_stills.mjs` from a fresh copy outside the repo, and refresh the nine stills and `offline-proof.json`.
3. Rerun `perf.mjs` twice: as before, and with **no network throttling but 4× CPU**. The talk is served from 127.0.0.1, so the second run is the one that matters on the day. Report both.
4. Add a **"Presenter notes"** block to the top of the crib sheet, generated and not typed. Include:
   - **Q7:** closing McCully loses 0 residents by drive at 10 minutes, because other CPB branches are close. Read and include the walk and bus losses from the What-if result, so the presenter has a non-zero answer.
   - **Q18:** "Reset map view" leaves What-if markers on the map. Until C-2 fixes it, state the extra step.
- Files: the C-4, C-5 and C-6 scripts and outputs, plus your report `docs/agents/reports/C-7.md`. Don't change the app.

### C-2 candidates from C-4 (Claude will merge these with Gemini's G-1 ledger)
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
- Review G-1, approve the ledger rows for C-2, and review C-1.

## Waiting on the user

- **C-3** approved by the user: "whatever makes the scans and sliders as accurate as possible regardless of the numbers."
- **iCloud duplicates** (user: leave them for now): 954 untracked `* 2.*` files in `dashboard/data/` and `outputs/`. They're safe to delete, since git already holds every real file, but that's your call. The repo lives in iCloud-synced Documents, which is what keeps creating them.
- **Pushing**: the six commits from 6173a3f to 64a53f5, and anything later, exist only locally.
