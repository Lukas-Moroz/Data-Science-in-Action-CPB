# Working in this repository (all agents)

Three agents share this repo. Each has one job:

| Agent | Role | Works in | Commits to |
|---|---|---|---|
| Claude | Lead: plans the work, owns numbers and methods, reviews and integrates | main worktree | `access-dashboard` |
| Codex | Writes code for dashboard and pipeline tasks | main worktree (`~/Documents/GitHub/Data-Science-in-Action-CPB`) | `access-dashboard` |
| Gemini | Reviews visuals: screenshots, layout, legibility, presenter walkthroughs | its own worktree | `dashboard_design_audit` (reports only) |

Tasks live on [docs/agents/BOARD.md](docs/agents/BOARD.md). Take only tasks assigned to you. Write your hand-back to `docs/agents/reports/<task id>.md`.

## Rules for everyone

- **Numbers, methods and caveats are Claude's.** Don't change any figure, formula, threshold or caveat sentence in `src/`, `dashboard/content/` or `dashboard/data/`. If you think one is wrong, say so in your report instead.
- **One logical change per commit.** Start the subject with the area and task ID, for example `ux: C-1 keep the zoom buttons clear of the drawer`.
- **Never push.** The user decides when to push.
- **Stage named files only.** Never run `git add -A`, `git add .` or `git add <folder>`. iCloud has left hundreds of untracked `* 2.bin` / `* 2.json` duplicates in `dashboard/data/`, and a folder add sweeps them in and can hang. Leave those files alone; the user will decide what to do with them.
- **If `.git/index.lock` exists, another agent is committing.** Wait and retry. Don't delete the lock.
- **Don't touch `docs/ux_review/FINDINGS.md`** unless your task says to. It holds other agents' uncommitted notes.
- **Static site.** `dashboard/` has no build step and makes no network calls at runtime. Keep it that way.
- **Leave servers running.** Ports 8765, 8767 and 8772 serve the main worktree's `dashboard/`. Start your own server on a free port if you need one.
- **Use `127.0.0.1`, not `localhost`.** On this machine `localhost` has resolved to an older build served from another worktree.
- Keep the ʻokina and kahakō in place names (Oʻahu, Nānākuli).

## Commands

```bash
# Tests (run both before handing back)
node --test dashboard/tests/*.test.mjs            # use the glob; the bare folder fails
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests
node dashboard/tests/smoke.mjs [url]               # optional URL defaults to http://127.0.0.1:8765/

# View the dashboard
open http://127.0.0.1:8765/

# Pipeline (Claude runs this; only on request for anyone else). Order matters:
PYTHONPATH=src .venv/bin/python -m cpb_analysis access            # ~90 s
PYTHONPATH=src .venv/bin/python -m cpb_analysis export-dashboard
PYTHONPATH=src .venv/bin/python -m cpb_analysis whatif            # rebuilds routes when inputs change (~10 min)
PYTHONPATH=src .venv/bin/python -m cpb_analysis huff
```

Headless browser checks: `playwright-core` is at
`/Users/achu9972/.bun/install/cache/playwright-core@1.58.2@@@1/index.mjs`. Launch system Chrome with
`--use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist`, then wait for
`document.body.dataset.mapDrawn === "true"` before acting.

## Codex specifics

- Read the task's "Files" line and change only those files. If the fix needs another file, stop and say so in the report.
- Report: what changed, how you verified it (commands and output), screenshots if visual, anything you weren't sure about.
- Then set the task's status to `review` on the board. Only Claude sets `done`.
