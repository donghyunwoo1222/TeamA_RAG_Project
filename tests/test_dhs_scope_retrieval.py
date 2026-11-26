import unittest

from pipelines.dhs.manual_rows import restore_rows, verify_values
from pipelines.dhs.setup_guide import INK, include_phone_scope, phone_scope_answer


class ScopeRetrievalTest(unittest.TestCase):
    def test_distinguishes_scanning_area_and_document_size(self):
        doc = "MAN-INKJET-CVT830"
        model = "DCP-T730DW"
        pages = [
            {"document_id": doc, "pdf_page": 1, "text": (
                f"Home > 부록 > 사양\n일반 사양\n• {model}\n문서 크기 사양\n"
                "스캐너 유리 폭 최대 215.9mm\n스캐너 유리 길이 최대 297mm"
            )},
            {"document_id": doc, "pdf_page": 2, "text": (
                "스캐너 사양\n스캔 너비 및 길이\n(단면 문서)\n(스캐너 유리)\n폭: 최대 213.9mm\n길이: 최대 295mm"
            )},
        ]
        rows = {row["kind"]: row for row in restore_rows(pages, [doc])}
        self.assertEqual(set(rows), {"glass_document", "glass_scan_area"})
        self.assertEqual(rows["glass_document"]["source_pages"], [1])
        area = rows["glass_scan_area"]
        grounding = {"requested_models": [model], "rows": {area["row_id"]: {**area, "core": [f"{doc}#p2"]}}}
        result = {"answer": "폭 215.9 mm, 길이 297 mm", "abstained": False,
                  "evidence": [{"document_id": doc, "pdf_page": 1}]}
        fixed = verify_values(result, f"{model} 스캐너 유리 스캔 폭과 길이는?", grounding, {"chunks": list(rows.values())})
        self.assertIn("213.9 mm", fixed["answer"])
        self.assertIn("295 mm", fixed["answer"])
        self.assertEqual(fixed["evidence"], [{"document_id": doc, "pdf_page": 2}])

    def test_phone_scope_handles_included_and_excluded_models(self):
        existing = [{"document_id": INK, "pdf_page": 2, "text": "기존 단계"}]
        for model, needs_phone in (("DCP-T830DW", False), ("MFC-T935DW", True)):
            with self.subTest(model=model):
                question = f"{model} 초기 설정에서 전화선 연결을 해야 하나요?"
                context = include_phone_scope(existing, question)
                self.assertEqual(len(context), 1)
                self.assertTrue(context[0]["text"].endswith("기존 단계"))
                result = phone_scope_answer(question, context)
                self.assertFalse(result["abstained"])
                self.assertEqual(result["evidence"], [{"document_id": INK, "pdf_page": 2}])
                self.assertEqual("필요가 없습니다" not in result["answer"], needs_phone)
                self.assertIn("팩스 기기로 사용할 때만", result["answer"])
        self.assertEqual(include_phone_scope(existing, "MFC-T935DW 전화선 코드를 어떻게 연결하나요?"), existing)
        self.assertIsNone(phone_scope_answer("DCP-T830DWXXL 전화선 연결 단계를 해야 하나요?", existing))

    def test_phone_scope_reaches_two_model_and_compound_items(self):
        # Context gets the scope line; the rule answer stays limited to one model.
        for question in ("DCP-T730DW DCP-T830DW 같은 안내서의 전화선 연결 단계까지 필요한 모델은 무엇인가",
                         "MFC-T930DW를 응답기와 같은 회선에 연결한다. 전화선 연결은 어느 설치 단계에서 어느 포트로 해야 하는가"):
            with self.subTest(question=question):
                context = include_phone_scope([], question)
                self.assertEqual(context[0]["pdf_page"], 2)
                self.assertIn("MFC-T930DW / MFC-T935DW", context[0]["text"])
        self.assertIsNone(phone_scope_answer("DCP-T730DW DCP-T830DW 전화선 연결 단계가 필요한가?", []))
        self.assertEqual(include_phone_scope([], "HL-L2464DW 설치 단계에서 전화선을 연결하나요?"), [])


if __name__ == "__main__":
    unittest.main()
