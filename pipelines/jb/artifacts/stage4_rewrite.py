"""jb stage 4 - Step 5: retrieval comparison of the query rewrite (off / expand / multi) and the
answer-side checks that stage4_eval.py does not print (rewrite tokens / seconds / failures, abstain
threshold after the rewrite).

Retrieval runs jb.run_search() in-process on the live index (the same path as answer(), no LLM answer,
no retrieval-log line) with DEFAULTS["rewrite"] overridden. Metrics are compare_retrieval.py's:
Hit@1 / Hit@5 / MRR@10 on the small-chunk ranking (compare_parse.is_hit), Evidence@5 on the top 5
parents (retrieve.to_evidence + compare_retrieval.evidence_hit).

Usage (project root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_rewrite.py --retrieval --repeat 2
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_rewrite.py --report
        (--answers s5_off s5_expand s5_multi: stage4_eval.py configs for the answer-side tables)

Files: data/.eval/stage4/rewrite_retrieval/<mode>_r<N>.jsonl, report.md (ignored by Git). The report
names question ids only for the day-1 set (private questions).
"""

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_parse as cp  # noqa: E402  (puts the repository root on sys.path)
import compare_retrieval as cr  # noqa: E402
import stage4_eval as s4  # noqa: E402

import pipelines.jb as jb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402

ROOT = cp.ROOT
OUT = ROOT / "data" / ".eval" / "stage4" / "rewrite_retrieval"
SETS = {"dev": ROOT / "eval" / "dev-questions.jsonl", "jb_eval": HERE / "jb_eval.jsonl"}
MODES = {"off": None, "expand": {"mode": "expand", "max_queries": 3}, "multi": {"mode": "multi", "max_queries": 3}}
FOCUS = ["E07", "Q08", "T11", "T14"]
fmt = cp.fmt


def evaluate(question, index_chunks, parents):
    """One run_search -> row with compare_retrieval's per-question fields."""
    started = time.perf_counter()
    result = jb.run_search(question["question"])
    seconds = time.perf_counter() - started
    ranked = result["ranked"]
    gold = question.get("gold") or []
    rank = next((r for r, (i, _) in enumerate(ranked[:cr.MRR_K], 1) if cp.is_hit(cr.unit(index_chunks[i]), gold)),
                None)
    evidence, _ids = rt.to_evidence(ranked, index_chunks, parents)
    rewrite = result.get("rewrite") or {}
    info = result["record"].get("rewrite") or {}
    return {
        "id": question["id"], "answerable": question.get("answerable", bool(gold)), "rank": rank,
        "model_share": None, "top1_score": (result["signal"] or {}).get("rrf_top1", 0.0),
        "original_top1": (info.get("original_signal") or {}).get("rrf_top1"),
        "evidence_hit": cr.evidence_hit(evidence, gold),
        "evidence_rank": next((r for r, e in enumerate(evidence, 1) if cr.evidence_hit([e], gold)), None),
        "evidence_tokens": 0, "seconds": seconds, "embed_seconds": None,
        "rewrite_ok": rewrite.get("ok"), "rewrite_used": info.get("used"), "queries": rewrite.get("queries"),
        "dropped": rewrite.get("dropped"), "rewrite_seconds": rewrite.get("seconds"),
        "rewrite_tokens": rewrite.get("tokens"), "rewrite_error": rewrite.get("error"),
    }


def run_retrieval(repeat, modes):
    OUT.mkdir(parents=True, exist_ok=True)
    index = jb.current_index()
    questions = {name: s4.read_jsonl(path) for name, path in SETS.items()}
    original = jb.DEFAULTS.get("rewrite")
    try:
        for mode in modes:
            jb.DEFAULTS["rewrite"] = MODES[mode]
            jb.check_defaults()
            for run in range(1, (1 if mode == "off" else repeat) + 1):
                rows = []
                for name, qs in questions.items():
                    for q in qs:
                        row = evaluate(q, index.chunks, index.parents)
                        row["set"] = name
                        rows.append(row)
                        print(f"  [{mode} r{run}] {name} {q['id']} rank {row['rank']} "
                              f"{row['seconds']:.1f}s", flush=True)
                s4.write_jsonl(OUT / f"{mode}_r{run}.jsonl", rows)
    finally:
        jb.DEFAULTS["rewrite"] = original


