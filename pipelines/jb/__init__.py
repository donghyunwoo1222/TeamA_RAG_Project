"""jb pipeline: chunk Vector retrieval (search A; Hybrid BM25 + Vector RRF selectable) over the D′ small
chunks, B parents as evidence.

Design: docs/jb-stage3-retrieval-tasks.md (Stage 3 - Step 5; defaults fixed in Step 7, see DEFAULTS). main.py calls build_index(data_dir) and
answer(question); responses follow the Team Agent API (docs/project-plan.md section 1).

- build_index   PDF SHA-256 check -> chunks.jsonl + chunks_B.jsonl (parse -> chunk only when missing)
                -> BM25 tokens + chunk embeddings -> data/.indexes/jb/chunk_index.npz (one file, written to
                a temp file and swapped in, so a failed build leaves the previous index)
- search        Vector (or Hybrid) ranking of the small chunks (model filter, union for multi-model questions)
- answer        evidence = top 5 parents, retrieved_chunk_ids = top 20 small chunks, quiet-mode extractive
                answer or one gpt-6-luna answer over the 5 parents (generate.py; guide sentence when the
                call fails), abstains for out-of-scope models, a low top-1 score or an LLM "no evidence";
                usage in every response; one log line per question in data/.logs/jb/retrieval.jsonl
"""

import gzip
import hashlib
import json
import re
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
MANUALS = {
    "MAN-INKJET-CVT830": "8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287",
    "MAN-LASER-CVL2508": "b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280",
}
MANUAL_LABELS = {"MAN-INKJET-CVT830": "잉크젯 설명서", "MAN-LASER-CVL2508": "레이저 설명서"}
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
MODEL_GROUP = re.compile(r"((?:DCP|MFC|HL)-[A-Z0-9]+(?:/\s*(?:DCP|MFC|HL)-[A-Z0-9]+)*)")
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)

# ---------------------------------------------------------------- configuration (stage-3 defaults, fixed in Step 7)
# The one place that fixes the stage-3 search configuration. Evidence: artifacts/stage3_summary.md.
#   chunking   D′ small chunks + B parents        Step 4 (Hybrid: D′−D −0.011 tie -> D′; B−D′ −0.017, no B return)
#   embedder   text-embedding-3-small (official evaluation forbids Gemini embeddings, docs/official-submission.md
#              section 4)                                                                    Preflight step 1
#   retriever  "hybrid" = search B: OpenAI extended-set MRR B 1:1 0.644 vs A vector 0.598 (−0.046, beyond 0.02)
#              -> B (Gemini Step 7 chose A 0.788 vs B 0.755)                                 Preflight step 1
#   hybrid     RRF k 60, 50 candidates per side, BM25:Vector 1:1 (1:2 0.638 / 2:1 0.633 within 0.02 -> plain
#              1:1), multi-model union                                                       Preflight step 1
#   rerank     off (search C not adopted with Gemini: best MRR 0.746 < B 0.755, needs +0.02)  Step 6
#   abstain    re-set for text-embedding-3-small (Gemini 0.736 no longer applies), see ABSTAIN_* below
#   Evidence: artifacts/compare_retrieval_openai.md, artifacts/preflight_step1_summary.md
# build_index records retriever / chunking / embedding / hybrid in the index meta, so the index_run_id changes
# with them; answer() reads them back from the index, not from here. BM25 stays in the index for the
# embedding-failure fallback.
RETRIEVERS = ("vector", "hybrid")
DEFAULTS = {
    "retriever": "hybrid",        # OpenAI: B 1:1 MRR 0.644 vs A 0.598 on the extended set (gap > 0.02 -> B)
    "chunking": "Dp",
    "embedder": "openai",
    "hybrid": {"k_rrf": 60, "candidates": 50, "weights": [1, 1], "multi_model": "union"},
    "rerank": None,               # e.g. {"model": retrieve.RERANK_MODEL, "top_n": 20, "input": "text"} to re-test C
    "abstain": {"signal": "rrf_top1", "threshold": 0.0261},  # extended + dev sets, 0 false rejections
}
CHUNKS_FILE = ARTIFACTS / "chunks.jsonl"        # D′ small chunks (chunk.DEFAULT_STRATEGY must equal CHUNKING)
PARENTS_FILE = ARTIFACTS / "chunks_B.jsonl"     # B parents (evidence unit)
RETRIEVER = DEFAULTS["retriever"]               # "vector" (search A) or "hybrid" (search B)
CHUNKING = DEFAULTS["chunking"]               # embedding cache slug: data/.indexes/jb/emb_{model}_Dp.npy
EMBEDDER = DEFAULTS["embedder"]                 # embed.make_embedder key: text-embedding-3-small, 1,536 dims
HYBRID = DEFAULTS["hybrid"]                     # = retrieve.STEP4_HYBRID
RERANK = DEFAULTS["rerank"]                     # None: answer() uses Hybrid order (search B)
SEARCH_K = 50                                   # ranked candidates kept (log, evidence, retrieved ids)
EVIDENCE_K = 5
MAX_RETRIEVED_IDS = 20
# Page reported for an evidence parent: "chunk_start" = pdf_page_start of its best-ranked small chunk (always
# inside the parent range), "parent_start" = the parent's pdf_page_start. Extended set exact-page hits 38 vs 36.
EVIDENCE_PAGE = "chunk_start"
QUERY_EMBED_RETRIES = 2                         # 2 s + 4 s backoff on 429/5xx/network
QUERY_EMBED_TIMEOUT_MS = 15_000                 # per call, so a question stays well inside 60 s
EMBED_FALLBACK = "bm25"                         # question embedding failed: answer from BM25 alone
INDEX_FORMAT = 1
INDEX_NAME = "chunk_index.npz"
INDEX_META_NAME = "chunk_index.json"            # human-readable copy of the meta; not read back
LOG_PATH = DATA_DIR / ".logs" / "jb" / "retrieval.jsonl"

