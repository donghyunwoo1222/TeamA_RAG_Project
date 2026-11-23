"""Stage 3 - Step 7 clean-state reproduction check.

1. --eval (common 10 + extended 51) on the current index -> baseline
2. data/.indexes/jb -> data/.indexes/jb_step7_original (moved aside)
3. main.py --pipeline jb --build into an empty data/.indexes/jb (re-embeds D′ with Gemini)
4. --eval again, compare answer / evidence / abstained / retrieved_chunk_ids per question and the index_run_id
5. the rebuilt folder -> data/.indexes/jb_step7_clean, the original folder back to data/.indexes/jb

Run from the repo root: .venv/Scripts/python.exe pipelines/jb/artifacts/stage3_step7_repro.py
Writes pipelines/jb/artifacts/stage3_step7_repro.txt.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
INDEXES = ROOT / "data" / ".indexes"
LIVE, ASIDE, CLEAN = INDEXES / "jb", INDEXES / "jb_step7_original", INDEXES / "jb_step7_clean"
# Common 10 (jb copy; data/questions.jsonl is not in every checkout) + extended 51.
QUESTION_SETS = [ROOT / "pipelines" / "jb" / "artifacts" / name for name in ("jb_questions.jsonl", "jb_eval.jsonl")]
OUT = Path(__file__).with_name("stage3_step7_repro.txt")
lines = []


def say(text=""):
    print(text, flush=True)
    lines.append(text)


def run(*args):
    proc = subprocess.run([sys.executable, "main.py", "--pipeline", "jb", *args], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8")
    if proc.returncode:
        say(proc.stdout[-3000:])
        say(proc.stderr[-3000:])
        raise SystemExit(f"main.py {' '.join(args)} failed ({proc.returncode})")
    return proc


def run_id(folder):
    return json.loads((folder / "chunk_index.json").read_text(encoding="utf-8"))["index_run_id"]


def evaluate():
    results = {}
    for path in QUESTION_SETS:
        proc = run("--eval", str(path))
        rows = [json.loads(line) for line in proc.stdout.splitlines() if line.startswith("{")]
        latencies = sorted(row.pop("latency_seconds") for row in rows)
        results[path.name] = {"rows": {str(row["id"]): row for row in rows},
                              "p95_line": proc.stderr.strip().splitlines()[-1], "n": len(rows)}
    return results


def summary(result):
    rows = result["rows"].values()
    return (f"{result['n']} questions, abstained {sum(r['abstained'] for r in rows)}, "
            f"{result['p95_line']}")


def main():
    if ASIDE.exists() or CLEAN.exists():
        raise SystemExit(f"{ASIDE} or {CLEAN} already exists; clean up first")
    before_id = run_id(LIVE)
    say(f"before: index_run_id {before_id}")
    before = evaluate()
    for name, result in before.items():
        say(f"  {name}: {summary(result)}")

    LIVE.rename(ASIDE)
    say(f"moved {LIVE} -> {ASIDE}")
    try:
        build = run("--build")
        say("build output:")
        for line in build.stdout.splitlines():
            say("  " + line)
        after_id = run_id(LIVE)
        say(f"after: index_run_id {after_id} ({'same' if after_id == before_id else 'DIFFERENT'})")
        after = evaluate()
        for name, result in after.items():
            diffs = [qid for qid, row in result["rows"].items() if before[name]["rows"].get(qid) != row]
            say(f"  {name}: {summary(result)}; responses differing from before: {len(diffs)} {diffs}")
            for qid in diffs[:5]:
                b, a = before[name]["rows"][qid], result["rows"][qid]
                for key in a:
                    if a[key] != b.get(key):
                        say(f"    {qid}.{key}: before {json.dumps(b.get(key), ensure_ascii=False)[:200]}")
                        say(f"    {qid}.{key}: after  {json.dumps(a[key], ensure_ascii=False)[:200]}")
        files = sorted(p.name for p in LIVE.iterdir())
        say(f"rebuilt folder files: {files}")
    finally:
        if LIVE.exists():
            LIVE.rename(CLEAN)
            say(f"moved rebuilt {LIVE} -> {CLEAN}")
        ASIDE.rename(LIVE)
        say(f"restored {ASIDE} -> {LIVE}, index_run_id {run_id(LIVE)}")
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
