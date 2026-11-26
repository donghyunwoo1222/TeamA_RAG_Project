"""jb compound Step 5: compare a base config and the same config + "retry_missing" (read-only).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_retry.py --base s5_base --retry s5_retry \
        --replay s4_answer_parts s3_k2pp

Reads data/.eval/stage4/<config>/run*.jsonl and summary.json (stage4_eval.py --item-judge) and, for the retry
config, record["compound"]["retry"] from data/.logs/jb/retrieval.jsonl (joined on request_id). Prints:
1. per config / set / run: Answer Acc, Evidence@5, score, P95, tokens per question, item answer rate
2. retry outcome per set / run: compound rows, retried rows (rate), filled / kept, skip reasons
3. retried questions (id, run, missing items, rule, result, item verdicts, retry-call tokens)
4. replay of the missing-item rule (pipelines.jb.missing_items) on the final answers of other runs
Ids only, no question text.
"""

import argparse
import ast
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from pipelines import jb  # noqa: E402

STAGE4 = ROOT / "data" / ".eval" / "stage4"
SETS = ("compound_eval", "portal31")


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


def log_records(request_ids):
    out = {}
    if not jb.LOG_PATH.is_file():
        return out
    with jb.LOG_PATH.open(encoding="utf-8") as stream:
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


def n_parts(row):
    return as_dict(row.get("generation")).get("answer_parts") or 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="s5_base")
    parser.add_argument("--retry", default="s5_retry")
    parser.add_argument("--replay", nargs="*", default=[])
    args = parser.parse_args()

    print("## 1. 구성별 지표\n")
    print("| 구성 | 질문셋 | run | 문항 | Answer Acc | Evidence@5 | 점수 추정 | P95 s | 입력 토큰/문항 | 출력 토큰/문항 "
          "| 항목 답변률 | 항목 틀림 | 항목 빠짐 |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    data = {}
    for config in (args.base, args.retry):
        summary = json.loads((STAGE4 / config / "summary.json").read_text(encoding="utf-8"))
        data[config] = runs(config)
        for s in SETS:
            for n, rows in data[config].items():
                m = summary["metrics"][s][str(n)]
                sel = [r for r in rows if r["set"] == s]
                judged = [v for r in sel for v in (r.get("item_verdicts") or [])]
                ok = sum(v == "answered" for v in judged)
                rate = f"{ok / len(judged):.3f} ({ok}/{len(judged)})" if judged else "-"
                print(f"| {config} | {s} | run{n} | {m['n']} | {m['answer_accuracy']:.3f} | "
                      f"{m['evidence_at5']:.3f} | {m['score']:.1f} | {m['p95_s']:.2f} | "
                      f"{m['input_tokens_per_q']:,.0f} | {m['output_tokens_per_q']:.1f} | {rate} | "
                      f"{sum(v == 'wrong' for v in judged) if judged else '-'} | "
                      f"{sum(v == 'missing' for v in judged) if judged else '-'} |")
        flips = summary.get("flips_by_set") or {}
        print(f"\n{config} 판정 바뀐 문항: " + ", ".join(
            f"{s} {len(v) if isinstance(v, (list, dict)) else v}" for s, v in flips.items() if s in SETS) + "\n")

    rows = [(n, r) for n, rs in data[args.retry].items() for r in rs]
    logs = log_records({r["request_id"] for _n, r in rows})
    print("## 2. 재시도 결과 (retry 구성)\n")
    print("| 질문셋 | run | compound 답변 행 | 재시도 | 비율 | 채움 | 그대로 | 건너뜀 사유 | 재시도 호출 입력/출력 토큰 |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |")
    retried = []
    for s in SETS:
        for n in sorted(data[args.retry]):
            sel = [r for k, r in rows if k == n and r["set"] == s]
            comp = [r for r in sel if n_parts(r) >= 2]
            infos = [((logs.get(r["request_id"]) or {}).get("compound") or {}).get("retry") for r in comp]
            tried = [(r, i) for r, i in zip(comp, infos) if i and i.get("tried")]
            skipped = Counter((i or {}).get("skipped", "no_log") for i in infos if not (i and i.get("tried")))
            filled = sum(i["result"] == "filled" for _r, i in tried)
            tin = sum(int((i.get("generation") or {}).get("input_tokens", 0)) for _r, i in tried)
            tout = sum(int((i.get("generation") or {}).get("output_tokens", 0)) for _r, i in tried)
            rate = f"{len(tried) / len(comp):.3f}" if comp else "-"
            print(f"| {s} | run{n} | {len(comp)} | {len(tried)} | {rate} | {filled} | {len(tried) - filled} | "
                  f"{', '.join(f'{k} {v}' for k, v in sorted(skipped.items()))} | {tin:,} / {tout:,} |")
            retried += [(s, n, r, i) for r, i in tried]
            missing_logs = sum(1 for r in sel if r["request_id"] not in logs)
            if missing_logs:
                print(f"<!-- {missing_logs} rows without a log line -->")

    print("\n## 3. 재시도한 문항\n")
    print("| 질문셋 | id | run | 빠진 항목 | 규칙 | 추가 부모 | 결과 | 두 번째 답 빠진 항목 | 항목 판정 | 재시도 s | 재시도 토큰 |")
    print("| --- | --- | --- | --- | --- | ---: | --- | --- | --- | ---: | ---: |")
    for s, n, r, i in retried:
        g = i.get("generation") or {}
        print(f"| {s} | {r['id']} | run{n} | {i.get('missing')} | {i.get('rule')} | {len(i.get('added_parents') or [])} "
              f"| {i.get('result')} | {i.get('missing_after')} | {r.get('item_verdicts')} | {g.get('seconds')} | "
              f"{g.get('input_tokens')}/{g.get('output_tokens')} |")

    print("\n## 4. 빠진 항목 규칙 재생 (최종 답 기준, compound 답변 행)\n")
    print("| 구성 | compound 답변 행 | 판별 불가 | 빠짐 없음 | 일부 빠짐 (재시도 대상) | 모두 빠짐 | 판별 규칙 |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | --- |")
    for config in [args.base, args.retry, *args.replay]:
        all_rows = [r for rs in (data.get(config) or runs(config)).values() for r in rs if r["set"] in SETS]
        counts, rules = Counter(), Counter()
        for r in all_rows:
            k = n_parts(r)
            if k < 2 or r.get("abstained") or not r.get("answer"):
                continue
            missing, rule = jb.missing_items(r["answer"], k)
            rules[rule] += 1
            if missing is None:
                counts["undetermined"] += 1
            elif not missing:
                counts["none"] += 1
            elif len(missing) < k:
                counts["some"] += 1
            else:
                counts["all"] += 1
        total = sum(counts.values())
        print(f"| {config} | {total} | {counts['undetermined']} | {counts['none']} | {counts['some']} | "
              f"{counts['all']} | {', '.join(f'{k} {v}' for k, v in rules.most_common())} |")


if __name__ == "__main__":
    main()
