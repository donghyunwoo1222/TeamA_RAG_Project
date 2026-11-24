"""jb stage 4 - Step 3: retrieval vs cited_first evidence order, from stage4_eval.py runs.

Usage (from the project root, after both configs ran and were graded):
    .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cited_evidence.py --a s3_retrieval --b s3_cited

Reads data/.eval/stage4/<config>/run*.jsonl and writes data/.eval/stage4/cited_analysis.md / .json:
metrics per set (Answer Acc, Evidence@5, output tokens of LLM calls), citation-line status counts and
failure cases (ids, status, raw line only - no question / answer text), questions whose verdict or
Evidence@5 hit changed, and the watched questions (D1-07, D1-30).
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stage4_eval as ev  # noqa: E402

WATCH = ("D1-07", "D1-30")


def llm_rows(rows):
    """Rows where the answer LLM was called and returned (tokens reported)."""
    return [r for r in rows if (r.get("generation") or {}).get("ok")]


def cite_info(row):
    return (row.get("generation") or {}).get("cited")


def config_stats(config, qs):
    runs = ev.load_runs(config)
    out = {"runs": {}, "cite": Counter(), "failures": [], "rows": runs}
    for n, rows in runs.items():
        called = llm_rows(rows)
        answered = [r for r in called if not r["abstained"]]
        stat = {}
        for name in ("dev", "jb_eval", "day1", "all"):
            subset = rows if name == "all" else [r for r in rows if r["set"] == name]
            m = ev.set_metrics(subset, qs)
            sub_called = [r for r in called if name == "all" or r["set"] == name]
            stat[name] = {"answer_accuracy": m["answer_accuracy"], "evidence_at5": m["evidence_at5"],
                          "score": m["score"], "n": m["n"],
                          "out_tokens_llm": (sum(r["generation"]["output_tokens"] for r in sub_called)
                                             / len(sub_called) if sub_called else None),
                          "in_tokens_llm": (sum(r["generation"]["input_tokens"] for r in sub_called)
                                            / len(sub_called) if sub_called else None)}
        cite_answered = Counter((cite_info(r) or {}).get("status", "n/a") for r in answered)
        stat["cite_answered"] = dict(cite_answered)
        stat["answered"] = len(answered)
        stat["called"] = len(called)
        out["runs"][n] = stat
        out["cite"].update(cite_answered)
        for r in answered:
            c = cite_info(r)
            if c is not None and c.get("status") != "ok":
                out["failures"].append({"id": r["id"], "run": n, "status": c.get("status"), "line": c.get("line"),
                                        "dropped": c.get("dropped")})
            elif c is not None and c.get("dropped"):
                out["failures"].append({"id": r["id"], "run": n, "status": "ok_with_dropped", "line": c.get("line"),
                                        "dropped": c.get("dropped")})
    return out


def paired(rows_a, rows_b):
    """(row b, row a of the same id) for every row of b."""
    by_id = {r["id"]: r for r in rows_a}
    return [(r, by_id.get(r["id"], {})) for r in rows_b]


def hits(rows_by_run, qid, q):
    if not (q["answerable"] and q["gold"]):
        return "-"
    return "/".join("O" if ev.evidence_hit(r, q) else "x" for n in sorted(rows_by_run)
                    for r in rows_by_run[n] if r["id"] == qid)


def verdicts(rows_by_run, qid):
    return "/".join(str(r.get("verdict")) for n in sorted(rows_by_run) for r in rows_by_run[n] if r["id"] == qid)


def avg(stats, name, field):
    return ev.mean([s[name][field] for s in stats["runs"].values()])


def by_run(stats, name, field, spec):
    return " / ".join(ev.fmt(s[name][field], spec) for _, s in sorted(stats["runs"].items()))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", default="s3_retrieval")
    parser.add_argument("--b", default="s3_cited")
    parser.add_argument("--key", default=ev.DEFAULT_KEY)
    args = parser.parse_args(argv)
    qs = {q["id"]: q for q in ev.load_questions(ev.DEFAULT_SETS, args.key)}
    A, B = config_stats(args.a, qs), config_stats(args.b, qs)

    lines = [f"## 비교표 `{args.a}` → `{args.b}`", "",
             "값은 2회 평균(괄호는 실행별). 출력·입력 토큰은 답변 LLM을 부른 문항만의 평균입니다.", "",
             "| 질문셋 | 지표 | " + args.a + " | " + args.b + " | 차이 |", "| --- | --- | --- | --- | ---: |"]
    for name in ("dev", "jb_eval", "day1", "all"):
        for field, label, spec in (("answer_accuracy", "Answer Acc", ".3f"), ("evidence_at5", "Evidence@5", ".3f"),
                                   ("score", "대회 점수 추정", ".1f"), ("out_tokens_llm", "출력 토큰/LLM 호출", ".1f"),
                                   ("in_tokens_llm", "입력 토큰/LLM 호출", ",.0f")):
            va, vb = avg(A, name, field), avg(B, name, field)
            diff = None if va is None or vb is None else vb - va
            lines.append(f"| {name} | {label} | {ev.fmt(va, spec)} ({by_run(A, name, field, spec)}) | "
                         f"{ev.fmt(vb, spec)} ({by_run(B, name, field, spec)}) | "
                         f"{'-' if diff is None else format(diff, '+' + spec)} |")

    lines += ["", f"## 인용 줄 상태 (`{args.b}`, LLM이 답한 문항)", "",
              "| run | LLM 답변 | ok | missing | malformed | out_of_range | 실패율 | evidence가 retrieval 실행과 달라진 답변 |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for n, s in sorted(B["runs"].items()):
        c = s["cite_answered"]
        fail = s["answered"] - c.get("ok", 0)
        # applied (answer() reorders) == an LLM answer with status ok; count those whose top 5 really changed
        applied = sum(1 for r, ra in paired(A["rows"].get(n, []), B["rows"][n])
                      if not r["abstained"] and (cite_info(r) or {}).get("status") == "ok"
                      and r["evidence"] != ra.get("evidence"))
        lines.append(f"| run{n} | {s['answered']} | {c.get('ok', 0)} | {c.get('missing', 0)} | {c.get('malformed', 0)} | "
                     f"{c.get('out_of_range', 0)} | {fail / s['answered']:.1%} | {applied} |")
    lines += ["", "실패·범위 밖 번호 사례 (id, run, 상태, 줄 원문):", ""]
    lines += [f"- {f['id']} run{f['run']}: {f['status']}"
              + (f", 줄 `{f['line']}`" if f["line"] else "") + (f", 버린 번호 {f['dropped']}" if f["dropped"] else "")
              for f in B["failures"]] or ["- 없음"]

    ids = sorted(qs, key=lambda i: (["dev", "jb_eval", "day1"].index(qs[i]["set"]), i))
    ev_changed = [i for i in ids if hits(A["rows"], i, qs[i]) != hits(B["rows"], i, qs[i])]
    v_changed = [i for i in ids if sorted(verdicts(A["rows"], i).split("/")) != sorted(verdicts(B["rows"], i).split("/"))]
    lines += ["", "## 바뀐 문항", "", "| id | 질문셋 | Evidence@5 " + args.a + " | Evidence@5 " + args.b +
              " | 판정 " + args.a + " | 판정 " + args.b + " |", "| --- | --- | --- | --- | --- | --- |"]
    for i in sorted(set(ev_changed) | set(v_changed), key=ids.index):
        lines.append(f"| {i} | {qs[i]['set']} | {hits(A['rows'], i, qs[i])} | {hits(B['rows'], i, qs[i])} | "
                     f"{verdicts(A['rows'], i)} | {verdicts(B['rows'], i)} |")
    lines += ["", "Evidence@5 적중이 바뀐 문항: " + (", ".join(ev_changed) or "없음"),
              "판정이 바뀐 문항: " + (", ".join(v_changed) or "없음")]

    lines += ["", "## 확인 문항 (D1-07, D1-30)", "",
              "| id | run | gold | " + args.a + " evidence | " + args.b + " evidence | 인용 번호 → 부모 | 판정 a / b |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for qid in WATCH:
        q = qs[qid]
        gold = ", ".join(f"{d.split('-')[1][0]}{p}" for d, p in q["gold"])
        for n in sorted(B["rows"]):
            ra = next((r for r in A["rows"].get(n, []) if r["id"] == qid), {})
            rb = next((r for r in B["rows"][n] if r["id"] == qid), {})
            pages = lambda r: ", ".join(f"{e['document_id'].split('-')[1][0]}{e['pdf_page']}"  # noqa: E731
                                        for e in r.get("evidence") or []) or "(없음)"
            c = cite_info(rb) or {}
            cited = ", ".join(f"[{num}] {pid}" for num, pid in zip(c.get("numbers", []), c.get("parents", []))) \
                or c.get("status", "-")
            lines.append(f"| {qid} | {n} | {gold} | {pages(ra)} | {pages(rb)} | {cited} | "
                         f"{ra.get('verdict')} / {rb.get('verdict')} |")

    text = "\n".join(lines) + "\n"
    out = ev.OUT_DIR / "cited_analysis.md"
    out.write_text(text, encoding="utf-8")
    (ev.OUT_DIR / "cited_analysis.json").write_text(json.dumps(
        {"a": {k: v for k, v in A.items() if k != "rows"}, "b": {k: v for k, v in B.items() if k != "rows"},
         "evidence_changed": ev_changed, "verdict_changed": v_changed}, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
