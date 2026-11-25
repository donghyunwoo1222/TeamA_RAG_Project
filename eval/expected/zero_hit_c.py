"""Count key terms of draft_c unanswerable items over all manual/QSG text."""
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
norm = lambda s: re.sub(r"\s+", "", s).lower()
full = {p.stem: norm("".join(pg.get_text() for pg in pymupdf.open(p))) for p in (ROOT / "data").glob("*.pdf")}
TERMS = {
    "EXP-C21": ["Teams", "Microsoft Teams"],
    "EXP-C22": ["카카오톡", "kakao"],
    "EXP-C23": ["Siri", "단축어"],
    "EXP-C24": ["판매 가격", "가격"],
    "EXP-C25": ["무상 보증", "보증 기간", "보증"],
    "EXP-C26": ["KC", "전파인증", "전파 인증"],
}
for qid, terms in TERMS.items():
    print(qid, {t: sum(v.count(norm(t)) for v in full.values()) for t in terms})

for p in (ROOT / "data").glob("*.pdf"):
    for i, pg in enumerate(pymupdf.open(p)):
        t = pg.get_text()
        for m in re.finditer(r"KC|보\s*증", t):
            print(p.stem, i + 1, repr(t[max(0, m.start() - 30):m.end() + 30]))
