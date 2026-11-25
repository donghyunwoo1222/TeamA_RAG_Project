"""jb stage 4 - Step 7: final comparison of the candidate configurations and the adoption rule.

Reads the stage4_eval.py runs (data/.eval/stage4/<config>/run<N>.jsonl, already graded) of the candidates,
checks the response format offline (same rules as preflight_check.py: answer, evidence, abstained,
retrieved_chunk_ids, usage model / tokens, 64 KB) and applies the Step 7 adoption rule
(docs/jb-stage4-generation-tasks.md Step 7):

    score mean > baseline mean, unjustified refusals (answerable & abstained) not above the baseline in any
    run, P95 <= 30 s, 0 format errors; among those the highest score. A gain that is not beyond the run-to-run
    spread (the candidate's worst run must beat the simpler configuration's best run) goes to the simpler one.

Usage (from the project root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_final.py
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_final.py --configs s7_base s7_cited s7_multi s7_rerank

Writes data/.eval/stage4/final_compare.md|json (ignored by Git). Markdown carries question ids only.
"""

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stage4_eval as ev  # noqa: E402
from preflight_check import DOC_IDS  # noqa: E402  (manuals + QSG, same rule as the Preflight check)

# simplest first. s7_cited ran while an uncommitted edit had set DEFAULTS["rewrite"] to expand (11/24 20:22),
# so it is "cited_first + expand" (reference only); s7_cited_nr pins rewrite / rerank to None.
DEFAULT_CONFIGS = ["s7_base", "s7_cited_nr", "s7_multi", "s7_rerank"]
LABELS = {"s7_base": "기준선 (v3 + text_rule, retrieval)", "s7_cited_nr": "+ cited_first",
          "s7_cited": "(참고) + cited_first + 리라이트 expand",
          "s7_multi": "+ cited_first + 리라이트 multi", "s7_rerank": "+ cited_first + multi + 리랭킹 t20_child"}
P95_LIMIT = 30.0


