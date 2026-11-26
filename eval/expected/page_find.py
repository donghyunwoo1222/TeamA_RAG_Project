"""문서 전체에서 문자열 찾기: page_find.py DOC "문자열" [MAXHITS]  (공백 정규화, 앞뒤 80자)"""
import re
import sys
from pathlib import Path

import pymupdf as fitz

DATA = Path(__file__).resolve().parents[2] / "data"
doc, needle = sys.argv[1], sys.argv[2]
mx = int(sys.argv[3]) if len(sys.argv) > 3 else 8
d = fitz.open(DATA / f"{doc}.pdf")
n = 0
for i, p in enumerate(d):
    t = re.sub(r"\s+", " ", p.get_text())
    for m in re.finditer(re.escape(needle), t):
        print(f"p{i+1}: ...{t[max(0, m.start()-80):m.end()+80]}...")
        n += 1
        if n >= mx:
            sys.exit()
