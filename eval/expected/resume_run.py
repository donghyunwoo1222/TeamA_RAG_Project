"""Resume an interrupted stage4_eval run from run<N>.jsonl.part (default DEFAULTS only; no override).

    .venv/Scripts/python.exe eval/expected/resume_run.py exp_base 2 eval/expected/expected-100.jsonl
Then grade with: stage4_eval.py --sets ... --config exp_base --report-only
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipelines" / "jb" / "artifacts"))
import stage4_eval as s4  # noqa: E402

config, run_no, sets = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
folder = s4.OUT_DIR / config
final = folder / f"run{run_no}.jsonl"
part = folder / f"run{run_no}.jsonl.part"
assert not final.exists(), final
done = [json.loads(l) for l in part.open(encoding="utf-8") if l.strip()] if part.exists() else []
# keep only complete, unique rows
seen, kept = set(), []
for r in done:
    if r["id"] not in seen:
        seen.add(r["id"]); kept.append(r)
questions = s4.load_questions(sets, s4.DEFAULT_KEY)
rest = [q for q in questions if q["id"] not in seen]
print(f"resume {config} run{run_no}: {len(kept)} done, {len(rest)} remaining", flush=True)

import pipelines.jb as jb  # noqa: E402

tail_path = folder / f"run{run_no}tail.jsonl"   # non-numeric stem: ignored by run_files()
new_rows = s4.run_once(jb, rest, config, run_no, tail_path) if rest else []

logs = s4.read_log_since(jb.LOG_PATH, 0)
for row in kept:
    record = logs.get(row["request_id"]) or {}
    row["log_found"] = bool(record)
    row["abstain_reason"] = record.get("abstain_reason")
    row["generation"] = record.get("generation")
    row["answer_kind"] = record.get("answer_kind")
    row["abstain_signal"] = record.get("abstain")
    row["index_run_id"] = record.get("index_run_id")
    if record.get("rewrite") is not None:
        row["rewrite"] = record["rewrite"]; row["signal"] = record.get("signal")
    if record.get("rerank") is not None:
        row["rerank"] = {k: v for k, v in record["rerank"].items() if k != "parents_before"}
        row["signal"] = record.get("signal")
order = {q["id"]: i for i, q in enumerate(questions)}
rows = sorted(kept + new_rows, key=lambda r: order[r["id"]])
assert len(rows) == len(questions), (len(rows), len(questions))
s4.write_jsonl(final, rows)
part.unlink(missing_ok=True)
tail_path.unlink(missing_ok=True)
print(f"wrote {final} ({len(rows)} rows, log missing {sum(not r['log_found'] for r in rows)})")