# Abstention: top-1 Hybrid RRF score (text-embedding-3-small, 1:1, model-filtered) below the threshold -> abstain.
# Extended set alone gave 0.0281, but it rejected DEV-02 (0.0263) / DEV-06 (0.0271) on eval/dev-questions.jsonl.
# Extended + dev sets (54 answerable, 6 no-answer + T18 out of scope): 0.0261 = midpoint of N07 0.0259 / DEV-02
# 0.0263 -> 0 false rejections, only N07 rejected by score (artifacts/preflight_step1_summary.md section 3).
# Near-off safety net until stage-4 LLM abstention; re-tune there. (Gemini 0.736 retired.)
ABSTAIN_SIGNAL = DEFAULTS["abstain"]["signal"]
ABSTAIN_THRESHOLD = DEFAULTS["abstain"]["threshold"]

# Stage 4 (minimal): answers that pass the score / scope checks go to one gpt-6-luna call over the EVIDENCE_K
# parents (pipelines/jb/generate.py). The model abstains only when the core fact is on none of the pages
# (narrow abstention; re-tune after C with the retrieval-hit x LLM-abstain table). A failed call keeps the
# stage-3 guide sentence (never abstains because of an API error). The quiet-mode extractor stays LLM-free.
# False turns generation off (stage-3 behaviour).
GENERATION = True
ABSTAIN_TEXT = "설명서에서 이 질문에 답할 근거를 찾지 못했습니다."


