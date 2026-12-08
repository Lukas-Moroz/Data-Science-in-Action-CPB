# Teammate deposit model output

`branch_actual_vs_predicted.csv` is copied unmodified from
https://github.com/KantaS12/cpb-branch-model at commit 08fc2a8 (`results/branch_actual_vs_predicted.csv`).
It holds FDIC June 2026 deposits (thousands of dollars) and the office model's out-of-fold prediction for
201 Hawaiʻi full-service branches. `site_ranking.py` uses only `actual_over_pred` for CPB's Oʻahu branches,
to place each in a below / about / above band, and checks `deposits` against our own FDIC cache.
