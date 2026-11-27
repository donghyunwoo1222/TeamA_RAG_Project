"""Estimate the abstain-retry second prompt (tiktoken, DEFAULTS["abstain_retry"]) for the llm_no_answer
questions of data/.logs/jb/retrieval.jsonl. No API call: the real index is loaded, the first call's parents
are approximated by the first llm_k distinct parents of retrieved_chunk_ids (top 20 = depth), the next 4 new
parents are rebuilt with build_messages().

    .venv/Scripts/python.exe eval/abstain_retry_tokens.py [--last N]
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines import jb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--last", type=int, default=2000, help="read the last N log lines")
    args = ap.parse_args()
    lines = jb.LOG_PATH.read_text(encoding="utf-8").splitlines()[-args.last:]
    index = jb.current_index()
    chunks, parents = index.chunks, index.parents
    pos = {c["chunk_id"]: i for i, c in enumerate(chunks)}
    config = jb.DEFAULTS["abstain_retry"]
    seen, rows = set(), []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("abstain_reason") != "llm_no_answer" or record.get("compound"):
            continue
        question = record.get("question")
        if not question or question in seen:
            continue
        seen.add(question)
        ranked = [(pos[c], 0.0) for c in record.get("retrieved_chunk_ids") or [] if c in pos]
        k = (record.get("llm_k") or {}).get("k_sent") or (record.get("llm_k") or {}).get("k") or jb.LLM_EVIDENCE_K
        first, _ids = rt.to_evidence(ranked, chunks, parents, k, 0)
        second = jb.abstain_retry_parents(ranked, first, chunks, parents, config)
        if not second:
            continue
        targets = set(record.get("targets") or record.get("models") or ())
        second, _added = jb.spec_main_rows(second, parents, targets)
        _messages, info = jb.build_messages(question, second, parents, targets)
        first_tokens = (record.get("generation") or {}).get("input_tokens")
        rows.append((info["prompt_tokens_tiktoken"], len(second), first_tokens, question[:40]))
    for tokens, n, first_tokens, q in rows:
        print(f"{tokens:>6} tiktoken  parents {n}  first-call SDK input {first_tokens}  {q}")
    if rows:
        values = [r[0] for r in rows]
        print(f"\nquestions {len(rows)}  mean {statistics.mean(values):.0f}  median {statistics.median(values):.0f}"
              f"  min {min(values)}  max {max(values)}")


if __name__ == "__main__":
    main()
