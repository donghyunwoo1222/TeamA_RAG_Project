"""Run eval/expected/expected-100.jsonl once per system and grade it (baseline).

Each system runs in its own process (`--worker <system>`) that calls pipelines.<system>.answer() in-process:
    jb          DEFAULTS["rewrite"] = {"mode": "expand", "max_queries": 3}, inside the worker process only
    new_normal  default settings
    sa, dhs     only when asked for (--systems ... sa dhs)
Pipeline code is not changed.

Grading reuses pipelines/jb/artifacts/stage4_eval.py (gpt-6-luna, judge cache data/.eval/stage4/judge_cache.jsonl):
    - questions with items: item judge (j3i); all items answered -> correct, some -> partial, none -> wrong
    - answerable=false (unanswerable): abstained -> correct, otherwise wrong (stage4 rule)
    - undeterminable: abstained -> correct (the refusal states the value cannot be confirmed); otherwise the item
      judge decides (its reference answer is "확정할 수 없음 ...", so a definite value is wrong)
    - near_model: a distractor model's value ("<model> 행 <value> 아님" in answer_hint) in the answer -> wrong
    - other answerable questions that abstain -> wrong (stage4 rule)

Usage (from the project root):
    .venv/Scripts/python.exe eval/expected/run_expected.py                     # run jb + new_normal, grade, report
    .venv/Scripts/python.exe eval/expected/run_expected.py --systems jb new_normal sa dhs
    .venv/Scripts/python.exe eval/expected/run_expected.py --run-dir data/.eval/expected/<stamp> --report-only
    .venv/Scripts/python.exe eval/expected/run_expected.py --run-dir data/.eval/expected/<stamp>   # resume

Files:
    data/.eval/expected/<stamp>/config.json         systems, overrides, commit
    data/.eval/expected/<stamp>/<system>.jsonl      one line per question (answer, evidence, usage, seconds, verdict)
    data/.eval/expected/<stamp>/<system>.log        worker stdout/stderr
    eval/expected/baseline.md                       summary (question ids only)
"""

import argparse
import json
import re
import subprocess
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipelines.jb.artifacts import stage4_eval as s4  # noqa: E402

QUESTIONS = "eval/expected/expected-100.jsonl"
OUT_ROOT = ROOT / "data" / ".eval" / "expected"
REPORT = ROOT / "eval" / "expected" / "baseline.md"
DEFAULT_SYSTEMS = ["jb", "new_normal"]
KNOWN_SYSTEMS = ["jb", "new_normal", "sa", "dhs"]
OVERRIDES = {"jb": {"rewrite": {"mode": "expand", "max_queries": 3}}}
SCORE = s4.SCORE


# ---------------------------------------------------------------- questions

def load():
    """stage4 question dicts (items, hint with items appended) plus structure / distractor values."""
    raw = {r["id"]: r for r in s4.read_jsonl(ROOT / QUESTIONS)}
    questions = s4.load_questions([QUESTIONS], None)
    for q in questions:
        r = raw[q["id"]]
        q["structure"] = r.get("structure")
        q["distractor_models"] = r.get("distractor_models") or []
        q["distractor_values"] = distractor_values(r) if q["distractor_models"] else []
    return questions


def distractor_values(row):
    """Values the hint marks as the distractor rows' ("… 행 1200×1800 아님")."""
    return [v.strip() for v in re.findall(r"행\s+([^,|]+?)\s*아님", row.get("answer_hint") or "")]


def norm(text):
    text = (text or "").replace("×", "x").replace("X", "x").replace("＊", "x").replace("*", "x")
    return re.sub(r"\s+", "", text).lower()


def value_in(value, answer):
    """Distractor value in the answer; numbers must not be part of a longer number."""
    v, a = norm(value), norm(answer)
    if not v:
        return False
    return re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d])", a) is not None


# ---------------------------------------------------------------- worker

