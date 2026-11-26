"""Print the compound log of one question id in a stage4_eval config (ids / chunk ids only, no question text).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_peek.py s3_compound cmp-NEW-11
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts import compound_metrics as cm  # noqa: E402
from pipelines.jb.artifacts.compound_retrieval import logs_for, runs  # noqa: E402


def main(config, qid):
    sys.stdout.reconfigure(encoding="utf-8")
    questions = {r["id"]: r for r in cm.read_jsonl(cm.SET_FILE)}
    if qid in questions:
        print("gold per item:", [[(g["document_id"], g["pdf_page"]) for g in it["gold"]] for it in questions[qid]["items"]])
    rows = [r for rr in runs(config).values() for r in rr if r["id"] == qid]
    logs = logs_for(r["request_id"] for r in rows)
    for r in rows:
        rec = logs.get(r["request_id"]) or {}
        info = rec.get("compound") or {}
        print(f"== run{r['run']} verdict {r.get('verdict')} items {r.get('item_verdicts')} n_parts "
              f"{(rec.get('rewrite') or {}).get('n_parts')}")
        for p in info.get("parts", []):
            print(f"  part{p['part']} models {p['models']} top {[t['chunk_id'] for t in p.get('top', [])]}")
        print("  llm parents", [(e["parent_chunk_id"], e["parts"]) for e in info.get("llm_parents", [])])
        print("  evidence", [(e["document_id"], e["pdf_page"]) for e in r["evidence"]])
        print("  cited", (r.get("generation") or {}).get("cited", {}).get("parents"))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
