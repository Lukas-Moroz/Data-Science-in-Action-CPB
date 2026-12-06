# Roleplay walkthroughs: find what to cut

The aim is a simpler dashboard. Play each person below, do what they would really do, and record everything you touch, read, skip or trip over. Whatever no one touches or reads is a candidate to cut or tuck away.

Stay in character: talk in their voice ("I just want the number for Waiʻanae") and don't read the source code. Start every role from a fresh page load at http://127.0.0.1:8765/.

## The people

| Role | Who | What they come to do | Gives up when |
|---|---|---|---|
| **R1 Pat** | CPB SVP, branch network, 67. 125% zoom, reading glasses, never used GIS. Full profile: [ux_review_prompt.md §1](../ux_review_prompt.md) | "How many people can't reach us, and where?" Then: "What if we close McCully?" | nothing makes sense within 30 seconds |
| **R2 The CEO, by screenshot** | Never opens the site. Sees one screenshot Pat pasted into an email. | Understand the screenshot in 10 seconds | anything needs explaining |
| **R3 Community-reinvestment officer** | Knows CRA exams and banking deserts. Comfortable with data. | "Which low-income or Native Hawaiian areas are underserved? Give me a list I can cite." | the list can't be exported or cited |
| **R4 Skeptical analyst in the Q&A** | Data person in the audience. | "How do you know the drive times are right? What's 'route unknown'? What would change your answer?" | the method or caveat takes more than 2 clicks to reach |
| **R5 Branch planner** | Picks sites for new branches. | Drop a pin where a new branch might go; compare two or three spots; check who loses out if one branch closes | the result can't be compared side by side |
| **R6 Course judge** | Grades the project in 3 minutes. | "What's the story? Is it credible? Is it finished?" | it looks cluttered or unfinished |

R2 doesn't use the site. Give R2 the screenshots R1 and R5 took and grade each one alone.

## What to record per role

1. **Goal**, in their words.
2. **Path:** every click, keystroke and scroll, with what they expected and what happened.
3. **Time** to the answer, and whether they got it right. Check the answer against the number on screen; don't judge whether the number itself is right.
4. **Words read vs skipped:** which text they actually read and which they scrolled past.
5. **Stumbles:** wrong clicks, dead ends, moments of "what is this?"

## The clutter ledger (the main deliverable)

Before the walkthroughs, inventory every visible element on each screen: controls, labels, legend rows, help text, buttons, panels, map layers and table columns. After all six roles, fill this in:

| Element | Screen | Used or read by | Confused anyone? | Verdict |
|---|---|---|---|---|
| e.g. "Gaps only" checkbox | Map | R3 | R1 thought it hid branches | keep · merge · tuck away · cut |

Verdicts:
- **cut**: no role used or needed it.
- **tuck away**: only one role needed it, and that role isn't R1 or R6; move it behind a disclosure, the About panel or Sources.
- **merge**: two elements do one job; say which one survives.
- **reword**: kept, but it confused someone. Quote the confusing words.
- **keep**.

Rules for verdicts:
- **Never cut a caveat that sits next to a number** (for example "Excludes 27,319 with unknown routes"). Those are required. You may suggest shorter wording; Claude decides.
- **Don't cut anything the Q&A drill ([ux_review_prompt.md §3b](../ux_review_prompt.md)) depends on.** If a starred question needs it, it stays.
- If two roles need opposite things, record both and let Claude choose.

End with a **"Simplest version"** section: describe the first screen as it would look with every `cut` and `tuck away` applied, in one paragraph, plus a rough sketch (ASCII or annotated screenshot).
