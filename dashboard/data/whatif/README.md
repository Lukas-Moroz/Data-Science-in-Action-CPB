# Oʻahu scenario data

Run the repo's `access`, `export-dashboard`, and `whatif` commands in that order after refreshing inputs. The `whatif` command uses a verified local travel cache and supports `--rebuild-routes`.

`index.json` lists addition and removal IDs and the block count. Each `<site_id>.bin` has exactly three contiguous unsigned-byte vectors in **drive, walk, bus** order, with no header or padding. The block order matches the keys of `../blocks.json` and the explicit `block_ids` in `../dots.json`. For mode index (m) and block index (i), the byte offset is (m × N + i), where (N) is the block count. Each byte represents two ticks per minute, rounded upward. Codes 0–120 cover up to 60 minutes, 121 is above 60 or unreachable, and 255 is unknown. Integer slider thresholds consequently agree with unrounded route comparisons.

Each row of `blocks.json` adds two arrays after the original population, nearest minutes, and unknown mask. The first holds the three smallest times in the binary encoding for each published route column. The second holds the corresponding nearest branch's index in `branch_ids`, or `-1` when a nearest branch could not be determined. Ties use the stable branch inventory order. Removing a nearest branch selects the second time in the relevant network.

`groups.json` stores each block's tract index and exact population allocation fraction. Multiply the tract estimate and margin of error by this fraction to recover the corresponding block estimate and margin. The application combines fractions within each tract before root-sum-of-squares across tracts and uses the Milestone 1 shared-input delta method for representation intervals. Code-zero FFIEC residents stay in the island reference total. The scenario panel reports only definite changes when route status is unknown.

`territory.geojson` stores shoreline-clipped block surfaces and dissolved nearest-branch polygons and labels. A shared block surface moves into the grey overlay when its published route exceeds the current slider value or cannot be determined.