def check_defaults():
    """Fail early when the module defaults drift from chunk.py / retrieve.py (they must describe one config)."""
    from pipelines.jb import chunk
    from pipelines.jb import retrieve as rt

    problems = []
    if RETRIEVER not in RETRIEVERS:
        problems.append(f"RETRIEVER {RETRIEVER!r} not in {RETRIEVERS}")
    if chunk.DEFAULT_STRATEGY != CHUNKING:
        problems.append(f"chunk.DEFAULT_STRATEGY {chunk.DEFAULT_STRATEGY!r} != CHUNKING {CHUNKING!r}")
    if {**rt.STEP4_HYBRID, "weights": list(rt.STEP4_HYBRID["weights"])} != HYBRID:
        problems.append(f"retrieve.STEP4_HYBRID {rt.STEP4_HYBRID} != HYBRID {HYBRID}")
    if RERANK is not None:
        problems.append("RERANK is set but answer() has no re-ranking step yet (search C not adopted)")
    if problems:
        raise ValueError("jb defaults disagree: " + "; ".join(problems))


def terms(text):
    """Stage-1 page TF-IDF terms; kept for the stage-2 comparison scripts (compare_chunks.py)."""
    from collections import Counter

    models = [model.upper() for model in MODEL.findall(text)]
    counts = Counter(models)
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        counts[word] += 1
        if len(word) > 2 and "가" <= word[0] <= "힣":
            counts.update(word[i : i + 2] for i in range(len(word) - 1))
    return counts


# ---------------------------------------------------------------- build

def sha256_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_pdfs(data_dir):
    for doc, digest in MANUALS.items():
        path = data_dir / f"{doc}.pdf"
        if sha256_file(path) != digest:
            raise ValueError(f"{path.name}: SHA-256 differs from BROTHER10-PUBLIC-v1")


def _write_then_swap(final, run):
    """run(tmp_out) writes tmp_out and <tmp stem>_excluded.jsonl; both are renamed over the final names
    only after run returns, so an interrupted parse/chunk never leaves a half-written file behind."""
    tmp = final.with_name(f"{final.stem}.building{final.suffix}")
    tmp_excluded = tmp.with_name(f"{tmp.stem}_excluded{tmp.suffix}")
    try:
        if run(tmp):
            raise ValueError(f"{final.name}: generation failed")
        tmp_excluded.replace(final.with_name(f"{final.stem}_excluded{final.suffix}"))
        tmp.replace(final)
    finally:
        tmp.unlink(missing_ok=True)
        tmp_excluded.unlink(missing_ok=True)


def ensure_chunks(data_dir):
    """Use chunks.jsonl + chunks_B.jsonl as they are; when either is missing make both (a matched pair)."""
    if CHUNKS_FILE.is_file() and PARENTS_FILE.is_file():
        print(f"jb: using existing {CHUNKS_FILE.name} and {PARENTS_FILE.name}")
        return
    from pipelines.jb import chunk, parse

    blocks, tables = ARTIFACTS / "blocks.jsonl", ARTIFACTS / "blocks_e2.jsonl"
    if not blocks.is_file():
        print(f"jb: {blocks.name} missing -> parse (stage-1 default)")
        _write_then_swap(blocks, lambda out: parse.main(["--data-dir", str(data_dir), "--out", str(out)]))
    if not tables.is_file():
        print(f"jb: {tables.name} missing -> parse --tables e2")
        _write_then_swap(tables, lambda out: parse.main(
            ["--tables", "e2", "--data-dir", str(data_dir), "--out", str(out)]))
    source = ["--blocks", str(blocks), "--tables-from", str(tables)]
    print(f"jb: chunk {chunk.DEFAULT_STRATEGY} -> {CHUNKS_FILE.name}, chunk B -> {PARENTS_FILE.name}")
    _write_then_swap(CHUNKS_FILE, lambda out: chunk.main(source + ["--out", str(out)]))
    _write_then_swap(PARENTS_FILE, lambda out: chunk.main(source + ["--strategy", "B", "--out", str(out)]))


def compact_chunk(chunk, with_text=False):
    keys = ("chunk_id", "document_id", "parent_chunk_id", "title", "section_path", "pdf_page_start",
            "pdf_page_end", "printed_page_start", "applicable_models", "tokens")
    record = {key: chunk.get(key) for key in keys}
    if with_text:
        record["text"] = chunk.get("text") or ""
    return record


