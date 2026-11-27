import json
import re
import time
import unittest
from collections import Counter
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


def fake_result(index, ranked, targets=("DCP-T730DW",), others=(), signal=None, fallback=None, unknown=()):
    """signal: value for jb.ABSTAIN_SIGNAL (default: comfortably above any threshold)."""
    scores = {"vector_top1": 0.8, "rrf_top1": 0.049}
    if signal is not None:
        scores[jb.ABSTAIN_SIGNAL] = signal
    return {"index": index, "record": {"abstain": None, "embedding": {}, "timings_ms": {}},
            "targets": set(targets), "others": set(others), "unknown": set(unknown), "ranked": ranked,
            "fallback": fallback,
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
    def setUp(self):
        # These tests check how parents are sent and ordered with 8 LLM slots (the k 8 setup they were written
        # for); the default k (3 since 11/25) is checked in test_stage4_step7_defaults.
        target = patch.object(jb, "LLM_EVIDENCE_K", 8)
        target.start()
        self.addCleanup(target.stop)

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
        # retrieval order pinned (cited_first is the default since stage-4 Step 7; covered in test_cited_first_answer)
        with patch.dict(jb.DEFAULTS, {"evidence_order": "retrieval"}):
            response = self.run_answer(self.llm_result(), generation=True, llm=llm)
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "드럼을 교체하세요.")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 20])  # retrieval order
        self.assert_usage(response, 1234, 256)
        self.assert_well_formed(response)
        self.assertEqual(len(llm.calls), 1)                                   # one call per question
        system, user = llm.calls[0][0]
        from pipelines.jb import generate as gen

        self.assertEqual(system["content"], gen.answer_prompt(jb.ANSWER_PROMPT, jb.PROMPT_VERSION))   # default v2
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

    def test_natural_refusal_abstains_but_partial_answer_does_not(self):
        for text in ("\uc124\uba85\uc11c\uc5d0\uc11c \ud574\ub2f9 \uc815\ubcf4\ub97c \ud655\uc778\ud560 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.",
                     "\uc81c\uacf5\ub41c \uadfc\uac70\ub97c \ucc3e\uc9c0 \ubabb\ud588\uc2b5\ub2c8\ub2e4.", "\ubaa8\ub974\uaca0\uc2b5\ub2c8\ub2e4."):
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(text, 900, 5))
            self.assertTrue(response["abstained"], text)
            self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
            self.assertEqual(response["evidence"], [])
            self.assertTrue(self.logged[0]["generation"]["natural_abstention"])
            self.assertEqual(self.logged[0]["abstain_reason"], "llm_no_answer")

        response = self.run_answer(self.llm_result(), generation=True,
                                   llm=FakeLLM("\uc774 \uae30\ub2a5\uc740 \uc9c0\uc6d0\ud558\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4. \uc124\uc815\uc740 \uba54\ub274\uc5d0\uc11c \uc120\ud0dd\ud558\uc138\uc694.", 900, 5))
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "\uc774 \uae30\ub2a5\uc740 \uc9c0\uc6d0\ud558\uc9c0 \uc54a\uc2b5\ub2c8\ub2e4. \uc124\uc815\uc740 \uba54\ub274\uc5d0\uc11c \uc120\ud0dd\ud558\uc138\uc694.")

    def test_refusal_needs_every_sentence(self):
        refusals = ("설명서에서 확인되지 않습니다.", "**모르겠습니다.**", "근거에 해당 정보가 없습니다.",
                    "- **A:** 확인되지 않습니다\n- **B:** 설명서에 나와 있지 않습니다",
                    "설명서에서 A4 인쇄 속도는 확인되지 않습니다. 현지 Brother 웹 사이트에서 참조하라고 안내합니다.")
        answers = ("DCP-T730DW에는 다용도 용지함이 없습니다. 설명서에서 최대 용지량은 확인되지 않습니다.",
                   "한국 제공 여부는 확인되지 않습니다. 한국 제외 기준으로는 약 1,200페이지입니다.",
                   "이 기능은 지원하지 않습니다.", "DCP-T830DW는 잉크젯 프린터입니다.",
                   "드라이버는 Brother 웹 사이트에서 내려받으세요. 설치 후 제품을 다시 시작합니다.")
        for text in refusals:
            self.assertTrue(jb.is_refusal(text), text)
        for text in answers:
            self.assertFalse(jb.is_refusal(text), text)
        response = self.run_answer(self.llm_result(), generation=True,
                                   llm=FakeLLM("설명서에서 확인되지 않습니다.", 900, 5))   # D1-03 / D1-18
        self.assertTrue(response["abstained"])
        self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
        self.assertEqual(response["evidence"], [])
        self.assert_usage(response, 900, 5)

    def test_prompt_v3_replaces_rule_three(self):
        from pipelines.jb import generate as gen

        v2, v3 = (gen.answer_prompt(jb.ANSWER_PROMPT, v) for v in ("v2", "v3"))
        self.assertIn("출시일, 가격, 판매량", v2)
        self.assertIn(gen.PROMPT_RULE3_V3, v3)
        self.assertNotIn("출시일, 가격, 판매량, 보증 기간", v3)                 # old rule 3 gone
        self.assertNotIn("프린터의 기능·설정·사양·절차·문제 해결을 묻는 질문은", v3)
        self.assertEqual(v2.count("\n"), v3.count("\n"))                       # same numbered rules
        for rule in gen.PROMPT_RULES_V2:
            self.assertIn(rule, v3)
        self.assertEqual(jb.PROMPT_VERSION, "v6")                         # default v6 since 11/26

    def test_prompt_v3_abstention_rules(self):
        """Stage-4 Step 2 (decision 11/24): [NO_ANSWER] is no longer limited to question types."""
        from pipelines.jb import generate as gen

        self.assertEqual(gen.PROMPT_VERSIONS, ("v1", "v2", "v3", "v4", "v5", "v6", "v7", "v8"))   # v2 kept next to v3
        v2, v3 = (gen.answer_prompt(jb.ANSWER_PROMPT, v) for v in ("v2", "v3"))
        rule3 = next(line for line in v3.splitlines() if line.startswith("3. "))
        # missing value / procedure anywhere in the evidence -> marker alone, whatever the question type
        self.assertIn("질문이 묻는 핵심 값·절차가 [근거]에 전혀 없을 때만, 다른 말 없이 출력하세요", rule3)
        # redirect-only evidence (D1-03: "see the local website") -> marker
        self.assertIn("다른 곳(웹사이트, 대리점 등)에서 확인하라고만 안내하거나", rule3)
        # any related value in the evidence -> answer it (guards against false rejections)
        self.assertIn("관련 값이 하나라도 있으면 [NO_ANSWER] 대신 그 값을 근거대로 답하세요", rule3)
        self.assertIn("있는 부분을 답하고 없는 부분만", rule3)
        self.assertIn("그것은 답이므로 [NO_ANSWER]를 쓰지 마세요", rule3)
        # v2 still restricts the marker to out-of-scope question types (unchanged)
        self.assertIn("질문이 설명서가 다루지 않는 종류의 정보(출시일", v2)
        self.assertNotIn("관련 값이 하나라도 있으면", v2)

    def test_text_rule_patterns(self):
        """DEFAULTS["abstain"]["text_rule"] pattern set (stage-4 Step 2), fixed by examples."""
        refusals = ("설명서에서 확인되지 않습니다.",
                    "제공된 근거에서 해당 모델의 인쇄 속도를 찾을 수 없습니다.",
                    "근거에 명시되어 있지 않습니다.",
                    "설명서에 해당 내용이 나와 있지 않습니다. 정확한 값은 알 수 없습니다.",
                    "A4 인쇄 속도는 설명서에서 확인할 수 없습니다. 현지 Brother 웹 사이트를 참조하라고 안내되어 있습니다.",
                    "1. **흑백:** 확인되지 않습니다\n2. **컬러:** 확인되지 않습니다")
        answers = ("설명서에서 확인되지 않습니다. 다만 ADF 용량은 최대 20장입니다.",
                   "흑백 인쇄 속도는 확인되지 않습니다. 컬러는 분당 최대 6매입니다.",
                   "DCP-T530DW에는 ADF가 없습니다.",                      # missing feature = an answer
                   "메뉴 → 일반 설정 → 저소음 모드를 선택하세요.",
                   "잉크 잔량이 부족하면 화면에 메시지가 표시됩니다. 잉크를 보충하세요.",
                   "Brother 웹 사이트에서 드라이버를 내려받아 설치하세요.")  # a redirect that is the procedure
        for text in refusals:
            self.assertTrue(jb.is_refusal(text), text)
        for text in answers:
            self.assertFalse(jb.is_refusal(text), text)

    def test_text_rule_option(self):
        refusal = "설명서에서 확인되지 않습니다."
        self.assertIs(jb.DEFAULTS["abstain"]["text_rule"], True)      # 59bb9e2 behaviour kept (Step 7 decides)
        abstain = {**jb.DEFAULTS["abstain"], "text_rule": False}
        with patch.dict(jb.DEFAULTS, {"abstain": abstain}):
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(refusal, 900, 5))
            self.assertFalse(response["abstained"])                      # off: the sentence is an answer
            self.assertEqual(response["answer"], refusal)
            self.assertIsNone(self.logged[0]["abstain_reason"])
            log = self.logged[0]["generation"]
            self.assertTrue(log["natural_abstention"])                  # still logged for offline comparison
            self.assertFalse(log["text_rule"])
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM("[NO_ANSWER]", 900, 5))
            self.assertTrue(response["abstained"])                       # the marker abstains either way
        response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(refusal, 900, 5))
        self.assertTrue(response["abstained"])                           # on (default)
        self.assertTrue(self.logged[0]["generation"]["text_rule"])

    EXP_039_Q = "DCP-T730DW에서 카카오톡으로 받은 사진을 앱에서 바로 인쇄하는 공식 기능이 있나요?"
    EXP_039_A = ("설명서에는 카카오톡에서 받은 사진을 앱에서 바로 인쇄하는 공식 기능이 명시되어 있지 않습니다. "
                 "다만 Brother iPrint&Scan으로 사진을 인쇄하는 절차는 안내되어 있습니다. "
                 "앱을 시작하고 제품을 선택한 뒤 **인쇄**를 눌러 사진 파일을 선택하고, 필요한 설정을 변경한 다음 "
                 "**인쇄**를 누르세요. 카카오톡 사진을 이 절차에서 직접 선택할 수 있는지는 설명서에서 확인되지 않습니다.")

    def test_alternative_rule_examples(self):
        """DEFAULTS["abstain"]["alternative_rule"]: refusal + "다만/대신/대안으로/참고로" alternative."""
        self.assertIs(jb.DEFAULTS["abstain"]["alternative_rule"], False)            # default off
        refusals = (
            (self.EXP_039_Q, self.EXP_039_A),                                        # EXP-039
            ("DCP-T730DW로 NFC 인쇄를 할 수 있나요?",
             "설명서에서 NFC 인쇄는 확인되지 않습니다. 대신 Wi-Fi Direct로 모바일 기기에서 인쇄할 수 있습니다."),
            ("자동 양면 스캔 방법을 알려 주세요.",
             "자동 양면 스캔은 설명서에 나와 있지 않습니다. 대안으로 한 면씩 스캔한 뒤 파일을 합치는 방법이 있습니다."),
            ("에어프린트 설정은 어떻게 하나요?",
             "에어프린트 설정은 설명서에서 확인할 수 없습니다. 참고로 Brother Mobile Connect 앱으로 인쇄할 수 있습니다."),
            (None, "설명서에 해당 내용이 명시되어 있지 않습니다. 다만, 수동 급지 슬롯 사용 절차는 안내되어 있습니다."),
        )
        answers = (
            ("A와 B의 페이지는?", "A는 확인되지 않습니다. B는 30페이지입니다."),        # partial answer
            ("DCP-T530DW 다용도 용지함 용량은?",
             "다용도 용지함이 없습니다. 수동 급지 슬롯에 1매 넣을 수 있습니다."),       # missing feature
            ("A와 B의 페이지는?", "A는 확인되지 않습니다. 참고로 B는 30페이지입니다."),  # marker, but B is asked
            ("DCP-T730DW의 ADF 용량은?",
             "설명서에서 확인되지 않습니다. 다만 ADF 용량은 최대 20장입니다."),            # the asked value
            ("흑백과 컬러 인쇄 속도는?",
             "흑백 인쇄 속도는 확인되지 않습니다. 컬러는 분당 최대 6매입니다."),          # no marker
            ("NFC 인쇄가 되나요?",
             "다만 NFC는 지원하지 않습니다. 설명서에서 확인되지 않습니다."),              # marker first, no refusal first
            ("드라이버 설치 방법은?",
             "Brother 웹 사이트에서 드라이버를 내려받으세요. 참고로 설치 후 다시 시작합니다."),
        )
        for question, text in refusals:
            self.assertTrue(jb.is_refusal(text, question, alternative=True), text)
            self.assertFalse(jb.is_refusal(text, question, alternative=False), text)  # needs the rule
        for question, text in answers:
            self.assertFalse(jb.is_refusal(text, question, alternative=True), text)

    def test_alternative_rule_option(self):
        abstain = {**jb.DEFAULTS["abstain"], "alternative_rule": True}
        with patch.dict(jb.DEFAULTS, {"abstain": abstain}):
            self.assertTrue(jb.is_refusal(self.EXP_039_A, self.EXP_039_Q))
            response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(self.EXP_039_A, 900, 5))
            self.assertTrue(response["abstained"])
            self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
            self.assertTrue(self.logged[0]["generation"]["natural_abstention"])
        self.assertFalse(jb.is_refusal(self.EXP_039_A, self.EXP_039_Q))             # default off
        response = self.run_answer(self.llm_result(), generation=True, llm=FakeLLM(self.EXP_039_A, 900, 5))
        self.assertFalse(response["abstained"])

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

    def test_unknown_model_abstains_without_llm(self):
        index = FakeIndex([parent("A#p10#01", 10, "드럼")])
        response = self.run_answer(fake_result(index, [], targets=(), unknown=("MFC-L2750DW",)),
                                   "MFC-L2750DW 드럼 리셋", generation=True)
        self.assertTrue(response["abstained"])
        self.assertIn("MFC-L2750DW", response["answer"])
        self.assertEqual(response["evidence"], [])
        self.assert_usage(response, 0, 0)
        self.assertEqual(self.logged[0]["abstain_reason"], "unknown_model")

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
                             jb.EVIDENCE_TOKEN_CAP + len(jb.ANSWER_PROMPT) + 300)   # +100: v5 rule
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

    def test_llm_gets_distinct_parents_response_keeps_five_pages(self):
        # D1-06: two parents on page 10 (different rows); D1-07/D1-30: the answer parent ranked past 5 pages
        parents = [parent("A#p10#02", 10, "복사 행", text="복사 490 W"),
                   parent("A#p10#01", 10, "인쇄 행", text="인쇄 470 W")]
        parents += [parent(f"A#p{p}#01", p, f"절 {p}") for p in (20, 30, 40, 50, 60, 70, 80, 90)]
        ranked = [(i, 0.05 - i * 0.001) for i in range(len(parents))]
        llm = FakeLLM("인쇄 시 약 470 W입니다.")
        with patch.object(jb, "NEIGHBOR", {"enabled": False}):
            response = self.run_answer(fake_result(FakeIndex(parents), ranked), generation=True, llm=llm)
        prompt = json.dumps(llm.calls[0][0], ensure_ascii=False)
        self.assertIn("인쇄 470 W", prompt)          # second parent on page 10 is not dropped
        self.assertIn("절 70", prompt)               # 8 parents: ranks 1-8
        self.assertNotIn("절 80", prompt)
        self.assertEqual(self.logged[0]["generation"]["evidence"], jb.LLM_EVIDENCE_K)
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 20, 30, 40, 50])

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

    # ------------------------------------------------------------ stage-4 Step 3: cited evidence

    def test_parse_cited_line(self):
        answer = "ADF에는 최대 20매를 넣을 수 있습니다."
        cases = {                                   # text -> (status, numbers, dropped)
            f"{answer}\n근거: [2][7]": ("ok", [2, 7], []),
            f"{answer}\n\n근거: [7], [2]  ": ("ok", [7, 2], []),
            f"{answer}\n**근거:** [3, 1]": ("ok", [3, 1], []),
            f"{answer}\n근거: [2][2][7][2]": ("ok", [2, 7], []),               # duplicates
            f"{answer}\n근거: [2][9][0]": ("ok", [2], [9, 0]),                 # out of range dropped
            f"{answer}\n근거: [9]": ("out_of_range", [], [9]),
            f"{answer} 근거: [2]": ("ok", [2], []),                            # after the last sentence
            f"{answer}근거: [1]": ("ok", [1], []),                             # E06: no space after "."
            f"1. 메뉴를 누릅니다.\n2. **[OK]**를 누릅니다. 근거: [4][1]": ("ok", [4, 1], []),
            f"{answer}\n근거: 2번, 7번": ("malformed", [], []),
            f"{answer}\n근거: 없음": ("malformed", [], []),
            answer: ("missing", [], []),
            f"{answer} 근거: 무선 설정만 나와 있습니다.": ("missing", [], []),     # answer text, kept
            f"{answer} [1]": ("missing", [], []),                              # no label
            f"근거: [1]\n{answer}": ("missing", [], []),                       # not at the end
        }
        for text, (status, numbers, dropped) in cases.items():
            with self.subTest(text=text):
                rest, info = jb.parse_cited(text, 8)
                self.assertEqual((info["status"], info["numbers"], info["dropped"]), (status, numbers, dropped))
                if status in ("missing", "malformed"):
                    self.assertEqual(rest, text.strip())                      # answer untouched
                    self.assertEqual(info["line"] is None, status == "missing")
                else:
                    self.assertTrue(info["line"].lstrip("*").startswith("근거"))
                    self.assertNotIn("근거", rest)                            # the citation never reaches the answer
                    self.assertTrue(rest.endswith(("있습니다.", "누릅니다.")), rest)

    def test_cited_evidence_order_and_limit(self):
        evidence = [{"document_id": "D", "pdf_page": p, "parent_chunk_id": f"D#{p}"} for p in (10, 20, 30, 40, 50)]
        llm = evidence + [{"document_id": "D", "pdf_page": p, "parent_chunk_id": f"D#{p}"} for p in (60, 70, 80)]
        llm.insert(6, {"document_id": "D", "pdf_page": 69, "parent_chunk_id": "D#69", "_record": {},
                       "neighbor_of": "D#70"})               # attached neighbor = [7], right before [8] (p70)
        pages = lambda items: [e["pdf_page"] for e in items]                  # noqa: E731
        self.assertEqual(pages(jb.cited_evidence(evidence, llm, [7, 2])), [69, 20, 10, 30, 40])
        self.assertEqual(pages(jb.cited_evidence(evidence, llm, [8, 9, 7])), [70, 80, 69, 10, 20])
        self.assertNotIn("_record", jb.cited_evidence(evidence, llm, [7])[0])
        self.assertEqual(pages(jb.cited_evidence(evidence, llm, [6, 7, 8, 9, 10, 1])), [60, 69, 70, 80, 10])
        self.assertEqual(pages(jb.cited_evidence(evidence, llm, [])), [10, 20, 30, 40, 50])
        same_page = [{"document_id": "D", "pdf_page": 30, "parent_chunk_id": "D#30b"}]
        self.assertEqual(pages(jb.cited_evidence(evidence, same_page, [1])), [30, 10, 20, 40, 50])  # page dedup

    def cite_result(self):
        parents = [parent(f"A#p{p}#01", p, f"절 {p}") for p in (10, 20, 30, 40, 50, 60, 70, 80)]
        return fake_result(FakeIndex(parents), [(i, 0.05 - i * 0.001) for i in range(len(parents))])

    def test_cited_first_answer(self):
        llm = FakeLLM("ADF 최대 20매입니다.\n근거: [8][2]", 900, 30)
        with patch.object(jb, "NEIGHBOR", {"enabled": False}), \
                patch.dict(jb.DEFAULTS, {"evidence_order": "cited_first"}):
            response = self.run_answer(self.cite_result(), generation=True, llm=llm)
        self.assertEqual(response["answer"], "ADF 최대 20매입니다.")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [80, 20, 10, 30, 40])
        self.assert_usage(response, 900, 30)
        system, user = (m["content"] for m in llm.calls[0][0])
        from pipelines.jb import generate as gen

        self.assertIn(gen.PROMPT_RULE5_CITE_V6 if jb.PROMPT_VERSION == "v6" else gen.PROMPT_RULE5_CITE, system)
        self.assertNotIn("근거 번호나 쪽 번호는 답에 적지 않아도", system)
        self.assertIn("[1] 문서 MAN-INKJET-CVT830", user)
        self.assertIn("[8] 문서 MAN-INKJET-CVT830", user)
        log = self.logged[0]
        self.assertEqual(log["generation"]["cited"]["numbers"], [8, 2])
        self.assertEqual(log["generation"]["cited"]["parents"], ["A#p80#01", "A#p20#01"])
        self.assertTrue(log["evidence_order"]["applied"])
        self.assertEqual(log["answer"], "ADF 최대 20매입니다.")

        # no / malformed line: retrieval order, answer as written
        for text, answer in (("ADF 최대 20매입니다.", "ADF 최대 20매입니다."),
                             ("ADF 최대 20매입니다.\n근거: 8번", "ADF 최대 20매입니다.\n근거: 8번")):
            with patch.object(jb, "NEIGHBOR", {"enabled": False}), \
                    patch.dict(jb.DEFAULTS, {"evidence_order": "cited_first"}):
                response = self.run_answer(self.cite_result(), generation=True, llm=FakeLLM(text))
            self.assertEqual(response["answer"], answer)
            self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 20, 30, 40, 50])
            self.assertFalse(self.logged[0]["evidence_order"]["applied"])

    def test_retrieval_order_keeps_prompt_and_answer(self):
        llm = FakeLLM("ADF 최대 20매입니다.\n근거: [8]")
        with patch.object(jb, "NEIGHBOR", {"enabled": False}), \
                patch.dict(jb.DEFAULTS, {"evidence_order": "retrieval"}):     # default cited_first since Step 7
            response = self.run_answer(self.cite_result(), generation=True, llm=llm)
        system, user = (m["content"] for m in llm.calls[0][0])
        from pipelines.jb import generate as gen

        self.assertEqual(system, gen.answer_prompt(jb.ANSWER_PROMPT, jb.PROMPT_VERSION))
        self.assertIn("[근거 8] 문서", user)
        self.assertEqual(response["answer"], "ADF 최대 20매입니다.\n근거: [8]")   # not parsed when off
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 20, 30, 40, 50])
        self.assertNotIn("cited", self.logged[0]["generation"])
        self.assertNotIn("evidence_order", self.logged[0])

    def test_cited_first_ignored_on_abstention(self):
        with patch.object(jb, "NEIGHBOR", {"enabled": False}), \
                patch.dict(jb.DEFAULTS, {"evidence_order": "cited_first"}):
            for text in ("[NO_ANSWER]\n근거: [3]", "설명서에서 확인되지 않습니다.\n근거: [3]"):
                response = self.run_answer(self.cite_result(), generation=True, llm=FakeLLM(text, 900, 5))
                self.assertTrue(response["abstained"], text)
                self.assertEqual(response["evidence"], [])
                self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
                self.assertFalse(self.logged[0]["generation"]["marker_with_text"])   # the line is not text
                self.assertNotIn("evidence_order", self.logged[0])
            low = fake_result(self.cite_result()["index"], [(0, 0.05)], signal=jb.ABSTAIN_THRESHOLD - 0.01)
            response = self.run_answer(low, generation=True)             # score abstention: no LLM call
            self.assertTrue(response["abstained"])
            self.assertEqual(response["evidence"], [])

    def test_evidence_order_is_checked(self):
        with patch.dict(jb.DEFAULTS, {"evidence_order": "cited"}), self.assertRaises(ValueError):
            jb.check_defaults()

    # ------------------------------------------------------------ evidence_page "answer_match" (EXP-012 / EXP-022)

    def two_page_result(self):
        """[1] = a parent over PDF p.622-623 whose 470 W row is on p.623, [2] = a one-page parent (p.630)."""
        doc = "MAN-LASER-L2000"
        wide = {**parent("L#p622#01", 622, "소비 전력", doc=doc), "pdf_page_end": 623}
        single = parent("L#p630#01", 630, "용지 용량", doc=doc)
        children = [
            {"chunk_id": "L#p622#01-c1", "document_id": doc, "parent_chunk_id": "L#p622#01",
             "pdf_page_start": 622, "pdf_page_end": 622, "text": "소비 전력 | 대기 | 6.5 W"},
            {"chunk_id": "L#p622#01-c2", "document_id": doc, "parent_chunk_id": "L#p622#01",
             "pdf_page_start": 623, "pdf_page_end": 623, "text": "| 인쇄 중 | 470 W |"},
            {"chunk_id": "L#p630#01-c1", "document_id": doc, "parent_chunk_id": "L#p630#01",
             "pdf_page_start": 630, "pdf_page_end": 630, "text": "용지함 250매 인쇄 중 470 W"},
        ]
        index = FakeIndex([wide, single])
        index.chunks += children
        return fake_result(index, [(0, 0.05), (1, 0.04)])

    def answer_match(self, text, rule="answer_match"):
        with patch.object(jb, "NEIGHBOR", {"enabled": False}), \
                patch.dict(jb.DEFAULTS, {"evidence_order": "cited_first", "evidence_page": rule}):
            return self.run_answer(self.two_page_result(), generation=True, llm=FakeLLM(text))

    def test_answer_match_moves_to_value_page(self):
        response = self.answer_match("인쇄 중 소비 전력은 470 W입니다.\n근거: [1]")
        # value page first; the retrieval-order fill still lists the parent start (another page, dedup as before)
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [623, 622, 630])
        self.assertEqual(self.logged[0]["evidence_page"]["moved"],
                         [{"number": 1, "parent_chunk_id": "L#p622#01", "from": 622, "to": 623}])
        response = self.answer_match("인쇄 중 소비 전력은 470 W입니다.\n근거: [1]", rule="start")   # off: as before
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [622, 630])
        self.assertNotIn("evidence_page", self.logged[0])

    def test_answer_match_without_overlap_keeps_start(self):
        response = self.answer_match("제어판에서 변경할 수 있습니다.\n근거: [1]")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [622, 630])
        self.assertEqual(self.logged[0]["evidence_page"]["moved"], [])
        index = self.two_page_result()["index"]
        item = {"parent_chunk_id": "L#p622#01", "pdf_page": 622}
        self.assertIsNone(jb.answer_page(item, "70 W입니다.", index))        # 70 W is not 470 W / 6.5 W
        self.assertEqual(jb.answer_page(item, "6.5 W입니다.", index), 622)

    def test_answer_match_single_page_parent_unchanged(self):
        response = self.answer_match("용지함에는 250매를 넣을 수 있습니다.\n근거: [2]")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [630, 622])
        self.assertEqual(self.logged[0]["evidence_page"]["moved"], [])
        index = self.two_page_result()["index"]
        index.chunks[-1] = {**index.chunks[-1], "pdf_page_start": 631}       # even a stray child page
        self.assertIsNone(jb.answer_page({"parent_chunk_id": "L#p630#01"}, "250매", index))

    def test_answer_match_refusal_has_no_evidence(self):
        for text in ("[NO_ANSWER]\n근거: [1]", "설명서에서 확인되지 않습니다.\n근거: [1]"):
            response = self.answer_match(text)
            self.assertTrue(response["abstained"], text)
            self.assertEqual(response["evidence"], [])
            self.assertNotIn("evidence_page", self.logged[0])

    def test_evidence_page_is_checked(self):
        with patch.dict(jb.DEFAULTS, {"evidence_page": "answer"}), self.assertRaises(ValueError):
            jb.check_defaults()


class MergePageTablesTest(unittest.TestCase):
    """parse.py --merge-page-tables: rules for a table continued on the next page."""

    # inkjet p459 -> p460 (사양 > 인쇄 용지 사양), cells as e2 builds them
    A_HEADER = ["용지 입력", "용지함", "용지 유형 1", "일반 용지"]
    A_ROWS = [
        ["", "", "용지 크기", "A4, Letter"],
        ["", "수동 급지 슬롯 (DCP-T530DW/ DCP-T535DW/ DCP-T536DW/", "용지 유형 1", "일반 용지"],
        ["", "", "용지 크기", "A4, Letter"],
    ]
    B_HEADER = ["용지 입력", "DCP-T730DW/ DCP-T735DW)", "최대 용지용량", "최대 1매"]
    B_ROWS = [["용지 출력 1", "", "", "최대 50매"]]

    @staticmethod
    def parse():
        from pipelines.jb import parse
        return parse

    def table_line(self, text, page, y0, y1, key, info, markdown="md"):
        parse = self.parse()
        return parse.Line(text, page, 50, y0, 500, y1=y1, table=(key, markdown, info))

    def test_reference_case_joins_the_cut_row(self):
        parse = self.parse()
        result, reason = parse.merge_grids(self.A_HEADER, self.A_ROWS, self.B_HEADER, self.B_ROWS)
        self.assertIsNone(reason)
        header, rows, detail = result
        self.assertEqual(header, self.A_HEADER)
        self.assertEqual(rows[:3], self.A_ROWS)  # page p rows untouched
        self.assertEqual(rows[3], ["", "수동 급지 슬롯 (DCP-T530DW/DCP-T535DW/DCP-T536DW/DCP-T730DW/DCP-T735DW)",
                                   "최대 용지용량", "최대 1매"])
        self.assertEqual(rows[4], ["용지 출력 1", "", "", "최대 50매"])
        self.assertEqual(detail, {"rule": "first_cell", "header_rows_dropped": 0, "rows_joined": 1})

    def test_repeated_header_row_is_dropped(self):
        parse = self.parse()
        result, reason = parse.merge_grids(["오류 메시지", "원인", "조치"], [["[덮개 열림]", "a", "b"]],
                                           ["오류 메시지", "원인", "조치"], [["[용지 걸림]", "c", "d"]])
        self.assertIsNone(reason)
        self.assertEqual(result[1], [["[덮개 열림]", "a", "b"], ["[용지 걸림]", "c", "d"]])
        self.assertEqual(result[2]["header_rows_dropped"], 1)
        # blank header: A's first row stands for the header (inkjet p158 -> p159 "옵션 | 설명 |")
        result, reason = parse.merge_grids(["", "", ""], [["옵션", "설명", ""], ["[농도]", "x", ""]],
                                           ["", "", ""], [["옵션", "설명", ""], ["[배경 제거]", "y", ""]])
        self.assertIsNone(reason)
        self.assertEqual(result[1], [["옵션", "설명", ""], ["[농도]", "x", ""], ["[배경 제거]", "y", ""]])

    def test_different_column_count_is_not_merged(self):
        parse = self.parse()
        result, reason = parse.merge_grids(self.A_HEADER, self.A_ROWS, self.B_HEADER[:3], [["a", "b", "c"]])
        self.assertIsNone(result)
        self.assertEqual(reason, "columns")

    def test_no_repeated_header_or_label_is_not_merged(self):
        parse = self.parse()
        result, reason = parse.merge_grids(["옵션", "설명"], [["[품질]", "해상도"]], ["", ""], [["[농도]", "밀도"]])
        self.assertIsNone(result)
        self.assertEqual(reason, "no_repeat")
        # the first cell repeats an older label, not the one carried down to the last row: ambiguous
        rows = [["용지 입력", "a"], ["용지 출력", "b"]]
        result, reason = parse.merge_grids(["", ""], rows, ["", ""], [["용지 입력", "c"]])
        self.assertEqual(reason, "no_repeat")

    def test_open_cell_without_continuation_is_not_merged(self):
        parse = self.parse()
        b_rows = [["", "", "최대 용지용량", "최대 1매"]]  # same column of the next row is blank
        result, reason = parse.merge_grids(self.A_HEADER, self.A_ROWS, ["", "", "", ""],
                                           [["용지 입력"] + b_rows[0][1:]])
        self.assertIsNone(result)
        self.assertEqual(reason, "open_cell_next_blank")

    def test_position_needs_page_edges(self):
        parse = self.parse()
        info = parse.TableInfo(10, (40, 600, 550, 800), 842, ["a", "b"], [])
        footnote = parse.Line("1 웹 기반 관리에서 변경한 후에만", 10, 40, 805, 300, y1=815)
        self.assertTrue(parse.at_page_bottom(info, []))
        self.assertFalse(parse.at_page_bottom(info, [footnote]))
        high = parse.TableInfo(10, (40, 300, 550, 600), 842, ["a", "b"], [])
        self.assertFalse(parse.at_page_bottom(high, []))
        top = parse.TableInfo(11, (40, 70, 550, 700), 842, ["a", "b"], [])
        home = parse.Line("Home > 사양", 11, 40, 30, 300, y1=40)
        label = parse.Line("[네트워크]", 11, 40, 50, 300, y1=62)
        self.assertTrue(parse.at_page_top(top, [home]))
        self.assertFalse(parse.at_page_top(top, [home, label]))

    def test_merged_table_takes_the_first_place_and_keeps_text_order(self):
        parse = self.parse()
        a = parse.TableInfo(459, (40, 500, 550, 800), 842, self.A_HEADER, self.A_ROWS)
        b = parse.TableInfo(460, (40, 60, 550, 300), 842, self.B_HEADER, self.B_ROWS)
        lines = [
            parse.Line("인쇄 용지 사양", 459, 40, 470, 200, y1=480),
            self.table_line("cell a1", 459, 510, 520, (459, 0), a),
            self.table_line("cell a2", 459, 700, 710, (459, 0), a),
            self.table_line("cell b1", 460, 70, 80, (460, 0), b),
            parse.Line("광택지의 경우 번짐 방지", 460, 40, 320, 400, y1=330),
        ]
        stats, log = Counter(), []
        out, merges = parse.tables_markdown_merged(lines, stats, log)
        self.assertEqual([line.text.split("\n")[0] for line in out],
                         ["인쇄 용지 사양", "| 용지 입력 | 용지함 | 용지 유형 1 | 일반 용지 |", "광택지의 경우 번짐 방지"])
        self.assertEqual(out[1].page, 459)
        self.assertIn("| 용지 출력 1 |  |  | 최대 50매 |", out[1].text)
        self.assertEqual(merges, [{"pdf_page_start": 459, "pdf_page_end": 460, "tables": 2,
                                   "header_rows_dropped": 0, "rows_joined": 1}])
        self.assertEqual(log, [(459, "merged:first_cell+row_joined")])
        # the same lines without the option: two separate tables, as before
        plain = parse.tables_markdown(lines)
        self.assertEqual(len(plain), 4)


def bparent(chunk_id, page, text, title="사양", end=None):
    return {**parent(chunk_id, page, title, text=text), "pdf_page_end": end or page}


