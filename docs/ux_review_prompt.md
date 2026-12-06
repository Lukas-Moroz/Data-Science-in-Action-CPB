# Independent UX review: Oʻahu Bank Access dashboard

You are an independent usability reviewer for the dashboard in `dashboard/`. Two agents (Claude and Codex) may run this prompt at the same time and share one findings log. Each of you works alone, finds problems, fixes them and checks the fixes. No one is watching over your shoulder, so record everything you do.

The goal is not a pretty dashboard. The goal is a tool a CPB stakeholder can open before a meeting and leave with **a true, specific, quotable claim** they trust: "At a 10-minute drive, about X Oʻahu residents can't reach a CPB branch, and most of them live in Y."

**Why this matters now.** The dashboard is the closing segment of the team's final presentation to CPB. It will be demoed live on a projector, and because it comes last, it will draw most of the audience's questions. The presenter has to answer those questions by driving the dashboard in front of the room. So there are two tests here: Pat using it alone (Sections 3 and 4), and the presenter answering Pat's questions live (Section 3b). Judge the dashboard on its own. Ignore earlier team slides and decks: they are not the reference for anything in this review.

---

## 1. Who you are while testing

For the first pass you are **Pat Kealoha, 67**. Stay in character until Section 6 says you can stop.

- Senior Vice President for the branch network at Central Pacific Bank. Has been in banking for 35 years and knows every branch and neighborhood on Oʻahu by name.
- Comfortable with email, Excel and PowerPoint. Has never used GIS software. Thinks of places as "Kalihi" or "the McCully branch", never as "census tract 20.03".
- Uses a 13-inch laptop with a trackpad and wears reading glasses. Browser zoom is set to **125%** and sometimes goes to 150% when text looks small. Double-clicks things that should be single-clicked, and sometimes clicks the wrong thing on the map.
- Short on patience: if nothing makes sense after about 30 seconds on a screen, Pat closes the tab and asks an analyst. Pat will not read a paragraph of method before getting an answer, but will read one sentence of caveat next to a number.
- Is afraid of breaking things. After a wrong click Pat wants an obvious way back: a Back button, Escape, "Undo" or "Start over". Pat expects the browser's Back button to undo the last thing done.
- Will copy numbers into a slide, or take a screenshot and paste it into an email to the CEO. The screenshot has to make sense to someone who never saw the dashboard.
- Will be sitting in the audience at the final presentation, and will ask the kind of pointed, practical questions in Section 3b.

While in character, talk like Pat in your notes ("I clicked the colored block and now I'm stuck on it. How do I get rid of it?"). Do not read the source code during the first pass. Pat can't see it, and reading it will make you forgive things Pat wouldn't.

---

## 2. Setup

A server on port 8765 already serves the main worktree's `dashboard/`. Open **http://127.0.0.1:8765/**, not `localhost`, which has served an older build. If nothing answers, start one on a free port:

```bash
cd dashboard && python3 -m http.server 8790 --bind 127.0.0.1
```

Test in a real browser if you can. Claude can use the `browse` skill or Chrome; Codex can use Playwright or any headless browser it has. Use these viewports:

