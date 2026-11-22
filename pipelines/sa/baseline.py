"""Run and score SA practice answers with the existing page index."""

import argparse
import hashlib
import json
import math
import unicodedata
from pathlib import Path
from time import perf_counter

from . import DATA_DIR, answer_from_results, search
from .generation import GenerationError


ARTIFACTS = Path(__file__).with_name("artifacts")
QUESTIONS = DATA_DIR.parent / "eval" / "practice-questions.jsonl"
ANSWER_KEY = ARTIFACTS / "answer_key.jsonl"
RUN = ARTIFACTS / "run_baseline.jsonl"
REPORT = ARTIFACTS / "score_baseline.md"
BM25_RUN = ARTIFACTS / "run_bm25.jsonl"
BM25_REPORT = ARTIFACTS / "score_bm25.md"
INDEX = DATA_DIR / ".indexes" / "sa" / "pages.json.gz"
MODEL = "gpt-6-luna"
PRICING_URL = "https://developers.openai.com/api/docs/models/gpt-6-luna#pricing"
# USD per 1M tokens as published on 2026-11-22.
INPUT_RATE = 0.10
CACHED_INPUT_RATE = 0.01
OUTPUT_RATE = 0.50


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    ids = {row["id"] for row in rows}
    if len(ids) != len(rows) or not rows:
        raise ValueError(f"{path.name}: expected non-empty records with unique IDs")
    return rows


def token_metrics(usage):
    if not isinstance(usage, dict):
        return {}
    input_tokens = usage.get("prompt_tokens")
    output_tokens = usage.get("completion_tokens")
    if any(type(count) is not int or count < 0 for count in (input_tokens, output_tokens)):
        return {}
    details = usage.get("prompt_tokens_details") or {}
    cached_tokens = details.get("cached_tokens", 0)
    if type(cached_tokens) is not int or not 0 <= cached_tokens <= input_tokens:
        cached_tokens = 0
    cost = (
        (input_tokens - cached_tokens) * INPUT_RATE
        + cached_tokens * CACHED_INPUT_RATE
        + output_tokens * OUTPUT_RATE
    ) / 1_000_000
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_tokens,
        "output_tokens": output_tokens,
        "estimated_cost_usd": round(cost, 9),
    }


def run_question(item, index_sha256, *, retriever="tfidf"):
    row = {
        "id": item["id"],
        "question": item["question"],
        "requested_model": MODEL,
        "response_model": None,
        "retriever": retriever,
        "index_sha256": index_sha256,
        "input_tokens": None,
        "cached_input_tokens": None,
        "output_tokens": None,
        "estimated_cost_usd": None,
        "status": "ok",
        "answer": "",
        "evidence": [],
        "abstained": None,
        "retrieved_chunk_ids": [],
    }

    def record_usage(usage, response_model):
        row.update(token_metrics(usage))
        if isinstance(response_model, str):
            row["response_model"] = response_model

    start = perf_counter()
    try:
        results = search(item["question"], retriever=retriever)
        row["retrieved_chunk_ids"] = [
            f"{hit['document_id']}#p{hit['pdf_page']}" for hit in results
        ]
    except (OSError, ValueError):
        row.update(status="search_error", error="sa: could not read the existing index")
    else:
        try:
            row.update(answer_from_results(
                item["question"], results, model_override=MODEL, on_usage=record_usage,
            ))
        except GenerationError as exc:
            row.update(status="generation_error", error=str(exc))
        except (OSError, ValueError):
            row.update(status="generation_error", error="sa: could not prepare or send the model request")
        if not results:
            row.update(token_metrics({"prompt_tokens": 0, "completion_tokens": 0}))
    row["latency_seconds"] = round(perf_counter() - start, 6)
    return row


def index_digest():
    with INDEX.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run_baseline(questions, *, retriever="tfidf", run_path=RUN):
    index_sha256 = index_digest()
    with run_path.open("x", encoding="utf-8", newline="\n") as stream:
        for item in questions:
            row = run_question(item, index_sha256, retriever=retriever)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(f"{row['id']}: {row['status']} ({row['latency_seconds']:.3f}s)", flush=True)


def page_ids(evidence):
    return {f"{item['document_id']}#p{item['pdf_page']}" for item in evidence}


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def grade(row, key):
    pages = page_ids(key["evidence"])
    hit = bool(pages.intersection(row["retrieved_chunk_ids"][:5])) if pages else None
    evidence = bool(pages.intersection(page_ids(row["evidence"]))) if pages else None
    expected_abstention = key["type"] == "abstain"
    completed = row["status"] == "ok"
    abstention = completed and row["abstained"] is expected_abstention
    keywords = key["must_include"]
    answer = normalized(row["answer"]) if completed and row["abstained"] is False else ""
    missed = [keyword for keyword in keywords if normalized(keyword) not in answer]
    correct = abstention and (expected_abstention or (evidence and not missed))
    return {
        "hit": hit,
        "evidence": evidence,
        "abstention": abstention,
        "keyword_hits": len(keywords) - len(missed),
        "keyword_count": len(keywords),
        "missed": missed,
        "correct": correct,
        "gold_pages": pages,
    }


