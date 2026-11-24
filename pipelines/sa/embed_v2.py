"""Build or check the v2 page-embedding cache used only by SA_RETRIEVER=hybrid.

The cache is a separate file (data/.indexes/sa/embeddings_v2.sqlite3) with its own
scope, so v1 vectors in retrieval_embeddings.sqlite3 are never reused for v2.
Every page of pages_v2.json.gz is embedded with text-embedding-3-small.

    python -m pipelines.sa.embed_v2 build   # calls the embedding API for missing batches
    python -m pipelines.sa.embed_v2 check   # offline: confirms the cache matches the index

Completed batches are saved immediately, so an interrupted build resumes without
paying for the same pages again. The API key is read from the environment or
pipelines/sa/.env and is never printed or written to the report.
"""

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from .hybrid import BATCH_SIZE, EMBED_MODEL, HybridError, batch_digest, embed_batch, load_vector_cache

SCOPE = "pages_v2"
CACHE_NAME = "embeddings_v2.sqlite3"
INPUT_RATE_PER_MILLION = 0.02
REPORT = Path(__file__).with_name("artifacts") / "embeddings_v2_build.json"


def cache_path(data_dir):
    return Path(data_dir) / ".indexes" / "sa" / CACHE_NAME


def text_fingerprint(texts):
    return hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode("utf-8")).hexdigest()


def open_cache(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    cache = sqlite3.connect(path)
    cache.execute("""
        CREATE TABLE IF NOT EXISTS batches (
            model TEXT NOT NULL, scope TEXT NOT NULL, digest TEXT NOT NULL,
            vectors BLOB NOT NULL, tokens INTEGER NOT NULL,
            PRIMARY KEY (model, scope, digest)
        )
    """)
    cache.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    return cache


def build(texts, path, api_key, *, fetch=embed_batch, log=print):
    """Embed every missing batch of ``texts`` and return an honest usage report."""
    if not texts:
        raise ValueError("sa: the v2 index has no pages to embed")
    started = perf_counter()
    report = {
        "model": EMBED_MODEL, "scope": SCOPE, "pages": len(texts),
        "batches": 0, "cached_batches": 0, "api_calls": 0,
        "api_tokens_this_run": 0, "tokens_all_batches": 0,
    }
    with closing(open_cache(path)) as cache:
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start + BATCH_SIZE]
            digest = batch_digest(batch)
            report["batches"] += 1
            row = cache.execute(
                "SELECT tokens FROM batches WHERE model = ? AND scope = ? AND digest = ?",
                (EMBED_MODEL, SCOPE, digest),
            ).fetchone()
            if row is not None:
                report["cached_batches"] += 1
                report["tokens_all_batches"] += row[0]
                continue
            if not api_key:
                raise HybridError("sa: OPENAI_API_KEY is required to embed missing v2 pages")
            raw, tokens = fetch(batch, api_key)
            report["api_calls"] += 1
            report["api_tokens_this_run"] += tokens
            report["tokens_all_batches"] += tokens
            with cache:
                cache.execute(
                    "INSERT OR REPLACE INTO batches VALUES (?, ?, ?, ?, ?)",
                    (EMBED_MODEL, SCOPE, digest, raw, tokens),
                )
            log(f"sa: embedded pages {start + len(batch)}/{len(texts)} ({tokens:,} tokens)")
        with cache:
            for key, value in (
                ("model", EMBED_MODEL), ("scope", SCOPE), ("pages", str(len(texts))),
                ("text_fingerprint", text_fingerprint(texts)),
                ("completed_at", datetime.now(timezone.utc).isoformat(timespec="seconds")),
            ):
                cache.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
    # Every page must load back from the cache before the build counts as complete.
    vectors = load_vector_cache(path, texts, scope=SCOPE)
    report["vectors_loaded"] = len(vectors)
    report["text_fingerprint"] = text_fingerprint(texts)
    report["seconds"] = round(perf_counter() - started, 3)
    report["estimated_cost_usd_this_run"] = round(
        report["api_tokens_this_run"] * INPUT_RATE_PER_MILLION / 1_000_000, 8,
    )
    report["estimated_cost_usd_all_batches"] = round(
        report["tokens_all_batches"] * INPUT_RATE_PER_MILLION / 1_000_000, 8,
    )
    return report


def v2_page_texts():
    """Load the page texts of the local v2 index, refusing a v1 index."""
    os.environ["SA_DATASET_VERSION"] = "v2"
    from . import index_location, load_index

    index = load_index(*index_location())
    if index.get("dataset_version") != "v2":
        raise ValueError("sa: pages_v2.json.gz is not a v2 index; rebuild it with SA_DATASET_VERSION=v2")
    return [chunk["text"] for chunk in index["chunks"]]


def main():
    parser = argparse.ArgumentParser(description="Build or check the v2 embedding cache for SA hybrid retrieval.")
    parser.add_argument("command", choices=("build", "check"))
    args = parser.parse_args()

    from . import DATA_DIR
    from .generation import local_settings, require_official_models

    texts = v2_page_texts()
    path = cache_path(DATA_DIR)
    if args.command == "check":
        if not path.is_file():
            raise SystemExit(f"{path} missing. Run python -m pipelines.sa.embed_v2 build first.")
        vectors = load_vector_cache(path, texts, scope=SCOPE)
        print(f"sa: v2 embedding cache OK ({len(vectors)} pages, {EMBED_MODEL})")
        return

    settings = local_settings()
    require_official_models(settings)
    api_key = os.environ.get("OPENAI_API_KEY", settings.get("OPENAI_API_KEY", "")).strip()
    report = build(texts, path, api_key)
    report["cache_file"] = path.name
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"sa: v2 embedding cache ready: {report['vectors_loaded']} pages, "
        f"API calls {report['api_calls']}, API tokens this run {report['api_tokens_this_run']:,} "
        f"(~${report['estimated_cost_usd_this_run']:.6f}). Report: {REPORT}"
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
