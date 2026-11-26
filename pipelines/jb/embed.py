"""Embedding backends and the embedding cache for the jb pipeline (stage 3).

Design: docs/jb-stage3-retrieval-tasks.md section 4 (Step 3).

- Embedder                 interface: name, dim, embed_documents(texts), embed_query(text)
- OpenAIEmbedder           text-embedding-3-small (1,536), batched, retries network / 5xx only,
                           tokens used per call in `last_tokens`, cumulative in `total_tokens`
- GeminiEmbedder           gemini-embedding-2 (output_dimensionality 1,536), title/query prefixes
                           instead of task_type, batched, retries 429 / 5xx / network only
- LocalEmbedder            sentence-transformers nlpai-lab/KURE-v1 (1,024), prints its device
- make_embedder(key)       "openai" / "gemini" / "gemini-raw" / "kure" -> (embedder, None) or
                           (None, reason) when the
                           package or the API key is missing
- load_or_build(...)       data/.indexes/jb/emb_{model}_{chunking}.npy + .json cache, rebuilt
                           only when the chunk file SHA-256 (or model / text field / ids) changes

All vectors are float32 and L2-normalised here, whatever the backend returns. API keys are read
from the project-root .env (python-dotenv, existing environment wins) and never printed or stored.
"""

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / ".indexes" / "jb"
ENV_FILE = ROOT / ".env"

EMBEDDERS = ("openai", "gemini", "kure")
EXTRA_EMBEDDERS = ("gemini-raw",)  # Gemini without prefixes (Step 3 1-1 comparison only)
GEMINI_MODEL = "gemini-embedding-2"
GEMINI_DIM = 1536                 # output_dimensionality (Matryoshka cut), re-normalised here
GEMINI_USD_PER_1M = 0.20          # text input; aggregator figures, not Google's own table (2026-11)
GEMINI_BATCH = 100                # Content objects per request
GEMINI_RETRIES = 6
OPENAI_MODEL = "text-embedding-3-small"
OPENAI_DIM = 1536
OPENAI_USD_PER_1M = 0.02          # text-embedding-3-small list price (USD per 1M input tokens)
OPENAI_MAX_INPUT_TOKENS = 8191    # per input; longer texts are cut (counted with cl100k_base)
OPENAI_BATCH = 256                # inputs per request
OPENAI_BATCH_TOKENS = 250_000     # tokens per request (API limit 300k)
OPENAI_RETRIES = 5
KURE_MODEL = "nlpai-lab/KURE-v1"
KURE_DIM = 1024
KURE_BATCH = 16


def normalize(vectors):
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.ndim == 1:
        return vectors / max(float(np.linalg.norm(vectors)), 1e-12)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


def load_env():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(ENV_FILE, override=False)


class Embedder:
    """name (cache slug), dim, embed_documents(texts) -> (n, dim) array, embed_query(text) -> (dim,)."""

    name = ""
    dim = 0
    usd_per_1m = None    # API backends only: price for the cost estimate
    total_tokens = 0
    last_tokens = 0

    def embed_documents(self, texts):
        raise NotImplementedError

    def embed_query(self, text):
        raise NotImplementedError


# ---------------------------------------------------------------- OpenAI

