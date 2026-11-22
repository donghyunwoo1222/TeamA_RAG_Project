"""Compare search rankings on the fixed SA page index without generating answers."""

import argparse
import base64
import binascii
import hashlib
import json
import math
import os
import sqlite3
import struct
import time
from collections import Counter, defaultdict
from contextlib import closing
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import MODEL, QUIET_MODE, load_index, terms
from .baseline import ANSWER_KEY, ARTIFACTS, INDEX, QUESTIONS, page_ids, read_jsonl
from .generation import local_settings


CACHE = INDEX.with_name("retrieval_embeddings.sqlite3")
REPORT = ARTIFACTS / "retrieval_compare.md"
EMBED_MODEL = "text-embedding-3-small"
EMBED_URL = "https://api.openai.com/v1/embeddings"
PRICING_URL = "https://developers.openai.com/api/docs/models/text-embedding-3-small#pricing"
INPUT_RATE = 0.02 / 1_000_000
VECTOR = struct.Struct("<1536f")
BATCH_SIZE = 64
METHODS = ("TF-IDF", "BM25", "벡터", "Hybrid (RRF)")


def search_query(question):
    if QUIET_MODE.search(question):
        return question + " 인쇄 소음 감소 정숙 모드 저소음 모드 인쇄 속도 설정"
    return question


def tfidf_ranking(index, query_terms):
    # Match the production scorer and its tie ordering, then retain the full ranking.
    scores = Counter()
    for term, count in query_terms.items():
        if term in index["idf"]:
            weight = (1 + math.log(count)) * index["idf"][term]
            for page, document_weight in index["postings"][term]:
                scores[page] += weight * document_weight
    return [page for page, _ in scores.most_common()]


def bm25_weights(chunks):
    counts = [terms(chunk["text"]) for chunk in chunks]
    lengths = [sum(vector.values()) for vector in counts]
    average_length = sum(lengths) / len(lengths)
    frequencies = Counter(term for vector in counts for term in vector)
    postings = defaultdict(list)
    k1, b = 1.2, 0.75
    for page, (vector, length) in enumerate(zip(counts, lengths)):
        length_factor = k1 * (1 - b + b * length / average_length)
        for term, count in vector.items():
            df = frequencies[term]
            idf = math.log1p((len(chunks) - df + 0.5) / (df + 0.5))
            weight = idf * (count * (k1 + 1)) / (count + length_factor)
            postings[term].append((page, weight))
    return postings


def bm25_ranking(postings, query_terms):
    scores = Counter()
    for term in query_terms:
        for page, weight in postings.get(term, ()):
            scores[page] += weight
    return [page for page, _ in scores.most_common()]


def vector_ranking(pages, query):
    # Embeddings are L2-normalized when loaded, so dot product is cosine similarity.
    return sorted(range(len(pages)), key=lambda page: -math.sumprod(query, pages[page]))


def rrf_ranking(*rankings):
    scores = Counter()
    for ranking in rankings:
        for rank, page in enumerate(ranking, 1):
            scores[page] += 1 / (60 + rank)
    return [page for page, _ in scores.most_common()]


def model_priority(ranking, query_models, page_models):
    return sorted(ranking, key=lambda page: not query_models.intersection(page_models[page]))