def package_version(name):
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(name)
    except PackageNotFoundError:
        return None


def build_index(data_dir):
    import numpy as np

    from pipelines.jb import embed as emb
    from pipelines.jb import retrieve as rt

    data_dir = Path(data_dir)
    check_defaults()
    check_pdfs(data_dir)
    ensure_chunks(data_dir)
    chunks_sha, parents_sha = sha256_file(CHUNKS_FILE), sha256_file(PARENTS_FILE)
    print(f"jb: {CHUNKS_FILE.name} sha256 {chunks_sha}")
    print(f"jb: {PARENTS_FILE.name} sha256 {parents_sha}")
    chunks, parents = rt.load_chunks(CHUNKS_FILE, PARENTS_FILE)

    tokenizer, reason = rt.make_bm25_tokenizer()
    if tokenizer is None:
        raise ValueError(f"jb: BM25 unavailable: {reason}")
    start = time.perf_counter()
    tokens = [tokenizer(rt.index_text(c)) for c in chunks]
    print(f"jb: BM25 tokens for {len(chunks)} chunks in {time.perf_counter() - start:.1f}s")

    embedder, reason = emb.make_embedder(EMBEDDER)
    if embedder is None:
        raise ValueError(f"jb: embedding backend {EMBEDDER} unavailable: {reason}")
    index_dir = data_dir / ".indexes" / "jb"
    matrix, emb_meta, built = emb.load_or_build(embedder, chunks, CHUNKS_FILE, CHUNKING, cache_dir=index_dir)
    state = "embedded now" if built else f"cache reused ({emb_meta['created_at']})"
    print(f"jb: {embedder.name} {matrix.shape[0]}x{matrix.shape[1]}, {state}")

    config = {
        "format": INDEX_FORMAT,
        "retriever": RETRIEVER,
        "chunking": CHUNKING,
        "hybrid": HYBRID,
        "bm25": {"text": "embed_text", "tokenizer": "model codes + kiwipiepy NN*/VV*/VA*/SL/SN",
                 "kiwipiepy": package_version("kiwipiepy"), "rank_bm25": package_version("rank_bm25")},
        "embedding": {"key": EMBEDDER, "model": embedder.name, "dim": embedder.dim, "text_field": "embed_text",
                      "input_format": getattr(embedder, "input_format", None)},
    }
    run_source = json.dumps({"chunks_sha256": chunks_sha, "parents_sha256": parents_sha,
                             "embedding_model": embedder.name, "config": config}, sort_keys=True)
    used_parents = {rt.parent_of(c, parents)["chunk_id"] for c in chunks}
    meta = {
        "index_run_id": hashlib.sha256(run_source.encode("utf-8")).hexdigest()[:12],
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "chunks_file": CHUNKS_FILE.name,
        "chunks_sha256": chunks_sha,
        "parents_file": PARENTS_FILE.name,
        "parents_sha256": parents_sha,
        "chunks": len(chunks),
        "parents": len(used_parents),
        "embedding_cache": {k: emb_meta.get(k) for k in ("created_at", "build_seconds", "tokens", "cost_usd")},
        "config": config,
    }
    payload = {
        "meta": meta,
        "chunks": [compact_chunk(c) for c in chunks],
        "parents": {pid: compact_chunk(parents[pid], with_text=True) for pid in sorted(used_parents)},
        "bm25_tokens": tokens,
    }
    blob = gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0)

    path = index_dir / INDEX_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    # A failed build leaves the previous index available to readers.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".chunk_index-", suffix=".npz", delete=False) as stream:
        pending = Path(stream.name)
    try:
        with pending.open("wb") as stream:
            np.savez(stream, vectors=matrix.astype(np.float32), payload=np.frombuffer(blob, dtype=np.uint8))
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    meta_path = index_dir / INDEX_META_NAME
    meta_tmp = meta_path.with_name(f".{meta_path.name}.tmp")
    meta_tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    meta_tmp.replace(meta_path)
    load_index.cache_clear()
    size_mb = path.stat().st_size / 1e6
    print(f"jb: index_run_id {meta['index_run_id']}, {len(chunks)} chunks / {len(used_parents)} parents, "
          f"{size_mb:.1f} MB -> {path}")


