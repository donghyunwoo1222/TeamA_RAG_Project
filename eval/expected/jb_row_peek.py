"""Print the answer, abstain reason and evidence pages of some ids in a stage4 run.

Usage: .venv/Scripts/python.exe eval/expected/jb_row_peek.py exp_new 1 EXP-065 EXP-066
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
config, run, ids = sys.argv[1], sys.argv[2], set(sys.argv[3:])
for line in (ROOT / "data" / ".eval" / "stage4" / config / f"run{run}.jsonl").open(encoding="utf-8"):
    r = json.loads(line)
    if r["id"] in ids:
        pages = [f"{e['document_id']}:{e['pdf_page']}" for e in r["evidence"][:5]]
        gen = r.get("generation") or {}
        print(r["id"], "abst", r["abstained"], r.get("abstain_reason"), "nat", gen.get("natural_abstention"))
        print("  ev", pages)
        print("  ", (r["answer"] or "")[:300].replace("\n", " "))
