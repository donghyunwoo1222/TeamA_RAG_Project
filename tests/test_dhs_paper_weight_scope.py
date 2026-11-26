"""The weight-only rule must not answer a tray-capacity question (Q19: 260매 적재)."""

import unittest

from pipelines.dhs.manual_facts import paper_weight_request


class PaperWeightScopeTest(unittest.TestCase):
    def test_weight_question_still_uses_the_rule(self):
        self.assertIsNotNone(paper_weight_request("DCP-L2605DW에서 200 g/m² 용지를 인쇄하려면 어느 급지 경로를 써야 하는가?"))

    def test_sheet_count_question_goes_to_generation(self):
        question = ("새 DCP-L2605DW에 80 g/m² 일반 용지 260매를 한 번에 적재하려 한다. "
                    "빠른 설정 가이드의 그림과 사용자 설명서의 표준 용지함 사양을 함께 적용하면 어떻게 해야 하는가?")
        self.assertIsNone(paper_weight_request(question))


if __name__ == "__main__":
    unittest.main()