# ---------------------------------------------------------------- index loading

class Index:
    def __init__(self, path, vectors, payload):
        from pipelines.jb import retrieve as rt

        self.path = path
        self.meta = payload["meta"]
        self.chunks = payload["chunks"]
        self.parents = payload["parents"]
        if len(vectors) != len(self.chunks):
            raise ValueError(f"{path}: {len(vectors)} vectors for {len(self.chunks)} chunks; rebuild the index")
        tokenizer, reason = rt.make_bm25_tokenizer()
        if tokenizer is None:
            raise ValueError(f"jb: BM25 unavailable: {reason}")
        hybrid = self.meta["config"]["hybrid"]
        self.bm25 = rt.BM25Retriever.from_tokens(payload["bm25_tokens"], tokenizer)
        self.vector = rt.VectorRetriever(vectors)
        self.hybrid = rt.HybridRetriever(self.bm25, self.vector, k_rrf=hybrid["k_rrf"],
                                         candidates=hybrid["candidates"], weights=hybrid["weights"])
        self.multi_model = hybrid["multi_model"]
        self.retriever = self.meta["config"].get("retriever", "hybrid")  # indexes built before Step 7: hybrid


def index_path():
    return DATA_DIR / ".indexes" / "jb" / INDEX_NAME


@lru_cache(maxsize=1)
def load_index(path, _modified_ns):
    import numpy as np

    with np.load(path, allow_pickle=False) as archive:
        vectors = archive["vectors"]
        payload = json.loads(gzip.decompress(archive["payload"].tobytes()))
    return Index(path, vectors, payload)


def current_index():
    path = index_path()
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Run python main.py --pipeline jb --build first.")
    return load_index(path, path.stat().st_mtime_ns)


@lru_cache(maxsize=2)
def _query_embedder(key):
    """Cached query embedder; raises RuntimeError (cached failures are not kept) when unavailable."""
    from pipelines.jb import embed as emb

    embedder, reason = emb.make_embedder(key, retries=QUERY_EMBED_RETRIES, timeout_ms=QUERY_EMBED_TIMEOUT_MS)
    if embedder is None:
        raise RuntimeError(reason)
    return embedder


def embed_question(index, question):
    """Return (vector or None, seconds, error text or None). Errors never carry key values."""
    start = time.perf_counter()
    try:
        vector = _query_embedder(index.meta["config"]["embedding"]["key"]).embed_query(question)
        return vector, time.perf_counter() - start, None
    except Exception as error:  # noqa: BLE001  API / network / missing key: fall back to BM25
        code = getattr(error, "code", None) or getattr(error, "status_code", None)
        text = f"{type(error).__name__}{f' {code}' if code else ''}: {error}"
        return None, time.perf_counter() - start, text[:300]


# ---------------------------------------------------------------- search

