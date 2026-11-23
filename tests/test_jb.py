import unittest
from unittest.mock import patch

from pipelines import jb

QUIET_TEXT = (
    "인쇄 소음 감소\n"
    "정숙 모드 설정으로 인쇄 소음을 줄일 수 있습니다. 정숙 모드를 켜면 인쇄 속도가 느려집니다.\n"
    "DCP-T530DW/DCP-T535DW/DCP-T730DW\n"
    "1. 메뉴을 누릅니다.\n"
    "2. a 또는 b를 눌러 선택합니다.\n"
    "a. [General Setup (일반 설정)]을 선택합니다. OK를 누릅니다.\n"
    "b. [Ecology (환경보호)]을 선택합니다. OK를 누릅니다.\n"
    "c.\n"
    "[Quiet Mode (저소음 모드)]를 선택합니다. OK를 누릅니다.\n"
    "d. [On (설정)](또는 [Off (해제)])를 선택합니다. OK를 누릅니다.\n"
    "3. 중지/나가기을 누릅니다.\n"
)


def parent(chunk_id, page, title, text="본문", printed=None, doc="MAN-INKJET-CVT830"):
    return {"chunk_id": chunk_id, "document_id": doc, "parent_chunk_id": None, "title": title,
            "pdf_page_start": page, "pdf_page_end": page, "printed_page_start": printed,
            "applicable_models": ["DCP-T730DW"], "text": text}


class FakeIndex:
    def __init__(self, parents):
        self.parents = {p["chunk_id"]: p for p in parents}
        self.chunks = list(parents)


def fake_result(index, ranked, targets=("DCP-T730DW",), others=(), signal=None, fallback=None):
    """signal: value for jb.ABSTAIN_SIGNAL (default: comfortably above any threshold)."""
    scores = {"vector_top1": 0.8, "rrf_top1": 0.049}
    if signal is not None:
        scores[jb.ABSTAIN_SIGNAL] = signal
    return {"index": index, "record": {"abstain": None, "embedding": {}, "timings_ms": {}},
            "targets": set(targets), "others": set(others), "ranked": ranked, "fallback": fallback,
            "signal": {"bm25_top1": 9.0} if fallback else scores}


