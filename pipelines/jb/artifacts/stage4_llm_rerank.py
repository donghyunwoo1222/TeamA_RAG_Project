"""jb stage 4 - Step 6: retrieval comparison of the LLM re-ranking (search C′, gpt-6-luna) on top of the
Step 5 configuration (query rewrite "multi"), plus the re-ranking call statistics of the answer runs.

Retrieval runs jb.run_search() in-process on the live index (the same path as answer(), no answer call,
no retrieval-log line) with DEFAULTS["rewrite"] = multi and DEFAULTS["rerank"] overridden. Each call gives
a PAIRED comparison: the ranking before re-ranking (record stages["hybrid"], i.e. Hybrid + multi rewrite
fused) and the ranking after it, from the same rewrite output - so the rewrite's run-to-run noise does
not enter the before/after difference. Metrics are compare_retrieval.py's: Hit@1 / Hit@5 / MRR@10 on the
small-chunk ranking (compare_parse.is_hit), Evidence@5 on the top 5 parents (retrieve.to_evidence +
compare_retrieval.evidence_hit).

Usage (project root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_llm_rerank.py --retrieval --repeat 2
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_llm_rerank.py --report
        (--answers s5_multi s6_t10_head ...: stage4_eval.py configs for the answer-side call statistics)

Files: data/.eval/stage4/rerank_retrieval/<config>_r<N>.jsonl, report.md (ignored by Git).
"""

import argparse
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_parse as cp  # noqa: E402  (puts the repository root on sys.path)
import compare_retrieval as cr  # noqa: E402
import stage4_eval as s4  # noqa: E402

import pipelines.jb as jb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402

ROOT = cp.ROOT
OUT = ROOT / "data" / ".eval" / "stage4" / "rerank_retrieval"
SETS = {"dev": ROOT / "eval" / "dev-questions.jsonl", "jb_eval": HERE / "jb_eval.jsonl"}
REWRITE = {"mode": "multi", "max_queries": 3}
CONFIGS = {
    "t10_head": {"model": "gpt-6-luna", "top_n": 10, "input": "parent_head"},
    "t20_head": {"model": "gpt-6-luna", "top_n": 20, "input": "parent_head"},
    "t10_child": {"model": "gpt-6-luna", "top_n": 10, "input": "child"},
    "t20_child": {"model": "gpt-6-luna", "top_n": 20, "input": "child"},
}
FOCUS = ["E07", "Q08", "T11", "T14"]
fmt = cp.fmt


def metrics(ranked, chunks, parents, gold):
    rank = next((r for r, (i, _) in enumerate(ranked[:cr.MRR_K], 1) if cp.is_hit(cr.unit(chunks[i]), gold)), None)
    evidence, _ids = rt.to_evidence(ranked, chunks, parents)
    return {"rank": rank, "evidence_hit": cr.evidence_hit(evidence, gold),
            "evidence_rank": next((r for r, e in enumerate(evidence, 1) if cr.evidence_hit([e], gold)), None)}


def evaluate(question, index):
    chunks, parents = index.chunks, index.parents
    position = {c["chunk_id"]: i for i, c in enumerate(chunks)}
    started = time.perf_counter()
    result = jb.run_search(question["question"])
    seconds = time.perf_counter() - started
    gold = question.get("gold") or []
    after = result["ranked"]
    stage = result["record"].get("stages", {}).get("hybrid")
    before = [(position[x["chunk_id"]], x["score"]) for x in stage] if stage else after
    info = result["record"].get("rerank") or {}
    return {
        "id": question["id"], "answerable": question.get("answerable", bool(gold)),
        "before": metrics(before, chunks, parents, gold), "after": metrics(after, chunks, parents, gold),
        "top1_score": (result["signal"] or {}).get("rrf_top1", 0.0), "seconds": seconds,
        "rerank": {k: info.get(k) for k in ("ok", "skipped", "candidates", "listed", "dropped", "seconds", "tokens",
                                            "error", "text_source")},
        "rewrite_used": (result["record"].get("rewrite") or {}).get("used"),
    }


