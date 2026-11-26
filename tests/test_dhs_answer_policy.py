import os
import unittest
from unittest.mock import patch

from pipelines.dhs import official

ADF_KEY = "MAN-LASER-CVL2508#p52"
ADF_PAGE = ("자동 문서 공급장치(ADF)에 문서를 넣습니다.\n관련 모델: DCP-L2640DW/MFC-L2805DW\n지원되는 문서 크기\n"
            "길이: 147.3에서 355.6 mm\n너비: 105에서 215.9 mm\n무게: 60 에서 105 g/m²")
PREFIX_KEY = "MAN-LASER-CVL2508#p555"
PREFIX_PAGE = "다이얼 접두 번호 설정\n접두 번호는 최대 5자리입니다. !는 다른 숫자나 기호와 함께 사용할 수 없습니다."
SSID_KEY = "MAN-LASER-CVL2508#p286"
SSID_PAGE = "SSID가 브로드캐스트되지 않는 경우 [SSID 추가]를 선택하고 SSID, 인증 방법, 암호화 모드, 네트워크 키를 입력합니다."
LIST_KEY = "MAN-LASER-CVL2508#p624"
LIST_PAGE = "ADF 적용 모델: DCP-L2640DW/MFC-L2805DW/MFC-L2885DW"


def context(*pairs):
    return {key: {"document_id": key.split("#")[0], "pdf_page": int(key.rsplit("p", 1)[1]), "text": text}
            for key, text in pairs}


def supported(policy, question, answer, limitation, key, text):
    with patch.dict(os.environ, {"DH_ANSWER_POLICY": policy}):
        return official.limitation_supported(question, answer, limitation, [key], context((key, text)))


