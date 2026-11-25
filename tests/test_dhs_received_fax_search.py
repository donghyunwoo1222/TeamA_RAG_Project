import unittest
from unittest.mock import patch

from pipelines import dhs


INK = "MAN-INKJET-CVT830"
LASER = "MAN-LASER-CVL2508"
PHRASE = "수신한 팩스를 컴퓨터로 전송"
TITLE = f"Home > 팩스 > PC-FAX 수신 기능을 사용하여 {PHRASE}(Windows만 해당)"


class ReceivedFaxSearchTest(unittest.TestCase):
    def setUp(self):
        self.index = {"chunks": [
            {"document_id": INK, "pdf_page": 10,
             "text": f"{TITLE}\n관련 모델: MFC-T930DW/MFC-T935DW"},
            {"document_id": LASER, "pdf_page": 20,
             "text": f"{TITLE}\n관련 모델: MFC-L2805DW/\nMFC-L2880DWXL"},
            {"document_id": INK, "pdf_page": 30,
             "text": f"Home > 스캔 > 파일 전송\n관련 모델: MFC-T935DW\n{PHRASE}"},
            {"document_id": INK, "pdf_page": 10, "text": "Existing excerpt"},
            {"document_id": INK, "pdf_page": 40, "text": TITLE},
        ]}

    def test_query_preserves_model_conditions_negation_and_units(self):
        question = "MFC-L2880DWXL에서 받은 팩스를 2시간 후 PC로 보내지 못하나요?"
        with patch.object(dhs, "lexical_ranking", return_value=[2, 4, 0, 1]) as rank:
            self.assertEqual(dhs.received_fax_candidates(self.index, question, []), [1])
        rank.assert_called_once_with(self.index, f"{question} {PHRASE}", 8)

    def test_same_source_page_is_preserved_without_duplicate(self):
        question = "MFC-T935DW에서 들어온 팩스를 PC로 옮길 수 있나요?"
        original = [3]
        with patch.object(dhs, "lexical_ranking", return_value=[0, 1]):
            self.assertEqual(dhs.received_fax_candidates(self.index, question, original), [])
        self.assertEqual(original, [3])

    def test_scope_is_required_for_new_pages(self):
        with patch.object(dhs, "lexical_ranking", return_value=[0, 1, 2, 4]):
            for model in ("DCP-T830DW", "MFC-T9999DW"):
                with self.subTest(model=model):
                    question = f"{model}에서 받은 팩스를 PC로 보내나요?"
                    self.assertEqual(dhs.received_fax_candidates(self.index, question, []), [])

    def test_other_functions_and_destinations_do_not_trigger_retrieval(self):
        questions = [
            "MFC-T935DW에서 스캔한 문서를 PC로 보내나요?",
            "MFC-L2805DW에서 받은 팩스를 PC 말고 다른 팩스로 넘기려면?",
            "MFC-L2805DW에서 받은 팩스를 PC로 보내지 말고 다른 제품으로 넘기려면?",
            "MFC-L2805DW에서 받은 팩스를 컴퓨터로 전송 말고 착신 번호로 전달하려면?",
            "MFC-T935DW에서 받은 팩스 대신 스캔 결과를 PC로 보내는 방법은?",
            "MFC-T935DW에서 받은 팩스는 확인했어요. 스캔한 문서를 PC로 보내나요?",
            "MFC-T935DW에서 받은 팩스를 PC에서 받아볼 수 있나요?",
            "MFC-T935DW에서 받은 팩스를 APC로 보내나요?",
        ]
        with patch.object(dhs, "lexical_ranking") as rank:
            for question in questions:
                with self.subTest(question=question):
                    self.assertEqual(dhs.received_fax_candidates(self.index, question, []), [])
        rank.assert_not_called()


if __name__ == "__main__":
    unittest.main()
