"""Chunk retrieval shared by the jb pipeline and the comparison harnesses (stage 3).

Design: docs/jb-stage3-retrieval-tasks.md section 4.

- load_chunks(chunks_path, parents_path)  small chunks + parent map, parent ids checked
- question_models(question)               target model codes of a question (+ out-of-scope codes)
- model_mask(chunks, models)              model filter (None = filter off)
- BM25Retriever                           BM25Okapi over `embed_text`, stage-2 tokenizer
- VectorRetriever                         exact cosine search over normalised vectors (embed.py)
- HybridRetriever / rrf                   BM25 + Vector fused with (weighted) RRF, per-stage trace
- Reranker / RerankRetriever              search C: Hybrid top_n re-ranked by bge-reranker-v2-m3 (CrossEncoder)
- search_question                       model filter + multi-model search (per model, then RRF)
- to_evidence(ranked, chunks, parents)    parent-level evidence + retrieved_chunk_ids
- new_record / add_stage                  per-question retrieval log record (JSONL line)

kiwipiepy, rank_bm25 and sentence_transformers are imported lazily, so this module loads without them.
"""

import json
import sys
import time
import uuid
from pathlib import Path

from pipelines.jb import MODEL
from pipelines.jb import models as catalog

TARGET_MODELS = frozenset(catalog.targets())
EVIDENCE_K = 5
MAX_RETRIEVED_IDS = 20


# ---------------------------------------------------------------- loading

