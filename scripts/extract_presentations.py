"""Extract local PPTX slide and speaker-note text.

Writes a source audit under data/processed without modifying presentations.
PDF files are intentionally excluded from this source audit.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TEXT_TAG = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"


def main():
    records = []
    for path in sorted(ROOT.glob("*.pptx")):
        with ZipFile(path) as archive:
            names = sorted((n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                           key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)))
            slides = [{"slide": i + 1, "text": "\n".join(t.text or "" for t in ET.fromstring(archive.read(n)).iter(TEXT_TAG))}
                      for i, n in enumerate(names)]
            note_names = sorted(n for n in archive.namelist() if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", n))
            notes = [{"part": n, "text": "\n".join(t.text or "" for t in ET.fromstring(archive.read(n)).iter(TEXT_TAG))}
                     for n in note_names]
        records.append({"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "slides": slides, "notes": notes})
    output = ROOT / "data" / "processed" / "presentation_sources.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n")
    print(output)


if __name__ == "__main__":
    main()
