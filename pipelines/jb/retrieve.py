"""Chunk retrieval shared by the jb pipeline and the comparison harnesses (stage 3).

Design: docs/jb-stage3-retrieval-tasks.md section 4.

- load_chunks(chunks_path, parents_path)  small chunks + parent map, parent ids checked
- question_models(question)               target model codes of a question (+ out-of-scope codes)
- model_mask(chunks, models)              model filter (None = filter off)
- BM25Retriever                           BM25Okapi over `embed_text`, stage-2 tokenizer
- VectorRetriever                         exact cosine search over normalised vectors (embed.py)
- to_evidence(ranked, chunks, parents)    parent-level evidence + retrieved_chunk_ids
- new_record / add_stage                  per-question retrieval log record (JSONL line)

kiwipiepy and rank_bm25 are imported lazily, so this module loads without them.
"""

import json
import time
import uuid
from pathlib import Path

from pipelines.jb import MODEL
from pipelines.jb.parse import DOCUMENTS

TARGET_MODELS = frozenset(model for cfg in DOCUMENTS.values() for model in cfg["targets"])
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
    """Return (target_models, other_codes) printed in the question, both as sets."""
    codes = {code.upper() for code in MODEL.findall(question)}
    return codes & TARGET_MODELS, codes - TARGET_MODELS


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


def timed(fn, *args, **kwargs):
    """Return (result, seconds)."""
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start
