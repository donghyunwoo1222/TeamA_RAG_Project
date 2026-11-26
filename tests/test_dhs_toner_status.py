import unittest

from pipelines.dhs.claim_evidence import selected_citations, toner_status_supported, toner_status_task

QUESTION = 'DCP-L2605DW 화면에 "토너 부족"이 떴어요. 바로 인쇄를 멈춰야 하나요? 지금 해 둘 일은 무엇인가요?'
PRINT_ITEM = 'DCP-L2605DW 화면에 "토너 부족"이 떴어요. 바로 인쇄를 멈춰야 하나요'
ORDER_ITEM = "DCP-L2605DW: 지금 해 둘 일은 무엇인가요"
MODEL = {"DCP-L2605DW"}
# MAN-LASER-CVL2508 p445 message rows, line breaks as indexed.
PAGE = "\n".join([
    "오류 메시지 원인 조치",
    "[토너 부족] LCD에 이 메시지가 표시되면 인쇄를",
    "계속할 수 있습니다. 토너 카트리지의",
    "수명이 거의 다 되었습니다.",
    "LCD에 [토너 교체]가 표시될 경우",
    "교체용 토너 카트리지를 사용할 수 있",
    "도록 지금 새 토너 카트리지를 주문하",
    "십시오.",
    "[토너 교체] 토너 카트리지의 수명이 다 되었습니다. 모든 인쇄 작업이 중단됩니다.",
])
# Stored Q05 item-2 answers (q05rep2-docscope-off-calls.jsonl).
STORED_ORDERS = [
    "교체용 토너 카트리지를 사용할 수 있도록 지금 새 토너 카트리지를 주문해 두세요. "
    "[토너 교체]가 표시되면 토너 카트리지를 새것으로 교체해야 합니다.",
    "LCD에 [토너 교체]가 표시될 때 교체용 카트리지를 바로 사용할 수 있도록 지금 새 토너 카트리지를 주문해 두세요.",
    "지금 교체용 토너 카트리지를 주문해 두세요. 화면에 [토너 교체]가 표시될 때 사용할 수 있도록 준비하라는 안내입니다.",
    # q05fix-fix-off-calls.jsonl Q05a
    "토너 카트리지의 수명이 거의 다 되었으므로, [토너 교체]가 표시될 때 교체용으로 사용할 새 토너 카트리지를 지금 주문해 두세요.",
]


class TonerStatusTest(unittest.TestCase):
    order = toner_status_task(ORDER_ITEM, QUESTION)
    print_task = toner_status_task(PRINT_ITEM, QUESTION)

    def test_tasks(self):
        self.assertEqual(self.order, ("부족", "order"))
        self.assertEqual(self.print_task, ("부족", "print"))

    def test_first_item_printing_continues(self):
        answer = "아니요. DCP-L2605DW에서 [토너 부족]이 표시되어도 인쇄를 계속할 수 있습니다."
        self.assertTrue(toner_status_supported(self.print_task, answer, PAGE, MODEL))
        for wrong in ("네. [토너 부족]이 표시되면 인쇄가 중단됩니다.",
                      "[토너 교체]가 표시되어도 인쇄를 계속할 수 있습니다."):
            self.assertFalse(toner_status_supported(self.print_task, wrong, PAGE, MODEL), wrong)

    def test_stored_order_answers_pass(self):
        for answer in STORED_ORDERS:
            self.assertTrue(toner_status_supported(self.order, answer, PAGE, MODEL), answer)
        self.assertTrue(toner_status_supported(
            self.order, "[토너 교체]가 표시될 때를 대비해 지금 새 토너 카트리지를 주문해 두세요.", PAGE, MODEL))

    def test_order_tied_to_the_wrong_state_or_denied_is_rejected(self):
        for wrong in (
            "[토너 교체]가 표시되면 새 토너 카트리지를 주문해 두세요.",
            "[토너 교체]가 표시될 때 새 토너 카트리지를 주문해 두세요.",
            "[토너 교체]가 표시될 때 사용할 새 토너 카트리지는 주문할 필요가 없습니다.",
            "[토너 교체]가 표시될 때 바로 사용할 수 있도록 새 토너 카트리지를 주문할 필요는 없습니다.",
            "[토너 교체]가 표시될 때 사용할 수 있도록 인쇄를 중단하세요.",
        ):
            self.assertFalse(toner_status_supported(self.order, wrong, PAGE, MODEL), wrong)

    def test_order_needs_the_order_row_for_the_requested_model(self):
        answer = STORED_ORDERS[1]
        without_order = PAGE.replace("지금 새 토너 카트리지를 주문하\n십시오.", "")
        self.assertFalse(toner_status_supported(self.order, answer, without_order, MODEL))
        other_model = PAGE.replace("[토너 부족] LCD에", "[토너 부족] (MFC-L2885DW) LCD에")
        self.assertFalse(toner_status_supported(self.order, answer, other_model, MODEL))

    def test_citation_comes_only_from_the_requested_models_page(self):
        answer = STORED_ORDERS[1]
        context = {
            "MAN-LASER-CVL2508#p445": {"text": PAGE},
            "MAN-LASER-CVL2508#p446": {"text": "오류 메시지 원인 조치\n[드럼 교체] 드럼 유니트를 교체하십시오."},
        }
        grounding = {"unknown_models": [], "source_models": {key: ["DCP-L2605DW"] for key in context},
                     "toner_status_sources": {key: ["DCP-L2605DW"] for key in context}}
        cited = ["MAN-LASER-CVL2508#p446"]
        self.assertEqual(selected_citations(ORDER_ITEM, QUESTION, answer, cited, context, grounding),
                         ["MAN-LASER-CVL2508#p445"])
        grounding["toner_status_sources"]["MAN-LASER-CVL2508#p445"] = []
        self.assertEqual(selected_citations(ORDER_ITEM, QUESTION, answer, cited, context, grounding), [])


if __name__ == "__main__":
    unittest.main()
