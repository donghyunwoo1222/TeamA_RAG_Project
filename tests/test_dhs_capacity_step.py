import os
import unittest
from unittest.mock import patch

from pipelines import dhs
from pipelines.dhs.manual_rows import add_row_evidence, capacity_answer, generation_grounding, restore_rows
from pipelines.dhs.official import answer_input


class CapacityAndStepTest(unittest.TestCase):
    def test_dedup_keeps_raw_row_evidence_and_omits_the_duplicate_summary(self):
        model = "MFC-L2885DW"
        doc = "MAN-LASER-CVL2508"
        question = f"{model} 동보 전송의 최대 위치는 몇 개인가요?"
        chunks = [{
            "document_id": doc, "pdf_page": 1,
            "text": f"Home > 부록 > 사양\n일반 사양\n• {model}\n팩스 사양\n동보 전송 • ({model})\n250 위치",
        }]
        row_index = dhs.lexical_index(restore_rows(chunks, [doc]))
        pages = add_row_evidence(chunks, question, row_index, [0])
        grounding = generation_grounding(question, pages, row_index)
        key = f"{doc}#p1"
        summary = f"행 요약: {model} → 250 위치"
        with patch.dict(os.environ, {"DH_EVIDENCE_DEDUP": "off"}):
            request, context, _, _ = answer_input(question, pages, {"abstained": True}, grounding)
        self.assertIn(summary, request["pages"][key].splitlines())
        with patch.dict(os.environ, {"DH_EVIDENCE_DEDUP": "on"}):
            request, context, _, _ = answer_input(question, pages, {"abstained": True}, grounding)
        self.assertIn(summary, context[key]["text"])
        self.assertNotIn("행 요약:", request["pages"][key])
        self.assertIn("250 위치", request["pages"][key].splitlines())
        self.assertEqual(request["grounding"]["rows"], grounding["rows"])

    def test_capacity_uses_each_named_item_with_its_own_value(self):
        model = "MFC-L2885DW"
        doc = "MAN-LASER-CVL2508"
        chunks = [
            {"document_id": doc, "pdf_page": 1, "text": (
                f"Home > 부록 > 사양\n일반 사양\n• {model}\n팩스 사양\n"
                f"이 기능은 MFC 모델에서 사용할 수 있습니다.\n주소록 ({model})\n200 위치"
            )},
            {"document_id": doc, "pdf_page": 2, "text": (
                f"그룹 최대 20\n동보 전송 • ({model})\n250 위치"
            )},
        ]
        row_index = dhs.lexical_index(restore_rows(chunks, [doc]))
        for question, expected in (
            (f"{model}의 주소록에는 최대 몇 개의 위치를 저장하고, 그룹은 최대 몇 개까지 만들 수 있나요?", ("200 위치", "최대 20")),
            (f"{model} 동보 전송의 최대 위치는 몇 개인가요?", ("250 위치",)),
            (f"{model} 동보 전송 그룹은 최대 몇 개 만들 수 있나요?", ("최대 20",)),
        ):
            context = add_row_evidence([], question, row_index, dhs.lexical_ranking(row_index, question, 6))
            answer = capacity_answer(question, generation_grounding(question, context, row_index))
            self.assertTrue(all(phrase in answer["answer"] for phrase in expected))
            if "200 위치" in expected:
                self.assertNotIn("250 위치", answer["answer"])
                self.assertEqual({source["pdf_page"] for source in answer["evidence"]}, {1, 2})

    def test_next_step_expands_once_and_respects_model_and_question_scope(self):
        doc = "QSG-INKJET-CVT830"
        model = "DCP-T835DW"
        chunks = [
            {"document_id": doc, "pdf_page": 3, "step": "5", "text": "수동 설정은 6단계로 이동합니다."},
            {"document_id": doc, "pdf_page": 4, "step": "6", "text": "케이블을 연결합니다. 끝나면 7단계로 이동합니다.",
             "models": [model]},
            {"document_id": doc, "pdf_page": 4, "step": "6", "text": "다른 모델의 연결 절차", "models": ["MFC-T930DW"]},
            {"document_id": doc, "pdf_page": 5, "step": "7", "text": "다음 단계의 다음 단계"},
        ]
        question = f"{model} 5단계에서 넘어간 그다음 단계에서는 무엇을 하나요?"
        pages = dhs.citation_pages(chunks, question, [0])
        self.assertEqual([p["pdf_page"] for p in pages], [3, 4])
        self.assertIn("케이블을 연결", pages[1]["text"])
        self.assertNotIn("다른 모델", pages[1]["text"])
        pages = dhs.citation_pages(chunks, f"{model} 5단계에서 어디로 이동하나요?", [0])
        self.assertEqual([p["pdf_page"] for p in pages], [3])


if __name__ == "__main__":
    unittest.main()