class OpenAIEmbedder(Embedder):
    name = OPENAI_MODEL
    dim = OPENAI_DIM
    usd_per_1m = OPENAI_USD_PER_1M

    def __init__(self, api_key):
        import openai
        import tiktoken

        self._openai = openai
        # max_retries=0: the SDK would also retry 429; we retry network and 5xx errors only.
        self.client = openai.OpenAI(api_key=api_key, max_retries=0, timeout=60)
        self.encoding = tiktoken.get_encoding("cl100k_base")
        self.total_tokens = 0
        self.last_tokens = 0
        self.truncated = 0

    def _prepare(self, text):
        ids = self.encoding.encode(text or " ")
        if len(ids) > OPENAI_MAX_INPUT_TOKENS:
            self.truncated += 1
            ids = ids[:OPENAI_MAX_INPUT_TOKENS]
            return self.encoding.decode(ids), len(ids)
        return text or " ", len(ids)

    def _retryable(self, error):
        o = self._openai
        if isinstance(error, (o.APIConnectionError, o.APITimeoutError)):
            return True
        return isinstance(error, o.APIStatusError) and error.status_code >= 500

    def _call(self, inputs):
        for attempt in range(OPENAI_RETRIES + 1):
            try:
                response = self.client.embeddings.create(model=OPENAI_MODEL, input=inputs)
                break
            except Exception as error:  # noqa: BLE001
                if attempt == OPENAI_RETRIES or not self._retryable(error):
                    raise
                wait = 2 ** attempt
                print(f"  openai: {type(error).__name__}, retry {attempt + 1}/{OPENAI_RETRIES} in {wait}s")
                time.sleep(wait)
        data = sorted(response.data, key=lambda d: d.index)
        tokens = int(getattr(response.usage, "total_tokens", 0) or 0)
        return [d.embedding for d in data], tokens

    def _batches(self, prepared):
        batch, batch_tokens = [], 0
        for text, n in prepared:
            if batch and (len(batch) >= OPENAI_BATCH or batch_tokens + n > OPENAI_BATCH_TOKENS):
                yield batch
                batch, batch_tokens = [], 0
            batch.append(text)
            batch_tokens += n
        if batch:
            yield batch

    def embed_documents(self, texts):
        prepared = [self._prepare(t) for t in texts]
        vectors, tokens = [], 0
        for batch in self._batches(prepared):
            out, used = self._call(batch)
            vectors.extend(out)
            tokens += used
        self.last_tokens = tokens
        self.total_tokens += tokens
        return normalize(np.array(vectors, dtype=np.float32).reshape(len(texts), self.dim))

    def embed_query(self, text):
        out, used = self._call([self._prepare(text)[0]])
        self.last_tokens = used
        self.total_tokens += used
        return normalize(np.array(out[0], dtype=np.float32))


# ---------------------------------------------------------------- Gemini

def split_header(text):
    """Split embed_text into (section path, body). The header is a first line "[A > B > C]"."""
    text = text or ""
    first, _, rest = text.partition("\n")
    if first.startswith("[") and first.endswith("]") and len(first) > 2:
        return first[1:-1].strip(), rest.strip()
    return None, text.strip()


def gemini_document(text):
    title, body = split_header(text)
    return f"title: {title or 'none'} | text: {body or ' '}"


def gemini_query(text):
    return f"task: search result | query: {text}"


class GeminiEmbedder(Embedder):
    """gemini-embedding-2 via google-genai, 1,536 dims, no task_type.

    prefix=True: documents "title: {section path} | text: {body}" (header line taken off
    embed_text), queries "task: search result | query: {question}". prefix=False sends the
    texts unchanged (cache slug gets "-raw"). Each text goes in as its own Content: a list of
    plain strings is embedded as ONE content by this model (checked 2026-11-23).
    """

    dim = GEMINI_DIM
    usd_per_1m = GEMINI_USD_PER_1M

    def __init__(self, api_key, prefix=True, retries=GEMINI_RETRIES, timeout_ms=None):
        from google import genai
        from google.genai import errors, types

        self._types = types
        self._errors = errors
        # timeout_ms / retries: the jb answer path uses a short timeout and few retries so a question
        # stays inside the 60 s limit; index builds keep the defaults (no timeout, GEMINI_RETRIES).
        options = {"http_options": types.HttpOptions(timeout=timeout_ms)} if timeout_ms else {}
        self.client = genai.Client(api_key=api_key, **options)
        self.retries = retries
        self.prefix = prefix
        self.name = GEMINI_MODEL if prefix else f"{GEMINI_MODEL}-raw"
        self.config = types.EmbedContentConfig(output_dimensionality=GEMINI_DIM)
        self.input_format = ("doc 'title: {section path} | text: {body}', query 'task: search result | query: {q}'"
                             if prefix else "raw")
        self.total_tokens = 0
        self.last_tokens = 0
        self.tokens_reported = True

    def _retryable(self, error):
        if isinstance(error, self._errors.APIError):
            return error.code == 429 or (error.code or 0) >= 500
        try:
            import httpx

            if isinstance(error, httpx.TransportError):
                return True
        except ImportError:
            pass
        return isinstance(error, (ConnectionError, TimeoutError))

    def _call(self, texts):
        types = self._types
        contents = [types.Content(parts=[types.Part(text=t or " ")]) for t in texts]
        for attempt in range(self.retries + 1):
            try:
                response = self.client.models.embed_content(model=GEMINI_MODEL, contents=contents, config=self.config)
                break
            except Exception as error:  # noqa: BLE001
                if attempt == self.retries or not self._retryable(error):
                    raise
                wait = min(60, 2 ** (attempt + 1))
                code = getattr(error, "code", None)
                print(f"  gemini: {type(error).__name__}{f' {code}' if code else ''}, "
                      f"retry {attempt + 1}/{self.retries} in {wait}s")
                time.sleep(wait)
        embeddings = response.embeddings or []
        if len(embeddings) != len(texts):
            raise RuntimeError(f"gemini returned {len(embeddings)} embeddings for {len(texts)} texts")
        usage = getattr(response, "usage_metadata", None)
        tokens = getattr(usage, "prompt_token_count", None) if usage is not None else None
        if tokens is None:
            self.tokens_reported = False
        return [e.values for e in embeddings], int(tokens or 0)

    def embed_documents(self, texts):
        texts = [gemini_document(t) if self.prefix else (t or " ") for t in texts]
        vectors, tokens = [], 0
        for start in range(0, len(texts), GEMINI_BATCH):
            out, used = self._call(texts[start:start + GEMINI_BATCH])
            vectors.extend(out)
            tokens += used
        self.last_tokens = tokens
        self.total_tokens += tokens
        return normalize(np.array(vectors, dtype=np.float32).reshape(len(texts), self.dim))

    def embed_query(self, text):
        out, used = self._call([gemini_query(text) if self.prefix else text])
        self.last_tokens = used
        self.total_tokens += used
        return normalize(np.array(out[0], dtype=np.float32))


