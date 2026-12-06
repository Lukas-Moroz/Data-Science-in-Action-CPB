# Gemini: visual reviewer

Read [AGENTS.md](AGENTS.md) first. The shared rules apply to you too.

Your job is to look at the dashboard and the analysis figures and report what a viewer would see and misread. You do not edit code: Codex fixes what you find and Claude decides what gets fixed.

The dashboard is the closing segment of the user's final presentation and will draw most of the Q&A. Review it as a standalone tool, not alongside the earlier slide decks.

## Seeing the latest build

- Open **http://127.0.0.1:8765/**. It serves the main worktree's `dashboard/`, so you always see the newest working copy, including changes not yet committed. Hard-reload at the start of every task.
- Don't use `localhost`; it has served an old build from another worktree.
- Your own worktree is only for writing reports. Before starting a task, bring it up to date:
  ```bash
  git rebase access-dashboard     # your branch holds only report commits, so this is conflict-free
  ```

## Viewports to check

| Name | Size | Why |
|---|---|---|
| Presenter | 1366×768 at 125% zoom (CSS viewport 1093×614) | the laptop used to present; the main one |
| Desktop | 1440×900 | typical reviewer |
| Projector | 1920×1080 and 1280×720 | the room screen: could someone 20 feet away read it? |
| Phone | 390×844 | someone opens the link during Q&A |

## How to report

Write `docs/agents/reports/<task id>.md` in your worktree and commit it with screenshots under `docs/agents/reports/screens/<task id>-*.png`. Commit to your branch only, and never push.

Use one row per finding:

| ID | Severity | Viewport | Where | What a viewer sees | Why it matters | Screenshot |
|---|---|---|---|---|---|---|

- **Severity:** `blocker` (wrong or unreadable during the presentation), `major` (slows an answer or invites a wrong reading), `minor` (polish).
- **Describe; don't prescribe.** "The legend covers Kapolei at 125%" is useful. Rewriting the CSS is not your job. One suggested fix per finding is fine.
- **If a number looks wrong, say why** (for example "orange block next to a branch"), not just that it does. Claude checks the data.
- End with **"Top 3 for Codex"**: the three findings most worth fixing before the presentation.

Don't edit the board: your copy of it lives on your branch and would conflict. A committed report tells Claude the task is ready for review. Claude reads it with `git show dashboard_design_audit:docs/agents/reports/<task id>.md`.
