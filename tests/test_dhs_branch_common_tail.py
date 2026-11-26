"""D4-07: a note after the last model branch belongs to every branch, not only the last one."""

import unittest

from pipelines.dhs.generation_evidence import model_branches

NOTE = "WLAN 보고서가 인쇄되지 않으면 제품에 오류가 있는지 확인하십시오."
LEAD = ["WLAN 보고서 인쇄", ">> HL-L2464DW/DCP-L2640DW", ">> HL-L2480DW/MFC-L2885DW"]
FIRST = ["HL-L2464DW/DCP-L2640DW", "1. 메뉴을 누릅니다.", "2. [WLAN 보고서]를 선택한 다음 OK를 누릅니다.",
         "제품에서 WLAN 보고서를 인쇄합니다."]
LAST = ["HL-L2480DW/MFC-L2885DW", "1. [설정] > [보고서 인쇄] > [WLAN 보고서]를 누릅니다.", "2. [예]을 누릅니다.",
        "제품에서 WLAN 보고서를 인쇄합니다."]


def kept(lines, model):
    return model_branches("\n".join(lines), {model})[1]


class BranchCommonTailTest(unittest.TestCase):
    def test_keeps_the_note_after_the_last_branch(self):
        text = kept([*LEAD, *FIRST, *LAST, NOTE], "HL-L2464DW")
        self.assertIn(NOTE, text)
        self.assertNotIn("[예]", text)

    def test_excludes_lines_that_belong_to_the_other_branch(self):
        # The first branch has no result line, so the last branch's lines after its steps stay its own.
        first = FIRST[:-1]
        text = kept([*LEAD, *first, *LAST, "[예]를 누르면 바로 인쇄됩니다."], "HL-L2464DW")
        self.assertNotIn("바로 인쇄", text)
        self.assertNotIn("[설정] > [보고서 인쇄]", text)

    def test_page_without_a_note_is_unchanged(self):
        self.assertEqual(kept([*LEAD, *FIRST, *LAST], "HL-L2464DW"), "\n".join(FIRST))

    def test_last_branch_request_keeps_the_note_once(self):
        self.assertEqual(kept([*LEAD, *FIRST, *LAST, NOTE], "MFC-L2885DW").count(NOTE), 1)


if __name__ == "__main__":
    unittest.main()