def fetch_batch(texts, key):
    request = Request(
        EMBED_URL,
        data=json.dumps({
            "model": EMBED_MODEL,
            "input": texts,
            "encoding_format": "base64",
        }, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    request.add_unredirected_header("Authorization", f"Bearer {key}")
    for attempt in range(3):
        try:
            with urlopen(request, timeout=45) as response:
                payload = json.load(response)
            break
        except HTTPError as exc:
            if attempt == 2 or exc.code not in {429, 500, 502, 503, 504}:
                raise RuntimeError(f"OpenAI embedding API returned HTTP {exc.code}") from None
        except (URLError, OSError):
            if attempt == 2:
                raise RuntimeError("OpenAI embedding API could not be reached") from None
        except (ValueError, UnicodeError):
            raise RuntimeError("OpenAI embedding API returned invalid JSON") from None
        time.sleep(2 ** attempt)

    try:
        rows = sorted(payload["data"], key=lambda row: row["index"])
        if payload["model"] != EMBED_MODEL or [row["index"] for row in rows] != list(range(len(texts))):
            raise ValueError
        vectors = [base64.b64decode(row["embedding"], validate=True) for row in rows]
        tokens = payload["usage"]["total_tokens"]
        if any(len(vector) != VECTOR.size for vector in vectors) or type(tokens) is not int or tokens <= 0:
            raise ValueError
        return b"".join(vectors), tokens
    except (KeyError, TypeError, ValueError, binascii.Error):
        raise RuntimeError("OpenAI embedding API returned incomplete vectors or usage") from None


def normalized_vector(values):
    norm = math.sqrt(math.sumprod(values, values))
    if norm <= 0 or not math.isfinite(norm):
        raise ValueError("Invalid embedding norm")
    return tuple(value / norm for value in values)


def load_vectors(cache, label, texts, key):
    # Each completed batch survives interruption and can be reused on the next run.
    vectors = []
    used_tokens = new_tokens = 0
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]
        digest = hashlib.sha256(json.dumps(batch, ensure_ascii=False).encode("utf-8")).hexdigest()
        cached = cache.execute(
            "SELECT vectors, tokens FROM batches WHERE model = ? AND scope = ? AND digest = ?",
            (EMBED_MODEL, label, digest),
        ).fetchone()
        raw, tokens = cached if cached is not None else fetch_and_save(cache, label, digest, batch, key)
        batch_vectors = [normalized_vector(values) for values in VECTOR.iter_unpack(raw)]
        if len(batch_vectors) != len(batch):
            raise ValueError(f"Unexpected number of cached vectors for {label}")
        vectors.extend(batch_vectors)
        used_tokens += tokens
        if cached is None:
            new_tokens += tokens
            print(f"{label} {min(start + BATCH_SIZE, len(texts))}/{len(texts)} ({tokens:,} tokens)", flush=True)
    return vectors, used_tokens, new_tokens


def fetch_and_save(cache, label, digest, batch, key):
    if not key:
        raise RuntimeError(f"No cached embeddings for {label}; enable the API or check the local key")
    raw, tokens = fetch_batch(batch, key)
    with cache:
        cache.execute(
            "INSERT OR IGNORE INTO batches VALUES (?, ?, ?, ?, ?)",
            (EMBED_MODEL, label, digest, raw, tokens),
        )
    return raw, tokens


def evaluate(index, questions, page_vectors, query_vectors):
    chunks = index["chunks"]
    keys = [f"{chunk['document_id']}#p{chunk['pdf_page']}" for chunk in chunks]
    page_models = [{m.upper() for m in MODEL.findall(chunk["text"])} for chunk in chunks]
    postings = bm25_weights(chunks)
    configurations = {(method, priority): {} for method in METHODS for priority in (False, True)}
    for question, query_vector in zip(questions, query_vectors, strict=True):
        query_terms = terms(search_query(question["question"]))
        query_models = {m.upper() for m in MODEL.findall(question["question"])}
        tfidf = tfidf_ranking(index, query_terms)
        bm25 = bm25_ranking(postings, query_terms)
        vector = vector_ranking(page_vectors, query_vector)
        for method, ranking in zip(METHODS, (tfidf, bm25, vector, rrf_ranking(bm25, vector)), strict=True):
            configurations[method, False][question["id"]] = [keys[page] for page in ranking]
            preferred = model_priority(ranking, query_models, page_models)
            configurations[method, True][question["id"]] = [keys[page] for page in preferred]
    return configurations


def make_report(configurations, gold, corpus_sha, page_count, usage):
    ranked = {}
    for config, results in configurations.items():
        ranked[config] = {}
        for question, pages in gold.items():
            positions = {page: rank for rank, page in enumerate(results[question], 1)}
            ranked[config][question] = {page: positions.get(page) for page in pages}

    lines = [
        "# SA 검색 비교 실험",
        "",
        f"- 기존 인덱스의 PDF {page_count:,}쪽과 팀 연습 질문 {len(gold)}개를 사용했습니다. 인덱스 SHA-256은 `{corpus_sha}`입니다.",
        "- 정답 페이지가 있는 9문항을 Hit@5와 Hit@10의 분모로 사용했습니다. Q10은 정답 페이지가 없어 순위를 채점하지 않았습니다.",
        "- Hit@K는 검색 결과 상위 K개 중 정답 PDF 페이지를 하나라도 찾은 문항 수입니다. Q02는 잉크젯 PDF 459·64쪽, Q08은 레이저 PDF 120·627쪽 중 하나면 적중입니다.",
        "- 모든 방식에 같은 페이지 텍스트와 질문을 사용했습니다. Q01에는 기존 TF-IDF의 검색어 확장을 공통 적용했습니다.",
        "- 모델 필터는 질문에 나온 모델명 중 하나라도 본문에 적힌 페이지를 먼저 배치합니다. 두 그룹 안에서는 검색 점수 순서를 유지합니다.",
        "- BM25는 기존 한국어 토큰화와 k1=1.2, b=0.75를 사용했습니다. 벡터는 코사인 유사도, Hybrid는 BM25와 벡터 순위에 동일 가중치의 RRF(k=60)를 적용했습니다.",
        "",
        "## 전체 검색 점수",
        "",
        "| 방식 | 모델 필터 | Hit@5 | Hit@10 |",
        "|---|---|---:|---:|",
    ]
    denominator = sum(bool(pages) for pages in gold.values())
    for (method, priority), results in ranked.items():
        ranks = [min((rank for rank in pages.values() if rank is not None), default=math.inf)
                 for pages in results.values() if pages]
        lines.append(f"| {method} | {'켬' if priority else '끔'} | "
                     f"{sum(rank <= 5 for rank in ranks)}/{denominator} | "
                     f"{sum(rank <= 10 for rank in ranks)}/{denominator} |")

    for title, ids in (
        ("Q06·Q08·Q09 정답 페이지 순위", ["Q06", "Q08", "Q09"]),
        ("전체 문항별 정답 페이지 순위", list(gold)),
    ):
        lines.extend(["", f"## {title}", "", "| 문항 | 정답 PDF 쪽 | "
                      + " | ".join(f"{m} {'켬' if p else '끔'}" for m, p in ranked) + " |",
                      "|---|---|" + "---:|" * len(ranked)])
        for question in ids:
            for page in sorted(gold[question]) or ["—"]:
                cells = [str(results[question].get(page) or ("미검색" if gold[question] else "—"))
                         for results in ranked.values()]
                lines.append(f"| {question} | `{page}` | " + " | ".join(cells) + " |")

    lines.extend([
        "",
        "## 임베딩 비용",
        "",
        f"`{EMBED_MODEL}`의 API 보고 사용량과 표준 단가(100만 토큰당 $0.02)를 사용했습니다. "
        f"[OpenAI 모델 가격표]({PRICING_URL})",
        "",
        "| 항목 | 전체 입력 토큰 | 전체 임베딩 예상 비용 | 이번 실행 API 토큰 | 이번 실행 예상 비용 |",
        "|---|---:|---:|---:|---:|",
    ])
    for label, tokens, new_tokens in [*usage, ("합계", sum(row[1] for row in usage), sum(row[2] for row in usage))]:
        lines.append(f"| {label} | {tokens:,} | ${tokens * INPUT_RATE:.8f} | "
                     f"{new_tokens:,} | ${new_tokens * INPUT_RATE:.8f} |")
    lines.extend(["", "벡터와 Hybrid는 같은 임베딩을 사용합니다. 생성 모델 호출은 0회입니다.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-only", action="store_true", help="Fail if any embedding is absent from the cache.")
    args = parser.parse_args()
    questions = read_jsonl(QUESTIONS)
    answer_key = read_jsonl(ANSWER_KEY)
    gold = {row["id"]: page_ids(row["evidence"]) for row in answer_key}
    question_ids = {row["id"] for row in questions}
    if not questions or len(questions) != len(answer_key) or len(question_ids) != len(questions) or question_ids != set(gold):
        raise ValueError("Question and answer-key IDs differ")

    with INDEX.open("rb") as stream:
        corpus_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    index = load_index(INDEX, INDEX.stat().st_mtime_ns)
    chunks = index["chunks"]
    if not set().union(*gold.values()) <= page_ids(chunks):
        raise ValueError("An answer-key page is absent from the index")
    key = "" if args.cache_only else local_settings().get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
    with closing(sqlite3.connect(CACHE)) as cache:
        cache.execute("""
            CREATE TABLE IF NOT EXISTS batches (
                model TEXT NOT NULL, scope TEXT NOT NULL, digest TEXT NOT NULL,
                vectors BLOB NOT NULL, tokens INTEGER NOT NULL,
                PRIMARY KEY (model, scope, digest)
            )
        """)
        page_vectors, page_tokens, new_page_tokens = load_vectors(cache, "pages", [chunk["text"] for chunk in chunks], key)
        query_vectors, query_tokens, new_query_tokens = load_vectors(
            cache, "questions", [search_query(question["question"]) for question in questions], key,
        )
    configurations = evaluate(index, questions, page_vectors, query_vectors)
    usage = [("PDF 페이지", page_tokens, new_page_tokens), ("연습 질문", query_tokens, new_query_tokens)]
    REPORT.write_text(make_report(configurations, gold, corpus_sha, len(chunks), usage), encoding="utf-8")
    print(f"Saved {REPORT.name}", flush=True)


if __name__ == "__main__":
    main()
