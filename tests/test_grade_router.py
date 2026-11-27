"""eval/grade_results.py router / assist metrics (no judge call: only the metric functions are tested)."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("grade_results", ROOT / "eval" / "grade_results.py")
gr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gr)


def question(qid, text, gold, answerable=True, **extra):
    return {"id": qid, "question": text, "answer_hint": "", "answerable": answerable, "gold": gold, **extra}


QUESTIONS = {
    "Q1": question("Q1", "Q1 토너  교체?", [("QSG-A", 3)]),
    "Q2": question("Q2", "Q2 용지 크기?", [("MAN-C", 10)]),
    "Q3": question("Q3", "Q3 무게와 소음?", [("MAN-C", 20), ("BRO-B", 2)]),
    "Q4": question("Q4", "Q4 없는 기능?", [], answerable=False),
    "Q5": question("Q5", "Q5 로그 없음?", [("MAN-C", 1)]),
}

PARENT_PAGES = {"P_qsg3": ("QSG-A", 3, 3), "P_bro1": ("BRO-B", 1, 1), "P_man10": ("MAN-C", 9, 11),
                "P_man20": ("MAN-C", 21, 21), "P_qsg9": ("QSG-A", 9, 9)}

LOG = [
    # Q1: an older line before --since (ignored), then two lines after it (the last one wins)
    {"ts": "2026-11-26T10:00:00", "question": "Q1 토너 교체?", "router": {"enabled": True, "routes": ["brochure"]}},
    {"ts": "2026-11-27T10:00:00", "question": "Q1 토너 교체?", "router": {"enabled": True, "routes": ["brochure"]}},
    {"ts": "2026-11-27T10:05:00", "question": "Q1 토너 교체?",
     "router": {"enabled": True, "routes": ["qsg"], "added": ["P_qsg3"]},
     "assist": {"router": {"added": ["P_qsg3"], "cited": ["P_qsg3"]}}},
    {"ts": "2026-11-27T10:06:00", "question": "Q2 용지 크기?",
     "router": {"enabled": True, "routes": ["brochure"]},
     "assist": {"router": {"added": ["P_bro1"], "cited": []},
                "ask_slots": {"segments": ["a", "b"], "added": ["P_man10"], "cited": ["P_man10"]}}},
    {"ts": "2026-11-27T10:07:00", "question": "Q3 무게와 소음?", "router": {"enabled": False},
     "assist": {"followup": {"mode": "terms", "added": ["P_man20"], "cited": []}}},
    # Q4: older log shape - no router key, route.routes instead
    {"ts": "2026-11-27T10:08:00", "question": "Q4 없는 기능?", "route": {"routes": ["qsg"]},
     "assist": {"router": {"added": ["P_qsg9"], "cited": ["P_qsg9"]}}},
]

ROWS_VERDICTS = {"Q1": "correct", "Q2": "partial", "Q3": "wrong", "Q4": "correct", "Q5": "correct"}


def rows():
    return [{"id": qid, "verdict": v, "answer": "", "evidence": [], "abstained": False}
            for qid, v in ROWS_VERDICTS.items()]


class GradeRouterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log_path = Path(tmp.name) / "retrieval.jsonl"
        self.log_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in LOG) + "not json\n",
                                 encoding="utf-8")
        self.log = gr.load_log(self.log_path, "2026-11-27")

    def test_load_log_since_and_last_wins(self):
        self.assertEqual(len(self.log), 4)
        self.assertEqual(self.log["Q1 토너 교체?"]["router"]["routes"], ["qsg"])
        everything = gr.load_log(self.log_path)
        self.assertEqual(everything["Q1 토너 교체?"]["ts"], "2026-11-27T10:05:00")

    def test_gold_routes(self):
        self.assertEqual(gr.gold_routes(QUESTIONS["Q1"]), {"qsg"})
        self.assertEqual(gr.gold_routes(QUESTIONS["Q2"]), {"none"})
        self.assertEqual(gr.gold_routes(QUESTIONS["Q3"]), {"brochure"})          # MAN + BRO: not MAN only
        self.assertIsNone(gr.gold_routes(QUESTIONS["Q4"]))                       # no-answer question
        self.assertIsNone(gr.gold_routes(question("X", "x", [])))                # no gold
        self.assertEqual(gr.gold_routes(question("X", "x", [("QSG-A", 1), ("BRO-B", 2)])), {"qsg", "brochure"})
        self.assertEqual(gr.gold_routes(question("X", "x", [("MAN-C", 1)], route="qsg")), {"qsg"})
        self.assertEqual(gr.gold_routes(question("X", "x", [], route=["brochure", "qsg"])), {"qsg", "brochure"})
        self.assertEqual(gr.gold_routes(question("X", "x", [("QSG-A", 1)], route=[])), {"none"})

    def test_predicted_routes(self):
        self.assertEqual(gr.predicted_routes({"router": {"routes": ["qsg", "brochure"]}}), {"qsg", "brochure"})
        self.assertEqual(gr.predicted_routes({"route": {"routes": ["qsg"]}}), {"qsg"})
        self.assertEqual(gr.predicted_routes({"router": {"enabled": False}}), {"none"})
        self.assertEqual(gr.predicted_routes({}), {"none"})

    def test_router_metrics(self):
        data = rows()
        m = gr.router_metrics(data, QUESTIONS, self.log, PARENT_PAGES)
        self.assertEqual((m["matched"], m["unmatched"], m["route_graded"]), (4, 1, 3))
        val = lambda item: (item["num"], item["den"])  # noqa: E731
        self.assertEqual(val(m["per_route"]["qsg"]["precision"]), (1, 1))
        self.assertEqual(val(m["per_route"]["qsg"]["recall"]), (1, 1))
        self.assertEqual(val(m["per_route"]["brochure"]["precision"]), (0, 1))
        self.assertEqual(val(m["per_route"]["brochure"]["recall"]), (0, 1))
        self.assertEqual({k: v for k, v in m["confusion"].items() if v},
                         {("qsg", "qsg"): 1, ("brochure", "none"): 1, ("none", "brochure"): 1})
        router = m["stages"]["router"]
        self.assertEqual((router["ran"], router["with_added"]), (3, 3))
        self.assertEqual(val(router["evidence_hit"]), (1, 2))   # Q4 (no answer) is not judged
        self.assertEqual(val(router["cited"]), (2, 3))
        self.assertEqual(val(router["correct"]), (2, 3))        # partial is not correct
        ask = m["stages"]["ask_slots"]
        self.assertEqual((ask["ran"], val(ask["evidence_hit"]), val(ask["cited"]), val(ask["correct"])),
                         (1, (1, 1), (1, 1), (0, 1)))           # gold p.10 inside the parent span 9-11
        fol = m["stages"]["followup"]
        self.assertEqual((fol["ran"], val(fol["evidence_hit"]), val(fol["cited"]), val(fol["correct"])),
                         (1, (0, 1), (0, 1), (0, 1)))
        self.assertEqual(val(m["branched"]), (2, 3))
        self.assertEqual(val(m["straight"]), (0, 1))
        by_id = {r["id"]: r for r in data}
        self.assertEqual(gr.route_cells(by_id["Q1"]["route"]), ("qsg / qsg", "1", "1"))
        self.assertEqual(gr.route_cells(by_id["Q2"]["route"]), ("brochure / none", "1", "0"))
        self.assertEqual(gr.route_cells(by_id["Q3"]["route"]), ("none / brochure", "-", "-"))
        self.assertEqual(gr.route_cells(by_id["Q4"]["route"]), ("qsg / 제외", "1", "1"))
        self.assertEqual(gr.route_cells(by_id["Q5"]["route"]), ("로그 없음", "-", "-"))

    def test_without_index_only_evidence_hit_unavailable(self):
        m = gr.router_metrics(rows(), QUESTIONS, self.log, None)
        self.assertIsNone(m["stages"]["router"]["evidence_hit"])
        self.assertEqual(m["stages"]["router"]["cited"]["num"], 2)
        text = "\n".join(gr.router_section(m, "retrieval.jsonl", "2026-11-27"))
        self.assertIn("## 라우터·보조 단계", text)
        self.assertIn("| 라우터 근거 적중 (추가 부모 중 정답 쪽 포함) | 계산 불가 |", text)
        self.assertIn("| 라우터 답 반영 (cited / added) | 66.7% (2/3) |", text)

    def test_section_render(self):
        m = gr.router_metrics(rows(), QUESTIONS, self.log, PARENT_PAGES)
        text = "\n".join(gr.router_section(m, "retrieval.jsonl", "2026-11-27"))
        self.assertIn("| qsg | 100.0% (1/1) | 100.0% (1/1) |", text)
        self.assertIn("| brochure | 0 | 0 | 1 |", text)
        self.assertIn("| ask_slots | 1 | 1 | 100.0% (1/1) | 100.0% (1/1) | 0.0% (0/1) |", text)


if __name__ == "__main__":
    unittest.main()