# ---------------------------------------------------------------- local (sentence-transformers)

class LocalEmbedder(Embedder):
    name = "KURE-v1"
    dim = KURE_DIM

    def __init__(self, model_name=KURE_MODEL, device=None):
        import torch
        from sentence_transformers import SentenceTransformer

        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        detail = f" ({torch.cuda.get_device_name(0)})" if self.device == "cuda" else ""
        print(f"  {model_name}: device={self.device}{detail}")
        self.model = SentenceTransformer(model_name, device=self.device)
        get_dim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = int(get_dim())

    def embed_documents(self, texts):
        vectors = self.model.encode([t or " " for t in texts], batch_size=KURE_BATCH,
                                    normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
        return normalize(vectors)

    def embed_query(self, text):
        vector = self.model.encode([text or " "], normalize_embeddings=True, convert_to_numpy=True,
                                   show_progress_bar=False)[0]
        return normalize(vector)


# ---------------------------------------------------------------- factory

def make_embedder(key, **options):
    """Return (embedder, None) or (None, reason). The reason never contains a key value.

    options go to the Gemini backend only (retries, timeout_ms; see GeminiEmbedder).
    """
    if key == "openai":
        try:
            import openai  # noqa: F401
            import tiktoken  # noqa: F401
        except ImportError as error:
            return None, f"package missing: {error.name}"
        load_env()
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            return None, "OPENAI_API_KEY not set (project-root .env or environment)"
        return OpenAIEmbedder(api_key), None
    if key in ("gemini", "gemini-raw"):
        try:
            from google import genai  # noqa: F401
        except ImportError:
            return None, "package missing: google-genai"
        load_env()
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None, "GEMINI_API_KEY not set (project-root .env or environment)"
        return GeminiEmbedder(api_key, prefix=(key == "gemini"), **options), None
    if key == "kure":
        try:
            import sentence_transformers  # noqa: F401
            import torch  # noqa: F401
        except ImportError as error:
            return None, f"package missing: {error.name}"
        try:
            return LocalEmbedder(), None
        except Exception as error:  # noqa: BLE001  (download / load failure)
            return None, f"{KURE_MODEL} failed to load: {type(error).__name__}: {error}"
    return None, f"unknown embedder {key!r}"


# ---------------------------------------------------------------- cache

def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cache_paths(model_slug, chunking, cache_dir=CACHE_DIR):
    stem = f"emb_{model_slug}_{chunking}"
    return cache_dir / f"{stem}.npy", cache_dir / f"{stem}.json"


def _cache_matches(meta, embedder, text_field, file_hash):
    return (meta.get("chunks_sha256") == file_hash and meta.get("model") == embedder.name
            and meta.get("dim") == embedder.dim and meta.get("text_field") == text_field
            and meta.get("input_format") == getattr(embedder, "input_format", None))


def reusable_vectors(embedder, chunks, text_field, reuse, cache_dir=CACHE_DIR):
    """{position in chunks: vector} taken from another chunking's valid cache (reuse = {"chunking",
    "chunks_path", "chunks"}): a chunk is reused only when the same chunk_id has the same embed text there.
    {} when that cache is missing or no longer matches its chunks file."""
    npy, meta_path = cache_paths(embedder.name, reuse["chunking"], cache_dir)
    if not (npy.exists() and meta_path.exists()):
        return {}
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    base_chunks = reuse["chunks"]
    base_ids = [c["chunk_id"] for c in base_chunks]
    if not _cache_matches(meta, embedder, text_field, sha256_file(reuse["chunks_path"])) or meta.get("chunk_ids") != base_ids:
        return {}
    base = np.load(npy)
    if base.shape != (len(base_ids), embedder.dim):
        return {}
    text = {c["chunk_id"]: (pos, c.get(text_field) or c.get("text") or "") for pos, c in enumerate(base_chunks)}
    out = {}
    for pos, c in enumerate(chunks):
        hit = text.get(c["chunk_id"])
        if hit is not None and hit[1] == (c.get(text_field) or c.get("text") or ""):
            out[pos] = base[hit[0]]
    return out


def load_or_build(embedder, chunks, chunks_path, chunking, text_field="embed_text", cache_dir=CACHE_DIR, reuse=None):
    """Return (matrix (n, dim) float32 normalised, meta dict, built: bool).

    The cache is reused when model, dim, text field, chunk_id order and the chunk file SHA-256
    all match; otherwise the chunks are embedded again. With `reuse` ({"chunking", "chunks_path",
    "chunks"} of another chunking, e.g. Dp_qsg for Dp_qsg_bro), vectors of chunks with the same chunk_id
    and text in that chunking's valid cache are copied and only the rest is embedded; meta["reused"] =
    {"from", "count", "embedded"}. meta keeps the build time, tokens and estimated cost of the
    embedding call of the run that made the cache (new chunks only when reused).
    """
    npy, meta_path = cache_paths(embedder.name, chunking, cache_dir)
    file_hash = sha256_file(chunks_path)
    ids = [c["chunk_id"] for c in chunks]
    if npy.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if _cache_matches(meta, embedder, text_field, file_hash) and meta.get("chunk_ids") == ids:
            matrix = np.load(npy)
            if matrix.shape == (len(ids), embedder.dim):
                return matrix, meta, False
    texts = [c.get(text_field) or c.get("text") or "" for c in chunks]
    old = reusable_vectors(embedder, chunks, text_field, reuse, cache_dir) if reuse else {}
    todo = [pos for pos in range(len(chunks)) if pos not in old]
    start = time.perf_counter()
    if old:
        matrix = np.zeros((len(chunks), embedder.dim), dtype=np.float32)
        for pos, vec in old.items():
            matrix[pos] = vec
        if todo:
            new = embedder.embed_documents([texts[pos] for pos in todo])
            for row, pos in enumerate(todo):
                matrix[pos] = new[row]
        else:
            embedder.last_tokens = 0
    else:
        matrix = embedder.embed_documents(texts)
    seconds = time.perf_counter() - start
    price = embedder.usd_per_1m
    tokens = int(embedder.last_tokens or 0) if price is not None and getattr(embedder, "tokens_reported", True) else None
    meta = {
        "model": embedder.name,
        "dim": embedder.dim,
        "chunking": chunking,
        "chunks_file": Path(chunks_path).name,
        "chunks_sha256": file_hash,
        "text_field": text_field,
        "input_format": getattr(embedder, "input_format", None),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "build_seconds": round(seconds, 2),
        "tokens": tokens,
        "cost_usd": round(tokens * price / 1e6, 6) if tokens is not None else None,
        "usd_per_1m": price,
        "device": getattr(embedder, "device", "api"),
        "count": len(ids),
        "chunk_ids": ids,
    }
    if old:
        meta["reused"] = {"from": reuse["chunking"], "count": len(old), "embedded": len(todo)}
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(npy, matrix.astype(np.float32))
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return matrix, meta, True