class Stage5PathsTest(unittest.TestCase):
    """Stage-5 WP3: same-page sibling parents and table cell labels."""

    PARENTS = {
        "MAN-X#p55#01": {"document_id": "MAN-X", "title": "용지 확인 설정 변경", "pdf_page_start": 55,
                         "applicable_models": ["DCP-T530DW", "DCP-T730DW"], "text": "메뉴 ..."},
        "MAN-X#p55#02": {"document_id": "MAN-X", "title": "용지 확인 설정 변경", "pdf_page_start": 55,
                         "applicable_models": ["MFC-T930DW", "MFC-T935DW"], "text": "설정 ..."},
        "MAN-X#p55#03": {"document_id": "MAN-X", "title": "다른 절", "pdf_page_start": 55,
                         "applicable_models": ["MFC-T930DW"], "text": "..."},
        "MAN-X#p56#01": {"document_id": "MAN-X", "title": "용지 확인 설정 변경", "pdf_page_start": 56,
                         "applicable_models": ["MFC-T930DW"], "text": "..."},
    }

    def evidence(self, *pids):
        return [{"parent_chunk_id": p, "document_id": "MAN-X", "pdf_page": 55} for p in pids]

    def test_sibling_of_other_question_model_added_after_its_page(self):
        out, added = jb.sibling_parents(self.evidence("MAN-X#p55#01", "MAN-X#p56#01"), self.PARENTS,
                                        ["DCP-T530DW", "MFC-T930DW"])
        self.assertEqual([i["parent_chunk_id"] for i in out], ["MAN-X#p55#01", "MAN-X#p55#02", "MAN-X#p56#01"])
        self.assertEqual(added[0]["sibling_of"], "MAN-X#p55#01")

    def test_no_sibling_when_models_covered_or_not_asked(self):
        both = self.evidence("MAN-X#p55#01", "MAN-X#p55#02")
        self.assertEqual(jb.sibling_parents(both, self.PARENTS, ["DCP-T530DW", "MFC-T930DW"])[1], [])
        # similar model (MFC-T935DW not asked) is not a reason to add #02
        self.assertEqual(jb.sibling_parents(self.evidence("MAN-X#p55#01"), self.PARENTS,
                                            ["DCP-T530DW", "DCP-T730DW"])[1], [])
        self.assertEqual(jb.sibling_parents(self.evidence("MAN-X#p55#01"), self.PARENTS, ["DCP-T530DW", "MFC-T930DW"],
                                            max_added=0)[1], [])

    def test_table_row_condition_labels(self):
        # inkjet p.461 scanner row (EXP-022): the ADF value is the one after "(ADF에서) 3"
        row = ("| Resolution(해상도) | Resolution(해상도) 최대 19200 × 19200dpi(보간) 1 2 (스캐너 유리에서) "
               "최대 1200 × 2400dpi(광학) (ADF에서) 3 최대 1200 × 600dpi(광학) |")
        out = jb.label_table_cells(row)
        self.assertIn("/ 스캐너 유리에서: 최대 1200 × 2400dpi(광학)", out)
        self.assertIn("/ ADF에서(각주 3): 최대 1200 × 600dpi(광학)", out)
        self.assertTrue(out.startswith("| Resolution(해상도) |"))
        width = "| 스캔 너비 | (스캐너 유리) 폭: 최대 213.9mm (ADF) 3 폭: 최대 213.9mm 길이: 최대 353.6mm |"
        self.assertIn("| 스캐너 유리: 폭: 최대 213.9mm / ADF(각주 3): 폭:", jb.label_table_cells(width))

    def test_table_labels_leave_model_lists_and_single_labels(self):
        printer = ("| Resolution(해상도) | 최대 1200 × 6000dpi (Windows만 해당) (DCP-T530DW/DCP-T535DW) "
                   "최대 1200 × 6000dpi (DCP-T730DW/MFC-T930DW) |")
        self.assertEqual(jb.label_table_cells(printer), printer)
        single = "| 무게 | (본체) 약 8.6kg |\n(스캐너 유리에서) 최대 1 (ADF에서) 최대 2"
        self.assertEqual(jb.label_table_cells(single), single)


class NeighborTest(unittest.TestCase):
    PREV_TABLE = ("사양 > 인쇄 용지 사양\n| 용지 입력 | 용지함 | 용지 유형 | 일반 용지 |\n| --- | --- | --- | --- |\n"
                  "|  | 다용도 용지함 (DCP-T530DW/ | 용지 크기 | A4 |")

    def test_table_continuations(self):
        prev = bparent("D#p459#02", 459, self.PREV_TABLE)
        cases = {
            "table_blank_first_cell": "사양 > 인쇄 용지 사양\n|  | 계속 | 용지 크기 | A5 |\n| --- | --- | --- | --- |",
            "table_header_repeat": "사양 > 인쇄 용지 사양\n| 용지 입력 | 용지함 | 용지 유형 | 일반 용지 |\n| --- | --- | --- | --- |",
            "table_first_cell_repeat": "사양 > 인쇄 용지 사양\n| 용지 입력 | 다른 칸 | 최대 | 1매 |\n| --- | --- | --- | --- |",
            "table_model_list_close": "사양 > 인쇄 용지 사양\n| 출력 | DCP-T730DW/ DCP-T735DW) | 최대 | 1매 |",
        }
        for reason, text in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(jb.continuation_reason(prev, bparent("D#p460#01", 460, text)), reason)
        # a new table with its own header and a non-blank first cell is not a continuation
        new = bparent("D#p460#02", 460, "사양 > 팩스 사양\n| 호환성 | ITU-T 그룹 3 |\n| --- | --- |")
        self.assertIsNone(jb.continuation_reason(prev, new))
        # an all-blank header row is skipped: the first real row decides
        blank_head = bparent("D#p460#03", 460, "사양 > 문서\n|  |  |\n| --- | --- |\n| 해상도 | 1200dpi |")
        self.assertIsNone(jb.continuation_reason(prev, blank_head))

    def test_paragraph_continuation(self):
        cut = bparent("D#p10#01", 10, "용지 걸림\n걸린 용지를 천천히 당겨서", title="용지 걸림")
        done = bparent("D#p10#01", 10, "용지 걸림\n걸린 용지를 천천히 당겨 꺼냅니다.", title="용지 걸림")
        rest = bparent("D#p11#01", 11, "용지 걸림\n제품 밖으로 꺼냅니다.", title="용지 걸림")
        step = bparent("D#p11#01", 11, "용지 걸림\n2. 덮개를 닫습니다.", title="용지 걸림")
        self.assertEqual(jb.continuation_reason(cut, rest), "paragraph_continues")
        self.assertIsNone(jb.continuation_reason(done, rest))   # sentence ended
        self.assertIsNone(jb.continuation_reason(cut, step))    # next starts a new list item

    def neighbor_index(self, parents, sha="abc"):
        index = FakeIndex(parents)
        index.meta = {"parents_sha256": sha}
        order = {p["chunk_id"]: (parents[i - 1]["chunk_id"] if i else None) for i, p in enumerate(parents)}
        records = {p["chunk_id"]: p for p in parents}
        return index, patch.object(jb, "parent_order", return_value=(sha, order, records))

    def test_attach_puts_previous_parent_right_before(self):
        prev = bparent("D#p459#02", 459, self.PREV_TABLE)
        cont = bparent("D#p460#01", 460, "사양 > 인쇄 용지 사양\n| 용지 입력 | DCP-T730DW/ DCP-T735DW) | 최대 | 1매 |")
        index, order = self.neighbor_index([prev, cont])
        evidence = [{"chunk_id": "c1", "parent_chunk_id": "D#p460#01", "document_id": cont["document_id"],
                     "pdf_page": 460}]
        with order:
            llm_evidence, added, info = jb.attach_neighbors(evidence, index, 2)
        self.assertEqual([e["parent_chunk_id"] for e in llm_evidence], ["D#p459#02", "D#p460#01"])
        self.assertEqual(info["added"], [{"parent_chunk_id": "D#p459#02", "before": "D#p460#01",
                                          "reason": "table_first_cell_repeat", "pdf_page": 459}])
        # previous parent on the same page: the continuation does not start at a page top -> nothing added
        same_page = {**prev, "pdf_page_start": 460, "pdf_page_end": 460}
        index, order = self.neighbor_index([same_page, cont])
        with order:
            self.assertEqual(jb.attach_neighbors(evidence, index, 2)[1], [])
        # index built from another chunks_B.jsonl: skipped, logged
        index, order = self.neighbor_index([prev, cont])
        index.meta["parents_sha256"] = "other"
        with order:
            _, added, info = jb.attach_neighbors(evidence, index, 2)
        self.assertEqual((added, info["skipped"]), ([], "parents_file_differs_from_index"))

    def test_evidence_keeps_five_and_ranked_parents_first(self):
        ranked = [{"document_id": "D", "pdf_page": p, "parent_chunk_id": f"D#{p}"} for p in (10, 20, 30, 40, 50)]
        added = [{"document_id": "D", "pdf_page": 9, "parent_chunk_id": "D#9", "_record": {}}]
        merged = jb.merge_evidence(ranked, added)
        self.assertEqual(len(merged), 5)
        self.assertEqual([e["pdf_page"] for e in merged], [10, 20, 30, 40, 50])   # no ranked parent pushed out
        merged = jb.merge_evidence(ranked[:3], added + [{"document_id": "D", "pdf_page": 20, "parent_chunk_id": "x"}])
        self.assertEqual([e["pdf_page"] for e in merged], [10, 20, 30, 9])         # fills free slots, page dedup
        self.assertNotIn("_record", merged[-1])

    def test_answer_with_neighbor_logs_and_feeds_llm(self):
        prev = bparent("D#p459#02", 459, self.PREV_TABLE)
        cont = bparent("D#p460#01", 460, "사양 > 인쇄 용지 사양\n|  | DCP-T730DW/ DCP-T735DW) | 최대 | 1매 |")
        index, order = self.neighbor_index([prev, cont])
        result = fake_result(index, [(1, 0.05)])
        llm, logged = FakeLLM(), []
        with order, patch.object(jb, "NEIGHBOR", {"enabled": True, "max_added": 2}), \
                patch.object(jb, "PROMPT_VERSION", "v2"), patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=logged.append), patch.object(jb, "GENERATION", True), \
                patch("pipelines.jb.generate.generate", llm):
            response = jb.answer("DCP-T730DW 다용도 용지함 용량")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [460, 459])
        self.assertEqual(logged[0]["neighbor"]["added"][0]["reason"], "table_blank_first_cell")
        system, user = (m["content"] for m in llm.calls[0][0])
        self.assertLess(user.index("PDF 459쪽"), user.index("PDF 460쪽"))
        self.assertIn("9. ", system)
        self.assertEqual(logged[0]["generation"]["prompt_version"], "v2")

    def test_prompt_versions(self):
        from pipelines.jb import generate as gen

        self.assertEqual(gen.answer_prompt(jb.ANSWER_PROMPT, "v1"), jb.ANSWER_PROMPT)
        v2 = gen.answer_prompt(jb.ANSWER_PROMPT, "v2")
        self.assertTrue(v2.startswith(jb.ANSWER_PROMPT))
        self.assertEqual([n for n in range(1, 10) if f"\n{n}. " in "\n" + v2], list(range(1, 10)))
        with self.assertRaises(ValueError):
            gen.answer_prompt(jb.ANSWER_PROMPT, "v9")
        self.assertEqual(jb.DEFAULTS["neighbor"], {"enabled": True, "max_added": 2})
        self.assertEqual(jb.DEFAULTS["prompt_version"], "v6")

    def test_prompt_v4_table_cell_rule(self):
        """v4 (EXP-008) = v3 + one rule: use only the cell whose row and column headers both match."""
        from pipelines.jb import generate as gen

        v3, v4 = (gen.answer_prompt(jb.ANSWER_PROMPT, v) for v in ("v3", "v4"))
        rule = gen.PROMPT_RULE_V4_TABLE_CELL
        self.assertIn("행 머리(예: '스캐너 유리에서', 'ADF에서', 모델 목록)와 열 머리를 모두 확인한 칸의 값만", rule)
        self.assertIn("바로 위아래 행의 값과 혼동하지 마세요", rule)
        last = max(int(n) for n in re.findall(r"^(\d+)\. ", v3, re.M))
        self.assertEqual(v4, v3 + f"\n{last + 1}. {rule}")          # v3 rules kept, new rule appended
        self.assertIn(gen.PROMPT_RULE3_V3, v4)
        for r in gen.PROMPT_RULES_V2:
            self.assertIn(r, v4)
        self.assertNotIn(rule, v3)
        cited3, cited4 = (gen.answer_prompt(jb.ANSWER_PROMPT, v, cite=True) for v in ("v3", "v4"))
        self.assertEqual(cited4, cited3 + f"\n{last + 1}. {rule}")
        # default: v6 since 11/26 (v4 not adopted)
        self.assertEqual(jb.DEFAULTS["prompt_version"], "v6")
        self.assertEqual(jb.PROMPT_VERSION, "v6")

    def test_prompt_v6_compact(self):
        """v6 (11/26 token budget): the v5 rules in one compact prompt; base not used; cite rule 5 swapped."""
        from pipelines.jb import generate as gen

        plain = gen.answer_prompt("unused base", "v6")
        cited = gen.answer_prompt("unused base", "v6", cite=True)
        self.assertEqual(plain, gen.ANSWER_PROMPT_V6)
        self.assertIn(gen.PROMPT_RULE5_CITE_V6, cited)
        self.assertNotIn("근거 번호나 쪽 번호는 답에 적지 않아도", cited)
        self.assertEqual([n for n in range(1, 10) if f"\n{n}. " in "\n" + cited], list(range(1, 10)))
        for words in ("[NO_ANSWER]", "이미 했다고 밝힌", "각주", "대체 방법", "'설명서에서 확인되지 않습니다'"):
            self.assertIn(words, cited)
        encoding = jb.token_encoding()
        if encoding:
            self.assertLess(len(encoding.encode(cited)), 750)          # 11/26: + merge, no-guess and OK-step rules

    def test_prompt_v5_already_done_rule(self):
        """v5 (D4-19) = v3 + one rule: a step the user says is already done is not given back as the fix."""
        from pipelines.jb import generate as gen

        v3, v5 = (gen.answer_prompt(jb.ANSWER_PROMPT, v) for v in ("v3", "v5"))
        rule = gen.PROMPT_RULE_V5_ALREADY_DONE
        self.assertIn("이미 했거나 확인했다고 밝힌", rule)
        self.assertIn("[NO_ANSWER]", rule)
        last = max(int(n) for n in re.findall(r"^(\d+)\. ", v3, re.M))
        self.assertEqual(v5, v3 + f"\n{last + 1}. {rule}")
        self.assertNotIn(gen.PROMPT_RULE_V4_TABLE_CELL, v5)
        cited3, cited5 = (gen.answer_prompt(jb.ANSWER_PROMPT, v, cite=True) for v in ("v3", "v5"))
        self.assertEqual(cited5, cited3 + f"\n{last + 1}. {rule}")

    def test_ask_llm_k(self):
        """per_ask (11/26): 2+ asks -> per_ask x asks parents (min k, max 8); one ask keeps k."""
        cfg = {"k": 3, "per_ask": 2}
        with patch.object(jb, "LLM_EVIDENCE_K", 3):                      # "max" caps per_ask; "하고," joins
            self.assertEqual(jb.ask_llm_k("A? B? C? D?", 1, {**cfg, "max": 6}), (6, 4))
            self.assertEqual(jb.ask_llm_k("어느 단자에 꽂아야 하고, 몇 번 벨에 응답하나요?", 1, cfg), (4, 2))
        with patch.object(jb, "LLM_EVIDENCE_K", 3):
            # D4-30: one question mark, background sentence -> k
            self.assertEqual(jb.ask_llm_k("문서 한 장 스캔이 궁금합니다. 첫 장 스캔 시간은 얼마인가요?", 1, cfg), (3, 1))
            # D4-05: two question marks
            self.assertEqual(jb.ask_llm_k("어디에 입력하나요? 또 최근 몇 개의 번호가 표시되나요?", 1, cfg), (4, 2))
            # D4-26: one question mark + "처리되며,"
            self.assertEqual(jb.ask_llm_k("팩스는 어떻게 처리되며, 최대 몇 개까지 저장할 수 있나요?", 1, cfg), (4, 2))
            # D4-01: "무엇이고,"
            self.assertEqual(jb.ask_llm_k("꺼야 하는 설정은 무엇이고, 어떤 값만 선택할 수 있나요?", 1, cfg), (4, 2))
            # two question models, one question mark
            self.assertEqual(jb.ask_llm_k("두 제품의 PIN은 몇 자리인가요?", 2, cfg), (4, 2))
            # many asks: capped at MAX_COMPOUND_LLM_K
            self.assertEqual(jb.ask_llm_k("A? B? C? D? E?", 1, cfg)[0], jb.MAX_COMPOUND_LLM_K)
            # off
            self.assertEqual(jb.ask_llm_k("A? B?", 1, {"k": 3, "per_ask": None}), (3, 2))
        with patch.object(jb, "LLM_EVIDENCE_K", 8):                      # never below k
            self.assertEqual(jb.ask_llm_k("A? B?", 1, cfg), (8, 2))

    def test_procedure_head(self):
        """11/26 D4-09: part 2+ of a page starting at step 2+ gets the previous part (same section)."""
        sec = ["네트워크", "WPS"]
        parents = {
            "D#p247#01": {"text": "WPS PIN 방법\nDCP-T730DW\n1. Wi-Fi을 누릅니다.", "section_path": sec,
                          "applicable_models": ["DCP-T730DW"]},
            "D#p247#02": {"text": "WPS PIN 방법\nDCP-T730DW\n4. LCD에 8자리 PIN이 표시됩니다.", "section_path": sec,
                          "applicable_models": ["DCP-T730DW"]},
            "D#p300#01": {"text": "다른 절\n본문", "section_path": ["다른"], "applicable_models": []},
            "D#p300#02": {"text": "다른 절\n4. 단계", "section_path": ["또 다른"], "applicable_models": []},
        }
        with patch.object(jb, "body_lines", side_effect=lambda p: p["text"].split("\n")[2:]):
            self.assertEqual(jb.procedure_head("D#p247#02", parents), ("D#p247#01", "procedure_head"))
            self.assertEqual(jb.procedure_head("D#p247#01", parents), (None, None))      # first part
            self.assertEqual(jb.procedure_head("D#p300#02", parents), (None, None))      # other section

    def test_restore_icons(self):
        """11/26: lost button shapes (icons.py table) come back by page and preceding text."""
        table = {"MAN-LASER-CVL2508": {"79": [{"prev": "2.[예]을누릅니다.3.", "icon": "홈 버튼"}]}}
        parent = {"document_id": "MAN-LASER-CVL2508", "pdf_page_start": 79, "pdf_page_end": 79}
        text = "1. [시험 인쇄]를 누릅니다.\n2. [예]을 누릅니다.\n3.\n를 누릅니다."
        with patch("pipelines.jb.icons.load", return_value=table):
            self.assertEqual(jb.restore_icons(text, parent),
                             "1. [시험 인쇄]를 누릅니다.\n2. [예]을 누릅니다.\n3.\n홈 버튼을 누릅니다.")
            self.assertEqual(jb.restore_icons(text, {**parent, "pdf_page_start": 80, "pdf_page_end": 80}), text)
            other = "2. [아니요]을 누릅니다.\n3.\n를 누릅니다."
            self.assertEqual(jb.restore_icons(other, parent), other)          # preceding text differs
        with patch("pipelines.jb.icons.load", return_value={}):
            self.assertEqual(jb.restore_icons(text, parent), text)

    def test_restore_power_icon(self):
        """11/26 D4-22: '1. 을 길게 눌러 제품을 끕니다.' -> '1. 전원 버튼을 길게 눌러 제품을 끕니다.'"""
        self.assertEqual(jb.restore_power_icon("1. 을 길게 눌러 제품을 끕니다. 열이 식도록"),
                         "1. 전원 버튼을 길게 눌러 제품을 끕니다. 열이 식도록")
        self.assertEqual(jb.restore_power_icon("• 를 길게 눌러 제품을 끕니다.\n6.\n을 눌러 제품을 켭니다."),
                         "• 전원 버튼을 길게 눌러 제품을 끕니다.\n6.\n전원 버튼을 눌러 제품을 켭니다.")
        for same in ("[설정]을 눌러 제품을 켭니다.", "을 눌러 준비 모드로 돌아갑니다.", "용지를 넣습니다."):
            self.assertEqual(jb.restore_power_icon(same), same)

    def test_shared_tails(self):
        """11/26 D4-07: the note after model-group steps is shared with the earlier group's parent."""
        sec = ["네트워크", "WLAN 보고서"]
        parents = {
            "L#p299#01": {"text": "WLAN 보고서 인쇄\n1. 메뉴를 누릅니다. 2. 시작을 누릅니다. 제품에서 WLAN 보고서를 인쇄합니다.",
                          "section_path": sec, "applicable_models": ["HL-L2464DW"]},
            "L#p299#02": {"text": "WLAN 보고서 인쇄\n1. [설정]을 누릅니다. 제품에서 WLAN 보고서를 인쇄합니다. "
                                  "WLAN 보고서가 인쇄되지 않으면 1분 정도 기다렸다가 다시 인쇄해 보십시오.",
                          "section_path": sec, "applicable_models": ["MFC-L2885DW"]},
            "L#p300#01": {"text": "다른 절 본문입니다. 끝 문장입니다.", "section_path": ["a"], "applicable_models": ["A"]},
            "L#p300#02": {"text": "다른 절 본문입니다. 끝 문장입니다. MFC-L2885DW 전용 안내입니다.",
                          "section_path": ["a"], "applicable_models": ["B"]},
        }
        tails = jb.shared_tails(parents)
        self.assertEqual(tails["L#p299#01"],
                         ("L#p299#02", "WLAN 보고서가 인쇄되지 않으면 1분 정도 기다렸다가 다시 인쇄해 보십시오."))
        self.assertNotIn("L#p300#01", tails)          # tail names a model code: group-specific
        self.assertNotIn("L#p299#02", tails)          # the last parent is the source

    def test_answer_effort_default(self):
        """11/26: the answer call runs with reasoning effort medium; other calls keep generate's default."""
        self.assertEqual(jb.DEFAULTS["answer_effort"], {"multi": "medium", "single": "low"})
        token = jb.ANSWER_ASKS.set(2)
        try:
            self.assertEqual(jb.answer_effort(), "medium")
            jb.ANSWER_ASKS.set(1)
            self.assertEqual(jb.answer_effort(), "low")
        finally:
            jb.ANSWER_ASKS.reset(token)

    def test_qsg_trouble(self):
        """11/26 D4-07: QSG failure questions; the QSG troubleshooting box is recognised by its text."""
        self.assertTrue(jb.qsg_trouble_question("빠른 설정 가이드는 설정 실패 시 무엇을 하라고 하나요?"))
        self.assertFalse(jb.qsg_trouble_question("빠른 설정 가이드의 전화선 연결 단자는?"))
        self.assertFalse(jb.qsg_trouble_question("무선 설정이 실패합니다. 메뉴 경로는?"))       # no QSG words
        self.assertFalse(jb.qsg_trouble_question("MFC-L2885DW에서 수동 무선 설정이 실패하면 어떤 조치를 하나요?"))  # EXP-007
        self.assertTrue(jb.is_qsg_trouble({"document_id": "QSG-LASER-CVL2480", "text": "연결이 안\n됩니까? 라우터"}))
        self.assertFalse(jb.is_qsg_trouble({"document_id": "MAN-LASER-CVL2508", "text": "연결이 안 됩니까?"}))

    def test_followup_query(self):
        """11/26 D4-06: a missing part + a bold key term absent from the question -> follow-up query."""
        q = "MFC-L2885DW로 팩스에 표지를 붙이려면 먼저 무엇이 설정되어 있어야 하나요? 메뉴 경로는?"
        a = "표지 기능이 작동하려면 먼저 **기지국 ID**를 설정해야 합니다. 기지국 ID 설정 경로는 확인되지 않습니다."
        query, terms = jb.followup_query(q, a)
        self.assertEqual(terms, ["기지국 ID"])
        self.assertIn("기지국 ID 설정 경로는 확인되지 않습니다.", query)
        self.assertEqual(jb.followup_query(q, "직접 교체하는 방법은 설명서에서 확인되지 않습니다."), (None, []))
        q2, t2 = jb.followup_query(q, "먼저 기지국 ID를 설정해야 합니다. 터치스크린 메뉴 경로는 설명서에서 확인되지 않습니다.")
        self.assertEqual(t2, ["(answer)"])                  # no bold term: the answer's other sentence is used
        self.assertIn("기지국 ID", q2)
        self.assertEqual(jb.followup_query(q, "먼저 **기지국 ID**를 설정합니다."), (None, []))   # nothing missing
        self.assertEqual(jb.followup_missing_count(a), 1)
        self.assertEqual(jb.DEFAULTS["followup"], {"add": 2})

    def test_router_routes_and_slots(self):
        """11/26 soft router: QSG / brochure words route; routed parents get slots, top-1 stays."""
        self.assertEqual(jb.DEFAULTS["router"], {"routes": ["qsg", "brochure"], "per_route": 1})
        self.assertEqual(jb.route_names("빠른 설정 가이드는 설정 실패 시 무엇을 하라고 하나요?"), ["qsg"])
        self.assertEqual(jb.route_names("브로슈어 기준 인쇄 속도는?"), ["brochure"])
        self.assertEqual(jb.route_names("복사 매수는 어떻게 지정하나요?"), [])
        self.assertEqual(jb.route_names("메뉴 경로는?", {"routes": ["menu"]}), ["menu"])
        chunks = [{"chunk_id": "MAN#p1#01", "document_id": "MAN", "parent_chunk_id": "MAN#p1#01"},
                  {"chunk_id": "QSG#s7-b1", "document_id": "QSG-LASER", "parent_chunk_id": "QSG#s7"}]
        self.assertEqual(jb.route_mask("qsg", chunks), [False, True])
        parents = {"MAN#p1#01": {"chunk_id": "MAN#p1#01", "document_id": "MAN", "pdf_page_start": 1},
                   "QSG#s7": {"chunk_id": "QSG#s7", "document_id": "QSG-LASER", "pdf_page_start": 2}}
        cands = [{"parent_chunk_id": "MAN#p1#01"}, {"parent_chunk_id": "X"}, {"parent_chunk_id": "Y"}]
        with patch("pipelines.jb.retrieve.parent_of", side_effect=lambda c, p: p[c["parent_chunk_id"]]):
            out, info = jb.route_slots(cands, {"qsg": [1]}, chunks, parents, 2)
        self.assertEqual([c["parent_chunk_id"] for c in out[:3]], ["MAN#p1#01", "X", "QSG#s7"])   # no QSG sent
        qsg_sent = [{"parent_chunk_id": "QSG#s8", "document_id": "QSG-LASER"}, {"parent_chunk_id": "M2", "document_id": "MAN"}]
        with patch("pipelines.jb.retrieve.parent_of", side_effect=lambda c, p: p[c["parent_chunk_id"]]):
            out2, _ = jb.route_slots(qsg_sent, {"qsg": [1]}, chunks, parents, 2)
        self.assertEqual([c["parent_chunk_id"] for c in out2[:3]], ["QSG#s8", "QSG#s7", "M2"])   # next to its document
        self.assertEqual((info["added"], info["extra"]), (["QSG#s7"], 1))
        self.assertEqual(jb.route_slots(cands, {}, chunks, parents, 2), (cands, {}))

    def router_run(self, question, router=None):
        """Answer `question` over MAN / QSG (trouble box) / BRO parents; the route BM25 returns the route's
        first chunk. Returns (record["router"], llm)."""
        class FakeBM25:
            def search(self, _text, mask, _k):
                return [(i, 1.0) for i, ok in enumerate(mask or ()) if ok][:1]
        parents = [parent("MAN#p10#01", 10, "용지 걸림"),
                   parent("QSG#s9", 2, "연결", "연결이 안 됩니까? 라우터를 재시작하십시오.", doc="QSG-INKJET-X"),
                   parent("BRO#p1", 1, "사양", "인쇄 속도 30ppm", doc="BRO-INKJET-X")]
        index = FakeIndex(parents)
        index.bm25 = FakeBM25()
        llm = FakeLLM("답변입니다.")
        overrides = {"router": None} if router is False else {}
        with patch.dict(jb.DEFAULTS, overrides):
            JbAnswerTest.run_answer(self, fake_result(index, [(0, 0.05)]), question=question, generation=True, llm=llm)
        return self.logged[-1]["router"], llm

    def test_router_log_no_route(self):
        log, _ = self.router_run("DCP-T730DW 용지 걸림은 어떻게 해결하나요?")
        self.assertEqual(log, {"enabled": True, "routes": [], "triggers": {}})

    def test_router_log_qsg(self):
        log, llm = self.router_run("DCP-T730DW 빠른 설정 가이드의 연결 단자는?")
        self.assertEqual(log, {"enabled": True, "routes": ["qsg"], "triggers": {"qsg": "빠른 설정 가이드"},
                               "qsg_trouble": {"question": False, "note_added": False},
                               "hits": {"qsg": [{"chunk_id": "QSG#s9", "parent": "QSG#s9", "by": "bm25", "rank": 1}]},
                               "covered": [], "added": ["QSG#s9"], "error": None})
        self.assertNotIn(jb.QSG_TROUBLE_NOTE, llm.calls[0][0][1]["content"])
        self.assertFalse(self.logged[-1]["generation"]["qsg_trouble_note"])

    def test_router_log_brochure(self):
        log, _ = self.router_run("DCP-T730DW 브로슈어 기준 인쇄 속도는?")
        self.assertEqual((log["routes"], log["triggers"]), (["brochure"], {"brochure": "브로슈어"}))
        self.assertEqual(log["hits"], {"brochure": [{"chunk_id": "BRO#p1", "parent": "BRO#p1", "by": "bm25", "rank": 1}]})
        self.assertEqual((log["covered"], log["added"], log["error"]), ([], ["BRO#p1"], None))
        self.assertEqual(log["qsg_trouble"], {"question": False, "note_added": False})
        self.assertNotIn("route", self.logged[-1])                          # only record["router"] since 11/27
        self.assertEqual(self.logged[-1]["assist"]["router"]["added"], ["BRO#p1"])

    def test_router_log_qsg_trouble(self):
        log, llm = self.router_run("DCP-T730DW 빠른 설정 가이드는 설정 실패 시 무엇을 하라고 하나요?")
        self.assertEqual(log["qsg_trouble"], {"question": True, "note_added": True})
        self.assertEqual(log["hits"]["qsg_trouble"], [{"chunk_id": "QSG#s9", "parent": "QSG#s9", "by": "text", "rank": 1}])
        self.assertIn(jb.QSG_TROUBLE_NOTE, llm.calls[0][0][1]["content"])
        self.assertTrue(self.logged[-1]["generation"]["qsg_trouble_note"])

    def test_router_log_off(self):
        log, _ = self.router_run("DCP-T730DW 빠른 설정 가이드의 연결 단자는?", router=False)
        self.assertEqual(log, {"enabled": False})
        self.assertNotIn("route", self.logged[-1])

    def test_assist_log_cited_intersection(self):
        """record["assist"]: cited = the final answer's cited parents that the stage added (citation order)."""
        stages = {"router": {"added": ["QSG#s7"], "covered": ["QSG#s8"]},
                  "ask_slots": {"segments": ["a?", "b?"], "synonyms": [], "added": ["P9", "P4"]},
                  "followup": {"mode": "terms", "model": None, "added": ["F1", "F2"], "kept": True}}
        generation = {"cited": {"parents": ["P4", "M1", "F2", "QSG#s8", "P9", "P4"]}}
        log = jb.assist_log(stages, generation, 3, 6)
        self.assertEqual(log["router"], {"added": ["QSG#s7"], "covered": ["QSG#s8"], "cited": []})  # covered != added
        self.assertEqual(log["ask_slots"]["cited"], ["P4", "P9"])
        self.assertEqual(log["followup"]["cited"], ["F2"])
        self.assertEqual((log["k_ranked"], log["k_sent"]), (3, 6))
        self.assertEqual(jb.assist_log({"router": {"added": ["X"], "covered": []}}, None, 3, 3)["router"]["cited"], [])
        self.assertEqual(jb.followup_mode({"terms": ["기지국 ID"], "added": []}), "terms")
        self.assertEqual(jb.followup_mode({"terms": ["(answer)"], "added": []}), "answer")
        self.assertEqual(jb.followup_mode({"terms": ["(answer)"], "model": "DCP-T730DW", "added": []}), "model")

    def test_assist_log_leaves_out_stages_not_run(self):
        """No route, one ask, nothing missing in the answer: only k_ranked / k_sent."""
        self.router_run("DCP-T730DW 용지 걸림은 어떻게 해결하나요?")
        record = self.logged[-1]
        self.assertEqual(record["assist"], {"k_ranked": record["llm_k"]["k"],
                                            "k_sent": record["generation"]["evidence"]})
        self.assertEqual(record["followup"], {"terms": [], "skipped": "no_term"})      # old log kept

    def test_assist_log_router(self):
        self.router_run("DCP-T730DW 브로슈어 기준 인쇄 속도는?")
        assist = self.logged[-1]["assist"]
        self.assertEqual(assist["router"], {"added": ["BRO#p1"], "covered": [], "cited": []})   # no 근거 line
        self.assertNotIn("ask_slots", assist)
        self.assertEqual(assist["k_sent"], self.logged[-1]["generation"]["evidence"])    # blocks actually sent

    def test_assist_log_followup_second_answer_citations(self):
        """When the follow-up's second answer is kept, its citations (not the first answer's) are used."""
        class SeqLLM(FakeLLM):
            def __init__(self, texts):
                super().__init__()
                self.texts = list(texts)

            def __call__(self, messages, **options):
                self.text = self.texts[len(self.calls)]
                return super().__call__(messages, **options)

        class AllBM25:
            def search(self, _text, _mask, k):
                return [(i, 1.0) for i in range(3)][:k]
        parents = [parent("MAN#p10#01", 10, "용지 걸림"), parent("MAN#p20#01", 20, "기지국 ID"),
                   parent("MAN#p30#01", 30, "기타")]
        index = FakeIndex(parents)
        index.bm25 = AllBM25()
        llm = SeqLLM(["먼저 **기지국 ID**를 설정합니다. 설정 경로는 설명서에서 확인되지 않습니다.\n근거: [1]",
                      "먼저 기지국 ID를 설정합니다. 메뉴 > 팩스 > 기지국 ID 순서로 설정합니다.\n근거: [1][2]"])
        with patch.dict(jb.DEFAULTS, {"router": None}):
            JbAnswerTest.run_answer(self, fake_result(index, [(0, 0.05)]),
                                    question="DCP-T730DW 팩스 표지는 어떻게 설정하나요?", generation=True, llm=llm)
        record = self.logged[-1]
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(record["generation"]["cited"]["parents"], ["MAN#p10#01"])          # first answer
        self.assertEqual(record["followup"]["added"], ["MAN#p20#01", "MAN#p30#01"])
        self.assertTrue(record["followup"]["kept"])
        self.assertEqual(record["assist"]["followup"],
                         {"mode": "terms", "model": None, "added": ["MAN#p20#01", "MAN#p30#01"], "kept": True,
                          "cited": ["MAN#p20#01"]})
        self.assertNotIn("router", record["assist"])

    def test_route_triggers(self):
        self.assertEqual(jb.route_triggers("빠른 설정 가이드는 설정 실패 시 무엇을 하라고 하나요?"), {"qsg": "빠른 설정 가이드"})
        self.assertEqual(jb.route_triggers("복사 매수는 어떻게 지정하나요?"), {})
        self.assertEqual(jb.route_triggers("메뉴 경로는?", {"routes": ["menu"]}), {"menu": "메뉴 경로"})
        self.assertEqual(jb.route_indices({"qsg": [(4, "bm25", 1), (7, "vector", 2)]}), {"qsg": [4, 7]})

    def test_ask_query_synonyms(self):
        self.assertEqual(jb.ask_query("자동 응답기 쪽의 응답 벨 횟수는?"), "자동 응답기 쪽의 응답 벨 횟수는? 외부 TAD 벨울림")
        self.assertEqual(jb.ask_query("복사 매수는?"), "복사 매수는?")
        self.assertEqual(jb.FOLLOWUP_CLEAN.sub(" ", "**DCP-T730DW 용지함:** 인쇄면 방향은 설명서에서 확인되지 않습니다.").split(),
                         ["DCP-T730DW", "용지함", "인쇄면", "방향은", "."])

    def test_ask_segments(self):
        """11/26 D4-05: ask segments split after '?', only pieces with a question word."""
        self.assertEqual(jb.ask_segments("전화선을 연결하고, 응답기도 답니다. 단자는 어디인가요? 벨은 몇 번인가요?"),
                         ["전화선을 연결하고, 응답기도 답니다. 단자는 어디인가요?", "벨은 몇 번인가요?"])
        q = "PC-FAX로 팩스를 보냅니다. 이 번호는 어디에 입력하나요? 또 다시 걸기를 누르면 최근 몇 개의 번호가 표시되나요?"
        self.assertEqual(jb.ask_segments(q), ["PC-FAX로 팩스를 보냅니다. 이 번호는 어디에 입력하나요?",
                                              "또 다시 걸기를 누르면 최근 몇 개의 번호가 표시되나요?"])
        self.assertEqual(jb.ask_segments("복사 매수는 어떻게 지정하나요?"), [])

    def test_ask_slots_keeps_top1_and_adds_ask_tops(self):
        class FakeBM25:
            def search(self, text, _mask, _k):
                return [(2, 1.0)] if "다시 걸기" in text else [(1, 1.0)]
        class FakeIndex:
            chunks = [{"chunk_id": "c0", "parent_chunk_id": "P0"}, {"chunk_id": "c1", "parent_chunk_id": "P1"},
                      {"chunk_id": "c9", "parent_chunk_id": "P9"}]
            bm25 = FakeBM25()
        cands = [{"parent_chunk_id": p} for p in ("P0", "P1", "P2", "P3", "P4", "P9")]
        q = "번호는 어디에 입력하나요? 또 다시 걸기를 누르면 몇 개가 표시되나요?"
        with patch("pipelines.jb.retrieve.model_mask", return_value=None):
            out, info = jb.ask_slots(q, cands, FakeIndex(), ["MFC-T930DW"], 3)
        # first k unchanged; the 2nd ask's parent (P9, not sent yet) is appended right after them
        self.assertEqual([c["parent_chunk_id"] for c in out[:4]], ["P0", "P1", "P2", "P9"])
        self.assertEqual(info["extra"], 1)
        self.assertEqual(info["segment_texts"], ["번호는 어디에 입력하나요?", "또 다시 걸기를 누르면 몇 개가 표시되나요?"])
        self.assertEqual(info["synonyms"], [])
        with patch("pipelines.jb.retrieve.model_mask", return_value=None):
            _, syn = jb.ask_slots("자동 응답기는 어디에 연결하나요? 벨 횟수는 몇 번인가요?", cands, FakeIndex(), [], 3)
        self.assertEqual(syn["synonyms"], ["외부 TAD", "벨울림"])
        same, none = jb.ask_slots("복사 매수는?", cands, FakeIndex(), [], 3)
        self.assertEqual((same, none), (cands, {}))

    def test_balance_by_model(self):
        """11/26 D4-09: 2+ question models -> each model's best per_model parents inside the first k."""
        parents = {"L1": {"applicable_models": ["HL-L2464DW"]}, "L2": {"applicable_models": ["HL-L2464DW"]},
                   "L3": {"applicable_models": ["HL-L2464DW"]}, "I1": {"applicable_models": ["DCP-T730DW"]},
                   "I2": {"applicable_models": ["DCP-T730DW"]}, "X": {"applicable_models": []}}
        cands = [{"parent_chunk_id": p} for p in ("L1", "L2", "L3", "X", "I1", "I2")]
        out, info = jb.balance_by_model(cands, parents, {"HL-L2464DW", "DCP-T730DW"}, 4, 2)
        self.assertEqual([c["parent_chunk_id"] for c in out[:4]], ["L1", "L2", "I1", "I2"])   # rank order kept
        self.assertEqual(info["per_model"], {"DCP-T730DW": 2, "HL-L2464DW": 2})
        self.assertEqual(len(out), 6)
        same, none = jb.balance_by_model(cands, parents, {"HL-L2464DW"}, 4, 2)                # one model: as is
        self.assertEqual(same, cands)
        self.assertEqual(none, {})
        out2, _ = jb.balance_by_model(cands, parents, {"HL-L2464DW", "DCP-T730DW"}, 4, None if False else 0)
        self.assertEqual(out2, cands)                                                          # off

    def test_quiet_mode_off_questions_go_to_llm(self):
        """11/26 D4-19: a question saying quiet mode is already off is not a turn-on question."""
        for q in ("DCP-T830DW로 사진을 테두리 없이 인쇄하니 느립니다. 저소음 모드는 이미 꺼 둔 상태입니다. 무엇을 바꿔야 하나요?",
                  "MFC-L2805DW의 정숙 모드를 해제하려면 어떻게 하나요?"):
            self.assertTrue(jb.QUIET_MODE.search(q) and jb.QUIET_MODE_OFF.search(q), q)
        for q in ("DCP-T530DW에서 인쇄 소음을 줄이려면 어디에서 설정하나요? 켜면 인쇄 속도는 어떻게 되나요?",
                  "MFC-L2805DW의 저소음 모드는 어떻게 켜나요?",
                  "MFC-L2805DW에서 저소음 모드로 인쇄할 때 소비 전력은 얼마입니까?"):
            self.assertIsNone(jb.QUIET_MODE_OFF.search(q), q)

    def test_evidence_clip(self):
        """evidence_clip (11/26): whole within the limit; else head + window around the matched small chunk."""
        encoding = jb.token_encoding()
        if encoding is None:
            self.skipTest("tiktoken unavailable")
        cfg = {"tokens": 100, "head": 20, "before": 10}
        short = "짧은 본문입니다."
        self.assertEqual(jb.clip_evidence(short, None, cfg), (short, False))
        filler = " ".join(f"줄{i} 내용" for i in range(300))
        target = "원격 코드는 세 자리 숫자로 바꿀 수 있습니다."
        text = filler + " " + target + " " + filler
        out, cut = jb.clip_evidence(text, target, cfg)
        self.assertTrue(cut)
        self.assertIn(target, out)
        self.assertIn(" … ", out)
        self.assertTrue(out.startswith(encoding.decode(encoding.encode(text)[:20])))
        self.assertLessEqual(len(encoding.encode(out)), 100 + 5)
        out2, cut2 = jb.clip_evidence(text, "본문에 없는 문장입니다 아무것도", cfg)   # anchor missing -> start
        self.assertTrue(cut2)
        self.assertEqual(out2, encoding.decode(encoding.encode(text)[:100]))
        self.assertEqual(jb.clip_evidence(text, target, None if False else {})[0], text)   # {} -> off

    def test_stage4_step7_defaults(self):
        """Adopted configuration (artifacts/stage4_summary.md): s7_rerank; only official models; cache off."""
        d = jb.DEFAULTS
        self.assertEqual(d["prompt_version"], "v6")                         # 11/26: compact v5 rules
        self.assertIs(d["abstain"]["text_rule"], True)
        self.assertEqual(d["abstain"]["threshold"], 0.0261)
        self.assertEqual(d["llm_evidence"], {"k": 4, "per_ask": 2, "max": 6, "per_model": 2, "ask_slots": True})
        self.assertIsNone(d["evidence_clip"])                                # off since 11/26 (D4-07/20/21)
        self.assertEqual(d["evidence_order"], "cited_first")
        self.assertIsNone(d["rewrite"])                                     # off since 11/26 (token budget)
        self.assertIsNone(d["compound"])                                    # compound Step 6: not adopted
        self.assertIsNone(d["rerank"])                                      # off again 11/26 late
        self.assertEqual(d["cache"], {"answer": False, "query_embedding": False})
        self.assertIs(jb.RERANK, d["rerank"])
        jb.check_defaults()


