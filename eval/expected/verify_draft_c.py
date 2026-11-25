"""Quick check of draft_c.jsonl against Step 4 conditions (no file writes)."""
import collections
import json
import re
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
PAGES = ROOT / "eval" / "expected" / "pages"
norm = lambda s: re.sub(r"\s+", "", s or "")

docs = {p.stem: fitz.open(p) for p in DATA.glob("*.pdf")}
full = {k: norm("".join(pg.get_text() for pg in d)) for k, d in docs.items()}
rows = [json.loads(l) for l in open(ROOT / "eval/expected/draft_c.jsonl", encoding="utf-8")]

print("structure:", collections.Counter(r["structure"] for r in rows))
print("sub:", collections.Counter((r["structure"], r.get("sub")) for r in rows))
for r in rows:
    issues = []
    if not any(m in r["question"] for m in r["models"]):
        issues.append("model code not in question")
    if len(r.get("answer_hint", "")) > 80:
        issues.append("answer_hint>80")
    for it in r["items"]:
        if len(it.get("hint", "")) > 80:
            issues.append("hint>80")
        for g in it["gold"]:
            txt = norm(docs[g["document_id"]][g["pdf_page"] - 1].get_text())
            if norm(it["anchor"]) not in txt:
                issues.append(f"anchor missing p{g['pdf_page']}")
            if r["structure"] == "figure":
                png = PAGES / f"{g['document_id']}_p{g['pdf_page']}.png"
                if not png.exists():
                    issues.append(f"png missing {png.name}")
    if not r["answerable"]:
        if r["gold"] or r["items"]:
            issues.append("unanswerable has gold/items")
        for kw in r.get("zero_hit_terms", []) or []:
            hits = {k: v.count(norm(kw)) for k, v in full.items() if norm(kw) in v}
            if hits:
                issues.append(f"term '{kw}' hits {hits}")
    print(r["id"], r["structure"], r.get("sub"), "OK" if not issues else issues)
    if not r["answerable"]:
        print("   Q:", r["question"], "| keys:", {k: v for k, v in r.items() if k not in ("question", "id", "structure", "models", "gold", "items", "answerable")})
