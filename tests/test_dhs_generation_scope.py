import os
import unittest
from unittest.mock import patch

from pipelines.dhs.generation_evidence import model_branches, select_excerpts


def page(doc, number, text):
    return f"{doc}#p{number}", {"document_id": doc, "pdf_page": number, "text": text}


class GenerationScopeTest(unittest.TestCase):
    context = dict([
        page("MAN-INKJET-CVT830", 108, "이메일 첨부 파일 인쇄\n첨부 파일은 최대 10개까지 인쇄합니다."),
        page("MAN-LASER-CVL2508", 76, "이메일 첨부 파일 인쇄\n첨부 파일은 최대 10개까지 인쇄합니다."),
    ])
    draft = {"abstained": True, "evidence": []}

    def setUp(self):
        flag = patch.dict(os.environ, {"DH_EVIDENCE_RERANK": "on"})
        flag.start()
        self.addCleanup(flag.stop)

    def test_off_keeps_every_document(self):
        with patch.dict(os.environ, {"DH_EVIDENCE_RERANK": "off"}):
            pages = select_excerpts("DCP-T830DW 이메일 첨부 파일은 몇 개까지 인쇄하나요?", self.context, self.draft, None)
        self.assertEqual(set(pages), set(self.context))

    def test_drops_another_product_lines_document(self):
        pages = select_excerpts("DCP-T830DW 이메일 첨부 파일은 몇 개까지 인쇄하나요?", self.context, self.draft, None)
        self.assertEqual(list(pages), ["MAN-INKJET-CVT830#p108"])

    def test_compound_item_uses_the_original_questions_model(self):
        pages = select_excerpts("첨부 파일은 몇 개까지 인쇄하나요?", self.context, self.draft, None,
                                original_question="DCP-T830DW 이메일 첨부 파일은 몇 개까지 인쇄하나요?")
        self.assertEqual(list(pages), ["MAN-INKJET-CVT830#p108"])

    def test_keeps_all_documents_without_a_known_model(self):
        for question in ("이메일 첨부 파일은 몇 개까지 인쇄하나요?", "MFC-J1010DW 이메일 첨부 파일은 몇 개까지 인쇄하나요?"):
            pages = select_excerpts(question, self.context, self.draft, None)
            self.assertEqual(set(pages), set(self.context))

    def test_sends_the_requested_models_procedure_branch_whole(self):
        page_text = "\n".join([
            "F/T 벨울림 설정", "관련 모델: MFC-L2800DW/MFC-L2805DW/MFC-L2820DW/",
            "MFC-L2885DW", ">> MFC-L2800DW/MFC-L2805DW", ">> MFC-L2820DW/",
            "MFC-L2885DW", "MFC-L2800DW/MFC-L2805DW", "1. 메뉴를 누릅니다.",
            "5. [F/T 벨 시간] 옵션을 표시한 다음 OK를 누릅니다.", "MFC-L2820DW/MFC-L2885DW",
            "1. [설정] > [모든 설정] > [F/T 벨 시간]를 누릅니다.",
        ])
        lead, kept = model_branches(page_text, {"MFC-L2805DW"})
        self.assertIn(">> MFC-L2820DW/MFC-L2885DW", lead)
        self.assertEqual(kept.splitlines()[0], "MFC-L2800DW/MFC-L2805DW")
        self.assertIn("5. [F/T 벨 시간]", kept)
        self.assertNotIn("[모든 설정]", kept)
        self.assertIsNone(model_branches(page_text, {"DCP-T830DW"}))
        both = model_branches(page_text, {"MFC-L2805DW", "MFC-L2885DW"})[1]
        self.assertIn("[모든 설정]", both)


if __name__ == "__main__":
    unittest.main()