# parse.DOCUMENTS targets / out_of_scope before the model catalog (Step Q1); order matters.
OLD_DOCUMENT_MODELS = {
    "MAN-INKJET-CVT830": (
        ("DCP-T530DW", "DCP-T730DW", "DCP-T830DW", "DCP-T835DW", "MFC-T930DW"),
        ("DCP-T535DW", "DCP-T536DW", "DCP-T735DW", "MFC-T935DW"),
    ),
    "MAN-LASER-CVL2508": (
        ("HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2885DW"),
        ("HL-L2480DW", "DCP-L2680DW", "MFC-L2800DW", "MFC-L2820DW", "MFC-L2880DW", "MFC-L2880DWXL",
         "MFC-L2920DW"),
    ),
}


class ModelCatalogTest(unittest.TestCase):
    def test_targets_and_out_of_scope_match_old_documents(self):
        from pipelines.jb import models, parse, retrieve

        for doc_id, (old_targets, old_out) in OLD_DOCUMENT_MODELS.items():
            self.assertEqual(models.targets(doc_id), old_targets)
            self.assertEqual(models.out_of_scope(doc_id), old_out)
            self.assertEqual(parse.DOCUMENTS[doc_id]["targets"], old_targets)
            self.assertEqual(parse.DOCUMENTS[doc_id]["out_of_scope"], old_out)
        self.assertEqual(list(parse.DOCUMENTS), list(OLD_DOCUMENT_MODELS))
        self.assertEqual(retrieve.TARGET_MODELS, frozenset(m for t, _ in OLD_DOCUMENT_MODELS.values() for m in t))

    def test_catalog_contents(self):
        from pipelines.jb import models

        catalog = models.load_catalog()
        self.assertEqual(len(catalog), 29)   # 26 + brochure-only DCP-T236 / DCP-T436W / HL-L2400D (brochure Step 3)
        for code, attrs in catalog.items():
            self.assertEqual(attrs["fax"], code.startswith("MFC-"), code)
            self.assertEqual(attrs["family"], "inkjet" if "-T" in code else "laser", code)
            if attrs["manual"] is not None:  # Step Q3: every manual model has all three values
                for key in ("display", "wired_lan", "wireless"):
                    self.assertIsNotNone(attrs[key], (code, key))
                    self.assertEqual(attrs["source"][key]["document_id"], attrs["manual"])
        qsg_only = ("DCP-L2600D", "DCP-L2625DW", "MFC-L2806DW", "MFC-L2861DW", "MFC-L2886DW")
        for code in qsg_only:
            self.assertFalse(catalog[code]["in_scope"])
            self.assertIsNone(catalog[code]["manual"])
            self.assertTrue(catalog[code]["note"].startswith("QSG에만 표기"))
            for key in ("display", "wired_lan", "wireless"):
                self.assertIsNone(catalog[code][key], code)
        # spot checks against the spec pages (laser p622/p627, inkjet p456/p462)
        self.assertEqual(catalog["MFC-L2885DW"]["display"], "touch")
        self.assertEqual(catalog["HL-L2464DW"]["display"], "lcd")
        self.assertFalse(catalog["HL-L2464DW"]["wired_lan"])
        self.assertFalse(catalog["DCP-T730DW"]["wired_lan"])
        self.assertTrue(catalog["DCP-T830DW"]["wired_lan"])
        self.assertEqual(catalog["MFC-T930DW"]["display"], "lcd")
        with self.assertRaises(NotImplementedError):
            models.hint_signals("잉크")

    def test_check_catalog_rejects_bad_entries(self):
        from pipelines.jb import models

        good = {"family": "laser", "in_scope": True, "manual": "M", "fax": True, "display": None,
                "wired_lan": None, "wireless": None}
        models.check_catalog({"MFC-L2885DW": good})
        ref = {"document_id": "M", "pdf_page": 622}
        sourced = {**good, "display": "none", "wired_lan": False, "wireless": True,
                   "source": {"display": ref, "wired_lan": ref, "wireless": ref}}
        models.check_catalog({"MFC-L2885DW": sourced})
        for bad in ({**good, "family": "toner"}, {**good, "display": "big"}, {**good, "extra": 1},
                    {k: v for k, v in good.items() if k != "fax"}, {**good, "manual": None},
                    {**good, "fax": False}, {**good, "wired_lan": "yes"}, {**good, "note": 1},
                    {**good, "display": "touch"},  # value without a source page
                    {**good, "source": {"display": ref}},  # source for a null value
                    {**sourced, "source": {**sourced["source"], "fax": ref}},
                    {**sourced, "source": {**sourced["source"], "display": {"document_id": "X", "pdf_page": 1}}},
                    {**sourced, "source": {**sourced["source"], "display": {"document_id": "M", "pdf_page": 0}}},
                    {**sourced, "source": {**sourced["source"], "display": {"document_id": "M"}}}):
            with self.assertRaises(models.CatalogError):
                models.check_catalog({"MFC-L2885DW": bad})
        with self.assertRaises(models.CatalogError):
            models.check_catalog({"DCP-L2605DW": good})  # fax true on a DCP model
        with self.assertRaises(models.CatalogError):
            models._no_duplicates([("A", 1), ("A", 2)])


LASER_MODELS = OLD_DOCUMENT_MODELS["MAN-LASER-CVL2508"][0] + OLD_DOCUMENT_MODELS["MAN-LASER-CVL2508"][1]


class ModelsForConditionTest(unittest.TestCase):
    def test_laser_class_wordings(self):
        from pipelines.jb import models

        expected = {
            "터치스크린 모델의 경우:": ("MFC-L2885DW", "HL-L2480DW", "DCP-L2680DW", "MFC-L2820DW",
                                 "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"),
            "LCD 모델의 경우:": ("HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2800DW"),
            "• LCD DCP 모델의 경우:": ("DCP-L2605DW", "DCP-L2640DW"),
            "전화선 연결 (MFC 모델의 경우)": ("MFC-L2805DW", "MFC-L2885DW", "MFC-L2800DW", "MFC-L2820DW",
                                      "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"),
            "수동 무선 설정 (무선 모델)": LASER_MODELS,
            "네트워크 케이블 (유선 네트워크 모델만 해당)": tuple(m for m in LASER_MODELS if m != "HL-L2464DW"),
        }
        for text, models_ in expected.items():
            self.assertEqual(models.models_for_condition(text, LASER_MODELS), models_, text)
        # out-of-scope models are kept, order follows doc_models
        self.assertEqual(models.models_for_condition("터치스크린 모델", ("HL-L2480DW", "MFC-L2885DW")),
                         ("HL-L2480DW", "MFC-L2885DW"))
        self.assertEqual(models.models_for_condition("MFC 모델의 경우", ()), ())

    def test_errors(self):
        from pipelines.jb import models

        for text in ("컬러 모델의 경우", "", None, "터치스크린 모델 및 LCD 모델", "비무선 모델"):
            with self.assertRaises(models.ConditionError, msg=text):
                models.models_for_condition(text, LASER_MODELS)
        with self.assertRaises(models.ConditionError):
            models.models_for_condition("MFC 모델", ("MFC-X1",))
        # QSG-only models have null display/network values -> cannot decide
        for text in ("터치스크린 모델", "LCD DCP 모델", "무선 모델", "유선 네트워크 모델"):
            with self.assertRaises(models.ConditionError, msg=text):
                models.models_for_condition(text, ("DCP-L2605DW", "DCP-L2625DW"))
        # fax is known for every model, so the MFC wording still works for them
        self.assertEqual(models.models_for_condition("MFC 모델", ("DCP-L2625DW", "MFC-L2806DW")),
                         ("MFC-L2806DW",))


class CatalogBoostTest(unittest.TestCase):
    """retrieve.attribute_sources / catalog_boost (Q7 follow-up experiment, off by default)."""

    def test_attribute_sources(self):
        from pipelines.jb import retrieve

        def sources(question):
            return retrieve.attribute_sources(question, retrieve.question_models(question)[0])

        self.assertEqual(sources("HL-L2464DW와 MFC-L2805DW 중 유선 LAN(이더넷)을 지원하는 모델은 무엇입니까?"),
                         {("MAN-LASER-CVL2508", 627)})
        self.assertEqual(sources("MFC-L2885DW는 터치스크린 디스플레이를 지원하나요?"), {("MAN-LASER-CVL2508", 622)})
        # procedure questions (attribute word, no support cue) and questions without a model: nothing
        self.assertEqual(sources("MFC-T930DW 무선 LAN 수동 설정 방법"), set())
        self.assertEqual(sources("유선 LAN을 지원하는 모델은?"), set())

    def test_catalog_boost(self):
        from pipelines.jb import retrieve

        chunks = [
            {"document_id": "D", "pdf_page_start": 1, "pdf_page_end": 1},
            {"document_id": "D", "pdf_page_start": 9, "pdf_page_end": 10},
            {"document_id": "D", "pdf_page_start": 10, "pdf_page_end": None},
        ]
        ranked = [(0, 0.03), (1, 0.02)]
        self.assertIs(retrieve.catalog_boost(ranked, chunks, set()), ranked)
        boosted = retrieve.catalog_boost(ranked, chunks, {("D", 10)}, k_rrf=60)
        # page range 9-10 holds page 10 (0.02 + 1/61 -> first); chunk 2 enters with 1/61 alone (below 0.03)
        self.assertEqual([i for i, _ in boosted], [1, 0, 2])
        self.assertAlmostEqual(dict(boosted)[1], 0.02 + 1 / 61)
        masked = retrieve.catalog_boost(ranked, chunks, {("D", 10)}, mask=[True, True, False])
        self.assertEqual([i for i, _ in masked], [1, 0])
        self.assertEqual(ranked, [(0, 0.03), (1, 0.02)])  # input not changed
        rescaled = retrieve.catalog_boost([(0, 0.9), (1, 0.2)], chunks, {("D", 10)}, bonus=1.0)  # re-ranker scale
        self.assertEqual([i for i, _ in rescaled], [1, 2, 0])  # chunk 1: 0.2 + 1.0, chunk 2 enters with 1.0


class PostRankingTest(unittest.TestCase):
    """retrieve.expand_query / demote_error_sections / section_fusion (experiments, off by default)."""

    def test_expand_query(self):
        from pipelines.jb import retrieve

        self.assertEqual(retrieve.expand_query("용지함에 용지를 넣는 방법"), "용지함에 용지를 넣는 방법 적재 급지")
        self.assertEqual(retrieve.expand_query("토너 교체"), "토너 교체")

    def test_demote_error_sections(self):
        from pipelines.jb import retrieve

        chunks = [{"section_path": ["문제 해결", "오류 및 유지보수 메시지"]}, {"section_path": ["용지 적재"]}]
        ranked = [(0, 0.03), (1, 0.02)]
        self.assertEqual(retrieve.demote_error_sections(ranked, chunks, "용지 넣는 방법"), [(1, 0.02), (0, 0.015)])
        self.assertEqual(retrieve.demote_error_sections(ranked, chunks, "용지 걸림 오류"), ranked)

    def test_section_fusion(self):
        from pipelines.jb import retrieve

        chunks = [{"chunk_id": "a1", "parent_chunk_id": "A"}, {"chunk_id": "b1", "parent_chunk_id": "B"},
                  {"chunk_id": "b2", "parent_chunk_id": "B"}]
        parents = {"A": {"chunk_id": "A"}, "B": {"chunk_id": "B"}}
        fused = retrieve.section_fusion([(0, 0.03), (1, 0.025), (2, 0.024)], chunks, parents, alpha=0.5, siblings=2)
        self.assertEqual([i for i, _ in fused], [1, 2, 0])  # b1 0.025 + 0.5 x 0.024, b2 0.024 + 0.5 x 0.025
        self.assertAlmostEqual(dict(fused)[1], 0.037)
        self.assertAlmostEqual(dict(fused)[0], 0.03)  # no sibling


class QuestionModelsTest(unittest.TestCase):
    def resolve(self, question):
        from pipelines.jb import retrieve

        targets, others = retrieve.question_models(question)
        result = {"targets": targets, "others": others, "unknown": retrieve.question_unknown_models(question),
                  "ranked": [(0, 1.0)],
                  "signal": {jb.ABSTAIN_SIGNAL: 1.0}}
        return targets, others, jb.abstain_reason(result)

    def test_questions(self):
        cases = [
            ("DCP-T830DW 잉크 채우기", {"DCP-T830DW"}, set(), None),
            ("DCP T830DW 잉크", {"DCP-T830DW"}, set(), None),
            ("DCPT830DW 잉크", {"DCP-T830DW"}, set(), None),
            ("dcp-t830dw 잉크", {"DCP-T830DW"}, set(), None),
            ("T830DW 잉크", {"DCP-T830DW"}, set(), None),
            ("T830 잉크", {"DCP-T830DW"}, set(), None),
            ("L2885DW 무선", {"MFC-L2885DW"}, set(), None),
            ("MFC-L2885 무선 설정", {"MFC-L2885DW"}, set(), None),
            ("HL-L2480DW 토너 설치", set(), {"HL-L2480DW"}, "out_of_scope"),
            ("DCP-L2600D 토너", set(), {"DCP-L2600D"}, "out_of_scope"),
            ("MFC-L2880DWXL 토너", set(), {"MFC-L2880DWXL"}, "out_of_scope"),
            ("MFC-L2880 토너", set(), {"MFC-L2880DW"}, "out_of_scope"),
            ("MFC-J1010DW 잉크", set(), set(), "unknown_model"),
            ("MFC-L2750DW 드럼 카운터 리셋", set(), set(), "unknown_model"),
            ("DCP-L2885DW 무선", set(), set(), "unknown_model"),  # wrong prefix: unknown, not MFC-L2885DW
            ("MFC-J1010DW와 DCP-T830DW 비교", {"DCP-T830DW"}, set(), None),  # in-scope model wins
            ("MFC-J1010DW와 HL-L2480DW", set(), {"HL-L2480DW"}, "out_of_scope"),
            ("A4 용지 2000장 인쇄", set(), set(), None),  # prefix-less tokens are not model codes
            ("DCP-T830DW와 MFC-T930DW 차이", {"DCP-T830DW", "MFC-T930DW"}, set(), None),
            ("DCP-T830DW/T835DW 잉크", {"DCP-T830DW", "DCP-T835DW"}, set(), None),
            ("DCP-T830DW와 DCP-T835DW와 DCP-T735DW", {"DCP-T830DW", "DCP-T835DW"}, {"DCP-T735DW"}, None),
            ("용지 걸림 해결 방법", set(), set(), None),
        ]
        for question, targets, others, reason in cases:
            with self.subTest(question=question):
                self.assertEqual(self.resolve(question), (targets, others, reason))

    def test_unknown_codes_turn_the_filter_off(self):
        from pipelines.jb import models, retrieve

        self.assertEqual(models.resolve_codes("MFC-J1010DW 잉크"), (set(), set(), {"MFC-J1010DW"}))
        targets, _ = retrieve.question_models("MFC-J1010DW 잉크")
        self.assertIsNone(retrieve.model_mask([{"applicable_models": ["DCP-T830DW"]}], targets))
        self.assertEqual(retrieve.question_unknown_models("MFC-J1010DW 잉크"), {"MFC-J1010DW"})

    def test_ambiguous_variant_is_unknown(self):
        from pipelines.jb import models

        with patch.object(models, "_variant_maps",
                          return_value=({"DCPT830": {"DCP-T830DW", "DCP-T830D"}}, {})):
            self.assertIsNone(models.resolve_code("DCP", "T830"))
        self.assertEqual(models.resolve_codes("DCP T830 잉크")[0], {"DCP-T830DW"})


class QsgTest(unittest.TestCase):
    """Step Q5 adapter. Steps are kept whole (400 tokens is a warning); the real-PDF tests lift the
    hard stop qsg.MAX_TOKENS so that they do not depend on it."""

    def test_over_max_tokens_stops_the_build(self):
        from pipelines.jb import qsg

        with patch.object(qsg, "MAX_TOKENS", 100), self.assertRaisesRegex(qsg.QSGError, "tokens > 100"):
            qsg.build(qsg.load_spec())

    LETTERS = {c: str(i) for i, c in enumerate("abcdefghijklm", start=1)}

    @staticmethod
    def doc(steps, ignore=()):
        return {"document_id": "test_qsg", "ignore": list(ignore), "steps": steps}

    @staticmethod
    def block(page, bbox, text, bno=0):
        return {"page": page, "bno": bno, "bbox": bbox, "text": text}

    def test_block_straddling_two_regions_raises(self):
        from pipelines.jb import qsg

        doc = self.doc([
            {"step": "1", "title": "a", "regions": [{"page": 1, "bbox": [0, 0, 100, 100]}], "branches": []},
            {"step": "2", "title": "b", "regions": [{"page": 1, "bbox": [0, 100, 100, 200]}], "branches": []},
        ])
        with self.assertRaisesRegex(qsg.QSGError, "straddles"):
            qsg.assign(doc, [self.block(1, (10, 90, 50, 110), "걸친 블록")])

    def test_block_in_no_region_or_two_steps_raises(self):
        from pipelines.jb import qsg

        doc = self.doc([
            {"step": "1", "title": "a", "regions": [{"page": 1, "bbox": [0, 0, 100, 100]}], "branches": []},
            {"step": "2", "title": "b", "regions": [{"page": 1, "bbox": [0, 0, 100, 100]}], "branches": []},
        ], ignore=[{"id": "pn", "pattern": "[0-9]"}])
        with self.assertRaisesRegex(qsg.QSGError, "no region"):
            qsg.assign(doc, [self.block(2, (10, 10, 20, 20), "다른 쪽")])
        with self.assertRaisesRegex(qsg.QSGError, "several steps"):
            qsg.assign(doc, [self.block(1, (10, 10, 20, 20), "겹친 영역")])
        self.assertEqual(qsg.assign(doc, [self.block(2, (10, 10, 20, 20), "7")]), {"1": [], "2": []})

    def test_block_straddling_two_branches_raises(self):
        from pipelines.jb import qsg

        doc = self.doc([{"step": "1", "title": "a", "regions": [{"page": 1, "bbox": [0, 0, 100, 200]}],
                         "branches": [{"branch": "A", "regions": [{"page": 1, "bbox": [0, 0, 100, 100]}]},
                                      {"branch": "B", "regions": [{"page": 1, "bbox": [0, 100, 100, 200]}]}]}])
        with self.assertRaisesRegex(qsg.QSGError, "branches"):
            qsg.assign(doc, [self.block(1, (10, 90, 50, 110), "걸친 블록")])

    def test_inkjet_letters_to_circled_numbers(self):
        from pipelines.jb import qsg

        for letter, number in self.LETTERS.items():
            text, refs = qsg.convert_letters(f"{letter} 제목", self.LETTERS, step_head=letter)
            self.assertEqual(text, chr(0x2460 + int(number) - 1) + " 제목")
            self.assertEqual(refs, 0)
        self.assertEqual(qsg.convert_letters("f 단계로 이동합니다.", self.LETTERS), ("⑥단계로 이동합니다.", 1))
        self.assertEqual(qsg.convert_letters("l 단계로 이동하여", self.LETTERS), ("⑫단계로 이동하여", 1))
        # a letter that is not a step head (or not before 단계로) stays
        self.assertEqual(qsg.convert_letters("a 제품", self.LETTERS)[0], "a 제품")
        self.assertEqual(qsg.convert_letters("Wi-Fi 단계", self.LETTERS)[0], "Wi-Fi 단계")

    def test_supplement_inserts_only_the_icon_and_keeps_original_spaces(self):
        from pipelines.jb import qsg

        text = "[Set up?]가 표시되면 을 누르 십시오. 2. 또는 을 눌러 [Set up]을 선택"
        once = qsg.apply_supplement(text, "[Set up?]가 표시되면 을 누르십시오.", "[▼]을 누르십시오")
        self.assertEqual(once, "[Set up?]가 표시되면 [▼]을 누르 십시오. 2. 또는 을 눌러 [Set up]을 선택")
        twice = qsg.apply_supplement(once, "2. 또는 을 눌러 [Set up]을", "[▲] 또는 [▼]을 눌러")
        self.assertIn("2. [▲] 또는 [▼]을 눌러 [Set up]", twice)
        self.assertEqual(qsg.apply_supplement("> [Wi-Fi 찾기]를", "> [Wi-Fi 찾기]를", "[Wi-Fi] > [Wi-Fi 찾기]"),
                         "[Wi-Fi] > [Wi-Fi 찾기]를")
        self.assertIsNone(qsg.apply_supplement("다른 문장", "없는 문장", "[▲]"))

    def test_real_build_letters_and_scope(self):
        from pipelines.jb import models, qsg

        with patch.object(qsg, "MAX_TOKENS", 10 ** 6):
            children, parents, _ = qsg.build(qsg.load_spec())
        inkjet = [c for c in parents if c["document_id"] == "QSG-INKJET-CVT830"]
        texts = "\n".join(c["text"] for c in inkjet)
        self.assertIn("⑥단계로", texts)
        self.assertIn("⑫단계로", texts)
        self.assertNotRegex(texts, r"(?<![0-9A-Za-z])[a-m] ?단계로")
        heads = {c["step"]: c["text"].split("\n")[2] for c in inkjet}
        self.assertTrue(heads["1"].startswith("① "))
        in_scope = {code for code, attrs in models.load_catalog().items() if attrs["in_scope"]}
        for record in children + parents:
            self.assertTrue(record["applicable_models"], record["chunk_id"])
            self.assertLessEqual(set(record["applicable_models"]), in_scope, record["chunk_id"])
        # every child points at an existing parent
        parent_ids = {p["chunk_id"] for p in parents}
        self.assertTrue(all(c["parent_chunk_id"] in parent_ids for c in children))

    def test_build_twice_is_byte_identical_and_merge_keeps_manual_bytes(self):
        import hashlib
        import tempfile
        from pathlib import Path

        from pipelines.jb import qsg

        with tempfile.TemporaryDirectory() as tmp, patch.object(qsg, "MAX_TOKENS", 10 ** 6):
            tmp = Path(tmp)
            manual = tmp / "manual.jsonl"
            manual.write_bytes('{"chunk_id": "MAN#p1#01", "text": "본문"}\n'.encode("utf-8"))
            outs = []
            for run in ("r1", "r2"):
                qsg.main(["--supplement", "on", "--merge", "--out-dir", str(tmp / run),
                          "--manual-children", str(manual), "--manual-parents", str(manual)])
                outs.append({p.name: p.read_bytes() for p in sorted((tmp / run).iterdir())})
            self.assertEqual(outs[0], outs[1])
            self.assertIn("chunks_Dp_qsg_sup.jsonl", outs[0])
            want = hashlib.sha256(manual.read_bytes()).hexdigest()
            for name in ("chunks_Dp_qsg_sup.jsonl", "chunks_B_qsg_sup.jsonl"):
                merged = outs[0][name]
                self.assertEqual(hashlib.sha256(merged[:len(manual.read_bytes())]).hexdigest(), want)
            self.assertEqual(outs[0]["chunks_Dp_qsg_sup.jsonl"][len(manual.read_bytes()):],
                             outs[0]["chunks_qsg_sup.jsonl"])


class CacheTest(unittest.TestCase):
    """Same-question cache (stage-4 Step 4): keys, hits, and invalidation. No API call, temp cache dir."""

    def setUp(self):
        import tempfile

        from pipelines.jb import cache

        self.cache = cache
        self.default_dir, self.default_switches = cache.CACHE_DIR, dict(jb.DEFAULTS["cache"])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for target in (patch.object(cache, "CACHE_DIR", self.tmp.name),
                       patch.dict(jb.DEFAULTS, {"cache": {"answer": True, "query_embedding": True}})):
            target.start()
            self.addCleanup(target.stop)

    def index(self, run_id="run-a", model="text-embedding-3-small"):
        parents = [parent("A#p10#01", 10, "용지 걸림"), parent("A#p20#01", 20, "드럼 교체")]
        index = FakeIndex(parents)
        index.meta = {"index_run_id": run_id, "config": {"embedding": {"key": "openai", "model": model}}}
        return index

    def ask(self, question, llm, index=None, ranked=((0, 0.05), (1, 0.04))):
        index = index or self.index()
        result = fake_result(index, list(ranked))
        result["record"].update({"log_id": "log-" + question, "request_id": None})
        self.logged = []
        with patch.object(jb, "current_index", return_value=index), \
                patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            return jb.answer(question)

    def test_normalize_touches_only_width_and_whitespace(self):
        n = self.cache.normalize
        self.assertEqual(n("  DCP-T730DW   용지\t걸림\n해결 "), "DCP-T730DW 용지 걸림 해결")
        self.assertEqual(n("ＤＣＰ－Ｔ７３０ＤＷ　용지 걸림？"), "DCP-T730DW 용지 걸림?")
        self.assertNotEqual(n("용지 걸림"), n("용지가 걸림"))      # similar wording: another key
        self.assertNotEqual(n("dcp-t730dw"), n("DCP-T730DW"))     # case kept
        self.assertEqual(n("① 단계"), "① 단계")                   # NFKC only on width forms

    def test_defaults_off(self):
        self.assertEqual(self.default_switches, {"answer": False, "query_embedding": False})

    def test_answer_hit_returns_same_response_with_zero_tokens(self):
        first = self.ask("DCP-T730DW 드럼 교체", FakeLLM("드럼을 교체하세요.", 1234, 256))
        self.assertEqual(self.logged[0]["cache"], {"kind": "answer", "hit": False, "cacheable": True, "stored": True})
        self.assertIs(self.logged[0]["cache_hit"], False)
        self.assertIs(first["usage"]["cache_hit"], False)
        self.assertEqual((first["usage"]["input_tokens"], first["usage"]["output_tokens"]), (1234, 256))
        guard = FakeLLM(error=AssertionError("cache hit must not call the LLM"))
        second = self.ask("  DCP-T730DW   드럼 교체 ", guard)
        self.assertEqual(guard.calls, [])
        self.assertEqual({k: v for k, v in second.items() if k != "usage"},
                         {k: v for k, v in first.items() if k != "usage"})
        usage = second["usage"]
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]), (0, 0, 0))
        self.assertIs(usage["cache_hit"], True)
        self.assertEqual((usage["model"], usage["embedding_model"]), ("gpt-6-luna", "text-embedding-3-small"))
        self.assertIs(self.logged[0]["cache_hit"], True)
        self.assertEqual(self.logged[0]["original_usage"]["input_tokens"], 1234)
        self.assertEqual(self.logged[0]["answer_kind"], "llm")
        self.assertEqual(self.logged[0]["cache"]["billed_tokens"], {"input_tokens": 0, "output_tokens": 0})

    def test_other_question_never_reuses_an_answer(self):
        self.ask("DCP-T730DW 드럼 교체", FakeLLM("A"))
        llm = FakeLLM("B")
        response = self.ask("DCP-T730DW 드럼 교체 방법", llm)
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(response["answer"], "B")

    def test_answer_cache_invalidated_by_index_prompt_and_config(self):
        question = "DCP-T730DW 드럼 교체"
        self.ask(question, FakeLLM("A"))
        changes = [
            lambda: patch.object(jb, "current_index", return_value=self.index("run-b")),
            lambda: patch.object(jb, "PROMPT_VERSION", "v2"),
            lambda: patch.object(jb, "PROMPT_VERSION", "v5"),               # v6 does not read ANSWER_PROMPT
            lambda: patch.dict(jb.DEFAULTS, {"llm_evidence": {"k": 5}}),
            lambda: patch.dict(jb.DEFAULTS, {"abstain": {**jb.DEFAULTS["abstain"], "text_rule": False}}),
            lambda: patch.object(jb, "QUIET_MODE_VIA_LLM", True),
        ]
        for i, change in enumerate(changes):
            with self.subTest(i), change():
                index = jb.current_index() if i == 0 else None
                llm = FakeLLM(f"new-{i}")
                self.assertEqual(self.ask(question, llm, index=index)["answer"], f"new-{i}")
                self.assertEqual(len(llm.calls), 1)
        guard = FakeLLM(error=AssertionError("unchanged config must hit"))
        self.assertEqual(self.ask(question, guard)["answer"], "A")
        with patch.dict(jb.DEFAULTS, {"cache": {"answer": True, "query_embedding": False}}):
            self.assertEqual(self.ask(question, guard)["answer"], "A")   # the switches are not in the key

    def test_failed_generation_is_not_cached(self):
        from pipelines.jb import generate as gen

        self.ask("DCP-T730DW 드럼 교체", FakeLLM(error=gen.IncompleteOutput("cut", {"input_tokens": 9,
                                                                                   "output_tokens": 0})))
        self.assertEqual(self.logged[0]["cache"]["stored"], False)
        llm = FakeLLM("A")
        self.assertEqual(self.ask("DCP-T730DW 드럼 교체", llm)["answer"], "A")
        self.assertEqual(len(llm.calls), 1)

    def test_hit_usage_original_mode(self):
        self.assertEqual(self.cache.HIT_USAGE, "zero")             # default: official cache_hit rule
        self.ask("DCP-T730DW 드럼 교체", FakeLLM("A", 100, 20))
        with patch.object(self.cache, "HIT_USAGE", "original"):
            usage = self.ask("DCP-T730DW 드럼 교체", FakeLLM(error=AssertionError("hit")))["usage"]
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]), (100, 20, 120))
        self.assertIs(usage["cache_hit"], True)

    def test_cache_off_response_has_no_cache_hit_field(self):
        with patch.dict(jb.DEFAULTS, {"cache": {"answer": False, "query_embedding": False}}):
            usage = self.ask("DCP-T730DW 드럼 교체", FakeLLM("A", 100, 20))["usage"]
        self.assertNotIn("cache_hit", usage)

    def test_entry_under_other_key_fields_is_ignored(self):
        key = self.cache.answer_key("Q1", "run-a", "v3:x", "c")
        self.cache.put(key, {"answer": "Q1"})
        path = self.cache._path(key)
        other = self.cache.answer_key("Q2", "run-a", "v3:x", "c")
        target = self.cache._path(other)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())            # Q1's entry copied to Q2's file name
        self.assertIsNone(self.cache.get(other))
        self.assertEqual(self.cache.get(key)["value"], {"answer": "Q1"})

    def test_query_embedding_cache_key_and_invalidation(self):
        import numpy as np

        class Embedder:
            calls = 0

            def embed_query(self, text):
                Embedder.calls += 1
                return np.array([0.6, 0.8], dtype=np.float32)

        with patch.object(jb, "_query_embedder", return_value=Embedder()):
            info = {}
            vector, _, error = jb.embed_question(self.index(), "DCP-T730DW 드럼", info)
            self.assertEqual((Embedder.calls, info["cache_hit"], error), (1, False, None))
            vector2, _, _ = jb.embed_question(self.index(), "DCP-T730DW  드럼 ", info)
            self.assertEqual((Embedder.calls, info["cache_hit"]), (1, True))
            np.testing.assert_array_equal(vector, vector2)
            jb.embed_question(self.index("run-b"), "DCP-T730DW 드럼", info)
            jb.embed_question(self.index(model="other-model"), "DCP-T730DW 드럼", info)
            jb.embed_question(self.index(), "DCP-T730DW 드럼은", info)
            self.assertEqual(Embedder.calls, 4)
            with patch.dict(jb.DEFAULTS, {"cache": {"answer": False, "query_embedding": False}}):
                info = {}
                jb.embed_question(self.index(), "DCP-T730DW 드럼", info)
                self.assertEqual((Embedder.calls, info), (5, {}))

    def test_cache_dir_is_outside_the_submission_index(self):
        self.assertEqual(self.default_dir, jb.DATA_DIR / ".cache" / "jb")
        self.assertNotIn(jb.index_path().parent, [self.default_dir, *self.default_dir.parents])


