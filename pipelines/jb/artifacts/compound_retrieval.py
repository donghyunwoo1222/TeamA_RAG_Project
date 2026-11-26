"""jb compound Step 3: compare stage4_eval.py runs of the expand rewrite and decompose + compound (read-only).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_retrieval.py --expand s3_expand --compound s3_compound --off cmp_off

Reads data/.eval/stage4/<config>/run*.jsonl and their retrieval-log lines (data/.logs/jb/retrieval.jsonl).
Output: data/.eval/compound_retrieval/compare.json and compare.md (ids only, no question text):
- decompose outcome per set (parts 1 / 2 / 3, failed call), compound applied, skipped
- item hit rate per question (compound_metrics: gold page of each item inside the first 8 LLM parents of the
  logged ranking; "compound" stage first) for both configs; questions whose mean hit count went up / down
- single-part questions: the whole-question Hybrid ranking (stages.hybrid, before the LLM rerank) of the
  compound run against the rewrite-off run (cmp_off), plus verdict changes against cmp_off and expand
- time / tokens on the compound-applied questions and on the rest
- score-abstention rule: questions where the whole-question signal alone would have abstained
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts import compound_metrics as cm  # noqa: E402

STAGE4 = ROOT / "data" / ".eval" / "stage4"
OUT = ROOT / "data" / ".eval" / "compound_retrieval"


def runs(config):
    out = {}
    for path in sorted((STAGE4 / config).glob("run*.jsonl")):
        if path.stem[3:].isdigit():
            out[int(path.stem[3:])] = cm.read_jsonl(path)
    return out


def logs_for(request_ids):
    wanted = set(request_ids)
    prefixes = {rid.split("-r")[0].encode() for rid in wanted}
    out = {}
    with cm.LOG.open("rb") as stream:
        for raw in stream:
            if not any(p in raw[:400] for p in prefixes):
                continue
            try:
                rec = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if rec.get("request_id") in wanted:
                out[rec["request_id"]] = rec
    return out


def hybrid_ids(rec):
    return [x["chunk_id"] for x in (rec.get("stages") or {}).get("hybrid") or []]


def percentile(values, q):
    values = sorted(values)
    if not values:
        return None
    pos = (len(values) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--expand", default="s3_expand")
    parser.add_argument("--compound", default="s3_compound")
    parser.add_argument("--off", default="cmp_off")
    args = parser.parse_args()

    questions = {r["id"]: r for r in cm.read_jsonl(cm.SET_FILE)}
    parent_of, pages = cm.chunk_maps()
    data = {name: runs(name) for name in (args.expand, args.compound, args.off)}
    logs = logs_for(r["request_id"] for rr in data.values() for rows in rr.values() for r in rows)
    lines, report = [], {}

    # ---- decompose outcome
    comp = data[args.compound]
    outcome = defaultdict(Counter)
    parts_of = defaultdict(list)          # id -> n_parts per run (0 = failed call)
    for n, rows in comp.items():
        for r in rows:
            rec = logs.get(r["request_id"]) or {}
            rw = rec.get("rewrite") or {}
            n_parts = rw.get("n_parts") or 0
            parts_of[r["id"]].append(n_parts)
            info = rec.get("compound") or {}
            key = ("failed" if not rw.get("ok") else f"parts{n_parts}")
            outcome[(r["set"], n)][key] += 1
            if n_parts >= 2:
                outcome[(r["set"], n)]["skipped" if info.get("skipped") else "applied"] += 1
    lines += ["## decompose 결과 (문항 수)", "", "| 질문셋 | run | parts 1 | parts 2 | parts 3 | 호출 실패 | compound 적용 | 건너뜀 |",
              "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for (set_name, n), c in sorted(outcome.items()):
        lines.append(f"| {set_name} | run{n} | {c['parts1']} | {c['parts2']} | {c['parts3']} | {c['failed']} | "
                     f"{c['applied']} | {c['skipped']} |")
    report["outcome"] = {f"{s}/run{n}": dict(c) for (s, n), c in outcome.items()}

    # ---- item hits
    hits = {}
    for name in (args.expand, args.compound):
        result = cm.evaluate(name, questions, parent_of, pages)
        hits[name] = result
        report[f"item_summary_{name}"] = cm.summarize(result)
    lines += ["", "## 항목 적중률 (compound_eval)", "", "| 구성 | run | 항목 적중률 | 모든 항목 적중 문항 | 항목 답변률 | 항목 틀림 | 항목 빠짐 |",
              "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for name in (args.expand, args.compound):
        for n, s in report[f"item_summary_{name}"].items():
            lines.append(f"| {name} | run{n} | {s['item_hit']:.3f} ({sum(sum(v['hits']) for v in hits[name][n].values())}/"
                         f"{s['items']}) | {s['all_items_hit_q']}/{s['questions']} | "
                         f"{'-' if s['item_answer'] is None else format(s['item_answer'], '.3f')} | {s['item_wrong']} | "
                         f"{s['item_missing']} |")
    up, down, per_q = [], [], {}
    for qid in questions:
        a = [sum(hits[args.expand][n][qid]["hits"]) for n in hits[args.expand] if qid in hits[args.expand][n]]
        b = [sum(hits[args.compound][n][qid]["hits"]) for n in hits[args.compound] if qid in hits[args.compound][n]]
        if not a or not b:
            continue
        per_q[qid] = {"expand": a, "compound": b, "items": len(questions[qid]["items"]), "n_parts": parts_of.get(qid),
                      "expand_hits": [hits[args.expand][n][qid]["hits"] for n in hits[args.expand]],
                      "compound_hits": [hits[args.compound][n][qid]["hits"] for n in hits[args.compound]],
                      "expand_items": [hits[args.expand][n][qid]["item_verdicts"] for n in hits[args.expand]],
                      "compound_items": [hits[args.compound][n][qid]["item_verdicts"] for n in hits[args.compound]]}
        if mean(b) > mean(a):
            up.append(qid)
        elif mean(b) < mean(a):
            down.append(qid)
    report["item_per_question"], report["up"], report["down"] = per_q, up, down
    lines += ["", f"항목 적중이 오른 문항: {', '.join(up) or '없음'}", f"항목 적중이 내려간 문항: {', '.join(down) or '없음'}", "",
              "| id | parts (run별) | expand 적중 | compound 적중 | expand 항목 판정 | compound 항목 판정 |", "| --- | --- | --- | --- | --- | --- |"]

    def marks(hit_lists):
        return " / ".join("".join("O" if h else "x" for h in hl) for hl in hit_lists)

    def verdicts(vl):
        return " / ".join(",".join((v or "-")[0] for v in (x or [])) or "-" for x in vl)
    for qid, v in per_q.items():
        if v["expand_hits"] != v["compound_hits"] or v["expand_items"] != v["compound_items"] or qid in up + down:
            lines.append(f"| {qid} | {v['n_parts']} | {marks(v['expand_hits'])} | {marks(v['compound_hits'])} | "
                         f"{verdicts(v['expand_items'])} | {verdicts(v['compound_items'])} |")

    # ---- single-part questions: whole-question ranking vs rewrite off
    off_rec = {}
    for rows in data[args.off].values():
        for r in rows:
            off_rec.setdefault((r["set"], r["id"]), []).append((r, logs.get(r["request_id"]) or {}))
    single = {"rows": 0, "hybrid_same": 0, "hybrid_diff": [], "no_off": 0}
    verdict_vs = {"off": Counter(), "expand": Counter()}
    exp_rows = defaultdict(list)
    for rows in data[args.expand].values():
        for r in rows:
            exp_rows[(r["set"], r["id"])].append(r)
    single_ids = set()
    for n, rows in comp.items():
        for r in rows:
            rec = logs.get(r["request_id"]) or {}
            if rec.get("compound") and not rec["compound"].get("skipped"):
                continue
            single["rows"] += 1
            single_ids.add((r["set"], r["id"]))
            others = off_rec.get((r["set"], r["id"]))
            if not others:
                single["no_off"] += 1
                continue
            if any(hybrid_ids(rec) == hybrid_ids(o_rec) for _o, o_rec in others):
                single["hybrid_same"] += 1
            else:
                single["hybrid_diff"].append(f"{r['id']}@run{n}")
    for key in single_ids:
        comp_v = [r.get("verdict") for rows in comp.values() for r in rows if (r["set"], r["id"]) == key]
        for label, source in (("off", [o for o, _rec in off_rec.get(key, [])]), ("expand", exp_rows.get(key, []))):
            ref = [r.get("verdict") for r in source]
            if not ref:
                continue
            score = {"correct": 1.0, "partial": 0.5}
            a, b = mean(score.get(v, 0.0) for v in ref), mean(score.get(v, 0.0) for v in comp_v)
            verdict_vs[label]["same" if abs(a - b) < 1e-9 else ("better" if b > a else "worse")] += 1
    changed = {label: [] for label in verdict_vs}
    for key in sorted(single_ids):
        comp_v = [r.get("verdict") for rows in comp.values() for r in rows if (r["set"], r["id"]) == key]
        for label, source in (("off", [o for o, _rec in off_rec.get(key, [])]), ("expand", exp_rows.get(key, []))):
            ref = [r.get("verdict") for r in source]
            if ref and sorted(ref) != sorted(comp_v):
                changed[label].append(f"{key[1]}({','.join(ref)} -> {','.join(comp_v)})")
    report["single"] = {**single, "verdict_vs": {k: dict(v) for k, v in verdict_vs.items()}, "changed": changed}
    lines += ["", "## 단일 질문 (compound 미적용 행)", "",
              f"- 행 {single['rows']}개 중 질문 전체 Hybrid 순위(rerank 전 50개)가 리라이트 끔(cmp_off)과 같은 행: "
              f"{single['hybrid_same']} / 다른 행: {len(single['hybrid_diff'])} {single['hybrid_diff'][:20]} / cmp_off 없음: {single['no_off']}",
              f"- 판정 평균 비교(문항 단위) vs cmp_off: {dict(verdict_vs['off'])}, "
              f"vs expand: {dict(verdict_vs['expand'])}",
              f"- 판정이 바뀐 문항 vs cmp_off: {changed['off']}", f"- 판정이 바뀐 문항 vs expand: {changed['expand']}"]

    # ---- time / tokens, compound-applied vs rest (same question ids in both configs)
    applied_keys = set()
    for rows in comp.values():
        for r in rows:
            rec = logs.get(r["request_id"]) or {}
            if rec.get("compound") and not rec["compound"].get("skipped"):
                applied_keys.add((r["set"], r["id"]))
    lines += ["", "## 시간·토큰 (compound 적용 문항 / 나머지)", "",
              "| 구성 | 대상 | 행 | 평균 s | P95 s | 입력 토큰/문항 | 출력 토큰/문항 |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    report["cost"] = {}
    for name in (args.expand, args.compound):
        for label, pick in (("적용", lambda k: k in applied_keys), ("나머지", lambda k: k not in applied_keys)):
            rows = [r for rr in data[name].values() for r in rr if pick((r["set"], r["id"]))]
            secs = [r["seconds"] for r in rows]
            tin = mean(r["usage"]["input_tokens"] for r in rows)
            tout = mean(r["usage"]["output_tokens"] for r in rows)
            report["cost"][f"{name}/{label}"] = {"rows": len(rows), "mean_s": mean(secs), "p95_s": percentile(secs, 0.95),
                                                 "input": tin, "output": tout}
            if rows:
                lines.append(f"| {name} | {label} | {len(rows)} | {mean(secs):.2f} | {percentile(secs, 0.95):.2f} | "
                             f"{tin:,.0f} | {tout:,.1f} |")
    comp_rows = [(r, logs.get(r["request_id"]) or {}) for rr in comp.values() for r in rr]
    timing = defaultdict(list)
    for r, rec in comp_rows:
        if rec.get("compound") and not rec["compound"].get("skipped"):
            for k in ("rewrite", "compound_embed", "compound_rerank", "compound", "generate", "answer_total"):
                if k in rec.get("timings_ms", {}):
                    timing[k].append(rec["timings_ms"][k] / 1000)
    lines += ["", "compound 적용 행의 단계별 시간(평균 / P95 s): " + ", ".join(
        f"{k} {mean(v):.2f} / {percentile(v, 0.95):.2f}" for k, v in timing.items())]

    # ---- abstain rule
    rule = Counter()
    for r, rec in comp_rows:
        ar = (rec.get("compound") or {}).get("abstain_rule")
        if ar:
            rule["checked"] += 1
            rule["abstain"] += ar["abstain"]
            rule["whole_would_abstain"] += ar["whole_would_abstain"]
            rule["saved"] += ar["whole_would_abstain"] and not ar["abstain"]
            rule["some_part_low"] += ar["parts_above"] < len(ar["parts"])
    report["abstain_rule"] = dict(rule)
    lines += ["", f"점수 거절 규칙(compound 적용 행): {dict(rule)}"]

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "compare.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "compare.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