# ---------------------------------------------------------------- report

def load_runs():
    runs = defaultdict(list)
    for path in sorted(OUT.glob("*_r*.jsonl")):
        mode = path.stem.rsplit("_r", 1)[0]
        runs[mode].append(s4.read_jsonl(path))
    return runs


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def retrieval_tables(runs):
    out = ["## 검색 비교 (jb.run_search, 실제 색인)", "",
           "값은 실행 평균, 괄호 안은 실행별 값. off는 LLM이 없어 1회 실행.", ""]
    header = ["질문셋", "구성", "Hit@1", "Hit@5", "MRR", "Evidence@5", "검색 s P50", "P95", "리라이트 실패"]
    rows = []
    for name in list(SETS) + ["all"]:
        for mode in MODES:
            if mode not in runs:
                continue
            per_run = []
            for run in runs[mode]:
                sel = [r for r in run if name == "all" or r["set"] == name]
                s = cr.summarize(sel)
                # called but not used (failure / timeout / no usable query); scope abstentions never call it
                s["failed"] = sum(1 for r in sel if r.get("rewrite_seconds") is not None and not r.get("rewrite_used"))
                s["seconds"] = [r["seconds"] for r in sel]
                per_run.append(s)

            def cell(key, digits=3):
                values = [s[key] for s in per_run]
                text = fmt(mean(values), digits)
                return text + (f" ({' / '.join(fmt(v, digits) for v in values)})" if len(values) > 1 else "")
            secs = [x for s in per_run for x in s["seconds"]]
            rows.append([name, mode, cell("hit1"), cell("hit5"), cell("mrr"), cell("evidence5"),
                         fmt(statistics.median(secs), 2), fmt(cr.percentile(secs, 95), 2),
                         " / ".join(str(s["failed"]) for s in per_run)])
    out += cp.table(header, rows) + [""]
    return out


def focus_table(runs):
    out = ["### 검색 실패 4문항 (첫 적중 순위 @10 / Evidence 순위, 실행별)", ""]
    header = ["id"] + list(runs)
    rows = []
    for qid in FOCUS:
        row = [qid]
        for mode, mode_runs in runs.items():
            cells = []
            for run in mode_runs:
                r = next((x for x in run if x["id"] == qid), None)
                cells.append("-" if r is None else f"{r['rank'] or '-'}/{r['evidence_rank'] or '-'}")
            row.append(" · ".join(cells))
        rows.append(row)
    return out + cp.table(header, rows) + [""]


def changed(runs, key, base="off"):
    """{mode: (better [(id, n_runs)], worse [(id, n_runs)])} for a boolean per-question hit `key`."""
    if base not in runs:
        return {}
    base_hit = {r["id"]: key(r) for r in runs[base][0] if r["answerable"]}
    out = {}
    for mode, mode_runs in runs.items():
        if mode == base:
            continue
        better, worse = [], []
        for qid, hit in base_hit.items():
            hits = [key(next(r for r in run if r["id"] == qid)) for run in mode_runs]
            n = sum(hits)
            if not hit and n:
                better.append(f"{qid}({n}/{len(hits)})")
            if hit and n < len(hits):
                worse.append(f"{qid}({len(hits) - n}/{len(hits)})")
        out[mode] = (better, worse)
    return out


def change_lists(runs):
    out = ["### 문항별 변화 (off 대비, 괄호 = 바뀐 실행 수)", ""]
    for label, key in (("Hit@5", lambda r: r["rank"] is not None and r["rank"] <= 5),
                       ("Evidence@5", lambda r: bool(r["evidence_hit"]))):
        for mode, (better, worse) in changed(runs, key).items():
            out.append(f"- {label} {mode}: 좋아짐 {', '.join(better) or '없음'} / 나빠짐 {', '.join(worse) or '없음'}")
    return out + [""]