class RewriteTest(unittest.TestCase):
    """Query rewrite (stage-4 Step 5): config check, query sanitising, the call's failure paths, the search
    path (expand / multi / failure) and the usage sum. The real API is never called."""

    QUESTION = "DCP-T730DW 종이 몇 장 들어가요?"

    def setUp(self):
        from pipelines.jb import rewrite as rw

        self.rw = rw

    # ------------------------------------------------------------ config

    def test_default_off_and_config_check(self):
        # expand since 11/26 (compound Step 6, artifacts/compound_summary.md); off 11/25, multi before
        self.assertIsNone(jb.DEFAULTS["rewrite"])                           # off since 11/26 (token budget)
        check = self.rw.check_config
        self.assertEqual(check(jb.DEFAULTS["rewrite"]), [])
        self.assertEqual(check(None), [])
        self.assertEqual(check({"mode": "expand", "max_queries": 3}), [])
        self.assertEqual(check({"mode": "multi", "max_queries": 2}), [])
        self.assertTrue(check({"mode": "hyde"}))
        self.assertTrue(check({"mode": "multi", "max_queries": 4}))
        self.assertTrue(check({"mode": "multi", "max_queries": True}))
        self.assertTrue(check("expand"))
        with patch.dict(jb.DEFAULTS, {"rewrite": {"mode": "bad"}}), self.assertRaisesRegex(ValueError, "rewrite.mode"):
            jb.check_defaults()
        self.assertEqual((self.rw.wanted("expand", 3), self.rw.wanted("multi", 3), self.rw.wanted("multi", 1)),
                         (1, 2, 0))

    # ------------------------------------------------------------ sanitize

    def test_sanitize_keeps_codes_and_never_adds_models(self):
        kept, dropped = self.rw.sanitize(self.QUESTION, [
            "DCP-T730DW 사양 용지 용량 최대 매수",       # kept as is
            "DCP-T830DW 사양 용지 용량",                 # another model: dropped
            "T830DW 용지함 용량",                        # variant spelling of another model: dropped
            "MFC-X9999 용지",                            # unknown code: dropped
            "  사양   용지 입력\n용량 ",                    # lost the question's model: code put in front
            "DCP-T730DW 사양 용지 용량 최대 매수",       # duplicate
            "",
        ], n=3)
        self.assertEqual(kept, ["DCP-T730DW 사양 용지 용량 최대 매수", "DCP-T730DW 사양 용지 입력 용량"])
        reasons = [d["reason"] for d in dropped]
        self.assertEqual(reasons.count("new_model_code"), 3)
        self.assertIn("duplicate", reasons)
        self.assertIn("empty", reasons)
        kept, dropped = self.rw.sanitize(self.QUESTION, ["DCP-T730DW 가", "DCP-T730DW 나"], n=1)
        self.assertEqual((kept, dropped[0]["reason"]), (["DCP-T730DW 가"], "over_limit"))
        # a variant spelling written in the question itself is allowed back
        kept, _ = self.rw.sanitize("t730dw 용지 걸림", ["T730DW 용지 걸림 해결"], n=1)
        self.assertEqual(kept, ["T730DW 용지 걸림 해결"])
        self.assertEqual(self.rw.sanitize(self.QUESTION, [self.QUESTION], n=1)[0], [])   # the question itself

    # ------------------------------------------------------------ the call

    def fake_call(self, text='{"queries": ["DCP-T730DW 사양 용지 용량"]}', status="completed",
                  usage=None, error=None, sleep=0.0):
        usage = {"input_tokens": 400, "output_tokens": 60} if usage is None else usage

        def call(messages, **options):
            self.calls.append((messages, options))
            if sleep:
                time.sleep(sleep)
            if error is not None:
                raise error
            return {"text": text, "usage": usage, "status": status}
        self.calls = []
        return patch("pipelines.jb.generate.call", call)

    def test_rewrite_ok_uses_low_reasoning_and_short_output(self):
        with self.fake_call():
            out = self.rw.rewrite(self.QUESTION, "expand")
        self.assertEqual((out["ok"], out["queries"], out["error"]), (True, ["DCP-T730DW 사양 용지 용량"], None))
        self.assertEqual(out["tokens"], {"input_tokens": 400, "output_tokens": 60})
        messages, options = self.calls[0]
        self.assertEqual(options["reasoning_effort"], "low")
        self.assertLessEqual(options["max_output_tokens"], 1000)
        self.assertLessEqual(options["timeout_s"], 5)
        self.assertEqual(options["schema"][0], "search_queries")
        self.assertEqual(messages[-1]["content"], f"[질문] {self.QUESTION}")
        self.assertIn("1개", messages[0]["content"])
        with self.fake_call('{"queries": ["a DCP-T730DW", "b DCP-T730DW", "c DCP-T730DW"]}'):
            out = self.rw.rewrite(self.QUESTION, "multi", 3)
        self.assertEqual(out["queries"], ["a DCP-T730DW", "b DCP-T730DW"])
        self.assertIn("2개", self.calls[0][0][0]["content"])

    def test_rewrite_failures_fall_back_and_keep_spent_tokens(self):
        from pipelines.jb import generate as gen

        cases = [
            ({"error": RuntimeError("network")}, {"input_tokens": 0, "output_tokens": 0}),
            ({"error": gen.IncompleteOutput("cut", {"input_tokens": 410, "output_tokens": 600})},
             {"input_tokens": 410, "output_tokens": 600}),
            ({"status": "incomplete", "text": ""}, {"input_tokens": 400, "output_tokens": 60}),
            ({"text": "not json"}, {"input_tokens": 400, "output_tokens": 60}),
            ({"text": '{"queries": ["DCP-T830DW 용지"]}'}, {"input_tokens": 400, "output_tokens": 60}),
        ]
        for i, (kwargs, tokens) in enumerate(cases):
            with self.subTest(i), self.fake_call(**kwargs):
                out = self.rw.rewrite(self.QUESTION, "expand")
                self.assertEqual((out["ok"], out["queries"], out["tokens"]), (False, [], tokens))
                self.assertTrue(out["error"])

    def test_rewrite_timeout(self):
        with self.fake_call(sleep=1.0):
            started = time.perf_counter()
            out = self.rw.rewrite(self.QUESTION, "expand", timeout_s=0.1)
        self.assertLess(time.perf_counter() - started, 0.9)
        self.assertEqual((out["ok"], out["queries"]), (False, []))
        self.assertIn("TimeoutError", out["error"])

    # ------------------------------------------------------------ decompose (compound Step 2)

    TWO = "DCP-T730DW와 MFC-T930DW에서 와이파이 켜기/끄기 메뉴는 각각?"

    def parts_json(self, *parts):
        return json.dumps({"parts": [{"ask": a, "query": q, "models": m} for a, q, m in parts]},
                          ensure_ascii=False)

    def test_decompose_config_and_prompt(self):
        self.assertIn("decompose", self.rw.MODES)
        self.assertEqual(self.rw.check_config({"mode": "decompose"}), [])
        self.assertEqual(self.rw.wanted("decompose"), 3)
        system = self.rw.messages_for(self.TWO, 3, "decompose")[0]["content"]
        for term in ("자동 전원 끄기", "지연 팩스", "활성화", "최대 3개"):
            self.assertIn(term, system)
        self.assertEqual(self.rw.messages_for(self.QUESTION, 1)[0]["content"], self.rw.PROMPT.format(n=1))

    def test_rewrite_prompts_forbid_new_targets(self):
        """EXP-048: no target / organisation / contact the question does not name (e.g. 고객 지원)."""
        rule = self.rw.NO_NEW_TARGET_RULE
        self.assertEqual(rule, "질문에 없는 대상·기관·담당자(고객 지원, 서비스 센터, 대리점 등)를 질의에 넣지 마세요.")
        plain = self.rw.messages_for(self.QUESTION, 2)[0]["content"]
        lines = plain.splitlines()
        self.assertTrue(lines[lines.index(f"2. {rule}") - 1].startswith("1. 질문에 있는 모델 코드"))  # right after rule 1
        decompose = self.rw.messages_for(self.TWO, 3, "decompose")[0]["content"]
        self.assertIn(f"\n4. {rule}\n", decompose)
        for system in (plain, decompose):
            numbers = [int(n) for n in re.findall(r"^(\d+)\. ", system, re.M)]
            self.assertEqual(numbers, list(range(1, 8)))                     # renumbered 1..7, no gaps

    def test_decompose_ok_two_models(self):
        text = self.parts_json(("DCP-T730DW 와이파이 켜기/끄기", "DCP-T730DW WLAN 활성화 설정/해제", ["DCP-T730DW"]),
                               ("MFC-T930DW 와이파이 켜기/끄기", "WLAN 활성화 설정 해제", ["mfc-t930dw"]))
        with self.fake_call(text):
            out = self.rw.rewrite(self.TWO, "decompose")
        self.assertEqual((out["ok"], out["queries"], out["dropped"], out["error"]), (True, [], [], None))
        self.assertEqual(out["parts"], [
            {"ask": "DCP-T730DW 와이파이 켜기/끄기", "query": "DCP-T730DW WLAN 활성화 설정/해제", "models": ["DCP-T730DW"]},
            {"ask": "MFC-T930DW 와이파이 켜기/끄기", "query": "MFC-T930DW WLAN 활성화 설정 해제",   # code put in front
             "models": ["MFC-T930DW"]}])                                                        # canonical code
        self.assertEqual(out["tokens"], {"input_tokens": 400, "output_tokens": 60})
        messages, options = self.calls[0]
        self.assertEqual(len(self.calls), 1)                                   # one call, no extra
        self.assertEqual((options["schema"][0], options["reasoning_effort"]), ("sub_questions", "low"))
        self.assertLessEqual(options["timeout_s"], 5)

    def test_decompose_single_part_without_models_gets_question_models(self):
        with self.fake_call(self.parts_json(("종이 몇 장", "사양 용지 용량 최대 매수", []))):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual(out["parts"], [{"ask": "종이 몇 장", "query": "DCP-T730DW 사양 용지 용량 최대 매수",
                                         "models": []}])

    def test_decompose_zero_parts_is_a_failure(self):
        with self.fake_call('{"parts": []}'):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual((out["ok"], out["parts"], out["error"]), (False, [], "no usable part"))
        self.assertEqual(out["tokens"]["input_tokens"], 400)

    def test_decompose_keeps_at_most_three_parts(self):
        parts = [(f"항목 {i}", f"DCP-T730DW 질의 {i}", ["DCP-T730DW"]) for i in range(1, 6)]
        with self.fake_call(self.parts_json(*parts)):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual([p["query"] for p in out["parts"]], ["DCP-T730DW 질의 1", "DCP-T730DW 질의 2",
                                                              "DCP-T730DW 질의 3"])
        self.assertEqual([(d["part"], d["reason"]) for d in out["dropped"]], [(4, "over_limit"), (5, "over_limit")])

    def test_decompose_unknown_model_codes(self):
        text = self.parts_json(("가", "DCP-T730DW 용지 용량", ["DCP-T730DW", "DCP-T830DW", "MFC-X9999"]),
                               ("나", "DCP-T830DW 용지 용량", ["DCP-T830DW"]),           # query names a new model
                               ("다", "용지 넣기", ["MFC-X9999"]))                       # only an unknown code
        with self.fake_call(text):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual(out["parts"], [{"ask": "가", "query": "DCP-T730DW 용지 용량", "models": ["DCP-T730DW"]},
                                        {"ask": "다", "query": "DCP-T730DW 용지 넣기", "models": []}])
        self.assertEqual([(d["part"], d["reason"], d["codes"]) for d in out["dropped"]], [
            (1, "new_model_code", ["DCP-T830DW", "MFC-X9999"]), (2, "new_model_code", ["DCP-T830DW"]),
            (3, "new_model_code", ["MFC-X9999"])])

    def test_decompose_empty_query_and_duplicates(self):
        text = self.parts_json(("가", "  ", ["DCP-T730DW"]), ("", "DCP-T730DW 용지 용량", []),
                               ("다", "DCP-T730DW 용지  용량", []))
        with self.fake_call(text):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual(out["parts"], [{"ask": "DCP-T730DW 용지 용량", "query": "DCP-T730DW 용지 용량",
                                         "models": []}])                      # empty ask -> the query
        self.assertEqual([(d["part"], d["reason"]) for d in out["dropped"]], [(1, "empty_query"), (3, "duplicate")])
        with self.fake_call(self.parts_json(("가", "", []))):
            out = self.rw.rewrite(self.QUESTION, "decompose")
        self.assertEqual((out["ok"], out["parts"]), (False, []))

    def test_decompose_malformed_output_and_failures(self):
        from pipelines.jb import generate as gen

        cases = [{"text": "not json"}, {"text": '{"queries": ["DCP-T730DW 용지"]}'}, {"text": '{"parts": "x"}'},
                 {"text": '{"parts": [{"ask": "가"}]}'}, {"text": '{"parts": [{"ask": "가", "query": "q", "models": "A"}]}'},
                 {"status": "incomplete", "text": ""}, {"error": RuntimeError("network")},
                 {"error": gen.IncompleteOutput("cut", {"input_tokens": 410, "output_tokens": 900})}]
        for i, kwargs in enumerate(cases):
            with self.subTest(i), self.fake_call(**kwargs):
                out = self.rw.rewrite(self.QUESTION, "decompose")
                self.assertEqual((out["ok"], out["parts"], out["queries"]), (False, [], []))
                self.assertTrue(out["error"])

    def test_decompose_timeout_returns_empty_parts(self):
        with self.fake_call(self.parts_json(("가", "DCP-T730DW 용지", [])), sleep=1.0):
            started = time.perf_counter()
            out = self.rw.rewrite(self.QUESTION, "decompose", timeout_s=0.1)
        self.assertLess(time.perf_counter() - started, 0.9)
        self.assertEqual((out["ok"], out["parts"]), (False, []))
        self.assertIn("TimeoutError", out["error"])

    def test_expand_and_multi_return_no_parts(self):
        with self.fake_call():
            out = self.rw.rewrite(self.QUESTION, "expand")
        self.assertEqual((out["parts"], self.calls[0][1]["schema"][0]), ([], "search_queries"))
        self.assertEqual(self.calls[0][1]["max_output_tokens"], self.rw.MAX_OUTPUT_TOKENS)

    def test_decompose_search_is_unchanged_and_parts_are_logged(self):
        original = [(0, 0.03), (1, 0.02)]
        parts = [{"ask": "가", "query": "DCP-T730DW 사양 용지 용량", "models": ["DCP-T730DW"]}]
        out = {**self.rewritten([]), "parts": parts, "dropped": [{"part": 2, "reason": "over_limit"}]}
        result, searched = self.run_search({"mode": "decompose"}, out, {self.QUESTION: original})
        self.assertEqual([t for t, _ in searched], [self.QUESTION])
        self.assertEqual(result["ranked"], original)
        log = result["record"]["rewrite"]
        self.assertEqual((log["mode"], log["n_parts"], log["parts"], log["used"]), ("decompose", 1, parts, False))
        self.assertEqual(log["dropped"], [{"part": 2, "reason": "over_limit"}])
        self.assertEqual(log["tokens"], {"input_tokens": 400, "output_tokens": 60})
        result, _ = self.run_search({"mode": "multi", "max_queries": 3}, self.rewritten([]),
                                    {self.QUESTION: original})
        self.assertNotIn("parts", result["record"]["rewrite"])              # multi log unchanged

    # ------------------------------------------------------------ search path

    def search_index(self):
        import types

        chunks = [{"chunk_id": f"c{i}", "document_id": "MAN-INKJET-CVT830", "parent_chunk_id": None,
                   "pdf_page_start": i, "pdf_page_end": i, "applicable_models": ["DCP-T730DW"]} for i in range(6)]
        index = types.SimpleNamespace(
            chunks=chunks, parents={c["chunk_id"]: c for c in chunks}, retriever="hybrid",
            hybrid=types.SimpleNamespace(k_rrf=60), multi_model="union",
            meta={"index_run_id": "run-a", "config": {"hybrid": {}, "embedding": {"model": "m", "key": "openai"}}})
        return index

    def run_search(self, config, rewrite_out, rankings):
        """run_search with a fake index / embedding / search_question; rankings: {text: ranked}."""
        import numpy as np

        searched = []

        def search_question(retriever, text, chunks, parents, targets, k, vector, multi_model, detail,
                            bm25_query=None):
            searched.append((text, set(targets or ())))
            ranked = rankings[text]
            detail.update({"stages": {"bm25": ranked, "vector": ranked, "hybrid": ranked}, "timings": {},
                           "components": {}})
            return ranked

        def rewrite(question, mode, max_queries):
            self.assertEqual(question, self.QUESTION)
            return rewrite_out
        # rerank pinned off: it is on by default since stage-4 Step 7 and would call the real API here
        with patch.dict(jb.DEFAULTS, {"rewrite": config, "rerank": None}), \
                patch.object(jb, "current_index", return_value=self.search_index()), \
                patch.object(jb, "embed_question", return_value=(np.array([1.0]), 0.01, None)), \
                patch("pipelines.jb.retrieve.search_question", search_question), \
                patch.object(self.rw, "rewrite", rewrite):
            result = jb.run_search(self.QUESTION)
        return result, searched

    def rewritten(self, queries, ok=True):
        return {"mode": "x", "ok": ok, "queries": queries, "dropped": [], "seconds": 1.2,
                "tokens": {"input_tokens": 400, "output_tokens": 60}, "error": None if ok else "TimeoutError"}

    def test_off_never_calls_rewrite(self):
        original = [(0, 0.03), (1, 0.02)]
        with patch.object(self.rw, "rewrite", side_effect=AssertionError("rewrite is off")):
            result, searched = self.run_search(None, None, {self.QUESTION: original})
        self.assertEqual(result["ranked"], original)
        self.assertNotIn("rewrite", result["record"])
        self.assertNotIn("rewrite", result)

    def test_expand_searches_question_plus_query(self):
        query = "DCP-T730DW 사양 용지 용량"
        text = f"{self.QUESTION} {query}"
        original, expanded = [(0, 0.03), (1, 0.02)], [(4, 0.032), (0, 0.03)]
        result, searched = self.run_search({"mode": "expand", "max_queries": 3}, self.rewritten([query]),
                                           {self.QUESTION: original, text: expanded})
        self.assertEqual([t for t, _ in searched], [self.QUESTION, text])
        self.assertTrue(all(models == {"DCP-T730DW"} for _, models in searched))   # filter = original question
        self.assertEqual(result["ranked"], expanded)
        self.assertEqual(result["signal"]["rrf_top1"], 0.032)             # expanded search is the signal
        log = result["record"]["rewrite"]
        self.assertEqual((log["used"], log["queries"], log["search_queries"]), (True, [query], [text]))
        self.assertEqual(log["tokens"], {"input_tokens": 400, "output_tokens": 60})
        self.assertEqual(log["seconds"], 1.2)
        self.assertEqual(log["original_signal"]["rrf_top1"], 0.03)
        self.assertEqual(result["record"]["stages"]["hybrid"][0]["chunk_id"], "c4")
        self.assertEqual(result["record"]["stages"]["original_hybrid"][0]["chunk_id"], "c0")

    def test_multi_fuses_with_rrf_and_keeps_original_signal(self):
        from pipelines.jb import retrieve as rt

        q1, q2 = "DCP-T730DW 사양 용지 용량", "DCP-T730DW 용지 넣기"
        lists = {self.QUESTION: [(0, 0.03), (1, 0.02)], q1: [(2, 0.031), (1, 0.02)], q2: [(1, 0.03), (3, 0.02)]}
        result, searched = self.run_search({"mode": "multi", "max_queries": 3}, self.rewritten([q1, q2]), lists)
        self.assertEqual([t for t, _ in searched], [self.QUESTION, q1, q2])
        fused = rt.rrf([lists[self.QUESTION], lists[q1], lists[q2]], 60)
        self.assertEqual(result["ranked"], fused)
        self.assertEqual(result["ranked"][0][0], 1)                       # in all three lists
        self.assertEqual(result["signal"]["rrf_top1"], 0.03)              # the original search's score
        self.assertAlmostEqual(result["signal"]["fused_top1"], fused[0][1])
        log = result["record"]["rewrite"]
        self.assertEqual(log["search_queries"], [self.QUESTION, q1, q2])
        self.assertEqual(set(result["record"]["stages"]) >= {"rewrite1", "rewrite2", "original_hybrid"}, True)

    def test_failed_rewrite_searches_the_original_question(self):
        original = [(0, 0.03), (1, 0.02)]
        for mode in ("expand", "multi"):
            with self.subTest(mode):
                result, searched = self.run_search({"mode": mode, "max_queries": 3}, self.rewritten([], ok=False),
                                                   {self.QUESTION: original})
                self.assertEqual([t for t, _ in searched], [self.QUESTION])
                self.assertEqual(result["ranked"], original)
                self.assertEqual(result["signal"]["rrf_top1"], 0.03)
                log = result["record"]["rewrite"]
                self.assertEqual((log["used"], log["ok"], log["error"]), (False, False, "TimeoutError"))
                self.assertEqual(log["tokens"]["input_tokens"], 400)       # spent tokens still reported

    # ------------------------------------------------------------ answer

    def answer_with(self, signal=None, llm=None):
        parents = [parent("A#p10#01", 10, "용지 걸림"), parent("A#p20#01", 20, "드럼 교체")]
        result = fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)], signal=signal)
        result["rewrite"] = self.rewritten(["DCP-T730DW 사양 용지 용량"])
        self.logged = []
        llm = llm or FakeLLM(error=AssertionError("no answer call expected"))
        with patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            return jb.answer(self.QUESTION)

    def test_usage_adds_rewrite_tokens_and_llm_gets_original_question(self):
        llm = FakeLLM("최대 150매입니다.", 3000, 80)
        response = self.answer_with(llm=llm)
        usage = response["usage"]
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]),
                         (3400, 140, 3540))
        user = llm.calls[0][0][-1]["content"]
        self.assertTrue(user.endswith(f"[질문] {self.QUESTION}"))
        self.assertNotIn("사양 용지 용량", user)

    def test_score_abstention_still_reports_rewrite_tokens(self):
        response = self.answer_with(signal=0.0)
        self.assertTrue(response["abstained"])
        self.assertEqual((response["usage"]["input_tokens"], response["usage"]["output_tokens"]), (400, 60))
        self.assertEqual(self.logged[0]["abstain_reason"], "low_score")


class CompoundTest(unittest.TestCase):
    """Compound Step 3: per-part search of decomposed questions, LLM / evidence / retrieved-id allocation,
    the score-abstention rule. The real API is never called."""

    Q = "DCP-T730DW와 MFC-T930DW에서 와이파이 켜기/끄기 메뉴는 각각?"
    P1 = {"ask": "DCP-T730DW 와이파이 켜기/끄기", "query": "DCP-T730DW WLAN 활성화", "models": ["DCP-T730DW"]}
    P2 = {"ask": "MFC-T930DW 와이파이 켜기/끄기", "query": "MFC-T930DW WLAN 활성화", "models": ["MFC-T930DW"]}
    P3 = {"ask": "기본값", "query": "DCP-T730DW MFC-T930DW WLAN 기본 설정", "models": []}
    CONFIG = {"min_parents_per_part": 2, "min_pages_per_part": 1}

    def setUp(self):
        # These tests check how parents are sent and ordered with 8 LLM slots (the k 8 setup they were written
        # for); the default k (3 since 11/25) is checked in test_stage4_step7_defaults.
        target = patch.object(jb, "LLM_EVIDENCE_K", 8)
        target.start()
        self.addCleanup(target.stop)

    # ------------------------------------------------------------ config

    def test_default_off_and_config_check(self):
        self.assertIsNone(jb.DEFAULTS["compound"])
        check = jb.check_compound
        self.assertEqual(check(None), [])
        self.assertEqual(check(self.CONFIG), [])
        self.assertEqual(check({"min_parents_per_part": 1, "min_pages_per_part": 0}), [])
        for bad in ({"min_parents_per_part": 0, "min_pages_per_part": 1}, {"min_parents_per_part": 2},
                    {**self.CONFIG, "x": 1}, {"min_parents_per_part": True, "min_pages_per_part": 1}, "on"):
            with self.subTest(bad):
                self.assertTrue(check(bad))
        with patch.dict(jb.DEFAULTS, {"compound": {"min_parents_per_part": 0}}), \
                self.assertRaisesRegex(ValueError, "compound"):
            jb.check_defaults()

    # ------------------------------------------------------------ allocation

    def pick(self, lists, k=8, min_per=2):
        picks, owners = jb.round_robin_pick(lists, k, min_per)
        return [item for item, _p, _phase in picks], owners

    def test_two_parts(self):
        items, owners = self.pick([list("abcdef"), list("uvwxyz")])
        self.assertEqual(items, list("aubvcwdx"))          # top 2 each first, then in turn
        picks, _ = jb.round_robin_pick([list("abcdef"), list("uvwxyz")], 8, 2)
        self.assertEqual([phase for _i, _p, phase in picks], [1, 1, 1, 1, 2, 2, 2, 2])
        self.assertEqual((owners["a"], owners["u"]), ({0}, {1}))

    def test_three_parts(self):
        items, _ = self.pick([list("abcdef"), list("uvwxyz"), list("mnopq")])
        self.assertEqual(items, list("aumbvncw"))          # 3 x 2 minimum = 6, then 2 in turn
        items, _ = self.pick([list("abc"), list("uvw"), list("mno")], k=4, min_per=2)
        self.assertEqual(items, list("aumb"))              # minimum larger than k: depth by depth, cut at k

    def test_duplicate_parent_counts_for_both_parts(self):
        items, owners = self.pick([list("abcdef"), list("auvwxy")])
        self.assertEqual(items, list("abucvdwe"))
        self.assertEqual(len(items), len(set(items)))      # no parent twice
        self.assertEqual(owners["a"], {0, 1})
        per_part = [sum(1 for i in items if p in owners[i]) for p in (0, 1)]
        self.assertEqual(per_part, [5, 4])                 # part 2 has a and u in its top 2

    def test_empty_part_gives_its_slots_away(self):
        items, _ = self.pick([list("abcdefghij"), []])
        self.assertEqual(items, list("abcdefgh"))
        items, _ = self.pick([list("ab"), list("uv")])
        self.assertEqual(items, list("aubv"))              # both ran out: fewer than k
        self.assertEqual(self.pick([[], []])[0], [])

    # ------------------------------------------------------------ search path

    def index(self, n=60):
        import types

        chunks = [{"chunk_id": f"c{i}", "document_id": "MAN-INKJET-CVT830", "parent_chunk_id": None,
                   "pdf_page_start": i, "pdf_page_end": i, "applicable_models": ["DCP-T730DW", "MFC-T930DW"]}
                  for i in range(n)]
        return types.SimpleNamespace(
            chunks=chunks, parents={c["chunk_id"]: c for c in chunks}, retriever="hybrid",
            hybrid=types.SimpleNamespace(k_rrf=60), multi_model="union",
            meta={"index_run_id": "run-a", "config": {"hybrid": {}, "embedding": {"model": "m", "key": "openai"}}})

    @staticmethod
    def ranking(ids, top=0.03):
        return [(i, top - n * 0.0001) for n, i in enumerate(ids)]

    def run_search(self, parts, rankings, compound=CONFIG, rerank=None, failed_embed=(), rewrite_mode="decompose"):
        import numpy as np

        from pipelines.jb import rewrite as rw

        searched = []

        def search_question(retriever, text, chunks, parents, targets, k, vector, multi_model, detail,
                            bm25_query=None):
            searched.append((text, set(targets or ())))
            ranked = rankings[text]
            detail.update({"stages": {"bm25": ranked, "vector": ranked, "hybrid": ranked}, "timings": {},
                           "components": {}})
            return ranked

        def embed(index, text, info=None):
            return (None, 0.01, "RuntimeError: x") if text in failed_embed else (np.array([1.0]), 0.01, None)

        out = {"mode": rewrite_mode, "ok": bool(parts), "queries": [], "parts": parts, "dropped": [],
               "seconds": 1.0, "tokens": {"input_tokens": 400, "output_tokens": 60}, "error": None}
        with patch.dict(jb.DEFAULTS, {"rewrite": {"mode": rewrite_mode}, "rerank": rerank,
                                      "compound": compound}), \
                patch.object(jb, "current_index", return_value=self.index()), \
                patch.object(jb, "embed_question", side_effect=embed), \
                patch("pipelines.jb.retrieve.search_question", search_question), \
                patch.object(rw, "rewrite", return_value=out):
            result = jb.run_search(self.Q)
        return result, searched

    def parents_of(self, result, k=8):
        chunks = result["index"].chunks
        return [chunks[i]["chunk_id"] for i, _s in result["ranked"][:k]]

    def test_each_part_searched_with_its_query_and_models(self):
        rankings = {self.Q: self.ranking(range(40, 50)), self.P1["query"]: self.ranking(range(0, 10)),
                    self.P2["query"]: self.ranking(range(10, 20), 0.031)}
        result, searched = self.run_search([self.P1, self.P2], rankings)
        self.assertEqual(searched, [(self.Q, {"DCP-T730DW", "MFC-T930DW"}),       # whole question once
                                    (self.P1["query"], {"DCP-T730DW"}), (self.P2["query"], {"MFC-T930DW"})])
        self.assertEqual(self.parents_of(result), ["c0", "c10", "c1", "c11", "c2", "c12", "c3", "c13"])
        record = result["record"]
        info = record["compound"]
        self.assertEqual([(e["parent_chunk_id"], e["part"]) for e in info["llm_parents"][:4]],
                         [("c0", 1), ("c10", 2), ("c1", 1), ("c11", 2)])
        self.assertEqual(info["llm_parents_per_part"], [4, 4])
        self.assertEqual([p["top"][0]["chunk_id"] for p in info["parts"]], ["c0", "c10"])
        self.assertEqual(info["whole_top"][0]["chunk_id"], "c40")
        self.assertEqual(record["stages"]["part2"][0]["chunk_id"], "c10")
        self.assertEqual(record["stages"]["compound"][0]["chunk_id"], "c0")
        self.assertEqual(record["stages"]["hybrid"][0]["chunk_id"], "c40")       # the whole-question search
        self.assertEqual((record["rewrite"]["used"], record["rewrite"]["search_queries"]),
                         (True, [self.P1["query"], self.P2["query"]]))
        self.assertIn("compound", record["timings_ms"])
        self.assertEqual(result["signal"]["rrf_top1"], 0.031)
        self.assertEqual(result["signal"]["whole_rrf_top1"], 0.03)

    def test_part_without_models_uses_question_models(self):
        rankings = {self.Q: self.ranking([40]), self.P1["query"]: self.ranking([0]),
                    self.P3["query"]: self.ranking([20])}
        _result, searched = self.run_search([self.P1, self.P3], rankings)
        self.assertEqual(searched[2], (self.P3["query"], {"DCP-T730DW", "MFC-T930DW"}))

    def test_three_parts_and_duplicate_parent(self):
        rankings = {self.Q: self.ranking([40]), self.P1["query"]: self.ranking(range(0, 10)),
                    self.P2["query"]: self.ranking([0, *range(10, 19)]), self.P3["query"]: self.ranking(range(20, 30))}
        result, _ = self.run_search([self.P1, self.P2, self.P3], rankings)
        self.assertEqual(self.parents_of(result), ["c0", "c20", "c1", "c10", "c21", "c2", "c11", "c22"])
        first = result["record"]["compound"]["llm_parents"][0]
        self.assertEqual((first["parent_chunk_id"], first["parts"]), ("c0", [1, 2]))
        self.assertEqual(len(set(self.parents_of(result, 50))), len(self.parents_of(result, 50)))

    def test_empty_part_and_failed_part_embedding(self):
        rankings = {self.Q: self.ranking([40]), self.P1["query"]: self.ranking(range(0, 10)),
                    self.P2["query"]: []}
        result, _ = self.run_search([self.P1, self.P2], rankings)
        self.assertEqual(self.parents_of(result), [f"c{i}" for i in range(8)])
        self.assertEqual(result["record"]["compound"]["parts"][1]["n_ranked"], 0)
        rankings[self.P2["query"]] = self.ranking(range(10, 20))
        result, searched = self.run_search([self.P1, self.P2], rankings, failed_embed=(self.P2["query"],))
        self.assertNotIn(self.P2["query"], [t for t, _ in searched])
        self.assertEqual(self.parents_of(result), [f"c{i}" for i in range(8)])
        self.assertIn("embed_error", result["record"]["compound"]["parts"][1])
        # every part embedding failed: whole-question ranking, no compound result
        result, _ = self.run_search([self.P1, self.P2], rankings, failed_embed=(self.P1["query"], self.P2["query"]))
        self.assertNotIn("compound", result)
        self.assertEqual(result["record"]["compound"]["skipped"], "part_embeddings_failed")
        self.assertEqual(self.parents_of(result, 1), ["c40"])

    def test_one_part_keeps_the_current_behaviour(self):
        rankings = {self.Q: self.ranking(range(40, 50)), self.P1["query"]: self.ranking(range(0, 10))}
        on, searched_on = self.run_search([self.P1], rankings)
        off, searched_off = self.run_search([self.P1], rankings, compound=None)
        self.assertEqual(searched_on, [(self.Q, {"DCP-T730DW", "MFC-T930DW"})])
        self.assertEqual(searched_on, searched_off)
        self.assertEqual((on["ranked"], on["signal"]), (off["ranked"], off["signal"]))
        self.assertNotIn("compound", on)
        self.assertNotIn("compound", on["record"])
        self.assertFalse(on["record"]["rewrite"]["used"])
        # compound set but another rewrite mode: unchanged as well
        result, searched = self.run_search([self.P1, self.P2], {**rankings, self.P2["query"]: []},
                                           rewrite_mode="expand")
        self.assertEqual([t for t, _ in searched], [self.Q])
        self.assertNotIn("compound", result)

    def test_budget_falls_back_to_whole_question(self):
        rankings = {self.Q: self.ranking(range(40, 50)), self.P1["query"]: self.ranking(range(0, 10)),
                    self.P2["query"]: self.ranking(range(10, 20))}
        with patch.object(jb, "COMPOUND_START_LIMIT_S", -1.0):
            result, searched = self.run_search([self.P1, self.P2], rankings)
        self.assertEqual([t for t, _ in searched], [self.Q])
        self.assertEqual(result["record"]["compound"]["skipped"], "budget")
        self.assertEqual(self.parents_of(result, 1), ["c40"])

    def test_score_abstention_needs_every_part_low(self):
        low, high = jb.ABSTAIN_THRESHOLD - 0.002, jb.ABSTAIN_THRESHOLD + 0.002
        rankings = {self.Q: self.ranking([40], low), self.P1["query"]: self.ranking([0], low),
                    self.P2["query"]: self.ranking([10], high)}
        result, _ = self.run_search([self.P1, self.P2], rankings)
        rule = result["record"]["compound"]["abstain_rule"]
        self.assertEqual((rule["abstain"], rule["whole_would_abstain"], rule["parts_above"]), (False, True, 1))
        self.assertIsNone(jb.abstain_reason(result))
        rankings[self.P2["query"]] = self.ranking([10], low)
        result, _ = self.run_search([self.P1, self.P2], rankings)
        self.assertTrue(result["record"]["compound"]["abstain_rule"]["abstain"])
        self.assertEqual(jb.abstain_reason(result), "low_score")

    def test_per_part_rerank_uses_ask_and_sums_tokens(self):
        calls = []

        def fake_rerank(index, question, targets, ranked, config, record):
            calls.append((question, set(targets)))
            record["rerank"] = {"ok": True, "tokens": {"input_tokens": 300, "output_tokens": 20}}
            return list(reversed(ranked)), {"ok": True, "tokens": {"input_tokens": 300, "output_tokens": 20}}
        low = jb.ABSTAIN_THRESHOLD - 0.002
        rankings = {self.Q: self.ranking([40]), self.P1["query"]: self.ranking([0, 1, 2]),
                    self.P2["query"]: self.ranking([10, 11]), self.P3["query"]: self.ranking([20], low)}
        with patch.object(jb, "llm_rerank", side_effect=fake_rerank):
            result, _ = self.run_search([self.P1, self.P2, self.P3], rankings,
                                        rerank={"model": "gpt-6-luna", "top_n": 20, "input": "child"})
        self.assertEqual(sorted(calls), sorted([(self.P1["ask"], {"DCP-T730DW"}), (self.P2["ask"], {"MFC-T930DW"})]))
        self.assertEqual(result["compound"]["tokens"], {"input_tokens": 600, "output_tokens": 40})
        self.assertEqual(result["record"]["compound"]["parts"][2]["rerank"], {"skipped": "low_score"})
        self.assertNotIn("rerank", result["record"])                       # no whole-question rerank call
        self.assertEqual(self.parents_of(result, 2), ["c2", "c11"])         # re-ranked part orders

    # ------------------------------------------------------------ answer: evidence, retrieved ids, usage

    def answer(self, llm_text, min_pages=1, evidence_order="cited_first", llm_k=None):
        part1 = [parent(f"A#p{p}#01", p, f"항목1 {p}") for p in range(10, 25)]
        part2 = [parent(f"A#p{p}#01", p, f"항목2 {p}") for p in range(30, 45)]
        index = FakeIndex(part1 + part2)
        ranked1 = [(i, 0.03 - i * 0.0001) for i in range(15)]
        ranked2 = [(15 + i, 0.03 - i * 0.0001) for i in range(15)]
        picks, owners = jb.round_robin_pick([[f"A#p{p}#01" for p in range(10, 25)],
                                             [f"A#p{p}#01" for p in range(30, 45)]], jb.SEARCH_K, 2)
        pos = {c["chunk_id"]: i for i, c in enumerate(index.chunks)}
        merged = [(pos[pid], 0.03) for pid, _p, _ph in picks]
        result = fake_result(index, merged)
        result["record"]["compound"] = {}
        result["compound"] = {"part_ranked": [ranked1, ranked2], "min_pages_per_part": min_pages,
                              "owners": {pid: sorted(q + 1 for q in owners[pid]) for pid, _p, _ph in picks},
                              "tokens": {"input_tokens": 500, "output_tokens": 50}}
        if llm_k is not None:
            result["compound"]["llm_k"] = llm_k
        self.logged = []
        llm = FakeLLM(llm_text, 3000, 100)
        with patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm), \
                patch.dict(jb.DEFAULTS, {"evidence_order": evidence_order}):
            response = jb.answer(self.Q)
        return response, llm

    def test_evidence_and_retrieved_ids_are_shared(self):
        response, llm = self.answer("가는 A, 나는 B입니다.", evidence_order="retrieval")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 30, 11, 31, 12])
        ids = response["retrieved_chunk_ids"]
        self.assertEqual(len(ids), 20)
        self.assertEqual(ids[:4], ["A#p10#01", "A#p30#01", "A#p11#01", "A#p31#01"])
        self.assertEqual(Counter(i in {f"A#p{p}#01" for p in range(10, 25)} for i in ids)[True], 10)
        user = llm.calls[0][0][-1]["content"]
        pages = [int(p) for p in re.findall(r"PDF (\d+)쪽", user)]
        self.assertEqual(pages, [10, 30, 11, 31, 12, 32, 13, 33])          # LLM input: 8, both parts
        usage = response["usage"]
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (3500, 150))   # + per-part rerank
        log = self.logged[0]["compound"]["evidence"]
        self.assertEqual([(e["pdf_page"][1], e["part"]) for e in log], [(10, 1), (30, 2), (11, 1), (31, 2), (12, 1)])

    def test_cited_first_keeps_part_minimum(self):
        # LLM evidence [1]..[8] = pages 10, 30, 11, 31, 12, 32, 13, 33; the answer cites only part-1 pages
        response, _ = self.answer("가는 A입니다. 나는 확인되지 않습니다.\n근거: [1][3][5][7]")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 11, 12, 13, 30])
        response, _ = self.answer("가는 A입니다.\n근거: [1][3][5][7]", min_pages=2)
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 11, 12, 30, 31])
        log = self.logged[0]["compound"]["cited_evidence"]
        self.assertEqual(log["dropped_cited"], [["MAN-INKJET-CVT830", 13]])
        self.assertEqual([r["part"] for r in log["reserved"]], [2, 2])
        # citations covering both parts keep the plain citation order
        response, _ = self.answer("가는 A, 나는 B입니다.\n근거: [2][1][4]")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [30, 10, 31, 11, 12])
        self.assertLessEqual(len(response["evidence"]), 5)

    # ------------------------------------------------------------ llm_k_per_part (k = parts x n)

    def test_llm_k_per_part_config(self):
        check = jb.check_compound
        self.assertEqual(check({**self.CONFIG, "llm_k_per_part": 2}), [])
        self.assertEqual(check({**self.CONFIG, "llm_k_per_part": None}), [])
        for bad in (0, 9, True, "2"):
            with self.subTest(bad):
                self.assertTrue(check({**self.CONFIG, "llm_k_per_part": bad}))
        config = {**self.CONFIG, "llm_k_per_part": 2}
        self.assertEqual([jb.compound_llm_k(config, n) for n in (2, 3)], [4, 6])
        self.assertEqual(jb.compound_llm_k({**self.CONFIG, "llm_k_per_part": 3}, 3), jb.MAX_COMPOUND_LLM_K)
        with patch.object(jb, "LLM_EVIDENCE_K", 3):
            self.assertEqual(jb.compound_llm_k(self.CONFIG, 3), 3)       # unset: the global k

    def test_llm_k_per_part_allocation(self):
        config = {**self.CONFIG, "llm_k_per_part": 2}
        rankings = {self.Q: self.ranking(range(40, 50)), self.P1["query"]: self.ranking(range(0, 10)),
                    self.P2["query"]: self.ranking(range(10, 20)), self.P3["query"]: self.ranking(range(20, 30))}
        result, _ = self.run_search([self.P1, self.P2], rankings, compound=config)
        info = result["record"]["compound"]
        self.assertEqual((info["llm_k"], result["compound"]["llm_k"]), (4, 4))
        self.assertEqual([e["parent_chunk_id"] for e in info["llm_parents"]], ["c0", "c10", "c1", "c11"])
        self.assertEqual(info["llm_parents_per_part"], [2, 2])
        result, _ = self.run_search([self.P1, self.P2, self.P3], rankings, compound=config)
        info = result["record"]["compound"]
        self.assertEqual([e["parent_chunk_id"] for e in info["llm_parents"]], ["c0", "c10", "c20", "c1", "c11", "c21"])
        self.assertEqual(info["llm_parents_per_part"], [2, 2, 2])
        # one part: the compound search does not run, so the global k applies
        result, _ = self.run_search([self.P1], rankings, compound=config)
        self.assertNotIn("compound", result)

    def test_llm_k_reaches_the_answer_call(self):
        response, llm = self.answer("가는 A, 나는 B입니다.", evidence_order="retrieval", llm_k=4)
        pages = [int(p) for p in re.findall(r"PDF (\d+)쪽", llm.calls[0][0][-1]["content"])]
        self.assertEqual(pages, [10, 30, 11, 31])
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [10, 30, 11, 31, 12])   # evidence still 5

    def test_cited_page_shared_by_two_parts(self):
        """Two parents of different parts on one page (portal-17: p258#01 / p258#02): the page serves both
        parts, so no page is reserved for part 2."""
        def item(pid, page):
            return {"parent_chunk_id": pid, "document_id": "D", "pdf_page": page, "chunk_id": pid}
        a, b = item("p258#01", 258), item("p258#02", 258)
        part_pages = [[a, item("p434#01", 434)], [b, item("p442#01", 442)]]
        owners = {"p258#01": [1], "p258#02": [2], "p434#01": [1], "p442#01": [2]}
        base = [a, item("p442#01", 442), item("p434#01", 434)]
        out, log = jb.compound_cited_evidence(base, [a, b], [1, 2], part_pages, owners, 1)
        self.assertEqual([e["pdf_page"] for e in out], [258, 442, 434])
        self.assertEqual(log["reserved"], [])
        out, log = jb.compound_cited_evidence(base, [a, b], [1], part_pages, owners, 1)
        self.assertEqual(log["reserved"], [])      # part 2's own top page is already listed


