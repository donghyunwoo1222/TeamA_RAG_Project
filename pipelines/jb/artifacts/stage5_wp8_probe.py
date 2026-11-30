"""Stage-5 WP8: per-question check for the regression ids - did sibling_parents fire, verdicts per run.

    .venv/Scripts/python.exe pipelines/jb/artifacts/stage5_wp8_probe.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "data" / ".eval" / "stage5"
IDS = ["EXP-001", "EXP-002", "EXP-011", "EXP-013", "EXP-014", "EXP-019", "EXP-039", "EXP-040", "EXP-041",
       "EXP-042", "EXP-043", "portal-15", "portal-19", "D4-11", "BRO-13"]
NO_ANSWER = ["EXP-086", "EXP-087", "EXP-088", "EXP-089", "EXP-090", "EXP-091", "EXP-092", "EXP-093",
             "DEV-09", "DEV-10", "D1-03", "D1-18", "D1-24", "BRO-19", "BRO-20"]


def find(obj, key):
    """First value of `key` anywhere in a nested dict / list."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            hit = find(v, key)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = find(v, key)
            if hit is not None:
                return hit
    return None


def short(v):
    return {"correct": "c", "partial": "p", "wrong": "w"}.get(v, "-" if v is None else str(v)[:1])


for config in ("s5f_base", "s5f_wp3", "s5f_wp35"):
    rows = {}
    for run in sorted((BASE / config).glob("run*.jsonl")):
        for line in run.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            rows.setdefault(r["id"], []).append(r)
    if config == "s5f_base":
        print("record keys:", sorted(next(iter(rows.values()))[0])[:40])
    print(f"## {config}")
    for qid in IDS + NO_ANSWER:
        rs = rows.get(qid, [])
        verdicts = "".join(short(find(r, "verdict")) for r in rs)
        abst = "".join("A" if find(r, "abstained") else "." for r in rs)
        sib = [find(r, "sibling") for r in rs]
        print(f"{qid:10} {verdicts:4} abst {abst:4} sibling {sib}")
