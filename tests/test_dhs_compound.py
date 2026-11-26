import os
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pipelines import dhs
from pipelines.dhs import official


class CompoundQuestionTest(unittest.TestCase):
    def test_comparison_and_condition_stay_together(self):
        comparison = "HL-L2464DW와 MFC-L2885DW 중 어느 모델이 LINE 콘센트를 갖고 있나요?"
        self.assertEqual(dhs.compound_items(comparison), ())
        parts = dhs.compound_items(comparison + " 그리고 이 시리즈에서 네트워크 모델의 유선 랜은 어떤 규격인가요?")
        self.assertEqual(parts[0], comparison.rstrip("?"))
        self.assertTrue(parts[1].startswith("이 시리즈"))
        self.assertNotIn("MFC-L2885DW", parts[1])
        parts = dhs.compound_items(
            "MFC-T930DW에서 주간 출력 전에 기기가 꺼지면 어떻게 되나요? "
            "자동 종료 시간은 최대 얼마인가요?"
        )
        self.assertIn("주간 출력 전에", parts[0])
        self.assertIn("MFC-T930DW", parts[1])

    def test_indirect_question_and_comparison_do_not_split_on_conjunction_alone(self):
        self.assertEqual(dhs.compound_items("연결하고 전원이 켜졌을 때 어떻게 하나요?"), ())
        self.assertEqual(dhs.compound_items("A와 B 중 어느 쪽인가요? 아니면 C인가요?"), ())
        parts = dhs.compound_items("출력은 최대 몇 장이고, 케이블은 몇 m인가요?")
        self.assertEqual(parts, ("출력은 최대 몇 장", "케이블은 몇 m인가요"))

    def test_embedded_indirect_clause_is_one_request(self):
        # R2-E15 / EXP-085 and R2-E09 / EXP-082: "~인지/~는지" without a comma is part of one request.
        self.assertEqual(dhs.compound_items(
            "DCP-T530DW에서 용지가 급지되지 않을 때, 용지함과 제품 뒷면의 걸림 해제 커버가 "
            "어떤 상태인지 먼저 확인해야 하나요?"), ())
        self.assertEqual(dhs.compound_items(
            "DCP-T730DW의 잉크 탱크를 언제 다시 채워야 하는지 창으로 확인하고 있습니다. "
            "남은 잉크가 어느 표시까지 내려오면 보충해야 하나요?"), ())
        parts = dhs.compound_items("어떤 용지를 쓰는지, 그리고 최대 몇 장 넣을 수 있나요?")
        self.assertEqual(len(parts), 2)


class CompoundAnswerTest(unittest.TestCase):
    document = "MAN-INKJET-CVT830"
    first = f"{document}#p10"
    second = f"{document}#p11"
    quote = "이 기능은 흑백 팩스에서만 사용할 수 있습니다."

    def output(self, answer="", page=None, quote=None):
        return {
            "answer": answer, "abstained": not answer, "citations": [page] if page else [],
            "row_claims": [], "limitation": {"page": page, "quote": quote} if quote else None,
        }

    def run_answer(self, first_output, second_output, second_page=11):
        client = SimpleNamespace(responses=SimpleNamespace(create=self.provider))
        self.response = {"item_1": first_output, "item_2": second_output}
        first_question = "MFC-T930DW에서 저장 위치는 어디인가요"
        second_question = "MFC-T930DW에서 컬러 PC-FAX 수신도 가능한가요"
        original = "관련 모델: MFC-T930DW/MFC-T935DW\n" + self.quote
        pages = [
            [{"document_id": self.document, "pdf_page": 10, "text": original}],
            [{"document_id": self.document, "pdf_page": second_page, "text": original}],
        ]
        with (
            patch.object(dhs, "official_mode", return_value=True),
            patch.object(dhs, "openai_client", return_value=client),
            patch.object(dhs, "hybrid_search", return_value=([((), p) for p in pages], None)) as search,
            patch.object(dhs, "manual_table_mode", return_value="off"),
        ):
            result = dhs.answer(f"{first_question}? {second_question}?")
        self.assertEqual(search.call_args.kwargs["items"], (first_question, second_question))
        return result

    def provider(self, **kwargs):
        self.request = json.loads(kwargs["input"])
        return SimpleNamespace(
            status="completed", model=official.GENERATION_MODEL, output_text=json.dumps(self.response),
            usage=SimpleNamespace(input_tokens=10, output_tokens=20, total_tokens=30),
        )

    def test_two_answers_keep_independent_citations(self):
        result = self.run_answer(self.output("기기의 메모리", self.first),
                                 self.output("흑백에서만 가능합니다.", self.second, self.quote))
        self.assertFalse(result["abstained"])
        self.assertEqual([source["pdf_page"] for source in result["evidence"]], [10, 11])
        self.assertIn("PDF 10쪽", result["answer"])
        self.assertIn("PDF 11쪽", result["answer"])

    def test_shared_page_is_sent_and_reported_once(self):
        result = self.run_answer(self.output("제품 메모리", self.first),
                                 self.output("흑백만 가능합니다.", self.first, self.quote), second_page=10)
        self.assertEqual(len(self.request["source_texts"]), 1)
        self.assertEqual(len(result["evidence"]), 1)
        self.assertEqual(result["answer"].count("PDF 10쪽"), 2)

    # v1: an item may cite only its own pages. Under DH_ANSWER_POLICY=v2 a page sent for a
    # sibling item with a matching model scope is accepted (test_dhs_day4_fixes).
    @patch.dict(os.environ, {"DH_ANSWER_POLICY": "v1"})
    def test_invalid_item_proof_preserves_the_supported_item(self):
        for invalid in (
            self.output("컬러는 지원하지 않습니다.", self.second),
            self.output("흑백에서만 가능합니다.", self.second, "다른 원문에서 가져온 인용"),
            self.output("컬러는 지원하지 않습니다.", self.first, self.quote),
        ):
            with self.subTest(invalid=invalid):
                result = self.run_answer(self.output("제품 메모리", self.first), invalid)
                self.assertFalse(result["abstained"])
                self.assertIn("제품 메모리", result["answer"])
                self.assertIn(official.ABSTENTION, result["answer"])
                self.assertEqual([source["pdf_page"] for source in result["evidence"]], [10])

    def test_no_supported_items_returns_empty_evidence(self):
        result = self.run_answer(self.output(), self.output())
        self.assertTrue(result["abstained"])
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["answer"], official.ABSTENTION)