def failure_reason(row, result):
    if row["status"] != "ok":
        reason = row.get("error", row["status"])
        if result["hit"] is False:
            targets = ", ".join(sorted(result["gold_pages"]))
            return f"실행 오류 ({reason}). 검색도 누락함. 정답 페이지 {targets}가 상위 5개에 없음."
        return f"실행 오류 ({reason}). 답변 평가 불가."
    if result["correct"]:
        return "—"
    if result["hit"] is False:
        targets = ", ".join(sorted(result["gold_pages"]))
        return f"검색이 못 찾음. 정답 페이지 {targets}가 상위 5개에 없음."
    if result["hit"] is None:
        return "근거 없음인데 거부하지 않음."
    problems = []
    if row["abstained"]:
        problems.append("답변을 거부함")
    if not result["evidence"]:
        problems.append("정답 페이지를 인용하지 않음")
    if result["missed"] and not row["abstained"]:
        problems.append("누락 키워드 " + ", ".join(result["missed"]))
    return "찾았는데 답을 잘못 씀. " + ", ".join(problems) + "."


def mark(value):
    if value is None:
        return "—"
    return "✓" if value else "✗"


def grade_rows(rows, key):
    by_id = {item["id"]: item for item in key}
    if any(row["id"] not in by_id for row in rows):
        raise ValueError("baseline contains question IDs missing from the answer key")
    return [grade(row, by_id[row["id"]]) for row in rows]


def score_summary(rows, graded):
    answerable = [result for result in graded if result["hit"] is not None]
    elapsed = sorted(row["latency_seconds"] for row in rows)
    measured = [row for row in rows if row["input_tokens"] is not None]
    usage = {
        field: sum(row[field] for row in measured)
        for field in ("input_tokens", "cached_input_tokens", "output_tokens", "estimated_cost_usd")
    }
    return {
        **usage,
        "completed": sum(row["status"] == "ok" for row in rows),
        "measured": len(measured),
        "retrieved": f"{sum(result['hit'] for result in answerable)}/{len(answerable)}",
        "passed": f"{sum(result['correct'] for result in graded)}/{len(rows)}",
        "evidence": f"{sum(result['evidence'] for result in answerable)}/{len(answerable)}",
        "abstention": f"{sum(result['abstention'] for result in graded)}/{len(rows)}",
        "keywords": f"{sum(result['keyword_hits'] for result in graded)}/{sum(result['keyword_count'] for result in graded)}",
        "elapsed": sum(elapsed),
        "p95": elapsed[math.ceil(0.95 * len(elapsed)) - 1],
    }


def score_report(rows, key, *, title="SA 3단계 기준 평가"):
    graded = grade_rows(rows, key)
    totals = score_summary(rows, graded)
    completed = totals["completed"]
    models = ", ".join(sorted({row["response_model"] for row in rows if row["response_model"]})) or "미확인"
    lines = [
        f"# {title}",
        "",
        f"- 요청 모델 `{MODEL}`, 응답 모델 `{models}`",
        f"- 질문 실행 {len(rows)}/{len(key)}개, 정상 응답 {completed}개",
        f"- 검색 Hit@5 {totals['retrieved']}",
    ]
    if completed:
        lines.extend([
            f"- 자동 통과 {totals['passed']}문항",
            f"- 근거 적중 {totals['evidence']}, 거부 판단 {totals['abstention']}",
            f"- 내용 키워드 합계 {totals['keywords']}",
        ])
    else:
        lines.append("- 답변·근거·거부 점수는 정상 응답이 없어 산정할 수 없습니다.")
    lines.append(
        f"- 응답 시간 합계 {totals['elapsed']:.3f}초, P95 {totals['p95']:.3f}초 (nearest-rank, 실행 {len(rows)}건)",
    )
    if not completed:
        lines.append("- 위 시간은 실패한 요청의 경과 시간입니다.")
    if totals["measured"]:
        lines.append(
            f"- 입력 {totals['input_tokens']:,} 토큰(캐시 {totals['cached_input_tokens']:,}), "
            f"출력 {totals['output_tokens']:,} 토큰, "
            f"전체 {totals['input_tokens'] + totals['output_tokens']:,} 토큰, "
            f"예상 비용 ${totals['estimated_cost_usd']:.6f} (사용량 기록 {totals['measured']}/{len(rows)}건)"
        )
    else:
        lines.append("- API 사용량이 반환되지 않아 토큰과 비용은 미확인입니다.")
    lines.extend([
        "",
        "| 문항 | 근거 | 내용 | 거부 판단 | 검색 Hit@5 | 시간(초) | 입력 | 출력 | 예상 비용(USD) | 원인 |",
        "|---|---|---|---|---|---:|---:|---:|---:|---|",
    ])
    for row, result in zip(rows, graded):
        has_answer = row["status"] == "ok"
        keywords = f"{result['keyword_hits']}/{result['keyword_count']}" if has_answer and result["keyword_count"] else "—"
        evidence = mark(result["evidence"]) if has_answer else "—"
        abstention = mark(result["abstention"]) if has_answer else "—"
        input_tokens = row["input_tokens"] if row["input_tokens"] is not None else "—"
        output_tokens = row["output_tokens"] if row["output_tokens"] is not None else "—"
        usd = row["estimated_cost_usd"]
        cost = f"${usd:.6f}" if usd is not None else "—"
        lines.append(
            f"| {row['id']} | {evidence} | {keywords} | {abstention} | "
            f"{mark(result['hit'])} | {row['latency_seconds']:.3f} | {input_tokens} | {output_tokens} | "
            f"{cost} | {failure_reason(row, result)} |"
        )
    lines.extend([
        "",
        "정답형은 근거 페이지 적중, 모든 키워드 충족, 답변 제공이 모두 맞으면 통과합니다. "
        "Q10은 거부 여부로 채점합니다. 내용은 대소문자와 공백을 정규화한 부분 문자열 일치입니다. "
        "의미가 같은 표현도 지정 키워드가 없으면 점수를 받지 못할 수 있습니다.",
        "",
        "응답 시간은 검색부터 모델 응답 검증까지 측정했습니다. "
        "예상 비용은 API가 보고한 토큰과 표준 가격을 사용했습니다. "
        f"100만 토큰당 입력 ${INPUT_RATE:.2f}, 캐시 입력 ${CACHED_INPUT_RATE:.2f}, "
        f"출력 ${OUTPUT_RATE:.2f}. [OpenAI 가격표]({PRICING_URL})",
    ])
    return "\n".join(lines) + "\n"


