# Oʻahu Bank Access presentation backup

Copy the entire `dashboard` folder to the USB drive, including `data`, `content` and `vendor`. Also copy `docs/presentation/backup` and `docs/presentation/crib_sheet.md` so the stills and cue sheet are available if the live dashboard cannot run.

## Open the live dashboard offline

On the presenting machine, copy the folder from the USB drive to a local folder. Open a terminal in the folder that contains `dashboard` and run:

```sh
python3 -m http.server --bind 127.0.0.1 --directory dashboard 8765
```

Keep the terminal running and open [the local dashboard](http://127.0.0.1:8765/) in a browser with WebGL support. Wait for the island map to draw before presenting. The app’s map, scripts and data are served from this machine. Source and attribution links can lead to external sites if clicked.

Opening `dashboard/index.html` as a file fails because the browser restricts module imports and data requests from a `file:` origin. Use the local HTTP server so the scripts and data load from the same origin.

## Open stills if the live view is unavailable

Open the PNG files in `backup/` in filename order. The numbers and caveats are part of each screenshot. The [offline proof](backup/offline-proof.json) records the capture’s data status, smoke-test viewports and any attempted external requests. Regenerate the PNGs and the crib sheet after approved data updates if the presentation uses the updated figures.

On the development laptop, regenerate with `node dashboard/tests/backup_stills.mjs [url]` and `node dashboard/tests/qa_drill.mjs [url]`. These commands use the local Playwright and Chrome setup in AGENTS.md.
