"""jb compound Step 3: one-question smoke run of decompose + compound (real API, no question text printed).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_smoke.py cmp-portal-26 [more ids]

Prints, per id: n_parts, per-part top chunk ids / rrf_top1, the LLM parent allocation, evidence pages, the
abstain decision, usage and timings, read back from the retrieval log line of the call.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SET_FILE = ROOT / "pipelines" / "jb" / "artifacts" / "compound_eval.jsonl"
OVERRIDE = {"rewrite": {"mode": "decompose"}, "compound": {"min_parents_per_part": 2, "min_pages_per_part": 1}}


def main(ids):
    sys.stdout.reconfigure(encoding="utf-8")
    import pipelines.jb as jb

    questions = {}
    for line in SET_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            questions[row["id"]] = row
    logged = []
    original_write = jb.write_log

    def keep(record):
        logged.append(record)
        original_write(record)
    jb.write_log = keep
    saved = {k: jb.DEFAULTS.get(k) for k in OVERRIDE}
    jb.DEFAULTS.update(OVERRIDE)
    try:
        jb.check_defaults()
        for qid in ids:
            response = jb.answer(questions[qid]["question"], request_id=f"compound-smoke-{qid}")
            rec = logged[-1]
            info = rec.get("compound") or {}
            print(f"== {qid}: abstained {response['abstained']}, n_parts {rec.get('rewrite', {}).get('n_parts')}")
            for part in info.get("parts", []):
                print(f"  part{part['part']} models {part['models']} rrf_top1 {part.get('signal', {}).get('rrf_top1')} "
                      f"top {[t['chunk_id'] for t in part.get('top', [])[:3]]} rerank {part.get('rerank')}")
            print("  llm parents", [(e["parent_chunk_id"], e["parts"]) for e in info.get("llm_parents", [])])
            print("  abstain rule", info.get("abstain_rule"))
            print("  evidence", [(e["document_id"], e["pdf_page"]) for e in response["evidence"]])
            print("  cited evidence", info.get("cited_evidence"))
            print("  retrieved", len(response["retrieved_chunk_ids"]), "usage", response["usage"])
            print("  timings", {k: v for k, v in rec["timings_ms"].items()
                                if k.startswith(("compound", "rewrite", "generate", "answer_total", "embed"))})
            print("  answer chars", len(response["answer"]))
    finally:
        jb.DEFAULTS.update(saved)
        jb.write_log = original_write
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