class JbAnswerTest(unittest.TestCase):
    def test_quiet_mode_answer_reads_wrapped_chunk_steps(self):
        self.assertEqual(
            jb.quiet_mode_answer(QUIET_TEXT, "DCP-T730DW"),
            "DCP-T730DW의 제어판에서 메뉴 → 일반 설정 → 환경보호 → 저소음 모드 → 설정 순서로 선택하세요. "
            "각 항목에서 OK를 누릅니다. 정숙 모드를 켜면 인쇄 속도가 느려집니다.",
        )
        self.assertIsNone(jb.quiet_mode_answer(QUIET_TEXT, "MFC-T930DW"))

    def run_answer(self, result, question="DCP-T730DW 용지 걸림 해결", generation=False):
        with patch.object(jb, "run_search", return_value=result), patch.object(jb, "write_log"), \
                patch.object(jb, "GENERATION", generation):
            return jb.answer(question)

    def generated(self, answer="답변", abstained=False, citations=("E2",)):
        usage = {"model": "gpt-6-luna", "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                 "embedding_model": "text-embedding-3-small"}
        return {"answer": answer, "abstained": abstained, "citations": list(citations), "usage": usage,
                "api_model": "gpt-6-luna", "seconds": 0.1}

    def test_llm_answer_puts_cited_page_first_and_reports_usage(self):
        parents = [parent("A#p10#01", 10, "용지 걸림"), parent("A#p20#01", 20, "드럼 교체")]
        with patch("pipelines.jb.generate.generate", return_value=self.generated("드럼을 교체하세요.")):
            response = self.run_answer(fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)]), generation=True)
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "드럼을 교체하세요.")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [20, 10])
        self.assertEqual(response["usage"]["total_tokens"], 120)

    def test_llm_abstention_and_failure(self):
        parents = [parent("A#p10#01", 10, "용지 걸림")]
        result = fake_result(FakeIndex(parents), [(0, 0.05)])
        with patch("pipelines.jb.generate.generate", return_value=self.generated("없음", True, ())):
            response = self.run_answer(result, generation=True)
        self.assertTrue(response["abstained"])
        self.assertEqual(response["evidence"], [])
        self.assertEqual(response["usage"]["input_tokens"], 100)  # tokens of the abstaining call are reported
        with patch("pipelines.jb.generate.generate", side_effect=TimeoutError("slow")):
            response = self.run_answer(fake_result(FakeIndex(parents), [(0, 0.05)]), generation=True)
        self.assertFalse(response["abstained"])                    # an API failure never abstains
        self.assertIn("확인하세요", response["answer"])
        self.assertEqual(response["usage"]["total_tokens"], 0)
        self.assertEqual(response["usage"]["model"], "gpt-6-luna")

    def test_guide_sentence_and_unique_pages(self):
        parents = [parent("A#p10#01", 10, "용지 걸림", printed=4), parent("A#p10#02", 10, "다른 절"),
                   parent("A#p20#01", 20, "드럼 교체")]
        response = self.run_answer(fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04), (2, 0.03)]))
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"],
                         "잉크젯 설명서 「용지 걸림」(4쪽, PDF 10쪽)을 확인하세요. 함께 볼 곳: 「드럼 교체」(PDF 20쪽).")
        self.assertEqual(response["evidence"], [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 10},
                                                {"document_id": "MAN-INKJET-CVT830", "pdf_page": 20}])
        self.assertEqual(response["retrieved_chunk_ids"], ["A#p10#01", "A#p10#02", "A#p20#01"])

    def test_evidence_page_follows_best_small_chunk(self):
        big = parent("A#p30#01", 30, "사양", printed=24)
        big["pdf_page_end"] = 32
        small = {**big, "chunk_id": "A#p31#02", "parent_chunk_id": "A#p30#01", "pdf_page_start": 31,
                 "printed_page_start": 25}
        index = FakeIndex([big])
        index.chunks = [small]
        response = self.run_answer(fake_result(index, [(0, 0.05)]))
        self.assertEqual(response["evidence"], [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 31}])
        self.assertIn("「사양」(25쪽, PDF 31쪽)", response["answer"])
        with patch.object(jb, "EVIDENCE_PAGE", "parent_start"):
            response = self.run_answer(fake_result(index, [(0, 0.05)]))
        self.assertEqual(response["evidence"][0]["pdf_page"], 30)

    def test_quiet_mode_parent_goes_first(self):
        parents = [parent("A#p5#01", 5, "기타"), parent("A#p425#01", 425, "인쇄 소음 감소", QUIET_TEXT)]
        response = self.run_answer(fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)]),
                                   "DCP-T730DW 저소음 모드 설정 방법")
        self.assertIn("메뉴 → 일반 설정 → 환경보호 → 저소음 모드 → 설정", response["answer"])
        self.assertEqual(response["evidence"][0]["pdf_page"], 425)

    def test_abstains_on_low_score_and_out_of_scope(self):
        index = FakeIndex([parent("A#p10#01", 10, "용지 걸림")])
        low = self.run_answer(fake_result(index, [(0, 0.05)], signal=jb.ABSTAIN_THRESHOLD - 0.01))
        self.assertTrue(low["abstained"])
        self.assertEqual(low["evidence"], [])
        self.assertTrue(low["answer"])
        scope = self.run_answer(fake_result(index, [], targets=(), others=("MFC-L2750DW",)),
                                "MFC-L2750DW 드럼 리셋")
        self.assertTrue(scope["abstained"])
        self.assertIn("MFC-L2750DW", scope["answer"])

    def test_embedding_failure_falls_back_with_error_text(self):
        index = FakeIndex([parent("A#p10#01", 10, "용지 걸림")])
        response = self.run_answer(fake_result(index, [(0, 9.0)], fallback="bm25"))
        self.assertFalse(response["abstained"])
        self.assertTrue(response["answer"].startswith("검색 오류:"))
        self.assertEqual(response["evidence"], [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 10}])


if __name__ == "__main__":
    unittest.main()
