"""Trace each question's gold evidence through retrieval -> model input -> final citation, and count tokens.

    python eval/dhs_v2/trace.py --questions eval/dhs_v2/controls.jsonl \
        --results eval/dhs_v2/runs/baseline/controls-r1-results.jsonl \
        [--graded eval/dhs_v2/runs/baseline/controls-r1-graded.jsonl] [--logs "data/.logs/dhs/llm-*.jsonl"] \
        --out eval/dhs_v2/runs/baseline/controls-r1-trace.md

Inputs
- questions: JSONL with id, question, answerable, gold and optional items[] (ask, gold, hint) as in expected-100.
  A question without items is one item with the question's gold.
- results: stdout of `main.py --pipeline dhs --eval` (id, answer, evidence, abstained, retrieved_chunk_ids, usage).
- logs: DH_LLM_LOG=full lines (pipelines/dhs/llm_log.py), joined to results by usage.trace_id.
- graded (optional): eval/grade_results.py output, for the judge verdict.

For every item with gold pages, three checks (a gold page of the item counts as found):
  a  in retrieval candidates   (result retrieved_chunk_ids)
  b  in the model input        (pages / source_texts keys of the answer calls in the log)
  c  cited                     (first 5 final evidence items, as the evaluator reads them)
Failure stage: a fails -> retrieval; a ok, b fails -> input reduction; b ok, c fails -> generation/validation.
A question answered by a rule without generation (usage.llm_skipped) has no b: c fails -> rule.

Tokens per question come from the log: generation input/output (all non-embedding calls, query rewrite
included), embedding tokens, cached input tokens, and the number of calls. "API total" = generation input +
output + embedding. "Reported T" = the response usage.total_tokens the portal sums.
"""

import argparse
import glob
import json
import math
from pathlib import Path


def read_jsonl(path):
    with open(path, encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip().startswith("{")]


def page_key(ref):
    return f"{ref['document_id']}#p{ref['pdf_page']}"


def load_logs(pattern):
    traces = {}
    for path in sorted(glob.glob(pattern)):
        for row in read_jsonl(path):
            if row.get("trace_id"):
                traces[row["trace_id"]] = row
    return traces


def sent_pages(trace):
    """Page keys the model actually received, over all answer calls of the question."""
    keys = set()
    for call in trace.get("calls", []):
        payload = (call.get("request") or {}).get("input")
        if call["kind"] not in ("answer", "compound_answer") or not isinstance(payload, dict):
            continue
        keys.update(payload.get("pages") or {})
        for item in (payload.get("items") or {}).values():
            keys.update(item.get("pages") or {})
    return keys


def token_counts(trace):
    counts = {"gen_in": 0, "gen_out": 0, "embed": 0, "cached": 0, "calls": 0}
    for call in (trace or {}).get("calls", []):
        usage = call.get("usage") or {}
        if call["kind"] == "embedding":
            counts["embed"] += usage.get("total_tokens") or usage.get("prompt_tokens") or 0
            continue
        counts["calls"] += 1
        counts["gen_in"] += usage.get("input_tokens") or 0
        counts["gen_out"] += usage.get("output_tokens") or 0
        counts["cached"] += usage.get("cached_tokens") or 0
    return counts


def items_of(question):
    items = [item for item in question.get("items") or [] if item.get("gold")]
    if items:
        return [{"ask": item.get("ask") or "", "gold": item["gold"]} for item in items]
    if question.get("gold"):
        return [{"ask": "(전체)", "gold": question["gold"]}]
    return []


def trace_question(question, result, trace, graded):
    usage = result.get("usage") or {}
    skipped = bool(usage.get("llm_skipped"))
    retrieved = set(result.get("retrieved_chunk_ids") or [])
    cited = {page_key(ref) for ref in (result.get("evidence") or [])[:5]}
    sent = sent_pages(trace) if trace else None
    item_rows = []
    for item in items_of(question):
        gold = {page_key(ref) for ref in item["gold"]}
        a = bool(gold & retrieved)
        b = None if skipped or sent is None else bool(gold & sent)
        c = bool(gold & cited)
        if c:
            stage = "ok"
        elif not a:
            stage = "retrieval"
        elif skipped:
            stage = "rule"
        elif b is None:
            stage = "unknown (no log)"
        elif not b:
            stage = "input reduction"
        else:
            stage = "generation/validation"
        item_rows.append({"ask": item["ask"], "gold": sorted(gold), "a": a, "b": b, "c": c, "stage": stage})
    tokens = token_counts(trace)
    return {
        "id": question["id"],
        "structure": question.get("structure"),
        "answerable": question.get("answerable"),
        "abstained": result.get("abstained"),
        "verdict": (graded or {}).get("verdict"),
        "llm_skipped": skipped,
        "logged": trace is not None,
        "items": item_rows,
        "tokens": {**tokens, "api_total": tokens["gen_in"] + tokens["gen_out"] + tokens["embed"],
                   "reported": usage.get("total_tokens") or 0},
        "latency": result.get("latency_seconds"),
    }


