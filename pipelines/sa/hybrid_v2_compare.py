"""Compare v2 page BM25 with the opt-in v2 hybrid (BM25 + text-embedding-3-small RRF).

Both retrievers use the same v2 index, model filter and SA_VALIDATED_CONTEXT
merge, so the only difference is the vector ranking.

    python -m pipelines.sa.hybrid_v2_compare            # search only, no generation
    python -m pipelines.sa.hybrid_v2_compare --generate # also answer every question twice

Search mode embeds each question once (cached in embeddings_v2.sqlite3, scope
questions_v2). Generate mode calls answer() exactly like the server, so every
hybrid question makes a real embedding request whose tokens are recorded.
Answer keys are read only for scoring.
"""

import argparse
import json
import math
import os
import re
from contextlib import closing
from pathlib import Path
from time import perf_counter

os.environ["SA_DATASET_VERSION"] = "v2"

from . import DATA_DIR, answer, search  # noqa: E402
from .embed_v2 import INPUT_RATE_PER_MILLION, cache_path, open_cache  # noqa: E402
from .generation import local_settings, require_official_models  # noqa: E402
from .hybrid import BATCH_SIZE, EMBED_MODEL, VECTOR, batch_digest, embed_batch, normalized_vector  # noqa: E402
from .retrieval import search_query  # noqa: E402

ROOT = DATA_DIR.parent
SA = Path(__file__).parent
ARTIFACTS = SA / "artifacts" / "hybrid_v2"
QUESTION_SCOPE = "questions_v2"
RETRIEVERS = ("bm25", "hybrid")
GENERATION_INPUT_RATE = 0.10  # gpt-6-luna, USD per 1M tokens (baseline.py)
GENERATION_OUTPUT_RATE = 0.50

# (set name, question file, answer file, tuning note). Sets whose files are absent are skipped.
SETS = (
    ("연습", "eval/practice-questions.jsonl", "pipelines/sa/artifacts/answer_key.jsonl", "기존"),
    ("공개DEV", "pipelines/sa/dev_questions.jsonl", None, "기존"),
    ("NEW", "pipelines/sa/artifacts/new_dev_holdout.jsonl", None, "기존"),
    ("CLAUDE", "pipelines/sa/artifacts/adf_pilot/claude_holdout.jsonl", None, "기존"),
    ("HOLD20", "pipelines/sa/artifacts/holdout20.jsonl", None, "기존(튜닝에 사용)"),
    ("NEW30", "pipelines/sa/artifacts/new30_questions.jsonl", "pipelines/sa/artifacts/new30_answer_key.jsonl", "처음 보는 문제"),
)


def read_jsonl(path):
    with open(path, encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load_sets(root=ROOT):
    rows, skipped = [], []
    for name, question_file, key_file, note in SETS:
        question_path = root / question_file
        key_path = root / (key_file or question_file)
        if not question_path.is_file() or not key_path.is_file():
            skipped.append(name)
            continue
        keys = {row["id"]: row for row in read_jsonl(key_path)}
        for row in read_jsonl(question_path):
            key = keys[row["id"]]
            kind = key.get("type", "answer")
            if kind not in {"answer", "abstain"}:
                raise ValueError(f"{name} {row['id']}: unknown type {kind}")
            rows.append({
                "set": name, "note": note, "id": row["id"], "question": row["question"],
                "type": kind,
                "gold": sorted({(e["document_id"], e["pdf_page"]) for e in key.get("evidence", [])}),
                "must_include": key.get("must_include", []),
            })
    return rows, skipped


def question_vectors(rows, api_key):
    """Embed the search query of every question once, reusing cached batches."""
    texts = [search_query(row["question"]) for row in rows]
    vectors, new_tokens, cached_tokens, calls = [], 0, 0, 0
    with closing(open_cache(cache_path(DATA_DIR))) as cache:
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start + BATCH_SIZE]
            digest = batch_digest(batch)
            found = cache.execute(
                "SELECT vectors, tokens FROM batches WHERE model = ? AND scope = ? AND digest = ?",
                (EMBED_MODEL, QUESTION_SCOPE, digest),
            ).fetchone()
            if found is None:
                if not api_key:
                    raise SystemExit("sa: OPENAI_API_KEY is required to embed the questions")
                raw, tokens = embed_batch(batch, api_key)
                calls += 1
                new_tokens += tokens
                with cache:
                    cache.execute("INSERT OR REPLACE INTO batches VALUES (?, ?, ?, ?, ?)",
                                  (EMBED_MODEL, QUESTION_SCOPE, digest, raw, tokens))
            else:
                raw, tokens = found
                cached_tokens += tokens
            vectors.extend(normalized_vector(values) for values in VECTOR.iter_unpack(raw))
    return vectors, {"api_calls": calls, "api_tokens_this_run": new_tokens, "cached_tokens": cached_tokens}


