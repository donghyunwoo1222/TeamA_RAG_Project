import json
import time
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


class FakeLLM:
    """Stand-in for pipelines.jb.generate.generate: (text, usage, latency_ms) or raises `error`."""

    def __init__(self, text="답변", input_tokens=100, output_tokens=20, error=None, sleep=0.0):
        self.text, self.usage, self.error, self.sleep = text, (input_tokens, output_tokens), error, sleep
        self.calls = []

    def __call__(self, messages, **options):
        self.calls.append((messages, options))
        if self.sleep:
            time.sleep(self.sleep)
        if self.error is not None:
            raise self.error
        return self.text, {"input_tokens": self.usage[0], "output_tokens": self.usage[1]}, 12.5


class JbAnswerTest(unittest.TestCase):
    def test_quiet_mode_answer_reads_wrapped_chunk_steps(self):
        self.assertEqual(
            jb.quiet_mode_answer(QUIET_TEXT, "DCP-T730DW"),
            "DCP-T730DW의 제어판에서 메뉴 → 일반 설정 → 환경보호 → 저소음 모드 → 설정 순서로 선택하세요. "
            "각 항목에서 OK를 누릅니다. 정숙 모드를 켜면 인쇄 속도가 느려집니다.",
        )
        self.assertIsNone(jb.quiet_mode_answer(QUIET_TEXT, "MFC-T930DW"))

    def run_answer(self, result, question="DCP-T730DW 용지 걸림 해결", generation=False, llm=None):
        """llm: fake for pipelines.jb.generate.generate (the real API is never called in tests).
        Returns the response; the log record is kept in self.logged."""
        self.logged = []
        guard = llm is None
        llm = llm or FakeLLM(error=AssertionError("generate() must not be called here"))
        with patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", generation), patch("pipelines.jb.generate.generate", llm):
            response = jb.answer(question)
        if guard:
            self.assertEqual(llm.calls, [], "generate() called where no LLM call is expected")
        return response

    def assert_usage(self, response, input_tokens, output_tokens):
        usage = response["usage"]
        self.assertEqual(set(usage), {"model", "input_tokens", "output_tokens", "total_tokens", "embedding_model"})
        self.assertEqual(usage["model"], "gpt-6-luna")
        self.assertEqual(usage["embedding_model"], "text-embedding-3-small")
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            self.assertIs(type(usage[key]), int)
            self.assertGreaterEqual(usage[key], 0)
        self.assertEqual(usage["total_tokens"], usage["input_tokens"] + usage["output_tokens"])
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (input_tokens, output_tokens))

    def assert_well_formed(self, response):
        self.assertIsInstance(response["answer"], str)
        self.assertTrue(response["answer"].strip())
        self.assertIsInstance(response["evidence"], list)
        self.assertIsInstance(response["abstained"], bool)
        for item in response["evidence"]:
            self.assertIsInstance(item["document_id"], str)
            self.assertIs(type(item["pdf_page"]), int)
        self.assertLessEqual(len(response["retrieved_chunk_ids"]), 20)
        body = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.assertLessEqual(len(body), 64_000)

    def llm_result(self):
        parents = [parent("A#p10#01", 10, "용지 걸림"), parent("A#p20#01", 20, "드럼 교체")]
        return fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)])

    def test_llm_answer_reports_sdk_usage(self):
        llm = FakeLLM("드럼을 교체하세요.", 1234, 256)
        response = self.run_answer(self.llm_result(), generation=True, llm=llm)
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "드럼을 교체하세요.")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 20])  # retrieval order
        self.assert_usage(response, 1234, 256)
        self.assert_well_formed(response)
        self.assertEqual(len(llm.calls), 1)                                   # one call per question
        system, user = llm.calls[0][0]
        self.assertEqual(system["content"], jb.ANSWER_PROMPT)
        self.assertIn("[NO_ANSWER]", system["content"])
        for part in ("[근거 1] 문서 MAN-INKJET-CVT830", "PDF 10쪽", "[근거 2]", "PDF 20쪽", "DCP-T730DW 용지 걸림 해결"):
            self.assertIn(part, user["content"])
        self.assertLessEqual(llm.calls[0][1]["timeout_s"], 30)
        log = self.logged[0]["generation"]                                    # log: time, tokens, prompt length
        self.assertTrue(log["ok"])
        self.assertEqual((log["input_tokens"], log["output_tokens"]), (1234, 256))
        self.assertGreater(log["prompt_chars"], len(jb.ANSWER_PROMPT))
        self.assertIn("seconds", log)
        self.assertNotIn("generation_error", self.logged[0])
        self.assertNotIn("cache_hit", response["usage"])

    def test_no_answer_marker_abstains_with_tokens(self):
        for text in ("[NO_ANSWER]", "  [NO_ANSWER]\n", "NO_ANSWER", "설명서에 없습니다. [NO_ANSWER]"):
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(text, 900, 5))
            self.assertTrue(response["abstained"], text)
            self.assertEqual(response["evidence"], [])
            self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
            self.assert_usage(response, 900, 5)                       # the call was made: its tokens count
            self.assertEqual(self.logged[0]["abstain_reason"], "llm_no_answer")
            self.assert_well_formed(response)

    def test_llm_failure_falls_back_to_guide(self):
        for error in (TimeoutError("slow"), RuntimeError("OPENAI_API_KEY not set"), ValueError("bad")):
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(error=error))
            self.assertFalse(response["abstained"])                   # an API failure never abstains
            self.assertEqual(response["answer"],
                             "잉크젯 설명서 「용지 걸림」(PDF 10쪽)을 확인하세요. 함께 볼 곳: 「드럼 교체」(PDF 20쪽).")
            self.assertEqual(len(response["evidence"]), 2)
            self.assert_usage(response, 0, 0)
            self.assertIn("generation_error", self.logged[0])
            self.assertIn(type(error).__name__, self.logged[0]["generation_error"])
            self.assertFalse(self.logged[0]["generation"]["ok"])
            self.assert_well_formed(response)

    def test_incomplete_output_keeps_reported_tokens(self):
        from pipelines.jb import generate as gen

        error = gen.IncompleteOutput("generation incomplete", {"input_tokens": 700, "output_tokens": 2000})
        response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(error=error))
        self.assertFalse(response["abstained"])
        self.assertIn("확인하세요", response["answer"])
        self.assert_usage(response, 700, 2000)

    def test_hard_timeout_returns_guide(self):
        with patch.object(jb, "GENERATION_TIMEOUT_S", 0.2), patch.object(jb, "MIN_GENERATION_S", 0.1):
            started = time.perf_counter()
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM("늦은 답", sleep=5))
        self.assertLess(time.perf_counter() - started, 4)
        self.assertIn("확인하세요", response["answer"])
        self.assert_usage(response, 0, 0)
        self.assertIn("TimeoutError", self.logged[0]["generation_error"])

    def test_no_llm_responses_have_zero_tokens(self):
        index = FakeIndex([parent("A#p10#01", 10, "용지 걸림")])
        low = self.run_answer(fake_result(index, [(0, 0.05)], signal=jb.ABSTAIN_THRESHOLD - 0.01), generation=True)
        scope = self.run_answer(fake_result(index, [], targets=(), others=("MFC-L2750DW",)), "MFC-L2750DW 드럼 리셋",
                                generation=True)
        self.assertEqual(self.logged[0]["abstain_reason"], "out_of_scope")
        parents = [parent("A#p5#01", 5, "기타"), parent("A#p425#01", 425, "인쇄 소음 감소", QUIET_TEXT)]
        quiet = self.run_answer(fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)]),
                                "DCP-T730DW 저소음 모드 설정 방법", generation=True)
        for response in (low, scope, quiet):        # the default FakeLLM fails the test if it is called
            self.assert_usage(response, 0, 0)
            self.assert_well_formed(response)
        self.assertTrue(low["abstained"] and scope["abstained"])
        self.assertFalse(quiet["abstained"])

    def test_response_stays_under_64kb(self):
        huge = "가" * 200_000
        long_parent = parent("A#p10#01", 10, "용지 걸림", text="본문 " * 20_000)
        result = fake_result(FakeIndex([long_parent]), [(0, 0.05)])
        llm = FakeLLM(huge, 5000, 2000)
        response = self.run_answer(result, generation=True, llm=llm)
        self.assert_well_formed(response)
        self.assertLessEqual(len(response["answer"]), jb.MAX_ANSWER_CHARS)
        self.assertLessEqual(self.logged[0]["response_bytes"], 64_000)
        self.assertLessEqual(self.logged[0]["generation"]["prompt_tokens_tiktoken"] or 0,
                             jb.EVIDENCE_TOKEN_CAP + len(jb.ANSWER_PROMPT) + 200)
        self.assertEqual(self.logged[0]["generation"]["evidence_clipped"], 1)

    def test_unexpected_error_still_returns_well_formed_dict(self):
        index = FakeIndex([parent("A#p10#01", 10, "용지 걸림")])
        with patch.object(jb, "evidence_pages", side_effect=KeyError("parent")):
            response = self.run_answer(fake_result(index, [(0, 0.05)]), generation=True)
        self.assert_well_formed(response)
        self.assertTrue(response["abstained"])
        self.assert_usage(response, 0, 0)
        self.assertEqual(self.logged[0]["abstain_reason"], "internal_error")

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
