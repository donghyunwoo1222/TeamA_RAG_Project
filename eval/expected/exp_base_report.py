"""Per-structure / per-question summary of data/.eval/stage4/exp_base/run<N>.jsonl on expected-100."""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
run = sys.argv[1] if len(sys.argv) > 1 else "run2"
qs = {r["id"]: r for r in map(json.loads, open(ROOT / "eval/expected/expected-100.jsonl", encoding="utf-8"))}
path = ROOT / f"data/.eval/stage4/exp_base/{run}.jsonl"
rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
print("rows", len(rows), "ids in set", sum(r["id"] in qs for r in rows))
summary = json.load(open(path.with_name("summary.json"), encoding="utf-8"))
m = summary["metrics"]["all"].get(run[3:])
if m:
    print({k: m[k] for k in ("answer_accuracy", "evidence_at5", "score", "p50_s", "p95_s",
                             "input_tokens_per_q", "output_tokens_per_q", "cost_usd_per_q", "verdicts", "confusion")})
S = {"correct": 1, "partial": .5, "wrong": 0}
by = defaultdict(list)
for r in rows:
    if r["id"] in qs and r.get("verdict") in S:
        by[qs[r["id"]]["structure"]].append(r)
for s, rs in sorted(by.items()):
    c = sum(r["verdict"] == "correct" for r in rs)
    p = sum(r["verdict"] == "partial" for r in rs)
    print(f"| {s} | {len(rs)} | {c} | {p} | {len(rs)-c-p} | {sum(S[r['verdict']] for r in rs)/len(rs):.3f} |")
for r in rows:
    if r.get("verdict") != "correct":
        print(r["id"], qs.get(r["id"], {}).get("structure"), r.get("verdict"),
              "abstained" if r["abstained"] else "", "|", r.get("verdict_reason"))