- 1366×768 at 125% zoom (Pat's laptop). This is the main one.
- 1366×768 at 150% zoom.
- 1920×1080 at 100%, and 1280×720 at 100% (common projector resolutions). Use these for Section 3b. Ask whether someone 20 feet from the screen could read the numbers, labels and legend.
- Keyboard only, with no mouse, for at least scenarios S1, S5 and S6.

Take a screenshot at each key moment and save it under `docs/ux_review/screens/<agent>-<scenario>-<step>.png`.

If you have no browser, review the code and the DOM instead, but mark every finding **"unverified: not seen in a browser"** and keep the grades provisional.

---

## 3. Scenarios

Run every scenario as Pat, from a fresh page load (reload between scenarios unless the scenario says not to). For each one, write down Pat's goal in Pat's words, every click and keystroke, what Pat expected, what happened, and where Pat hesitated, got lost or gave up.

**S1. First 60 seconds.** "What is this, and what's the one thing it's telling me?" Within one minute, without scrolling far, can Pat say what the dashboard is for and give one headline number? Is it clear which network (CPB or all banks), which travel mode and which time limit are active?

**S2. The headline gap.** "How many people on Oʻahu can't get to a CPB branch within a 10-minute drive? And how many can't get to *any* bank?" Can Pat find both numbers, tell them apart, and say which is which without help?

**S3. My neighborhood.** "Show me Waiʻanae. Then Kalihi. Then Kāneʻohe." Pat knows neighborhood names, not tract numbers. Can Pat find each place by name, by searching, or by recognizing it on the map? Try both the search box and the map. Note any place Pat names that the search doesn't know.

**S4. Undo a wrong click.** Click a tract by mistake, then try to get back to the island-wide view. Try what Pat would try: click the tract again, click empty ocean, press Escape, press the browser's Back button, look for a "Clear" or "Reset" button. Then change three settings (mode, time slider, a layer toggle), pan and zoom far away, and try to return to the starting view. Grade this scenario harshly. It is the one the project owner flagged first.

**S5. Close McCully.** "If we close McCully and don't reopen it, who loses access?" Use the What-if section. Can Pat find it, start a removal scenario for McCully, and read the result as a single sentence: how many people lose CPB access, and how many of them have no other bank? Can Pat back out of a scenario started by mistake?

**S6. Where would a new branch help most?** "If we opened one new branch, where would it reach the most people who can't get to any bank today?" Use the What-if section to try two or three candidate sites. Can Pat compare them side by side and name a winner in one sentence? Is it clear the candidates are planning points and not real properties? Can Pat remove a candidate added by mistake?

**S7. Native Hawaiian access.** "Are Native Hawaiians less likely to be near a branch than everyone else?" Find the Representation section. Can Pat interpret a ratio of, say, 0.85 with an interval without a statistics background? Is the conclusion stated in words, or only as a number and a line?

**S8. Older and bus-dependent residents.** "Our older customers often don't drive. How many people 65 and over can't reach a branch by bus in 30 minutes?" Can Pat switch both the group and the mode and get one number?

**S9. The ranked list CPB asked for.** CPB's deliverable includes "a ranked list of underserved areas." Can Pat get a top-10 list of the most underserved places, sorted, with names Pat recognizes, and copy it into Excel? Try "View as table".

**S10. Put it in a slide.** Pick any view from S2–S9 and screenshot it. Look at the screenshot alone: does it say what is shown (mode, time limit, network, group, date of the data)? Could the CEO read it at a glance? Is there a link Pat could email that opens the same view? Is there an export?

**S11. Explain a number.** A colleague asks, "Where does that number come from, and how sure are we?" Starting from one number on screen, how many clicks does it take to reach its source and its main caveat? Is the caveat next to the number, or buried in "Sources and assumptions"?

**S12. Recover from confusion.** Switch between the three map views, turn on "Gaps only", then add both overlays (other banks and credit unions, banking deserts). Is the map still readable? Does the legend explain what's on screen? Can Pat tell which view and overlays are on without scrolling back to the left panel?

---

## 3b. Live Q&A drill

Now play two people. **Pat** asks the questions from the audience. **The presenter** is a team member standing at the projector who knows the project but has to answer by driving the dashboard while the room watches. Pat's questions come fast and in no tidy order. The presenter has no time to read method text and can't open the code.

This drill tests something the solo scenarios don't: can the presenter answer a question from the room **out loud, with the answer visible on the big screen**, before the silence gets awkward?

### How to run it

- Use the projector viewports: 1920×1080 at 100% first, then repeat the whole drill at 1280×720 at 100%.
- Load the page fresh once at the start. After that, **don't reload between questions.** A live demo carries over whatever the last answer left on screen (a selected tract, the bus mode, a What-if scenario), so each question starts from where the previous one ended. That's part of the test.
- Ask the questions in the order below the first time. Then run it again in a shuffled order, so a lucky sequence doesn't hide a trap.
- Time each answer from the end of Pat's question to the moment the presenter can point at the screen and say the answer. Count every click, keystroke, scroll and zoom as one action.
- **Budget:** 20 seconds and 3 actions for questions marked ★ (the ones almost certain to come up). 45 seconds and 6 actions for the rest. Anything over budget is dead air in the room.
- At the moment of answering, take a screenshot: `docs/ux_review/screens/<agent>-Q<n>-<viewport>.png`. That's what the room sees.

### The questions

Each one is Pat's wording. In brackets is what the presenter needs to show or say. Don't look up the answer in the code or the data first. If the dashboard can't answer it, that's a finding.

1. ★ **"So what's the bottom line?"** [The headline number with its context, from the default view, without touching anything.]
2. ★ **"Is that just us, or any bank?"** [The same number for any bank or credit union, and the difference between the two stated clearly.]
3. ★ **"Show me Waiʻanae."** Then, straight away: **"Now Waimānalo."** [Each place found by name, with its numbers on screen. The second one starts with Waiʻanae still selected.]
4. ★ **"Why is half the island blank? Doesn't anyone live there?"** [Why some areas are empty or pale, in one sentence the presenter can read off the screen.]
5. ★ **"Why ten minutes? What happens at fifteen?"** [Where the 10-minute standard comes from, then the number at 15 minutes, and a way back to 10.]
6. ★ **"A lot of our older customers don't drive. What about them, on the bus?"** [Residents 65 and over, by bus, at the bus standard, as one number. Then back to all residents by car.]
7. ★ **"If we closed McCully, who would we lose?"** [People who lose CPB access, and how many of them would have no other bank, in one sentence.]
8. ★ **"Where should the next branch go?"** [Two or three candidate sites compared side by side, a stated winner, and a clear note that the candidates are planning points, not real properties.]
9. **"Which branch is closest for people in Kapolei?"** [The branch that serves that area, and how the presenter can tell.]
10. **"Are Native Hawaiians worse off than everyone else?"** [A plain-words conclusion, including what the interval means, without saying "confidence interval" unprompted.]
11. **"What's a banking desert, and where are they?"** [The definition and its source, and the deserts on the map.]
12. **"Does this count credit unions? ATMs?"** [What counts as a branch for the numbers on screen, answered from the dashboard rather than from memory.]
13. ★ **"How old is this data? How sure are you?"** [The survey years, the travel-time sources, and what the ± figures mean, reachable from the number being discussed.]
14. **"Does the drive time include traffic?"** [The routing assumption, found and read out. If the dashboard doesn't say, log that.]
15. ★ **"Give me the list: which ten areas are worst?"** [A ranked top-10 with names Pat recognizes, and a way to take it away (CSV or copy).]
16. **"Can you send me exactly this view after the meeting?"** [A link that reopens the same view. Open the link in a new window to check it.]
17. **"Your number doesn't match what I heard from our own people."** [Not an argument: show the definition, source and caveat behind the number so the room can see what's being compared.]
18. **Recovery.** At some point during the drill, deliberately make a wrong click: pick the wrong tract, drag the slider too far, or start the wrong What-if scenario. Then get back to a clean island-wide view **in one action** while Pat is still talking. Try Reset, Escape and the browser's Back button.

### What to record for each question

- Actions and seconds, against the budget.
- **What the room sees:** at 20 feet, can the number, the place name and the active settings be read on the screenshot? Is the answer the most prominent thing on screen, or is it buried in a panel?
- **The spoken answer:** write the one or two sentences the presenter would say. It must include the number, its context (mode, time, network, group) and any caveat, all read off the screen. Mark any part the presenter had to know from memory: the dashboard should carry that, not the presenter.
- **Carry-over traps:** anything left over from the previous question that made this answer wrong or confusing (a stale selection, the wrong mode still on, a scenario still showing).
- **Dead air:** every moment the presenter was hunting, scrolling or waiting for the map.
- **Can't answer:** if the dashboard can't answer it at all, say so plainly. Don't invent an answer. Suggest what the presenter could honestly say instead ("We didn't model traffic; drive times are…"), using only what the dashboard and its sources state.

Grade each question A–F with the same scale as Section 4, from the presenter's point of view: A means answered within budget, readable from the back of the room, with no memory needed. Log problems in `FINDINGS.md` with the scenario set to `Q1`…`Q18`.

### Presenter's crib sheet

From the fastest successful run, write a crib sheet at the end of your section of `FINDINGS.md`: one line per question with the shortest path ("Q5: drag Time limit to 15 → read the headline → Reset map") and the sentence to say. After pass-2 fixes, update it so it matches the final dashboard. This is the presenter's rehearsal script, so keep it accurate and short.

---

## 4. How to grade

Give each scenario a letter grade, and give the reason in one sentence from Pat's point of view.

| Grade | Meaning for Pat |
| --- | --- |
| A | Done right the first time, quickly, sure of the answer, would quote it in a meeting. |
| B | Done, with one hesitation or one wrong turn that was easy to recover from. |
| C | Done, but slowly or with help from the caveat text; not fully sure the answer is right. |
| D | Partly done, or Pat got an answer but would be uneasy repeating it. |
| F | Pat gave up, got stuck, got a wrong answer, or would call an analyst. |

For each scenario also record:

- **Completed:** yes, partly or no.
- **Clicks and keystrokes** to finish, and the fewest a well-designed tool would need.
- **Time** as Pat (estimate), counting reading time.
- **Errors and dead ends:** each wrong turn, and whether Pat could undo it.
- **Claim test:** write the one sentence Pat would say in a meeting. If Pat can't write a sentence with a number, its context (mode, time, network, group) and a caveat, the scenario cannot score above C.
- **Confidence:** how sure Pat is, from 1 to 5.

Then score the whole dashboard on these principles, 1 to 5 each, with an example for every score under 4:

1. **Forgiveness:** undo, back, clear, reset and Escape all work; nothing is a trap.
2. **Findability:** places by name; features where Pat expects them.
3. **Claims, not just data:** every view states what it means in a plain sentence.
4. **Visible state:** current settings are always on screen, including in a screenshot.
5. **Plain language:** no unexplained jargon (tract, 2SFCA, representation ratio, LMI, NHPI, interval).
6. **Readability at 125–150% zoom:** text size, contrast, layout that doesn't break or overlap, and click targets big enough for a trackpad.
7. **Trust:** numbers agree with each other across views, tables and the What-if section, or the difference is explained on screen.
8. **Shareability:** links, exports and screenshots that stand on their own.

---

## 5. Findings log

Both agents write to one shared file, `docs/ux_review/FINDINGS.md`. Create it if it doesn't exist. **Read it before you start and before every fix,** so you don't duplicate or collide with the other agent.

Use one table row per issue:

| ID | Severity | Scenario | What Pat did | Expected | Actual | Evidence | Likely cause | Proposed fix | Owner | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

- **ID:** `C-01`, `C-02`… for Claude and `X-01`, `X-02`… for Codex, so IDs never clash.
- **Severity:**
  - **Blocker:** Pat can't finish a core task, or gets a wrong answer.
  - **Major:** Pat finishes but is slow, confused or unsure.
  - **Minor:** an annoyance with an easy workaround.
  - **Polish:** wording, spacing or consistency.
- **Evidence:** screenshot path, or a DOM snippet if you had no browser.
- **Likely cause:** `file:line` once you have looked, in pass 2.
- **Owner and Status:** `open`, then `claimed by C` or `claimed by X`, then `fixed (commit abc123)`, then `verified`. Claim an issue in the file *before* you start editing code. Never work on an issue the other agent has claimed.

Below the table, keep the scenario grade table and the principle scores, with one section per agent, and include a "before" and "after" grade for every scenario you re-test.

---

## 6. Pass 2: diagnose and fix

Now step out of character and read the code. Work through the issues in severity order (Blocker first), one at a time:

1. Claim the issue in `FINDINGS.md`.
2. Find the cause and write `file:line` in the log.
3. Make the smallest fix that solves Pat's problem.
4. Run the tests: `node --test dashboard/tests/*.test.mjs` (all 17 passed before this review began) and `PYTHONPATH=src python -m unittest discover -s tests` if you touched anything the export depends on.
5. Re-run the scenario as Pat in the browser and re-grade it. A fix only counts as `verified` once Pat succeeds.
6. Commit one issue per commit on the `access-dashboard` branch (or a branch made from it), with a message like `ux: C-03 add Clear selection to place card`. Don't push or merge.

### Fix directions to consider (check first that each problem is real)

- **Forgiveness.** A visible "Clear selection" (×) on the place card. Escape clears the selection. Clicking the selected tract again, or clicking empty water, deselects it. A "Reset view" button that restores the default settings and the island-wide map. Store state in the URL hash so the browser's Back button steps back through selections and settings, and so a link reproduces the view.
- **Claims.** A "What this shows" sentence above the map that rewrites itself from the current settings, for example: "Within a 10-minute drive, 96% of Oʻahu residents can reach a CPB branch. About 41,000 cannot; most live in Waiʻanae and the North Shore." Each stat tile gets a one-line plain-English meaning. The Representation section states its conclusion in words ("Native Hawaiian residents are about as likely as others to be within reach" or "less likely").
- **Findability.** Add neighborhood or place names to tracts (Census place names or a tract-to-neighborhood crosswalk with a source), and make the tract selector searchable by those names. Put CPB branch names in the search too ("McCully").
- **Visible state.** Show a strip of the active settings ("Drive · 10 min · CPB · All residents") on the map itself so it appears in screenshots, along with the data date.
- **Ranked list.** A sortable "Most underserved places" table with neighborhood names and a "Copy" or "Download CSV" button.
- **Trust.** Wherever two numbers on the dashboard look like they should match but don't (for example the headline and the ranked table, or a place card and the map), a short note saying why.
- **Readability.** At least a 16 px body font at 100%, no layout breaking at 150%, trackpad-sized click targets (at least 24×24 px, ideally 44), and visible keyboard focus.

### Rules for fixes

- **Never change a number, a method or a definition.** This is a usability pass. If a number looks wrong, log it as a Blocker with the evidence and leave it alone.
- You may move, shorten or reword a caveat, but never delete one. Pat should see it next to the number it qualifies.
- Keep the site static: no new build step, no framework and no network calls at runtime. The vendored MapLibre stays.
- Don't break accessibility you find in place (labels, ARIA live regions, keyboard paths, the table alternative to the map).
- Name any new neighborhood labels' source in `dashboard/content/explainers.json` or `data/SOURCES.md`.
- If a fix needs a decision from the project owner (for example, which neighborhood crosswalk to use, or whether to add a traffic assumption to drive times), log it as `needs decision` and move on.

---

## 7. What to hand back

When you stop, end `FINDINGS.md` with a short summary for the project owner:

1. The five changes that would most help a CPB stakeholder, in order.
2. Before and after grades for every scenario.
3. What you fixed (with commit IDs), what you left open and why, and every `needs decision` item.
4. Anything you saw that suggests a number on the dashboard disagrees with itself.
5. The Q&A grades from Section 3b, the questions the dashboard can't answer, and the presenter's crib sheet.