class RerankTest(unittest.TestCase):
    """LLM re-ranking, search C′ (stage-4 Step 6): config check, output parsing, the call's failure paths,
    the search path (parent dedup, top_n, grouping, input modes, skips) and the usage sum. No real API."""

    QUESTION = "DCP-T730DW 용지함 용량은?"
    CONFIG = {"model": "gpt-6-luna", "top_n": 20, "input": "parent_head"}

    def setUp(self):
        from pipelines.jb import rerank as rr

        self.rr = rr

    # ------------------------------------------------------------ config / parsing

    def test_local_rerank_orders_by_cross_encoder_score(self):
        """bge (11/26): candidates sorted by the cross-encoder score of their full text; tokens 0."""
        class FakeEncoder:
            def predict(self, pairs, **_kw):
                return [len(text) for _q, text in pairs]          # longer full text = higher score
        candidates = [{"text": "a", "full": "aa"}, {"text": "b", "full": "bbbb"}, {"text": "c", "full": "ccc"}]
        with patch("pipelines.jb.retrieve.load_cross_encoder", return_value=FakeEncoder()):
            out = self.rr.local_rerank("질문", candidates)
        self.assertTrue(out["ok"])
        self.assertEqual(out["order"], [1, 2, 0])
        self.assertEqual(out["tokens"], {"input_tokens": 0, "output_tokens": 0})
        with patch("pipelines.jb.retrieve.load_cross_encoder", side_effect=ImportError("no st")):
            failed = self.rr.local_rerank("질문", candidates)
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["order"], [0, 1, 2])                # Hybrid order kept

    def test_default_off_and_config_check(self):
        self.assertIsNone(jb.DEFAULTS["rerank"])                            # off again 11/26 late
        check = self.rr.check_config
        self.assertEqual(check(None), [])
        self.assertEqual(check(self.CONFIG), [])
        self.assertEqual(check({**self.CONFIG, "top_n": 10, "input": "child"}), [])
        self.assertEqual(check({**self.CONFIG, "model": "BAAI/bge-reranker-v2-m3"}), [])   # local cross-encoder ok
        self.assertTrue(check({**self.CONFIG, "model": "gpt-4o"}))
        self.assertTrue(check({**self.CONFIG, "top_n": 1}))
        self.assertTrue(check({**self.CONFIG, "top_n": 51}))
        self.assertTrue(check({**self.CONFIG, "top_n": True}))
        self.assertTrue(check({**self.CONFIG, "input": "text"}))
        self.assertTrue(check("gpt-6-luna"))
        with patch.dict(jb.DEFAULTS, {"rerank": self.CONFIG}):
            jb.check_defaults()                  # a valid C′ config passes (the old "no re-ranking step" check is gone)
        with patch.dict(jb.DEFAULTS, {"rerank": {**self.CONFIG, "model": "gpt-4o"}}), \
                self.assertRaisesRegex(ValueError, "rerank.model"):
            jb.check_defaults()

    def test_parse_order_and_order_parents(self):
        self.assertEqual(self.rr.parse_order('{"order": [3, 1]}', 4), ([3, 1], []))
        self.assertEqual(self.rr.parse_order('{"order": [2, 2, 9, 0, 1]}', 4), ([2, 1], [2, 9, 0]))
        for bad in ("not json", '{"order": "3,1"}', '{"order": [1.5]}', '[1, 2]', '{"order": [true]}'):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.rr.parse_order(bad, 4)
        self.assertEqual(self.rr.order_parents(5, [4, 2]), [3, 1, 0, 2, 4])   # unlisted keep Hybrid order
        self.assertEqual(self.rr.order_parents(3, []), [0, 1, 2])
        self.assertEqual(self.rr.head("가" * 500), "가" * 400)
        self.assertEqual(self.rr.head("a   b\n\n\nc"), "a b\nc")

    # ------------------------------------------------------------ the call

    def candidates(self, n=4):
        return [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 10 + k, "section": f"절{k}", "models": "DCP-T730DW",
                 "text": f"본문{k}"} for k in range(n)]

    def fake_call(self, text='{"order": [3, 1]}', status="completed", usage=None, error=None, sleep=0.0):
        usage = {"input_tokens": 2500, "output_tokens": 40} if usage is None else usage

        def call(messages, **options):
            self.calls.append((messages, options))
            if sleep:
                time.sleep(sleep)
            if error is not None:
                raise error
            return {"text": text, "usage": usage, "status": status}
        self.calls = []
        return patch("pipelines.jb.generate.call", call)

    def test_rerank_ok_call_options_and_prompt(self):
        with self.fake_call():
            out = self.rr.rerank(self.QUESTION, self.candidates(), {"DCP-T730DW"})
        self.assertEqual((out["ok"], out["listed"], out["order"], out["error"]), (True, [3, 1], [2, 0, 1, 3], None))
        self.assertEqual(out["tokens"], {"input_tokens": 2500, "output_tokens": 40})
        messages, options = self.calls[0]
        self.assertEqual(options["reasoning_effort"], "low")
        self.assertLessEqual(options["timeout_s"], 8)
        self.assertEqual(options["schema"][0], "rerank_order")
        user = messages[-1]["content"]
        self.assertIn("[1] 문서 MAN-INKJET-CVT830, PDF 10쪽, 절: 절0", user)
        self.assertIn("[4] 문서", user)
        self.assertIn("[질문 모델] DCP-T730DW", user)
        self.assertTrue(user.endswith(f"[질문] {self.QUESTION}"))
        self.assertIn("4개", messages[0]["content"])

    def test_rerank_failures_keep_hybrid_order_and_spent_tokens(self):
        from pipelines.jb import generate as gen

        cases = [
            ({"error": RuntimeError("network")}, {"input_tokens": 0, "output_tokens": 0}),
            ({"error": gen.IncompleteOutput("cut", {"input_tokens": 2400, "output_tokens": 1000})},
             {"input_tokens": 2400, "output_tokens": 1000}),
            ({"status": "incomplete", "text": ""}, {"input_tokens": 2500, "output_tokens": 40}),
            ({"text": "not json"}, {"input_tokens": 2500, "output_tokens": 40}),
            ({"text": '{"order": [7, 9]}'}, {"input_tokens": 2500, "output_tokens": 40}),   # nothing in range
        ]
        for i, (kwargs, tokens) in enumerate(cases):
            with self.subTest(i), self.fake_call(**kwargs):
                out = self.rr.rerank(self.QUESTION, self.candidates(), set())
                self.assertEqual((out["ok"], out["order"], out["tokens"]), (False, [0, 1, 2, 3], tokens))
                self.assertTrue(out["error"])
        with self.fake_call(error=AssertionError("one candidate: no call")):
            out = self.rr.rerank(self.QUESTION, self.candidates(1), set())
        self.assertEqual((out["ok"], out["order"], self.calls), (False, [0], []))

    def test_rerank_timeout(self):
        with self.fake_call(sleep=1.0):
            started = time.perf_counter()
            out = self.rr.rerank(self.QUESTION, self.candidates(), set(), timeout_s=0.1)
        self.assertLess(time.perf_counter() - started, 0.9)
        self.assertEqual((out["ok"], out["order"]), (False, [0, 1, 2, 3]))
        self.assertIn("TimeoutError", out["error"])

    # ------------------------------------------------------------ search path

    def search_index(self):
        import types

        # chunks c0..c5; parents P0 (c0, c3), P1 (c1), P2 (c2, c4), P3 (c5)
        owner = {0: "P0", 1: "P1", 2: "P2", 3: "P0", 4: "P2", 5: "P3"}
        chunks = [{"chunk_id": f"c{i}", "document_id": "MAN-INKJET-CVT830", "parent_chunk_id": owner[i],
                   "pdf_page_start": 100 + i, "pdf_page_end": 100 + i, "title": "t",
                   "applicable_models": ["DCP-T730DW"]} for i in range(6)]
        parents = {f"P{k}": {"chunk_id": f"P{k}", "document_id": "MAN-INKJET-CVT830", "title": f"부모{k}",
                             "section_path": ["장", f"부모{k}"], "pdf_page_start": 100 + k, "pdf_page_end": 100 + k,
                             "applicable_models": ["DCP-T730DW"], "text": f"부모 본문 {k} " + "가" * 600}
                   for k in range(4)}
        return types.SimpleNamespace(
            chunks=chunks, parents=parents, retriever="hybrid", hybrid=types.SimpleNamespace(k_rrf=60),
            multi_model="union",
            meta={"index_run_id": "run-a", "chunks_sha256": "sha-a",
                  "config": {"hybrid": {}, "embedding": {"model": "m", "key": "openai"}}})

    RANKED = [(0, 0.033), (1, 0.032), (3, 0.031), (2, 0.030), (5, 0.029), (4, 0.028)]

    def run_search(self, config, rerank_out=None, ranked=None, texts=None, embed_ok=True):
        """run_search with a fake index / embedding / search; rerank_out: what rerank.rerank returns."""
        import numpy as np

        ranked = list(self.RANKED if ranked is None else ranked)
        self.rerank_calls = []

        def search_question(retriever, text, chunks, parents, targets, k, vector, multi_model, detail,
                            bm25_query=None):
            detail.update({"stages": {"bm25": ranked, "vector": ranked, "hybrid": ranked}, "timings": {},
                           "components": {}})
            return ranked

        def rerank(question, candidates, models):
            self.rerank_calls.append((question, candidates, set(models)))
            return rerank_out
        embedded = (np.array([1.0]), 0.01, None) if embed_ok else (None, 0.01, "APIError")
        index = self.search_index()
        index.bm25 = type("B", (), {"search": staticmethod(lambda *a, **k: ranked)})()   # embedding fallback
        with patch.dict(jb.DEFAULTS, {"rerank": config, "rewrite": None}), \
                patch.object(jb, "current_index", return_value=index), \
                patch.object(jb, "embed_question", return_value=embedded), \
                patch.object(jb, "child_texts", return_value=texts), \
                patch("pipelines.jb.retrieve.search_question", search_question), \
                patch.object(self.rr, "rerank", rerank):
            return jb.run_search(self.QUESTION)

    def reranked(self, order, ok=True, listed=None):
        return {"ok": ok, "order": order, "listed": listed if listed is not None else [p + 1 for p in order[:1]],
                "dropped": [], "seconds": 1.5, "tokens": {"input_tokens": 2500, "output_tokens": 40},
                "error": None if ok else "TimeoutError"}

    def test_off_never_calls_rerank(self):
        result = self.run_search(None)
        self.assertEqual(result["ranked"], self.RANKED)
        self.assertEqual(self.rerank_calls, [])
        self.assertNotIn("rerank", result["record"])
        self.assertNotIn("rerank", result)

    def test_parents_deduped_and_regrouped_in_new_order(self):
        # parents in Hybrid order: P0 (c0, c3), P1 (c1), P2 (c2, c4), P3 (c5); the model puts P2 first, then P3
        result = self.run_search(self.CONFIG, self.reranked([2, 3, 0, 1], listed=[3, 4]))
        _question, candidates, models = self.rerank_calls[0]
        self.assertEqual([c["section"] for c in candidates], ["장 > 부모0", "장 > 부모1", "장 > 부모2", "장 > 부모3"])
        self.assertEqual(models, {"DCP-T730DW"})
        self.assertTrue(candidates[0]["text"].startswith("부모 본문 0"))       # parent_head
        self.assertEqual(len(candidates[0]["text"]), 400)
        self.assertEqual([c["pdf_page"] for c in candidates], [100, 101, 102, 105])   # best chunk's page
        self.assertEqual([i for i, _ in result["ranked"]], [2, 4, 5, 0, 3, 1])
        self.assertEqual(result["ranked"][0], (2, 0.030))                   # Hybrid scores kept
        self.assertEqual(result["signal"]["rrf_top1"], 0.033)               # abstain signal = Hybrid top 1
        log = result["record"]["rerank"]
        self.assertEqual((log["ok"], log["candidates"], log["listed"], log["input"]), (True, 4, [3, 4], "parent_head"))
        self.assertEqual(log["parents_after"], ["P2", "P3", "P0", "P1"])
        self.assertEqual(log["tokens"], {"input_tokens": 2500, "output_tokens": 40})
        self.assertEqual(result["record"]["stages"]["rerank"][0]["chunk_id"], "c2")
        self.assertEqual(result["record"]["stages"]["hybrid"][0]["chunk_id"], "c0")   # before re-ranking
        self.assertIn("rerank", result["record"]["timings_ms"])

    def test_top_n_limits_candidates(self):
        result = self.run_search({**self.CONFIG, "top_n": 2}, self.reranked([1, 0]))
        self.assertEqual(len(self.rerank_calls[0][1]), 2)
        # P1 (c1) then P0 (c0, c3), then the chunks of P2 / P3 in Hybrid order
        self.assertEqual([i for i, _ in result["ranked"]], [1, 0, 3, 2, 5, 4])

    def test_child_input_uses_best_small_chunk(self):
        texts = {f"c{i}": f"작은 청크 {i}" for i in range(6)}
        self.run_search({**self.CONFIG, "input": "child"}, self.reranked([0, 1, 2, 3]), texts=texts)
        self.assertEqual([c["text"] for c in self.rerank_calls[0][1]], ["작은 청크 0", "작은 청크 1", "작은 청크 2", "작은 청크 5"])
        # chunks file differs from the index: falls back to the parent text and says so in the log
        result = self.run_search({**self.CONFIG, "input": "child"}, self.reranked([0, 1, 2, 3]), texts=None)
        self.assertTrue(self.rerank_calls[0][1][0]["text"].startswith("부모 본문 0"))
        self.assertIn("differs", result["record"]["rerank"]["text_source"])

    def test_failed_rerank_keeps_hybrid_order(self):
        result = self.run_search(self.CONFIG, self.reranked([0, 1, 2, 3], ok=False, listed=[]))
        self.assertEqual(result["ranked"], self.RANKED)
        log = result["record"]["rerank"]
        self.assertEqual((log["ok"], log["error"], log["parents_after"]), (False, "TimeoutError", ["P0", "P1", "P2", "P3"]))
        self.assertNotIn("rerank", result["record"]["stages"])
        self.assertEqual(result["rerank"]["tokens"]["input_tokens"], 2500)   # spent tokens still reported

    def test_low_score_and_fallback_skip_the_call(self):
        low = [(i, s / 10) for i, s in self.RANKED]                         # rrf_top1 0.0033 < threshold
        result = self.run_search(self.CONFIG, self.reranked([1, 0]), ranked=low)
        self.assertEqual((self.rerank_calls, result["record"]["rerank"]), ([], {"skipped": "low_score"}))
        result = self.run_search(self.CONFIG, self.reranked([1, 0]), embed_ok=False)
        self.assertEqual((self.rerank_calls, result["record"]["rerank"]), ([], {"skipped": "embedding_fallback"}))

    # ------------------------------------------------------------ answer

    def test_usage_adds_rerank_and_rewrite_tokens(self):
        parents = [parent("A#p10#01", 10, "용지 걸림"), parent("A#p20#01", 20, "드럼 교체")]
        result = fake_result(FakeIndex(parents), [(1, 0.05), (0, 0.04)])
        result["rerank"] = self.reranked([1, 0])
        result["rewrite"] = {"tokens": {"input_tokens": 400, "output_tokens": 60}}
        llm = FakeLLM("최대 150매입니다.", 3000, 80)
        with patch.object(jb, "run_search", return_value=result), patch.object(jb, "write_log"), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            response = jb.answer(self.QUESTION)
        usage = response["usage"]
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]),
                         (5900, 180, 6080))
        self.assertEqual([e["pdf_page"] for e in response["evidence"]], [20, 10])   # evidence follows the new order



class LlmLogTest(unittest.TestCase):
    """LLM call log (pipelines/jb/llm_log.py) written from generate.call()."""

    def setUp(self):
        import tempfile
        from pathlib import Path

        from pipelines.jb import generate as gen
        from pipelines.jb import llm_log

        self.gen, self.llm_log = gen, llm_log
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for target in (patch.object(llm_log, "LOG_DIR", Path(self.tmp.name)),
                       patch.object(gen, "client", lambda: object()),
                       patch.object(gen, "api_name", lambda c=None: "responses"),
                       patch.dict("os.environ", {llm_log.ENV_SWITCH: ""})):
            target.start()
            self.addCleanup(target.stop)
        self.messages = [{"role": "system", "content": "규칙"}, {"role": "user", "content": "질문"}]

    def ok_once(self, *args):
        return "답", {"input_tokens": 120, "output_tokens": 7}, {"input_tokens": 120, "output_tokens": 7,
                                                                 "output_tokens_details": {"reasoning_tokens": 3}}, \
            "gpt-6-luna", "completed"

    def rows(self):
        path = self.llm_log.log_path()
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_off_by_default_writes_nothing(self):
        with patch.object(self.gen, "_once", self.ok_once):
            self.gen.call(self.messages, purpose="generate")
        self.assertEqual(self.rows(), [])

    def test_on_logs_messages_response_and_usage(self):
        token = self.llm_log.CONTEXT.set({"log_id": "L1", "request_id": "R1", "enabled": True})
        self.addCleanup(self.llm_log.CONTEXT.reset, token)
        with patch.object(self.gen, "_once", self.ok_once):
            result = self.gen.call(self.messages, purpose="rerank")
        self.assertEqual(result["text"], "답")
        (row,) = self.rows()
        self.assertEqual((row["log_id"], row["request_id"], row["purpose"]), ("L1", "R1", "rerank"))
        self.assertEqual(row["messages"], self.messages)
        self.assertEqual(row["response_text"], "답")
        self.assertEqual(row["usage"], {"input_tokens": 120, "output_tokens": 7, "total_tokens": 127})
        self.assertEqual(row["raw_usage"]["output_tokens_details"]["reasoning_tokens"], 3)

    def test_env_switch_turns_it_on_without_context(self):
        with patch.dict("os.environ", {self.llm_log.ENV_SWITCH: "on"}), patch.object(self.gen, "_once", self.ok_once):
            self.gen.call(self.messages, purpose="judge")
        (row,) = self.rows()
        self.assertEqual((row["purpose"], row["log_id"]), ("judge", None))

    def test_failed_call_is_logged_with_error_and_reraised(self):
        def boom(*args):
            raise ValueError("bad request sk-abcdef123456")

        token = self.llm_log.CONTEXT.set({"log_id": "L2", "request_id": None, "enabled": True})
        self.addCleanup(self.llm_log.CONTEXT.reset, token)
        with patch.object(self.gen, "_once", boom), self.assertRaises(ValueError):
            self.gen.call(self.messages, purpose="generate")
        (row,) = self.rows()
        self.assertIsNone(row["usage"])
        self.assertIn("ValueError", row["error"])
        self.assertNotIn("sk-abcdef", row["error"])

    def test_context_follows_the_time_limit_threads(self):
        from pipelines.jb import rerank as rr
        from pipelines.jb import rewrite as rw

        token = self.llm_log.CONTEXT.set({"log_id": "L3", "request_id": None, "enabled": True})
        self.addCleanup(self.llm_log.CONTEXT.reset, token)
        with patch.object(self.gen, "_once", self.ok_once):
            rr._call(self.messages, 5)
            rw._call(self.messages, 5)
            rw._call(self.messages, 5, rw.DECOMPOSE_SCHEMA, rw.DECOMPOSE_MAX_OUTPUT_TOKENS)
            jb.call_generate(self.messages, 5)
        rows = self.rows()
        self.assertEqual([r["purpose"] for r in rows], ["rerank", "rewrite", "decompose", "generate"])
        self.assertEqual({r["log_id"] for r in rows}, {"L3"})

    def test_write_failure_does_not_fail_the_call(self):
        token = self.llm_log.CONTEXT.set({"log_id": "L4", "request_id": None, "enabled": True})
        self.addCleanup(self.llm_log.CONTEXT.reset, token)
        with patch.object(self.gen, "_once", self.ok_once), \
                patch.object(self.llm_log, "log_path", side_effect=OSError("disk full")):
            result = self.gen.call(self.messages, purpose="generate")
        self.assertEqual(result["text"], "답")

    def test_llm_log_switch_not_in_answer_cache_hash(self):
        from pipelines.jb import cache

        self.assertEqual(cache.config_hash({**jb.DEFAULTS, "llm_log": True}),
                         cache.config_hash({**jb.DEFAULTS, "llm_log": False}))


class CompoundAnswerPromptTest(unittest.TestCase):
    """Compound Step 4: item list, compound rule and part tags in the answer prompt (no API call)."""

    PARENTS = {"p1": {"text": "예약 팩스는 최대 50건입니다.", "applicable_models": ["MFC-L2805DW"],
                      "section_path": ["팩스", "예약"]},
               "p2": {"text": "재설정하면 예약 팩스가 삭제됩니다.", "applicable_models": ["MFC-L2805DW"],
                      "section_path": ["재설정"]},
               "p3": {"text": "기타", "applicable_models": [], "section_path": ["기타"]}}
    EVIDENCE = [{"parent_chunk_id": "p1", "document_id": "L", "pdf_page": 161},
                {"parent_chunk_id": "p2", "document_id": "L", "pdf_page": 505},
                {"parent_chunk_id": "p3", "document_id": "L", "pdf_page": 9}]
    Q = "예약 팩스 최대 건수와 재설정 시 예약 팩스는?"
    ASKS = ["예약 팩스 최대 건수", "재설정 시 예약 팩스"]
    OWNERS = {"p1": [1], "p2": [2, 1]}

    def build(self, asks=None, owners=None, cite=False):
        from pipelines.jb import generate as gen

        with patch.object(jb, "cite_mode", return_value=cite):
            messages, info = jb.build_messages(self.Q, self.EVIDENCE, self.PARENTS, {"MFC-L2805DW"}, asks, owners)
        return gen, messages[0]["content"], messages[1]["content"], info

    def test_one_part_prompt_unchanged(self):
        _gen, base_system, base_user, base_info = self.build()
        for asks in (None, [], ["예약 팩스 최대 건수"], ["예약 팩스", " "]):
            with self.subTest(asks=asks):
                gen, system, user, info = self.build(asks, self.OWNERS)
                self.assertEqual((system, user), (base_system, base_user))
                self.assertNotIn(gen.PARTS_LABEL, user)
                self.assertNotIn(gen.PROMPT_RULE_COMPOUND, system)
                self.assertNotIn("(항목", user)
                self.assertEqual(info["answer_parts"], 0)
        self.assertTrue(base_user.startswith("[질문 모델] MFC-L2805DW\n\n[근거]\n[근거 1] 문서 L"))

    def test_compound_items_rule_and_tags(self):
        gen, base_system, base_user, _ = self.build()
        _gen, system, user, info = self.build(self.ASKS, self.OWNERS)
        self.assertTrue(user.startswith("[답할 항목] (1) 예약 팩스 최대 건수 (2) 재설정 시 예약 팩스\n\n[질문 모델]"))
        self.assertEqual(user.count(gen.PARTS_LABEL), 1)
        n = len(re.findall(r"^\d+\. ", base_system, re.M))
        self.assertEqual(system, f"{base_system}\n{n + 1}. {gen.PROMPT_RULE_COMPOUND}")
        self.assertIn("모든 항목의 근거가 없을 때만 [NO_ANSWER]", system)
        self.assertIn("[근거 1] (항목 1) 문서 L", user)
        self.assertIn("[근거 2] (항목 2, 1) 문서 L", user)
        self.assertIn("[근거 3] 문서 L", user)             # not owned (e.g. an attached neighbor): no tag
        self.assertEqual(info["answer_parts"], 2)
        self.assertTrue(user.endswith(f"[질문] {self.Q}"))
        # the prompt version string is not changed by the compound rule
        self.assertEqual(info["prompt_version"], jb.PROMPT_VERSION)

    def test_compound_tags_with_cite_labels(self):
        _gen, system, user, _ = self.build(self.ASKS, self.OWNERS, cite=True)
        self.assertIn("[1] (항목 1) 문서 L", user)
        self.assertIn("[2] (항목 2, 1) 문서 L", user)

    def test_config_check_answer_parts(self):
        config = {"min_parents_per_part": 2, "min_pages_per_part": 1}
        self.assertEqual(jb.check_compound({**config, "answer_parts": True}), [])
        self.assertEqual(jb.check_compound({**config, "answer_parts": False}), [])
        self.assertTrue(jb.check_compound({**config, "answer_parts": "on"}))

    def test_one_item_unconfirmed_is_not_refusal(self):
        text = ("(1) 예약 팩스는 최대 50건까지 설정할 수 있습니다.\n"
                "(2) 재설정 시 예약 팩스가 어떻게 되는지는 설명서에서 확인되지 않습니다.")
        for alternative in (False, True):
            with self.subTest(alternative=alternative):
                self.assertFalse(jb.is_refusal(text, self.Q, alternative=alternative))
        self.assertTrue(jb.is_refusal("설명서에서 확인되지 않습니다.", self.Q, alternative=False))


class SeqLLM(FakeLLM):
    """FakeLLM that answers the given texts in turn (the last one repeats)."""

    def __init__(self, texts, input_tokens=3000, output_tokens=100):
        super().__init__(texts[0], input_tokens, output_tokens)
        self.texts = list(texts)

    def __call__(self, messages, **options):
        self.text = self.texts[min(len(self.calls), len(self.texts) - 1)]
        return super().__call__(messages, **options)


