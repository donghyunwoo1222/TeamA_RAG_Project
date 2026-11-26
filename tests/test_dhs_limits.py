import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from pipelines.dhs import official


class LimitationEvidenceTest(unittest.TestCase):
    document = "MAN-LASER-CVL2508"
    key = document + "#p120"

    def answer(self, question, original, text, quote):
        provider = Mock()
        provider.responses.create.return_value = SimpleNamespace(
            status="completed", model=official.GENERATION_MODEL,
            usage=SimpleNamespace(input_tokens=1, output_tokens=1, total_tokens=2),
            output_text=json.dumps({
                "answer": text, "abstained": False, "citations": [self.key], "row_claims": [],
                "limitation": {"page": self.key, "quote": quote} if quote is not None else None,
            }),
        )
        model = official.MODEL_ID.search(question)[0]
        grounding = {"requested_models": [model], "unknown_models": [],
                     "source_models": {self.key: [model]}, "rows": {}}
        return official.generate(provider, question, [
            {"document_id": self.document, "pdf_page": 120, "text": original},
        ], {"abstained": True}, official.EMBEDDING_MODEL, grounding=grounding)

    def test_positive_model_list_does_not_prove_non_support(self):
        quote = "자동 양면 스캔 (MFC-L2885DW) 가능 (ADF에서)"
        result = self.answer("MFC-L2820DW에서 자동 양면 스캔이 되나요?", quote,
                             "아니요. 자동 양면 스캔을 지원하지 않습니다.", quote)
        self.assertIs(result["abstained"], True)
        self.assertEqual(result["evidence"], [])

    def test_explicit_limit_requires_the_correct_feature_and_model(self):
        quote = "자동 양면 스캔은 ADF에서만 사용할 수 있습니다."
        source = "문서의 양면을 스캔하려면(MFC-L2885DW/MFC-L2920DW):\n" + quote
        answer = "아니요. 자동 양면 스캔은 ADF에서만 가능합니다."
        for model, expected in (("MFC-L2885DW", False), ("MFC-L2820DW", True)):
            with self.subTest(model=model):
                result = self.answer(f"{model}의 자동 양면 스캔이 유리에서도 되나요?", source, answer, quote)
                self.assertIs(result["abstained"], expected)
                self.assertEqual(result["evidence"], [] if expected else [
                    {"document_id": self.document, "pdf_page": 120},
                ])
        unrelated = "USB 허브 장치는 지원되지 않습니다."
        self.assertIs(self.answer("MFC-L2885DW 유선 LAN은 지원되나요?", unrelated,
                                  "유선 LAN을 지원하지 않습니다.", unrelated)["abstained"], True)

    def test_unquoted_negative_abstains_and_ordinary_answer_passes(self):
        quote = "USB 허브 장치는 지원되지 않습니다."
        for supplied in (None, "USB 주변장치는 지원되지 않습니다."):
            with self.subTest(supplied=supplied):
                result = self.answer("MFC-L2885DW USB 허브를 써도 되나요?", quote,
                                     "USB 허브는 지원되지 않습니다.", supplied)
                self.assertIs(result["abstained"], True)
        positive = self.answer("MFC-L2885DW 작동 온도는 얼마인가요?", "작동 온도 10–35 °C",
                               "작동 온도는 10–35 °C입니다.", None)
        self.assertIs(positive["abstained"], False)

    def test_no_to_proposed_method_is_not_unsupported_feature_claim(self):
        source = "처음 사용할 때는 네트워크 설정을 완료한 다음 인쇄합니다."
        question = "MFC-L2885DW에서 연결만 하면 바로 인쇄할 수 있나요?"
        for supplied in (None, "제한 문장으로 잘못 표시된 텍스트"):
            with self.subTest(supplied=supplied):
                result = self.answer(question, source,
                                     "아니요. 먼저 네트워크 설정을 완료해야 합니다.", supplied)
                self.assertFalse(result["abstained"])
                self.assertEqual(result["evidence"], [
                    {"document_id": self.document, "pdf_page": 120},
                ])

    def test_bare_no_and_unsupported_feature_still_abstain(self):
        source = "다른 모델의 자동 양면 스캔 절차입니다."
        question = "MFC-L2885DW에서 자동 양면 스캔이 되나요?"
        for answer in ("아니요.", "아니요. 안 됩니다.", "불가", "아니요. 자동 양면 스캔을 지원하지 않습니다."):
            with self.subTest(answer=answer):
                self.assertTrue(self.answer(question, source, answer, None)["abstained"])


if __name__ == "__main__":
    unittest.main()