def run_search(question, request_id=None):
    """Run one search; return a dict with the index, ranking, abstention signal and the log record.
    (Not named `retrieve`: that would shadow the pipelines.jb.retrieve module.)"""
    from pipelines.jb import retrieve as rt

    started = time.perf_counter()
    index = current_index()
    chunks, parents = index.chunks, index.parents
    targets, others = rt.question_models(question)
    record = {
        "ts": datetime.now().isoformat(timespec="milliseconds"),
        "log_id": uuid.uuid4().hex,
        "request_id": request_id,
        "index_run_id": index.meta["index_run_id"],
        "question": question,
        "models": sorted(targets),
        "out_of_scope_models": sorted(others),
        "filter_applied": bool(targets),
        "retriever": index.retriever,
        "config": index.meta["config"]["hybrid"],
        "embedding": {"model": index.meta["config"]["embedding"]["model"], "ok": None, "error": None,
                      "fallback": None},
        "stages": {},
        "timings_ms": {},
    }
    result = {"index": index, "record": record, "targets": targets, "others": others, "ranked": [],
              "fallback": None, "signal": None}
    if others and not targets:
        record["timings_ms"]["total"] = round((time.perf_counter() - started) * 1000, 3)
        return result

    vector, seconds, error = embed_question(index, question)
    record["timings_ms"]["embed_query"] = round(seconds * 1000, 3)
    detail = {}
    if vector is not None and index.retriever == "vector":
        # Search A: one Vector search with the model filter (union mask for multi-model questions).
        record["embedding"]["ok"] = True
        ranked, seconds = rt.timed(index.vector.search, question, rt.model_mask(chunks, targets), SEARCH_K,
                                   query_vector=vector)
        rt.add_stage(record, "vector", ranked, chunks, seconds)
        top1 = ranked[0][1] if ranked else 0.0
        result["signal"] = {"vector_top1": top1}
    elif vector is not None:
        record["embedding"]["ok"] = True
        ranked = rt.search_question(index.hybrid, question, chunks, parents, targets, SEARCH_K, vector,
                                    index.multi_model, detail)
        rt.add_hybrid_detail(record, detail, chunks, keep=SEARCH_K)
        vector_hits = detail.get("stages", {}).get("vector") or []
        result["signal"] = {"vector_top1": vector_hits[0][1] if vector_hits else 0.0,
                            "rrf_top1": ranked[0][1] if ranked else 0.0}
    else:
        record["embedding"].update({"ok": False, "error": error, "fallback": EMBED_FALLBACK})
        result["fallback"] = EMBED_FALLBACK
        ranked, seconds = rt.timed(index.bm25.search, question, rt.model_mask(chunks, targets), SEARCH_K)
        rt.add_stage(record, "bm25", ranked, chunks, seconds)
        result["signal"] = {"bm25_top1": ranked[0][1] if ranked else 0.0}
    result["ranked"] = ranked
    record["signal"] = {k: round(float(v), 6) for k, v in result["signal"].items()}
    record["timings_ms"]["total"] = round((time.perf_counter() - started) * 1000, 3)
    return result


def search(question):
    """Ranking of the small chunks (index retriever, top SEARCH_K) as dicts, best first."""
    result = run_search(question)
    chunks = result["index"].chunks
    hits = []
    for rank, (i, score) in enumerate(result["ranked"], 1):
        chunk = chunks[i]
        hits.append({"rank": rank, "chunk_id": chunk["chunk_id"], "document_id": chunk["document_id"],
                     "pdf_page_start": chunk["pdf_page_start"], "pdf_page_end": chunk["pdf_page_end"],
                     "parent_chunk_id": chunk.get("parent_chunk_id") or chunk["chunk_id"],
                     "title": chunk["title"], "score": score})
    return hits


# ---------------------------------------------------------------- answer text

def quiet_mode_answer(text, model):
    # shortcut: extract this procedure from retrieved text; add support for other intents after Q01 validation.
    if not re.search(r"^인쇄 소음 감소\s*$", text, re.M):
        return None
    effect = re.search(r"(?:정숙|저소음) 모드를 켜면 인쇄 속도가[^.\n]+\.", text)
    if not effect:
        return None
    # Chunk text keeps a sub-step letter alone on its line when the PDF wraps it ("c.\n[Quiet Mode ...]").
    text = re.sub(r"^([a-z]\.)[ \t]*\n(?=\S)", r"\1 ", text, flags=re.M)

    for group in re.finditer(rf"^{MODEL_GROUP.pattern}[ \t]*\n((?:^\d+\..*\n|^[a-z]\..*\n)+)", text + "\n", re.M):
        models, steps = group.groups()
        if model not in MODEL.findall(models):
            continue
        first_button = re.search(r"^1\. (\S+?)(?:을|를) 누릅니다", steps, re.M)
        labels = re.findall(r"^[a-z]\. \[([^\]]+)\].*선택합니다", steps, re.M)
        if first_button and labels:
            labels = [label.split("(", 1)[-1].strip(" )") for label in labels]
            route = " → ".join([first_button[1], *labels])
            return f"{model}의 제어판에서 {route} 순서로 선택하세요. 각 항목에서 OK를 누릅니다. {effect[0]}"
    return None