def source_pages(items):
    return {(item["document_id"], page)
            for item in items for page in item.get("source_pages", [item["pdf_page"]])}


def search_row(row, retriever, vector, validated):
    found = search(row["question"], retriever=retriever, limit=20,
                   query_vector=vector if retriever == "hybrid" else None)
    pages = [(item["document_id"], item["pdf_page"]) for item in found]
    final = found[:5]
    if validated:
        from .validated import search_validated
        final = search_validated(row["question"], found[:5])
    gold = set(map(tuple, row["gold"]))
    ranks = {page: pages.index(page) + 1 for page in gold if page in pages}
    final_pages = source_pages(final)
    return {
        "top5": [f"{d}#p{p}" for d, p in pages[:5]],
        "gold_ranks": {f"{d}#p{p}": ranks.get((d, p)) for d, p in sorted(gold)},
        "hit5": bool(gold & set(pages[:5])), "all5": bool(gold) and gold <= set(pages[:5]),
        "hit20": bool(gold & set(pages)),
        "context_hit": bool(gold & final_pages), "context_all": bool(gold) and gold <= final_pages,
    }


def normalized(text):
    return re.sub(r"\s+", "", text or "")


def grade(row, result):
    if row["type"] == "abstain":
        return {"passed": bool(result["abstained"]), "evidence_hit": None, "keywords": None}
    evidence = {(e["document_id"], e["pdf_page"]) for e in result.get("evidence", [])}
    gold = set(map(tuple, row["gold"]))
    answer_text = normalized(result.get("answer"))
    keywords = sum(normalized(word) in answer_text for word in row["must_include"])
    hit = bool(gold & evidence)
    return {
        "passed": not result["abstained"] and hit and keywords == len(row["must_include"]),
        "evidence_hit": hit, "keywords": [keywords, len(row["must_include"])],
    }


def generate_row(row, retriever):
    usage = {"input": 0, "output": 0, "embedding": 0, "embedding_calls": 0, "embedding_model": None}

    def on_usage(value, _model):
        usage["input"] += value["prompt_tokens"]
        usage["output"] += value["completion_tokens"]

    def on_embedding(value, model):
        usage["embedding"] += value["input_tokens"]
        usage["embedding_calls"] += 1
        usage["embedding_model"] = model

    started = perf_counter()
    try:
        result = answer(row["question"], retriever=retriever, on_usage=on_usage,
                        on_embedding_usage=on_embedding)
        error = None
    except (OSError, ValueError) as exc:  # record failures instead of hiding them
        result, error = {"answer": "", "evidence": [], "abstained": True, "usage": {}}, str(exc)
    seconds = perf_counter() - started
    return {"answer": result.get("answer"), "evidence": result.get("evidence", []),
            "abstained": result.get("abstained"), "response_usage": result.get("usage"),
            "error": error, "seconds": round(seconds, 3), "measured_usage": usage,
            **grade(row, result)}


def p95(values):
    values = sorted(values)
    return values[math.ceil(0.95 * len(values)) - 1] if values else 0.0


