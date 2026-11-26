"""Grade a results file against a question file (any pipeline) with the stage-4 gpt-6-luna judge.

Results: the stdout of `main.py --pipeline <name> --eval <questions>` (one JSON per line with id, answer,
evidence, abstained, usage, latency_seconds), or an invoke log (data/.logs/<pipeline>/invoke-*.jsonl, rows
with request_id and response). Questions: JSONL with id, question, answer_hint, answerable, gold and
optional items[].hint (expected-100 format).

    .venv/Scripts/python.exe eval/grade_results.py --questions eval/expected/round2-pre-20261125.jsonl \
        --results eval/expected/dhs-round2-results.jsonl [--out eval/expected/dhs-round2-graded.md]

Metrics: Answer (correct 1 / partial 0.5 / wrong 0; no-answer questions by `abstained`), Evidence@5 (answerable
questions with gold: a gold page among the first 5 evidence items), estimated score 100 x (0.7 A + 0.3 E),
abstention accuracy, false answers, P95 latency, tokens. Judge verdicts are cached in
data/.eval/stage4/judge_cache.jsonl, so re-grading the same answers costs nothing.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipelines" / "jb" / "artifacts"))

import stage4_eval as ev  # noqa: E402

LABEL = {"correct": "정답", "partial": "부분", "wrong": "오답", None: "미채점"}


def read_rows(path):
    """JSON lines only (skips stray non-JSON output lines)."""
    rows = []
    with open(path, encoding="utf-8-sig") as stream:
        for line in stream:
            line = line.strip()
            if line.startswith("{"):
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def load_questions(path):
    out = {}
    for row in read_rows(path):
        hint = row.get("answer_hint") or ""
        items = [f"{i.get('ask', '')} → {i['hint']}" for i in row.get("items") or [] if i.get("hint")]
        if len(items) > 1:
            hint += " | 항목: " + " / ".join(items)
        out[row["id"]] = {"id": row["id"], "question": row["question"], "answer_hint": hint,
                          "answerable": row.get("answerable"), "gold": ev.parse_gold(row.get("gold"))}
    return out


def load_results(path):
    """{id: {answer, evidence, abstained, usage, seconds}}; the last row wins for a repeated id."""
    out = {}
    for row in read_rows(path):
        if "response" in row:  # invoke log
            resp = row["response"] or {}
            rid, seconds = row.get("request_id"), row.get("seconds")
        else:
            resp, rid, seconds = row, row.get("id"), row.get("latency_seconds")
        out[rid] = {"answer": resp.get("answer") or "", "evidence": resp.get("evidence") or [],
                    "abstained": bool(resp.get("abstained")), "usage": resp.get("usage") or {},
                    "seconds": seconds or 0.0}
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="markdown report (default: print only)")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    questions, results = load_questions(args.questions), load_results(args.results)
    missing = [qid for qid in questions if qid not in results]
    rows = [{"id": qid, **results[qid]} for qid in questions if qid in results]
    if not rows:
        sys.exit("no result rows match the question ids")

    judge = ev.Judge()
    verdicts = ev.judge_many(judge, [(questions[r["id"]], r["answer"], r["abstained"]) for r in rows], args.workers)
    for r, v in zip(rows, verdicts):
        q = questions[r["id"]]
        r.update(verdict=v["verdict"], reason=v.get("reason", ""),
                 hit=ev.evidence_hit(r, q) if q["answerable"] and q["gold"] else None)

    scored = [r for r in rows if r["verdict"] in ev.SCORE]
    answer = sum(ev.SCORE[r["verdict"]] for r in scored) / len(scored) if scored else 0.0
    with_gold = [r for r in rows if r["hit"] is not None]
    evidence = sum(r["hit"] for r in with_gold) / len(with_gold) if with_gold else 0.0
    abst_ok = sum(bool(questions[r["id"]]["answerable"]) != r["abstained"] for r in rows)
    false_ans = sum(questions[r["id"]]["answerable"] is False and not r["abstained"] for r in rows)
    no_answer = sum(questions[r["id"]]["answerable"] is False for r in rows)
    tokens = [int(r["usage"].get("total_tokens", 0)) for r in rows]
    seconds = [float(r["seconds"]) for r in rows]
    counts = Counter(r["verdict"] for r in rows)

    lines = [f"# 채점 결과: {args.results.name}", "",
             f"질문 {args.questions.name} · 채점 {len(rows)}문항" + (f" · 결과 없음 {len(missing)}문항" if missing else ""), "",
             "| 지표 | 값 |", "| --- | --- |",
             f"| Answer | {answer * 100:.1f}% (정답 {counts['correct']} / 부분 {counts['partial']} / 오답 {counts['wrong']}"
             + (f" / 미채점 {counts[None]}" if counts[None] else "") + ") |",
             f"| Evidence@5 | {evidence * 100:.1f}% ({sum(r['hit'] for r in with_gold)}/{len(with_gold)}) |",
             f"| 추정 점수 (0.7A + 0.3E) | {100 * (0.7 * answer + 0.3 * evidence):.1f} |",
             f"| 거절 판단 정확도 | {abst_ok / len(rows) * 100:.1f}% ({abst_ok}/{len(rows)}) |",
             f"| 오답변 (답 없는 문항에 답함) | {false_ans}/{no_answer} |",
             f"| P95 / P50 | {ev.percentile(seconds, 0.95):.2f}s / {ev.percentile(seconds, 0.5):.2f}s |",
             f"| 토큰 합계 / 질문당 / 최대 | {sum(tokens):,} / {sum(tokens) / len(rows):,.0f} / {max(tokens):,} |",
             f"| 판정기 호출 | {dict(judge.stats)} |", ""]
    bad = [r for r in rows if r["verdict"] != "correct" or r["hit"] is False]
    lines += ["## 오답·부분·근거 누락", "", "| id | 판정 | 근거 | 거절 | 사유 |", "| --- | --- | --- | --- | --- |"]
    for r in bad:
        q = questions[r["id"]]
        gold = ", ".join(f"{d.split('-')[1][0]}{p}" for d, p in q["gold"]) or "-"
        got = ", ".join(f"{e['document_id'].split('-')[1][0]}{e['pdf_page']}" for e in r["evidence"][:5]) or "-"
        ev_txt = "-" if r["hit"] is None else ("맞음" if r["hit"] else f"틀림 ({got} / 정답 {gold})")
        reason = (r["reason"] or "").replace("|", "/").replace("\n", " ")
        lines.append(f"| {r['id']} | {LABEL[r['verdict']]} | {ev_txt} | {'예' if r['abstained'] else ''} | {reason} |")
    if missing:
        lines += ["", "결과 없음: " + ", ".join(missing)]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        args.out.with_suffix(".jsonl").write_text(
            "".join(json.dumps({k: r[k] for k in ("id", "verdict", "reason", "hit", "abstained", "seconds")},
                               ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"saved {args.out} (+ .jsonl)", file=sys.stderr)


if __name__ == "__main__":
    main()