class CompoundRetryTest(unittest.TestCase):
    """Compound Step 5: missing-item rule (fixed here) and the one-time retry (no API call)."""

    MISSING = "설명서에서 확인되지 않습니다."
    CONFIG = {"min_parents_per_part": 2, "min_pages_per_part": 1, "answer_parts": True, "retry_missing": True}

    def setUp(self):
        target = patch.object(jb, "LLM_EVIDENCE_K", 8)
        target.start()
        self.addCleanup(target.stop)

    # ------------------------------------------------------------ rule
    def test_number_rule(self):
        for text in (f"1. 예약 팩스는 최대 50건입니다.\n2. {self.MISSING}",
                     f"(1) 예약 팩스는 최대 50건입니다.\n(2) {self.MISSING}",
                     f"- **(1)** 예약 팩스는 최대 50건입니다.\n- **(2)** {self.MISSING}",
                     f"항목 1: 50건입니다.\n항목 2: 재설정 시 예약 팩스는 {self.MISSING}",
                     f"두 항목입니다.\n1. 50건입니다. 메뉴에서 확인합니다.\n2. {self.MISSING}"):   # lead-in dropped
            with self.subTest(text=text):
                self.assertEqual(jb.missing_items(text, 2), ([2], "number"))
        self.assertEqual(jb.missing_items(f"1. {self.MISSING}\n2. B입니다.\n3. C입니다.", 3), ([1], "number"))
        self.assertEqual(jb.missing_items("1. A입니다.\n2. B입니다.", 2), ([], "number"))

    def test_bullet_paragraph_sentence_rules(self):
        bullets = f"- **DCP-T730DW:** 메뉴 > Wi-Fi > 켜기\n  - 하위 설명입니다.\n- **MFC-T930DW:** {self.MISSING}"
        self.assertEqual(jb.missing_items(bullets, 2), ([2], "bullet"))
        self.assertEqual(jb.missing_items(f"{self.MISSING}\n\n유선 LAN은 10Base-T입니다. 100Base-TX도 됩니다.", 2),
                         ([1], "paragraph"))
        self.assertEqual(jb.missing_items(f"최대 50건입니다. {self.MISSING}", 2), ([2], "sentence"))
        # a partly answered item is not missing ("MFC는 있습니다. HL은 확인되지 않습니다.")
        partial = f"1. MFC-L2885DW에는 있습니다. HL-L2464DW는 {self.MISSING}\n2. 10Base-T/100Base-TX입니다."
        self.assertEqual(jb.missing_items(partial, 2), ([], "number"))

    def test_undetermined_and_single(self):
        # procedure steps numbered past the item count, 3 sentences for 2 items: no rule applies
        steps = f"1. 메뉴를 누릅니다.\n2. 설정을 고릅니다.\n3. OK를 누릅니다.\n{self.MISSING}"
        self.assertEqual(jb.missing_items(steps, 2), (None, "undetermined"))
        self.assertEqual(jb.missing_items(f"A입니다. B입니다. {self.MISSING}", 2), (None, "undetermined"))
        self.assertEqual(jb.missing_items("", 2), (None, "undetermined"))
        self.assertEqual(jb.missing_items(self.MISSING, 1), (None, "single"))

    def test_config_check(self):
        base = {"min_parents_per_part": 2, "min_pages_per_part": 1}
        self.assertEqual(jb.check_compound({**base, "retry_missing": True}), [])
        self.assertEqual(jb.check_compound({**base, "retry_missing": False}), [])
        self.assertTrue(jb.check_compound({**base, "retry_missing": "on"}))
        self.assertIsNone(jb.DEFAULTS["compound"])           # off by default (no retry_missing either)

    # ------------------------------------------------------------ answer path
    def answer(self, texts, config=CONFIG, evidence_order="retrieval"):
        part1 = [parent(f"A#p{p}#01", p, f"항목1 {p}") for p in range(10, 25)]
        part2 = [parent(f"A#p{p}#01", p, f"항목2 {p}") for p in range(30, 45)]
        index = FakeIndex(part1 + part2)
        ranked1 = [(i, 0.03 - i * 0.0001) for i in range(15)]
        ranked2 = [(15 + i, 0.03 - i * 0.0001) for i in range(15)]
        picks, owners = jb.round_robin_pick([[f"A#p{p}#01" for p in range(10, 25)],
                                             [f"A#p{p}#01" for p in range(30, 45)]], jb.SEARCH_K, 2)
        pos = {c["chunk_id"]: i for i, c in enumerate(index.chunks)}
        result = fake_result(index, [(pos[pid], 0.03) for pid, _p, _ph in picks])
        result["record"]["compound"] = {}
        result["rewrite"] = {"parts": [{"ask": "가", "query": "가"}, {"ask": "나", "query": "나"}],
                             "tokens": {"input_tokens": 400, "output_tokens": 60}}
        result["compound"] = {"part_ranked": [ranked1, ranked2], "min_pages_per_part": 1,
                              "owners": {pid: sorted(q + 1 for q in owners[pid]) for pid, _p, _ph in picks},
                              "tokens": {"input_tokens": 500, "output_tokens": 50}}
        self.logged = []
        llm = SeqLLM(texts)
        with patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm), \
                patch.dict(jb.DEFAULTS, {"evidence_order": evidence_order, "compound": config}):
            response = jb.answer("가와 나는?")
        return response, llm

    @staticmethod
    def pages(llm, call):
        return [int(p) for p in re.findall(r"PDF (\d+)쪽", llm.calls[call][0][-1]["content"])]

    def test_retry_fills_missing_item(self):
        first, second = f"1. 가는 A입니다.\n2. {self.MISSING}", "1. 가는 A입니다.\n2. 나는 B입니다."
        response, llm = self.answer([first, second])
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(self.pages(llm, 0), [10, 30, 11, 31, 12, 32, 13, 33])
        # part 2's own parents (30-33) replaced by its next 8 (34-41); part 1's stay
        self.assertEqual(self.pages(llm, 1), [10, 11, 12, 13, *range(34, 42)])
        self.assertIn("(항목 2) 문서", llm.calls[1][0][-1]["content"])
        self.assertEqual(response["answer"], second)
        usage = response["usage"]       # rewrite 400/60 + rerank 500/50 + two answer calls 3000/100 each
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (6900, 310))
        retry = self.logged[0]["compound"]["retry"]
        self.assertEqual((retry["tried"], retry["missing"], retry["rule"], retry["result"]),
                         (True, [2], "number", "filled"))
        self.assertEqual(retry["removed_parents"], [f"A#p{p}#01" for p in range(30, 34)])
        self.assertEqual([(a["parent_chunk_id"], a["part"]) for a in retry["added_parents"]][:2],
                         [("A#p34#01", 2), ("A#p35#01", 2)])
        self.assertEqual(len(retry["added_parents"]), jb.RETRY_EXTRA_PARENTS)
        self.assertEqual(retry["missing_after"], [])
        self.assertEqual(retry["second_answer"], second)

    def test_second_answer_still_missing_keeps_first(self):
        first = f"1. 가는 A입니다.\n2. {self.MISSING}"
        response, llm = self.answer([first, f"1. 가는 A2입니다.\n2. 나도 {self.MISSING}"])
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(response["answer"], first)
        self.assertEqual(response["usage"]["input_tokens"], 6900)        # the retry call is still billed
        self.assertEqual(self.logged[0]["compound"]["retry"]["result"], "kept")
        # a second answer that loses the other item is not used either
        response, _ = self.answer([first, f"1. {self.MISSING}\n2. 나는 B입니다."])
        self.assertEqual(response["answer"], first)

    def test_cited_evidence_follows_the_used_answer(self):
        second = "1. 가는 A입니다.\n2. 나는 B입니다.\n근거: [5][1]"   # [5] = page 34 in the retry input
        response, _ = self.answer([f"1. 가는 A입니다.\n2. {self.MISSING}\n근거: [1]", second],
                                  evidence_order="cited_first")
        self.assertEqual([e["pdf_page"] for e in response["evidence"]][:2], [34, 10])
        self.assertLessEqual(len(response["evidence"]), 5)

    def test_no_retry_cases(self):
        first = f"1. 가는 A입니다.\n2. {self.MISSING}"
        for name, texts, config, patches in (
                ("off", [first], {**self.CONFIG, "retry_missing": False}, {}),
                ("unset", [first], {k: v for k, v in self.CONFIG.items() if k != "retry_missing"}, {}),
                ("answered", ["1. 가는 A입니다.\n2. 나는 B입니다."], self.CONFIG, {}),
                ("undetermined", [f"가는 A입니다. 또 C입니다. {self.MISSING}"], self.CONFIG, {}),
                ("budget", [first], self.CONFIG, {"RETRY_MIN_LEFT_S": jb.QUESTION_BUDGET_S + 1})):
            with self.subTest(name), patch.multiple(jb, **patches) if patches else patch.object(jb, "SEARCH_K", 50):
                response, llm = self.answer(texts, config)
                self.assertEqual(len(llm.calls), 1)
                self.assertEqual(response["answer"], texts[0])
                self.assertEqual(response["usage"]["input_tokens"], 3900)
                retry = self.logged[0]["compound"].get("retry")
                if name in ("off", "unset"):
                    self.assertIsNone(retry)
                else:
                    self.assertFalse(retry["tried"])
                    self.assertEqual(retry["skipped"], {"answered": "no_missing_item", "undetermined": "undetermined",
                                                        "budget": "budget"}[name])
        # every item missing: the answer is a refusal (abstains), no retry
        response, llm = self.answer([f"1. {self.MISSING}\n2. {self.MISSING}"])
        self.assertEqual(len(llm.calls), 1)
        self.assertTrue(response["abstained"])


class BrochureSpecTableTest(unittest.TestCase):
    """pipelines.jb.brochure: 가짜 줄 좌표로 사양표 복원 규칙 확인(PDF 없이)."""

    @staticmethod
    def L(text, x0, x1, y0, size=5.0):
        from pipelines.jb.brochure import Line
        return Line(text, x0, y0, x1, y0 + 10, size=size)

    def two_col_page(self):
        L = self.L
        return [
            L("MFC-X1", 180, 220, 100), L("DCP-Y1/DCP-Y2", 370, 430, 100),
            L("기능", 20, 40, 112), L("인쇄", 190, 210, 112), L("복합", 390, 410, 112),
            L("복사 기능", 20, 50, 123),
            L("해상도", 20, 45, 134), L("최대 600 dpi", 280, 320, 134),
            L("복사 속도 (A4/Letter)", 20, 70, 145), L("최대 20 cpm (A4/Letter)", 180, 220, 145),
            L("―", 398, 402, 145),
            L("메모리 전송/", 20, 50, 156), L("용지 부족 수신", 20, 55, 163),
            L("약 2.5 초", 190, 210, 156), L("(ITU-T 테스트 차트)", 180, 220, 163),
            L("-", 398, 402, 159.5),
            L("인쇄 속도 (ESAT)(i)", 20, 70, 175),
            L("최대 16 ipm(흑백)", 180, 220, 175), L("최대 9 ipm", 380, 420, 175),
            L("ii", 420.5, 422, 176, size=2.9),
            L("용지", 20, 35, 186), L("A4*", 290, 310, 186),
            L("(i)", 18, 22, 220, size=3.0), L("ISO/IEC 24734 기준.", 25, 80, 219.5),
            L("ii ISO7779 기준", 18, 60, 230),
        ]

    def build(self, lines):
        from pipelines.jb.brochure import build_page
        return build_page(lines, "BRO-TEST", 1)

    def rows(self, page):
        out = {}
        for r in page["records"]:
            out.setdefault(r["label"], {})["/".join(r["column_models"])] = r
        return out

    def test_column_assignment_and_multi_model_column(self):
        page = self.build(self.two_col_page())
        self.assertEqual(page["columns"], [["MFC-X1"], ["DCP-Y1", "DCP-Y2"]])
        row = self.rows(page)["기능"]
        self.assertEqual(row["MFC-X1"]["value"], "인쇄")
        self.assertEqual(row["DCP-Y1/DCP-Y2"]["value"], "복합")
        self.assertEqual(row["DCP-Y1/DCP-Y2"]["column_models"], ["DCP-Y1", "DCP-Y2"])
        self.assertFalse(row["MFC-X1"]["shared"])

    def test_shared_value_copied_to_spanned_columns(self):
        row = self.rows(self.build(self.two_col_page()))["해상도"]
        self.assertEqual({k: (r["value"], r["shared"]) for k, r in row.items()},
                         {"MFC-X1": ("최대 600 dpi", True), "DCP-Y1/DCP-Y2": ("최대 600 dpi", True)})

    def test_shared_span_prefers_covering_empty_neighbours(self):
        L = self.L
        head = [L("DCP-A1", 90, 110, 100), L("DCP-B1", 190, 210, 100), L("DCP-C1", 290, 310, 100)]
        lines = head + [
            L("공통", 20, 40, 112), L("모두", 190, 210, 112),           # 2열 중심, 이웃 비어 있음 → 1-3열
            L("각각", 20, 40, 123), L("a", 98, 102, 123), L("b", 198, 202, 123), L("c", 298, 302, 123),
            L("둘셋", 20, 40, 134), L("a", 98, 102, 134), L("bc", 240, 260, 134),
        ]
        page = self.build(lines)
        rows = self.rows(page)
        self.assertTrue(all(r["shared"] and r["value"] == "모두" for r in rows["공통"].values()))
        self.assertEqual(len(rows["공통"]), 3)
        self.assertEqual({k: r["value"] for k, r in rows["각각"].items()},
                         {"DCP-A1": "a", "DCP-B1": "b", "DCP-C1": "c"})
        self.assertFalse(any(r["shared"] for r in rows["각각"].values()))
        self.assertEqual({k: (r["value"], r["shared"]) for k, r in rows["둘셋"].items()},
                         {"DCP-A1": ("a", False), "DCP-B1": ("bc", True), "DCP-C1": ("bc", True)})
        boundary = {b["label"]: b for b in page["review"]["boundary"]}
        self.assertEqual(boundary["공통"]["chosen"], (0, 2))
        self.assertIn((1, 1), boundary["공통"]["candidates"])

    def test_dash_becomes_unsupported_and_raw_keeps_symbol(self):
        rows = self.rows(self.build(self.two_col_page()))
        for label, symbol in (("복사 속도 (A4/Letter)", "―"), ("메모리 전송/용지 부족 수신", "-")):
            r = rows[label]["DCP-Y1/DCP-Y2"]
            self.assertEqual((r["value"], r["raw"]), ("미지원", symbol))

    def test_multi_line_label_and_value_merged(self):
        page = self.build(self.two_col_page())
        r = self.rows(page)["메모리 전송/용지 부족 수신"]["MFC-X1"]
        self.assertEqual(r["value"], "약 2.5 초 (ITU-T 테스트 차트)")
        self.assertEqual(r["raw"], "약 2.5 초\n(ITU-T 테스트 차트)")
        merged = [m[2] for m in page["review"]["merged"]]
        self.assertIn("메모리 전송/용지 부족 수신", merged)

    def test_conditions_kept_and_section_titles(self):
        rows = self.rows(self.build(self.two_col_page()))
        r = rows["복사 속도 (A4/Letter)"]["MFC-X1"]
        self.assertEqual(r["value"], "최대 20 cpm (A4/Letter)")
        self.assertEqual(r["section"], "복사 기능")
        self.assertEqual(rows["기능"]["MFC-X1"]["section"], "")
        self.assertNotIn("복사 기능", rows)
        self.assertIn("인쇄 속도 (ESAT)", rows)

    def test_footnotes_attached_or_reported(self):
        page = self.build(self.two_col_page())
        rows = self.rows(page)["인쇄 속도 (ESAT)"]
        self.assertEqual(rows["MFC-X1"]["value"], "최대 16 ipm(흑백) (i: ISO/IEC 24734 기준.)")
        r = rows["DCP-Y1/DCP-Y2"]
        self.assertEqual(r["value"], "최대 9 ipm (i: ISO/IEC 24734 기준.) (ii: ISO7779 기준)")
        self.assertEqual(r["raw"], "최대 9 ipm(ii)")
        self.assertEqual([(f["mark"], f["on"]) for f in r["footnotes"]], [("i", "label"), ("ii", "value")])
        a4 = self.rows(page)["용지"]["MFC-X1"]
        self.assertEqual(a4["value"], "A4*")
        self.assertEqual(a4["footnotes"], [{"mark": "*", "text": None, "page": None, "on": "value"}])
        self.assertEqual(page["review"]["missing"], [("용지", "A4*", "*")])

    def test_footnote_from_other_page_and_join_rules(self):
        from pipelines.jb.brochure import build_page, join_text
        lines = [l for l in self.two_col_page() if l.y0 < 200]
        page = build_page(lines, "BRO-TEST", 2, [(2, {}), (1, {"i": "다른 쪽 설명", "ii": "x"})])
        r = self.rows(page)["인쇄 속도 (ESAT)"]["MFC-X1"]
        self.assertEqual(r["value"], "최대 16 ipm(흑백) (i: 다른 쪽 설명)")
        self.assertEqual(r["footnotes"][0]["page"], 1)
        self.assertEqual(join_text("자동 문서 급", "지대"), "자동 문서 급지대")
        self.assertEqual(join_text("최대 13.0초(흑백) 및", "25.0초(컬러)"), "최대 13.0초(흑백) 및 25.0초(컬러)")
        self.assertEqual(join_text("Photo-", "L(89x127mm)"), "Photo-L(89x127mm)")


class BrochureChunkTest(unittest.TestCase):
    """pipelines.jb.brochure 청크(Step 2): 가짜 레코드·줄로 확인(PDF 없이)."""

    @staticmethod
    def rec(doc, page, section, label, cols, value, shared=False, notes=()):
        return {"document_id": doc, "pdf_page": page, "section": section, "label": label,
                "column_models": cols, "value": value, "raw": value, "shared": shared,
                "footnotes": list(notes)}

    def spec_records(self):
        L, T = "BRO-LASER-L2805", "BRO-INKJET-T830"
        note = {"mark": "iii", "text": "ISO/IEC 19752 기준", "page": 5, "on": "label"}
        return [
            self.rec(L, 5, "팩스 기능", "모뎀 속도", ["MFC-L2805DW"], "33,600 bps"),
            self.rec(L, 5, "팩스 기능", "모뎀 속도", ["HL-L2400D"], "미지원"),
            self.rec(L, 5, "팩스 기능", "전송 속도", ["MFC-L2805DW"],
                     "약 2.5 초 (ITU-T 테스트 차트, 표준 해상도, JBIG)"),
            self.rec(L, 5, "소모품", "토너 출력 매수", ["MFC-L2805DW"], "약 1,200 매 (iii: ISO/IEC 19752 기준)",
                     True, [note]),
            self.rec(L, 5, "소모품", "토너 출력 매수", ["HL-L2400D"], "약 1,200 매 (iii: ISO/IEC 19752 기준)",
                     True, [note]),
            self.rec(T, 7, "팩스 기능", "모뎀 속도", ["DCP-T830DW"], "미지원"),
            self.rec(T, 7, "팩스 기능", "모뎀 속도", ["MFC-T930DW", "MFC-T935DW"], "33,600 bps"),
            self.rec(T, 6, "일반", "메모리", ["DCP-T236"], "64 MB"),
            self.rec(T, 6, "일반", "메모리", ["DCP-T730DW"], "128 MB"),
        ]

    def test_spec_children_parents_and_excluded_columns(self):
        from pipelines.jb.brochure import build_spec_chunks
        from pipelines.jb.chunk import CHUNK_FIELDS
        children, parents, excluded = build_spec_chunks(self.spec_records())
        ids = {c["chunk_id"]: c for c in children}
        fax = ids["BRO-LASER-L2805#p5#fax#MFC-L2805DW"]
        self.assertEqual(fax["text"], "[MFC-L2805DW 제품 브로슈어 사양표] 팩스 기능 — 모뎀 속도: 33,600 bps / "
                         "전송 속도: 약 2.5 초 (ITU-T 테스트 차트, 표준 해상도, JBIG)")
        self.assertEqual(fax["parent_chunk_id"], "BRO-LASER-L2805#p5#fax")
        self.assertEqual(fax["applicable_models"], ["MFC-L2805DW"])
        self.assertEqual(tuple(fax)[:len(CHUNK_FIELDS)], CHUNK_FIELDS)
        t930 = ids["BRO-INKJET-T830#p7#fax#MFC-T930DW"]   # 공유 열: 대상 밖 MFC-T935DW는 이름에서 뺌
        self.assertEqual(t930["applicable_models"], ["MFC-T930DW"])
        self.assertTrue(t930["text"].startswith("[MFC-T930DW 제품 브로슈어 사양표] 팩스 기능 — "))
        self.assertIn("BRO-INKJET-T830#p7#fax#DCP-T830DW", ids)
        # 대상이 아닌 열은 작은 청크·부모 모두에 없다
        all_text = "\n".join(c["text"] for c in children + parents)
        self.assertNotIn("HL-L2400D", all_text)
        self.assertNotIn("DCP-T236", all_text)
        self.assertNotIn("64 MB", all_text)
        self.assertEqual(sorted((e["column_models"][0], e["reason"]) for e in excluded
                                if e["kind"] == "spec_column"),
                         [("DCP-T236", "대상이 아닌 모델 열"), ("HL-L2400D", "대상이 아닌 모델 열")])
        self.assertEqual([(e["pdf_page"], e["column_models"], e["kept"], e["dropped"], e["values"])
                          for e in excluded if e["kind"] == "shared_column_model"],
                         [(7, ["MFC-T930DW", "MFC-T935DW"], ["MFC-T930DW"], ["MFC-T935DW"], [])])
        # 부모 = 대상 열만 담은 Markdown 표, 머리말에 출처
        p = {x["chunk_id"]: x for x in parents}["BRO-INKJET-T830#p7#fax"]
        self.assertTrue(p["text"].startswith("[제품 브로슈어 사양표 · BRO-INKJET-T830 p.7] 팩스 기능"))
        self.assertIn("| 항목 | DCP-T830DW | MFC-T930DW |", p["text"])
        self.assertEqual(p["applicable_models"], ["DCP-T830DW", "MFC-T930DW"])
        self.assertNotIn("MFC-T935DW", all_text)
        self.assertIn("| 모뎀 속도 | 미지원 | 33,600 bps |", p["text"])
        # 공통 값의 조건·각주 보존
        sup = ids["BRO-LASER-L2805#p5#supplies#MFC-L2805DW"]
        self.assertIn("약 1,200 매 (iii: ISO/IEC 19752 기준)", sup["text"])
        self.assertEqual(sup["footnotes"][0]["mark"], "iii")
        main = {x["chunk_id"]: x for x in parents}["BRO-INKJET-T830#p6#general"]
        self.assertEqual(main["applicable_models"], ["DCP-T730DW"])
        ids_all = [c["chunk_id"] for c in children + parents]
        self.assertEqual(len(ids_all), len(set(ids_all)))

    def test_drop_listed_models_only_off_target_with_targets(self):
        from pipelines.jb.brochure import drop_listed_models, target_models
        T = "BRO-INKJET-T830"
        self.assertEqual(target_models(T, ("MFC-T930DW", "MFC-T935DW")), ["MFC-T930DW"])
        self.assertEqual(drop_listed_models(T, "(DCP-T830DW, MFC-T930DW, MFC-T935DW의 경우 블랙 1병 추가 제공)"),
                         ("(DCP-T830DW, MFC-T930DW의 경우 블랙 1병 추가 제공)", ["MFC-T935DW"]))
        self.assertEqual(drop_listed_models(T, "MFC-T935DW/MFC-T930DW 전용"), ("MFC-T930DW 전용", ["MFC-T935DW"]))
        # 대상 모델 없는 나열, DOCS 열에 없는 모델, 단독 이름은 그대로
        for v in ("DCP-T236, DCP-T436W 공통", "MFC-T930DW, MFC-J999DW", "MFC-T935DW 단독"):
            self.assertEqual(drop_listed_models(T, v), (v, []))

    def test_promo_page_notes_sections_and_model_lists(self):
        from pipelines.jb.brochure import PLine, build_promo_page
        H = lambda t, x, y, s=12: PLine(t, x, y, x + 8 * len(t), y + 20, size=s, head=True)
        B = lambda t, x, y, s=9: PLine(t, x, y, x + 6 * len(t), y + 20, size=s)
        lines = [H("자원 절감에 최적화", 45, 100, 20),
                 H("인쇄는 두 배로", 111, 150), B("자동 양면 인쇄*로 최대 50%까지 줄입니다.", 111, 168),
                 B("* A4 전용", 45, 400, 6.5), B("02", 540, 40, 10)]
        children, parent, excluded, review = build_promo_page("BRO-LASER-L2805", 2, lines, [])
        self.assertEqual(len(children), 1)
        c = children[0]
        self.assertEqual(c["title"], "자원 절감에 최적화 > 인쇄는 두 배로")
        self.assertIn("자동 양면 인쇄*로 최대 50%까지", c["text"])
        self.assertTrue(c["text"].endswith("\n* A4 전용"))
        self.assertEqual(c["applicable_models"], ["MFC-L2805DW"])
        self.assertEqual(parent["chunk_id"], "BRO-LASER-L2805#p2")
        self.assertEqual(c["parent_chunk_id"], parent["chunk_id"])
        # 모델별 특징 목록: 대상 모델만 청크, 나머지는 제외. # 설명은 문서 다른 쪽 각주에서 찾음
        lines = [H("DCP-T236", 72, 667, 14), B("150매 표준 용지함", 43, 690, 11),
                 H("DCP-T730DW", 257, 667, 14), B("150매 표준 용지함", 235, 690, 11),
                 H("잉크 세트 제공", 43, 100, 15), B("흑백 7,500매#까지 인쇄", 43, 118, 8)]
        with patch.dict("pipelines.jb.brochure.PHOTO_BADGES", clear=True):  # 배지 검사는 별도 테스트
            children, parent, excluded, review = build_promo_page(
                "BRO-INKJET-T830", 4, lines, [(6, {"#": "모델에 따라 제공 잉크 수량이 다릅니다."})])
        ids = {c["chunk_id"]: c for c in children}
        self.assertEqual(ids["BRO-INKJET-T830#p4#models#DCP-T730DW"]["applicable_models"], ["DCP-T730DW"])
        self.assertNotIn("DCP-T236", parent["text"])
        self.assertEqual([(e["column_models"], e["reason"]) for e in excluded],
                         [(["DCP-T236"], "대상이 아닌 모델 특징 목록")])
        ink = ids["BRO-INKJET-T830#p4#b1"]
        self.assertEqual(ink["applicable_models"], ["DCP-T730DW"])  # 그 쪽에 나온 대상 모델
        self.assertIn("# 모델에 따라 제공 잉크 수량이 다릅니다.", ink["text"])
        self.assertEqual(ink["footnotes"][0]["page"], 6)

    BADGE_LINE = "제품 사진 위 배지: ADF(자동 문서 급지대), Wireless(무선), Duplex(양면 인쇄)"

    def model_list_page(self, models):
        from pipelines.jb.brochure import PLine
        H = lambda t, x, y, s=14: PLine(t, x, y, x + 8 * len(t), y + 20, size=s, head=True)
        B = lambda t, x, y, s=11: PLine(t, x, y, x + 6 * len(t), y + 20, size=s)
        lines = []
        for i, m in enumerate(models):
            x = 43 + 130 * i
            lines += [H(m, x, 667), B("150매 표준 용지함", x, 690)]
        return lines

    def test_photo_badges_on_p4_target_model_features(self):
        from pipelines.jb.brochure import build_promo_page
        targets = ["DCP-T730DW", "DCP-T830DW", "MFC-T930DW"]
        children, parent, excluded, _ = build_promo_page(
            "BRO-INKJET-T830", 4, self.model_list_page(["DCP-T236"] + targets), [])
        ids = {c["chunk_id"]: c for c in children}
        for m in targets:
            with self.subTest(model=m):
                c = ids[f"BRO-INKJET-T830#p4#models#{m}"]
                self.assertTrue(c["text"].endswith("\n150매 표준 용지함\n" + self.BADGE_LINE))
                self.assertEqual(c["embed_text"], c["text"])
        # 대상이 아닌 모델은 제외 목록에 그대로, 배지 없음
        self.assertEqual([e["column_models"] for e in excluded], [["DCP-T236"]])
        self.assertNotIn("배지", excluded[0]["text"])
        # 다른 쪽(같은 모델 목록)에는 배지 없음
        children, _, _, _ = build_promo_page(
            "BRO-INKJET-T830", 2, self.model_list_page(["DCP-T236"] + targets), [])
        self.assertTrue(children)
        self.assertFalse(any(self.BADGE_LINE in c["text"] for c in children))

    def test_photo_badges_missing_model_raises(self):
        from pipelines.jb.brochure import BrochureError, build_promo_page
        with self.assertRaisesRegex(BrochureError, "MFC-T930DW"):
            build_promo_page("BRO-INKJET-T830", 4,
                             self.model_list_page(["DCP-T730DW", "DCP-T830DW"]), [])

    @unittest.skipUnless((jb.DATA_DIR / "BRO-INKJET-T830.pdf").is_file(), "BRO-INKJET-T830.pdf not present")
    def test_photo_badges_real_pdf(self):
        import pymupdf
        from pipelines.jb import brochure
        doc = "BRO-INKJET-T830"
        pdf = pymupdf.open(jb.DATA_DIR / f"{doc}.pdf")
        chunks, excluded = [], []
        for p in brochure.PROMO_PAGES[doc]:
            c, par, ex, _ = brochure.build_promo_page(doc, p, brochure.promo_lines(pdf[p - 1]), [])
            chunks += c + ([par] if par else [])
            excluded += ex
        with_badge = sorted(c["chunk_id"] for c in chunks if self.BADGE_LINE in c["text"])
        want = [f"{doc}#p4#models#{m}" for m in ("DCP-T730DW", "DCP-T830DW", "MFC-T930DW")]
        # 쪽 부모는 자식 text를 모으므로 4쪽 부모에도 들어간다. 그 밖의 청크에는 없음
        self.assertEqual(with_badge, sorted(want + [f"{doc}#p4"]))
        for cid in want:
            c = next(x for x in chunks if x["chunk_id"] == cid)
            self.assertTrue(c["text"].endswith("\n" + self.BADGE_LINE))
            self.assertEqual(c["embed_text"], c["text"])
        p2 = sorted(e["column_models"][0] for e in excluded
                    if e["pdf_page"] == 2 and e["kind"] == "model_features")
        self.assertEqual(p2, ["DCP-T236", "DCP-T436W", "DCP-T536DW"])
        self.assertFalse(any("배지" in e["text"] for e in excluded))

    @unittest.skipUnless((jb.DATA_DIR / "BRO-INKJET-T830.pdf").is_file()
                         and (jb.DATA_DIR / "BRO-LASER-L2805.pdf").is_file(), "brochure PDFs not present")
    def test_shared_column_model_dropped_real_pdf(self):
        """공유 열 MFC-T930DW/MFC-T935DW: 대상 밖 MFC-T935DW 이름만 빠지고 값·다른 열은 그대로."""
        from pipelines.jb import brochure
        T = "BRO-INKJET-T830"
        pages = brochure.convert()
        records = [r for pg in pages for r in pg["records"]]
        children, parents, excluded, _ = brochure.build_chunks(records, pages)
        # (a) 어느 청크의 text·applicable_models에도 MFC-T935DW 없음
        for c in children + parents:
            with self.subTest(chunk=c["chunk_id"]):
                self.assertNotIn("MFC-T935DW", c["text"])
                self.assertNotIn("MFC-T935DW", c["embed_text"])
                self.assertNotIn("MFC-T935DW", c["applicable_models"] + c["raw_models"])
                self.assertNotIn("MFC-T935DW", c["chunk_id"])
        # 이름 제거 전 출력 = MFC-T935DW도 대상으로 두고 만든 사양표 청크
        with patch.dict(brochure.TARGETS, {T: brochure.TARGETS[T] + ["MFC-T935DW"]}):
            before, _, _ = brochure.build_spec_chunks(brochure.apply_cell_notes(records))
        before = {c["chunk_id"]: c["text"] for c in before}
        after = {c["chunk_id"]: c["text"] for c in children if c["content_kind"] == "spec"}
        self.assertEqual(len(before), len(after))
        strip = lambda s: s.replace("MFC-T930DW/MFC-T935DW", "MFC-T930DW").replace(", MFC-T935DW", "")
        # (b) MFC-T930DW 7쪽 청크: 이름만 빼고 원래와 같음
        t930 = sorted(k for k in after if k.startswith(f"{T}#p7#") and k.endswith("#MFC-T930DW"))
        self.assertEqual(len(t930), 11)
        for cid in t930:
            with self.subTest(chunk=cid):
                old = before[cid.replace("#MFC-T930DW", "#MFC-T930DW/MFC-T935DW")]
                self.assertIn("MFC-T930DW/MFC-T935DW 제품 브로슈어 사양표", old)
                self.assertEqual(after[cid], strip(old))
        t930_text = "\n".join(after[k] for k in t930)
        for v in ("그룹 다이얼: 최대 6개 그룹", "9.7kg", "(DCP-T830DW, MFC-T930DW의 경우 블랙 1병 추가 제공)"):
            self.assertIn(v, t930_text)
        # (c) 다른 열 청크(DCP-T830DW, p6 DCP-T730DW, 레이저 MFC-L2805DW)는 그대로.
        #     단 DCP-T830DW 소모품 값의 같은 나열 문구에서도 MFC-T935DW만 빠진다
        others = [k for k in after if k not in t930]
        for cid in others:
            with self.subTest(chunk=cid):
                if cid == f"{T}#p7#supplies#DCP-T830DW":
                    self.assertIn(", MFC-T935DW의 경우", before[cid])
                    self.assertEqual(after[cid], strip(before[cid]))
                else:
                    self.assertEqual(after[cid], before[cid])
        # 기록: excluded kind "shared_column_model", 원래 값은 raw_value에
        shared = sorted((e["column_models"], e["kept"], e["dropped"], len(e["values"]))
                        for e in excluded if e["kind"] == "shared_column_model")
        self.assertEqual(shared, [(["DCP-T830DW"], ["DCP-T830DW"], ["MFC-T935DW"], 1),
                                  (["MFC-T930DW", "MFC-T935DW"], ["MFC-T930DW"], ["MFC-T935DW"], 1)])
        for e in excluded:
            if e["kind"] == "shared_column_model":
                self.assertEqual((e["document_id"], e["pdf_page"]), (T, 7))
                self.assertIn(", MFC-T935DW의 경우", e["values"][0]["raw_value"])
        # spec_rows 레코드 자체(값·raw)는 바뀌지 않음
        self.assertTrue(any("MFC-T935DW의 경우" in r["value"] for r in records))

    @unittest.skipUnless((jb.DATA_DIR / "BRO-INKJET-T830.pdf").is_file()
                         and (jb.DATA_DIR / "BRO-LASER-L2805.pdf").is_file(), "brochure PDFs not present")
    def test_cell_notes_real_pdf(self):
        """CELL_NOTES: MFC-T930DW 7쪽 팩스 칸에만 설명이 붙고, 키 불일치는 BrochureError, 다른 칸은 그대로."""
        from pipelines.jb import brochure
        T = "BRO-INKJET-T830"
        pages = brochure.convert()
        records = [r for pg in pages for r in pg["records"]]
        children, _, _, _ = brochure.build_chunks(records, pages)
        after = {c["chunk_id"]: c["text"] for c in children if c["content_kind"] == "spec"}
        before = {c["chunk_id"]: c["text"] for c in brochure.build_spec_chunks(records)[0]}
        old, new = "A4, LTR, LEGAL(ADF 사용 시)", "A4, LTR, LEGAL(ADF 사용 시) [ADF 사용 시 조건은 LEGAL에만 표기됨]"
        # (a) 설명이 붙은 청크는 MFC-T930DW 7쪽 팩스 청크 하나
        changed = sorted(k for k in after if after[k] != before[k])
        self.assertEqual(len(changed), 1)
        cid = changed[0]
        self.assertTrue(cid.startswith(f"{T}#p7#") and cid.endswith("#MFC-T930DW"), cid)
        self.assertIn(f"최대 팩스 크기: {new}", after[cid])
        self.assertEqual(after[cid], before[cid].replace(f"최대 팩스 크기: {old}", f"최대 팩스 크기: {new}"))
        # (c) DCP-T830DW 팩스 청크는 "미지원" 그대로
        fax830 = cid.replace("#MFC-T930DW", "#DCP-T830DW")
        self.assertIn("최대 팩스 크기: 미지원", after[fax830])
        self.assertEqual(after[fax830], before[fax830])
        # 원래 값은 raw_value에, 입력 레코드는 불변
        noted = [r for r in brochure.apply_cell_notes(records) if "raw_value" in r]
        self.assertEqual([(r["label"], r["raw_value"], r["value"]) for r in noted],
                         [("최대 팩스 크기", old, new)])
        self.assertFalse(any(r["value"] == new for r in records))
        # (b) 키 불일치(값이 PDF에서 바뀜) → BrochureError
        bad = {(T, 7, "최대 팩스 크기", "A4, LTR(ADF 사용 시)"): "x"}
        with patch.dict(brochure.CELL_NOTES, bad, clear=True):
            with self.assertRaisesRegex(brochure.BrochureError, "CELL_NOTES"):
                brochure.build_chunks(records, pages)

    def test_cell_notes_unit(self):
        from pipelines.jb.brochure import BrochureError, apply_cell_notes
        rec = lambda lb, v: {"document_id": "D", "pdf_page": 7, "label": lb, "value": v}
        rows = [rec("팩스", "A, B(조건)"), rec("다른", "A, B(조건)")]
        out = apply_cell_notes(rows, {("D", 7, "팩스", "A, B(조건)"): "A, B(조건) [B에만]"})
        self.assertEqual([r["value"] for r in out], ["A, B(조건) [B에만]", "A, B(조건)"])
        self.assertEqual(out[0]["raw_value"], "A, B(조건)")
        self.assertNotIn("raw_value", out[1])
        self.assertEqual(rows[0]["value"], "A, B(조건)")
        with self.assertRaises(BrochureError):
            apply_cell_notes(rows, {("D", 7, "팩스", "A, B"): "x"})

    def test_cover_tags_all_targets_and_plus_after_paper_size(self):
        from pipelines.jb.brochure import PLine, build_promo_page
        H = lambda t, x, y, s=15: PLine(t, x, y, x + 8 * len(t), y + 20, size=s, head=True)
        B = lambda t, x, y, s=8: PLine(t, x, y, x + 6 * len(t), y + 20, size=s)
        notes = [(6, {"#": "모델에 따라 제공 잉크 수량이 다릅니다.", "+": "일부 모델만 해당"})]
        # 표지: 그림 아래 모델명(DCP-T730DW)이 있어도 대상 3종 모두로 태그
        cover = [H("대용량 작업도 확실하게 인쇄", 176, 72, 42), B("흑백 7,500매#", 410, 704, 18),
                 B("DCP-T730DW", 182, 483, 9)]
        children, parent, _, review = build_promo_page("BRO-INKJET-T830", 1, cover, notes)
        self.assertEqual(children[0]["applicable_models"], ["DCP-T730DW", "DCP-T830DW", "MFC-T930DW"])
        self.assertIn("# 모델에 따라 제공 잉크 수량이 다릅니다.", children[0]["text"])
        # A5+, A6+의 +는 각주 표시
        page = [H("다양한 크기의 출력물", 330, 43), B("A4, A5+, A6+, LTR, 포토 크기로 구현", 329, 70)]
        children, _, _, review = build_promo_page("BRO-INKJET-T830", 5, page, notes)
        self.assertTrue(children[0]["text"].endswith("\n+ 일부 모델만 해당"))
        self.assertEqual([f["mark"] for f in children[0]["footnotes"]], ["+"])
        self.assertFalse(any("불확실" in r for r in review))

    def test_other_page_contact_and_exclusions(self):
        from pipelines.jb.brochure import build_other_page
        blocks = ["브라더인터내셔널코리아(주) 서울특별시 강남구 Tel: 02-572-4350 브라더 고객센터: 1577-3340",
                  "가정용부터 비즈니스용까지 다양한 템플릿을 무료로 다운로드 받아보세요.",
                  "이 자료에 언급된 Microsoft 제품은 Microsoft Corporation의 등록 상표입니다.",
                  "브라더는 정품 브라더 소모품 사용을 권장합니다. 서비스 비용이 청구될 수 있습니다.",
                  "2020년 2월, UN 글로벌 콤팩트 가입", "시"]
        children, parent, excluded, review = build_other_page("BRO-INKJET-T830", 8, blocks)
        self.assertEqual([c["chunk_id"] for c in children], ["BRO-INKJET-T830#p8#contact"])
        self.assertIn("1577-3340", children[0]["text"])
        self.assertEqual(children[0]["applicable_models"], ["DCP-T730DW", "DCP-T830DW", "MFC-T930DW"])
        self.assertEqual([e["reason"] for e in excluded],
                         ["템플릿 안내", "상표", "면책", "환경 활동 소개", "조각"])
        self.assertNotIn("상표", parent["text"])


