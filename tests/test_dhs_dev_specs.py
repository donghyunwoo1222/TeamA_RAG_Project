import unittest

from pipelines.dhs.manual_rows import specification_answer, specification_kind


class SpecificationAnswersTest(unittest.TestCase):
    def test_lan_scope_checks_each_model_and_preserves_the_source(self):
        key = "MAN-LASER-CVL2508#p627"
        included, outside = "DCP-L2605DW", "HL-L2464DW"
        grounding = {
            "requested_models": [included, outside],
            "source_models": {key: [included, outside]},
            "unknown_models": [],
            "rows": {
                "lan-row": {"kind": "wired_lan", "core": [key], "models": [included],
                            "display": "10Base-T/100Base-TX"},
            },
        }
        question = f"{included}와 {outside} 중 유선 LAN을 지원하는 모델은?"
        result = specification_answer(question, grounding)
        self.assertIn(f"{included}는 유선 LAN(10Base-T/100Base-TX)을 지원", result["answer"])
        self.assertIn(f"{outside}는 설명서의 해당 유선 LAN 적용 모델 목록에 없습니다", result["answer"])
        self.assertEqual(result["evidence"], [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 627}])
        grounding["requested_models"] = [outside]
        grounding["rows"]["lan-row"]["models"] = []
        result = specification_answer(f"{outside}에서 유선 LAN 지원되나요?", grounding)
        self.assertTrue(result["abstained"])
        self.assertEqual(result["evidence"], [])

    def test_connection_guide_and_settings_questions_keep_their_scope(self):
        for question in (
            "빠른 설정 가이드에서 DCP-L2605DW 유선 LAN 케이블은 무엇을 쓰나요?",
            "DCP-L2605DW 무선 및 유선 LAN을 지원하나요?",
            "DCP-L2605DW 인쇄 설정을 어떻게 변경하나요?",
        ):
            with self.subTest(question=question):
                self.assertIsNone(specification_kind(question))
        self.assertEqual(specification_kind("DCP-L2605DW의 인쇄 기술은 무엇인가요?"), "print_technology")
        self.assertEqual(specification_kind("DCP-L2605DW 유선 LAN 케이블 규격은?"), "wired_cable")


if __name__ == "__main__":
    unittest.main()
