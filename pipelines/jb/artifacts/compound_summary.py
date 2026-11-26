"""jb compound Step 6: final comparison of the candidate configurations (read-only aggregation).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_summary.py
    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_summary.py --configs s6_off s6_expand s6_compound s6_retry

Reads data/.eval/stage4/<config>/run*.jsonl (graded by stage4_eval.py --item-judge) for the main sets
(compound_eval, portal31, answer key 50, jb_eval) and data/.eval/stage4/<config>_dev/ for dev (10): the
answer key 50 holds the DEV-01..10 ids too, so dev runs in its own folder with its own hints.
For the retry config the retry outcome comes from data/.logs/jb/retrieval.jsonl (record["compound"]["retry"]).

Prints Markdown (ids only, no question text):
1. per config x set: Answer Acc / Evidence@5 / estimate (mean and per run), flips, P95, tokens, USD per question
2. adoption check: mean estimate over answer key 50 + portal31 vs expand, run spread, no-answer refusals, P95,
   format errors (preflight_check.check_response on the stored response fields)
3. compound items (compound_eval): item answer rate / wrong / missing per run
4. refusal confusion per set (run1 / run2 / run3)
5. retry outcome and per-question verdict changes vs expand
Also writes data/.eval/compound_summary/compare.{md,json}.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts import preflight_check as pf  # noqa: E402
from pipelines.jb.artifacts import stage4_eval as ev  # noqa: E402

STAGE4 = ev.OUT_DIR
OUT = ROOT / "data" / ".eval" / "compound_summary"
MAIN_SETS = ["pipelines/jb/artifacts/compound_eval.jsonl", "pipelines/jb/artifacts/portal31.jsonl",
             "eval/brother10-public-v2-answer-key-review.jsonl", "pipelines/jb/artifacts/jb_eval.jsonl"]
DEV_SETS = ["eval/dev-questions.jsonl"]
KEY_SET = "brother10-public-v2-answer-key-review"
SET_LABEL = {"compound_eval": "compound_eval", "portal31": "portal31", KEY_SET: "정답 키 50",
             "jb_eval": "jb_eval", "dev": "dev"}
SET_ORDER = ["compound_eval", "portal31", KEY_SET, "jb_eval", "dev"]
ADOPT_SETS = [KEY_SET, "portal31"]
CONFIG_LABEL = {"s6_off": "리라이트 끔", "s6_expand": "리라이트 expand",
                "s6_compound": "decompose + compound + 항목별 프롬프트", "s6_retry": "+ retry_missing"}
BASELINE = "s6_expand"
P95_LIMIT = 30.0


def fmt(value, spec=".3f"):
    return "-" if value is None else format(value, spec)


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def format_errors(row):
    """Stored response fields -> the preflight check names that fail (HTTP-level checks do not apply)."""
    body = {"answer": row["answer"], "evidence": row["evidence"], "abstained": row["abstained"],
            "retrieved_chunk_ids": row["retrieved_chunk_ids"], "usage": row["usage"]}
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    fail, _ = pf.check_response(200, {"Content-Type": "application/json; charset=utf-8"}, raw, row["seconds"])
    return [name for name, reason in fail.items() if reason]


def load(config, folder_suffix, questions_by_id):
    """{run: rows} for one stage4 folder ({} when missing)."""
    folder = config + folder_suffix
    if not (STAGE4 / folder).is_dir():
        return {}
    runs = ev.load_runs(folder)
    for rows in runs.values():
        for row in rows:
            if row["id"] not in questions_by_id:
                raise ValueError(f"{folder}: unknown id {row['id']}")
    return runs


def per_set_runs(runs, set_name, questions_by_id):
    return {n: ev.set_metrics([r for r in rows if r["set"] == set_name], questions_by_id)
            for n, rows in runs.items() if any(r["set"] == set_name for r in rows)}


def flips(runs, set_name):
    verdicts = defaultdict(set)
    for rows in runs.values():
        for r in rows:
            if r["set"] == set_name:
                verdicts[r["id"]].add(r.get("verdict"))
    return sorted(i for i, v in verdicts.items() if len(v) > 1)


def log_records(request_ids):
    out = {}
    path = ROOT / "data" / ".logs" / "jb" / "retrieval.jsonl"
    if not path.is_file():
        return out
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if '"request_id"' not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("request_id") in request_ids:
                out[record["request_id"]] = record
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--configs", nargs="+", default=list(CONFIG_LABEL))
    args = parser.parse_args()

    q_main = {q["id"]: q for q in ev.load_questions(MAIN_SETS, ev.DEFAULT_KEY)}
    q_dev = {q["id"]: q for q in ev.load_questions(DEV_SETS, ev.DEFAULT_KEY)}
    data = {}
    for c in args.configs:
        data[c] = {"main": load(c, "", q_main), "dev": load(c, "_dev", q_dev)}

    def set_source(s):
        return ("dev", q_dev) if s == "dev" else ("main", q_main)

    metrics = {}       # (config, set) -> {run: set_metrics}
    for c in args.configs:
        for s in SET_ORDER:
            part, qs = set_source(s)
            m = per_set_runs(data[c][part], s, qs)
            if m:
                metrics[(c, s)] = m

    lines = ["## 1. 최종 비교표 (각 3회, 값은 실행 평균, 괄호는 run1 / run2 / run3)", "",
             "| 구성 | 질문셋 | 문항 | Answer Acc | Evidence@5 | 대회 점수 추정 | 판정 바뀐 문항 | P95 s | 입력 토큰/문항 | "
             "출력 토큰/문항 | USD/문항 |",
             "| --- | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |"]
    result = {"configs": args.configs, "sets": {}, "adopt": {}, "items": {}, "confusion": {}, "retry": {}}
    for c in args.configs:
        for s in SET_ORDER:
            m = metrics.get((c, s))
            if not m:
                continue
            part, _qs = set_source(s)
            runs = [m[n] for n in sorted(m)]
            acc = [x["answer_accuracy"] for x in runs]
            score = [x["score"] for x in runs]
            row = {"n": runs[0]["n"], "acc": mean(acc), "acc_runs": acc, "ev5": mean([x["evidence_at5"] for x in runs]),
                   "score": mean(score), "score_runs": score, "flips": flips(data[c][part], s),
                   "p95": mean([x["p95_s"] for x in runs]), "tin": mean([x["input_tokens_per_q"] for x in runs]),
                   "tout": mean([x["output_tokens_per_q"] for x in runs]),
                   "usd": mean([x["cost_usd_per_q"] for x in runs])}
            result["sets"][f"{c}|{s}"] = row
            lines.append(
                f"| {CONFIG_LABEL.get(c, c)} | {SET_LABEL[s]} | {row['n']} | {fmt(row['acc'])} "
                f"({' / '.join(fmt(v) for v in acc)}) | {fmt(row['ev5'])} | **{fmt(row['score'], '.1f')}** "
                f"({' / '.join(fmt(v, '.1f') for v in score)}) | {len(row['flips'])} | {fmt(row['p95'], '.2f')} | "
                f"{fmt(row['tin'], ',.0f')} | {fmt(row['tout'], '.1f')} | {fmt(row['usd'], '.5f')} |")

    # ---- whole-config numbers: all rows (main + dev) per run
    lines += ["", "## 2. 채택 규칙 확인", "",
              "정답 키 50 + portal31 점수는 두 질문셋 점수의 평균(run별로 평균한 뒤 3회 평균)입니다. 실행 편차는 그 run별 값의 "
              "최대 − 최소입니다. 거절·P95·형식 오류는 다섯 질문셋 전체(3회) 기준입니다.", "",
              "| 구성 | 정답 키+portal31 점수 (run별) | 실행 편차 | expand 대비 | 답 없음 거절 (run별) | 부당 거절 (run별) | "
              "P95 s (run별 최대) | 형식 오류 | 입력 토큰/문항 (전체) | USD/문항 (전체) |",
              "| --- | --- | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |"]
    adopt = {}
    for c in args.configs:
        runs_n = sorted(set.intersection(*[set(metrics[(c, s)]) for s in ADOPT_SETS if (c, s) in metrics]) or set())
        combined = [mean([metrics[(c, s)][n]["score"] for s in ADOPT_SETS]) for n in runs_n]
        all_runs = defaultdict(list)
        for part, qs in (("main", q_main), ("dev", q_dev)):
            for n, rows in data[c][part].items():
                all_runs[n] += [(r, qs[r["id"]]) for r in rows]
        no_ans = {n: (sum(1 for r, q in rs if q["answerable"] is False and r["abstained"]),
                      sum(1 for r, q in rs if q["answerable"] is False)) for n, rs in sorted(all_runs.items())}
        unjust = {n: sum(1 for r, q in rs if q["answerable"] and r["abstained"]) for n, rs in sorted(all_runs.items())}
        p95 = {n: ev.percentile([r["seconds"] for r, _q in rs], 0.95) for n, rs in sorted(all_runs.items())}
        errors = Counter(name for rs in all_runs.values() for r, _q in rs for name in format_errors(r))
        tin = mean([sum(int(r["usage"].get("input_tokens", 0)) for r, _q in rs) / len(rs) for rs in all_runs.values()])
        usd = mean([sum(int(r["usage"].get("input_tokens", 0)) / 1e6 * ev.PRICE_IN
                        + int(r["usage"].get("output_tokens", 0)) / 1e6 * ev.PRICE_OUT for r, _q in rs) / len(rs)
                     for rs in all_runs.values()])
        adopt[c] = {"combined": mean(combined), "combined_runs": combined,
                    "spread": (max(combined) - min(combined)) if combined else None,
                    "no_answer_abstained": no_ans, "unjust": unjust, "p95": p95, "p95_max": max(p95.values(), default=None),
                    "format_errors": dict(errors), "tin": tin, "usd": usd}
    base = adopt.get(BASELINE) or {}
    for c in args.configs:
        a = adopt[c]
        diff = None if a["combined"] is None or base.get("combined") is None else a["combined"] - base["combined"]
        a["diff_vs_expand"] = diff
        lines.append(
            f"| {CONFIG_LABEL.get(c, c)} | **{fmt(a['combined'], '.1f')}** ({' / '.join(fmt(v, '.1f') for v in a['combined_runs'])}) | "
            f"{fmt(a['spread'], '.1f')} | {'-' if c == BASELINE or diff is None else format(diff, '+.1f')} | "
            f"{' / '.join(f'{k}/{t}' for k, t in a['no_answer_abstained'].values())} | "
            f"{' / '.join(str(v) for v in a['unjust'].values())} | {fmt(a['p95_max'], '.2f')} | "
            f"{sum(a['format_errors'].values())}{' ' + str(a['format_errors']) if a['format_errors'] else ''} | "
            f"{fmt(a['tin'], ',.0f')} | {fmt(a['usd'], '.5f')} |")
    result["adopt"] = adopt

    # ---- compound items
    lines += ["", "## 3. 복합 질문 항목 (compound_eval, 자동 채점 j3i)", "",
              "| 구성 | 항목 답변률 run1 / run2 / run3 (평균) | 항목 틀림 (run별) | 항목 빠짐 (run별) |",
              "| --- | --- | --- | --- |"]
    for c in args.configs:
        per = []
        for n, rows in sorted(data[c]["main"].items()):
            v = [x for r in rows if r["set"] == "compound_eval" for x in (r.get("item_verdicts") or [])]
            per.append((sum(x == "answered" for x in v), sum(x == "wrong" for x in v), sum(x == "missing" for x in v), len(v)))
        result["items"][c] = per
        rates = [a / t for a, _w, _m, t in per if t]
        lines.append(f"| {CONFIG_LABEL.get(c, c)} | {' / '.join(f'{a}/{t}' for a, _w, _m, t in per)} ({fmt(mean(rates))}) | "
                     f"{' / '.join(str(w) for _a, w, _m, _t in per)} | {' / '.join(str(m) for _a, _w, m, _t in per)} |")

    # ---- confusion per set
    lines += ["", "## 4. 거절 혼동표 (run1 / run2 / run3)", "",
              "| 구성 | 질문셋 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답(오답) |",
              "| --- | --- | --- | --- | --- | --- |"]
    for c in args.configs:
        for s in SET_ORDER:
            m = metrics.get((c, s))
            if not m:
                continue
            runs = [m[n] for n in sorted(m)]

            def counts(key):
                return " / ".join(str(x["confusion"].get(key, 0)) for x in runs)
            result["confusion"][f"{c}|{s}"] = [x["confusion"] for x in runs]
            lines.append(f"| {CONFIG_LABEL.get(c, c)} | {SET_LABEL[s]} | {counts('answerable/answered')} | "
                         f"{counts('answerable/abstained')} | {counts('no_answer/abstained')} | {counts('no_answer/answered')} |")

    # ---- decompose parts and retry outcome
    lines += ["", "## 5. 분해·재시도 (로그 기준)", "",
              "| 구성 | 질문셋 | 행 | compound 적용 행 | 재시도 | 채움 | 로그 없음 |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for c in args.configs:
        rows_all = [(s_part, r) for s_part in ("main", "dev") for rows in data[c][s_part].values() for r in rows]
        logs = log_records({r["request_id"] for _p, r in rows_all})
        for s in SET_ORDER:
            sel = [r for _p, r in rows_all if r["set"] == s]
            if not sel:
                continue
            comp = tried = filled = nolog = 0
            for r in sel:
                rec = logs.get(r["request_id"])
                if rec is None:
                    nolog += 1
                    continue
                cinfo = rec.get("compound") or {}
                if cinfo.get("parts") and not cinfo.get("skipped"):
                    comp += 1
                retry = cinfo.get("retry") or {}
                tried += bool(retry.get("tried"))
                filled += retry.get("result") == "filled"
            result["retry"][f"{c}|{s}"] = {"rows": len(sel), "compound": comp, "tried": tried, "filled": filled,
                                          "no_log": nolog}
            lines.append(f"| {CONFIG_LABEL.get(c, c)} | {SET_LABEL[s]} | {len(sel)} | {comp} | {tried} | {filled} | {nolog} |")

    # ---- per-question changes vs expand (answer key 50 + portal31 + compound_eval)
    if BASELINE in data:
        lines += ["", "## 6. expand 대비 판정이 달라진 문항 (점수 평균 차, 3회)", ""]
        for c in args.configs:
            if c == BASELINE:
                continue
            better, worse = [], []
            for s in SET_ORDER:
                part, _qs = set_source(s)

                def avg(cfg, qid):
                    vals = [ev.SCORE[r["verdict"]] for rows in data[cfg][part].values() for r in rows
                            if r["id"] == qid and r["set"] == s and r.get("verdict") in ev.SCORE]
                    return mean(vals)
                ids = sorted({r["id"] for rows in data[c][part].values() for r in rows if r["set"] == s})
                for qid in ids:
                    a, b = avg(BASELINE, qid), avg(c, qid)
                    if a is None or b is None or abs(b - a) < 1e-9:
                        continue
                    (better if b > a else worse).append(f"{qid}({b - a:+.2f})")
            lines.append(f"- {CONFIG_LABEL.get(c, c)}: 좋아짐 {len(better)} — {', '.join(better) or '없음'}")
            lines.append(f"  - 나빠짐 {len(worse)} — {', '.join(worse) or '없음'}")

    text = "\n".join(lines) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "compare.md").write_text(text, encoding="utf-8")
    (OUT / "compare.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