def worker(system, out_path):
    """Answer every question with pipelines.<system>.answer(); resumes from rows already in out_path.part."""
    import importlib

    out_path = Path(out_path)
    part = out_path.with_name(out_path.name + ".part")
    done = {r["id"] for r in s4.read_jsonl(part)} if part.is_file() else set()
    questions = [q for q in load() if q["id"] not in done]
    module = importlib.import_module(f"pipelines.{system}")
    override = OVERRIDES.get(system, {})
    if system == "jb":
        context = s4.overridden_defaults(module, override)
    else:
        from contextlib import nullcontext
        context = nullcontext(None)
    print(f"run_expected[{system}]: {len(questions)} questions to answer ({len(done)} already done), "
          f"override {override}", flush=True)
    with context, part.open("a", encoding="utf-8") as stream:
        if system == "jb":
            print(f"run_expected[jb]: DEFAULTS['rewrite'] = {module.DEFAULTS['rewrite']}", flush=True)
        for i, q in enumerate(questions, 1):
            started = time.perf_counter()
            row = {"id": q["id"], "system": system, "structure": q["structure"]}
            try:
                if system == "jb":
                    response = module.answer(q["question"], request_id=f"expected-{q['id']}")
                else:
                    response = module.answer(q["question"])
                row.update(answer=response.get("answer") or "", abstained=bool(response.get("abstained")),
                           evidence=response.get("evidence") or [],
                           retrieved_chunk_ids=response.get("retrieved_chunk_ids") or [],
                           usage=response.get("usage") or {})
            except Exception as error:  # noqa: BLE001  record and move on
                row.update(answer="", abstained=False, evidence=[], retrieved_chunk_ids=[], usage={},
                           error=f"{type(error).__name__}: {str(error)[:300]}")
                traceback.print_exc()
            row["seconds"] = round(time.perf_counter() - started, 3)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            print(f"  [{system}] {i}/{len(questions)} {q['id']} {row['seconds']:.1f}s"
                  f"{' abstained' if row['abstained'] else ''}{' ERROR' if row.get('error') else ''}", flush=True)
    order = {q["id"]: n for n, q in enumerate(load())}
    rows = sorted(s4.read_jsonl(part), key=lambda r: order.get(r["id"], 1e9))
    s4.write_jsonl(out_path, rows)
    part.unlink(missing_ok=True)
    return 0


def launch(systems, run_dir):
    """One worker process per system (in parallel); waits for all."""
    procs = []
    for system in systems:
        out = run_dir / f"{system}.jsonl"
        if out.is_file():
            print(f"run_expected: {out.name} exists, skipping the run")
            continue
        log = (run_dir / f"{system}.log").open("a", encoding="utf-8")
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", system, "--out", str(out)]
        procs.append((system, subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT), log))
        print(f"run_expected: started {system} (log {run_dir / (system + '.log')})", flush=True)
    failed = []
    for system, proc, log in procs:
        code = proc.wait()
        log.close()
        print(f"run_expected: {system} finished with exit code {code}", flush=True)
        if code != 0:
            failed.append(system)
    return failed


# ---------------------------------------------------------------- grading

def grade(rows, by_id, judge):
    items = [(by_id[r["id"]], r["answer"], r["abstained"]) for r in rows]
    for row, verdict in zip(rows, s4.judge_many(judge, items)):
        q = by_id[row["id"]]
        final, source, note = verdict["verdict"], verdict["source"], None
        if q["items"] and verdict.get("items") is not None:
            per = verdict["items"]
            answered = sum(v == "answered" for v in per)
            final = "correct" if answered == len(per) else "partial" if answered else "wrong"
            row["item_verdicts"] = per
            row["judge_overall"] = verdict["verdict"]
        if q["structure"] == "undeterminable" and row["abstained"]:
            final, source, note = "correct", "rule", "undeterminable question, abstained"
        if row.get("error"):
            final, source, note = "wrong", "error", "pipeline error"
        if q["structure"] == "near_model" and final in ("correct", "partial") and not row["abstained"]:
            hits = [v for v in q["distractor_values"] if value_in(v, row["answer"])]
            if hits:
                final, source, note = "wrong", "rule", f"distractor value in answer: {hits}"
        row.update(verdict=final, verdict_source=source, verdict_reason=note or verdict["reason"])
    return rows


# ---------------------------------------------------------------- report

def metrics(rows, by_id):
    scored = [r for r in rows if r.get("verdict") in SCORE]
    gold = [r for r in rows if by_id[r["id"]]["answerable"] and by_id[r["id"]]["gold"]]
    n = len(rows)
    tin = sum(int((r.get("usage") or {}).get("input_tokens", 0) or 0) for r in rows)
    tout = sum(int((r.get("usage") or {}).get("output_tokens", 0) or 0) for r in rows)
    return {"n": n, "scored": len(scored),
            "acc": sum(SCORE[r["verdict"]] for r in scored) / len(scored) if scored else None,
            "ev": sum(s4.evidence_hit(r, by_id[r["id"]]) for r in gold) / len(gold) if gold else None,
            "ev_n": len(gold), "verdicts": Counter(r.get("verdict") for r in rows),
            "abstained": sum(bool(r["abstained"]) for r in rows), "errors": sum(bool(r.get("error")) for r in rows),
            "tin": tin / n if n else 0, "tout": tout / n if n else 0,
            "p50": s4.percentile([r["seconds"] for r in rows], 0.5),
            "p95": s4.percentile([r["seconds"] for r in rows], 0.95)}