class BrochureRegistrationTest(unittest.TestCase):
    """Brochure Step 3: document labels, announced hashes, brochure-only models out of scope."""

    def test_labels_and_hashes_registered(self):
        from pipelines.jb import brochure

        self.assertEqual(jb.MANUAL_LABELS["BRO-LASER-L2805"], "레이저 제품 브로슈어")
        self.assertEqual(jb.MANUAL_LABELS["BRO-INKJET-T830"], "잉크젯 제품 브로슈어")
        self.assertEqual(jb.BROCHURES, {doc: spec["sha256"] for doc, spec in brochure.DOCS.items()})

    def test_check_pdfs_stops_on_brochure_hash(self):
        known = {**jb.MANUALS, **jb.QSGS, **jb.BROCHURES}

        def digest(path, bad=None):
            stem = jb.Path(path).stem
            return "0" * 64 if stem == bad else known[stem]

        with patch.object(jb, "sha256_file", side_effect=digest):
            jb.check_pdfs(jb.DATA_DIR)                       # all announced values -> passes
        for doc in jb.BROCHURES:
            with self.subTest(doc=doc), \
                    patch.object(jb, "sha256_file", side_effect=lambda p, d=doc: digest(p, d)):
                with self.assertRaisesRegex(ValueError, f"{doc}.pdf: SHA-256 differs"):
                    jb.check_pdfs(jb.DATA_DIR)

    @unittest.skipUnless((jb.DATA_DIR / "BRO-LASER-L2805.pdf").is_file()
                         and (jb.DATA_DIR / "BRO-INKJET-T830.pdf").is_file(), "brochure PDFs not present")
    def test_brochure_pdfs_match_announced_hash(self):
        for doc, digest in jb.BROCHURES.items():
            self.assertEqual(jb.sha256_file(jb.DATA_DIR / f"{doc}.pdf"), digest)

    def test_catalog_brochure_models(self):
        from pipelines.jb import models

        catalog = models.load_catalog()
        for code, doc, family in (("DCP-T236", "BRO-INKJET-T830", "inkjet"), ("DCP-T436W", "BRO-INKJET-T830", "inkjet"),
                                  ("HL-L2400D", "BRO-LASER-L2805", "laser")):
            with self.subTest(code=code):
                attrs = catalog[code]
                self.assertEqual((attrs["family"], attrs["in_scope"], attrs["manual"], attrs["brochure"]),
                                 (family, False, None, doc))
        # in-scope models unchanged: still the 10 manual targets, no brochure key
        self.assertEqual(len(models.targets()), 10)
        self.assertTrue(all("brochure" not in catalog[c] and catalog[c]["manual"] for c in models.targets()))
        self.assertFalse(catalog["DCP-T536DW"]["in_scope"])
        self.assertFalse(catalog["MFC-T935DW"]["in_scope"])
        with self.assertRaises(models.CatalogError):
            models.check_catalog({"DCP-T236": {**catalog["DCP-T236"], "brochure": "MAN-INKJET-CVT830"}})

    def test_brochure_only_models_abstain_out_of_scope(self):
        from pipelines.jb import retrieve

        cases = [
            ("DCP-T236 메모리 용량은?", set(), {"DCP-T236"}, "out_of_scope"),
            ("DCP-T436W 무선 지원 여부", set(), {"DCP-T436W"}, "out_of_scope"),
            ("HL-L2400D 토너 출력 매수", set(), {"HL-L2400D"}, "out_of_scope"),
            ("브로슈어에서 HL-L2400D와 MFC-L2805DW 인쇄 속도", {"MFC-L2805DW"}, {"HL-L2400D"}, None),
        ]
        for question, targets, others, reason in cases:
            with self.subTest(question=question):
                t, o = retrieve.question_models(question)
                result = {"targets": t, "others": o, "unknown": retrieve.question_unknown_models(question),
                          "ranked": [(0, 1.0)], "signal": {jb.ABSTAIN_SIGNAL: 1.0}}
                self.assertEqual((t, o, jb.abstain_reason(result)), (targets, others, reason))

    def test_out_of_scope_answer_never_searches(self):
        index = FakeIndex([parent("P0", 10, "제목")])
        index.meta = {"index_run_id": "run-a", "config": {"hybrid": {}, "embedding": {"model": "m"}}}
        index.retriever = "hybrid"
        with patch.object(jb, "current_index", return_value=index), \
                patch.object(jb, "embed_question", side_effect=AssertionError("no search expected")):
            result = jb.run_search("HL-L2400D 토너 출력 매수는?")
        self.assertEqual(result["ranked"], [])
        self.assertEqual(jb.abstain_reason(result), "out_of_scope")


class DocHintTest(unittest.TestCase):
    """DEFAULTS["doc_hint"]: question naming a source moves that source's candidates up (fake index)."""

    DOCS = ["MAN-INKJET-CVT830", "QSG-INKJET-CVT830", "BRO-INKJET-T830", "MAN-INKJET-CVT830", "BRO-INKJET-T830"]
    RANKED = [(0, 0.033), (1, 0.032), (3, 0.031), (2, 0.030), (4, 0.016)]

    def index(self):
        import types

        chunks = [{"chunk_id": f"c{i}", "document_id": doc, "parent_chunk_id": f"P{i}", "title": "t",
                   "section_path": ["s"], "pdf_page_start": 1 + i, "pdf_page_end": 1 + i,
                   "applicable_models": ["DCP-T730DW"]} for i, doc in enumerate(self.DOCS)]
        index = types.SimpleNamespace(
            chunks=chunks, parents={c["parent_chunk_id"]: {**c, "chunk_id": c["parent_chunk_id"], "text": "본문"}
                                    for c in chunks},
            retriever="hybrid", hybrid=types.SimpleNamespace(k_rrf=60), multi_model="union",
            meta={"index_run_id": "run-a", "chunks_sha256": "sha-a",
                  "config": {"hybrid": {}, "embedding": {"model": "m", "key": "openai"}}})
        index.bm25 = type("B", (), {"search": staticmethod(lambda *a, **k: list(self.RANKED))})()
        return index

    def run_search(self, question, config, embed_ok=True):
        import numpy as np

        def search_question(retriever, text, chunks, parents, targets, k, vector, multi_model, detail,
                            bm25_query=None):
            self.assertEqual(targets, {"DCP-T730DW"})             # model filter untouched by the hint
            ranked = list(self.RANKED)
            detail.update({"stages": {"bm25": ranked, "vector": ranked, "hybrid": ranked}, "timings": {},
                           "components": {}})
            return ranked

        embedded = (np.array([1.0]), 0.01, None) if embed_ok else (None, 0.01, "APIError")
        with patch.dict(jb.DEFAULTS, {"doc_hint": config, "rerank": None, "rewrite": None, "compound": None}), \
                patch.object(jb, "current_index", return_value=self.index()), \
                patch.object(jb, "embed_question", return_value=embedded), \
                patch("pipelines.jb.retrieve.search_question", search_question):
            return jb.run_search(question)

    def order(self, result):
        return [f"c{i}" for i, _ in result["ranked"]]

    def test_default_off(self):
        self.assertIsNone(jb.DEFAULTS["doc_hint"])
        self.assertEqual(jb.check_doc_hint(None), [])
        self.assertEqual(jb.check_doc_hint({"brochure": True}), [])
        self.assertTrue(jb.check_doc_hint({"brochure": "yes"}))
        self.assertTrue(jb.check_doc_hint({"manual": True}))
        result = self.run_search("브로슈어 기준 DCP-T730DW 인쇄 속도", None)
        self.assertEqual(result["ranked"], self.RANKED)
        self.assertNotIn("doc_hint", result["record"])

    def test_brochure_words_move_brochure_up(self):
        for word in ("브로슈어", "브로셔", "카탈로그", "제품 소개서"):
            with self.subTest(word=word):
                result = self.run_search(f"{word} 기준 DCP-T730DW 인쇄 속도", {"brochure": True})
                # c2 0.030 + 1/61 -> first; c4 0.016 + 1/61 = 0.0324 passes c1 / c3 but not c0 0.033
                self.assertEqual(self.order(result), ["c2", "c0", "c4", "c1", "c3"])
                self.assertAlmostEqual(result["ranked"][0][1], 0.030 + jb.DOC_HINT_BONUS)
                self.assertEqual(result["signal"]["rrf_top1"], 0.033)   # abstain signal before the bonus
                log = result["record"]["doc_hint"]
                self.assertEqual((log["applied"], log["sources"], log["documents"]),
                                 (True, ["brochure"], ["BRO-INKJET-T830"]))
                self.assertEqual(log["moved"], ["c2", "c4"])
                self.assertEqual(result["record"]["stages"]["before_doc_hint"][0]["chunk_id"], "c0")

    def test_manual_words_move_manual_up(self):
        for word in ("설명서", "사용자 가이드", "매뉴얼"):
            with self.subTest(word=word):
                result = self.run_search(f"{word}에 나온 DCP-T730DW 인쇄 속도", {"brochure": True})
                self.assertEqual(self.order(result), ["c0", "c3", "c1", "c2", "c4"])
                log = result["record"]["doc_hint"]
                self.assertEqual((log["applied"], log["sources"], log["documents"]),
                                 (True, ["manual"], ["MAN-INKJET-CVT830"]))

    def test_no_hint_words_or_fallback_keep_order(self):
        result = self.run_search("DCP-T730DW 인쇄 속도", {"brochure": True})
        self.assertEqual(result["ranked"], self.RANKED)
        self.assertEqual((result["record"]["doc_hint"]["applied"], result["record"]["doc_hint"]["reason"]),
                         (False, "no_hint_words"))
        result = self.run_search("브로슈어 DCP-T730DW 인쇄 속도", {"brochure": True}, embed_ok=False)
        self.assertEqual(result["ranked"], self.RANKED)
        self.assertEqual(result["record"]["doc_hint"]["reason"], "embedding_fallback")

    def test_no_candidate_of_named_source(self):
        record = {"stages": {}}
        chunks = [{"chunk_id": "c0", "document_id": "MAN-INKJET-CVT830"}]
        self.assertEqual(jb.apply_doc_hint("브로슈어 사양", [(0, 0.03)], chunks, {"brochure": True}, record),
                         [(0, 0.03)])
        self.assertEqual(record["doc_hint"]["reason"], "no_candidates_of_source")


class BrochureMergedChunkingTests(unittest.TestCase):
    """Brochure Step 4: chunking "Dp_qsg_bro" = Dp_qsg files + brochure chunk files (bytes unchanged)."""

    def test_chunkings_and_defaults(self):
        self.assertEqual(jb.DEFAULTS["chunking"], "Dp_qsg_bro")                  # 11/27: brochures in
        self.assertEqual((jb.CHUNKS_FILE, jb.PARENTS_FILE), jb.CHUNKINGS["Dp_qsg_bro"])
        self.assertEqual([p.name for p in jb.chunking_files("Dp_qsg_bro")],
                         ["chunks_Dp_qsg_bro.jsonl", "chunks_B_qsg_bro.jsonl"])
        with self.assertRaises(ValueError):
            jb.chunking_files("nope")
        jb.check_defaults()

    def test_check_defaults_accepts_bro_and_rejects_unknown(self):
        files = jb.CHUNKINGS["Dp_qsg_bro"]
        with patch.object(jb, "CHUNKING", "Dp_qsg_bro"), patch.object(jb, "CHUNKS_FILE", files[0]), \
                patch.object(jb, "PARENTS_FILE", files[1]):
            jb.check_defaults()
        old = jb.CHUNKINGS["Dp_qsg"]
        with patch.object(jb, "CHUNKING", "Dp_qsg_bro"), patch.object(jb, "CHUNKS_FILE", old[0]), \
                patch.object(jb, "PARENTS_FILE", old[1]):  # files still the Dp_qsg pair
            with self.assertRaisesRegex(ValueError, "Dp_qsg_bro"):
                jb.check_defaults()
        with patch.object(jb, "CHUNKING", "Dx"):
            with self.assertRaisesRegex(ValueError, "not in"):
                jb.check_defaults()

    def test_index_files_follow_index_chunking(self):
        index = FakeIndex([])
        self.assertEqual(jb.index_files(index), (jb.CHUNKS_FILE, jb.PARENTS_FILE))
        index.meta = {"config": {"chunking": "Dp_qsg_bro"}}
        self.assertEqual(jb.index_files(index), jb.CHUNKINGS["Dp_qsg_bro"])
        index.meta = {"config": {"chunking": "unknown"}}
        self.assertEqual(jb.index_files(index), (jb.CHUNKS_FILE, jb.PARENTS_FILE))

    def test_merge_files_copies_bytes_and_rejects_duplicates(self):
        import tempfile
        from pathlib import Path

        from pipelines.jb import brochure

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            base = b'{"chunk_id": "a",  "text": "x"}\n{"chunk_id": "b"}\n'  # odd spacing must survive
            extra = '{"chunk_id": "BRO-1", "text": "브로슈어"}\n'.encode("utf-8")
            (tmp / "base.jsonl").write_bytes(base)
            (tmp / "extra.jsonl").write_bytes(extra)
            counts = brochure.merge_files(tmp / "base.jsonl", tmp / "extra.jsonl", tmp / "out.jsonl")
            self.assertEqual(counts, (2, 1))
            self.assertEqual((tmp / "out.jsonl").read_bytes(), base + extra)
            (tmp / "dup.jsonl").write_bytes(b'{"chunk_id": "a"}\n')
            with self.assertRaisesRegex(brochure.BrochureError, "duplicate"):
                brochure.merge_files(tmp / "base.jsonl", tmp / "dup.jsonl", tmp / "out2.jsonl")
            self.assertFalse((tmp / "out2.jsonl").exists())
            (tmp / "nonl.jsonl").write_bytes(b'{"chunk_id": "c"}')
            with self.assertRaisesRegex(brochure.BrochureError, "newline"):
                brochure.merge_files(tmp / "base.jsonl", tmp / "nonl.jsonl", tmp / "out3.jsonl")

    def test_merged_artifacts_are_base_plus_brochure(self):
        from pipelines.jb import brochure

        for name, (base, extra) in brochure.MERGED.items():
            merged = brochure.OUT_DIR / name
            if not merged.is_file():
                self.skipTest(f"{name} not generated (python -m pipelines.jb.brochure --merge-only)")
            self.assertEqual(merged.read_bytes(), base.read_bytes() + (brochure.OUT_DIR / extra).read_bytes())

    def test_load_or_build_reuses_base_cache_and_embeds_only_new(self):
        import tempfile
        from pathlib import Path

        import numpy as np

        from pipelines.jb import embed as emb

        class Embedder:
            name, dim, usd_per_1m, input_format = "fake", 2, 0.02, None

            def __init__(self):
                self.calls, self.last_tokens = [], 0

            def embed_documents(self, texts):
                self.calls.append(list(texts))
                self.last_tokens = 10 * len(texts)
                return np.array([[float(len(t)), 1.0] for t in texts], dtype=np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            base_chunks = [{"chunk_id": "a", "embed_text": "aa"}, {"chunk_id": "b", "embed_text": "bb"}]
            base_path = tmp / "base.jsonl"
            base_path.write_text("".join(json.dumps(c) + "\n" for c in base_chunks), encoding="utf-8")
            embedder = Embedder()
            base_matrix, _meta, built = emb.load_or_build(embedder, base_chunks, base_path, "Dp_qsg", cache_dir=tmp)
            self.assertTrue(built)
            # b's text changed -> re-embedded; c is new; a is copied from the base cache
            chunks = [{"chunk_id": "a", "embed_text": "aa"}, {"chunk_id": "b", "embed_text": "bbb"},
                      {"chunk_id": "c", "embed_text": "c"}]
            path = tmp / "merged.jsonl"
            path.write_text("".join(json.dumps(c) + "\n" for c in chunks), encoding="utf-8")
            reuse = {"chunking": "Dp_qsg", "chunks_path": base_path, "chunks": base_chunks}
            matrix, meta, built = emb.load_or_build(embedder, chunks, path, "Dp_qsg_bro", cache_dir=tmp, reuse=reuse)
            self.assertTrue(built)
            self.assertEqual(embedder.calls[-1], ["bbb", "c"])
            self.assertEqual(meta["reused"], {"from": "Dp_qsg", "count": 1, "embedded": 2})
            self.assertEqual(meta["tokens"], 20)
            np.testing.assert_array_equal(matrix[0], base_matrix[0])
            self.assertEqual(matrix[1].tolist(), [3.0, 1.0])
            # second call: own cache hit, nothing embedded
            _m, _meta, built = emb.load_or_build(embedder, chunks, path, "Dp_qsg_bro", cache_dir=tmp, reuse=reuse)
            self.assertFalse(built)
            self.assertEqual(len(embedder.calls), 2)
            # base cache stale (base file changed) -> no reuse, everything embedded
            base_path.write_text(base_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            for p in emb.cache_paths("fake", "Dp_qsg_bro", tmp):
                p.unlink()
            _m, meta, _b = emb.load_or_build(embedder, chunks, path, "Dp_qsg_bro", cache_dir=tmp, reuse=reuse)
            self.assertNotIn("reused", meta)
            self.assertEqual(embedder.calls[-1], ["aa", "bbb", "c"])

    def test_chunk_view_reads_chosen_chunking(self):
        from pipelines.jb import chunk_view

        files = jb.CHUNKINGS["Dp_qsg_bro"]
        if not all(p.is_file() for p in files):
            self.skipTest("Dp_qsg_bro files not generated")
        import io
        from contextlib import redirect_stdout

        out = io.StringIO()
        with redirect_stdout(out):
            chunk_view.main(["--chunking", "Dp_qsg_bro", "--stats"])
        self.assertIn("chunks_Dp_qsg_bro.jsonl", out.getvalue())
        self.assertIn("BRO-INKJET-T830", out.getvalue())


class LeadRefusalTest(unittest.TestCase):
    """Stage-5 WP2: candidate 2 (lead_refusal), candidate 3 (rerank_max gate), candidate 1 (prompt v7)."""

    def test_refusal_then_related_info_is_refusal(self):   # EXP-087
        question = "DCP-T730DW에서 카카오톡으로 받은 사진을 앱에서 바로 인쇄하는 공식 기능이 있나요?"
        answer = ("설명서에는 카카오톡에서 받은 사진을 카카오톡 앱에서 바로 인쇄할 수 있는지는 확인되지 않습니다. "
                  "다만 DCP-T730DW는 AirPrint를 지원하며, Apple 기기에서 사진 등을 무선으로 인쇄할 수 있습니다.")
        self.assertTrue(jb.lead_refusal(answer, question))
        self.assertFalse(jb.is_refusal(answer, question, alternative=True))   # the older rule misses it

    def test_answer_first_sentence_is_kept(self):           # EXP-023, portal-20
        self.assertFalse(jb.lead_refusal("- MFC-T930DW: 최대 6개까지 만들 수 있습니다.\n"
                                         "- DCP-T835DW: 설명서에서 확인되지 않습니다.",
                                         "MFC-T930DW와 DCP-T835DW에서 팩스 그룹은 각각 몇 개까지 만들 수 있나요?"))
        self.assertFalse(jb.lead_refusal("전화선(LINE) 단자가 있는 모델은 MFC-L2885DW입니다. HL-L2464DW의 LINE 단자 "
                                         "여부는 확인되지 않습니다.", "HL-L2464DW와 MFC-L2885DW 중 LINE 단자는?"))

    def test_refusal_then_other_ask_answered_is_kept(self):
        question = "A 용지함 용량과 B 트레이 무게는?"
        self.assertFalse(jb.lead_refusal("A 용지함 용량은 확인되지 않습니다. 트레이 무게는 2kg입니다.", question))

    def test_refusal_then_question_number_is_kept(self):
        self.assertFalse(jb.lead_refusal("정확한 값은 확인되지 않습니다. 80 g/m² 용지는 50매입니다.",
                                         "80 g/m² 용지를 몇 장 넣을 수 있나요?"))

    def test_all_refusal_and_plain_answer(self):
        self.assertTrue(jb.lead_refusal("설명서에서 확인되지 않습니다.", "토너 페이지 수는?"))
        self.assertFalse(jb.lead_refusal("토너 페이지 수는 1,200매입니다.", "토너 페이지 수는?"))
        self.assertFalse(jb.lead_refusal("", "토너 페이지 수는?"))

    def test_rerank_gate(self):
        self.assertFalse(jb.lead_refusal_applies(False, {}))
        self.assertTrue(jb.lead_refusal_applies(True, {}))
        gate = {"rerank_max": 0.5}
        self.assertTrue(jb.lead_refusal_applies(gate, {"rerank": {"top_score": 0.1}}))
        self.assertFalse(jb.lead_refusal_applies(gate, {"rerank": {"top_score": 0.9}}))
        self.assertFalse(jb.lead_refusal_applies(gate, {}))                       # no score -> not applied

    def test_default_off(self):
        self.assertFalse(jb.DEFAULTS["abstain"]["lead_refusal"])
        self.assertEqual(jb.DEFAULTS["prompt_version"], "v6")

    def test_prompt_v7_is_v6_plus_rule_10(self):
        from pipelines.jb import generate as gen

        v6, v7 = gen.answer_prompt("", "v6"), gen.answer_prompt("", "v7")
        self.assertTrue(v7.startswith(v6))
        self.assertIn("\n10. ", v7)
        self.assertIn("[NO_ANSWER]만", v7[len(v6):])
        self.assertIn(gen.CITE_LABEL + ": [2][7]", gen.answer_prompt("", "v7", cite=True))

    RULE10_V8 = ("10. 사양 값에 기준·조건(예: ISO/IEC 기준, '일부 모델만 해당', 'ADF 사용 시', 측정 조건)이 붙어 "
                 "있으면 값과 함께 그 조건도 근거 그대로 쓰세요. 각주가 여러 내용을 담으면 질문이 묻는 내용을 "
                 "빠짐없이 쓰세요.")
    RULE11_V8 = ("11. 질문에 [질문 모델]이 아닌 모델(평가 대상이 아닌 모델)이 함께 나오면 그 모델의 값은 쓰지 말고, "
                 "그 모델은 답할 수 없다고만 쓰세요. 표 열이나 문구에 함께 적혀 있어도 마찬가지입니다.")

    def test_prompt_v8_is_v6_plus_rules_10_11(self):
        from pipelines.jb import generate as gen

        v6, v8 = gen.answer_prompt("", "v6"), gen.answer_prompt("", "v8")
        self.assertEqual(v8, gen.ANSWER_PROMPT_V8)
        self.assertEqual(v8, v6 + "\n" + self.RULE10_V8 + "\n" + self.RULE11_V8)
        self.assertNotIn("[NO_ANSWER]만 출력하세요. 반대로", v8)                   # v7 rule 10 not in v8
        self.assertEqual(jb.DEFAULTS["prompt_version"], "v6")                     # default unchanged

    def test_prompt_v6_unchanged(self):
        import hashlib

        from pipelines.jb import generate as gen

        # sha256 of ANSWER_PROMPT_V6 before v8 was added (11/27)
        self.assertEqual(hashlib.sha256(gen.ANSWER_PROMPT_V6.encode("utf-8")).hexdigest(),
                         "4eee9f0518c16a8d4ff48e6443a1c57707494d145c4dc57e79683e54065593f8")
        self.assertEqual(gen.answer_prompt("", "v6"), gen.ANSWER_PROMPT_V6)

    def test_prompt_v8_cite_compound_numbering(self):
        from pipelines.jb import generate as gen

        prompt = gen.compound_prompt(gen.answer_prompt("", "v8", cite=True))
        numbers = [int(m) for m in re.findall(r"^(\d+)\. ", prompt, re.M)]
        self.assertEqual(numbers, list(range(1, 13)))
        lines = {int(line.split(".", 1)[0]): line for line in prompt.splitlines() if re.match(r"^\d+\. ", line)}
        self.assertEqual(lines[5], gen.PROMPT_RULE5_CITE_V6)
        self.assertEqual(lines[10], self.RULE10_V8)
        self.assertEqual(lines[11], self.RULE11_V8)
        self.assertEqual(lines[12], "12. " + gen.PROMPT_RULE_COMPOUND)
        self.assertTrue(prompt.endswith(gen.PROMPT_RULE_COMPOUND))


INK = "BRO-INKJET-T830"
LASER = "BRO-LASER-L2805"


class PageRouteTest(unittest.TestCase):
    """11/27 page route: a brochure question naming a page gets that page's parent (DEFAULTS["page_route"])."""

    def setUp(self):
        target = patch.object(jb, "LLM_EVIDENCE_K", 2)
        target.start()
        self.addCleanup(target.stop)

    class FakeBM25:
        """Allowed chunks whose text shares a word with the query first, then the other allowed ones."""

        def __init__(self, chunks):
            self.chunks, self.queries = chunks, []

        def search(self, text, mask, k):
            self.queries.append(text)
            allowed = [i for i, ok in enumerate(mask if mask is not None else [True] * len(self.chunks)) if ok]
            words = set(text.split())
            overlap = {i: len(words & set(self.chunks[i]["text"].split())) for i in allowed}
            return [(i, 1.0) for i in sorted(allowed, key=lambda i: -overlap[i])][:k]

    def index(self):
        parents = [parent("MAN#p10#01", 10, "용지 걸림"), parent("MAN#p20#01", 20, "드럼"),
                   parent("MAN#p30#01", 30, "기타"),
                   parent(f"{INK}#p4", 4, "특징", "Wireless ADF Duplex 80매 다목적 용지함", doc=INK),
                   parent(f"{INK}#p6#print", 6, "인쇄", "인쇄 속도 30ppm 1.8\" LCD", doc=INK),
                   parent(f"{INK}#p6#paper", 6, "용지", "양면 인쇄 자동 A4", doc=INK)]
        index = FakeIndex(parents)
        index.bm25 = self.FakeBM25(index.chunks)
        return index

    def run_answer(self, question, ranked, overrides=None, signal=None, text="답변입니다."):
        index = self.index()
        llm = FakeLLM(text)
        self.logged = []
        with patch.dict(jb.DEFAULTS, {"router": None, "followup": None, **(overrides or {})}), \
                patch.object(jb, "run_search", return_value=fake_result(index, ranked, signal=signal)), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            response = jb.answer(question)
        return response, self.logged[-1], llm, index

    # (a)
    def test_page_refs(self):
        self.assertEqual(jb.DEFAULTS["page_route"], {"max_added": 2})
        self.assertEqual(jb.page_refs("잉크젯 브로슈어 4쪽에서 80매 용지함이 있는 모델은?"), [(INK, 4)])
        self.assertEqual(jb.page_refs("잉크젯 브로슈어 4쪽의 배지는? 6쪽 표에서 양면 인쇄는?"), [(INK, 4), (INK, 6)])
        self.assertEqual(jb.page_refs("4쪽의 배지는 무엇인가요?"), [])                 # no brochure word
        self.assertEqual(jb.page_refs("잉크젯 브로슈어 9쪽 표는?"), [])                  # outside 1-8
        self.assertEqual(jb.page_refs("레이저 브로슈어 p.5 사양"), [(LASER, 5)])
        self.assertEqual(jb.page_refs("브로슈어 3페이지"), [(INK, 3), (LASER, 3)])        # no document: both
        chunks = [{"document_id": INK, "applicable_models": ["DCP-T730DW"]},
                  {"document_id": LASER, "applicable_models": ["MFC-L2805DW"]}]
        self.assertEqual(jb.page_refs("브로슈어 2쪽", {"MFC-L2805DW"}, chunks), [(LASER, 2)])  # the model's brochure
        self.assertEqual(jb.page_refs("브로슈어 기준 인쇄 속도 5ppm 모델"), [])            # "ppm" is no page
        self.assertEqual(jb.page_refs("DCP-T730DW 브로슈어 사양"), [])

    # (b)
    def test_page_slots_after_k_or_covered(self):
        from pipelines.jb import retrieve as rt

        index = self.index()
        cands, _ids = rt.to_evidence([(0, 0.05), (1, 0.04), (2, 0.03), (4, 0.02)], index.chunks, index.parents, 50, 20)
        q = "잉크젯 브로슈어 4쪽의 배지는? 6쪽 표에서 뒤집어 인쇄는 자동인가요?"
        out, info = jb.page_slots(q, jb.page_refs(q), index, (), None, cands, 2)
        ids = [c["parent_chunk_id"] for c in out]
        self.assertEqual(ids[:2], ["MAN#p10#01", "MAN#p20#01"])                   # first k unchanged
        self.assertEqual(ids[2:4], [f"{INK}#p4", f"{INK}#p6#paper"])              # added right after k
        self.assertEqual((info["added"], info["covered"], info["extra"]), ([f"{INK}#p4", f"{INK}#p6#paper"], [], 2))
        self.assertEqual([p["by"] for p in info["picks"]], ["single", "bm25"])
        self.assertIn("양면 인쇄", info["query"])                                    # synonym in the page query
        self.assertNotIn("브로슈어", info["query"])
        self.assertNotIn("6쪽", info["query"])
        # page parent inside the first k: covered, nothing moves
        cands2, _ids = rt.to_evidence([(3, 0.05), (0, 0.04), (1, 0.03)], index.chunks, index.parents, 50, 20)
        out2, info2 = jb.page_slots("잉크젯 브로슈어 4쪽 배지는?", [(INK, 4)], index, (), None, cands2, 2)
        self.assertEqual(out2, cands2)
        self.assertEqual((info2["covered"], info2["added"], info2["extra"]), ([f"{INK}#p4"], [], 0))
        # max_added caps the additions
        out3, info3 = jb.page_slots(q, jb.page_refs(q), index, (), None, cands, 2, max_added=1)
        self.assertEqual(([c["parent_chunk_id"] for c in out3][:3], info3["extra"]),
                         (["MAN#p10#01", "MAN#p20#01", f"{INK}#p4"], 1))

    def test_page_parents_go_before_router_parents(self):
        q = "잉크젯 브로슈어 4쪽의 배지와 6쪽 표에서 뒤집어 인쇄 방식은?"           # one ask: k 2
        _resp, record, llm, _index = self.run_answer(q, [(0, 0.05), (1, 0.04), (2, 0.03)],
                                                     {"router": {"routes": ["brochure"], "per_route": 1}})
        content = llm.calls[0][0][1]["content"]
        self.assertIn("Wireless ADF Duplex", content)                             # p4
        self.assertIn("양면 인쇄 자동 A4", content)                                  # p6#paper
        self.assertEqual(record["page_route"]["added"], [f"{INK}#p4", f"{INK}#p6#paper"])
        self.assertEqual(record["assist"]["page_route"], {"added": [f"{INK}#p4", f"{INK}#p6#paper"],
                                                          "covered": [], "cited": []})
        self.assertEqual(record["llm_k"]["k_sent"], 4)                            # k 2 + MAX_EXTRA_SLOTS
        self.assertEqual(record["router"]["routes"], ["brochure"])                # router ran, got no slot left

    # (c)
    def test_page_question_skips_low_score(self):
        q = "잉크젯 브로슈어 4쪽에서 80매 다목적 용지함이 표시된 모델은?"
        response, record, llm, _ = self.run_answer(q, [(0, 0.001), (1, 0.0009)], signal=0.001)
        self.assertEqual(len(llm.calls), 1)
        self.assertFalse(response["abstained"])
        self.assertIsNone(record["abstain"]["reason"])
        self.assertEqual(record["page_route"], {"refs": [[INK, 4]], "added": [f"{INK}#p4"], "covered": [],
                                                "low_score_skipped": True, "error": None,
                                                "query": record["page_route"]["query"],
                                                "picks": record["page_route"]["picks"]})
        # the LLM's [NO_ANSWER] still abstains
        response, record, _llm, _ = self.run_answer(q, [(0, 0.001)], signal=0.001, text="[NO_ANSWER]")
        self.assertTrue(response["abstained"])
        self.assertEqual(record["abstain"]["reason"], "llm_no_answer")
        # same signal, no page reference: low_score as before, no call
        response, record, llm, _ = self.run_answer("잉크젯 브로슈어의 80매 다목적 용지함 모델은?", [(0, 0.001)],
                                                   signal=0.001)
        self.assertEqual(llm.calls, [])
        self.assertEqual(record["abstain"]["reason"], "low_score")
        self.assertEqual(record["page_route"], {"refs": []})
        # out of scope still first
        index = self.index()
        result = fake_result(index, [(0, 0.001)], targets=(), others={"MFC-J1010DW"}, signal=0.001)
        self.assertEqual(jb.abstain_reason(result, True), "out_of_scope")

    def test_page_route_error_keeps_answering(self):
        with patch.object(jb, "page_slots", side_effect=RuntimeError("boom")):
            response, record, llm, _ = self.run_answer("잉크젯 브로슈어 4쪽 배지는?", [(0, 0.05)])
        self.assertEqual(len(llm.calls), 1)
        self.assertFalse(response["abstained"])
        self.assertIn("boom", record["page_route"]["error"])
        self.assertEqual(record["page_route"]["refs"], [[INK, 4]])

    # (d)
    def test_inch_synonym_in_search_query_only(self):
        self.assertEqual(jb.ask_query("1.8인치 LCD 모델은?"), "1.8\" LCD 모델은?")
        self.assertEqual(jb.ask_query("인치 단위는?"), "인치 단위는?")              # not after a number
        self.assertEqual(jb.ask_query("용지를 뒤집어 인쇄하나요?"), "용지를 뒤집어 인쇄하나요? 양면 인쇄")
        self.assertEqual(jb.ask_synonyms("1.8인치와 뒤집어서 인쇄"), ["양면 인쇄", "\""])
        q = "잉크젯 브로슈어 6쪽 표에서 1.8인치 LCD가 적힌 행은?"
        _resp, record, llm, index = self.run_answer(q, [(0, 0.05)])
        self.assertTrue(index.bm25.queries)
        self.assertTrue(all("1.8\"" in t and "인치" not in t for t in index.bm25.queries))
        self.assertEqual(record["page_route"]["added"], [f"{INK}#p6#print"])     # '1.8"' matched the print row
        self.assertTrue(llm.calls[0][0][1]["content"].endswith(f"[질문] {q}"))  # prompt keeps the question

    # (e)
    def test_page_route_off_is_unchanged(self):
        volatile = {"ts", "log_id", "timings_ms", "generation"}

        def same(record):
            return {k: v for k, v in record.items() if k not in volatile}
        q_page = "잉크젯 브로슈어 4쪽의 배지는?"
        resp_off, rec_off, llm_off, _ = self.run_answer(q_page, [(0, 0.05), (1, 0.04)], {"page_route": None})
        self.assertNotIn("page_route", rec_off)
        self.assertNotIn("page_route", rec_off["assist"])
        self.assertNotIn("Wireless", llm_off.calls[0][0][1]["content"])
        self.assertEqual(rec_off["llm_k"].get("k_sent", rec_off["llm_k"]["k"]), 2)
        # no page reference: on and off give the same record (except the empty page log) and the same prompt
        q = "잉크젯 브로슈어 기준 DCP-T730DW 용지함은?"
        resp_on, rec_on, llm_on, _ = self.run_answer(q, [(0, 0.05), (1, 0.04)])
        resp_off, rec_off, llm_off, _ = self.run_answer(q, [(0, 0.05), (1, 0.04)], {"page_route": None})
        self.assertEqual(rec_on.pop("page_route"), {"refs": []})
        self.assertEqual(same(rec_on), same(rec_off))
        self.assertEqual(llm_on.calls[0][0], llm_off.calls[0][0])
        self.assertEqual((resp_on["answer"], resp_on["evidence"]), (resp_off["answer"], resp_off["evidence"]))

    def test_pin_slots(self):
        items = [{"parent_chunk_id": p} for p in ("A", "B", "R", "P", "C")]
        self.assertEqual([i["parent_chunk_id"] for i in jb.pin_slots(items, ["P"], 4)], ["A", "B", "R", "P", "C"])
        self.assertEqual([i["parent_chunk_id"] for i in jb.pin_slots(items, ["P"], 3)], ["A", "B", "P", "R", "C"])
        self.assertEqual(jb.pin_slots(items, [], 2), items)


class OutOfScopeNoteTest(unittest.TestCase):
    """DEFAULTS["out_of_scope_note"] (11/27, JB-BRO-25)."""

    Q = "MFC-T930DW의 그룹 다이얼 한도는 얼마인가요? 원본 표의 공용 열 제목에 MFC-T935DW도 보이는데, 어떤가요?"
    NOTE = "MFC-T935DW는 이번 답변 대상 모델이 아니어서 그 모델의 사양은 답하지 않습니다."

    def run_answer(self, text, targets=("MFC-T930DW",), others=("MFC-T935DW",), overrides=None, question=None):
        parents = [parent("A#p10#01", 10, "팩스"), parent("A#p20#01", 20, "그룹 다이얼")]
        result = fake_result(FakeIndex(parents), [(0, 0.05), (1, 0.04)], targets=targets, others=others)
        llm = FakeLLM(text, 500, 30)
        self.logged = []
        with patch.dict(jb.DEFAULTS, {"router": None, "followup": None, **(overrides or {})}), \
                patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            response = jb.answer(question or self.Q)
        return response, self.logged[-1], llm

    def test_default_on(self):
        self.assertIs(jb.DEFAULTS["out_of_scope_note"], True)

    # (a) target + out-of-scope: the out-of-scope-only sentence goes, the note is appended
    def test_removes_out_of_scope_sentence_and_adds_note(self):
        text = "MFC-T930DW의 그룹 다이얼은 최대 6개입니다. MFC-T935DW의 한도는 브로슈어에서 확인되지 않습니다."
        response, record, llm = self.run_answer(text)
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "MFC-T930DW의 그룹 다이얼은 최대 6개입니다.\n\n" + self.NOTE)
        self.assertEqual(record["out_of_scope_note"],
                         {"models": ["MFC-T935DW"], "removed_sentences": 1, "added": True})
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(response["usage"]["input_tokens"], 500)          # usage unchanged
        self.assertTrue(response["evidence"])

    # (b) a sentence naming a target model together with the out-of-scope one stays
    def test_sentence_with_target_model_is_kept(self):
        text = "그룹 다이얼은 MFC-T930DW/MFC-T935DW에서 사용할 수 있습니다.\n최대 6개까지 등록됩니다."
        response, record, _ = self.run_answer(text)
        self.assertEqual(response["answer"], text + "\n\n" + self.NOTE)
        self.assertEqual(record["out_of_scope_note"]["removed_sentences"], 0)
        self.assertTrue(record["out_of_scope_note"]["added"])

    # (c) out-of-scope models only: the out_of_scope abstention text, no LLM call, no note
    def test_out_of_scope_only_keeps_abstention(self):
        response, record, llm = self.run_answer("쓰이면 안 됨", targets=(), question="MFC-T935DW 그룹 다이얼 한도")
        self.assertTrue(response["abstained"])
        self.assertEqual(response["answer"], "질문의 모델(MFC-T935DW)은 이 설명서가 다루는 모델 10종에 없어 "
                                             "설명서 근거로 답할 수 없습니다.")
        self.assertEqual(record["abstain_reason"], "out_of_scope")
        self.assertNotIn("out_of_scope_note", record)
        self.assertEqual(llm.calls, [])

    # (d) no out-of-scope model: answer unchanged
    def test_no_out_of_scope_model_unchanged(self):
        text = "MFC-T930DW의 그룹 다이얼은 최대 6개입니다. MFC-T935DW의 한도는 브로슈어에서 확인되지 않습니다."
        response, record, _ = self.run_answer(text, others=(), question="MFC-T930DW의 그룹 다이얼 한도는?")
        self.assertEqual(response["answer"], text)
        self.assertNotIn("out_of_scope_note", record)

    # (e) setting off: answer unchanged
    def test_setting_off_unchanged(self):
        text = "MFC-T930DW의 그룹 다이얼은 최대 6개입니다. MFC-T935DW의 한도는 브로슈어에서 확인되지 않습니다."
        response, record, _ = self.run_answer(text, overrides={"out_of_scope_note": False})
        self.assertEqual(response["answer"], text)
        self.assertNotIn("out_of_scope_note", record)

    def test_no_answer_and_emptied_answer_keep_current_behaviour(self):
        response, record, _ = self.run_answer("[NO_ANSWER]")
        self.assertEqual(response["answer"], jb.ABSTAIN_TEXT)
        self.assertNotIn("out_of_scope_note", record)
        only = "MFC-T935DW는 그룹 다이얼을 지원합니다."
        response, record, _ = self.run_answer(only)
        self.assertEqual(response["answer"], only)
        self.assertEqual(record["out_of_scope_note"],
                         {"models": ["MFC-T935DW"], "removed_sentences": 1, "added": False})


class BrochureListNoteTest(unittest.TestCase):
    """BROCHURE_LIST_NOTE: support question + brochure spec-table "기능" row of a question model (no API call)."""

    TARGETS = {"DCP-T730DW"}
    Q = "DCP-T730DW는 팩스를 보낼 수 있나요?"

    def spec(self, models=("DCP-T730DW",), text=None, method="brochure_spec_table", doc="BRO-INKJET-T830"):
        return {"document_id": doc, "split_method": method, "applicable_models": list(models),
                "section_path": ["제품 브로슈어 사양표", "주요 사양"],
                "text": text or ("[제품 브로슈어 사양표 · BRO-INKJET-T830 p.6] 주요 사양\n"
                                 "| 항목 | DCP-T730DW |\n|---|---|\n| 기능 | 인쇄, 스캔, 복사 |")}

    def build(self, question=None, parents=None, targets=None, **defaults):
        parents = parents or {"man": {"document_id": "MAN-INKJET", "text": "팩스 설정", "applicable_models": ["DCP-T730DW"],
                                      "section_path": ["팩스"]},
                              "bro": self.spec()}
        evidence = [{"parent_chunk_id": pid, "document_id": p["document_id"], "pdf_page": n}
                    for n, (pid, p) in enumerate(parents.items(), 1)]
        with patch.dict(jb.DEFAULTS, defaults), patch.object(jb, "cite_mode", return_value=False):
            messages, info = jb.build_messages(question or self.Q, evidence, parents,
                                               self.TARGETS if targets is None else targets)
        return messages[1]["content"], info

    def test_note_added(self):
        user, info = self.build()
        self.assertTrue(user.endswith(f"[질문] {self.Q}\n\n{jb.BROCHURE_LIST_NOTE}"))
        self.assertTrue(info["brochure_list_note"])
        column = self.spec(method="brochure_spec_column",
                           text="[DCP-T730DW 제품 브로슈어 사양표] 주요 사양 — 해상도: 1200 / Scan To 기능: 이미지, OCR")
        user, info = self.build("DCP-T730DW는 USB 메모리로 스캔할 수 있나요?", {"bro": column})
        self.assertTrue(info["brochure_list_note"])

    def test_not_support_question(self):
        user, info = self.build("DCP-T730DW 가격은 얼마인가요?")
        self.assertNotIn(jb.BROCHURE_LIST_NOTE, user)
        self.assertFalse(info["brochure_list_note"])

    def test_no_brochure_spec_evidence(self):
        man = {"document_id": "MAN-INKJET", "text": "| 기능 | 인쇄 |", "applicable_models": ["DCP-T730DW"],
               "section_path": ["사양"], "split_method": "brochure_spec_table"}
        cases = {"manual doc": {"man": man},
                 "brochure feature page": {"bro": self.spec(method="brochure_feature")},
                 "spec without list row": {"bro": self.spec(text="| 항목 | DCP-T730DW |\n| 팩스 기능 | 없음 |")}}
        for name, parents in cases.items():
            with self.subTest(name):
                user, info = self.build(parents=parents)
                self.assertNotIn(jb.BROCHURE_LIST_NOTE, user)
                self.assertFalse(info["brochure_list_note"])

    def test_other_model_spec(self):
        user, info = self.build(parents={"bro": self.spec(models=("MFC-T930DW",))})
        self.assertNotIn(jb.BROCHURE_LIST_NOTE, user)
        self.assertFalse(info["brochure_list_note"])
        user, info = self.build(targets=set())
        self.assertNotIn(jb.BROCHURE_LIST_NOTE, user)

    def test_off(self):
        user, info = self.build(brochure_list_note=False)
        self.assertNotIn(jb.BROCHURE_LIST_NOTE, user)
        self.assertFalse(info["brochure_list_note"])

    def test_order_after_qsg_note(self):
        parents = {"qsg": {"document_id": "QSG-INKJET-X", "text": "연결이 안 됩니까? 라우터를 재시작하십시오.",
                           "applicable_models": ["DCP-T730DW"], "section_path": ["연결"]},
                   "bro": self.spec()}
        user, info = self.build("DCP-T730DW 빠른 설정 가이드대로 연결이 안 되면 무선으로 보낼 수 있나요?", parents)
        self.assertTrue(info["qsg_trouble_note"] and info["brochure_list_note"])
        self.assertTrue(user.endswith(f"\n\n{jb.QSG_TROUBLE_NOTE}\n\n{jb.BROCHURE_LIST_NOTE}"))

    def test_logged_in_generation(self):
        record = {"timings_ms": {}}
        parents = {"bro": self.spec()}
        evidence = [{"parent_chunk_id": "bro", "document_id": "BRO-INKJET-T830", "pdf_page": 6}]
        usage = {"input_tokens": 10, "output_tokens": 5}
        with patch.object(jb, "call_generate", return_value=("팩스는 기능 목록에 없습니다.", usage, 1)), \
                patch.object(jb, "cite_mode", return_value=False):
            jb.llm_answer(self.Q, evidence, parents, self.TARGETS, record, time.perf_counter())
        self.assertTrue(record["generation"]["brochure_list_note"])

    def test_index_record_without_split_method(self):
        """The index payload has no split_method: section_path tells a spec-table chunk."""
        spec = {k: v for k, v in self.spec().items() if k != "split_method"}
        self.assertTrue(jb.is_brochure_spec(spec))
        self.assertFalse(jb.is_brochure_spec(dict(spec, section_path=["제품 브로슈어", "p.4"])))
        user, info = self.build(parents={"bro": spec})
        self.assertTrue(info["brochure_list_note"])


class SpecMainRowTest(unittest.TestCase):
    """DEFAULTS["spec_main_row"] (11/27, BRO-38): a brochure spec-table parent in the LLM evidence brings the same
    page's "#main" parent (기능 row) to the end of the evidence."""

    Q = "DCP-T730DW는 팩스를 보낼 수 있나요?"
    TARGETS = {"DCP-T730DW"}

    @staticmethod
    def bro(pid, page, models, text):
        # index-like record: no split_method (compact_chunk), section_path marks the spec table
        return {"chunk_id": pid, "document_id": INK, "parent_chunk_id": None, "title": "사양",
                "section_path": ["제품 브로슈어 사양표", "사양"], "pdf_page_start": page, "pdf_page_end": page,
                "printed_page_start": None, "applicable_models": list(models), "text": text}

    def parents(self):
        rows = [parent("MAN#p10#01", 10, "팩스", "팩스 설정"),
                self.bro(f"{INK}#p6#paper", 6, ["DCP-T730DW"], "| 항목 | DCP-T730DW |\n| 양면 인쇄 | 자동 |"),
                self.bro(f"{INK}#p6#main", 6, ["DCP-T730DW"],
                         "[제품 브로슈어 사양표 · BRO-INKJET-T830 p.6] 주요 사양\n| 항목 | DCP-T730DW |\n|---|---|\n"
                         "| 기능 | 인쇄, 스캔, 복사 |"),
                self.bro(f"{INK}#p7#paper", 7, ["DCP-T830DW", "MFC-T930DW"], "| 양면 인쇄 | 자동 | 자동 |"),
                self.bro(f"{INK}#p7#fax", 7, ["MFC-T930DW"], "| 팩스 | 33.6 kbps |"),
                self.bro(f"{INK}#p7#main", 7, ["DCP-T830DW", "MFC-T930DW"],
                         "| 기능 | 인쇄, 스캔, 복사 | 인쇄, 스캔, 복사, 팩스 |")]
        return {p["chunk_id"]: p for p in rows}

    @staticmethod
    def evidence(*pids):
        return [{"parent_chunk_id": pid, "document_id": pid.split("#")[0], "pdf_page": n}
                for n, pid in enumerate(pids, 1)]

    def rows(self, pids, targets=None, **defaults):
        with patch.dict(jb.DEFAULTS, defaults):
            out, added = jb.spec_main_rows(self.evidence(*pids), self.parents(),
                                           self.TARGETS if targets is None else targets)
        return [i["parent_chunk_id"] for i in out], [i["parent_chunk_id"] for i in added]

    def test_default_on(self):
        self.assertIs(jb.DEFAULTS["spec_main_row"], True)
        self.assertIn("spec_main_row", jb.ASSIST_KEYS)

    # (a)
    def test_main_appended_at_end(self):
        ids, added = self.rows(["MAN#p10#01", f"{INK}#p6#paper"])
        self.assertEqual(ids, ["MAN#p10#01", f"{INK}#p6#paper", f"{INK}#p6#main"])
        self.assertEqual(added, [f"{INK}#p6#main"])
        # two question models on p.7: one "#main" for the page, even with two spec parents of that page
        ids, added = self.rows([f"{INK}#p7#paper", f"{INK}#p7#fax"], targets={"DCP-T830DW", "MFC-T930DW"})
        self.assertEqual(added, [f"{INK}#p7#main"])
        self.assertEqual(ids[-1], f"{INK}#p7#main")
        # one per page, at most SPEC_MAIN_MAX
        _ids, added = self.rows([f"{INK}#p6#paper", f"{INK}#p7#paper"], targets={"DCP-T730DW", "DCP-T830DW"})
        self.assertEqual(added, [f"{INK}#p6#main", f"{INK}#p7#main"])
        _out, more = jb.spec_main_rows(self.evidence(f"{INK}#p6#paper", f"{INK}#p7#paper"), self.parents(),
                                       {"DCP-T730DW", "DCP-T830DW"}, limit=1)
        self.assertEqual([i["parent_chunk_id"] for i in more], [f"{INK}#p6#main"])

    # (b)
    def test_main_already_sent(self):
        pids = [f"{INK}#p6#main", "MAN#p10#01", f"{INK}#p6#paper"]
        self.assertEqual(self.rows(pids), (pids, []))

    # (c)
    def test_other_model_spec(self):
        pids = ["MAN#p10#01", f"{INK}#p7#paper"]
        self.assertEqual(self.rows(pids), (pids, []))                  # p.7 table: no DCP-T730DW column
        self.assertEqual(self.rows([f"{INK}#p7#fax"], targets={"DCP-T830DW", "DCP-T730DW"}),
                         ([f"{INK}#p7#fax"], []))                        # fax row: MFC-T930DW only
        self.assertEqual(self.rows([f"{INK}#p6#paper"], targets=set()), ([f"{INK}#p6#paper"], []))

    # (d)
    def test_no_brochure_evidence(self):
        self.assertEqual(self.rows(["MAN#p10#01"]), (["MAN#p10#01"], []))

    # (e)
    def test_off(self):
        pids = ["MAN#p10#01", f"{INK}#p6#paper"]
        self.assertEqual(self.rows(pids, spec_main_row=False), (pids, []))
        _resp, record, llm = self.run_answer({"spec_main_row": False})
        self.assertNotIn("spec_main_row", record)
        self.assertNotIn("spec_main_row", record["assist"])
        self.assertNotIn("인쇄, 스캔, 복사", llm.calls[0][0][1]["content"])
        self.assertFalse(record["generation"]["brochure_list_note"])

    # (f)
    def test_added_main_turns_list_note_on(self):
        parents = self.parents()
        evidence = self.evidence("MAN#p10#01", f"{INK}#p6#paper")
        with patch.object(jb, "cite_mode", return_value=False):
            self.assertFalse(jb.build_messages(self.Q, evidence, parents, self.TARGETS)[1]["brochure_list_note"])
            evidence, _ = jb.spec_main_rows(evidence, parents, self.TARGETS)
            messages, info = jb.build_messages(self.Q, evidence, parents, self.TARGETS)
        self.assertTrue(info["brochure_list_note"])
        self.assertTrue(messages[1]["content"].endswith(jb.BROCHURE_LIST_NOTE))

    def run_answer(self, overrides=None):
        index = FakeIndex(list(self.parents().values()))
        ranked = [(1, 0.05), (0, 0.04), (3, 0.03)]                    # p6#paper, MAN, p7#paper
        llm = FakeLLM("팩스는 기능 목록에 없습니다.")
        self.logged = []
        with patch.dict(jb.DEFAULTS, {"router": None, "followup": None, **(overrides or {})}), \
                patch.object(jb, "LLM_EVIDENCE_K", 2), \
                patch.object(jb, "run_search", return_value=fake_result(index, ranked)), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm):
            response = jb.answer(self.Q)
        return response, self.logged[-1], llm

    def test_answer_flow_and_log(self):
        _resp, record, llm = self.run_answer()
        content = llm.calls[0][0][1]["content"]
        self.assertIn("| 기능 | 인쇄, 스캔, 복사 |", content)
        self.assertLess(content.index("팩스 설정"), content.index("| 기능 | 인쇄, 스캔, 복사 |"))   # at the end
        self.assertEqual(record["spec_main_row"], {"added": [f"{INK}#p6#main"]})
        self.assertEqual(record["assist"]["spec_main_row"], {"added": [f"{INK}#p6#main"], "cited": []})
        self.assertTrue(record["generation"]["brochure_list_note"])
        self.assertEqual(record["llm_k"].get("k_sent", record["llm_k"]["k"]), 2)   # not counted in the extra slots


