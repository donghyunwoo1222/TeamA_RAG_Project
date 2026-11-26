"""draft_b.jsonl 검증: anchor가 gold 쪽 텍스트에 있는지, 필수 필드·hint 규칙을 확인."""
import json
import re

import pymupdf

docs = {}


def text(doc, page):
    if doc not in docs:
        docs[doc] = pymupdf.open(f"data/{doc}.pdf")
    return re.sub(r"\s+", "", docs[doc][page - 1].get_text())


bad = 0
for line in open("eval/expected/draft_b.jsonl", encoding="utf-8"):
    x = json.loads(line)
    s, h = x["structure"], x["answer_hint"]
    rule = {"table_cell": "×" in h, "numeric": any(w in h for w in ("미만", "이상", "최대", "약")),
            "false_premise": "없음" in h and "+" in h, "undeterminable": h.startswith("확정할 수 없음")}
    if not rule.get(s, True):
        print("HINT", x["id"], h); bad += 1
    for it in x["items"]:
        a = re.sub(r"\s+", "", it["anchor"])
        if not any(a in text(gd["document_id"], gd["pdf_page"]) for gd in it["gold"]):
            print("ANCHOR", x["id"], it["anchor"]); bad += 1
print("problems:", bad)