def page_label(item, printed=True):
    if printed and item.get("printed_page") is not None:
        return f"{item['printed_page']}쪽, PDF {item['pdf_page']}쪽"
    return f"PDF {item['pdf_page']}쪽"


def guide_answer(evidence, parents):
    """Stage-3 answer: point at the top evidence (LLM answers come in stage 4)."""
    top = evidence[0]
    title = parents[top["parent_chunk_id"]]["title"]
    manual = MANUAL_LABELS.get(top["document_id"], top["document_id"])
    text = f"{manual} 「{title}」({page_label(top)})을 확인하세요."
    more = evidence[1:3]
    if more:
        text += " 함께 볼 곳: " + ", ".join(
            f"「{parents[e['parent_chunk_id']]['title']}」({page_label(e, printed=False)})" for e in more) + "."
    return text


def evidence_pages(candidates, chunks, parents):
    """Set each candidate's reported pdf_page / printed_page (EVIDENCE_PAGE), keep the parent start as
    parent_pdf_page, then keep the first EVIDENCE_K candidates on distinct (document_id, pdf_page)."""
    wanted = {item["chunk_id"] for item in candidates}
    by_id = {c["chunk_id"]: c for c in chunks if c["chunk_id"] in wanted}
    evidence, pages = [], set()
    for item in candidates:
        parent = parents[item["parent_chunk_id"]]
        source = by_id[item["chunk_id"]] if EVIDENCE_PAGE == "chunk_start" else parent
        item = {**item, "parent_pdf_page": parent.get("pdf_page_start"),
                "pdf_page": source.get("pdf_page_start"), "printed_page": source.get("printed_page_start")}
        key = (item["document_id"], item["pdf_page"])
        if key not in pages:
            pages.add(key)
            evidence.append(item)
            if len(evidence) == EVIDENCE_K:
                break
    return evidence


# ---------------------------------------------------------------- answer

_LOG_LOCK = threading.Lock()


def write_log(record):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, default=float) + "\n"
        with _LOG_LOCK, LOG_PATH.open("a", encoding="utf-8") as stream:
            stream.write(line)
    except OSError as error:  # a log failure must not fail the answer
        print(f"jb: retrieval log not written: {error}", file=sys.stderr)


def abstain_reason(result):
    if result["others"] and not result["targets"]:
        return "out_of_scope"
    if not result["ranked"]:
        return "no_candidates"
    signal = result["signal"] or {}
    if ABSTAIN_THRESHOLD is not None and ABSTAIN_SIGNAL in signal and signal[ABSTAIN_SIGNAL] < ABSTAIN_THRESHOLD:
        return "low_score"
    return None


def llm_answer(question, evidence, parents, targets, embedding_model, record):
    """One generation call over the evidence parents; None (and the error in the log) when it fails."""
    from pipelines.jb import generate as gen

    pages = []
    for pos, item in enumerate(evidence, 1):
        parent = parents[item["parent_chunk_id"]]
        pages.append({"key": f"E{pos}", "document_id": item["document_id"], "pdf_page": item["pdf_page"],
                      "title": parent.get("title"), "section_path": parent.get("section_path"),
                      "models": parent.get("applicable_models"), "text": parent.get("text")})
    try:
        generated = gen.manual_answer(question, pages, targets, embedding_model)
    except Exception as error:  # noqa: BLE001  API / timeout / bad output: keep the guide sentence
        code = getattr(error, "code", None) or getattr(error, "status_code", None)
        record["generation"] = {"ok": False, "error": f"{type(error).__name__}{f' {code}' if code else ''}: "
                                                      f"{str(error)[:200]}"}
        return None
    record["generation"] = {"ok": True, "api_model": generated["api_model"], "abstained": generated["abstained"],
                            "citations": generated["citations"]}
    record["timings_ms"]["generate"] = round(generated["seconds"] * 1000, 3)
    return generated