class AnswerPolicyTest(unittest.TestCase):
    RECEIPT = "DCP-L2640DW로 폭이 100mm인 영수증을 스캔하려 합니다. 자동 문서 공급장치에 넣어도 되나요"
    RANGE_ANSWER = "아니요. DCP-L2640DW의 ADF 지원 문서 너비는 105~215.9 mm이므로, 너비 100 mm인 영수증은 지원 범위보다 좁습니다."
    RANGE_LIMIT = {"page": ADF_KEY, "quote": "너비: 105에서 215.9 mm"}

    def test_v1_is_unchanged_by_default(self):
        # The code default is v1; the local .env may choose v2, so the file is pointed at an empty env file.
        with patch.dict(os.environ, {"DH_ENV_FILE": os.devnull}):
            os.environ.pop("DH_ANSWER_POLICY", None)
            self.assertEqual(official.answer_policy(), "v1")
            self.assertFalse(official.limitation_supported(
                self.RECEIPT, self.RANGE_ANSWER, self.RANGE_LIMIT, [ADF_KEY], context((ADF_KEY, ADF_PAGE))))

    def test_g2_spec_range_quote_with_page_numbers(self):
        # RSN-01: a verbatim spec range and numbers from the page or the question.
        self.assertTrue(supported("v2", self.RECEIPT, self.RANGE_ANSWER, self.RANGE_LIMIT, ADF_KEY, ADF_PAGE))
        # A quote that is not on the page is still rejected.
        fake = {"page": ADF_KEY, "quote": "너비: 110에서 215.9 mm"}
        self.assertFalse(supported("v2", self.RECEIPT, self.RANGE_ANSWER, fake, ADF_KEY, ADF_PAGE))
        # A number found neither on the page nor in the question is rejected.
        wrong = "아니요. ADF 지원 너비는 120~215.9 mm이므로 넣을 수 없습니다."
        self.assertFalse(supported("v2", self.RECEIPT, wrong, None, ADF_KEY, ADF_PAGE))

    def test_g1_explicit_limit_sentence_on_cited_page(self):
        # RSN-20: the model left limitation empty, but the cited page states the limit.
        answer = "접두 번호는 최대 5자리입니다. 다만 !는 다른 번호나 기호와 함께 사용할 수 없으므로 9!는 저장할 수 없습니다."
        question = "MFC-L2885DW에서 \"9!\"를 접두 번호로 저장할 수 있나요?"
        self.assertTrue(supported("v2", question, answer, None, PREFIX_KEY, PREFIX_PAGE))

    def test_g3_premise_question(self):
        # Q29: "is the general procedure enough?" -> "no" is not a feature-absence claim.
        question = "HL-L2464DW를 숨겨진 SSID 네트워크에 연결하려 한다. 일반 무선 설정 절차만으로 충분한가?"
        answer = "아니요. 숨겨진 SSID는 [SSID 추가]를 선택하고 SSID, 인증 방법, 암호화 모드, 네트워크 키를 입력해야 합니다."
        self.assertTrue(supported("v2", question, answer, None, SSID_KEY, SSID_PAGE))
        self.assertFalse(supported("v1", question, answer, None, SSID_KEY, SSID_PAGE))

    def test_ungrounded_feature_absence_still_abstains(self):
        # List exclusion alone ("목록에 없음") is not accepted: no explicit limit, no numbers, not a premise question.
        question = "DCP-L2605DW로 원고를 자동으로 넘기며 복사할 수 있나요?"
        answer = "아니요. DCP-L2605DW는 ADF 적용 모델 목록에 없으므로 자동 문서 공급을 지원하지 않습니다."
        self.assertFalse(supported("v2", question, answer, None, LIST_KEY, LIST_PAGE))

    def test_g2_counts_numbers_from_the_parent_question(self):
        # Compound item: "34°C" is only in the original question, not in the item text.
        key, page = "MAN-INKJET-CVT830#p458", "온도 작동 시 10 - 35°C\n최상의 인쇄 품질 20 - 33°C"
        item = "잉크젯은 최상의 품질 조건도 만족하나요"
        parent = "사무실 온도가 34°C까지 오릅니다. DCP-T830DW는 작동 범위 안인가요? " + item
        answer = "아니요. DCP-T830DW의 최상의 인쇄 품질 온도 범위는 20~33°C이므로 34°C에서는 만족하지 않습니다."
        limit = {"page": key, "quote": "최상의 인쇄 품질 20 - 33°C"}
        with patch.dict(os.environ, {"DH_ANSWER_POLICY": "v2"}):
            pages = context((key, page))
            self.assertFalse(official.limitation_supported(item, answer, limit, [key], pages))
            self.assertTrue(official.limitation_supported(item, answer, limit, [key], pages, parent))

    def test_compound_model_scope_uses_trusted_page_map(self):
        # RSN-24/25: a page without its own model line takes its scope from grounding.source_models.
        key = "MAN-INKJET-CVT830#p51"
        ctx = context((key, "여백 없이 인쇄 기능은 봉투용지 및 양면 인쇄에 사용할 수 없습니다."))
        limitation = {"page": key, "quote": "여백 없이 인쇄 기능은 봉투용지 및 양면 인쇄에 사용할 수 없습니다."}
        grounding = {"source_models": {key: ["MFC-T930DW"]}}
        question = "MFC-T930DW: 봉투에도 여백 없이 인쇄할 수 있나요"
        with patch.dict(os.environ, {"DH_ANSWER_POLICY": "v1"}):
            self.assertFalse(official.limitation_matches_models(question, limitation, ctx, grounding))
        with patch.dict(os.environ, {"DH_ANSWER_POLICY": "v2"}):
            self.assertTrue(official.limitation_matches_models(question, limitation, ctx, grounding))
            other = {"source_models": {key: ["DCP-T530DW"]}}
            self.assertFalse(official.limitation_matches_models(question, limitation, ctx, other))

    def test_v2_instructions_are_added_only_with_v2(self):
        captured = []

        class Client:
            class responses:
                @staticmethod
                def create(**kwargs):
                    captured.append(kwargs["instructions"])
                    raise RuntimeError("stop")

        for policy in ("v1", "v2"):
            with patch.dict(os.environ, {"DH_ANSWER_POLICY": policy, "DH_LLM_LOG": "off"}):
                with self.assertRaises(RuntimeError):
                    official.request_answer(Client, {}, {}, " 규칙")
        self.assertNotIn("하위 질문", captured[0])
        self.assertIn("하위 질문", captured[1])


if __name__ == "__main__":
    unittest.main()