def validate_comparison_run(rows, questions, retriever, digest):
    if {row["id"]: row["question"] for row in rows} != {row["id"]: row["question"] for row in questions}:
        raise ValueError("Comparison runs must include the same complete practice questions")
    if any(
        row["index_sha256"] != digest
        or row["requested_model"] != MODEL
        or row.get("retriever", "tfidf") != retriever
        for row in rows
    ):
        raise ValueError(f"Unexpected index, requested model, or retriever in the {retriever} run")


def comparison_report(baseline, current, key):
    before = score_summary(baseline, grade_rows(baseline, key))
    after = score_summary(current, grade_rows(current, key))
    lines = [
        "# SA BM25 답변 평가",
        "",
        "| 지표 | 3단계 TF-IDF | BM25 + 모델 필터 |",
        "|---|---:|---:|",
    ]
    for label, field, spec, unit in (
        ("자동 통과", "passed", "", ""),
        ("근거 적중", "evidence", "", ""),
        ("필수 키워드", "keywords", "", ""),
        ("거부 판단", "abstention", "", ""),
        ("검색 Hit@5", "retrieved", "", ""),
        ("P95 시간", "p95", ".3f", "초"),
        ("입력 토큰", "input_tokens", ",", ""),
        ("출력 토큰", "output_tokens", ",", ""),
        ("예상 비용(USD)", "estimated_cost_usd", ".6f", ""),
    ):
        cells = [f"${totals[field]:{spec}}" if field == "estimated_cost_usd"
                 else f"{totals[field]:{spec}}{unit}" for totals in (before, after)]
        lines.append(f"| {label} | {' | '.join(cells)} |")
    lines.append(f"| 전체 토큰 | {before['input_tokens'] + before['output_tokens']:,} | "
                 f"{after['input_tokens'] + after['output_tokens']:,} |")
    lines.extend([
        "",
        f"두 실행에 같은 `{MODEL}`, 질문, 정답 키, 기존 PDF 인덱스와 상위 5개 근거 제한을 사용했습니다.",
        "각 실행의 첫 질문에는 메모리에서 검색 자료를 준비한 시간이 포함됩니다.",
        "",
    ])
    return "\n".join(lines) + "\n" + score_report(current, key, title="문항별 BM25 채점").replace("# ", "## ", 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score-only", action="store_true", help="score an existing run without API calls")
    parser.add_argument("--retriever", choices=("tfidf", "bm25"), default="tfidf")
    args = parser.parse_args()
    try:
        key = read_jsonl(ANSWER_KEY)
        questions = read_jsonl(QUESTIONS)
        if {item["id"] for item in questions} != {item["id"] for item in key}:
            raise ValueError("practice questions and answer key have different IDs")
        if args.retriever == "bm25":
            digest = index_digest()
            baseline = read_jsonl(RUN)
            validate_comparison_run(baseline, questions, "tfidf", digest)
            if not args.score_only:
                run_baseline(questions, retriever="bm25", run_path=BM25_RUN)
            current = read_jsonl(BM25_RUN)
            validate_comparison_run(current, questions, "bm25", digest)
            BM25_REPORT.write_text(comparison_report(baseline, current, key), encoding="utf-8")
        else:
            if not args.score_only:
                run_baseline(questions)
            REPORT.write_text(score_report(read_jsonl(RUN), key), encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
