import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pipelines import dhs
from pipelines.dhs import llm_log, settings
from pipelines.dhs.official import EVALUATION_EVENTS, embed, record_evaluation_event, request_answer


def fake_usage():
    return SimpleNamespace(input_tokens=1200, output_tokens=80, total_tokens=1280,
                           input_tokens_details=SimpleNamespace(cached_tokens=1024),
                           output_tokens_details=SimpleNamespace(reasoning_tokens=30))


class FakeClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.responses = SimpleNamespace(create=self.create)
        self.embeddings = SimpleNamespace(create=self.embed)

    def create(self, **kwargs):
        if self.fail:
            raise TimeoutError("provider timeout")
        output = {"answer": "최대 100개", "abstained": False, "citations": ["MAN#p188"]}
        return SimpleNamespace(status="completed", model="gpt-6-luna", output_text=json.dumps(output, ensure_ascii=False),
                               usage=fake_usage())

    def embed(self, **kwargs):
        rows = [SimpleNamespace(index=i, embedding=[0.1, 0.2]) for i in range(len(kwargs["input"]))]
        return SimpleNamespace(model=kwargs["model"], data=rows, usage=SimpleNamespace(prompt_tokens=12, total_tokens=12))


class LlmLogTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.patches = [patch.object(llm_log, "LOG_DIR", Path(self.dir.name)),
                        patch.dict(os.environ, {"OPENAI_API_KEY": "sk-secret-value", "DH_LLM_LOG": "full", "DH_ANSWER_POLICY": "v1"})]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.dir.cleanup()

    def lines(self):
        path = llm_log.log_path()
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def ask(self, client, question="차단 목록은 최대 몇 개?"):
        def answer_question(text):
            embed(client, [text], timeout=1)
            request_answer(client, {"question": text, "pages": {"MAN#p188": "본문"}}, {"type": "object"}, " 규칙")
            record_evaluation_event("no_valid_citations")
            return {"answer": "보류", "abstained": True, "evidence": [], "retrieved_chunk_ids": ["MAN#p188"],
                    "usage": {"input_tokens": 1200, "output_tokens": 80}}

        with patch.object(dhs, "answer_question", answer_question):
            return dhs.answer(question)

    def test_full_records_payload_output_usage_and_events(self):
        result = self.ask(FakeClient())
        (record,) = self.lines()
        self.assertEqual(result["usage"]["trace_id"], record["trace_id"])
        self.assertEqual(result["usage"]["llm_calls"]["calls"], 1)
        self.assertEqual([call["kind"] for call in record["calls"]], ["embedding", "answer"])
        call = record["calls"][1]
        self.assertEqual(call["request"]["input"]["pages"], {"MAN#p188": "본문"})
        self.assertTrue(call["request"]["instructions"].endswith(" 규칙"))
        self.assertEqual(call["response"]["output_text"]["answer"], "최대 100개")
        self.assertEqual(call["usage"]["cached_tokens"], 1024)
        self.assertEqual(call["usage"]["reasoning_tokens"], 30)
        self.assertEqual(record["calls"][0]["request"]["input"], ["차단 목록은 최대 몇 개?"])
        self.assertNotIn("embedding", json.dumps(record["calls"][0]["request"]))
        self.assertEqual(record["events"], ["no_valid_citations"])
        self.assertTrue(record["result"]["abstained"])
        self.assertEqual(record["settings"]["OPENAI_API_KEY"], "set")
        self.assertNotIn("sk-secret-value", llm_log.log_path().read_text(encoding="utf-8"))

    def test_meta_omits_payloads(self):
        with patch.dict(os.environ, {"DH_LLM_LOG": "meta"}):
            self.ask(FakeClient())
        (record,) = self.lines()
        self.assertNotIn("request", record["calls"][1])
        self.assertNotIn("response", record["calls"][1])
        self.assertNotIn("answer", record["result"])
        self.assertGreater(record["calls"][1]["request_chars"], 0)

    def test_off_writes_nothing_and_keeps_usage(self):
        with patch.dict(os.environ, {"DH_LLM_LOG": "off"}):
            result = self.ask(FakeClient())
        self.assertEqual(self.lines(), [])
        self.assertNotIn("trace_id", result["usage"])

    def test_failed_call_is_logged_and_raised(self):
        with self.assertRaises(TimeoutError):
            self.ask(FakeClient(fail=True))
        (record,) = self.lines()
        self.assertEqual(record["calls"][-1]["status"], "error")
        self.assertIn("TimeoutError", record["error"])

    def test_outer_evaluation_events_still_receive_rules(self):
        outer = []
        token = EVALUATION_EVENTS.set(outer)
        try:
            self.ask(FakeClient())
        finally:
            EVALUATION_EVENTS.reset(token)
        self.assertEqual(outer, ["no_valid_citations"])
        self.assertEqual(self.lines()[0]["events"], ["no_valid_citations"])

    def test_log_failure_does_not_fail_answer(self):
        with patch.object(llm_log, "log_path", side_effect=OSError("disk full")):
            result = self.ask(FakeClient())
        self.assertTrue(result["abstained"])


class SettingsTest(unittest.TestCase):
    def test_invalid_values_fail_together(self):
        with patch.dict(os.environ, {"DH_LLM_LOG": "verbose", "DH_SEARCH_SUPPLEMENT": "yes"}):
            with self.assertRaises(ValueError) as error:
                settings.validate_settings()
        self.assertIn("DH_LLM_LOG='verbose'", str(error.exception))
        self.assertIn("DH_SEARCH_SUPPLEMENT='yes'", str(error.exception))

    def test_env_file_choice_and_summary_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env.eval"
            path.write_text("DH_LLM_LOG=meta\nOPENAI_API_KEY=sk-file\n", encoding="utf-8")
            clean = {k: v for k, v in os.environ.items() if k not in settings.SETTINGS}
            with patch.dict(os.environ, {**clean, "DH_ENV_FILE": str(path), "DH_QSG_MODE": "hybrid"}, clear=True):
                settings.validate_settings()
                summary = settings.settings_summary()
        self.assertIn("DH_LLM_LOG=meta (.env.eval)", summary)
        self.assertIn("DH_QSG_MODE=hybrid (shell)", summary)
        self.assertIn("OPENAI_API_KEY=set (.env.eval)", summary)
        self.assertNotIn("sk-file", summary)

    def test_missing_env_file_is_reported(self):
        with patch.dict(os.environ, {"DH_ENV_FILE": "no-such.env"}):
            with self.assertRaises(ValueError) as error:
                settings.validate_settings()
        self.assertIn("no-such.env not found", str(error.exception))


if __name__ == "__main__":
    unittest.main()
