"""Day-2 dataset isolation and QSG citation contract; no network requests."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from . import (answer_from_results, dataset_version, documents, page_index_path,
               search, QUICK_GUIDES, load_bm25)
from .generation import response_usage


class Day2Test(unittest.TestCase):
    def test_qsg_continuation_without_model_name_remains_a_candidate(self):
        data = {"chunks": [{"document_id": "QSG-LASER-CVL2480", "text": "無線 설정"}]}
        load_bm25.cache_clear()
        with patch("pipelines.sa.load_index", return_value=data):
            _, scopes = load_bm25("test-index", 1)
        self.assertIn("MFC-L2885DW", scopes[0])
        self.assertNotIn("DCP-T530DW", scopes[0])
        load_bm25.cache_clear()

    def test_v2_is_opt_in_and_has_four_documents(self):
        with patch.dict(os.environ, {"SA_DATASET_VERSION": "v1"}):
            self.assertEqual(len(documents()), 2)
            old_path = page_index_path(Path("data"))
        with patch.dict(os.environ, {"SA_DATASET_VERSION": "v2"}):
            self.assertEqual(len(documents()), 4)
            self.assertEqual(len(QUICK_GUIDES), 2)
            self.assertNotEqual(old_path, page_index_path(Path("data")))

    def test_invalid_dataset_and_stale_experimental_retrievers_fail(self):
        with patch.dict(os.environ, {"SA_DATASET_VERSION": "unknown"}):
            with self.assertRaises(ValueError):
                dataset_version()
        with patch.dict(os.environ, {"SA_DATASET_VERSION": "v2"}):
            for retriever in ("structured", "hybrid"):
                with self.assertRaisesRegex(ValueError, "not validated"):
                    search("설정", retriever=retriever)

    def test_each_qsg_citation_keeps_its_own_pdf_page_and_usage(self):
        for doc, page in [("QSG-INKJET-CVT830", 7), ("QSG-LASER-CVL2480", 2)]:
            chunk_id = f"{doc}#p{page}"
            chunks = [{"document_id": doc, "pdf_page": page,
                       "text": "설정 근거", "button_glyphs_fixed": True}]
            generated = {"answer": "설정 안내", "abstained": False,
                         "citation_ids": [chunk_id],
                         "usage": response_usage("gpt-6-luna", 120, 20)}
            with patch("pipelines.sa.generate", return_value=generated):
                result = answer_from_results("설정 방법", chunks)
            self.assertEqual(result["evidence"], [{"document_id": doc, "pdf_page": page}])
            self.assertEqual(result["usage"]["total_tokens"], 140)
            self.assertIs(result["usage"]["cache_hit"], False)


if __name__ == "__main__":
    unittest.main()
