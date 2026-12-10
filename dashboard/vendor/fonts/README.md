# Fonts

The final presentation's type: **DM Serif Display** for titles and **Barlow** for everything else.
Both are under the SIL Open Font License 1.1 (`*-OFL.txt`) and were downloaded unmodified from
`github.com/google/fonts` (`ofl/dmserifdisplay`, `ofl/barlow`) on 8 Dec 2026. They are served from here,
so the site still makes no network calls.

DM Serif Display has no ʻokina (U+02BB). `DeckOkinaSerif.ttf` is a one-glyph font made from DM Serif Display's
‘ (U+2018) mapped to U+02BB, renamed as the OFL requires for a modified version. List it straight after
DM Serif Display so "Oʻahu" in a title uses a matching ʻokina instead of a fallback serif. Barlow has the ʻokina
and every kahakō vowel; it lacks only the arrows (→ ↑ ↓), which fall back to the system font.

```css
@font-face { font-family: "DM Serif Display"; src: url("./vendor/fonts/DMSerifDisplay-Regular.ttf") format("truetype"); font-display: swap; }
@font-face { font-family: "Deck Okina Serif"; src: url("./vendor/fonts/DeckOkinaSerif.ttf") format("truetype"); unicode-range: U+02BB; font-display: swap; }
@font-face { font-family: "Barlow"; src: url("./vendor/fonts/Barlow-Regular.ttf") format("truetype"); font-weight: 400; font-display: swap; }
@font-face { font-family: "Barlow"; src: url("./vendor/fonts/Barlow-Medium.ttf") format("truetype"); font-weight: 500; font-display: swap; }
@font-face { font-family: "Barlow"; src: url("./vendor/fonts/Barlow-SemiBold.ttf") format("truetype"); font-weight: 600; font-display: swap; }
@font-face { font-family: "Barlow"; src: url("./vendor/fonts/Barlow-Bold.ttf") format("truetype"); font-weight: 700; font-display: swap; }
/* titles */ font-family: "DM Serif Display", "Deck Okina Serif", Georgia, serif;
/* body   */ font-family: Barlow, system-ui, sans-serif;
```
