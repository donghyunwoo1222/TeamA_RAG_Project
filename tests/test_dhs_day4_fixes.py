import os
import unittest
from unittest.mock import patch

from pipelines.dhs import official
from pipelines.dhs.claim_evidence import toner_status_task
from pipelines.dhs.setup_guide import ink_phone_model

ABSORBER_KEY = "MAN-INKJET-CVT830#p304"
ABSORBER_PAGE = ("잉크 흡수재 꽉 참\n잉크 업소버 상자 또는 세척 상자를 교체해야 합니다. "
                 "교체는 보증 대상에 포함되지 않습니다. Brother 고객 서비스에 문의하십시오.")


def context(key, text):
    return {key: {"document_id": key.split("#")[0], "pdf_page": int(key.rsplit("p", 1)[1]), "text": text}}


class Day4FixesTest(unittest.TestCase):
    def test_g1_accepts_page_negative_sentence(self):
        # D4-23: "포함되지 않습니다" on the cited page grounds the "no" answer under v2 only.
        question = "MFC-T930DW 흡수재는 보증 기간 안이면 무상으로 교체되고 제가 직접 갈아 끼우면 된다고 알고 있는데, 그렇게 하면 되나요?"
        answer = "아니요. 교체는 보증 대상에 포함되지 않으며, 고객 서비스에 문의해야 합니다."
        ctx = context(ABSORBER_KEY, ABSORBER_PAGE)
        with patch.dict(os.environ, {"DH_ANSWER_POLICY": "v2"}):
            self.assertTrue(official.limitation_supported(question, answer, None, [ABSORBER_KEY], ctx))
        with patch.dict(os.environ, {"DH_ANSWER_POLICY": "v1"}):
            self.assertFalse(official.limitation_supported(question, answer, None, [ABSORBER_KEY], ctx))

    def test_unconfirmed_lead_is_abstention(self):
        # D4-27: "확인할 수 없습니다" first; partial answers that lead with a fact are not matched.
        self.assertTrue(official.UNCONFIRMED_LEAD.search("확인할 수 없습니다. 제품 무게는 11.6 kg입니다."))
        self.assertTrue(official.UNCONFIRMED_LEAD.search("원문에서 확인할 수 없습니다."))
        self.assertFalse(official.UNCONFIRMED_LEAD.search("최대 500개입니다. 다만 시간은 확인할 수 없습니다."))

    def test_toner_status_task_skips_fax_questions(self):
        # D4-26: "인쇄가 멈췄습니다" is a premise; the question is about faxes and memory.
        fax = "MFC-L2885DW에 [토너 교체]가 표시되면서 인쇄가 모두 멈췄습니다. 들어오는 팩스는 어떻게 처리되나요?"
        self.assertIsNone(toner_status_task(fax, None))
        self.assertEqual(toner_status_task("MFC-L2885DW에 토너 부족이 떴는데 인쇄를 멈춰야 하나요?", None),
                         ("부족", "print"))

    def test_phone_scope_rule_leaves_jack_and_ring_questions(self):
        # D4-08 goes to generation; the "should I do this step" question still uses the rule.
        jack = ("MFC-T930DW를 처음 설치하면서 팩스용 전화선을 연결하려 합니다. 전화선 코드는 어느 단자에 꽂아야 하고, "
                "자동 응답기는 몇 번 벨이 울리기 전에 응답하도록 설정해야 하나요")
        self.assertIsNone(ink_phone_model(jack))
        skip = "MFC-T930DW를 처음 설치하지만 팩스 기능은 사용하지 않을 예정입니다. 빠른 설정 가이드의 전화선 연결 단계를 반드시 해야 하나요?"
        self.assertEqual(ink_phone_model(skip), "MFC-T930DW")


if __name__ == "__main__":
    unittest.main()
