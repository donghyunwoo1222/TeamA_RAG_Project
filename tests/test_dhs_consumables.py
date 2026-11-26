"""Regression cases for a multi-source toner and drum calculation."""

import unittest

from pipelines.dhs.official import validate_answer


MODEL = "MFC-L2805DW"
DOCUMENT = "MAN-LASER-CVL2508"
TONER_PAGE = f"{DOCUMENT}#p630"
DRUM_PAGE = f"{DOCUMENT}#p631"
QUESTION = (
    f"한국에서 산 {MODEL}의 기본 동봉 토너를 다 쓴 뒤 표준 토너(TN2560)만 계속 쓴다면, "
    "드럼 유니트 예상 수명에 이를 때까지 표준 토너를 대략 몇 개 더 쓰게 되나요? "
    "(A4 단면, 작업당 1페이지 기준)"
)
TONER_TEXT = """기타 국가의 경우
비품 제품 코드 대략적인 수명 (페이지 출력량) 적용 가능한 모델
표준 토너:
TN2570 (인도의 경우)
TN2560 (기타 국가의 경우)
약 1,200페이지 1 2 DCP-L2605DW/MFC-L2805DW
인박스 토너:
(제품과 함께 제공됨)
약 3,000페이지 1 2 (한국의 경우) MFC-L2805DW
"""
DRUM_TEXT = """드럼 유니트:
비품 제품 코드 대략적인 수명 (페이지 출력량) 적용 가능한 모델
DR2560 (기타 국가의 경우)
약 15,000페이지 1 MFC-L2805DW
"""


def validate(answer, citations=None):
    context = {
        TONER_PAGE: {"document_id": DOCUMENT, "pdf_page": 630, "text": TONER_TEXT},
        DRUM_PAGE: {"document_id": DOCUMENT, "pdf_page": 631, "text": DRUM_TEXT},
    }
    grounding = {"requested_models": [MODEL], "unknown_models": [],
                 "source_models": {key: [MODEL] for key in context}, "rows": {}}
    output = {"answer": answer, "abstained": False,
              "citations": list(context) if citations is None else citations,
              "row_claims": [], "limitation": None}
    return validate_answer(output, QUESTION, context,
                           {"abstained": True, "evidence": []}, grounding)


class ConsumablesCalculationTest(unittest.TestCase):
    def test_correct_calculation_retains_both_source_pages(self):
        answer = (
            "한국용 MFC-L2805DW의 동봉 토너는 약 3,000페이지, "
            "TN2560 표준 토너는 약 1,200페이지, 드럼은 약 15,000페이지입니다. "
            "남은 12,000페이지를 인쇄하려면 표준 토너 약 10개를 더 씁니다."
        )
        result = validate(answer)
        self.assertFalse(result["abstained"])
        self.assertEqual(result["evidence"], [
            {"document_id": DOCUMENT, "pdf_page": 630},
            {"document_id": DOCUMENT, "pdf_page": 631},
        ])

    def test_wrong_calculation_is_withheld(self):
        answer = (
            "한국용 MFC-L2805DW의 동봉 토너는 약 3,000페이지, "
            "TN2560 표준 토너는 약 1,200페이지, 드럼은 약 15,000페이지입니다. "
            "표준 토너 약 9개를 더 씁니다."
        )
        self.assertTrue(validate(answer)["abstained"])

    def test_wrong_toner_code_or_missing_drum_source_is_withheld(self):
        answer = (
            "한국용 MFC-L2805DW의 동봉 토너는 약 3,000페이지, "
            "TN2560 표준 토너는 약 1,200페이지, 드럼은 약 15,000페이지입니다. "
            "표준 토너 약 10개를 더 씁니다."
        )
        self.assertTrue(validate(answer.replace("TN2560", "TN2570"))["abstained"])
        self.assertTrue(validate(answer, [TONER_PAGE])["abstained"])


if __name__ == "__main__":
    unittest.main()