def answer(question, request_id=None):
    from pipelines.jb import retrieve as rt

    started = time.perf_counter()
    result = run_search(question, request_id)
    record, index = result["record"], result["index"]
    chunks, parents = index.chunks, index.parents
    # Parents deduplicated first (to_evidence), then a parent whose reported page is already listed is
    # skipped, so the 5 scored evidence slots hold 5 different pages.
    candidates, retrieved = rt.to_evidence(result["ranked"], chunks, parents, SEARCH_K, MAX_RETRIEVED_IDS)
    evidence = evidence_pages(candidates, chunks, parents)
    reason = abstain_reason(result)
    record["abstain"] = {"signal": ABSTAIN_SIGNAL, "threshold": ABSTAIN_THRESHOLD,
                         "value": (result["signal"] or {}).get(ABSTAIN_SIGNAL), "reason": reason}
    from pipelines.jb import generate as gen

    embedding_model = getattr(index, "meta", {}).get("config", {}).get("embedding", {}).get(
        "model", "text-embedding-3-small")
    usage = gen.zero_usage(embedding_model)

    if reason == "out_of_scope":
        kind = "abstain"
        text = (f"질문의 모델({', '.join(sorted(result['others']))})은 이 설명서가 다루는 모델 10종에 없어 "
                "설명서 근거로 답할 수 없습니다.")
    elif reason:
        kind = "abstain"
        text = ABSTAIN_TEXT
    else:
        kind, text = "guide", None
        if len(result["targets"]) == 1 and QUIET_MODE.search(question):
            model = next(iter(result["targets"]))
            for pos, item in enumerate(evidence):
                extracted = quiet_mode_answer(parents[item["parent_chunk_id"]]["text"], model)
                if extracted:
                    kind, text = "quiet_mode", extracted
                    evidence.insert(0, evidence.pop(pos))  # the parent the answer came from goes first
                    break
        if text is None and GENERATION and evidence:
            generated = llm_answer(question, evidence, parents, result["targets"], embedding_model, record)
            if generated is not None:
                usage = generated["usage"]
                if generated["abstained"]:
                    kind, text, reason = "llm_abstain", ABSTAIN_TEXT, "llm_no_evidence"
                    record["abstain"]["reason"] = reason
                else:
                    kind, text = "llm", generated["answer"]
                    # Cited parents first (in citation order), then the rest in retrieval order.
                    cited = [evidence[int(key[1:]) - 1] for key in generated["citations"]]
                    evidence = cited + [e for e in evidence if e not in cited]
        if text is None:
            text = guide_answer(evidence, parents)
            if result["fallback"]:
                text = "검색 오류: 질문 임베딩 API 호출에 실패해 BM25 검색만으로 찾은 근거입니다. " + text

    abstained = reason is not None
    response = {
        "answer": text,
        "evidence": [] if abstained else [{"document_id": e["document_id"], "pdf_page": e["pdf_page"]}
                                          for e in evidence],
        "abstained": abstained,
        "retrieved_chunk_ids": retrieved,
        "usage": usage,
    }
    record.update({
        "answer_kind": kind,
        "abstained": abstained,
        "answer": text,
        "evidence": [] if abstained else evidence,
        "retrieved_chunk_ids": retrieved,
        "usage": usage,
    })
    record["timings_ms"]["answer_total"] = round((time.perf_counter() - started) * 1000, 3)
    write_log(record)
    return response
