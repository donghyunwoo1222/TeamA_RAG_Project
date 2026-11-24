import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main

RESPONSE = {"answer": "약 920 W입니다.", "evidence": [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 622}],
            "abstained": False, "usage": {"model": "gpt-6-luna", "input_tokens": 10, "output_tokens": 5,
                                          "total_tokens": 15, "embedding_model": "text-embedding-3-small"}}


class InvokeLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.object(main, "LOG_DIR", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def records(self, pipeline):
        files = list((Path(self.tmp.name) / pipeline).glob("invoke-*.jsonl"))
        self.assertEqual(len(files), 1)
        return [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]

    def test_serve_logs_question_response_and_request_metadata(self):
        answer = main.logged_answer(lambda question: RESPONSE, "sa", "serve")
        client = TestClient(main.create_app(answer))
        reply = client.post("/agent/invoke", json={"question": " MFC-L2805DW 피크 전력? ", "request_id": "r-1"})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json(), RESPONSE)                        # the response is unchanged
        [record] = self.records("sa")
        self.assertEqual((record["mode"], record["request_id"], record["status"]), ("serve", "r-1", "ok"))
        self.assertEqual(record["question"], "MFC-L2805DW 피크 전력?")
        self.assertEqual(record["response"], RESPONSE)
        self.assertIsNotNone(record["client"])
        self.assertGreater(record["response_bytes"], 0)
        self.assertIn("+09:00", record["ts"])                           # KST timestamp
        self.assertEqual(client.get("/health").json(), {"status": "ok"})
        self.assertEqual(len(self.records("sa")), 1)                    # /health is not logged

    def test_error_is_logged_and_still_raised(self):
        def broken(question):
            raise FileNotFoundError("index missing")

        client = TestClient(main.create_app(main.logged_answer(broken, "dhs", "serve")))
        self.assertEqual(client.post("/agent/invoke", json={"question": "질문"}).status_code, 503)
        [record] = self.records("dhs")
        self.assertEqual(record["status"], "error")
        self.assertIn("FileNotFoundError", record["error"])
        self.assertNotIn("response", record)

    def test_log_failure_never_fails_the_answer(self):
        with patch.object(main, "log_path", side_effect=OSError("disk full")):
            self.assertEqual(main.logged_answer(lambda q: RESPONSE, "jb", "question")("질문"), RESPONSE)

    def test_eval_passes_question_ids(self):
        path = Path(self.tmp.name) / "q.jsonl"
        path.write_text(json.dumps({"id": "DEV-01", "question": "질문"}, ensure_ascii=False) + "\n", encoding="utf-8")
        with patch("builtins.print"):
            main.evaluate(main.logged_answer(lambda q: RESPONSE, "new_normal", "eval"), path)
        [record] = self.records("new_normal")
        self.assertEqual((record["mode"], record["request_id"]), ("eval", "DEV-01"))


if __name__ == "__main__":
    unittest.main()
