"""D4-10: a question naming an inkjet and a laser model keeps each manual's relevant pages."""

import unittest

from pipelines.dhs.generation_evidence import select_excerpts

INK, LASER = "MAN-INKJET-CVT830", "MAN-LASER-CVL2508"
DRAFT = {"abstained": True, "answer": "", "evidence": []}


def page(document, number, text):
    return f"{document}#p{number}", {"document_id": document, "pdf_page": number, "text": text}


class PerManualCutTest(unittest.TestCase):
    def setUp(self):
        self.context = dict([
            page(INK, 44, "잉크젯 제품 소개"),
            # The laser half of the question has rarer words, so its page scores far higher.
            page(LASER, 44, "수동 공급 슬롯 용지 인쇄면 방향 수동 공급 슬롯 수동 공급 슬롯에 넣어 인쇄하려 슬롯"),
            page(INK, 39, "용지함에 용지 인쇄면 방향"),
        ])

    def test_two_manuals_keep_the_inkjet_page(self):
        question = "잉크젯 DCP-T730DW는 용지함에, 레이저 DCP-L2640DW는 수동 공급 슬롯에 용지를 넣어 인쇄하려 합니다. 인쇄면 방향은?"
        self.assertIn(f"{INK}#p39", select_excerpts(question, self.context, DRAFT, None))

    def test_one_manual_question_keeps_the_single_cut(self):
        question = "DCP-L2640DW 수동 공급 슬롯에 용지를 넣어 인쇄하려 합니다. 인쇄면 방향은?"
        self.assertNotIn(f"{INK}#p39", select_excerpts(question, self.context, DRAFT, None))


if __name__ == "__main__":
    unittest.main()
