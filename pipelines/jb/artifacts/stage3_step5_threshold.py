"""Stage 3 - Step 5: abstention threshold and answer checks for the jb pipeline.

Usage (repository root, after main.py --pipeline jb --build):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage3_step5_threshold.py            # distributions + rule
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage3_step5_threshold.py --check    # answer() checks

Default mode: runs pipelines.jb.run_search on the extended set (jb_eval.jsonl), collects the top-1
RRF score and the top-1 Vector cosine (filtered, as in answer()), prints both distributions split by
answerable / no-answer, and applies the fixed rule of docs/jb-stage3-retrieval-tasks.md section 3:
at most 1 answerable question rejected, then as many no-answer questions rejected as possible
(ties: fewer answerable rejections, then the lower threshold). Thresholds are midpoints between
neighbouring observed scores. Out-of-scope questions abstain by rule and carry no score.

--check: calls pipelines.jb.answer (current constants) on both question sets and reports the
abstention confusion matrix, evidence hits (exact page = evidence pdf_page equals a gold page;
range = gold page inside the parent's page range, parent_pdf_page..pdf_page_end), response-format checks
and latency.
Writes stage3_step5_threshold.md / stage3_step5_check.md next to this file.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

import pipelines.jb as jb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402

EXTENDED = HERE / "jb_eval.jsonl"
COMMON = HERE / "jb_questions.jsonl"
DEV = ROOT / "eval" / "dev-questions.jsonl"
SIGNALS = ("vector_top1", "rrf_top1")


def answerable(q):
    return q.get("answerable", bool(q.get("gold")))


def p95(values):
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return out


def choose(values_ans, values_no, auto_no):
    """Best threshold by the section-3 rule. Returns (threshold, rejected answerable, rejected no-answer)."""
    scores = sorted(set(values_ans + values_no))
    candidates = [0.0] + [(a + b) / 2 for a, b in zip(scores, scores[1:])] + [scores[-1] + 1e-6]
    best = None
    for t in candidates:
        fr = sum(v < t for v in values_ans)
        if fr > 1:
            continue
        nr = sum(v < t for v in values_no) + auto_no
        key = (-nr, fr, t)
        if best is None or key < best[0]:
            best = (key, t, fr, nr)
    return best[1], best[2], best[3]


def distributions(out_path):
    questions = rt.read_jsonl(EXTENDED)
    rows = []
    for q in questions:
        result = jb.run_search(q["question"])
        signal = result["signal"] or {}
        rows.append({"id": q["id"], "type": q.get("type", ""), "answerable": answerable(q),
                     "out_of_scope": bool(result["others"] and not result["targets"]),
                     "fallback": result["fallback"], **{s: signal.get(s) for s in SIGNALS}})
        if result["fallback"]:
            print(f"! {q['id']}: embedding failed, BM25 fallback ({result['record']['embedding']['error']})")
    lines = ["# Stage 3 - Step 5 거절 임계값: 1위 점수 분포", "",
             f"- 질문셋 `{EXTENDED.name}` {len(rows)}문항(답 있음 {sum(r['answerable'] for r in rows)}), "
             f"index_run_id `{jb.current_index().meta['index_run_id']}`",
             f"- 점수는 answer()와 같은 검색(검색기 `{jb.current_index().retriever}`, 모델 필터 on, 다중 모델 union): "
             "rrf_top1 = Hybrid 1위 RRF 점수(검색기가 hybrid일 때만), vector_top1 = 필터 안 Vector 1위 코사인",
             "- 범위 밖 모델 질문은 점수 없이 규칙으로 거절합니다.", ""]
    decisions = {}
    for s in SIGNALS:
        scored = [r for r in rows if not r["out_of_scope"] and r[s] is not None]
        ans = sorted(r[s] for r in scored if r["answerable"])
        no = sorted(r[s] for r in scored if not r["answerable"])
        if not ans or not no:  # e.g. rrf_top1 with the vector retriever
            continue
        auto_no = sum(1 for r in rows if r["out_of_scope"] and not r["answerable"])
        t, fr, nr = choose(ans, no, auto_no)
        decisions[s] = (t, fr, nr)
        lines += [f"## {s}", "",
                  f"- 답 있음 {len(ans)}: 최소 {ans[0]:.4f}, 하위 5개 {', '.join(f'{v:.4f}' for v in ans[:5])}, "
                  f"중앙값 {ans[len(ans) // 2]:.4f}, 최대 {ans[-1]:.4f}",
                  f"- 답 없음 {len(no)}(범위 밖 {auto_no} 제외): {', '.join(f'{v:.4f}' for v in no)}",
                  f"- 3절 규칙 결과: 임계값 {t:.4f} → 답 있음 부당 거절 {fr}, 답 없음 거절 {nr}/"
                  f"{len(no) + auto_no}(범위 밖 규칙 {auto_no} 포함)", ""]
    lines += ["## 질문별 점수 (점수 오름차순, vector_top1 기준)", ""]
    ordered = sorted(rows, key=lambda r: (r["vector_top1"] is None, r["vector_top1"] or 0))
    lines += table(["질문", "유형", "답", "vector_top1", "rrf_top1", "비고"],
                   [[r["id"], r["type"], "있음" if r["answerable"] else "없음",
                     "-" if r["vector_top1"] is None else f"{r['vector_top1']:.4f}",
                     "-" if r["rrf_top1"] is None else f"{r['rrf_top1']:.4f}",
                     "범위 밖" if r["out_of_scope"] else ("BM25 대체" if r["fallback"] else "")] for r in ordered])
    text = "\n".join(lines) + "\n"
    out_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"saved {out_path}")


def check(out_path):
    captured = []
    original = jb.write_log

    def capture(record):
        captured.append(record)
        original(record)

    jb.write_log = capture
    jb.current_index()  # load outside the timings
    lines = ["# Stage 3 - Step 5 answer() 점검", "",
             f"- index_run_id `{jb.current_index().meta['index_run_id']}`, 거절 신호 `{jb.ABSTAIN_SIGNAL}` "
             f"< {jb.ABSTAIN_THRESHOLD}", ""]
    for path in (DEV, COMMON, EXTENDED):
        questions = rt.read_jsonl(path)
        rows, latencies, sizes, problems = [], [], [], []
        for q in questions:
            start = time.perf_counter()
            response = jb.answer(q["question"])
            latencies.append(time.perf_counter() - start)
            record = captured[-1]
            body = json.dumps(response, ensure_ascii=False).encode("utf-8")
            sizes.append(len(body))
            if not response["answer"].strip():
                problems.append(f"{q['id']}: empty answer")
            if len(response["evidence"]) > 5 or len(response["retrieved_chunk_ids"]) > 20:
                problems.append(f"{q['id']}: too many evidence / ids")
            if any(not isinstance(e["pdf_page"], int) for e in response["evidence"]):
                problems.append(f"{q['id']}: non-integer pdf_page")
            gold = q.get("gold") or []
            exact = next((r for r, e in enumerate(response["evidence"], 1)
                          if any(e["document_id"] == g["document_id"] and e["pdf_page"] == g["pdf_page"]
                                 for g in gold)), None)
            ranged = next((r for r, e in enumerate(record["evidence"], 1)
                           if any(e["document_id"] == g["document_id"]
                                  and e.get("parent_pdf_page", e["pdf_page"]) <= g["pdf_page"] <= e["pdf_page_end"]
                                  for g in gold)), None)
            rows.append({"id": q["id"], "answerable": answerable(q), "abstained": response["abstained"],
                         "reason": record["abstain"]["reason"], "kind": record["answer_kind"],
                         "exact": exact, "range": ranged, "fallback": record["embedding"]["fallback"],
                         "value": record["abstain"]["value"], "answer": response["answer"]})
        ans = [r for r in rows if r["answerable"]]
        no = [r for r in rows if not r["answerable"]]
        lines += [f"## `{path.name}` ({len(rows)}문항, 답 있음 {len(ans)})", "",
                  "| | 거절 | 응답 |", "|---|---|---|",
                  f"| 답 있음 | {sum(r['abstained'] for r in ans)} | {sum(not r['abstained'] for r in ans)} |",
                  f"| 답 없음 | {sum(r['abstained'] for r in no)} | {sum(not r['abstained'] for r in no)} |", "",
                  f"- evidence 적중(답 있음, 상위 5개): 정확한 쪽 {sum(r['exact'] is not None for r in ans)}/{len(ans)}, "
                  f"부모 쪽 범위 {sum(r['range'] is not None for r in ans)}/{len(ans)}",
                  f"- 지연(answer 전체, 질문 임베딩 포함): 중앙값 {sorted(latencies)[len(latencies) // 2]:.3f}s, "
                  f"P95 {p95(latencies):.3f}s, 최대 {max(latencies):.3f}s",
                  f"- 응답 크기(JSON): 최대 {max(sizes):,} B · BM25 대체 {sum(bool(r['fallback']) for r in rows)}건",
                  f"- 형식 문제: {'; '.join(problems) or '없음'}", ""]
        lines += table(["질문", "답", "거절", "사유", "답변 종류", "신호 값", "정확 쪽 순위", "범위 순위"],
                       [[r["id"], "있음" if r["answerable"] else "없음", "예" if r["abstained"] else "",
                         r["reason"] or "", r["kind"], "-" if r["value"] is None else f"{r['value']:.4f}",
                         r["exact"] or "-", r["range"] or "-"] for r in rows])
        lines.append("")
    text = "\n".join(lines) + "\n"
    out_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"saved {out_path}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--prefix", default="stage3_step5",
                        help="output name prefix: {prefix}_check.md / {prefix}_threshold.md next to this file")
    args = parser.parse_args()
    if args.check:
        check(HERE / f"{args.prefix}_check.md")
    else:
        distributions(HERE / f"{args.prefix}_threshold.md")


if __name__ == "__main__":
    main()
