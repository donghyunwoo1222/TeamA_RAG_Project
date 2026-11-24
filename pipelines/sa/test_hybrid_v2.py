"""Offline tests for the opt-in v2 hybrid retriever. No network or API key is used."""

import base64
import gzip
import importlib
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from . import embed_v2, hybrid
sa = importlib.import_module(__package__)

DIM = 1536
CHUNKS = [
    {"document_id": "MAN-LASER-CVL2508", "pdf_page": 1, "text": "토너 절약 모드 설정 HL-L2464DW", "button_glyphs_fixed": True},
    {"document_id": "MAN-LASER-CVL2508", "pdf_page": 2, "text": "드럼 유니트 청소 방법", "button_glyphs_fixed": True},
    {"document_id": "MAN-INKJET-CVT830", "pdf_page": 3, "text": "잉크 탱크 다시 채우기", "button_glyphs_fixed": True},
]


def unit(position):
    values = [0.0] * DIM
    values[position] = 1.0
    return values


def fake_fetch(calls):
    def fetch(batch, api_key):
        calls.append((list(batch), api_key))
        raw = b"".join(struct.pack(f"<{DIM}f", *unit(i)) for i, _ in enumerate(batch))
        return raw, 7 * len(batch)
    return fetch


class V2HybridTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.data = Path(self.folder.name)
        index = self.data / ".indexes" / "sa" / "pages_v2.json.gz"
        index.parent.mkdir(parents=True)
        with gzip.open(index, "wt", encoding="utf-8") as stream:
            json.dump({"dataset_version": "v2", "chunks": CHUNKS, "idf": {}, "postings": {}}, stream)
        self.env = patch.dict(os.environ, {"SA_DATASET_VERSION": "v2"})
        self.env.start()
        self.data_dir = patch.object(sa, "DATA_DIR", self.data)
        self.data_dir.start()
        self.settings = patch.object(sa, "local_settings", return_value={})
        self.settings.start()
        for cached in (sa.load_index, sa.load_bm25, sa.load_hybrid_pages):
            cached.cache_clear()

    def tearDown(self):
        for cached in (sa.load_index, sa.load_bm25, sa.load_hybrid_pages):
            cached.cache_clear()
        self.settings.stop()
        self.data_dir.stop()
        self.env.stop()
        self.folder.cleanup()

    def build_cache(self, texts=None):
        calls = []
        report = embed_v2.build(texts or [c["text"] for c in CHUNKS], embed_v2.cache_path(self.data),
                                "mock-key", fetch=fake_fetch(calls), log=lambda _: None)
        return report, calls

    def test_build_reports_real_tokens_and_resumes_without_new_calls(self):
        report, calls = self.build_cache()
        self.assertEqual((report["api_calls"], report["api_tokens_this_run"], report["vectors_loaded"]), (1, 21, 3))
        again, calls_again = self.build_cache()
        self.assertEqual((again["api_calls"], again["api_tokens_this_run"], again["cached_batches"]), (0, 0, 1))
        self.assertEqual(calls_again, [])

    def test_build_without_key_fails_instead_of_faking_vectors(self):
        with self.assertRaises(hybrid.HybridError):
            embed_v2.build(["새 페이지"], embed_v2.cache_path(self.data), "", log=lambda _: None)

    def test_v2_uses_its_own_cache_file_and_scope(self):
        self.build_cache()
        path, _, scope = sa.hybrid_cache_location()
        self.assertEqual((path.name, scope), ("embeddings_v2.sqlite3", "pages_v2"))
        with patch.dict(os.environ, {"SA_DATASET_VERSION": "v1"}):
            with self.assertRaises(FileNotFoundError) as caught:
                sa.hybrid_cache_location()
        self.assertIn("retrieval_embeddings.sqlite3", str(caught.exception))

    def test_hybrid_is_rrf_of_bm25_and_vectors_and_bm25_is_unchanged(self):
        self.build_cache()
        question = "드럼 청소"
        bm25 = sa.search(question, retriever="bm25", limit=3)
        # Query vector points at page 3, which BM25 does not find at all.
        hybrid_result = sa.search(question, retriever="hybrid", limit=3, query_vector=tuple(unit(2)))
        self.assertEqual(bm25[0]["pdf_page"], 2)
        self.assertEqual([c["pdf_page"] for c in hybrid_result], [2, 3, 1])
        self.assertEqual(sa.search(question, limit=3), bm25)  # default retriever stays BM25

    def test_stale_cache_fails_before_any_embedding_call(self):
        self.build_cache(texts=["다른 텍스트 1", "다른 텍스트 2", "다른 텍스트 3"])
        with patch.object(sa, "embed_query") as embed:
            with self.assertRaises(hybrid.HybridError):
                sa.search("드럼", retriever="hybrid", query_vector=None)
        embed.assert_not_called()

    def test_live_query_embedding_is_reported(self):
        self.build_cache()
        seen = []
        with patch.dict(os.environ, {"OPENAI_API_KEY": "mock-key"}), \
             patch.object(sa, "embed_query", return_value=(tuple(unit(1)), 5)) as embed:
            sa.search("드럼 청소", retriever="hybrid", on_embedding_usage=lambda u, m: seen.append((u, m)))
        embed.assert_called_once()
        self.assertEqual(seen, [({"input_tokens": 5}, "text-embedding-3-small")])

    def test_structured_stays_blocked_for_v2(self):
        with self.assertRaises(ValueError):
            sa.search("드럼", retriever="structured")

    def test_server_prepare_requires_v2_cache_for_hybrid(self):
        with patch.dict(os.environ, {"SA_RETRIEVER": "hybrid"}):
            with self.assertRaises(FileNotFoundError) as caught:
                sa.prepare_server()
            self.assertIn("embed_v2 build", str(caught.exception))
            self.build_cache()
            sa.prepare_server()  # loads and validates the v2 vectors


class EmbedBatchTest(unittest.TestCase):
    def client(self, payload, status=200):
        transport = httpx.MockTransport(lambda request: httpx.Response(status, json=payload))
        real_client = httpx.Client
        return patch.object(hybrid.httpx, "Client", lambda: real_client(transport=transport))

    def payload(self, model="text-embedding-3-small"):
        vector = base64.b64encode(struct.pack(f"<{DIM}f", *unit(0))).decode()
        return {"model": model, "data": [{"index": 0, "embedding": vector}], "usage": {"total_tokens": 4}}

    def test_valid_response_returns_vectors_and_api_tokens(self):
        with self.client(self.payload()):
            raw, tokens = hybrid.embed_batch(["질문"], "mock-key")
        self.assertEqual((len(raw), tokens), (hybrid.VECTOR.size, 4))

    def test_other_model_is_rejected(self):
        with self.client(self.payload("text-embedding-3-large")):
            with self.assertRaises(hybrid.HybridError):
                hybrid.embed_batch(["질문"], "mock-key")

    def test_client_error_is_not_retried_or_hidden(self):
        with self.client({"error": "bad"}, status=400):
            with self.assertRaises(hybrid.HybridError) as caught:
                hybrid.embed_batch(["질문"], "mock-key")
        self.assertIn("HTTP 400", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
