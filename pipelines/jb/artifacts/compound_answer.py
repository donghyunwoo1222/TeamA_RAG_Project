"""jb compound Step 4: item-level answer comparison of two stage4_eval.py configs (read-only).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_answer.py --a s3_compound --b s4_answer_parts

Reads data/.eval/stage4/<config>/run*.jsonl (item_verdicts from --item-judge) and prints, per config / set /
run: Answer Acc (stage4_eval summary.json), item answer rate / wrong / missing (compound_eval),
answers with an "확인되지 않습니다" item, abstentions, rows whose answer call got the item list
(generation.answer_parts >= 2), and per-question item verdict changes. Ids only, no question text.
"""

import argparse
import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STAGE4 = ROOT / "data" / ".eval" / "stage4"
SETS = ("compound_eval", "portal31")
UNCONFIRMED = "확인되지 않습니다"


def runs(config):
    out = {}
    for path in sorted((STAGE4 / config).glob("run*.jsonl")):
        if path.stem[3:].isdigit():
            out[int(path.stem[3:])] = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
    return out


def as_dict(value):
    if isinstance(value, dict):
        return value
    try:
        return ast.literal_eval(value) if value else {}
    except (ValueError, SyntaxError):
        return {}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", default="s3_compound")
    parser.add_argument("--b", default="s4_answer_parts")
    args = parser.parse_args()
    items = defaultdict(dict)       # (config, qid) -> run -> item verdicts
    print("| 구성 | 질문셋 | run | 문항 | Answer Acc | 항목 답변률 | 항목 틀림 | 항목 빠짐 | 일부 항목 '확인되지 않습니다' | 거절 | 항목 목록 받은 행 |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for config in dict.fromkeys((args.a, args.b)):
        summary = json.loads((STAGE4 / config / "summary.json").read_text(encoding="utf-8"))["metrics"]
        for n, rows in runs(config).items():
            for s in SETS:
                sel = [r for r in rows if r["set"] == s]
                if not sel:
                    continue
                judged = [v for r in sel for v in (r.get("item_verdicts") or [])]
                for r in sel:
                    if r.get("item_verdicts"):
                        items[(config, r["id"])][n] = r["item_verdicts"]
                acc = summary[s][str(n)]["answer_accuracy"]
                rate = (f"{sum(v == 'answered' for v in judged) / len(judged):.3f} "
                        f"({sum(v == 'answered' for v in judged)}/{len(judged)})") if judged else "-"
                unconf = sum(bool(r.get("answer")) and UNCONFIRMED in r["answer"] for r in sel)
                given = sum((as_dict(r.get("generation")).get("answer_parts") or 0) >= 2 for r in sel)
                print(f"| {config} | {s} | run{n} | {len(sel)} | {acc:.3f} | {rate} | "
                      f"{sum(v == 'wrong' for v in judged) if judged else '-'} | "
                      f"{sum(v == 'missing' for v in judged) if judged else '-'} | {unconf} | "
                      f"{sum(bool(r['abstained']) for r in sel)} | {given} |")
    print()
    print("item verdict changes (run1/run2):")
    for (config, qid) in sorted({k for k in items if k[0] == args.a}, key=lambda k: k[1]):
        a, b = items[(args.a, qid)], items.get((args.b, qid), {})
        if [a.get(n) for n in sorted(a)] != [b.get(n) for n in sorted(b)]:
            print(f"- {qid}: {args.a} {[a.get(n) for n in sorted(a)]} -> {args.b} {[b.get(n) for n in sorted(b)]}")


if __name__ == "__main__":
    main()
