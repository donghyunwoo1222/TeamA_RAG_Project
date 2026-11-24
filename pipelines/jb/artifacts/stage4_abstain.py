"""jb stage 4 - Step 2: abstention policy analysis (LLM refusal x score refusal), offline.

Reads stage4_eval.py run logs (data/.eval/stage4/<config>/run<N>.jsonl) and
  1. classifies every row: score refusal (low_score) / model refusal (unknown_model, out_of_scope) /
     LLM refusal by marker / LLM refusal by refusal sentences (text rule) / answer made only of refusal
     sentences but not abstained / answer with some refusal sentences / plain answer;
  2. derives "+ text rule" and rrf_top1 thresholds from RAW runs (runs made with
     {"abstain": {"threshold": null, "text_rule": false}}, so every question reached the LLM and the
     refusal-sentence check is only logged): the text rule and the threshold are deterministic functions
     of the logged LLM text (generation.natural_abstention) and rrf_top1 (abstain_signal.value), so no
     LLM answer call is repeated. New answer texts are graded with stage4_eval.Judge (cached).

Usage (from the project root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_abstain.py --status baseline s2_v2_raw s2_v3_raw \
        --raw v2=s2_v2_raw v3=s2_v3_raw
Writes data/.eval/stage4/abstain_analysis.md / .json (ids only; no question text).
"""

import argparse
import copy
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage4_eval as ev  # noqa: E402

import pipelines.jb as jb  # noqa: E402

FIXED_THRESHOLDS = (0.0, 0.0261)
SEARCH_MAX = 0.045            # threshold search range (all answerable rrf_top1 lie above ~0.026)
STATUS_KINDS = ("score", "model", "llm_marker", "llm_text", "text_refusal_answer", "partial_refusal_answer",
                "answer", "other")
STATUS_LABEL = {"score": "점수 거절", "model": "모델 거절", "llm_marker": "LLM 거절(표식)",
                "llm_text": "LLM 거절(문장 규칙)", "text_refusal_answer": "'확인되지 않습니다'류만으로 된 답변(거절 아님)",
                "partial_refusal_answer": "일부 문장만 '확인되지 않습니다'류인 답변", "answer": "일반 답변",
                "other": "기타(오류 등)"}


def sentences(text):
    return [s.strip() for s in jb.SENTENCE_BREAK.split(jb.MARKUP.sub("", text or "")) if s.strip(" .")]


def classify(row):
    reason = row.get("abstain_reason")
    gen = row.get("generation") or {}
    if row["abstained"]:
        if reason in ("unknown_model", "out_of_scope"):
            return "model"
        if reason == "low_score":
            return "score"
        if reason == "llm_no_answer":
            return "llm_marker" if gen.get("no_answer_marker") else "llm_text"
        return "other"
    if gen.get("natural_abstention") or jb.is_refusal(row["answer"]):
        return "text_refusal_answer"
    if any(jb.REFUSAL_PHRASE.search(s) for s in sentences(row["answer"])):
        return "partial_refusal_answer"
    return "answer"


def rrf(row):
    return (row.get("abstain_signal") or {}).get("value")


def derive(row, text_rule, threshold):
    """Row as answer() would have returned it with this text rule / threshold (raw run in)."""
    out = copy.deepcopy(row)
    gen = row.get("generation") or {}
    reason = row.get("abstain_reason")
    if reason in ("unknown_model", "out_of_scope", "no_candidates"):
        return out
    value = rrf(row)
    if threshold and value is not None and value < threshold:
        reason = "low_score"
    elif text_rule and not row["abstained"] and gen.get("natural_abstention"):
        reason = "llm_no_answer"
    if reason != row.get("abstain_reason"):
        out.update(abstained=True, answer=jb.ABSTAIN_TEXT, evidence=[], abstain_reason=reason)
        out["derived"] = True
    return out


def grade(rows, questions_by_id, judge):
    verdicts = ev.judge_many(judge, [(questions_by_id[r["id"]], r["answer"], r["abstained"]) for r in rows])
    for row, v in zip(rows, verdicts):
        row["verdict"] = v["verdict"]
    return rows


def run_metrics(rows, questions_by_id):
    out = {s: ev.set_metrics([r for r in rows if r["set"] == s], questions_by_id) for s in ("dev", "jb_eval", "day1")}
    out["all"] = ev.set_metrics(rows, questions_by_id)
    out["false_reject_ids"] = sorted(r["id"] for r in rows if r["abstained"] and questions_by_id[r["id"]]["answerable"])
    out["true_abstain_ids"] = sorted(r["id"] for r in rows
                                     if r["abstained"] and questions_by_id[r["id"]]["answerable"] is False)
    return out


