"""Small deterministic tests for hybrid ranking and cached page vectors."""

import json
import sqlite3
import struct
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from .hybrid import EMBED_MODEL, HybridError, VECTOR, load_page_vectors, rrf_ranking, vector_ranking


class HybridTest(unittest.TestCase):
    def test_vector_ranking_uses_cosine_order(self):
        pages = ((1.0, 0.0), (0.0, 1.0), (0.8, 0.6))
        self.assertEqual(vector_ranking(pages, (1.0, 0.0)), [0, 2, 1])

    def test_rrf_rewards_pages_found_by_both_rankers(self):
        self.assertEqual(rrf_ranking([0, 1, 2], [2, 0, 1])[0], 0)

    def test_page_cache_must_match_exact_text_batch(self):
        texts = ["첫 페이지", "둘째 페이지"]
        digest = __import__("hashlib").sha256(
            json.dumps(texts, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        first = [1.0] + [0.0] * 1535
        second = [0.0, 1.0] + [0.0] * 1534
        raw = struct.pack("<1536f", *first) + struct.pack("<1536f", *second)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "vectors.sqlite3"
            with closing(sqlite3.connect(path)) as cache:
                cache.execute(
                    "CREATE TABLE batches (model TEXT, scope TEXT, digest TEXT, vectors BLOB, tokens INTEGER)"
                )
                cache.execute(
                    "INSERT INTO batches VALUES (?, ?, ?, ?, ?)",
                    (EMBED_MODEL, "pages", digest, raw, 2),
                )
                cache.commit()
            self.assertEqual(len(load_page_vectors(path, texts)), 2)
            with self.assertRaises(HybridError):
                load_page_vectors(path, ["다른 페이지"])


if __name__ == "__main__":
    unittest.main()