def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load_chunks(chunks_path, parents_path=None):
    """Return (chunks, parents): the retrieval units in file order and {chunk_id: parent record}.

    Without `parents_path` every chunk must be its own parent (e.g. chunks_B.jsonl used as the
    retrieval unit); chunks carrying a parent_chunk_id then raise. With `parents_path` every
    parent_chunk_id must exist in that file. Chunks whose parent_chunk_id is None are their own
    parent in both cases.
    """
    chunks = read_jsonl(chunks_path)
    ids = [c["chunk_id"] for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{chunks_path}: duplicate chunk_id")
    parents = {}
    if parents_path is not None:
        parents = {p["chunk_id"]: p for p in read_jsonl(parents_path)}
    missing = sorted({c["parent_chunk_id"] for c in chunks if c.get("parent_chunk_id")} - parents.keys())
    if missing:
        where = f"in {parents_path}" if parents_path is not None else "(no parents file given)"
        raise ValueError(f"{chunks_path}: {len(missing)} parent_chunk_id not found {where}, e.g. {missing[:3]}")
    for c in chunks:
        if not c.get("parent_chunk_id"):
            parents.setdefault(c["chunk_id"], c)
    return chunks, parents


def parent_of(chunk, parents):
    return parents[chunk.get("parent_chunk_id") or chunk["chunk_id"]]


def index_text(chunk):
    """Indexed text: embed_text (section path header + body), `text` as a fallback."""
    return chunk.get("embed_text") or chunk.get("text") or ""


# ---------------------------------------------------------------- model filter

def question_models(question):
    """Return (target_models, out_of_scope_models) written in the question, both as sets of catalog codes.

    Exact codes and variant spellings (DCP T830DW, t830dw, T830DW, MFC-L2885) are resolved through
    the model catalog (models.resolve_codes). Codes the catalog does not know, or variants naming
    more than one model, are in neither set: they neither filter nor trigger the out-of-scope
    abstention.
    """
    inside, outside, _unknown = catalog.resolve_codes(question)
    return inside, outside


def question_unknown_models(question):
    """Prefixed model codes (DCP/MFC/HL-...) in the question that the catalog does not know (set).
    They never filter; the answer step abstains ("unknown_model") when they are the only codes."""
    return catalog.resolve_codes(question)[2]


def model_mask(chunks, models):
    """List of bools (chunk has one of `models`), or None when `models` is empty (filter off)."""
    if not models:
        return None
    models = set(models)
    return [bool(models.intersection(c.get("applicable_models") or ())) for c in chunks]


# ---------------------------------------------------------------- BM25

def make_bm25_tokenizer():
    """Return (tokenize, None), or (None, reason) when kiwipiepy / rank_bm25 is missing.

    Tokens: model codes cut out first with the jb MODEL regex (one upper-case token each), then
    kiwipiepy nouns (NN*), verb/adjective stems (VV*, VA*), foreign words (SL, lower-cased) and
    numbers (SN). Same as stage 2.
    """
    try:
        import rank_bm25  # noqa: F401
    except ImportError:
        return None, "rank_bm25 is not installed"
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        return None, "kiwipiepy is not installed"
    kiwi = Kiwi()
    keep = ("NN", "VV", "VA")

    def tokenize(text):
        tokens = [code.upper() for code in MODEL.findall(text)]
        for token in kiwi.tokenize(MODEL.sub(" ", text)):
            if token.tag.startswith(keep):
                tokens.append(token.form)
            elif token.tag in ("SL", "SN"):
                tokens.append(token.form.lower())
        return tokens

    return tokenize, None


class BM25Retriever:
    """BM25Okapi (rank_bm25 defaults) over a list of texts, one per chunk.

    search() returns [(chunk_index, score)] with score > 0, sorted by score then index.
    """

    name = "bm25"

    def __init__(self, texts, tokenizer=None):
        from rank_bm25 import BM25Okapi

        if tokenizer is None:
            tokenizer, reason = make_bm25_tokenizer()
            if tokenizer is None:
                raise ImportError(reason)
        self.tokenize = tokenizer
        self.size = len(texts)
        self.bm25 = BM25Okapi([tokenizer(text) or ["\u0000"] for text in texts])

    @classmethod
    def from_chunks(cls, chunks, tokenizer=None):
        return cls([index_text(c) for c in chunks], tokenizer)

    @classmethod
    def from_tokens(cls, token_lists, tokenizer):
        """Rebuild from stored token lists (tokenizer(index_text) per chunk, as saved by build_index).
        Same scores as from_chunks with the same tokenizer; `tokenizer` is still needed for queries."""
        from rank_bm25 import BM25Okapi

        self = cls.__new__(cls)
        self.tokenize = tokenizer
        self.size = len(token_lists)
        self.bm25 = BM25Okapi([list(tokens) or ["\u0000"] for tokens in token_lists])
        return self

    def search(self, query, mask=None, k=10):
        tokens = self.tokenize(query)
        if not tokens:
            return []
        scores = self.bm25.get_scores(tokens)
        ranked = [(i, float(s)) for i, s in enumerate(scores) if s > 0 and (mask is None or mask[i])]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return ranked[:k]


# ---------------------------------------------------------------- vector

class VectorRetriever:
    """Exact cosine search: dot product of L2-normalised chunk vectors and the query vector.

    `matrix` is (n_chunks, dim) in chunk order (embed.load_or_build), `embedder` embeds the
    query. search() takes the query text, or a precomputed vector via `query_vector`, and
    returns [(chunk_index, cosine)] sorted by score then index, only chunks allowed by `mask`.
    """

    name = "vector"

    def __init__(self, matrix, embedder=None):
        import numpy as np

        self.np = np
        matrix = np.asarray(matrix, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        self.matrix = matrix / np.maximum(norms, 1e-12)
        self.embedder = embedder
        self.size = len(matrix)

    def search(self, query, mask=None, k=10, query_vector=None):
        np = self.np
        if query_vector is None:
            query_vector = self.embedder.embed_query(query)
        q = np.asarray(query_vector, dtype=np.float32)
        q = q / max(float(np.linalg.norm(q)), 1e-12)
        scores = self.matrix @ q
        if mask is not None:
            allowed = np.flatnonzero(np.asarray(mask, dtype=bool))
        else:
            allowed = np.arange(self.size)
        if allowed.size == 0:
            return []
        sub = scores[allowed]
        if sub.size > k:
            top = np.argpartition(-sub, k - 1)[:k]
            # include ties with the k-th score so the (score, index) order is deterministic
            top = np.flatnonzero(sub >= sub[top].min())
        else:
            top = np.arange(sub.size)
        ranked = sorted(((int(allowed[i]), float(sub[i])) for i in top), key=lambda item: (-item[1], item[0]))
        return ranked[:k]


# ---------------------------------------------------------------- hybrid (RRF)

HYBRID_K_RRF = 60
HYBRID_CANDIDATES = 50
HYBRID_WEIGHTS = (1, 1)  # (BM25, Vector)
MULTI_MODEL_MODES = ("per_model", "union")
# Step-4 decision (artifacts/stage3_step4_summary.md): gemini-embedding-2, k and candidates kept,
# BM25:Vector 1:2 (+0.053 MRR on the extended set), multi-model questions searched with one union filter
# (per-model RRF −0.209 MRR on the 9 multi-model questions). The class defaults above stay the plain 1:1.
# Preflight step 1 (artifacts/preflight_step1_summary.md): text-embedding-3-small (official model), weights
# re-tested -> 1:1 (MRR 0.644; 1:2 0.638 / 2:1 0.633 within 0.02, 1:1 simpler). Name kept for compatibility.
STEP4_HYBRID = {"k_rrf": 60, "candidates": 50, "weights": (1, 1), "multi_model": "union"}


def rrf(ranked_lists, k_rrf=HYBRID_K_RRF, weights=None):
    """Weighted Reciprocal Rank Fusion: score(i) = sum_j w_j / (k_rrf + rank_j(i)), rank from 1.

    `ranked_lists` are [(chunk_index, score)] lists already in rank order. Returns
    [(chunk_index, rrf_score)] sorted by score, then by the best rank in any list, then index.
    """
    weights = weights or (1,) * len(ranked_lists)
    scores, best = {}, {}
    for weight, ranked in zip(weights, ranked_lists):
        for rank, (i, _) in enumerate(ranked, 1):
            scores[i] = scores.get(i, 0.0) + weight / (k_rrf + rank)
            best[i] = min(best.get(i, rank), rank)
    return sorted(scores.items(), key=lambda item: (-item[1], best[item[0]], item[0]))


class HybridRetriever:
    """BM25 + Vector fused with RRF over each retriever's top `candidates`.

    search() returns the fused [(chunk_index, rrf_score)]; with `detail` (a dict) it also fills
    detail["stages"] = {"bm25": [...], "vector": [...], "hybrid": [...]}, detail["timings"]
    (seconds per stage) and detail["components"] = {chunk_index: {bm25_rank, bm25_score,
    vector_rank, vector_score}} for the fused candidates, so every hybrid hit can be traced back
    to its per-stage rank and score.
    """

    name = "hybrid"

    def __init__(self, bm25, vector, k_rrf=HYBRID_K_RRF, candidates=HYBRID_CANDIDATES, weights=HYBRID_WEIGHTS):
        self.bm25 = bm25
        self.vector = vector
        self.k_rrf = k_rrf
        self.candidates = candidates
        self.weights = tuple(weights)

    def config(self):
        return {"k_rrf": self.k_rrf, "candidates": self.candidates, "weights": list(self.weights)}

    def search(self, query, mask=None, k=10, query_vector=None, detail=None, bm25_query=None):
        # bm25_query: BM25-only query text (synonyms appended); the Vector stage keeps `query` / query_vector.
        bm, t_bm = timed(self.bm25.search, query if bm25_query is None else bm25_query, mask, self.candidates)
        if query_vector is None:
            query_vector, t_emb = timed(self.vector.embedder.embed_query, query)
        else:
            t_emb = None
        ve, t_ve = timed(self.vector.search, query, mask, self.candidates, query_vector=query_vector)
        fused, t_rrf = timed(rrf, [bm, ve], self.k_rrf, self.weights)
        if detail is not None:
            components = {}
            for stage, ranked in (("bm25", bm), ("vector", ve)):
                for rank, (i, score) in enumerate(ranked, 1):
                    components.setdefault(i, {})[f"{stage}_rank"] = rank
                    components[i][f"{stage}_score"] = score
            detail.setdefault("stages", {}).update({"bm25": bm, "vector": ve, "hybrid": fused})
            timings = detail.setdefault("timings", {})
            for stage, seconds in (("bm25", t_bm), ("embed_query", t_emb), ("vector", t_ve), ("rrf", t_rrf)):
                if seconds is not None:
                    timings[stage] = timings.get(stage, 0.0) + seconds
            detail.setdefault("components", {}).update(components)
        return fused[:k]


# ---------------------------------------------------------------- re-ranking (search C)

RERANK_MODEL = "BAAI/bge-reranker-v2-m3"
RERANK_TOP_N = 30
RERANK_BATCH = 16
RERANK_MAX_LENGTH = 512
RERANK_INPUTS = ("text", "parent")  # small-chunk `text` / parent `text`
_CROSS_ENCODERS = {}  # (model, device, max_length) -> CrossEncoder, loaded once per process


def load_cross_encoder(model=RERANK_MODEL, device=None, max_length=RERANK_MAX_LENGTH, batch_size=RERANK_BATCH):
    """Return the process-wide CrossEncoder for `model`; raises ImportError without sentence-transformers.
    Prints the device and batch size on the first load."""
    key = (model, device, max_length)
    if key not in _CROSS_ENCODERS:
        from sentence_transformers import CrossEncoder

        start = time.perf_counter()
        encoder = CrossEncoder(model, device=device, max_length=max_length)
        actual = getattr(encoder, "device", None) or device
        print(f"rerank: {model} loaded on {actual} in {time.perf_counter() - start:.1f}s "   # stderr: keeps --eval stdout JSONL clean
              f"(batch {batch_size}, max_length {max_length})", file=sys.stderr)
        _CROSS_ENCODERS[key] = encoder
    return _CROSS_ENCODERS[key]


def rerank_texts(chunks, parents, field="text"):
    """Re-ranker input per chunk: the small chunk's `text`, or its parent's `text` (field="parent")."""
    if field not in RERANK_INPUTS:
        raise ValueError(f"rerank input must be one of {RERANK_INPUTS}")
    if field == "parent":
        return [parent_of(c, parents).get("text") or "" for c in chunks]
    return [c.get("text") or index_text(c) for c in chunks]


class Reranker:
    """CrossEncoder re-ranking of the first `top_n` candidates of a ranked list.

    rerank(query, ranked, texts) scores (query, texts[i]) for the top_n items and sorts them by the
    cross-encoder score (ties keep the input order); items below top_n follow unchanged with their
    original (e.g. RRF) scores.
    """

    name = "rerank"

    def __init__(self, model=RERANK_MODEL, top_n=RERANK_TOP_N, batch_size=RERANK_BATCH, device=None,
                 max_length=RERANK_MAX_LENGTH):
        self.model_name = model
        self.top_n = top_n
        self.batch_size = batch_size
        self.max_length = max_length
        self.encoder = load_cross_encoder(model, device, max_length, batch_size)
        self.device = str(getattr(self.encoder, "device", device))

    def config(self):
        return {"model": self.model_name, "top_n": self.top_n, "batch_size": self.batch_size,
                "max_length": self.max_length, "device": self.device}

    def scores(self, query, texts):
        if not texts:
            return []
        values = self.encoder.predict([(query, t) for t in texts], batch_size=self.batch_size,
                                      show_progress_bar=False)
        return [float(v) for v in values]

    def rerank(self, query, ranked, texts):
        head, tail = list(ranked[:self.top_n]), list(ranked[self.top_n:])
        scores = self.scores(query, [texts[i] for i, _ in head])
        order = sorted(range(len(head)), key=lambda p: (-scores[p], p))
        return [(head[p][0], scores[p]) for p in order] + tail


class RerankRetriever:
    """Search C: HybridRetriever candidates re-ranked by a Reranker. Same search() interface as
    HybridRetriever (so search_question works); detail gets the hybrid stages plus
    stages["rerank"] and timings["rerank"]."""

    name = "rerank"

    def __init__(self, hybrid, reranker, texts):
        self.hybrid = hybrid
        self.reranker = reranker
        self.texts = texts
        self.k_rrf = hybrid.k_rrf
        self.candidates = hybrid.candidates

    def config(self):
        return {**self.hybrid.config(), "rerank": self.reranker.config()}

    def search(self, query, mask=None, k=10, query_vector=None, detail=None, bm25_query=None):
        fused = self.hybrid.search(query, mask, max(k, self.reranker.top_n), query_vector=query_vector,
                                   detail=detail, bm25_query=bm25_query)
        ranked, seconds = timed(self.reranker.rerank, query, fused, self.texts)
        if detail is not None:
            detail.setdefault("stages", {})["rerank"] = ranked[:self.reranker.top_n]
            timings = detail.setdefault("timings", {})
            timings["rerank"] = timings.get("rerank", 0.0) + seconds
        return ranked[:k]


def covered_models(parent, chunk, models):
    return set(models) & (set(parent.get("applicable_models") or ()) | set(chunk.get("applicable_models") or ()))


def ensure_model_coverage(ranked, per_model, chunks, parents, models, k=EVIDENCE_K):
    """Reorder `ranked` so every model in `models` is covered by one of the top-k parents.

    A parent covers a model when the model is in the parent's or its first-appearing small chunk's
    applicable_models. For a missing model, its best chunk (first in per_model[model]) whose parent
    is not yet in the top k is moved to the position of the lowest top-k parent that no other
    model depends on. Returns (ranked, promoted chunk indices).
    """
    ranked = list(ranked)
    promoted = []
    for model in sorted(models):
        top = []  # (position of the parent's first chunk, parent_id, models covered)
        seen = set()
        for pos, (i, _) in enumerate(ranked):
            parent = parent_of(chunks[i], parents)
            if parent["chunk_id"] in seen:
                continue
            seen.add(parent["chunk_id"])
            top.append((pos, parent["chunk_id"], covered_models(parent, chunks[i], models)))
            if len(top) == k:
                break
        if any(model in cover for _, _, cover in top) or len(top) < k:
            continue
        top_ids = {pid for _, pid, _ in top}
        candidate = next((item for item in per_model.get(model, ())
                          if parent_of(chunks[item[0]], parents)["chunk_id"] not in top_ids), None)
        if candidate is None:
            continue
        victim = None
        for pos, pid, cover in reversed(top):
            others = [c for p, q, c in top if q != pid]
            if all(any(m in c for c in others) for m in cover):
                victim = pos
                break
        if victim is None:
            continue
        ranked = [item for item in ranked if item[0] != candidate[0]]
        score = next((s for i, s in per_model[model] if i == candidate[0]), candidate[1])
        ranked.insert(victim, (candidate[0], score))
        promoted.append(candidate[0])
    return ranked, promoted


def search_question(retriever, query, chunks, parents, models=None, k=10, query_vector=None,
                    multi_model="per_model", detail=None, bm25_query=None):
    """Hybrid search for one question with the model filter.

    models empty/None: no filter. One model, or multi_model="union": one search with the union
    mask. Two or more models with multi_model="per_model": one hybrid search per model (mask of
    that model only), the per-model lists fused with plain RRF (same k_rrf), then
    ensure_model_coverage so each model has evidence in the top 5 parents. `detail` also gets
    detail["per_model"] = {model: [(chunk_index, score)]} and detail["promoted"].
    bm25_query: the BM25 stage's query text (None = `query`); the Vector stage keeps `query`.
    """
    models = sorted(models or ())
    extra = {} if bm25_query is None else {"bm25_query": bm25_query}
    if len(models) < 2 or multi_model == "union":
        return retriever.search(query, model_mask(chunks, models), k, query_vector=query_vector, detail=detail,
                                **extra)
    if multi_model != "per_model":
        raise ValueError(f"multi_model must be one of {MULTI_MODEL_MODES}")
    per_model = {}
    for model in models:
        sub = {} if detail is not None else None
        per_model[model] = retriever.search(query, model_mask(chunks, [model]), retriever.candidates,
                                            query_vector=query_vector, detail=sub, **extra)
        if detail is not None:
            for stage, ranked in sub["stages"].items():
                detail.setdefault("stages", {})[f"{stage}[{model}]"] = ranked
            timings = detail.setdefault("timings", {})
            for stage, seconds in sub["timings"].items():
                timings[stage] = timings.get(stage, 0.0) + seconds
            for i, comp in sub["components"].items():
                detail.setdefault("components", {}).setdefault(i, {}).update(
                    {f"{key}[{model}]": value for key, value in comp.items()})
    fused, t_fuse = timed(rrf, [per_model[m] for m in models], retriever.k_rrf)
    fused, promoted = ensure_model_coverage(fused, per_model, chunks, parents, models)
    if detail is not None:
        detail["stages"]["hybrid"] = fused
        detail["timings"]["rrf"] = detail["timings"].get("rrf", 0.0) + t_fuse
        detail["per_model"] = per_model
        detail["promoted"] = promoted
    return fused[:k]


# ---------------------------------------------------------------- evidence

def to_evidence(ranked, chunks, parents, k=EVIDENCE_K, max_ids=MAX_RETRIEVED_IDS):
    """Return (evidence, retrieved_chunk_ids).

    evidence: up to k parents in first-appearance order of `ranked`, each
    {document_id, pdf_page (parent start), pdf_page_end, parent_chunk_id, chunk_id (best small
    chunk), score}. retrieved_chunk_ids: small-chunk ids of `ranked`, at most `max_ids`.
    """
    evidence, seen = [], set()
    for i, score in ranked:
        if len(evidence) >= k:
            break
        chunk = chunks[i]
        parent = parent_of(chunk, parents)
        if parent["chunk_id"] in seen:
            continue
        seen.add(parent["chunk_id"])
        start = parent.get("pdf_page_start")
        evidence.append({
            "document_id": parent["document_id"],
            "pdf_page": start,
            "pdf_page_end": parent.get("pdf_page_end") or start,
            "parent_chunk_id": parent["chunk_id"],
            "chunk_id": chunk["chunk_id"],
            "score": score,
        })
    return evidence, [chunks[i]["chunk_id"] for i, _ in ranked[:max_ids]]


# ---------------------------------------------------------------- log record

def new_record(question, request_id=None, **extra):
    """Start a retrieval log record (one JSONL line per question)."""
    record = {"request_id": request_id or uuid.uuid4().hex, "question": question}
    record.update(extra)
    record.update({"stages": {}, "timings_ms": {}})
    return record


def add_stage(record, stage, ranked, chunks, seconds):
    """Store a stage's candidates (bm25/vector/hybrid/rerank) and its time in milliseconds."""
    record["stages"][stage] = [
        {"rank": r, "chunk_id": chunks[i]["chunk_id"], "score": round(float(score), 6)}
        for r, (i, score) in enumerate(ranked, 1)
    ]
    record["timings_ms"][stage] = round(seconds * 1000, 3)
    return record


def add_hybrid_detail(record, detail, chunks, keep=None):
    """Store every stage of a search_question/HybridRetriever detail dict, plus the per-stage rank
    and score of each hybrid candidate (`components`) and promoted chunk ids."""
    for stage, ranked in detail.get("stages", {}).items():
        ranked = ranked[:keep] if keep else ranked
        record["stages"][stage] = [
            {"rank": r, "chunk_id": chunks[i]["chunk_id"], "score": round(float(score), 6)}
            for r, (i, score) in enumerate(ranked, 1)
        ]
    for stage, seconds in detail.get("timings", {}).items():
        record["timings_ms"][stage] = round(seconds * 1000, 3)
    hybrid = detail.get("stages", {}).get("hybrid", [])
    hybrid = hybrid[:keep] if keep else hybrid
    components = detail.get("components", {})
    record["hybrid_components"] = [
        {"chunk_id": chunks[i]["chunk_id"],
         **{key: (round(float(v), 6) if isinstance(v, float) else v) for key, v in components.get(i, {}).items()}}
        for i, _ in hybrid
    ]
    if detail.get("promoted"):
        record["promoted_chunk_ids"] = [chunks[i]["chunk_id"] for i in detail["promoted"]]
    return record


# ---------------------------------------------------------------- catalog attribute evidence (experiment, off by default)

# Attribute words and the "does it support / which model" cue that together mark a spec question.
# Both must appear: "무선 설정 방법" (a procedure) has the attribute word but no support cue.
ATTRIBUTE_TERMS = {
    "wired_lan": ("유선 lan", "유선lan", "이더넷", "유선 네트워크", "유선 연결", "lan 케이블"),
    "wireless": ("무선 lan", "무선lan", "wi-fi 지원", "와이파이 지원", "무선 네트워크 지원"),
    "display": ("터치스크린", "터치 스크린", "lcd", "디스플레이", "화면 종류"),
}
SUPPORT_CUES = ("지원", "탑재", "명시", "어떤 모델", "어느 모델", "있나요", "있습니까", "되나요", "됩니까")
CATALOG_BOOST_WEIGHT = 1.0


def attribute_sources(question, models):
    """{(document_id, pdf_page)} of the catalog source pages for the attributes a spec question asks
    about, over `models` (the question's in-scope models). Empty when the question is not a spec
    question (no attribute word, or no support cue) or names no model."""
    text = question.lower()
    if not models or not any(cue in text for cue in SUPPORT_CUES):
        return set()
    attrs = [a for a, words in ATTRIBUTE_TERMS.items() if any(w in text for w in words)]
    entries = catalog.load_catalog()
    out = set()
    for code in models:
        sources = (entries.get(code) or {}).get("source") or {}
        for attr in attrs:
            src = sources.get(attr)
            if src:
                out.add((src["document_id"], src["pdf_page"]))
    return out


def catalog_boost(ranked, chunks, sources, mask=None, k_rrf=HYBRID_K_RRF, weight=CATALOG_BOOST_WEIGHT, bonus=None):
    """Add the catalog as one more RRF list: every chunk whose page range holds a source page gets
    weight / (k_rrf + 1) on top of its fused score (chunks outside `ranked` enter with that score
    alone). `bonus` overrides that amount for other score scales (re-ranker scores: 1.0).
    `mask` (model filter) is respected. Returns a new ranked list; `ranked` unchanged when
    `sources` is empty."""
    if not sources:
        return ranked
    bonus = weight / (k_rrf + 1) if bonus is None else bonus
    scores = dict(ranked)
    for i, chunk in enumerate(chunks):
        if mask is not None and not mask[i]:
            continue
        start = chunk.get("pdf_page_start")
        end = chunk.get("pdf_page_end") or start
        if start is None:
            continue
        if any(doc == chunk["document_id"] and start <= page <= end for doc, page in sources):
            scores[i] = scores.get(i, 0.0) + bonus
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


# ---------------------------------------------------------------- post-ranking experiments (off by default)
# Retrieval miss analysis (qsg/followup/misses_base.md): error-message tables crowd the top 5,
# everyday words miss manual terms, one procedure split over several small chunks.

# (3) error / maintenance message tables are demoted unless the question is about an error.
ERROR_SECTIONS = ("오류 및 유지보수 메시지",)
ERROR_CUES = ("오류", "에러", "메시지", "경고", "걸림", "걸렸", "깜박", "떠요", "뜹니다", "뜨는", "뜨고", "표시되",
              "안 돼", "안돼", "안 되", "안되")
SECTION_DEMOTE = 0.5


def asks_error(question):
    return any(cue in question for cue in ERROR_CUES)


def demote_error_sections(ranked, chunks, question, factor=SECTION_DEMOTE):
    """Scores of chunks under ERROR_SECTIONS x factor when the question has no ERROR_CUES; re-sorted."""
    if asks_error(question):
        return ranked
    out = []
    for i, s in ranked:
        path = " > ".join(chunks[i].get("section_path") or [])
        out.append((i, s * factor if any(sec in path for sec in ERROR_SECTIONS) else s))
    return sorted(out, key=lambda item: (-item[1], item[0]))


# (2) chunks of the same parent help each other: score + alpha x (best `siblings` other scores).
SECTION_FUSION_ALPHA = 0.5
SECTION_FUSION_SIBLINGS = 2


def section_fusion(ranked, chunks, parents, alpha=None, siblings=None):
    alpha = SECTION_FUSION_ALPHA if alpha is None else alpha
    siblings = SECTION_FUSION_SIBLINGS if siblings is None else siblings
    groups = {}
    for i, s in ranked:
        groups.setdefault(parent_of(chunks[i], parents)["chunk_id"], []).append(s)
    for scores in groups.values():
        scores.sort(reverse=True)
    out = []
    for i, s in ranked:
        scores = groups[parent_of(chunks[i], parents)["chunk_id"]]
        others = list(scores)
        others.remove(s)
        out.append((i, s + alpha * sum(others[:siblings])))
    return sorted(out, key=lambda item: (-item[1], item[0]))


# (4) BM25 query expansion with manual terms for everyday words (vector query unchanged).
QUERY_SYNONYMS = {
    "넣": "적재 급지", "종이": "용지", "랜선": "유선 LAN 네트워크 케이블", "와이파이": "Wi-Fi 무선 LAN",
    "공유기": "무선 액세스 포인트 라우터", "원고": "원본 문서", "USB 메모리": "USB 플래시 드라이브",
    "화면": "LCD 디스플레이", "뽑": "인쇄", "출력": "인쇄",
}


def expand_query(question):
    """question + the manual terms of every QUERY_SYNONYMS key it contains (BM25 side only)."""
    extra = [terms for word, terms in QUERY_SYNONYMS.items() if word in question]
    return question + (" " + " ".join(extra) if extra else "")


def timed(fn, *args, **kwargs):
    """Return (result, seconds)."""
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start