def run_retrieval(repeat, names, workers):
    OUT.mkdir(parents=True, exist_ok=True)
    index = jb.current_index()
    questions = [(name, q) for name, path in SETS.items() for q in s4.read_jsonl(path)]
    original = {k: jb.DEFAULTS.get(k) for k in ("rewrite", "rerank")}
    try:
        for name in names:
            jb.DEFAULTS.update(rewrite=REWRITE, rerank=CONFIGS[name])
            jb.check_defaults()
            for run in range(1, repeat + 1):
                path = OUT / f"{name}_r{run}.jsonl"
                if path.is_file():
                    print(f"  skip {path.name} (exists)")
                    continue

                def one(item):
                    set_name, q = item
                    row = evaluate(q, index)
                    row["set"] = set_name
                    print(f"  [{name} r{run}] {set_name} {q['id']} rank {row['before']['rank']} -> "
                          f"{row['after']['rank']} {row['seconds']:.1f}s", flush=True)
                    return row
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    rows = list(pool.map(one, questions))
                s4.write_jsonl(path, rows)
    finally:
        jb.DEFAULTS.update(original)


# ---------------------------------------------------------------- report

def load_runs():
    runs = {}
    for name in CONFIGS:
        files = sorted(OUT.glob(f"{name}_r*.jsonl"))
        if files:
            runs[name] = [s4.read_jsonl(p) for p in files]
    return runs


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def summary(rows, side):
    flat = [{"id": r["id"], "answerable": r["answerable"], "rank": r[side]["rank"], "model_share": None,
             "top1_score": r["top1_score"], "evidence_hit": r[side]["evidence_hit"], "evidence_tokens": 0,
             "seconds": r["seconds"], "embed_seconds": None} for r in rows]
    return cr.summarize(flat)


def retrieval_tables(runs):
    out = ["## 검색 비교 (jb.run_search, 실제 색인, multi 리라이트 위)", "",
           "before = 같은 호출의 리랭킹 전 순위(Hybrid + multi), after = 리랭킹 후. 값은 실행 평균, 괄호 안은 실행별 값.", ""]
    header = ["질문셋", "구성", "Hit@1 전→후", "Hit@5 전→후", "MRR 전→후", "ΔMRR", "Evidence@5 전→후", "검색 s P50", "P95"]
    rows = []
    for set_name in list(SETS) + ["all"]:
        for name, cfg_runs in runs.items():
            per = []
            for run in cfg_runs:
                sel = [r for r in run if set_name == "all" or r["set"] == set_name]
                per.append((summary(sel, "before"), summary(sel, "after"), [r["seconds"] for r in sel]))

            def pair(key):
                b, a = mean([p[0][key] for p in per]), mean([p[1][key] for p in per])
                runs_txt = " / ".join(fmt(p[1][key], 3) for p in per)
                return f"{fmt(b, 3)} → {fmt(a, 3)} ({runs_txt})"
            dmrr = mean([p[1]["mrr"] - p[0]["mrr"] for p in per])
            secs = [x for p in per for x in p[2]]
            rows.append([set_name, name, pair("hit1"), pair("hit5"), pair("mrr"), f"{dmrr:+.3f}", pair("evidence5"),
                         fmt(statistics.median(secs), 2), fmt(cr.percentile(secs, 95), 2)])
    return out + cp.table(header, rows) + [""]


def focus_table(runs):
    out = ["### grid54 검색 실패 4문항 (첫 적중 순위 @10 / Evidence 순위, 전→후, 실행별)", ""]
    header = ["id"] + list(runs)
    rows = []
    for qid in FOCUS:
        row = [qid]
        for _name, cfg_runs in runs.items():
            cells = []
            for run in cfg_runs:
                r = next((x for x in run if x["id"] == qid), None)
                if r is None:
                    cells.append("-")
                    continue
                b, a = r["before"], r["after"]
                cells.append(f"{b['rank'] or '-'}/{b['evidence_rank'] or '-'}→{a['rank'] or '-'}/{a['evidence_rank'] or '-'}")
            row.append(" · ".join(cells))
        rows.append(row)
    return out + cp.table(header, rows) + [""]