def format_errors(row):
    """Offline version of preflight_check.check_response on a stored response."""
    problems = []
    answer = row.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        problems.append("answer")
    evidence = row.get("evidence")
    if not isinstance(evidence, list) or len(evidence) > ev.EVIDENCE_K:
        problems.append("evidence_count")
    else:
        for item in evidence:
            page = item.get("pdf_page") if isinstance(item, dict) else None
            if not isinstance(item, dict) or item.get("document_id") not in DOC_IDS or \
                    not (page is None or (type(page) is int and page >= 1)):
                problems.append("evidence_item")
                break
    if not isinstance(row.get("abstained"), bool):
        problems.append("abstained")
    ids = row.get("retrieved_chunk_ids")
    if ids is not None and (not isinstance(ids, list) or len(ids) > 20):
        problems.append("chunk_ids")
    usage = row.get("usage")
    if not isinstance(usage, dict):
        problems.append("usage")
    else:
        if usage.get("model") != "gpt-6-luna" or usage.get("embedding_model") != "text-embedding-3-small":
            problems.append("usage_model")
        tokens = [usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")]
        if not all(type(t) is int and t >= 0 for t in tokens) or tokens[2] != tokens[0] + tokens[1]:
            problems.append("usage_tokens")
    body = {k: row.get(k) for k in ("answer", "evidence", "abstained", "retrieved_chunk_ids", "usage")}
    if len(json.dumps(body, ensure_ascii=False).encode("utf-8")) > 64_000:
        problems.append("size")
    if row.get("seconds", 0) > 60:
        problems.append("time")
    return problems


def config_report(config, questions_by_id):
    summary = ev.summarize(config, questions_by_id)
    runs = ev.load_runs(config)
    per = summary["metrics"]
    rows_all = [r for rows in runs.values() for r in rows]
    out = {"config": config, "runs": sorted(runs), "sets": {}, "flips": summary["flips"],
           "abstain_flips": summary["abstain_flips"], "verdicts": summary["verdicts"]}
    for s in summary["sets"] + ["all"]:
        m = per[s]
        scores = [x["score"] for x in m.values()]
        out["sets"][s] = {
            "n": next(iter(m.values()))["n"],
            "score_runs": scores, "score_mean": statistics.mean(scores),
            "score_sd": statistics.stdev(scores) if len(scores) > 1 else 0.0,
            "answer_runs": [x["answer_accuracy"] for x in m.values()],
            "answer_mean": statistics.mean(x["answer_accuracy"] for x in m.values()),
            "evidence_runs": [x["evidence_at5"] for x in m.values()],
            "evidence_mean": statistics.mean(x["evidence_at5"] for x in m.values()),
            "confusion_runs": [x["confusion"] for x in m.values()],
            "p95_mean": statistics.mean(x["p95_s"] for x in m.values()),
            "p50_mean": statistics.mean(x["p50_s"] for x in m.values()),
            "in_tok": statistics.mean(x["input_tokens_per_q"] for x in m.values()),
            "out_tok": statistics.mean(x["output_tokens_per_q"] for x in m.values()),
            "cost_q": statistics.mean(x["cost_usd_per_q"] for x in m.values()),
            "flips": summary["flips"] if s == "all" else summary["flips_by_set"].get(s, []),
        }
    seconds = [r["seconds"] for r in rows_all]
    out["p95_pooled"] = ev.percentile(seconds, 0.95)
    out["max_s"] = max(seconds)
    errors = Counter()
    error_ids = []
    for r in rows_all:
        problems = format_errors(r)
        errors.update(problems)
        if problems:
            error_ids.append(f"{r['id']}(run{r['run']}: {','.join(problems)})")
    out["format_errors"] = dict(errors)
    out["format_error_ids"] = error_ids
    out["unjust_runs"] = [sum(1 for r in rows if questions_by_id[r["id"]]["answerable"] and r["abstained"])
                          for _, rows in sorted(runs.items())]
    out["unjust_ids"] = sorted({r["id"] for r in rows_all if questions_by_id[r["id"]]["answerable"] and r["abstained"]})
    out["noans_answered_ids"] = sorted({r["id"] for r in rows_all
                                        if questions_by_id[r["id"]]["answerable"] is False and not r["abstained"]})
    out["generation_errors"] = sum(1 for r in rows_all if (r.get("generation") or {}).get("error")
                                   or r.get("answer_kind") == "generation_error")
    out["log_missing"] = sum(1 for r in rows_all if not r.get("log_found", True))
    rw = [r["rewrite"] for r in rows_all if r.get("rewrite")]
    out["rewrite_failed"] = sum(1 for x in rw if not x.get("ok"))
    rr = [r["rerank"] for r in rows_all if r.get("rerank") and not r["rerank"].get("skipped")]
    out["rerank_calls"] = len(rr)
    out["rerank_not_ok"] = sum(1 for x in rr if not x.get("ok"))
    out["rerank_timeout"] = sum(1 for x in rr if "timeout" in str(x.get("error") or "").lower())
    cited = [((r.get("generation") or {}).get("cited") or {}).get("status") for r in rows_all
             if r.get("answer_kind") == "llm" and not r["abstained"]]
    out["cite_status"] = dict(Counter(c for c in cited if c))
    wrong = Counter()
    for r in rows_all:
        if r.get("verdict") in ("wrong", "partial"):
            wrong[(r["id"], r["verdict"])] += 1
    out["wrong_partial"] = {f"{i}:{v}": n for (i, v), n in sorted(wrong.items())}
    out["evidence_miss_ids"] = sorted({r["id"] for r in rows_all
                                       if questions_by_id[r["id"]]["answerable"] and questions_by_id[r["id"]]["gold"]
                                       and not ev.evidence_hit(r, questions_by_id[r["id"]])})
    return out


def decide(reports):
    base = reports[0]
    b = base["sets"]["all"]
    verdict = {}
    eligible = []
    for rep in reports:
        a = rep["sets"]["all"]
        checks = {
            "score_above_baseline": rep is base or a["score_mean"] > b["score_mean"],
            # mean over runs (the baseline itself swings 2-6 between runs, so a per-run minimum is noise)
            "unjust_not_more": statistics.mean(rep["unjust_runs"]) <= statistics.mean(base["unjust_runs"]),
            "p95_le_30": rep["p95_pooled"] <= P95_LIMIT,
            "format_ok": not rep["format_errors"],
        }
        verdict[rep["config"]] = checks
        if all(checks.values()):
            eligible.append(rep)
    # Walk from the simplest: a more complex config replaces the current pick only when its worst run beats
    # the current pick's best run (gain beyond the run-to-run spread) and its mean is higher.
    pick = eligible[0] if eligible else base
    steps = []
    for rep in eligible[1:]:
        cur, new = pick["sets"]["all"], rep["sets"]["all"]
        beyond = min(new["score_runs"]) > max(cur["score_runs"]) and new["score_mean"] > cur["score_mean"]
        steps.append({"from": pick["config"], "to": rep["config"], "gain": new["score_mean"] - cur["score_mean"],
                      "beyond_spread": beyond})
        if beyond:
            pick = rep
    return {"checks": verdict, "eligible": [r["config"] for r in eligible], "steps": steps, "adopted": pick["config"]}


def markdown(reports, decision):
    L = ["# Step 7 최종 비교 (stage4_final.py)", "", "값은 3회 평균, 괄호 안은 실행별 값.", ""]
    L += ["| 구성 | 대회 점수 추정 (all) | sd | Answer Acc | Evidence@5 | 부당 거절 (실행별) | 답 없음 응답 | P50 s | P95 s (전체 행) | "
          "입력/출력 토큰/문항 | USD/문항 | 형식 오류 | 판정 바뀐 문항 |",
          "| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |"]
    for rep in reports:
        a = rep["sets"]["all"]
        noans = " / ".join(str(c.get("no_answer/answered", 0)) for c in a["confusion_runs"])
        L.append(f"| `{rep['config']}` {LABELS.get(rep['config'], '')} | **{a['score_mean']:.1f}** "
                 f"({' / '.join(f'{x:.1f}' for x in a['score_runs'])}) | {a['score_sd']:.2f} | "
                 f"{a['answer_mean']:.3f} ({' / '.join(f'{x:.3f}' for x in a['answer_runs'])}) | "
                 f"{a['evidence_mean']:.3f} ({' / '.join(f'{x:.3f}' for x in a['evidence_runs'])}) | "
                 f"{' / '.join(map(str, rep['unjust_runs']))} | {noans} | {a['p50_mean']:.2f} | {rep['p95_pooled']:.2f} | "
                 f"{a['in_tok']:,.0f} / {a['out_tok']:,.0f} | {a['cost_q']:.5f} | "
                 f"{sum(rep['format_errors'].values())} | {len(rep['flips'])} |")
    L += ["", "## 질문셋별", "",
          "| 질문셋 | 구성 | 대회 점수 추정 | Answer Acc | Evidence@5 | P95 s (실행 평균) | USD/문항 | 판정 바뀐 문항 |",
          "| --- | --- | --- | --- | --- | ---: | ---: | --- |"]
    for s in ("dev", "jb_eval", "day1"):
        for rep in reports:
            x = rep["sets"].get(s)
            if not x:
                continue
            L.append(f"| {s} | `{rep['config']}` | {x['score_mean']:.1f} ({' / '.join(f'{v:.1f}' for v in x['score_runs'])}) | "
                     f"{x['answer_mean']:.3f} | {x['evidence_mean']:.3f} | {x['p95_mean']:.2f} | {x['cost_q']:.5f} | "
                     f"{', '.join(x['flips']) or '-'} |")
    L += ["", "## 거절 혼동표 (all, 실행별)", "",
          "| 구성 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답 |", "| --- | --- | --- | --- | --- |"]
    for rep in reports:
        c = rep["sets"]["all"]["confusion_runs"]

        def j(key):
            return " / ".join(str(x.get(key, 0)) for x in c)
        L.append(f"| `{rep['config']}` | {j('answerable/answered')} | {j('answerable/abstained')} | "
                 f"{j('no_answer/abstained')} | {j('no_answer/answered')} |")
    L += ["", "## 구성별 세부", ""]
    for rep in reports:
        L += [f"### `{rep['config']}`", "",
              f"- 부당 거절 id: {', '.join(rep['unjust_ids']) or '없음'} / 답 없음인데 응답: {', '.join(rep['noans_answered_ids']) or '없음'}",
              f"- 판정 바뀐 문항: {', '.join(f'{i}({chr(47).join(str(v) for v in rep['verdicts'][i].values())})' for i in rep['flips']) or '없음'}",
              f"- 거절 여부 바뀐 문항: {', '.join(rep['abstain_flips']) or '없음'}",
              f"- wrong/partial (id:판정 횟수): {', '.join(f'{k}×{v}' for k, v in rep['wrong_partial'].items()) or '없음'}",
              f"- Evidence@5 미적중 (한 번이라도): {', '.join(rep['evidence_miss_ids']) or '없음'}",
              f"- 형식 오류: {rep['format_errors'] or 0} {'; '.join(rep['format_error_ids'][:10])}",
              f"- 최대 응답 시간 {rep['max_s']:.2f}s, 생성 오류 {rep['generation_errors']}, 로그 누락 {rep['log_missing']}, "
              f"리라이트 실패 {rep['rewrite_failed']}, 리랭킹 호출 {rep['rerank_calls']}(순서 못 받음 {rep['rerank_not_ok']}, "
              f"시간 초과 {rep['rerank_timeout']}), 인용 줄 상태 {rep['cite_status'] or '-'}", ""]
    L += ["## 채택 규칙 적용", "", "| 구성 | 점수 > 기준선 | 부당 거절 늘지 않음 | P95 ≤ 30 s | 형식 오류 0 |",
          "| --- | --- | --- | --- | --- |"]
    for config, checks in decision["checks"].items():
        L.append(f"| `{config}` | " + " | ".join("O" if checks[k] else "x" for k in
                 ("score_above_baseline", "unjust_not_more", "p95_le_30", "format_ok")) + " |")
    L += ["", "단순한 구성부터 차례로: 더 복잡한 구성의 가장 낮은 실행 점수가 지금 고른 구성의 가장 높은 실행 점수보다 높을 때만 바꿉니다.", ""]
    for st in decision["steps"]:
        L.append(f"- `{st['from']}` → `{st['to']}`: 평균 {st['gain']:+.1f}, 반복 편차 밖 {'예 → 교체' if st['beyond_spread'] else '아니오 → 유지'}")
    L += ["", f"**채택: `{decision['adopted']}`**", ""]
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(description="jb stage-4 Step 7 final comparison")
    parser.add_argument("--configs", nargs="+", default=DEFAULT_CONFIGS, help="simplest (baseline) first")
    args = parser.parse_args()
    questions = ev.load_questions(ev.DEFAULT_SETS, ev.DEFAULT_KEY)
    questions_by_id = {q["id"]: q for q in questions}
    reports = [config_report(c, questions_by_id) for c in args.configs]
    decision = decide(reports)
    text = markdown(reports, decision)
    (ev.OUT_DIR / "final_compare.md").write_text(text, encoding="utf-8")
    (ev.OUT_DIR / "final_compare.json").write_text(
        json.dumps({"reports": reports, "decision": decision}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
