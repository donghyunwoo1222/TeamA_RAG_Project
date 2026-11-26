"""Run dhs on question files under one named setting, then grade and trace each run.

    python eval/dhs_v2/run.py --name baseline --questions eval/dhs_v2/controls.jsonl
    python eval/dhs_v2/run.py --name dedup --set DH_EVIDENCE_DEDUP=on \
        --questions eval/dhs_v2/controls.jsonl eval/expected/round2-pre-20261125.jsonl --rounds 2

Writes eval/dhs_v2/runs/<name>/:
  <questions>-r<k>-results.jsonl   main.py --pipeline dhs --eval output
  <questions>-r<k>-graded.md/.jsonl  eval/grade_results.py (judge)
  <questions>-r<k>-trace.md/.jsonl   eval/dhs_v2/trace.py (gold evidence a/b/c, tokens)
  <questions>-rounds.md             with --rounds 2: answer, valid citation and verdict kept between rounds
  settings.txt                      the dhs settings line of each run

--set KEY=VALUE overrides pipelines/dhs/.env for this run only (shell values win over .env). DH_LLM_LOG is
forced to full so the trace can see the model input. The judge reads OPENAI_API_KEY from the environment or
the repo-root .env; when neither has it, the key from pipelines/dhs/.env is passed to the judge.
Each full run calls the LLM once per question (about 2.6k tokens each with the common .env), plus the judge.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "eval" / "dhs_v2" / "runs"


def read_jsonl(path):
    with open(path, encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip().startswith("{")]


def judge_env(env):
    if env.get("OPENAI_API_KEY"):
        return env
    from dotenv import dotenv_values

    if dotenv_values(ROOT / ".env").get("OPENAI_API_KEY"):
        return env
    key = dotenv_values(ROOT / "pipelines" / "dhs" / ".env").get("OPENAI_API_KEY")
    return {**env, "OPENAI_API_KEY": key} if key else env


def run_once(questions, out_dir, round_no, env):
    stem = f"{questions.stem}-r{round_no}"
    results = out_dir / f"{stem}-results.jsonl"
    with results.open("w", encoding="utf-8") as stdout:
        done = subprocess.run([sys.executable, "main.py", "--pipeline", "dhs", "--eval", str(questions)],
                              cwd=ROOT, env=env, stdout=stdout, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    stderr = done.stderr.strip().splitlines()
    settings = next((line for line in stderr if line.startswith("dhs settings")), "")
    if done.returncode != 0:
        sys.exit(f"main.py failed for {questions}:\n" + "\n".join(stderr[-10:]))
    print(f"[{stem}] {stderr[-1] if stderr else ''}")
    graded = out_dir / f"{stem}-graded.md"
    subprocess.run([sys.executable, "eval/grade_results.py", "--questions", str(questions), "--results", str(results),
                    "--out", str(graded)], cwd=ROOT, env=judge_env(env), check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "eval/dhs_v2/trace.py", "--questions", str(questions), "--results", str(results),
                    "--graded", str(graded.with_suffix(".jsonl")), "--out", str(out_dir / f"{stem}-trace.md")],
                   cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)
    return settings


def compare_rounds(questions, out_dir):
    def load(k):
        results = {r["id"]: r for r in read_jsonl(out_dir / f"{questions.stem}-r{k}-results.jsonl")}
        graded = {r["id"]: r for r in read_jsonl(out_dir / f"{questions.stem}-r{k}-graded.jsonl")}
        return results, graded

    (r1, g1), (r2, g2) = load(1), load(2)
    lines = [f"# 회차 비교: {questions.name}", "",
             "| id | 답 동일 | 근거(앞 5) 동일 | 판정 1→2 | 보류 1→2 |", "| --- | --- | --- | --- | --- |"]
    same_answer = same_evidence = same_verdict = 0
    for qid, first in r1.items():
        second = r2.get(qid)
        if second is None:
            continue
        answer = first["answer"].strip() == second["answer"].strip()
        evidence = first["evidence"][:5] == second["evidence"][:5]
        verdict = (g1.get(qid) or {}).get("verdict"), (g2.get(qid) or {}).get("verdict")
        same_answer += answer
        same_evidence += evidence
        same_verdict += verdict[0] == verdict[1]
        if not (answer and evidence and verdict[0] == verdict[1]):
            lines.append(f"| {qid} | {'예' if answer else '아니요'} | {'예' if evidence else '아니요'} | "
                         f"{verdict[0]}→{verdict[1]} | {first['abstained']}→{second['abstained']} |")
    total = len(r1)
    lines[2:2] = [f"문항 {total}: 답 동일 {same_answer}, 근거 동일 {same_evidence}, 판정 동일 {same_verdict}. "
                  "아래 표는 하나라도 달라진 문항만 보여 줍니다.", ""]
    (out_dir / f"{questions.stem}-rounds.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True, help="setting name, e.g. baseline, dedup, dedup_rerank")
    parser.add_argument("--questions", required=True, nargs="+", type=Path)
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--rounds", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()

    overrides = dict(item.split("=", 1) for item in args.set)
    env = {**os.environ, **overrides, "DH_LLM_LOG": "full", "PYTHONIOENCODING": "utf-8"}
    out_dir = RUNS / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    settings = []
    for questions in args.questions:
        questions = questions.resolve()
        for round_no in range(1, args.rounds + 1):
            settings.append(f"{questions.stem}-r{round_no}: {run_once(questions, out_dir, round_no, env)}")
        if args.rounds == 2:
            compare_rounds(questions, out_dir)
    (out_dir / "settings.txt").write_text(
        f"overrides: {overrides or '-'}\n" + "\n".join(settings) + "\n", encoding="utf-8")
    print(f"saved {out_dir}")


if __name__ == "__main__":
    main()