def mark(value):
    return "-" if value is None else ("O" if value else "X")


def report(rows, title):
    n = len(rows)
    items = [item for row in rows for item in row["items"]]
    stages = {}
    for item in items:
        stages[item["stage"]] = stages.get(item["stage"], 0) + 1
    total = {key: sum(row["tokens"][key] for row in rows)
             for key in ("gen_in", "gen_out", "embed", "cached", "calls", "api_total", "reported")}
    latencies = sorted(row["latency"] for row in rows if row["latency"] is not None)
    p95 = latencies[math.ceil(0.95 * len(latencies)) - 1] if latencies else None
    verdicts = {}
    for row in rows:
        verdicts[row["verdict"] or "미채점"] = verdicts.get(row["verdict"] or "미채점", 0) + 1
    unlogged = sum(not row["logged"] for row in rows)
    lines = [
        f"# 추적 리포트: {title}", "",
        "| 지표 | 값 |", "| --- | --- |",
        f"| 문항 | {n} (보류 {sum(bool(r['abstained']) for r in rows)}, LLM 생략 {sum(r['llm_skipped'] for r in rows)}) |",
        f"| 판정 | {', '.join(f'{k} {v}' for k, v in sorted(verdicts.items()))} |",
        f"| 하위 항목 | {len(items)}: 검색 후보 {sum(i['a'] for i in items)}, "
        f"모델 입력 {sum(i['b'] is True for i in items)} (해당 {sum(i['b'] is not None for i in items)}), "
        f"인용 {sum(i['c'] for i in items)} |",
        f"| 실패 단계 | {', '.join(f'{k} {v}' for k, v in sorted(stages.items()) if k != 'ok') or '없음'} |",
        f"| 생성 입력 / 출력 | {total['gen_in']:,} / {total['gen_out']:,} (캐시 입력 {total['cached']:,}, 호출 {total['calls']}) |",
        f"| 임베딩 | {total['embed']:,} |",
        f"| 실제 API 합계 (생성+임베딩) | {total['api_total']:,} (문항당 {total['api_total'] / max(n, 1):,.0f}) |",
        f"| 보고 T (usage.total_tokens 합) | {total['reported']:,} |",
        f"| P95 지연 | {p95:.2f}s |" if p95 is not None else "| P95 지연 | - |",
    ]
    if unlogged:
        lines.append(f"| 로그 없음 | {unlogged}문항 (모델 입력·토큰 미집계, DH_LLM_LOG=full로 다시 실행) |")
    lines += ["", "## 문항별", "",
              "| id | 구조 | 판정 | 보류 | 생략 | 항목(a/b/c) | 실패 단계 | 생성 입력 | API 합계 |",
              "| --- | --- | --- | --- | --- | --- | --- | ---: | ---: |"]
    for row in rows:
        marks = " ".join(f"{mark(i['a'])}{mark(i['b'])}{mark(i['c'])}" for i in row["items"]) or "-"
        failed = ", ".join(sorted({i["stage"] for i in row["items"] if i["stage"] != "ok"})) or "-"
        lines.append(f"| {row['id']} | {row['structure'] or '-'} | {row['verdict'] or '-'} | "
                     f"{'예' if row['abstained'] else ''} | {'예' if row['llm_skipped'] else ''} | {marks} | "
                     f"{failed} | {row['tokens']['gen_in']:,} | {row['tokens']['api_total']:,} |")
    failures = [(row, item) for row in rows for item in row["items"] if item["stage"] != "ok"]
    if failures:
        lines += ["", "## 근거를 놓친 하위 항목", ""]
        for row, item in failures:
            lines.append(f"- **{row['id']}** {item['ask']} — 정답 {', '.join(item['gold'])} → {item['stage']} "
                         f"(a {mark(item['a'])}, b {mark(item['b'])}, c {mark(item['c'])})")
    lines += ["", "a 검색 후보 · b 모델 입력 · c 최종 인용(앞 5개). O 있음 · X 없음 · - 해당 없음(LLM 생략 또는 로그 없음)."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--graded", type=Path)
    parser.add_argument("--logs", default=str(Path(__file__).resolve().parents[2] / "data/.logs/dhs/llm-*.jsonl"))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    questions = {row["id"]: row for row in read_jsonl(args.questions)}
    results = read_jsonl(args.results)
    graded = {row["id"]: row for row in read_jsonl(args.graded)} if args.graded else {}
    traces = load_logs(args.logs)
    rows = []
    for result in results:
        question = questions.get(result.get("id"))
        if question is None:
            continue
        trace = traces.get((result.get("usage") or {}).get("trace_id"))
        rows.append(trace_question(question, result, trace, graded.get(question["id"])))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(rows, args.results.name), encoding="utf-8")
    args.out.with_suffix(".jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"saved {args.out} (+ .jsonl): {len(rows)} questions")


if __name__ == "__main__":
    main()
