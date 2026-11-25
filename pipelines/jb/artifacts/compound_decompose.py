"""jb compound Step 2: measure the decompose call only (no search change).

Question sets (Step 1's compound_eval.jsonl / portal31.jsonl did not exist yet, so they are built here from
their Step 1 sources): portal31 = eval/dhs-portal-queries-2026-11-24.md rows 3..33 (portal-01..31; rows 1-2
are offline duplicates), compound_eval = Step 1's listed answer-key ids + portal 16/17/18/20/26/27.
EXPECTED holds the hand-labelled number of sub-items per question.

Usage (project root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_decompose.py --repeat 2
Files: data/.eval/compound_decompose/r<N>.jsonl and detail.md (with question text, ignored by Git);
the summary table is printed (ids only) for compound_decompose.md.
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pipelines.jb import rewrite as rw  # noqa: E402

OUT = ROOT / "data" / ".eval" / "compound_decompose"
KEY_IDS = ["D1-02", "D1-06", "D1-08", "D1-11", "D1-17", "D1-19", "D1-22", "D1-25", "D1-29", "D1-30",
           "DEV-06", "DEV-07", "DEV-08"]
PORTAL_COMPOUND = [16, 17, 18, 20, 26, 27]           # Step 1 list
PORTAL_TWO = {16, 17, 18, 19, 20, 25, 26, 27}        # portal questions with two sub-items (hand label)


def load():
    rows = []
    for line in (ROOT / "eval" / "dhs-portal-queries-2026-11-24.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|[^|]*\|[^|]*\|([^|]*)\|", line)
        if m and int(m.group(1)) >= 3:
            n = int(m.group(1)) - 2
            rows.append({"id": f"portal-{n:02d}", "set": "portal31", "question": m.group(2).strip(),
                         "expected": 2 if n in PORTAL_TWO else 1, "compound": n in PORTAL_COMPOUND})
    key = {d["id"]: d for d in map(json.loads, (ROOT / "eval" / "brother10-public-v2-answer-key-review.jsonl")
                                   .read_text(encoding="utf-8").splitlines()) if d.get("id") in KEY_IDS}
    rows += [{"id": i, "set": "key", "question": key[i]["question"], "expected": 2, "compound": True}
             for i in KEY_IDS]
    return rows


def run(repeat):
    from concurrent.futures import ThreadPoolExecutor

    OUT.mkdir(parents=True, exist_ok=True)
    rows = load()
    for r in range(1, repeat + 1):
        with ThreadPoolExecutor(max_workers=4) as pool:
            outs = list(pool.map(lambda q: rw.rewrite(q["question"], "decompose"), rows))
        with open(OUT / f"r{r}.jsonl", "w", encoding="utf-8") as f:
            for q, out in zip(rows, outs):
                f.write(json.dumps({**q, **out}, ensure_ascii=False) + "\n")
        print(f"run {r}: {sum(o['ok'] for o in outs)}/{len(outs)} ok")


def report(repeat):
    runs = [[json.loads(x) for x in (OUT / f"r{r}.jsonl").read_text(encoding="utf-8").splitlines()]
            for r in range(1, repeat + 1)]
    lines = ["| id | 질문셋 | 기대 | " + " | ".join(f"r{r} parts (models)" for r in range(1, repeat + 1)) + " |",
             "| --- | --- | ---: | " + " | ".join("---" for _ in runs) + " |"]
    detail = ["# decompose 상세 (질문 문장 포함, Git 제외)", ""]
    for i, q in enumerate(runs[0]):
        cells = []
        for run_rows in runs:
            o = run_rows[i]
            cells.append(f"{len(o['parts'])} (" + "; ".join(",".join(p["models"]) or "-" for p in o["parts"]) + ")"
                         + ("" if o["ok"] else f" 실패:{o['error'][:30]}"))
        group = "compound_eval" if q["compound"] and q["set"] == "key" else q["set"] + (
            "+compound" if q["compound"] else "")
        lines.append(f"| {q['id']} | {group} | {q['expected']} | " + " | ".join(cells) + " |")
        detail += [f"## {q['id']} (기대 {q['expected']})", q["question"], ""]
        for r, run_rows in enumerate(runs, 1):
            o = run_rows[i]
            detail.append(f"- r{r} ({o['seconds']}s, {o['tokens']}, dropped {o['dropped']})")
            detail += [f"  - ask: {p['ask']} / query: {p['query']} / models: {p['models']}" for p in o["parts"]]
        detail.append("")
    (OUT / "detail.md").write_text("\n".join(detail), encoding="utf-8")
    print("\n".join(lines), "\n")

    def rate(select, ok):
        hits = [ok(o) for run_rows in runs for o in run_rows if select(o)]
        return f"{sum(hits)}/{len(hits)} ({100 * sum(hits) / max(1, len(hits)):.1f}%)"

    sets = {"compound_eval (19)": lambda o: o["compound"], "portal31 복합 (8)": lambda o: o["set"] == "portal31" and o[
        "expected"] > 1, "portal31 단일 (23)": lambda o: o["set"] == "portal31" and o["expected"] == 1}
    print("| 질문셋 | 기대 수와 같게 나눔 | 단일인데 나눔 | 복합인데 1개 | 실패 |")
    print("| --- | --- | --- | --- | --- |")
    for name, sel in sets.items():
        print(f"| {name} | {rate(sel, lambda o: len(o['parts']) == o['expected'])} | "
              f"{rate(sel, lambda o: o['expected'] == 1 and len(o['parts']) > 1)} | "
              f"{rate(sel, lambda o: o['expected'] > 1 and len(o['parts']) == 1)} | {rate(sel, lambda o: not o['ok'])} |")
    print()
    for r, run_rows in enumerate(runs, 1):
        wrong_single = [o["id"] for o in run_rows if o["expected"] == 1 and len(o["parts"]) > 1]
        wrong_comp = [o["id"] for o in run_rows if o["expected"] > 1 and len(o["parts"]) != o["expected"]]
        print(f"r{r} 단일을 나눔: {wrong_single} / 복합 수 불일치: {wrong_comp}")
    flips = [runs[0][i]["id"] for i in range(len(runs[0])) if len({len(rr[i]["parts"]) for rr in runs}) > 1]
    print(f"실행마다 parts 수가 바뀐 문항: {flips}")
    drops = sorted({(o["id"], d["reason"]) for rr in runs for o in rr for d in o["dropped"]})
    print(f"dropped: {drops}")
    allrows = [o for rr in runs for o in rr]
    secs = sorted(o["seconds"] for o in allrows)
    p95 = secs[min(len(secs) - 1, int(0.95 * len(secs)))]
    tin = [o["tokens"]["input_tokens"] for o in allrows]
    tout = [o["tokens"]["output_tokens"] for o in allrows]
    print(f"calls {len(allrows)}, seconds mean {statistics.mean(secs):.2f} median {statistics.median(secs):.2f} "
          f"p95 {p95:.2f} max {secs[-1]:.2f}; tokens in mean {statistics.mean(tin):.0f} out mean "
          f"{statistics.mean(tout):.0f} (max {max(tout)}); over 5s {sum(s > 5 for s in secs)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not args.report_only:
        run(args.repeat)
    report(args.repeat)