def summarize(records, retriever, generated):
    lines = []
    for scope in [None, *dict.fromkeys(record["row"]["set"] for record in records)]:
        chosen = [r for r in records if scope is None or r["row"]["set"] == scope]
        answerable = [r for r in chosen if r["row"]["type"] == "answer" and r["row"]["gold"]]
        search = [r["search"][retriever] for r in answerable]
        cells = [
            scope or "전체", str(len(chosen)),
            f"{sum(s['hit5'] for s in search)}/{len(search)}",
            f"{sum(s['all5'] for s in search)}/{len(search)}",
            f"{sum(s['hit20'] for s in search)}/{len(search)}",
            f"{sum(s['context_hit'] for s in search)}/{len(search)}",
        ]
        if generated:
            gen = [r["generate"][retriever] for r in chosen]
            abstain = [g for r, g in zip(chosen, gen) if r["row"]["type"] == "abstain"]
            cells += [
                f"{sum(g['passed'] for g in gen)}/{len(gen)}",
                f"{sum(bool(g['evidence_hit']) for g in gen if g['evidence_hit'] is not None)}/{len(answerable)}",
                f"{sum(g['passed'] for g in abstain)}/{len(abstain)}",
                f"{sum(bool(g['error']) for g in gen)}",
            ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def report(records, skipped, question_usage, generated, validated):
    lines = [
        "# v2 BM25 vs Hybrid 비교", "",
        "- 같은 v2 페이지 인덱스, 같은 모델 필터"
        + (", 같은 검증 청크 병합(SA_VALIDATED_CONTEXT=1)" if validated else "")
        + "를 쓰고 벡터 순위만 다르게 했습니다.",
        f"- Hybrid = BM25 순위와 `{EMBED_MODEL}` 코사인 순위를 RRF(k=60)로 합친 뒤 모델 필터를 적용합니다.",
        "- Hit@5·전부@5·Hit@20은 검색 페이지 기준, '최종 근거'는 생성에 실제로 보내는 묶음(검증 청크 병합 후) 기준입니다.",
        "- 정답 쪽이 있는 답변형 문항만 검색 점수의 분모에 넣었습니다.",
        f"- 질문 임베딩(검색 비교용): API 호출 {question_usage['api_calls']}회, 이번 실행 API 토큰 "
        f"{question_usage['api_tokens_this_run']:,}, 캐시 재사용 토큰 {question_usage['cached_tokens']:,}",
    ]
    if skipped:
        lines.append(f"- 파일이 없어 건너뛴 세트: {', '.join(skipped)}")
    header = "| 세트 | 문항 | Hit@5 | 전부@5 | Hit@20 | 최종 근거 Hit |"
    divider = "|---|---:|---:|---:|---:|---:|"
    if generated:
        header += " 자동 통과 | 근거 적중 | 보류 정답 | 오류 |"
        divider += "---:|---:|---:|---:|"
    for retriever in RETRIEVERS:
        lines += ["", f"## {retriever}", "", header, divider, *summarize(records, retriever, generated)]
    if generated:
        lines += ["", "## 토큰·시간", "", "| 방식 | 생성 입력 | 생성 출력 | 임베딩 호출 | 임베딩 토큰 | 예상 비용(USD) | P95(초) |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for retriever in RETRIEVERS:
            gen = [r["generate"][retriever] for r in records]
            tokens_in = sum(g["measured_usage"]["input"] for g in gen)
            tokens_out = sum(g["measured_usage"]["output"] for g in gen)
            embed = sum(g["measured_usage"]["embedding"] for g in gen)
            calls = sum(g["measured_usage"]["embedding_calls"] for g in gen)
            cost = (tokens_in * GENERATION_INPUT_RATE + tokens_out * GENERATION_OUTPUT_RATE
                    + embed * INPUT_RATE_PER_MILLION) / 1_000_000
            lines.append(f"| {retriever} | {tokens_in:,} | {tokens_out:,} | {calls} | {embed:,} | "
                         f"${cost:.6f} | {p95([g['seconds'] for g in gen]):.3f} |")
        lines += ["", "임베딩 호출 수와 토큰은 answer()가 받은 실제 API 응답의 usage 값입니다. "
                  "BM25 행의 임베딩 호출은 0이어야 합니다."]
    changed = [r for r in records if r["row"]["type"] == "answer" and r["row"]["gold"]
               and r["search"]["bm25"]["context_hit"] != r["search"]["hybrid"]["context_hit"]]
    lines += ["", "## 최종 근거 적중이 달라진 문항", "", "| 세트 | 문항 | BM25 | Hybrid | 정답 쪽 순위(BM25 → Hybrid) |",
              "|---|---|---|---|---|"]
    for r in changed:
        b, h = r["search"]["bm25"], r["search"]["hybrid"]
        ranks = "; ".join(f"{page} {b['gold_ranks'][page]}→{h['gold_ranks'][page]}" for page in b["gold_ranks"])
        lines.append(f"| {r['row']['set']} | {r['row']['id']} | {'O' if b['context_hit'] else 'X'} | "
                     f"{'O' if h['context_hit'] else 'X'} | {ranks} |")
    if not changed:
        lines.append("| - | 없음 | | | |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", action="store_true", help="answer every question with both retrievers")
    parser.add_argument("--no-validated", action="store_true", help="compare without SA_VALIDATED_CONTEXT")
    parser.add_argument("--only", help="comma-separated set names, e.g. NEW30")
    args = parser.parse_args()
    validated = not args.no_validated
    os.environ["SA_VALIDATED_CONTEXT"] = "1" if validated else "0"
    os.environ.pop("SA_SPEC_BOOST", None)
    os.environ.pop("SA_LLM_RERANK", None)

    settings = local_settings()
    require_official_models(settings)
    api_key = os.environ.get("OPENAI_API_KEY", settings.get("OPENAI_API_KEY", "")).strip()
    rows, skipped = load_sets()
    if args.only:
        wanted = {name.strip() for name in args.only.split(",")}
        rows = [row for row in rows if row["set"] in wanted]
    if not rows:
        raise SystemExit("sa: no questions to compare")

    vectors, question_usage = question_vectors(rows, api_key)
    records = []
    for row, vector in zip(rows, vectors, strict=True):
        record = {"row": row, "search": {r: search_row(row, r, vector, validated) for r in RETRIEVERS}}
        if args.generate:
            record["generate"] = {r: generate_row(row, r) for r in RETRIEVERS}
        records.append(record)
        print(f"{row['set']} {row['id']} done", flush=True)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    suffix = "_generate" if args.generate else "_search"
    (ARTIFACTS / f"compare{suffix}.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    path = ARTIFACTS / f"compare{suffix}.md"
    path.write_text(report(records, skipped, question_usage, args.generate, validated), encoding="utf-8")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