def rewrite_stats(runs):
    out = []
    header = ["구성", "호출", "성공(사용)", "실패·시간 초과", "새 모델 코드로 버린 질의", "리라이트 s P50", "P95",
              "입력 토큰/문항", "출력 토큰/문항"]
    rows = []
    for mode, mode_runs in runs.items():
        if mode == "off":
            continue
        flat = [r for run in mode_runs for r in run if r.get("rewrite_seconds") is not None]
        secs = [r["rewrite_seconds"] for r in flat]
        dropped = sum(1 for r in flat for d in (r.get("dropped") or []) if d.get("reason") == "new_model_code")
        rows.append([mode, len(flat), sum(bool(r["rewrite_used"]) for r in flat),
                     sum(not r["rewrite_used"] for r in flat), dropped,
                     fmt(statistics.median(secs), 2) if secs else "-", fmt(cr.percentile(secs, 95), 2),
                     fmt(mean([r["rewrite_tokens"]["input_tokens"] for r in flat]), 0),
                     fmt(mean([r["rewrite_tokens"]["output_tokens"] for r in flat]), 1)])
        errors = sorted({(r["rewrite_error"] or "")[:80] for r in flat if not r["rewrite_used"]})
        if errors:
            out.append(f"- {mode} 실패 사유: " + "; ".join(errors))
    return ["### 리라이트 호출 (검색 실행)", ""] + cp.table(header, rows) + [""] + out + [""]


def threshold_table(runs, threshold):
    out = [f"### 점수 거절 신호 rrf_top1 (임계값 {threshold})", "",
           "expand는 확장 질의 검색의 rrf_top1, multi는 원 질문 검색의 rrf_top1(off와 같은 값)이 거절 신호입니다.", ""]
    header = ["구성", "답 있음 최솟값", "답 있음 < 임계값(부당 거절)", "답 없음 < 임계값", "답 없음 최댓값"]
    rows = []
    for mode, mode_runs in runs.items():
        flat = [r for run in mode_runs for r in run]
        ans = [r["top1_score"] for r in flat if r["answerable"] and r["top1_score"]]
        noans = [r["top1_score"] for r in flat if not r["answerable"] and r["top1_score"]]
        low = sorted({r["id"] for r in flat if r["answerable"] and r["top1_score"] and r["top1_score"] < threshold})
        rows.append([mode, fmt(min(ans), 4) if ans else "-", f"{len(low)} {low}",
                     sum(1 for v in noans if v < threshold), fmt(max(noans), 4) if noans else "-"])
    return out + cp.table(header, rows) + [""]


def answer_side(configs):
    """Rewrite tokens / seconds / failures and the abstain signal from stage4_eval run files."""
    out = ["## 답변 실행의 리라이트 통계 (stage4_eval run 파일)", ""]
    header = ["구성", "run", "리라이트 호출", "실패·시간 초과", "리라이트 s P50", "P95", "리라이트 토큰/문항(입력/출력)",
              "답변 시간 P95 s", "low_score 거절", "답 있음 low_score"]
    rows = []
    for config in configs:
        for path in s4.run_files(config):
            run = s4.read_jsonl(path)
            rw = [r["rewrite"] for r in run if r.get("rewrite")]
            secs = [x["seconds"] for x in rw]
            low = [r for r in run if r.get("abstain_reason") == "low_score"]
            rows.append([config, path.stem, len(rw), sum(not x.get("used") for x in rw),
                         fmt(statistics.median(secs), 2) if secs else "-",
                         fmt(cr.percentile(secs, 95), 2) if secs else "-",
                         (f"{mean([x['tokens']['input_tokens'] for x in rw]):.0f} / "
                          f"{mean([x['tokens']['output_tokens'] for x in rw]):.1f}") if rw else "-",
                         fmt(cr.percentile([r["seconds"] for r in run], 95), 2), len(low),
                         " ".join(r["id"] for r in low) or "-"])
    return out + cp.table(header, rows) + [""]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--retrieval", action="store_true", help="run the retrieval comparison")
    parser.add_argument("--modes", nargs="+", default=list(MODES), choices=list(MODES))
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--answers", nargs="*", default=["s5_off", "s5_expand", "s5_multi"])
    args = parser.parse_args(argv)
    if args.retrieval:
        run_retrieval(args.repeat, args.modes)
    if args.report or not args.retrieval:
        runs = load_runs()
        runs = {m: runs[m] for m in MODES if m in runs}
        lines = (retrieval_tables(runs) + focus_table(runs) + change_lists(runs) + rewrite_stats(runs)
                 + threshold_table(runs, jb.ABSTAIN_THRESHOLD) + answer_side(args.answers))
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
