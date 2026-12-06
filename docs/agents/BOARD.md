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

### G-3 · Figure legibility · `todo` (start after Claude posts the route-validation figure)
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

### C-3 · Snap blocks to the connected road network · `doing (Claude)`: the user approved it. Claude is implementing it; Codex, don't touch it
Root cause of the Pearl City fault: `snap_points` attaches each block to its nearest road node even when that node sits on a fragment cut off from the island network. Cross-mode checks (70f7665) now mark those blocks "unknown" instead of wrongly "beyond reach", but about 27,000 residents remain unknown. The fix is to snap only to nodes in each mode graph's largest connected component (strongly connected for drive, weakly for walk), keeping `max_snap_km`. Claude re-runs the pipeline and signs off on the numbers. Don't start until this says `todo`.

---

## Claude (lead)

- **Route validation against OSRM**: in progress. This compares the dashboard's drive and walk times with the free public OSRM server on 300 sampled blocks. Files: `src/cpb_analysis/route_validation.py`, `tests/test_route_validation.py`, `validate-routes` in `cli.py`, `outputs/route_validation/`. Others: don't touch these files.
- Review G-1, approve the ledger rows for C-2, and review C-1.

## Waiting on the user

- **C-3** approved by the user: "whatever makes the scans and sliders as accurate as possible regardless of the numbers."
- **iCloud duplicates** (user: leave them for now): 954 untracked `* 2.*` files in `dashboard/data/` and `outputs/`. They're safe to delete, since git already holds every real file, but that's your call. The repo lives in iCloud-synced Documents, which is what keeps creating them.
- **Pushing**: the six commits from 6173a3f to 64a53f5, and anything later, exist only locally.