def change_lists(runs):
    out = ["### 문항별 변화 (리랭킹 전 대비, 괄호 = 바뀐 실행 수)", ""]
    keys = (("Hit@5", lambda m: m["rank"] is not None and m["rank"] <= 5), ("Evidence@5", lambda m: bool(m["evidence_hit"])))
    for label, key in keys:
        for name, cfg_runs in runs.items():
            better, worse = {}, {}
            for run in cfg_runs:
                for r in run:
                    if not r["answerable"]:
                        continue
                    b, a = key(r["before"]), key(r["after"])
                    if a and not b:
                        better[r["id"]] = better.get(r["id"], 0) + 1
                    if b and not a:
                        worse[r["id"]] = worse.get(r["id"], 0) + 1
            n = len(cfg_runs)
            text = lambda d: ", ".join(f"{k}({v}/{n})" for k, v in sorted(d.items())) or "없음"  # noqa: E731
            out.append(f"- {label} {name}: 좋아짐 {text(better)} / 나빠짐 {text(worse)}")
    return out + [""]


def call_stats(runs):
    header = ["구성", "호출", "성공", "실패·시간 초과", "건너뜀(low_score 등)", "후보 수 평균", "목록 길이 평균",
              "리랭킹 s P50", "P95", "입력 토큰/호출", "출력 토큰/호출"]
    rows, notes = [], []
    for name, cfg_runs in runs.items():
        flat = [r["rerank"] for run in cfg_runs for r in run]
        called = [x for x in flat if x.get("ok") is not None]
        secs = [x["seconds"] for x in called]
        rows.append([name, len(called), sum(bool(x["ok"]) for x in called), sum(not x["ok"] for x in called),
                     sum(1 for x in flat if x.get("skipped")), fmt(mean([x["candidates"] for x in called]), 1),
                     fmt(mean([len(x["listed"] or []) for x in called if x["ok"]]), 1),
                     fmt(statistics.median(secs), 2) if secs else "-", fmt(cr.percentile(secs, 95), 2) if secs else "-",
                     fmt(mean([x["tokens"]["input_tokens"] for x in called]), 0),
                     fmt(mean([x["tokens"]["output_tokens"] for x in called]), 1)])
        errors = sorted({(x["error"] or "")[:90] for x in called if not x["ok"]})
        if errors:
            notes.append(f"- {name} 실패 사유: " + "; ".join(errors))
        sources = sorted({x.get("text_source") for x in called if x.get("text_source")})
        notes.append(f"- {name} 입력 출처: {', '.join(sources)}")
    return ["### 리랭킹 호출 (검색 실행)", ""] + cp.table(header, rows) + [""] + notes + [""]


def answer_side(configs):
    out = ["## 답변 실행의 리랭킹 통계 (stage4_eval run 파일)", ""]
    header = ["구성", "run", "리랭킹 호출", "실패·시간 초과", "리랭킹 s P50", "P95", "리랭킹 토큰/호출(입력/출력)",
              "답변 시간 P50", "P95", "low_score 거절"]
    rows = []
    for config in configs:
        for path in s4.run_files(config):
            run = s4.read_jsonl(path)
            rr = [r["rerank"] for r in run if (r.get("rerank") or {}).get("ok") is not None]
            secs = [x["seconds"] for x in rr]
            low = [r for r in run if r.get("abstain_reason") == "low_score"]
            all_secs = [r["seconds"] for r in run]
            rows.append([config, path.stem, len(rr), sum(not x["ok"] for x in rr),
                         fmt(statistics.median(secs), 2) if secs else "-",
                         fmt(cr.percentile(secs, 95), 2) if secs else "-",
                         (f"{mean([x['tokens']['input_tokens'] for x in rr]):.0f} / "
                          f"{mean([x['tokens']['output_tokens'] for x in rr]):.1f}") if rr else "-",
                         fmt(statistics.median(all_secs), 2), fmt(cr.percentile(all_secs, 95), 2), len(low)])
    return out + cp.table(header, rows) + [""]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--retrieval", action="store_true", help="run the retrieval comparison")
    parser.add_argument("--configs", nargs="+", default=list(CONFIGS), choices=list(CONFIGS))
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--answers", nargs="*", default=["s6_t10_head", "s6_t20_head", "s6_t10_child", "s6_t20_child"])
    args = parser.parse_args(argv)
    if args.retrieval:
        run_retrieval(args.repeat, args.configs, args.workers)
    if args.report or not args.retrieval:
        runs = load_runs()
        lines = (retrieval_tables(runs) + focus_table(runs) + change_lists(runs) + call_stats(runs)
                 + answer_side(args.answers))
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
