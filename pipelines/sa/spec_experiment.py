"""Compare specification boosting and LLM page selection, then grade the winner."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

from . import answer, index_location, load_bm25, load_spec_pages, search
from .baseline import (
    ANSWER_KEY, ARTIFACTS, QUESTIONS, failure_reason, grade, index_digest, mark, page_ids,
    read_jsonl, score_summary, token_metrics,
)
from .generation import DEFAULT_MODEL, REQUEST_BUDGET, GenerationError
from .rerank import CANDIDATE_LIMIT, EVIDENCE_LIMIT, select_pages


METHODS = {
    "base": (False, False),
    "A": (True, False),
    "B": (False, True),
    "A+B": (True, True),
}
DEV = Path(__file__).with_name("dev_questions.jsonl")
PUBLIC_DEV = "https://github.com/GilbertMoon/ai-agent-practice/blob/main/rag-league/student/evaluation_practice.md"


def totals(usages):
    if not usages:
        return token_metrics({"prompt_tokens": 0, "completion_tokens": 0})
    return {field: sum(usage[field] for usage in usages) for field in usages[0]}


def chunk_ids(pages):
    return [f"{page['document_id']}#p{page['pdf_page']}" for page in pages]


def first_rank(ids, gold):
    return next((rank for rank, page in enumerate(ids, 1) if page in gold), None)


def compare_question(item, key, *, local_only):
    row = {"id": item["id"], "question": item["question"], "gold": sorted(page_ids(key["evidence"])), "methods": {}}
    candidates = {
        boost: search(item["question"], retriever="bm25", spec_boost=boost, limit=CANDIDATE_LIMIT)
        for boost in (False, True)
    }
    for name, (boost, rerank) in METHODS.items():
        if local_only and rerank:
            continue
        start = monotonic()
        usages = []
        pages = candidates[boost]
        if rerank:
            final, status = select_pages(
                item["question"], pages, deadline=start + REQUEST_BUDGET,
                on_usage=lambda usage, _: usages.append(token_metrics(usage)),
            )
        else:
            final, status = pages[:EVIDENCE_LIMIT], "lexical"
        top5 = chunk_ids(final)
        rank = first_rank(top5, row["gold"])
        row["methods"][name] = {
            "candidate_rank": first_rank(chunk_ids(pages), row["gold"]),
            "hit": bool(rank) if row["gold"] else None,
            "rank": rank,
            "top5": top5,
            "selection_status": status,
            "selection_seconds": round(monotonic() - start, 6),
            **totals(usages),
        }
    return row


def retrieval_report(rows, digest):
    names = list(rows[0]["methods"])
    groups = [rows[:10], rows[10:], rows]

    def hit_summary(group, name):
        hits = [row["methods"][name]["hit"] for row in group if row["gold"]]
        return f"{sum(hits)}/{len(hits)}"

    winner = max(names, key=lambda name: sum(row["methods"][name]["hit"] is True for row in rows))
    lines = [
        "# SA 검색 비교 · 사양 구역과 재순위",
        "",
        f"- 인덱스 SHA-256 `{digest}`",
        "- 기존은 BM25 + 모델 필터입니다. A는 사양 질문에서 사양 페이지의 BM25 점수에 1.75를 곱합니다.",
        "- B는 BM25 후보 20개에서 Luna가 5개를 고릅니다. A+B는 A를 적용한 후보를 사용합니다.",
        "- 두 평가셋의 보류 3문항은 Hit@5 분모에서 제외합니다. 동점이면 표에서 먼저 나오는 방식을 선택합니다.",
        f"- 선택된 조합은 **{winner}**입니다.",
        "",
        "| 방식 | 연습 Hit@5 | 공식 DEV Hit@5 | 합계 | 재순위 성공 | 대체 순위 사용 | 예상 검색 비용(USD) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in names:
        methods = [row["methods"][name] for row in rows]
        cells = " | ".join(hit_summary(group, name) for group in groups)
        selected = sum(result["selection_status"] == "selected" for result in methods)
        fallbacks = sum(result["selection_status"].startswith("fallback") for result in methods)
        cost = sum(result["estimated_cost_usd"] for result in methods)
        lines.append(f"| {name} | {cells} | {selected} | {fallbacks} | ${cost:.6f} |")
    lines.extend([
        "",
        "## 문항별 정답 페이지 순위",
        "",
        "각 칸은 최종 5개에서의 순위와 재순위 전 후보 20개에서의 순위입니다. `—`는 해당 범위에서 찾지 못했거나 보류 문항입니다.",
        "",
        "| 문항 | 정답 페이지 | " + " | ".join(names) + " |",
        "|---|---|" + "---:|" * len(names),
    ])
    for row in rows:
        cells = []
        for name in names:
            result = row["methods"][name]
            cells.append(f"{result['rank'] or '—'} / {result['candidate_rank'] or '—'}")
        lines.append(f"| {row['id']} | {', '.join(row['gold']) or '—'} | {' | '.join(cells)} |")
    lines.extend(["", f"[공식 DEV 문항과 근거]({PUBLIC_DEV})", ""])
    return winner, "\n".join(lines)


def answer_question(item, method):
    boost, rerank = METHODS[method]
    start = monotonic()
    usages = []
    row = {
        "id": item["id"], "question": item["question"], "method": method, "status": "ok",
        "response_model": None, "retrieved_chunk_ids": [], "answer": "", "evidence": [], "abstained": None,
    }
    try:
        result = answer(
            item["question"], retriever="bm25", spec_boost=boost, llm_rerank=rerank,
            on_usage=lambda usage, _: usages.append(token_metrics(usage)),
        )
        row.update(result, response_model=result["usage"]["model"])
    except GenerationError as exc:
        row.update(status="generation_error", error=str(exc))
    if usages or row["status"] == "ok":
        row.update(totals(usages))
    else:
        row.update(input_tokens=None, cached_input_tokens=None, output_tokens=None, estimated_cost_usd=None)
    row["latency_seconds"] = round(monotonic() - start, 6)
    return row


def answer_report(rows, keys, method, workers, digest):
    results = [grade(row, keys[row["id"]]) for row in rows]
    lines = [
        f"# SA {method} · 20문항 Luna 답변 채점",
        "",
        f"- 생성 모델 `{DEFAULT_MODEL}`, 인덱스 SHA-256 `{digest}`",
        "- 연습과 공식 DEV의 키워드·인용 페이지·보류 조건을 사용한 자동 채점입니다.",
        f"- 검색·재순위·생성을 포함한 응답 시간입니다. 동시 실행은 최대 {workers}건이며 P95는 nearest-rank입니다.",
        "- 사용량은 성공 응답에 기록된 API 값이며, 재순위를 사용한 조합은 그 사용량도 포함합니다.",
        "- 예상 비용은 100만 토큰당 입력 $0.10, 캐시 입력 $0.01, 출력 $0.50입니다. "
        "[OpenAI 가격표](https://developers.openai.com/api/docs/models/gpt-6-luna#pricing)",
        "",
        "| 문항 집합 | 통과 | Hit@5 | 근거 | 보류 판단 | P95(초) | 최대(초) | 입력 | 출력 | 합계 | 예상 비용(USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, group in (("팀 연습", slice(0, 10)), ("공식 DEV", slice(10, None)), ("전체", slice(None))):
        summary = score_summary(rows[group], results[group])
        longest = max(row["latency_seconds"] for row in rows[group])
        lines.append(
            f"| {name} | {summary['passed']} | {summary['retrieved']} | {summary['evidence']} | "
            f"{summary['abstention']} | {summary['p95']:.3f} | {longest:.3f} | {summary['input_tokens']:,} | "
            f"{summary['output_tokens']:,} | {summary['input_tokens'] + summary['output_tokens']:,} | "
            f"${summary['estimated_cost_usd']:.6f} |"
        )
    lines.extend([
        "",
        "| 문항 | 통과 | 근거 | 키워드 | 보류 판단 | Hit@5 | 초 | 입력 | 출력 | 예상 비용(USD) | 판정 사유 |",
        "|---|---|---|---:|---|---|---:|---:|---:|---:|---|",
    ])
    for row, result in zip(rows, results):
        cost = row["estimated_cost_usd"]
        cost_text = f"${cost:.6f}" if cost is not None else "—"
        lines.append(
            f"| {row['id']} | {mark(result['correct'])} | {mark(result['evidence'])} | "
            f"{result['keyword_hits']}/{result['keyword_count']} | {mark(result['abstention'])} | "
            f"{mark(result['hit'])} | {row['latency_seconds']:.3f} | {row['input_tokens']} | "
            f"{row['output_tokens']} | {cost_text} | {failure_reason(row, result)} |"
        )
    return "\n".join(lines) + "\n"


def run_rows(function, items, output, workers):
    with output.open("x", encoding="utf-8", newline="\n") as stream, ThreadPoolExecutor(workers) as pool:
        rows = []
        for row in pool.map(function, items):
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(row["id"], flush=True)
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--search-only", action="store_true")
    phase.add_argument("--answers-only", action="store_true", help="reuse the completed search comparison")
    phase.add_argument("--local-only", action="store_true", help="compare only lexical variants, without any API calls")
    parser.add_argument("--output", type=Path, default=ARTIFACTS / "spec_experiment")
    args = parser.parse_args()
    practice, practice_keys, dev = read_jsonl(QUESTIONS), read_jsonl(ANSWER_KEY), read_jsonl(DEV)
    if len(practice) != 10 or len(dev) != 10 or {row["id"] for row in practice} != {row["id"] for row in practice_keys}:
        parser.error("Expected ten practice questions with keys and ten public DEV questions")
    keys = {row["id"]: row for row in practice_keys + dev}
    items = practice + dev
    args.output.mkdir(parents=True, exist_ok=True)
    load_bm25(*index_location())
    load_spec_pages(*index_location())
    digest = index_digest()
    retrieval_path = args.output / "retrieval.jsonl"
    report_path = args.output / "retrieval.md"
    if args.answers_only:
        rows = read_jsonl(retrieval_path)
        if (
            [(row["id"], row["question"]) for row in rows] != [(item["id"], item["question"]) for item in items]
            or any(set(row["methods"]) != set(METHODS) for row in rows)
            or digest not in report_path.read_text(encoding="utf-8")
        ):
            parser.error("Saved search comparison must match all four methods, the questions, and the current index")
        winner, _ = retrieval_report(rows, digest)
    else:
        rows = run_rows(
            lambda item: compare_question(item, keys[item["id"]], local_only=args.local_only),
            items, retrieval_path, args.workers,
        )
        winner, report = retrieval_report(rows, digest)
        report_path.write_text(report, encoding="utf-8")
    print(f"Selected: {winner}", flush=True)
    if not args.search_only and not args.local_only:
        rows = run_rows(lambda item: answer_question(item, winner), items, args.output / "answers.jsonl", args.workers)
        (args.output / "scores.md").write_text(answer_report(rows, keys, winner, args.workers, digest), encoding="utf-8")


if __name__ == "__main__":
    main()