class QuestionIntentTest(unittest.TestCase):
    """Stage-5 WP4: question_intent rules and DEFAULTS["intent"] (off by default)."""

    def test_intent_rules(self):
        cases = {
            "MFC-L2885DW의 인쇄 방법은 무엇입니까?": "principle",
            "DCP-T830DW는 어떤 방식의 프린터입니까?": "principle",
            "DCP-T730DW를 WPA3-SAE 공유기에 수동으로 연결하려는데, 암호화 방식은 무엇을 고르면 되나요?": "procedure",
            "DCP-L2605DW에서 문자를 어떤 버튼과 누르는 방식으로 선택하나요?": "procedure",
            "MFC-L2885DW 원격 접속 코드는 몇 자리로 정하고, 쓰면 안 되는 번호도 있나요?": "spec",
            "DCP-T830DW 와이파이 연결이 안 돼서 보고서를 뽑으려는데 어떻게 하나요?": "trouble",
            "MFC-T930DW 용지함의 최대 용량은?": "spec",
        }
        for question, intent in cases.items():
            self.assertEqual(jb.question_intent(question), intent, question)

    def test_off_by_default(self):
        self.assertIsNone(jb.DEFAULTS.get("intent"))
        self.assertEqual(jb.intent_notes("MFC-L2885DW의 인쇄 방법은 무엇입니까? 그리고 속도는?"), [])
        self.assertEqual(jb.intent_rerank_query("MFC-L2885DW의 인쇄 방법은 무엇입니까?"),
                         "MFC-L2885DW의 인쇄 방법은 무엇입니까?")

    def test_notes_and_rerank_query(self):
        with patch.dict(jb.DEFAULTS, {"intent": {"hint": True, "items": True, "rerank": True}}):
            q = "MFC-L2885DW의 인쇄 방법은 무엇입니까?"
            self.assertEqual(jb.intent_notes(q), [jb.INTENT_NOTES["principle"]])
            self.assertTrue(jb.intent_rerank_query(q).endswith(" 사양 방식 유형"))
            two = "DCP-T530DW와 DCP-T835DW의 수동 급지 최대 매수는?"
            self.assertEqual(jb.intent_notes(two, n_models=2), [jb.ITEMS_NOTE])   # spec: no intent line
            self.assertEqual(jb.intent_notes("MFC-T930DW 용지함의 최대 용량은?", n_models=1), [])


class AbstainRetryTest(unittest.TestCase):
    """DEFAULTS["abstain_retry"] (2026-11-27): a first [NO_ANSWER] gets one more answer call over the next
    parents of the search ranking. FakeIndex / FakeLLM only (no API)."""

    Q = "DCP-T730DW 용지 걸림은 어떻게 해결하나요?"
    CONFIG = {"next": 4, "depth": 20}

    class SeqLLM(FakeLLM):
        def __init__(self, texts, input_tokens=100, output_tokens=20):
            super().__init__(input_tokens=input_tokens, output_tokens=output_tokens)
            self.texts = list(texts)

        def __call__(self, messages, **options):
            self.text = self.texts[min(len(self.calls), len(self.texts) - 1)]
            return super().__call__(messages, **options)

    def result(self, n=10, **kwargs):
        index = FakeIndex([parent(f"MAN#p{10 + i}#01", 10 + i, f"절 {i}") for i in range(n)])
        return fake_result(index, [(i, 0.05 - i * 0.001) for i in range(n)], **kwargs)

    def run_answer(self, result, texts, config=CONFIG, question=Q, **overrides):
        self.logged = []
        llm = self.SeqLLM(texts)
        with patch.object(jb, "run_search", return_value=result), \
                patch.object(jb, "write_log", side_effect=self.logged.append), \
                patch.object(jb, "GENERATION", True), patch("pipelines.jb.generate.generate", llm), \
                patch.dict(jb.DEFAULTS, {"router": None, "followup": None, "abstain_retry": config, **overrides}):
            response = jb.answer(question)
        return response, llm, self.logged[-1]

    @staticmethod
    def pages(llm, call):
        return [int(p) for p in re.findall(r"PDF (\d+)쪽", llm.calls[call][0][-1]["content"])]

    def test_default(self):
        self.assertEqual(jb.DEFAULTS["abstain_retry"], {"next": 4, "depth": 20})
        self.assertIn("abstain_retry", jb.ASSIST_KEYS)

    def test_second_call_with_next_parents_is_kept(self):            # (a)
        response, llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "6쪽의 순서로 꺼냅니다.\n근거: [2]"])
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(self.pages(llm, 0), [10, 11, 12, 13])
        self.assertEqual(self.pages(llm, 1), [14, 15, 16, 17])                 # next 4 in rank order
        self.assertEqual(llm.calls[0][0][0], llm.calls[1][0][0])               # same system prompt
        self.assertEqual(llm.calls[0][1].get("reasoning_effort"), llm.calls[1][1].get("reasoning_effort"))
        self.assertFalse(response["abstained"])
        self.assertEqual(response["answer"], "6쪽의 순서로 꺼냅니다.")
        self.assertEqual(response["evidence"][0]["pdf_page"], 15)               # cited parent of the 2nd call
        self.assertEqual(record["abstain_reason"], None)
        info = record["abstain_retry"]
        self.assertEqual({k: info[k] for k in ("ran", "sent", "kept", "input_tokens", "output_tokens", "error")},
                         {"ran": True, "sent": [f"MAN#p{p}#01" for p in range(14, 18)], "kept": True,
                          "input_tokens": 100, "output_tokens": 20, "error": None})
        self.assertIsInstance(info["seconds"], float)
        self.assertEqual(record["assist"]["abstain_retry"],
                         {"added": [f"MAN#p{p}#01" for p in range(14, 18)], "kept": True, "cited": ["MAN#p15#01"]})
        self.assertEqual((response["usage"]["input_tokens"], response["usage"]["output_tokens"]), (200, 40))

    def test_second_answer_gets_out_of_scope_note_and_lead_refusal(self):
        result = self.result(others=("HL-L2460DW",))
        response, _llm, record = self.run_answer(result, ["[NO_ANSWER]", "6쪽의 순서로 꺼냅니다."])
        self.assertTrue(record["abstain_retry"]["kept"])
        self.assertIn("out_of_scope_note", record)
        self.assertNotEqual(response["answer"], "6쪽의 순서로 꺼냅니다.")      # note added after the answer
        with patch.object(jb, "lead_refusal", return_value=True), \
                patch.object(jb, "lead_refusal_applies", return_value=True):
            response, _llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "6쪽의 순서로 꺼냅니다."],
                                                     abstain={**jb.DEFAULTS["abstain"], "lead_refusal": True})
        self.assertTrue(record["abstain_retry"]["kept"])
        self.assertTrue(response["abstained"])
        self.assertEqual(record["abstain_reason"], "llm_no_answer")

    def test_second_no_answer_keeps_abstention(self):                # (b)
        response, llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "[NO_ANSWER]"])
        self.assertEqual(len(llm.calls), 2)
        self.assertTrue(response["abstained"])
        self.assertEqual((record["answer_kind"], record["abstain_reason"]), ("llm_abstain", "llm_no_answer"))
        self.assertEqual(response["evidence"], [])
        self.assertEqual((response["usage"]["input_tokens"], response["usage"]["output_tokens"]), (200, 40))
        self.assertTrue(record["abstain_retry"]["ran"])
        self.assertFalse(record["abstain_retry"]["kept"])
        self.assertEqual(record["assist"]["abstain_retry"]["kept"], False)

    def test_no_new_parent_no_call(self):                             # (c)
        response, llm, record = self.run_answer(self.result(n=4), ["[NO_ANSWER]", "답"])
        self.assertEqual(len(llm.calls), 1)
        self.assertTrue(response["abstained"])
        self.assertEqual(record["abstain_retry"]["skipped"], "no_new_parent")
        self.assertFalse(record["abstain_retry"]["ran"])
        self.assertNotIn("abstain_retry", record["assist"])
        self.assertEqual((response["usage"]["input_tokens"], response["usage"]["output_tokens"]), (100, 20))
        # depth limits the ranking read: the 5th parent is past depth 4
        _response, llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "답"], config={"next": 4, "depth": 4})
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(record["abstain_retry"]["skipped"], "no_new_parent")

    def test_first_answer_no_call(self):                              # (d)
        response, llm, record = self.run_answer(self.result(), ["순서대로 꺼냅니다.", "[NO_ANSWER]"])
        self.assertEqual(len(llm.calls), 1)
        self.assertFalse(response["abstained"])
        self.assertNotIn("abstain_retry", record)

    def test_score_and_scope_abstentions_no_call(self):               # (e)
        for result in (self.result(signal=-1.0), self.result(targets=(), others=("HL-L2460DW",))):
            response, llm, record = self.run_answer(result, ["[NO_ANSWER]"])
            self.assertEqual(llm.calls, [])
            self.assertIn(record["abstain_reason"], ("low_score", "out_of_scope"))
            self.assertNotIn("abstain_retry", record)

    def test_compound_no_call(self):                                  # (f)
        part1 = [parent(f"A#p{p}#01", p, f"항목1 {p}") for p in range(10, 25)]
        part2 = [parent(f"A#p{p}#01", p, f"항목2 {p}") for p in range(30, 45)]
        index = FakeIndex(part1 + part2)
        picks, owners = jb.round_robin_pick([[f"A#p{p}#01" for p in range(10, 25)],
                                             [f"A#p{p}#01" for p in range(30, 45)]], jb.SEARCH_K, 2)
        pos = {c["chunk_id"]: i for i, c in enumerate(index.chunks)}
        result = fake_result(index, [(pos[pid], 0.03) for pid, _p, _ph in picks])
        result["record"]["compound"] = {}
        result["compound"] = {"part_ranked": [[(i, 0.03) for i in range(15)], [(15 + i, 0.03) for i in range(15)]],
                              "min_pages_per_part": 1,
                              "owners": {pid: sorted(q + 1 for q in owners[pid]) for pid, _p, _ph in picks}}
        response, llm, record = self.run_answer(result, ["[NO_ANSWER]", "답"], question="가와 나는?")
        self.assertEqual(len(llm.calls), 1)
        self.assertTrue(response["abstained"])
        self.assertNotIn("abstain_retry", record)

    def test_budget_no_call(self):                                    # (g)
        with patch.object(jb, "RETRY_MIN_LEFT_S", jb.QUESTION_BUDGET_S + 1):
            response, llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "답"])
        self.assertEqual(len(llm.calls), 1)
        self.assertTrue(response["abstained"])
        self.assertEqual(record["abstain_retry"]["skipped"], "budget")
        self.assertFalse(record["abstain_retry"]["ran"])

    def test_off_unchanged(self):                                     # (h)
        response, llm, record = self.run_answer(self.result(), ["[NO_ANSWER]", "답"], config=None)
        self.assertEqual(len(llm.calls), 1)
        self.assertTrue(response["abstained"])
        self.assertNotIn("abstain_retry", record)
        self.assertNotIn("abstain_retry", record["assist"])
        self.assertEqual((response["usage"]["input_tokens"], response["usage"]["output_tokens"]), (100, 20))


class QuerySynonymsTest(unittest.TestCase):
    """DEFAULTS["query_synonyms"] (BM25 query of the main search) and the brochure photo route words."""

    P15 = "DCP-T530DW 잉크병을 한 번 뜯은 뒤에는 얼마 안에 다 써야 하나요?"
    PLAIN = "DCP-T530DW 잉크병 보관 온도는 얼마인가요?"
    BRO04 = ("제품 사진 위에 Wireless 표시가 있고, 아래 특징 목록에는 팩스와 1.8인치 컬러 LCD가 함께 적힌 잉크젯 "
             "모델은 무엇인가요? 같은 사진 위의 나머지 배지도 알려 주세요.")

    def run_search(self, question, on=True):
        """(record, [(query, bm25_query)]) of jb.run_search with a fake index and search_question."""
        import numpy as np

        searched = []

        def search_question(retriever, text, chunks, parents, targets, k, vector, multi_model, detail,
                            bm25_query=None):
            searched.append((text, bm25_query))
            ranked = [(0, 0.03)]
            detail.update({"stages": {"bm25": ranked, "vector": ranked, "hybrid": ranked}, "timings": {},
                           "components": {}})
            return ranked

        with patch.dict(jb.DEFAULTS, {"rewrite": None, "rerank": None, "query_synonyms": on}), \
                patch.object(jb, "current_index", return_value=RewriteTest.search_index(self)), \
                patch.object(jb, "embed_question", return_value=(np.array([1.0]), 0.01, None)), \
                patch("pipelines.jb.retrieve.search_question", search_question):
            result = jb.run_search(question)
        return result["record"], searched

    def test_bm25_query_gets_synonym(self):                           # (a)
        record, searched = self.run_search(self.P15)
        text, bm25 = searched[0]
        self.assertIn("개봉", bm25)
        self.assertTrue(bm25.startswith(self.P15))
        self.assertEqual(text, self.P15)                  # Vector / rerank / [질문] keep the original question
        self.assertEqual(record["question"], self.P15)
        self.assertEqual(record["query_synonyms"], {"added": ["개봉"]})

    def test_other_synonyms_and_inch(self):
        query, log = jb.bm25_query("뒤쪽 커버를 열기 전에 얼마나 기다려야 하나요?")
        self.assertTrue(query.endswith("두십시오 식을 때까지"))
        query, log = jb.bm25_query("무선 연결이 끊긴 상황을 복구하려면?")
        self.assertEqual(log["added"], ["끊어집니다 복구"])
        query, log = jb.bm25_query("1.8인치 LCD에 뒤집어 인쇄가 되나요?")
        self.assertIn('1.8" LCD', query)
        self.assertTrue(query.endswith("양면 인쇄"))
        self.assertEqual(log, {"added": ["양면 인쇄"], "replaced": ["인치"]})

    def test_vector_query_unchanged(self):                            # (b)
        from pipelines.jb import retrieve as rt

        seen = {}

        class Stage:
            def __init__(self, name):
                self.name = name

            def search(self, query, mask, k, query_vector=None):
                seen[self.name] = query
                return [(0, 1.0)]

        hybrid = rt.HybridRetriever(Stage("bm25"), Stage("vector"))
        bm25 = jb.bm25_query(self.P15)[0]
        rt.search_question(hybrid, self.P15, [{"applicable_models": []}], {}, None, 5, [1.0], "union", None,
                           bm25_query=bm25)
        self.assertEqual(seen["vector"], self.P15)
        self.assertEqual(seen["bm25"], bm25)
        rt.search_question(hybrid, self.P15, [{"applicable_models": []}], {}, None, 5, [1.0], "union", None)
        self.assertEqual(seen["bm25"], self.P15)          # no bm25_query: same text as before

    def test_no_synonym_unchanged(self):                              # (c)
        record, searched = self.run_search(self.PLAIN)
        self.assertEqual(searched[0], (self.PLAIN, self.PLAIN))
        self.assertEqual(record["query_synonyms"], {"added": []})

    def test_off_unchanged(self):                                     # (f)
        record, searched = self.run_search(self.P15, on=False)
        self.assertEqual(searched[0], (self.P15, self.P15))
        self.assertNotIn("query_synonyms", record)

    def test_brochure_photo_route(self):                              # (d)
        self.assertIn("brochure", jb.route_names(self.BRO04, {"routes": ["qsg", "brochure"]}))
        self.assertEqual(jb.page_refs(self.BRO04), [])    # photo words alone are not a page reference

    def test_icon_not_brochure(self):                                 # (e)
        question = "HL-L2464DW 제어판의 아이콘이 깜박이면 무엇을 확인해야 하나요?"
        self.assertNotIn("brochure", jb.route_names(question, {"routes": ["qsg", "brochure"]}))

    def test_route_query_keeps_photo_words(self):
        import types

        queries = []

        class Bm25:
            def search(self, query, mask, k):
                queries.append(query)
                return []

        chunks = [{"chunk_id": "BRO-INKJET-T830#p4", "document_id": "BRO-INKJET-T830",
                   "applicable_models": ["MFC-T930DW"]}]
        index = types.SimpleNamespace(chunks=chunks, parents={}, bm25=Bm25(), vector=None)
        jb.route_search("잉크젯 브로슈어 " + self.BRO04, index, [], None, {"routes": ["brochure"]})
        self.assertNotIn("브로슈어", queries[0])
        self.assertIn("사진 위", queries[0])
        self.assertIn("배지", queries[0])
        self.assertIn("특징 목록", queries[0])


class Bm25SlotTest(unittest.TestCase):
    """bm25_slots(): the BM25 top-1 chunk's parent is appended at the end when not sent (P1127-05)."""

    def setUp(self):
        self.chunks = [
            {"chunk_id": "MAN-X#p342#04", "parent_chunk_id": "MAN-X#p342#P", "document_id": "MAN-X",
             "pdf_page_start": 342, "printed_page_start": 335},
            {"chunk_id": "MAN-X#p393#01", "parent_chunk_id": "MAN-X#p393#P", "document_id": "MAN-X",
             "pdf_page_start": 393, "printed_page_start": 386},
            {"chunk_id": "MAN-X#p32#03", "parent_chunk_id": "MAN-X#p32#P", "document_id": "MAN-X",
             "pdf_page_start": 32, "printed_page_start": 25},
        ]
        self.parents = {p: {"chunk_id": p, "document_id": "MAN-X", "pdf_page_start": int(p.split("#p")[1].split("#")[0]),
                            "text": p} for p in ("MAN-X#p342#P", "MAN-X#p393#P", "MAN-X#p32#P")}
        self.stage = [{"rank": 1, "chunk_id": "MAN-X#p342#04"}, {"rank": 2, "chunk_id": "MAN-X#p393#01"}]
        self.sent = [{"parent_chunk_id": "MAN-X#p32#P", "document_id": "MAN-X", "pdf_page": 32}]

    def test_top1_added_at_end(self):
        evidence, log = jb.bm25_slots(self.sent, self.stage, self.chunks, self.parents, 1)
        self.assertEqual([e["parent_chunk_id"] for e in evidence], ["MAN-X#p32#P", "MAN-X#p342#P"])
        self.assertEqual(log["added"], ["MAN-X#p342#P"])
        self.assertEqual(evidence[1]["pdf_page"], 342)
        self.assertIs(evidence[1]["_record"], self.parents["MAN-X#p342#P"])

    def test_top2(self):
        evidence, log = jb.bm25_slots(self.sent, self.stage, self.chunks, self.parents, 2)
        self.assertEqual(log["added"], ["MAN-X#p342#P", "MAN-X#p393#P"])
        self.assertEqual(len(evidence), 3)

    def test_already_sent_is_covered(self):
        sent = self.sent + [{"parent_chunk_id": "MAN-X#p342#P", "document_id": "MAN-X", "pdf_page": 342}]
        evidence, log = jb.bm25_slots(sent, self.stage, self.chunks, self.parents, 1)
        self.assertEqual(evidence, sent)
        self.assertEqual(log["covered"], ["MAN-X#p342#P"])
        self.assertEqual(log["added"], [])

    def test_no_stage_or_zero_top(self):
        self.assertEqual(jb.bm25_slots(self.sent, None, self.chunks, self.parents, 1)[0], self.sent)
        self.assertEqual(jb.bm25_slots(self.sent, self.stage, self.chunks, self.parents, 0)[0], self.sent)

    def test_default_on_and_assist_key(self):
        self.assertEqual(jb.DEFAULTS.get("bm25_slot"), {"top": 1})
        self.assertIn("bm25_slot", jb.ASSIST_KEYS)


if __name__ == "__main__":
    unittest.main()
