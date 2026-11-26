"""jb compound: offline what-if of the LLM parent count k for decomposed questions (no API calls).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_k_sim.py --config s3_compound

Re-runs jb.round_robin_pick on the logged per-part rankings (stages part1..partN, after the per-part rerank)
of the compound-applied rows with other (k, min_parents_per_part) pairs and reports
- item hit rate on compound_eval (gold page of each item inside one of the k parents)
- for every compound-applied row of all sets: the highest LLM evidence position the answer cited
  (generation.cited.numbers), i.e. how many slots the citations actually used with k 8.
Ids only, no question text.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts import compound_metrics as cm  # noqa: E402
from pipelines.jb.artifacts.compound_retrieval import logs_for, runs  # noqa: E402

PAIRS = [("k8 min2 (측정)", lambda n: 8, 2), ("k4 min2", lambda n: 4, 2), ("k3 min1", lambda n: 3, 1),
         ("k=2×parts min2", lambda n: 2 * n, 2), ("k=parts+2 min1", lambda n: n + 2, 1),
         ("k4 min1", lambda n: 4, 1)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    import pipelines.jb as jb

    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="s3_compound")
    args = parser.parse_args()
    questions = {r["id"]: r for r in cm.read_jsonl(cm.SET_FILE)}
    parent_of, pages = cm.chunk_maps()
    rows = [r for rr in runs(args.config).values() for r in rr]
    logs = logs_for(r["request_id"] for r in rows)

    hits = {name: [0, 0] for name, _k, _m in PAIRS}
    per_q_miss = {name: Counter() for name, _k, _m in PAIRS}
    cited_max = {}
    parts_count = Counter()
    for r in rows:
        rec = logs.get(r["request_id"]) or {}
        info = rec.get("compound") or {}
        if not info or info.get("skipped"):
            continue
        n_parts = info["n_parts"]
        parts_count[(r["set"], n_parts)] += 1
        lists = []
        for p in range(1, n_parts + 1):
            seen = []
            for x in (rec.get("stages") or {}).get(f"part{p}") or []:
                pid = parent_of.get(x["chunk_id"])
                if pid and pid not in seen:
                    seen.append(pid)
            lists.append(seen)
        cited = ((r.get("generation") or {}).get("cited") or {}).get("numbers") or []
        cited_max.setdefault((r["set"], n_parts), Counter())[max(cited) if cited else 0] += 1
        q = questions.get(r["id"])
        if not q or r["set"] != "compound_eval":
            continue
        for name, kf, min_per in PAIRS:
            picks, _owners = jb.round_robin_pick(lists, kf(n_parts), min_per)
            chosen = [pid for pid, _p, _ph in picks]
            for i, item in enumerate(q["items"], 1):
                ok = cm.item_hit(item["gold"], chosen, pages)
                hits[name][0] += ok
                hits[name][1] += 1
                if not ok:
                    per_q_miss[name][f"{r['id']}#{i}"] += 1

    print("compound 적용 행 (질문셋, parts):", dict(parts_count))
    print("\n| 배분 | 항목 적중 (2회 합) | 빠진 항목 (id#항목: 횟수) |\n| --- | ---: | --- |")
    for name, _k, _m in PAIRS:
        got, total = hits[name]
        miss = ", ".join(f"{k}:{v}" for k, v in sorted(per_q_miss[name].items()))
        print(f"| {name} | {got}/{total} ({got / total:.3f}) | {miss or '-'} |")
    print("\n답변이 인용한 가장 뒤 위치 (k 8, 0 = 인용 없음/거절):")
    for key, counter in sorted(cited_max.items()):
        print(f"  {key[0]} parts{key[1]}: {dict(sorted(counter.items()))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
