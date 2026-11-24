"""Tests for generic cross-page parent/child chunk construction."""

import unittest

from .structured import make_index


class StructuredChunkTest(unittest.TestCase):
    def test_continuation_page_stays_in_model_parent(self):
        pages = [
            {
                "document_id": "manual", "pdf_page": 10,
                "text": "Home > 관리 > 청소\n청소\nDCP-T100DW/DCP-T200DW\n1. 시작합니다.\n2. 닦습니다.",
            },
            {
                "document_id": "manual", "pdf_page": 11,
                "text": "3. 다시 끼웁니다.\n주의\n마를 때까지 사용하지 마십시오.",
            },
            {
                "document_id": "manual", "pdf_page": 12,
                "text": "Home > 관리 > 다른 절\n다른 내용",
            },
        ]
        data = make_index(pages)
        parent = next(p for p in data["parents"] if "DCP-T100DW" in p["applicable_models"])
        self.assertEqual(parent["source_pages"], [10, 11])
        children = [c for c in data["children"] if c["parent_id"] == parent["parent_id"]]
        self.assertEqual(sorted({page for child in children for page in child["source_pages"]}), [10, 11])
        self.assertTrue(any("마를 때까지" in child["text"] for child in children))


if __name__ == "__main__":
    unittest.main()
