"""근거 쪽 텍스트 확인용: page_dump.py DOC:PAGE[:MAXCHARS] ...  (pdf_page 1-based)"""
import re
import sys
from pathlib import Path

import pymupdf as fitz

DATA = Path(__file__).resolve().parents[2] / "data"
for arg in sys.argv[1:]:
    parts = arg.split(":")
    doc, page = parts[0], int(parts[1])
    mx = int(parts[2]) if len(parts) > 2 else 1500
    d = fitz.open(DATA / f"{doc}.pdf")
    t = re.sub(r"\s+", " ", d[page - 1].get_text())
    print(f"=== {doc} p{page} ===\n{t[:mx]}\n")
