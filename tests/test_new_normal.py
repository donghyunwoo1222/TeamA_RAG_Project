import json
import os
import unittest
from unittest.mock import patch

from pipelines import new_normal as nn

KEY = "eval/brother10-public-v2-answer-key-review.jsonl"


class FakePipeline:
    def __init__(self, name, error=None):
        self.name, self.error, self.questions = name, error, []

    def answer(self, question):
        self.questions.append(question)
        if self.error:
            raise self.error
        return {"answer": f"{self.name} answer", "evidence": [], "abstained": False,
                "usage": {"model": "gpt-6-luna", "input_tokens": 1, "output_tokens": 1, "total_tokens": 2,
                          "embedding_model": "text-embedding-3-small"}}


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"NEW_NORMAL_ROUTE": "auto"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.log = patch.object(nn, "write_log")
        self.logged = self.log.start()
        self.addCleanup(self.log.stop)

    def run_with(self, question, sa_error=None, dhs_error=None, top="MAN-LASER-CVL2508"):
        sa, dhs = FakePipeline("sa", sa_error), FakePipeline("dhs", dhs_error)
        with patch.dict(nn.PIPELINES, {"sa": lambda: sa, "dhs": lambda: dhs}), \
                patch.object(nn, "bm25_top_document", return_value=top):
            return nn.answer(question), sa, dhs

    def test_keywords_go_to_dhs(self):
        for question in ("빠른 설정 가이드에서 전화선 연결 단계를 해야 하나요?",
                         "HL-L2464DW를 처음 설치할 때 보호 테이프 외에 무엇을 분리하나요?",
                         "DCPT730DW 잉크 탱크를 다 채우고 나면 그다음엔 뭘 하나요?",
                         "MFC-L2885DW에서 화면 언어를 바꾸는 방법",
                         "DCP-L2640 수동 무선 설정 방법"):
            self.assertEqual(nn.choose(question), ("dhs", "keyword"), question)

    def test_bm25_top_qsg_goes_to_dhs_else_sa(self):
        with patch.object(nn, "bm25_top_document", return_value="QSG-LASER-CVL2480"):
            self.assertEqual(nn.choose("DCP-L2600D 용지함에 용지 넣는 방법"), ("dhs", "bm25_top1"))
        for top in ("MAN-LASER-CVL2508", None):
            with patch.object(nn, "bm25_top_document", return_value=top):
                self.assertEqual(nn.choose("MFC-L2805DW의 피크 소비 전력은 얼마입니까?"), ("sa", "default"))

    def test_forced_route(self):
        with patch.dict(os.environ, {"NEW_NORMAL_ROUTE": "sa"}):
            self.assertEqual(nn.choose("빠른 설정 가이드 질문"), ("sa", "forced"))
        with patch.dict(os.environ, {"NEW_NORMAL_ROUTE": "bad"}), self.assertRaises(ValueError):
            nn.choose("질문")

    def test_answer_returns_the_chosen_response_unchanged(self):
        response, sa, dhs = self.run_with("MFC-L2805DW의 피크 소비 전력은 얼마입니까?")
        self.assertEqual(response["answer"], "sa answer")
        self.assertEqual((len(sa.questions), len(dhs.questions)), (1, 0))
        self.assertNotIn("route", response)                          # route only in the log
        self.assertEqual(self.logged.call_args[0][0]["route"], "sa")

    def test_failure_falls_back_to_the_other_pipeline(self):
        response, sa, dhs = self.run_with("빠른 설정 가이드 질문", dhs_error=RuntimeError("down"))
        self.assertEqual(response["answer"], "sa answer")
        record = self.logged.call_args[0][0]
        self.assertEqual((record["route"], record["fallback"]), ("sa", "sa"))
        self.assertIn("RuntimeError", record["error"])

    def test_answer_key_routing(self):
        """v2 answer key: the 10 QSG questions go to dhs, the other 40 to sa (keywords + real BM25)."""
        with open(KEY, encoding="utf-8") as stream:
            questions = [json.loads(line) for line in stream if line.strip()]
        wrong = [q["id"] for q in questions
                 if (nn.choose(q["question"])[0] == "dhs") != q["id"].startswith("NEW-QSG")]
        self.assertEqual(wrong, [])

    def test_settings_apply_only_during_the_call(self):
        names = ("SA_DATASET_VERSION", *nn.DHS_DEFAULTS)
        with patch.dict(os.environ, {}, clear=False):
            for name in names:
                os.environ.pop(name, None)
            seen = {}

            def record(question):
                seen.update({name: os.environ.get(name) for name in names})
                return FakePipeline("dhs").answer(question)

            dhs = FakePipeline("dhs")
            dhs.answer = record
            with patch.dict(nn.PIPELINES, {"dhs": lambda: dhs}):
                nn.call("dhs", "질문")
            self.assertEqual({k: seen[k] for k in nn.DHS_DEFAULTS}, nn.DHS_DEFAULTS)   # README setup inside
            for name in names:
                self.assertNotIn(name, os.environ)                    # nothing leaks to dh / other pipelines
            with patch.dict(os.environ, {"DH_QSG_MODE": "steps"}):
                self.assertEqual(nn.dhs_env()["DH_QSG_MODE"], "steps")   # environment wins


if __name__ == "__main__":
    unittest.main()
