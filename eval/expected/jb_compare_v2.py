"""Compare graded stage4 runs on expected-100 against the baseline run (exp_base run2).

Usage: .venv/Scripts/python.exe eval/expected/jb_compare_v2.py exp_base:2 exp_new:1 [exp_new_expand:1]
Prints per-config metrics, the answerable-abstained count and per-question verdict changes vs the first.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipelines" / "jb" / "artifacts"))
sys.path.insert(0, str(ROOT))
import stage4_eval as s4  # noqa: E402

questions = s4.load_questions(["eval/expected/expected-100.jsonl"], s4.DEFAULT_KEY)
by_id = {q["id"]: q for q in questions}
specs = [a.split(":") for a in sys.argv[1:]]
runs = {f"{c}:{n}": s4.read_jsonl(s4.OUT_DIR / c / f"run{n}.jsonl") for c, n in specs}

print("| 구성 | Answer | Evidence@5 | 점수 | P50 | P95 | 입력 토큰/문항 | 출력 토큰/문항 | 답있음·거절 | 답없음·응답 | 판정 |")
for name, rows in runs.items():
    m = s4.set_metrics(rows, by_id)
    c = m["confusion"]
    print(f"| {name} | {m['answer_accuracy']:.3f} | {m['evidence_at5']:.3f} | {m['score']:.1f} | {m['p50_s']:.1f} | "
          f"{m['p95_s']:.1f} | {m['input_tokens_per_q']:,.0f} | {m['output_tokens_per_q']:,.0f} | "
          f"{c.get('answerable/abstained', 0)} | {c.get('no_answer/answered', 0)} | {m['verdicts']} |")

base_name, base = next(iter(runs.items()))
base = {r["id"]: r for r in base}
for name, rows in list(runs.items())[1:]:
    print(f"\n## {base_name} -> {name}")
    for r in rows:
        b = base[r["id"]]
        q = by_id[r["id"]]
        dv = s4.SCORE.get(r.get("verdict"), 0) - s4.SCORE.get(b.get("verdict"), 0)
        eb = s4.evidence_hit(b, q) if q["answerable"] and q["gold"] else None
        er = s4.evidence_hit(r, q) if q["answerable"] and q["gold"] else None
        if dv or eb != er:
            print(f"{r['id']} {q['type']}: {b.get('verdict')}->{r.get('verdict')} ev {eb}->{er} "
                  f"abst {b['abstained']}->{r['abstained']} | {(r.get('verdict_reason') or '')[:90]}")