def fill_missing_logs(runs_by_name):
    """Rows whose retrieval-log line was not written (two eval processes appending at once): rrf_top1 from
    another run of the same question (retrieval is deterministic), the text rule from is_refusal(answer)
    (only answered rows can lack it: abstained rows lose their text). Returns the patched (config, run, id)."""
    values = {}
    for runs in runs_by_name.values():
        for rows in runs.values():
            for r in rows:
                if rrf(r) is not None:
                    values.setdefault(r["id"], rrf(r))
    patched = []
    for name, runs in runs_by_name.items():
        for n, rows in runs.items():
            for r in rows:
                if r.get("log_found"):
                    continue
                if r["abstained"]:
                    raise ValueError(f"{name} run{n} {r['id']}: abstained row without a log line")
                r["abstain_signal"] = {"value": values.get(r["id"])}
                r["generation"] = {"natural_abstention": jb.is_refusal(r["answer"]), "no_answer_marker": False}
                patched.append(f"{name} run{n} {r['id']}")
    return patched


def config_runs(raw_runs, text_rule, threshold, questions_by_id, judge):
    return {n: grade([derive(r, text_rule, threshold) for r in rows], questions_by_id, judge)
            for n, rows in raw_runs.items()}


def confusion_row(per_run, s):
    def c(key):
        return " / ".join(str(m[s]["confusion"].get(key, 0)) for m in per_run.values())
    return c("answerable/answered"), c("answerable/abstained"), c("no_answer/abstained"), c("no_answer/answered")


