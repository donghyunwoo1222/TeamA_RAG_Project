"""Cached page embeddings and live query embeddings for SA hybrid retrieval."""

import base64
import binascii
import hashlib
import json
import math
import sqlite3
import struct
from collections import Counter
from contextlib import closing
from time import monotonic, sleep

import httpx


EMBED_MODEL = "text-embedding-3-small"
EMBED_URL = "https://api.openai.com/v1/embeddings"
VECTOR = struct.Struct("<1536f")
BATCH_SIZE = 64
ATTEMPT_TIMEOUT = 8.0
RETRY_DELAY = 0.35


class HybridError(OSError):
    """Hybrid retrieval could not obtain a valid embedding."""


def normalized_vector(values):
    norm = math.sqrt(math.sumprod(values, values))
    if norm <= 0 or not math.isfinite(norm):
        raise HybridError("sa: embedding has an invalid norm")
    return tuple(value / norm for value in values)


def decode_vector(value):
    try:
        raw = base64.b64decode(value, validate=True)
        if len(raw) != VECTOR.size:
            raise ValueError
        return normalized_vector(VECTOR.unpack(raw))
    except (TypeError, ValueError, binascii.Error, struct.error):
        raise HybridError("sa: embedding API returned an invalid vector") from None


def batch_digest(batch):
    return hashlib.sha256(json.dumps(batch, ensure_ascii=False).encode("utf-8")).hexdigest()


def load_vector_cache(cache_path, texts, *, scope="pages"):
    """Load cached vectors for exactly these texts, batch by batch, from one scope."""
    vectors = []
    try:
        with closing(sqlite3.connect(cache_path)) as cache:
            for start in range(0, len(texts), BATCH_SIZE):
                batch = texts[start:start + BATCH_SIZE]
                cached = cache.execute(
                    "SELECT vectors FROM batches WHERE model = ? AND scope = ? AND digest = ?",
                    (EMBED_MODEL, scope, batch_digest(batch)),
                ).fetchone()
                if cached is None:
                    raise HybridError(
                        f"sa: {scope} embedding cache does not match the index; "
                        + ("run python -m pipelines.sa.embed_v2 build" if scope != "pages"
                           else "run python -m pipelines.sa.retrieval_compare")
                    )
                batch_vectors = [normalized_vector(values) for values in VECTOR.iter_unpack(cached[0])]
                if len(batch_vectors) != len(batch):
                    raise HybridError("sa: page embedding cache is incomplete")
                vectors.extend(batch_vectors)
    except sqlite3.Error:
        raise HybridError("sa: could not read the page embedding cache") from None
    return tuple(vectors)


def load_page_vectors(cache_path, texts):
    """Load the exact cached v1 page batches created by retrieval_compare.py."""
    return load_vector_cache(cache_path, texts, scope="pages")


def embed_batch(texts, api_key, *, timeout=60.0, attempts=3):
    """Embed a list of texts with one API call. Returns (raw float32 bytes, API tokens)."""
    payload = {"model": EMBED_MODEL, "input": list(texts), "encoding_format": "base64"}
    error = "sa: embedding request failed"
    with httpx.Client() as client:
        for attempt in range(attempts):
            try:
                response = client.post(
                    EMBED_URL, json=payload, timeout=timeout,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            except httpx.TimeoutException:
                error = "sa: embedding request timed out"
            except httpx.RequestError:
                error = "sa: could not reach the embedding API"
            else:
                if 200 <= response.status_code < 300:
                    try:
                        result = response.json()
                        rows = sorted(result["data"], key=lambda row: row["index"])
                        tokens = result["usage"]["total_tokens"]
                        if (
                            result["model"] != EMBED_MODEL
                            or [row["index"] for row in rows] != list(range(len(texts)))
                            or type(tokens) is not int
                            or tokens <= 0
                        ):
                            raise ValueError
                        raw = [base64.b64decode(row["embedding"], validate=True) for row in rows]
                        if any(len(vector) != VECTOR.size for vector in raw):
                            raise ValueError
                        return b"".join(raw), tokens
                    except (KeyError, IndexError, TypeError, ValueError, binascii.Error):
                        raise HybridError("sa: embedding API returned invalid JSON") from None
                error = f"sa: embedding API returned HTTP {response.status_code}"
                if response.status_code != 429 and not 500 <= response.status_code < 600:
                    raise HybridError(error)
            if attempt + 1 < attempts:
                sleep(2 ** attempt)
    raise HybridError(error)


def embed_query(text, api_key, *, deadline):
    payload = {"model": EMBED_MODEL, "input": text, "encoding_format": "base64"}
    error = "sa: embedding request failed"
    with httpx.Client() as client:
        for attempt in range(2):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise HybridError("sa: embedding request deadline reached")
            timeout = min(ATTEMPT_TIMEOUT, remaining)
            try:
                response = client.post(
                    EMBED_URL, json=payload, timeout=timeout,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            except httpx.TimeoutException:
                error = "sa: embedding request timed out"
            except httpx.RequestError:
                raise HybridError("sa: could not reach the embedding API") from None
            else:
                if 200 <= response.status_code < 300:
                    try:
                        result = response.json()
                        row = result["data"][0]
                        tokens = result["usage"]["total_tokens"]
                        if (
                            result["model"] != EMBED_MODEL
                            or row["index"] != 0
                            or type(tokens) is not int
                            or tokens <= 0
                        ):
                            raise ValueError
                        return decode_vector(row["embedding"]), tokens
                    except (KeyError, IndexError, TypeError, ValueError):
                        raise HybridError("sa: embedding API returned invalid JSON") from None
                error = f"sa: embedding API returned HTTP {response.status_code}"
                if response.status_code != 429 and not 500 <= response.status_code < 600:
                    raise HybridError(error)
            if attempt or deadline - monotonic() <= RETRY_DELAY:
                raise HybridError(error)
            sleep(RETRY_DELAY)
    raise HybridError(error)


def vector_ranking(page_vectors, query_vector):
    return sorted(
        range(len(page_vectors)),
        key=lambda page: -math.sumprod(query_vector, page_vectors[page]),
    )


def rrf_ranking(*rankings, k=60):
    scores = Counter()
    for ranking in rankings:
        for rank, page in enumerate(ranking, 1):
            scores[page] += 1 / (k + rank)
    return [page for page, _ in scores.most_common()]
