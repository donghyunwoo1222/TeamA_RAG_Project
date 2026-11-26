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


    def test_compound_item_may_cite_sibling_page(self):
        # D4-25: item 2 cites p440, which the same request sent for item 1.
        key = "MAN-INKJET-CVT830#p440"
        page = {"document_id": "MAN-INKJET-CVT830", "pdf_page": 440, "text": "자동 전원 끄기 Off"}
        grounding = {"requested_models": ["MFC-T930DW"], "unknown_models": [], "source_models": {}, "rows": {}}
        sibling = {**grounding, "source_models": {key: ["MFC-T930DW"]}}
        output = {"citations": [key], "limitation": None}
        offered, scoped = official.borrow_sibling_pages(output, {}, grounding, {key: (page, sibling)})
        self.assertIn(key, offered)
        self.assertEqual(scoped["source_models"][key], ["MFC-T930DW"])
        # A sibling page scoped to other models is not borrowed.
        other = {**grounding, "source_models": {key: ["DCP-T530DW"]}}
        offered, _ = official.borrow_sibling_pages(output, {}, grounding, {key: (page, other)})
        self.assertNotIn(key, offered)

    def test_cross_line_first_step_keeps_procedure(self):
        # D4-09: the inkjet page alone cannot list the laser model; its steps must stay.
        from pipelines.dhs.generation_evidence import relevant_excerpt
        question = "레이저 HL-L2464DW와 잉크젯 DCP-T730DW의 WPS PIN 메뉴까지 들어가는 첫 단계는 어떻게 다르며 PIN은 몇 자리인가요?"
        text = "\n".join(["Home > 네트워크 > WPS PIN", "PIN 방법 설명입니다.", "DCP-T730DW", "1. Wi-Fi을 누릅니다.",
                          "2. [WPS/PIN Code]를 선택합니다.", "3. 설정을 선택합니다.", "4. LCD에 8자리 PIN이 표시됩니다.",
                          "5. IP 주소를 입력합니다.", "6. 화면 지침을 따릅니다."] * 2)
        with patch.dict(os.environ, {"DH_EVIDENCE_RERANK": "on"}):
            self.assertIn("1. Wi-Fi을 누릅니다.", relevant_excerpt(text, question, lambda line: "PIN" in line))

    def test_named_guide_adds_guide_steps_for_the_model(self):
        # D4-07: the question names the quick setup guide; its laser steps become candidates.
        from pipelines.dhs import named_guide_candidates
        index = {"chunks": [{"document_id": "QSG-LASER-CVL2480", "pdf_page": 2}], "idf": {}, "postings": {}}
        with patch("pipelines.dhs.lexical_ranking", return_value=[0]):
            self.assertEqual(named_guide_candidates(index, "HL-L2464DW 빠른 설정 가이드는 실패 시 무엇을 하나요?"), [0])
            self.assertEqual(named_guide_candidates(index, "HL-L2464DW 무선 설정 실패 시 무엇을 하나요?"), [])
            self.assertEqual(named_guide_candidates(index, "DCP-T730DW 빠른 설정 가이드는 무엇을 하나요?"), [])


if __name__ == "__main__":
    unittest.main()
