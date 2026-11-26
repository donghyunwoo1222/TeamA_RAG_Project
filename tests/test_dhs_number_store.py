import unittest

from pipelines.dhs.claim_evidence import block_list_limits, number_store_limits, selected_citations


QUESTION = "MFC-L2885DW에서 특정 번호의 팩스·전화를 막는 차단 목록에는 번호를 최대 몇 개까지 등록할 수 있나요?"
KEY = "MAN-LASER-CVL2508#p188"
# Excerpt of MAN-LASER-CVL2508 p.188 as sent to the model (R2-P18).
BLOCK_PAGE = (
    "Home > 팩스 > 팩스 수신 > 수신 모드 설정 > 수신 팩스 제한 > 특정 번호로 수신되는 팩스 차단 > 차단\n"
    "목록에 번호 등록\n차단 목록에 번호 등록\n"
    "관련 모델: MFC-L2800DW/MFC-L2805DW/MFC-L2820DW/MFC-L2885DW/MFC-L2880DW/\n"
    "MFC-L2880DWXL/MFC-L2920DW\n"
    "특정 번호의 팩스 또는 전화를 수신하지 않으려면 차단 목록에 해당 번호를 등록합니다. 본 제품은 호출자 ID 메\n"
    "모리에 최대 100개의 팩스 또는 전화 번호를 등록할 수 있습니다.\n"
    "• 해당 지역 전화국에서 호출자 ID 서비스를 신청해야 합니다."
)
CALLER_PAGE = (
    "Home > 팩스 > 호출자 ID > 호출자 ID 기록\n호출자 ID 기록\n"
    "관련 모델: MFC-L2885DW\n본 제품은 호출자 ID 메모리에 최대 100개의 번호를 저장합니다."
)
GROUNDING = {"requested_models": ["MFC-L2885DW"], "unknown_models": [], "rows": {},
             "source_models": {KEY: ["MFC-L2885DW"]}}


def cite(answer, page=BLOCK_PAGE, question=QUESTION):
    context = {KEY: {"document_id": "MAN-LASER-CVL2508", "pdf_page": 188, "text": page}}
    return selected_citations(question, None, answer, [KEY], context, GROUNDING)


class BlockListLimitTest(unittest.TestCase):
    def test_block_section_caller_memory_count_is_the_block_list_limit(self):
        # R2-P18: both wordings the model used must keep the p.188 citation.
        self.assertEqual(cite("MFC-L2885DW의 차단 목록에는 최대 100개의 팩스 또는 전화 번호를 등록할 수 있습니다."), [KEY])
        self.assertEqual(cite("MFC-L2885DW의 차단 목록은 호출자 ID 메모리에 팩스 또는 전화 번호를 "
                              "최대 100개까지 등록할 수 있습니다."), [KEY])

    def test_wrong_count_is_still_rejected(self):
        self.assertEqual(cite("MFC-L2885DW의 차단 목록에는 최대 200개까지 등록할 수 있습니다."), [])

    def test_caller_memory_outside_a_block_section_is_not_a_block_list_limit(self):
        self.assertEqual(cite("MFC-L2885DW의 차단 목록에는 최대 100개까지 등록할 수 있습니다.", page=CALLER_PAGE), [])

    def test_caller_question_keeps_its_own_store(self):
        limits = number_store_limits(BLOCK_PAGE)
        self.assertEqual(limits, {("caller", 100)})
        self.assertEqual(block_list_limits(limits, "caller", BLOCK_PAGE), {("caller", 100)})
        self.assertEqual(block_list_limits(limits, "block", "Home > 팩스 > 호출자 ID"), {("caller", 100)})


if __name__ == "__main__":
    unittest.main()
