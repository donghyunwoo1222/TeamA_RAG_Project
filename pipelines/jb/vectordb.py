"""Comparison vector DB (stage-5 WP6): Chroma as an alternative to the in-memory numpy cosine search.

Only the Vector stage of the Hybrid retriever changes; BM25 and RRF stay as they are.

- load_collection(index)        copy the vectors + chunk metadata of data/.indexes/jb/chunk_index.npz into a
                                Chroma collection (no embedding API call). DB files: data/.vectordb/jb/.
- query(collection, vector, n, models=None)
                                top-n [(chunk_index, cosine)]; `models` becomes a metadata filter on
                                applicable_models (one boolean key "m:<model>" per model).
- model_filter(models)          the Chroma `where` clause for a model set.
- ChromaVectorRetriever         drop-in for retrieve.VectorRetriever (same search() signature / output).
- with_backend(index, backend)  shallow copy of a jb Index whose Vector stage uses Chroma
                                (DEFAULTS["vector_backend"] = "chroma"; default "numpy" never calls this).

The collection uses cosine distance (hnsw:space=cosine): score = 1 - distance. HNSW is an approximate
search, so ranks can differ from the exact numpy search; artifacts/stage5_vectordb.md measures how much.
"""

import copy
import threading
from pathlib import Path

DB_DIR = Path(__file__).resolve().parents[2] / "data" / ".vectordb" / "jb"
MODEL_KEY = "m:"
DEFAULT_SEARCH_EF = 200  # >= the 50 Hybrid candidates; Chroma's own default is 100


def model_key(model):
    return f"{MODEL_KEY}{model}"


def model_filter(models):
    """Chroma `where` clause: the chunk lists at least one of `models` in applicable_models."""
    models = sorted(set(models or ()))
    if not models:
        return None
    clauses = [{model_key(m): True} for m in models]
    return clauses[0] if len(clauses) == 1 else {"$or": clauses}


def chunk_metadata(i, chunk):
    meta = {"idx": i}
    for field in ("chunk_id", "document_id", "parent_chunk_id", "pdf_page_start", "pdf_page_end"):
        value = chunk.get(field)
        if value is not None:
            meta[field] = value
    for model in chunk.get("applicable_models") or ():
        meta[model_key(model)] = True
    return meta


def client(path=DB_DIR):
    import chromadb

    Path(path).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path))


def collection_name(run_id):
    return f"jb-{run_id or 'index'}"


def load_collection(vectors, chunks, run_id=None, path=DB_DIR, search_ef=DEFAULT_SEARCH_EF, rebuild=False,
                    db=None):
    """Return a Chroma collection holding `vectors` (n, dim) with chunk metadata; reuse it when complete.

    `db` lets tests pass an in-memory client. Vectors are added as stored (Chroma normalises for cosine)."""
    import numpy as np

    db = db if db is not None else client(path)
    name = collection_name(run_id)
    if rebuild:
        try:
            db.delete_collection(name)
        except Exception:  # noqa: BLE001  missing collection
            pass
    metadata = {"hnsw:space": "cosine", "index_run_id": str(run_id or ""), "chunks": len(chunks)}
    if search_ef:
        metadata["hnsw:search_ef"] = int(search_ef)
    col = db.get_or_create_collection(name, metadata=metadata, embedding_function=None)
    if col.count() == len(chunks):
        return col
    if col.count():  # partial / stale content: start over
        db.delete_collection(name)
        col = db.get_or_create_collection(name, metadata=metadata, embedding_function=None)
    vectors = np.asarray(vectors, dtype=np.float32)
    step = max(1, min(db.get_max_batch_size(), 2000))
    for start in range(0, len(chunks), step):
        end = min(start + step, len(chunks))
        col.add(ids=[str(i) for i in range(start, end)], embeddings=vectors[start:end],
                metadatas=[chunk_metadata(i, chunks[i]) for i in range(start, end)])
    return col


def query(collection, vector, n=50, models=None, where=None):
    """Top-n [(chunk_index, cosine)] sorted by score then index; `models` -> metadata filter."""
    if where is None:
        where = model_filter(models)
    total = collection.count()
    if not total or n <= 0:
        return []
    result = collection.query(query_embeddings=[list(map(float, vector))], n_results=min(n, total), where=where,
                              include=["distances"])
    ranked = [(int(i), 1.0 - float(d)) for i, d in zip(result["ids"][0], result["distances"][0])]
    return sorted(ranked, key=lambda item: (-item[1], item[0]))[:n]


class ChromaVectorRetriever:
    """Same interface as retrieve.VectorRetriever, backed by a Chroma collection.

    search() gets the boolean `mask` built by retrieve.model_mask(); it is turned back into the model set
    (the models whose chunks are all allowed and together cover the mask) so the filter runs as a
    metadata filter. A mask that no model set reproduces falls back to an id filter ($in on idx)."""

    name = "vector"

    def __init__(self, collection, chunks, embedder=None):
        self.collection = collection
        self.embedder = embedder
        self.size = len(chunks)
        per_model = {}
        for i, chunk in enumerate(chunks):
            for model in chunk.get("applicable_models") or ():
                per_model.setdefault(model, set()).add(i)
        self.per_model = {m: frozenset(s) for m, s in per_model.items()}
        self.last_filter = None  # "none" | "models" | "ids" (for the report)

    def mask_filter(self, mask):
        if mask is None:
            self.last_filter = "none"
            return None, False
        allowed = {i for i, keep in enumerate(mask) if keep}
        if not allowed:
            return None, True
        models = [m for m, s in self.per_model.items() if s <= allowed]
        covered = set().union(*(self.per_model[m] for m in models)) if models else set()
        if covered == allowed:
            self.last_filter = "models"
            return model_filter(models), False
        self.last_filter = "ids"
        return {"idx": {"$in": sorted(allowed)}}, False

    def search(self, query_text, mask=None, k=10, query_vector=None):
        if query_vector is None:
            query_vector = self.embedder.embed_query(query_text)
        where, empty = self.mask_filter(mask)
        if empty:
            return []
        return query(self.collection, query_vector, k, where=where if where is not None else None)


_LOCK = threading.Lock()
_VIEWS = {}


def with_backend(index, backend):
    """jb Index copy whose Hybrid retriever uses the given vector backend ("numpy" returns `index`)."""
    if backend in (None, "numpy"):
        return index
    if backend != "chroma":
        raise ValueError(f"jb: unknown vector_backend {backend!r} (numpy | chroma)")
    key = (id(index), backend)
    with _LOCK:
        view = _VIEWS.get(key)
        if view is None or view[0] is not index:
            import numpy as np

            from pipelines.jb import retrieve as rt

            vectors = np.load(index.path, allow_pickle=False)["vectors"]
            col = load_collection(vectors, index.chunks, index.meta.get("index_run_id"))
            vector = ChromaVectorRetriever(col, index.chunks, index.vector.embedder)
            new = copy.copy(index)
            new.vector = vector
            new.hybrid = rt.HybridRetriever(index.bm25, vector, k_rrf=index.hybrid.k_rrf,
                                            candidates=index.hybrid.candidates, weights=index.hybrid.weights)
            _VIEWS.clear()
            _VIEWS[key] = view = (index, new)
        return view[1]
