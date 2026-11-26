"""Compare the logged whole-question Hybrid ranking (stages.hybrid) of one question id between two configs.

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_rank_diff.py cmp_off s3_k2pp portal-02
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts.compound_retrieval import logs_for, runs  # noqa: E402


def main(a, b, qid):
    sys.stdout.reconfigure(encoding="utf-8")
    out = {}
    for config in (a, b):
        rows = [r for rr in runs(config).values() for r in rr if r["id"] == qid]
        logs = logs_for(r["request_id"] for r in rows)
        out[config] = [(r["run"], logs.get(r["request_id"]) or {}) for r in rows]
    for config, items in out.items():
        for run, rec in items:
            stages = rec.get("stages") or {}
            hybrid = stages.get("hybrid") or []
            print(f"{config} run{run} stages={sorted(stages)} rewrite={ {k: (rec.get('rewrite') or {}).get(k) for k in ('mode', 'n_parts', 'used')} }")
            print("   hybrid top5", [(x["chunk_id"], x["score"]) for x in hybrid[:5]], "len", len(hybrid))
            print("   embedding", rec.get("embedding"), "models", rec.get("models"))
    base = [x["chunk_id"] for x in (out[a][0][1].get("stages") or {}).get("hybrid") or []]
    for run, rec in out[b]:
        other = [x["chunk_id"] for x in (rec.get("stages") or {}).get("hybrid") or []]
        first = next((i for i, (x, y) in enumerate(zip(base, other)) if x != y), None)
        print(f"{b} run{run}: first differing rank {None if first is None else first + 1}, "
              f"same set of 50 {set(base) == set(other)}, top-20 same {base[:20] == other[:20]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
