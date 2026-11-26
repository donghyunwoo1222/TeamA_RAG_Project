"""A compound item sends at most COMPOUND_ITEM_PAGES excerpts, plus pages the draft or a row needs."""

import unittest

from pipelines.dhs import official

DRAFT = {"abstained": True, "answer": "", "evidence": []}


def excerpts(count):
    return {f"MAN-INKJET-CVT830#p{n}": f"발췌 {n}" for n in range(1, count + 1)}


class CompoundPageCapTest(unittest.TestCase):
    def test_keeps_the_first_pages_in_order(self):
        kept = official.capped_pages(excerpts(9), DRAFT, None, 5)
        self.assertEqual(list(kept), [f"MAN-INKJET-CVT830#p{n}" for n in range(1, 6)])

    def test_keeps_pages_the_draft_or_a_row_needs(self):
        draft = {"abstained": False, "answer": "a", "evidence": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 8}]}
        grounding = {"rows": {"r": {"core": ["MAN-INKJET-CVT830#p9"], "scope": [], "notes": {}}}}
        kept = official.capped_pages(excerpts(9), draft, grounding, 5)
        self.assertIn("MAN-INKJET-CVT830#p8", kept)
        self.assertIn("MAN-INKJET-CVT830#p9", kept)
        self.assertEqual(len(kept), 7)

    def test_no_cap_or_short_list_is_unchanged(self):
        self.assertEqual(official.capped_pages(excerpts(9), DRAFT, None, None), excerpts(9))
        self.assertEqual(official.capped_pages(excerpts(3), DRAFT, None, 5), excerpts(3))


if __name__ == "__main__":
    unittest.main()
