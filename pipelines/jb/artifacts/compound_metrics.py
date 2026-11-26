"""jb compound questions - Step 1: item metrics of stage4_eval.py runs (read-only on runs and logs).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_metrics.py --configs cmp_off cmp_expand

For every run row of data/.eval/stage4/<config>/run<N>.jsonl:
- LLM input parents: the first LLM_EVIDENCE_K (8) distinct parents of the final ranking, i.e. the order
  answer() hands to llm_parents(). The ranking is the retrieval-log record of the row's request_id
  (data/.logs/jb/retrieval.jsonl): stages "rerank" > "hybrid" > "vector" > "bm25" (50 small chunks), so the
  8 parents are complete even when the top-20 retrieved_chunk_ids hold fewer; without a log line the row's
  retrieved_chunk_ids are used. Small chunk -> parent via the chunk files the index was built from. Parents
  attached by the neighbor safety net are not counted (they are not among the 8).
- item hit: an item's gold page (document_id, pdf_page) lies inside the page range of one of those 8 parents.
  Measured on the ranking, so it is also computed for low-score abstentions (no LLM call; counted separately).
- item answer rate: share of items judged "answered" by stage4_eval.py --item-judge (item_verdicts).
Questions with items only (compound_eval.jsonl). Output: data/.eval/compound_baseline/item_metrics.{json,md}
(ids only, no question text).
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAGE4 = ROOT / "data" / ".eval" / "stage4"
LOG = ROOT / "data" / ".logs" / "jb" / "retrieval.jsonl"
OUT = ROOT / "data" / ".eval" / "compound_baseline"
SET_FILE = ROOT / "pipelines" / "jb" / "artifacts" / "compound_eval.jsonl"
K = 8
# "compound" (compound Step 3): the merged per-part ranking whose first 8 parents are the LLM allocation.
STAGE_ORDER = ("compound", "rerank", "hybrid", "vector", "bm25")


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def chunk_maps():
    import pipelines.jb as jb

    parent_of = {}
    for row in read_jsonl(jb.CHUNKS_FILE):
        parent_of[row["chunk_id"]] = row.get("parent_chunk_id") or row["chunk_id"]
    pages = {}
    for row in read_jsonl(jb.PARENTS_FILE):
        start = row.get("pdf_page_start")
        pages[row["chunk_id"]] = (row["document_id"], start, row.get("pdf_page_end") or start)
    for cid in parent_of:      # parents are their own chunks when the small chunk has no parent id
        if parent_of[cid] not in pages:
            parent_of[cid] = None
    return parent_of, pages


def log_records(request_ids):
    """{request_id: (ranked chunk ids, answer_kind, abstain_reason)} from the retrieval log."""
    wanted = set(request_ids)
    prefixes = {rid.split("-r")[0].encode() for rid in wanted}   # cheap pre-filter: stage4-<config>
    out = {}
    with LOG.open("rb") as stream:
        for raw in stream:
            if not any(p in raw[:400] for p in prefixes):
                continue
            try:
                rec = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            rid = rec.get("request_id")
            if rid not in wanted:
                continue
            stages = rec.get("stages") or {}
            ranked = next(([x["chunk_id"] for x in stages[s]] for s in STAGE_ORDER
                           if isinstance(stages.get(s), list) and stages[s]), None)
            out[rid] = (ranked, rec.get("answer_kind"), rec.get("abstain_reason"))
    return out


def llm_parents(chunk_ids, parent_of):
    out = []
    for cid in chunk_ids or []:
        pid = parent_of.get(cid)
        if pid and pid not in out:
            out.append(pid)
            if len(out) == K:
                break
    return out


def item_hit(item_gold, parents, pages):
    for pid in parents:
        doc, start, end = pages[pid]
        for ref in item_gold:
            if ref["document_id"] == doc and start <= int(ref["pdf_page"]) <= end:
                return True
    return False


def evaluate(config, questions, parent_of, pages):
    runs = sorted(p for p in (STAGE4 / config).glob("run*.jsonl") if p.stem[3:].isdigit())
    rows_by_run = {int(p.stem[3:]): [r for r in read_jsonl(p) if r["id"] in questions] for p in runs}
    logs = log_records([r["request_id"] for rows in rows_by_run.values() for r in rows])
    result = {}
    for n, rows in rows_by_run.items():
        per_q = {}
        for r in rows:
            q = questions[r["id"]]
            ranked, kind, reason = logs.get(r["request_id"], (None, None, None))
            source = "log" if ranked else "retrieved_chunk_ids"
            parents = llm_parents(ranked or r.get("retrieved_chunk_ids"), parent_of)
            hits = [item_hit(it["gold"], parents, pages) for it in q["items"]]
            verdicts = r.get("item_verdicts")
            per_q[r["id"]] = {"hits": hits, "item_verdicts": verdicts, "verdict": r.get("verdict"),
                              "abstained": r["abstained"], "abstain_reason": r.get("abstain_reason") or reason,
                              "ranking_source": source, "type": q["type"]}
        result[n] = per_q
    return result


def summarize(result):
    out = {}
    for n, per_q in result.items():
        items = [h for v in per_q.values() for h in v["hits"]]
        judged = [x for v in per_q.values() if v["item_verdicts"] for x in v["item_verdicts"]]
        all_hit = sum(all(v["hits"]) for v in per_q.values())
        by_type = defaultdict(list)
        for v in per_q.values():
            by_type[v["type"]].extend(v["hits"])
        out[n] = {"questions": len(per_q), "items": len(items), "item_hit": sum(items) / len(items) if items else None,
                  "all_items_hit_q": all_hit,
                  "item_answer": (sum(x == "answered" for x in judged) / len(judged)) if judged else None,
                  "item_wrong": sum(x == "wrong" for x in judged), "item_missing": sum(x == "missing" for x in judged),
                  "judged_items": len(judged),
                  "by_type_hit": {t: sum(h) / len(h) for t, h in by_type.items()},
                  "no_log": sum(v["ranking_source"] != "log" for v in per_q.values()),
                  "score_abstained": sum(v["abstain_reason"] == "low_score" for v in per_q.values())}
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--configs", nargs="+", required=True)
    parser.add_argument("--out", default=str(OUT), help="output folder (default data/.eval/compound_baseline)")
    args = parser.parse_args()
    out_dir = Path(args.out)
    questions = {r["id"]: r for r in read_jsonl(SET_FILE)}
    parent_of, pages = chunk_maps()
    report, lines = {}, []
    for config in args.configs:
        result = evaluate(config, questions, parent_of, pages)
        summary = summarize(result)
        report[config] = {"summary": summary, "per_question": result}
        lines += [f"## {config}", "",
                  "| run | 문항 | 항목 | 항목 적중률 | 모든 항목 적중 문항 | 항목 답변률 | 항목 틀림 | 항목 빠짐 | 로그 없음 | 점수 거절 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for n, s in summary.items():
            lines.append(f"| run{n} | {s['questions']} | {s['items']} | {s['item_hit']:.3f} | {s['all_items_hit_q']} | "
                         f"{'-' if s['item_answer'] is None else format(s['item_answer'], '.3f')} | {s['item_wrong']} | "
                         f"{s['item_missing']} | {s['no_log']} | {s['score_abstained']} |")
        lines += ["", "유형별 항목 적중률: " + "; ".join(
            f"run{n} " + ", ".join(f"{t} {v:.3f}" for t, v in sorted(s["by_type_hit"].items())) for n, s in summary.items()),
            "", "| id | 유형 | 항목 적중 (run별 O/x) | 항목 판정 (run별) | 전체 판정 |", "| --- | --- | --- | --- | --- |"]
        for qid in questions:
            cells = [result[n].get(qid) for n in result]
            if not all(cells):
                continue
            hits = " / ".join("".join("O" if h else "x" for h in c["hits"]) for c in cells)
            verd = " / ".join(",".join((v or "-")[0] for v in (c["item_verdicts"] or [])) or "-" for c in cells)
            overall = " / ".join(str(c["verdict"]) for c in cells)
            lines.append(f"| {qid} | {cells[0]['type']} | {hits} | {verd} | {overall} |")
        lines.append("")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "item_metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "item_metrics.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
