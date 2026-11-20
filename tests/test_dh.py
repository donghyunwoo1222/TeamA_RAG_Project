import unittest
from unittest.mock import patch

from pipelines import dh


class QuietModeTest(unittest.TestCase):
    def test_uses_model_specific_procedure_from_retrieved_page(self):
        page = {
            "document_id": "manual",
            "pdf_page": 12,
            "text": (
                "인쇄 소음 감소\n정숙 모드를 켜면 인쇄 속도가 느려집니다.\n"
                "DCP-T100DW/\nDCP-T200DW\n1. 메뉴를 누릅니다.\n"
                "a. [Options ( 옵션)]을 선택합니다.\n"
                "MFC-T300DW\n1. 설정을 누릅니다.\n"
                "a. [다른 메뉴]를 선택합니다.\n"
            ),
        }
        with patch.object(dh, "search", return_value=[page]):
            result = dh.answer("DCP-T200DW의 저소음 모드를 어떻게 켜나요?")
            unsupported = dh.answer("DCP-T400DW의 저소음 모드를 어떻게 켜나요?")
        self.assertFalse(result["abstained"])
        self.assertIn("메뉴 → 옵션", result["answer"])
        self.assertIn("인쇄 속도가 느려집니다", result["answer"])
        self.assertEqual(result["evidence"], [{"document_id": "manual", "pdf_page": 12}])
        self.assertTrue(unsupported["abstained"])
        self.assertEqual(unsupported["evidence"], [])
