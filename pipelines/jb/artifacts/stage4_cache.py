"""Stage-4 Step 4: same-question cache, before / after (artifacts/stage4_cache.md).

Runs dev (10) + jb_eval (51) three times through jb.answer():
    off   DEFAULTS["cache"] both off
    on1   both on, empty cache (all misses; entries are written)
    on2   both on again (hits)
The measurement cache lives in data/.cache/jb/stage4_measure/ (emptied before on1), so the default
data/.cache/jb/ is untouched. Rows: data/.eval/stage4/cache/<mode>.jsonl; the markdown table is printed.

    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cache.py            # run + report
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cache.py --report   # report from stored rows
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import stage4_eval as ev  # noqa: E402

from pipelines import jb  # noqa: E402
from pipelines.jb import cache  # noqa: E402

SETS = ["eval/dev-questions.jsonl", "pipelines/jb/artifacts/jb_eval.jsonl"]
OUT = ROOT / "data" / ".eval" / "stage4" / "cache"
MEASURE_DIR = ROOT / "data" / ".cache" / "jb" / "stage4_measure"
MODES = {"off": {"answer": False, "query_embedding": False},
         "on1": {"answer": True, "query_embedding": True},
         "on2": {"answer": True, "query_embedding": True}}


def run(mode, questions):
    rows = []
    log_offset = jb.LOG_PATH.stat().st_size if jb.LOG_PATH.is_file() else 0
    saved = jb.DEFAULTS["cache"]
    jb.DEFAULTS["cache"] = dict(MODES[mode])
    try:
        for i, q in enumerate(questions, 1):
            request_id = f"stage4-cache-{mode}-{q['id']}"
            started = time.perf_counter()
            response = jb.answer(q["question"], request_id=request_id)
            seconds = time.perf_counter() - started
            rows.append({"id": q["id"], "set": q["set"], "mode": mode, "request_id": request_id,
                         "answer": response["answer"], "abstained": response["abstained"],
                         "evidence": response["evidence"], "usage": response["usage"],
                         "seconds": round(seconds, 4)})
            print(f"  [{mode}] {i}/{len(questions)} {q['id']} {seconds:.2f}s", flush=True)
    finally:
        jb.DEFAULTS["cache"] = saved
    logs = ev.read_log_since(jb.LOG_PATH, log_offset)
    for row in rows:
        record = logs.get(row["request_id"]) or {}
        row["cache_hit"] = record.get("cache_hit")
        row["embedding_cache_hit"] = (record.get("embedding") or {}).get("cache_hit")
        row["answer_kind"] = record.get("answer_kind")
        row["billed"] = (record.get("cache") or {}).get("billed_tokens") or {
            k: int(row["usage"].get(k, 0)) for k in ("input_tokens", "output_tokens")}
    ev.write_jsonl(OUT / f"{mode}.jsonl", rows)
    return rows


def stats(rows):
    secs = [r["seconds"] for r in rows]
    n = len(rows)
    rin = sum(int(r["usage"]["input_tokens"]) for r in rows)
    rout = sum(int(r["usage"]["output_tokens"]) for r in rows)
    bin_ = sum(int(r["billed"]["input_tokens"]) for r in rows)
    bout = sum(int(r["billed"]["output_tokens"]) for r in rows)
    return {"n": n, "p50": ev.percentile(secs, 0.5), "p95": ev.percentile(secs, 0.95), "mean": sum(secs) / n,
            "rep_in": rin / n, "rep_out": rout / n, "bill_in": bin_ / n, "bill_out": bout / n,
            "cost": (bin_ / 1e6 * ev.PRICE_IN + bout / 1e6 * ev.PRICE_OUT) / n,
            "hits": sum(bool(r["cache_hit"]) for r in rows),
            "emb_hits": sum(bool(r["embedding_cache_hit"]) for r in rows)}


def same(a, b, field):
    def value(row):
        if field == "usage":   # tokens only (cache_hit differs by design)
            return tuple(int(row["usage"].get(k, 0)) for k in ("input_tokens", "output_tokens"))
        return row[field]

    by = {r["id"]: r for r in b}
    return sum(value(r) == value(by[r["id"]]) for r in a)


def report(runs):
    lines = ["| 실행 | 문항 | P50 s | P95 s | 평균 s | 답변 캐시 히트 | 임베딩 캐시 히트 | 보고 토큰/문항 (입력+출력) "
             "| 실제 과금 토큰/문항 | 실제 비용 USD/문항 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for set_name in [None, "dev", "jb_eval"]:
        for mode, rows in runs.items():
            part = [r for r in rows if set_name is None or r["set"] == set_name]
            if not part:
                continue
            s = stats(part)
            lines.append(f"| {mode} ({set_name or '전체'}) | {s['n']} | {s['p50']:.2f} | {s['p95']:.2f} | "
                         f"{s['mean']:.2f} | {s['hits']} | {s['emb_hits']} | {s['rep_in']:.0f}+{s['rep_out']:.0f} | "
                         f"{s['bill_in']:.0f}+{s['bill_out']:.0f} | {s['cost']:.6f} |")
    lines.append("")
    if {"off", "on1", "on2"} <= set(runs):
        n = len(runs["on1"])
        for a, b in (("on1", "on2"), ("off", "on1")):
            lines.append(f"- {a} vs {b}: 답변 동일 {same(runs[a], runs[b], 'answer')}/{n}, "
                         f"evidence 동일 {same(runs[a], runs[b], 'evidence')}/{n}, "
                         f"abstained 동일 {same(runs[a], runs[b], 'abstained')}/{n}, "
                         f"usage 동일 {same(runs[a], runs[b], 'usage')}/{n}")
    print("\n".join(lines))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args(argv)
    if not args.report:
        questions = ev.load_questions(SETS, None)
        cache.CACHE_DIR = MEASURE_DIR
        shutil.rmtree(MEASURE_DIR, ignore_errors=True)
        jb.current_index()                      # index load outside the timings
        for mode in MODES:
            run(mode, questions)
    runs = {m: ev.read_jsonl(OUT / f"{m}.jsonl") for m in MODES if (OUT / f"{m}.jsonl").is_file()}
    report(runs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
