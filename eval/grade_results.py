"""Grade a results file against a question file (any pipeline) with the stage-4 gpt-6-luna judge.

Results: the stdout of `main.py --pipeline <name> --eval <questions>` (one JSON per line with id, answer,
evidence, abstained, usage, latency_seconds), or an invoke log (data/.logs/<pipeline>/invoke-*.jsonl, rows
with request_id and response). Questions: JSONL with id, question, answer_hint, answerable, gold and
optional items[].hint (expected-100 format).

    .venv/Scripts/python.exe eval/grade_results.py --questions eval/expected/round2-pre-20261125.jsonl \
        --results eval/expected/dhs-round2-results.jsonl [--out eval/expected/dhs-round2-graded.md]

Metrics: Answer (correct 1 / partial 0.5 / wrong 0; no-answer questions by `abstained`), Evidence@5 (answerable
questions with gold: a gold page among the first 5 evidence items), estimated score 100 x (0.7 A + 0.3 E),
abstention accuracy, false answers, P95 latency, tokens. Judge verdicts are cached in
data/.eval/stage4/judge_cache.jsonl, so re-grading the same answers costs nothing.

With --log data/.logs/jb/retrieval.jsonl [--since 2026-11-27T10] a "## 라우터·보조 단계" section is added (no extra
judge call; log lines are matched by question text, the last line per question wins): per-route precision /
recall and a predicted x gold route confusion table (gold = the question's "route" field, else from the gold
document ids QSG- -> qsg, BRO- -> brochure, MAN- only -> none; no-answer / no-gold questions are left out;
predicted = router.routes, else route.routes), the router's evidence hit (added parents whose page span holds a
gold page; parent pages from jb.current_index()), cited / added, the correct rate of routed vs not-routed
questions, and the same per assist stage (router / ask_slots / followup). The per-question table gets route /
router added / cited columns.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipelines" / "jb" / "artifacts"))

import stage4_eval as ev  # noqa: E402

LABEL = {"correct": "정답", "partial": "부분", "wrong": "오답", None: "미채점"}


def read_rows(path):
    """JSON lines only (skips stray non-JSON output lines)."""
    rows = []
    with open(path, encoding="utf-8-sig") as stream:
        for line in stream:
            line = line.strip()
            if line.startswith("{"):
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def load_questions(path):
    out = {}
    for row in read_rows(path):
        hint = row.get("answer_hint") or ""
        items = [f"{i.get('ask', '')} → {i['hint']}" for i in row.get("items") or [] if i.get("hint")]
        if len(items) > 1:
            hint += " | 항목: " + " / ".join(items)
        out[row["id"]] = {"id": row["id"], "question": row["question"], "answer_hint": hint,
                          "answerable": row.get("answerable"), "gold": ev.parse_gold(row.get("gold"))}
        if row.get("route") is not None:
            out[row["id"]]["route"] = row["route"]
    return out


def load_results(path):
    """{id: {answer, evidence, abstained, usage, seconds}}; the last row wins for a repeated id."""
    out = {}
    for row in read_rows(path):
        if "response" in row:  # invoke log
            resp = row["response"] or {}
            rid, seconds = row.get("request_id"), row.get("seconds")
        else:
            resp, rid, seconds = row, row.get("id"), row.get("latency_seconds")
        out[rid] = {"answer": resp.get("answer") or "", "evidence": resp.get("evidence") or [],
                    "abstained": bool(resp.get("abstained")), "usage": resp.get("usage") or {},
                    "seconds": seconds or 0.0}
    return out


# ---- router / assist stages (--log): computed from the jb retrieval log, no judge call ----

ROUTES = ("qsg", "brochure")
ROUTE_CELLS = ROUTES + ("none",)
DOC_ROUTE = {"QSG": "qsg", "BRO": "brochure", "MAN": "none"}
ASSIST_STAGES = ("router", "ask_slots", "followup")


def norm_question(text):
    return " ".join(str(text or "").split())


def load_log(path, since=""):
    """{normalized question: record} from a jb retrieval log; lines with ts < since are skipped and the last line
    of a repeated question wins."""
    out = {}
    for rec in read_rows(path):
        if since and str(rec.get("ts") or "") < since:
            continue
        if rec.get("question"):
            out[norm_question(rec["question"])] = rec
    return out


def gold_routes(q):
    """Gold route labels (subset of qsg / brochure / none) or None when the question is not route-graded:
    no-answer questions and questions without gold (and no explicit "route" field)."""
    if q.get("answerable") is False:
        return None
    if q.get("route") is not None:
        raw = [q["route"]] if isinstance(q["route"], str) else list(q["route"])
        labels = {str(r).strip().lower() for r in raw if str(r).strip()} & set(ROUTE_CELLS)
        labels = labels - {"none"} or {"none"}
        return labels
    if not q.get("gold"):
        return None
    labels = {DOC_ROUTE.get(doc.split("-")[0].upper()) for doc, _page in q["gold"]} - {None}
    return labels - {"none"} or {"none"}


def predicted_routes(rec):
    """router.routes, else route.routes, else []; as labels ({"none"} when empty)."""
    routes = (rec.get("router") or {}).get("routes")
    if routes is None:
        routes = (rec.get("route") or {}).get("routes")
    labels = {r for r in routes or [] if r in ROUTES}
    return labels or {"none"}


def assist_stage(rec, name):
    """{"added": [...], "cited": [...]} of one assist stage, or None when it did not run. For the router the
    record["router"]["added"] fallback is used when the log has no record["assist"] (older lines)."""
    entry = (rec.get("assist") or {}).get(name)
    if entry is None and name == "router" and "assist" not in rec and (rec.get("router") or {}).get("added"):
        entry = {"added": rec["router"]["added"], "cited": []}
    if entry is None:
        return None
    return {"added": list(entry.get("added") or []), "cited": list(entry.get("cited") or [])}


def parent_hit(pid, gold, parent_pages):
    """True when the parent's document matches a gold item whose page lies in the parent's page span."""
    info = parent_pages.get(pid)
    if not info:
        return False
    doc, start, end = info
    return any(d == doc and start <= p <= end for d, p in gold)


def index_parent_pages():
    """{parent chunk id: (document_id, pdf_page_start, pdf_page_end)} from jb.current_index(), or None."""
    try:
        import pipelines.jb as jb

        parents = jb.current_index().parents
        out = {}
        for pid, p in parents.items():
            start = p.get("pdf_page_start")
            if start is None:
                continue
            out[pid] = (p.get("document_id"), int(start), int(p.get("pdf_page_end") or start))
        return out
    except Exception as error:  # noqa: BLE001  only the evidence-hit metric depends on it
        print(f"index unavailable ({error}); router evidence hit not computed", file=sys.stderr)
        return None


def ratio(num, den):
    return {"num": num, "den": den, "value": num / den if den else None}


def router_metrics(rows, questions, log, parent_pages):
    """Router / assist metrics. rows: graded rows (id, verdict); questions: {id: q}; log: {normalized question:
    record}; parent_pages: index_parent_pages() result or None (evidence hit -> None). Also sets r["route"] on
    each row matched in the log ({"pred", "gold", "added", "cited"}) for the per-question table."""
    matched = []
    for r in rows:
        rec = log.get(norm_question(questions[r["id"]]["question"]))
        if rec is None:
            r["route"] = None
            continue
        q = questions[r["id"]]
        stages = {name: assist_stage(rec, name) for name in ASSIST_STAGES}
        router = stages["router"] or {"added": [], "cited": []}
        r["route"] = {"pred": predicted_routes(rec), "gold": gold_routes(q),
                      "added": router["added"], "cited": router["cited"]}
        matched.append((r, q, stages))

    graded = [(r["route"]["pred"], r["route"]["gold"]) for r, _q, _s in matched if r["route"]["gold"] is not None]
    per_route = {}
    for name in ROUTES:
        tp = sum(name in p and name in g for p, g in graded)
        per_route[name] = {"precision": ratio(tp, sum(name in p for p, _g in graded)),
                           "recall": ratio(tp, sum(name in g for _p, g in graded))}
    confusion = {(p, g): sum(p in pred and g in gold for pred, gold in graded)
                 for p in ROUTE_CELLS for g in ROUTE_CELLS}

    def stage_summary(name):
        ran = [(r, q, s[name]) for r, q, s in matched if s[name] is not None]
        added = sum(len(s["added"]) for _r, _q, s in ran)
        cited = sum(len(s["cited"]) for _r, _q, s in ran)
        hit = None
        if parent_pages is not None:
            judged = [(pid, q["gold"]) for _r, q, s in ran if q.get("answerable") and q.get("gold") for pid in s["added"]]
            hit = ratio(sum(parent_hit(pid, gold, parent_pages) for pid, gold in judged), len(judged))
        return {"ran": len(ran), "with_added": sum(bool(s["added"]) for _r, _q, s in ran),
                "evidence_hit": hit, "cited": ratio(cited, added),
                "correct": ratio(sum(r.get("verdict") == "correct" for r, _q, _s in ran), len(ran))}

    branched = [r for r, _q, _s in matched if r["route"]["pred"] != {"none"}]
    straight = [r for r, _q, _s in matched if r["route"]["pred"] == {"none"}]
    return {
        "matched": len(matched), "unmatched": len(rows) - len(matched), "route_graded": len(graded),
        "per_route": per_route, "confusion": confusion,
        "stages": {name: stage_summary(name) for name in ASSIST_STAGES},
        "branched": ratio(sum(r.get("verdict") == "correct" for r in branched), len(branched)),
        "straight": ratio(sum(r.get("verdict") == "correct" for r in straight), len(straight)),
        "index": parent_pages is not None,
    }


def fmt_ratio(item, unavailable="계산 불가"):
    if item is None:
        return unavailable
    if not item["den"]:
        return "- (0/0)"
    return f"{item['value'] * 100:.1f}% ({item['num']}/{item['den']})"


def router_section(m, log_name, since):
    """Markdown lines of the "## 라우터·보조 단계" section from router_metrics()."""
    lines = ["## 라우터·보조 단계", "",
             f"로그 {log_name}" + (f" · since {since}" if since else "") + f" · 로그와 연결 {m['matched']}문항"
             + (f" · 로그 없음 {m['unmatched']}문항" if m["unmatched"] else "")
             + f" · 경로 채점 {m['route_graded']}문항 (답 없음·정답 근거 없음 제외)", "",
             "| 경로 | 정밀도 | 재현율 |", "| --- | --- | --- |"]
    for name in ROUTES:
        pr = m["per_route"][name]
        lines.append(f"| {name} | {fmt_ratio(pr['precision'])} | {fmt_ratio(pr['recall'])} |")
    lines += ["", "혼동표 (행 = 예측, 열 = 정답; 여러 경로인 질문은 해당 칸마다 1)", "",
              "| 예측 \\ 정답 | " + " | ".join(ROUTE_CELLS) + " |", "| --- |" + " --- |" * len(ROUTE_CELLS)]
    for p in ROUTE_CELLS:
        lines.append(f"| {p} | " + " | ".join(str(m["confusion"][(p, g)]) for g in ROUTE_CELLS) + " |")
    router = m["stages"]["router"]
    lines += ["", "| 지표 | 값 |", "| --- | --- |",
              f"| 라우터 근거 적중 (추가 부모 중 정답 쪽 포함) | {fmt_ratio(router['evidence_hit'])} |",
              f"| 라우터 답 반영 (cited / added) | {fmt_ratio(router['cited'])} |",
              f"| 정답률: 분기한 질문 | {fmt_ratio(m['branched'])} |",
              f"| 정답률: 분기하지 않은 질문 | {fmt_ratio(m['straight'])} |", "",
              "| 단계 | 동작 | 추가 있음 | 근거 적중 | 답 반영 (cited / added) | 해당 질문 정답률 |",
              "| --- | --- | --- | --- | --- | --- |"]
    for name in ASSIST_STAGES:
        s = m["stages"][name]
        lines.append(f"| {name} | {s['ran']} | {s['with_added']} | {fmt_ratio(s['evidence_hit'])} | "
                     f"{fmt_ratio(s['cited'])} | {fmt_ratio(s['correct'])} |")
    lines += ["", "정답률은 정답만 셉니다 (부분은 정답 아님). 근거 적중: 추가 부모의 문서가 같고 정답 쪽이 부모의 "
              "쪽 범위(pdf_page_start~end) 안에 있으면 적중, 분모는 답 있는 정답 근거 질문의 추가 부모 수."]
    return lines


def route_cells(route):
    """(경로 예측/정답, 라우터 추가, 답 반영) cells of the per-question table."""
    if route is None:
        return "로그 없음", "-", "-"
    gold = "+".join(sorted(route["gold"])) if route["gold"] is not None else "제외"
    return (f"{'+'.join(sorted(route['pred']))} / {gold}", str(len(route["added"])) if route["added"] else "-",
            str(len(route["cited"])) if route["added"] else "-")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--out", type=Path, help="markdown report (default: print only)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--log", type=Path,
                        help="jb retrieval log (data/.logs/jb/retrieval.jsonl): adds the router / assist section")
    parser.add_argument("--since", default="",
                        help="with --log: ISO time prefix, log lines with ts >= this (last line per question wins)")
    args = parser.parse_args()

    questions, results = load_questions(args.questions), load_results(args.results)
    missing = [qid for qid in questions if qid not in results]
    rows = [{"id": qid, **results[qid]} for qid in questions if qid in results]
    if not rows:
        sys.exit("no result rows match the question ids")

    judge = ev.Judge()
    verdicts = ev.judge_many(judge, [(questions[r["id"]], r["answer"], r["abstained"]) for r in rows], args.workers)
    for r, v in zip(rows, verdicts):
        q = questions[r["id"]]
        r.update(verdict=v["verdict"], reason=v.get("reason", ""),
                 hit=ev.evidence_hit(r, q) if q["answerable"] and q["gold"] else None)

    scored = [r for r in rows if r["verdict"] in ev.SCORE]
    answer = sum(ev.SCORE[r["verdict"]] for r in scored) / len(scored) if scored else 0.0
    with_gold = [r for r in rows if r["hit"] is not None]
    evidence = sum(r["hit"] for r in with_gold) / len(with_gold) if with_gold else 0.0
    abst_ok = sum(bool(questions[r["id"]]["answerable"]) != r["abstained"] for r in rows)
    false_ans = sum(questions[r["id"]]["answerable"] is False and not r["abstained"] for r in rows)
    no_answer = sum(questions[r["id"]]["answerable"] is False for r in rows)
    tokens = [int(r["usage"].get("total_tokens", 0)) for r in rows]
    seconds = [float(r["seconds"]) for r in rows]
    counts = Counter(r["verdict"] for r in rows)

    lines = [f"# 채점 결과: {args.results.name}", "",
             f"질문 {args.questions.name} · 채점 {len(rows)}문항" + (f" · 결과 없음 {len(missing)}문항" if missing else ""), "",
             "| 지표 | 값 |", "| --- | --- |",
             f"| Answer | {answer * 100:.1f}% (정답 {counts['correct']} / 부분 {counts['partial']} / 오답 {counts['wrong']}"
             + (f" / 미채점 {counts[None]}" if counts[None] else "") + ") |",
             f"| Evidence@5 | {evidence * 100:.1f}% ({sum(r['hit'] for r in with_gold)}/{len(with_gold)}) |",
             f"| 추정 점수 (0.7A + 0.3E) | {100 * (0.7 * answer + 0.3 * evidence):.1f} |",
             f"| 거절 판단 정확도 | {abst_ok / len(rows) * 100:.1f}% ({abst_ok}/{len(rows)}) |",
             f"| 오답변 (답 없는 문항에 답함) | {false_ans}/{no_answer} |",
             f"| P95 / P50 | {ev.percentile(seconds, 0.95):.2f}s / {ev.percentile(seconds, 0.5):.2f}s |",
             f"| 토큰 합계 / 질문당 / 최대 | {sum(tokens):,} / {sum(tokens) / len(rows):,.0f} / {max(tokens):,} |",
             f"| 판정기 호출 | {dict(judge.stats)} |", ""]
    route_m = None
    if args.log:  # judge verdicts above are reused; no extra judge call
        route_m = router_metrics(rows, questions, load_log(args.log, args.since), index_parent_pages())
    bad = [r for r in rows if r["verdict"] != "correct" or r["hit"] is False]
    if route_m is None:
        lines += ["## 오답·부분·근거 누락", "", "| id | 판정 | 근거 | 거절 | 사유 |", "| --- | --- | --- | --- | --- |"]
    else:
        lines += ["## 오답·부분·근거 누락", "", "| id | 판정 | 근거 | 거절 | 경로 (예측 / 정답) | 라우터 추가 | 답 반영 | 사유 |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in bad:
        q = questions[r["id"]]
        gold = ", ".join(f"{d.split('-')[1][0]}{p}" for d, p in q["gold"]) or "-"
        got = ", ".join(f"{e['document_id'].split('-')[1][0]}{e['pdf_page']}" for e in r["evidence"][:5]) or "-"
        ev_txt = "-" if r["hit"] is None else ("맞음" if r["hit"] else f"틀림 ({got} / 정답 {gold})")
        reason = (r["reason"] or "").replace("|", "/").replace("\n", " ")
        extra = "" if route_m is None else "".join(f" {c} |" for c in route_cells(r["route"]))
        lines.append(f"| {r['id']} | {LABEL[r['verdict']]} | {ev_txt} | {'예' if r['abstained'] else ''} |{extra}"
                     f" {reason} |")
    if missing:
        lines += ["", "결과 없음: " + ", ".join(missing)]
    if route_m is not None:
        lines += [""] + router_section(route_m, args.log.name, args.since)
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        args.out.with_suffix(".jsonl").write_text(
            "".join(json.dumps({k: r[k] for k in ("id", "verdict", "reason", "hit", "abstained", "seconds")},
                               ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"saved {args.out} (+ .jsonl)", file=sys.stderr)


if __name__ == "__main__":
    main()