def avg(per_run, s, field):
    return ev.mean([m[s][field] for m in per_run.values()])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--status", nargs="*", default=[], help="configs to classify as run (no derivation)")
    parser.add_argument("--raw", nargs="*", default=[], help="NAME=config of raw runs (threshold off, text rule off)")
    parser.add_argument("--sets", nargs="+", default=ev.DEFAULT_SETS)
    parser.add_argument("--key", default=ev.DEFAULT_KEY)
    args = parser.parse_args(argv)

    questions = ev.load_questions(args.sets, args.key)
    qbyid = {q["id"]: q for q in questions}
    judge = ev.Judge()
    lines, dump = [], {"status": {}, "configs": {}, "sweep": {}}

    # ---- 1. status tables
    for config in args.status:
        runs = ev.load_runs(config)
        meta = json.loads((ev.OUT_DIR / config / "config.json").read_text(encoding="utf-8"))
        counts = {n: Counter() for n in runs}
        ids = defaultdict(lambda: defaultdict(set))
        for n, rows in runs.items():
            for r in rows:
                a = "answerable" if qbyid[r["id"]]["answerable"] else "no_answer"
                kind = classify(r)
                counts[n][(a, kind)] += 1
                ids[(a, kind)][r["id"]].add(n)
        lines += [f"## 현황 `{config}` (override {json.dumps(meta['override'], ensure_ascii=False)}, "
                  f"index {meta['index_run_id']}, commit {meta.get('commit')})", "",
                  "| 분류 | 답 있음 (run별) | 답 없음 (run별) | 문항 id (답 있음) | 문항 id (답 없음) |",
                  "| --- | --- | --- | --- | --- |"]
        for kind in STATUS_KINDS:
            vals = [" / ".join(str(counts[n][(a, kind)]) for n in runs) for a in ("answerable", "no_answer")]
            if vals == ["0 / 0", "0 / 0"] or vals == ["0", "0"]:
                continue
            def idlist(a):
                return ", ".join(f"{i}" + ("" if len(rs) == len(runs) else f"(run{'/'.join(map(str, sorted(rs)))})")
                                 for i, rs in sorted(ids[(a, kind)].items())) if kind != "answer" else "-"
            lines.append(f"| {STATUS_LABEL[kind]} | {vals[0]} | {vals[1]} | {idlist('answerable') or '-'} | "
                         f"{idlist('no_answer') or '-'} |")
        lines.append("")
        dump["status"][config] = {str(n): {f"{a}/{k}": v for (a, k), v in c.items()} for n, c in counts.items()}

    raw = dict(item.split("=", 1) for item in args.raw)
    raw_runs = {name: ev.load_runs(config) for name, config in raw.items()}
    if not raw_runs:
        print("\n".join(lines))
        return 0
    patched = fill_missing_logs(raw_runs)
    lines += ["로그 줄이 없어 보완한 행: " + (", ".join(patched) or "없음"), ""]

    # ---- 2. threshold sweep (all derived configs)
    values = sorted({v for runs in raw_runs.values() for rows in runs.values() for r in rows
                     if (v := rrf(r)) is not None and v < SEARCH_MAX})
    grid = sorted(set(FIXED_THRESHOLDS) | {round((a + b) / 2, 5) for a, b in zip(values, values[1:])})
    variants = [(name, tr) for name in raw_runs for tr in (False, True)]
    label = {(n, tr): n + ("+후처리" if tr else "") for n, tr in variants}
    best, sweep = {}, {}
    for name, tr in variants:
        rows_by_t = {}
        for t in grid:
            runs = {n: [derive(r, tr, t) for r in rows] for n, rows in raw_runs[name].items()}
            fr = [sum(1 for r in rows if r["abstained"] and qbyid[r["id"]]["answerable"]) for rows in runs.values()]
            ta = [sum(1 for r in rows if r["abstained"] and qbyid[r["id"]]["answerable"] is False)
                  for rows in runs.values()]
            rows_by_t[t] = {"false_reject": fr, "true_abstain": ta,
                            "net": ev.mean([a - f for a, f in zip(ta, fr)])}
        sweep[label[(name, tr)]] = rows_by_t
        top = max(rows_by_t.values(), key=lambda m: m["net"])["net"]
        best[(name, tr)] = min(t for t, m in rows_by_t.items() if m["net"] == top)   # lowest t at the best net
    dump["sweep"] = {k: {str(t): m for t, m in v.items()} for k, v in sweep.items()}

    lines += ["## 임계값별 부당 거절 / 답 없음 거절 (run별, 답변 LLM 재호출 없음)", "",
              "임계값은 `rrf_top1 < t`이면 점수 거절. 0 = 끔. 값이 바뀌는 지점만 적습니다.", "",
              "| t | " + " | ".join(f"{label[v]} 부당 거절 | {label[v]} 답 없음 거절" for v in variants) + " |",
              "| ---: | " + " | ".join("--- | ---" for _ in variants) + " |"]
    previous = None
    for t in grid:
        cells = []
        for v in variants:
            m = sweep[label[v]][t]
            cells.append(f"{'/'.join(map(str, m['false_reject']))} | {'/'.join(map(str, m['true_abstain']))}")
        if cells != previous or t in FIXED_THRESHOLDS or t in best.values():
            lines.append(f"| {t:.5f} | " + " | ".join(cells) + " |")
        previous = cells
    lines += ["", "혼동표 기준 최적 임계값(답 없음 거절 − 부당 거절의 평균이 최대인 가장 작은 t): "
              + ", ".join(f"{label[v]} {best[v]:.5f}" for v in variants), ""]

    # ---- 3. configs x thresholds: confusion + accuracy
    lines += ["## 구성별 혼동표와 Answer Accuracy (run1 / run2)", "",
              "| 구성 | t | 질문셋 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답 | Answer Acc | Evidence@5 | 대회 점수 추정 | 부당 거절 id | 답 없음 거절 id |",
              "| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for v in variants:
        for t in sorted({*FIXED_THRESHOLDS, best[v]}):
            runs = config_runs(raw_runs[v[0]], v[1], t, qbyid, judge)
            per_run = {n: run_metrics(rows, qbyid) for n, rows in runs.items()}
            key = f"{label[v]}@{t}"
            dump["configs"][key] = {"per_run": per_run,
                                    "verdicts": {n: {r["id"]: r["verdict"] for r in rows} for n, rows in runs.items()},
                                    "abstained": {n: {r["id"]: r["abstained"] for r in rows} for n, rows in runs.items()}}
            for s in ("dev", "jb_eval", "day1", "all"):
                c = confusion_row(per_run, s)
                acc = " / ".join(ev.fmt(m[s]["answer_accuracy"]) for m in per_run.values())
                evd = ev.fmt(avg(per_run, s, "evidence_at5"))
                sc = ev.fmt(avg(per_run, s, "score"), ".1f")
                fr = tr_ = ""
                if s == "all":
                    fr = "; ".join(",".join(m["false_reject_ids"]) or "-" for m in per_run.values())
                    tr_ = "; ".join(",".join(m["true_abstain_ids"]) or "-" for m in per_run.values())
                name = f"**{label[v]}**" if s == "all" else label[v]
                lines.append(f"| {name} | {t:g} | {s} | {c[0]} | {c[1]} | {c[2]} | {c[3]} | "
                             f"{ev.fmt(avg(per_run, s, 'answer_accuracy'))} ({acc}) | {evd} | {sc} | {fr} | {tr_} |")
    lines += ["", f"채점: {dict(judge.stats)}", ""]

    # ---- 4. rrf_top1 of the no-answer questions and the lowest answerable ones
    first = next(iter(raw_runs.values()))
    vals = defaultdict(list)
    for rows in first.values():
        for r in rows:
            if rrf(r) is not None:
                vals[r["id"]].append(rrf(r))
    lines += ["## rrf_top1 분포 (검색은 결정적이라 실행·구성과 무관)", "",
              "| id | 답 있음 | rrf_top1 |", "| --- | --- | ---: |"]
    order = sorted(vals, key=lambda i: min(vals[i]))
    shown = [i for i in order if qbyid[i]["answerable"] is False] + \
            [i for i in order if qbyid[i]["answerable"]][:8]
    for i in sorted(shown, key=lambda i: min(vals[i])):
        lines.append(f"| {i} | {'O' if qbyid[i]['answerable'] else 'X'} | {min(vals[i]):.5f} |")
    no_signal = sorted(i for i in qbyid if i not in vals)
    lines += ["", "rrf_top1 없음(모델 거절 등): " + (", ".join(no_signal) or "없음"), ""]

    text = "\n".join(lines) + "\n"
    (ev.OUT_DIR / "abstain_analysis.md").write_text(text, encoding="utf-8")
    (ev.OUT_DIR / "abstain_analysis.json").write_text(json.dumps(dump, ensure_ascii=False, indent=1, default=str),
                                                      encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
