import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("dhs_v2_trace", Path(__file__).resolve().parents[1] / "eval/dhs_v2/trace.py")
trace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trace)

P1 = {"document_id": "MAN-LASER-CVL2508", "pdf_page": 175}
P2 = {"document_id": "MAN-LASER-CVL2508", "pdf_page": 212}


def log(pages, kind="answer", usage=None):
    payload = {"pages": {f"{p['document_id']}#p{p['pdf_page']}": "text" for p in pages}}
    return {"calls": [
        {"kind": "embedding", "usage": {"total_tokens": 50}},
        {"kind": kind, "usage": usage or {"input_tokens": 1000, "output_tokens": 80, "cached_tokens": 600},
         "request": {"input": payload}},
    ]}


class TraceTest(unittest.TestCase):
    QUESTION = {"id": "Q", "items": [{"ask": "벨 시간", "gold": [P1]}, {"ask": "외선", "gold": [P2]}]}

    def result(self, retrieved, evidence, **usage):
        return {"retrieved_chunk_ids": retrieved, "evidence": evidence, "abstained": False,
                "usage": {"total_tokens": 1080, **usage}}

    def test_stages_per_item(self):
        keys = ["MAN-LASER-CVL2508#p175", "MAN-LASER-CVL2508#p212"]
        # Both retrieved; only p175 reached the model and was cited.
        row = trace.trace_question(self.QUESTION, self.result(keys, [P1]), log([P1]), {"verdict": "partial"})
        self.assertEqual([i["stage"] for i in row["items"]], ["ok", "input reduction"])
        # p212 reached the model but was not cited.
        row = trace.trace_question(self.QUESTION, self.result(keys, [P1]), log([P1, P2]), None)
        self.assertEqual(row["items"][1]["stage"], "generation/validation")
        # p212 never retrieved.
        row = trace.trace_question(self.QUESTION, self.result(keys[:1], [P1]), log([P1]), None)
        self.assertEqual(row["items"][1]["stage"], "retrieval")

    def test_rule_answer_has_no_model_input(self):
        result = self.result(["MAN-LASER-CVL2508#p175"], [], llm_skipped=True)
        row = trace.trace_question({"id": "Q", "gold": [P1]}, result, {"calls": [{"kind": "embedding", "usage": {"total_tokens": 30}}]}, None)
        self.assertIsNone(row["items"][0]["b"])
        self.assertEqual(row["items"][0]["stage"], "rule")
        self.assertEqual(row["tokens"]["api_total"], 30)

    def test_tokens_sum_generation_and_embedding(self):
        row = trace.trace_question(self.QUESTION, self.result([], []), log([P1]), None)
        self.assertEqual(row["tokens"], {"gen_in": 1000, "gen_out": 80, "embed": 50, "cached": 600, "calls": 1,
                                         "api_total": 1130, "reported": 1080})

    def test_compound_input_pages_are_read_from_items(self):
        trace_row = {"calls": [{"kind": "compound_answer", "usage": {"input_tokens": 10, "output_tokens": 1},
                                "request": {"input": {"items": {"item_1": {"pages": {"MAN-LASER-CVL2508#p212": "2"}}}}}}]}
        self.assertEqual(trace.sent_pages(trace_row), {"MAN-LASER-CVL2508#p212"})


if __name__ == "__main__":
    unittest.main()