def report(run_dir, results, by_id, judge_stats):
    f = s4.fmt
    systems = list(results)
    structures = sorted({q["structure"] for q in by_id.values()},
                        key=lambda s: (-sum(q["structure"] == s for q in by_id.values()), s))
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    lines = ["# expected-100 baseline", "",
             f"- 실행: `{run_dir.relative_to(ROOT).as_posix()}` ({config.get('created_at')}, commit "
             f"{config.get('commit')}{', jb 작업 트리 수정 있음' if config.get('dirty_jb') else ''})",
             f"- 질문: `{QUESTIONS}` {len(by_id)}문항, 시스템별 1회 실행 (각 시스템 별도 프로세스)",
             "- 설정: " + "; ".join(f"{s} " + (json.dumps(OVERRIDES[s], ensure_ascii=False) if s in OVERRIDES
                                               else "기본") for s in systems),
             "- 채점: stage4_eval 자동 채점(gpt-6-luna, 판정 캐시). items 있는 문항은 항목 판정(j3i)으로 모두 맞음=정답, "
             "일부=부분(0.5), 없음=오답. 거절 문항은 거절=정답, 확정 불가 문항은 '확정할 수 없음' 취지(거절 포함)=정답, "
             "near_model은 답에 distractor 모델 값(답 힌트의 '… 행 X 아님')이 있으면 오답.",
             "- Evidence@5: 답이 있는 문항(gold 있음) 중 evidence 앞 5개에 gold 쪽이 하나라도 있는 비율.", "",
             "## 시스템별 요약", "",
             "| 시스템 | 문항 | Answer Accuracy | Evidence@5 | 정답 / 부분 / 오답 | 거절 | 오류 | 입력 토큰/문항 | 출력 토큰/문항 | P50 s | P95 s |",
             "| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    overall = {s: metrics(rows, by_id) for s, rows in results.items()}
    for s, m in overall.items():
        v = m["verdicts"]
        lines.append(f"| {s} | {m['n']} | {f(m['acc'])} | {f(m['ev'])} ({m['ev_n']}문항) | "
                     f"{v.get('correct', 0)} / {v.get('partial', 0)} / {v.get('wrong', 0)}"
                     f"{f' / 판정 없음 {v.get(None)}' if v.get(None) else ''} | {m['abstained']} | {m['errors']} | "
                     f"{f(m['tin'], ',.0f')} | {f(m['tout'], ',.0f')} | {f(m['p50'], '.1f')} | {f(m['p95'], '.1f')} |")
    lines += ["", "## 구조별 정답률", "", "값은 Answer Accuracy (부분=0.5), 괄호는 Evidence@5.", "",
              "| 구조 | 문항 | " + " | ".join(systems) + " |", "| --- | ---: | " + " | ".join("---:" for _ in systems) + " |"]
    per_structure = {s: {} for s in systems}
    for st in structures:
        cells = []
        for s in systems:
            m = metrics([r for r in results[s] if by_id[r["id"]]["structure"] == st], by_id)
            per_structure[s][st] = m
            cells.append(f"{f(m['acc'])} ({f(m['ev'], '.2f')})")
        n = sum(q["structure"] == st for q in by_id.values())
        lines.append(f"| {st} | {n} | " + " | ".join(cells) + " |")
    lines += ["", "## 시스템별 정답률이 가장 낮은 구조 3개", "",
              "대표 문항은 그 구조에서 오답(없으면 부분)인 문항 id입니다 (최대 3개).", ""]
    for s in systems:
        ranked = sorted(((st, m) for st, m in per_structure[s].items() if m["acc"] is not None),
                        key=lambda x: (x[1]["acc"], -x[1]["n"]))[:3]
        lines += [f"### {s}", "", "| 순위 | 구조 | 정답률 | 정답/부분/오답 | 대표 문항 |", "| ---: | --- | ---: | --- | --- |"]
        for rank, (st, m) in enumerate(ranked, 1):
            rows = [r for r in results[s] if by_id[r["id"]]["structure"] == st]
            bad = [r["id"] for r in rows if r.get("verdict") == "wrong"] or \
                  [r["id"] for r in rows if r.get("verdict") == "partial"]
            v = m["verdicts"]
            lines.append(f"| {rank} | {st} | {f(m['acc'])} | {v.get('correct', 0)}/{v.get('partial', 0)}/"
                         f"{v.get('wrong', 0)} | {', '.join(bad[:3]) or '-'} |")
        lines.append("")
    lines += ["## 문항별 판정", "", "| id | 구조 | " + " | ".join(systems) + " |",
              "| --- | --- | " + " | ".join("---" for _ in systems) + " |"]
    marks = {"correct": "O", "partial": "△", "wrong": "X", None: "-"}
    rows_by = {s: {r["id"]: r for r in rows} for s, rows in results.items()}
    for qid, q in by_id.items():
        cells = []
        for s in systems:
            r = rows_by[s].get(qid)
            if r is None:
                cells.append("-")
                continue
            extra = " 거절" if r["abstained"] else ""
            if r.get("item_verdicts"):
                extra += " " + "".join({"answered": "o", "wrong": "x", "missing": "_"}[v] for v in r["item_verdicts"])
            if str(r.get("verdict_reason") or "").startswith("distractor value"):
                extra += " distractor"
            if q["answerable"] and q["gold"]:
                extra += " ev" + ("O" if s4.evidence_hit(r, q) else "x")
            cells.append(marks.get(r.get("verdict"), "?") + extra)
        lines.append(f"| {qid} | {q['structure']} | " + " | ".join(cells) + " |")
    lines += ["", "표기: O 정답, △ 부분, X 오답; 항목 판정 o 맞음 / x 틀림 / _ 없음; evO·evx Evidence@5 적중 여부.", "",
              f"채점 통계: LLM 호출 {judge_stats.get('llm_calls', 0)}회(새 판정 {judge_stats.get('llm', 0)}), "
              f"캐시 {judge_stats.get('cache', 0)}, 규칙 {judge_stats.get('rule', 0)}, 실패 {judge_stats.get('error', 0)}; "
              f"채점 토큰 입력 {judge_stats.get('input_tokens', 0):,} / 출력 {judge_stats.get('output_tokens', 0):,}."]
    near = [q for q in by_id.values() if q["structure"] == "near_model"]
    no_value = [q["id"] for q in near if not q["distractor_values"]]
    if no_value:
        lines.append(f"near_model 중 답 힌트에 distractor 값이 따로 없는 문항(distractor 규칙 미적용, 값이 공통): "
                     f"{', '.join(no_value)}.")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(description="expected-100 baseline (run once per system and grade)")
    parser.add_argument("--systems", nargs="+", default=DEFAULT_SYSTEMS, choices=KNOWN_SYSTEMS)
    parser.add_argument("--run-dir", help="existing run folder to resume / regrade (default: new timestamped folder)")
    parser.add_argument("--report-only", action="store_true", help="no new runs; grade and write baseline.md")
    parser.add_argument("--worker", choices=KNOWN_SYSTEMS, help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.worker:
        return worker(args.worker, args.out)

    run_dir = Path(args.run_dir).resolve() if args.run_dir else OUT_ROOT / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    config_path = run_dir / "config.json"
    if not config_path.is_file():
        config_path.write_text(json.dumps({
            "questions": QUESTIONS, "systems": args.systems, "overrides": OVERRIDES, **s4.git_state(),
            "created_at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1),
            encoding="utf-8")
    if not args.report_only:
        failed = launch(args.systems, run_dir)
        if failed:
            print(f"run_expected: workers failed: {failed} (see the .log files; rerun with --run-dir to resume)",
                  file=sys.stderr)
    questions = load()
    by_id = {q["id"]: q for q in questions}
    judge = s4.Judge(item_mode=True)
    results = {}
    for system in args.systems:
        path = run_dir / f"{system}.jsonl"
        if not path.is_file():
            print(f"run_expected: no {path.name}; left out of the report", file=sys.stderr)
            continue
        rows = grade(s4.read_jsonl(path), by_id, judge)
        s4.write_jsonl(path, rows)
        results[system] = rows
    if not results:
        return 1
    text = report(run_dir, results, by_id, dict(judge.stats))
    print(text)
    print(f"\nrun_expected: wrote {REPORT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
