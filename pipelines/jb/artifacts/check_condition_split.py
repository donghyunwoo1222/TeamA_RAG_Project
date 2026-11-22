"""Find chunks where a model condition is separated from the value it applies to.

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/check_condition_split.py pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks.jsonl

For every chunk text (lines after the "절 제목" / model-group header lines):
  dangling   the last line ends with a model condition only - a table cell such as
             "• (MFC-L2800DW/ MFC-L2805DW)" or a plain line "(DCP-T830DW/…)" - so the value it
             conditions is not in this chunk
  orphan     the first table row after the header row has an empty first cell (a continuation
             row), so the start of its record - possibly with the condition - is in another chunk
  lost       an orphan whose record-head cell (in an earlier piece of the same block for B, the
             same parent for D) carries model codes that this chunk does not contain
Also counts every condition-only cell/line and how many are followed by content in the same chunk.
"""

import json
import re
import sys
from collections import Counter

CODE = r"(?:DCP|MFC|HL)-[A-Z0-9]+"
CONDITION = re.compile(rf"^\s*(?:•\s*)?\(?\s*{CODE}(?:\s*/\s*{CODE})*\s*\)?\s*$", re.I)
SEPARATOR = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def condition_end(line):
    """True when the line (or the last non-empty cell of a table row) is a model condition only."""
    if line.lstrip().startswith("|"):
        filled = [c for c in cells(line) if c]
        if not filled:
            return False
        last = filled[-1]
        # "• (MFC-...)" at the end of a cell that has nothing after it
        tail = re.split(r"(?=•)", last)[-1]
        return bool(CONDITION.match(tail)) and "(" in tail
    return bool(CONDITION.match(line)) and "(" in line


MODEL_CODE = re.compile(CODE, re.I)


def head_condition(previous_text, chunk_text):
    """For an orphan continuation row: walk back through the earlier pieces of the same block /
    parent to the row that starts the record (non-empty first cell). Return its model codes that
    are missing from this chunk, or None when the head has no model code."""
    for line in reversed([l for l in previous_text.splitlines() if l.strip()]):
        if not line.lstrip().startswith("|") or SEPARATOR.match(line):
            return None
        first = cells(line)[0]
        if first:
            codes = {c.upper() for c in MODEL_CODE.findall(first)}
            if not codes:
                return None
            missing = {c for c in codes if c not in chunk_text.upper()}
            return sorted(missing) or None
    return None


def check(path):
    stats, dangling, orphan, lost = Counter(), [], [], []
    seen_text = {}  # group (parent chunk or block) -> text of the pieces read so far
    for raw in open(path, encoding="utf-8"):
        chunk = json.loads(raw)
        group = chunk.get("parent_chunk_id") or chunk["block_id"]
        previous = seen_text.get(group, "")
        seen_text[group] = previous + "\n" + chunk["text"]
        lines = [l for l in chunk["text"].splitlines() if l.strip()]
        for i, line in enumerate(lines):
            if condition_end(line):
                stats["condition-only line/cell"] += 1
                if i == len(lines) - 1:
                    dangling.append((chunk["chunk_id"], chunk["split_method"], line[-90:]))
                else:
                    stats["followed by content in same chunk"] += 1
        for i, line in enumerate(lines):
            if SEPARATOR.match(line) and i + 1 < len(lines):
                first = lines[i + 1]
                if first.lstrip().startswith("|") and cells(first)[0] == "":
                    orphan.append((chunk["chunk_id"], chunk["split_method"], first[:90]))
                    missing = head_condition(previous, chunk["text"])
                    if missing:
                        lost.append((chunk["chunk_id"], "/".join(missing), first[:70]))
                break
    print(f"== {path}")
    for key, value in stats.items():
        print(f"  {key:40} {value}")
    print(f"  {'dangling (condition is the last line)':40} {len(dangling)}")
    for item in dangling:
        print("     ", *item)
    print(f"  {'orphan continuation row at table start':40} {len(orphan)}")
    print(f"  {'  of which: record-head model condition lost':40} {len(lost)}")
    for item in lost:
        print("     ", *item)


for name in sys.argv[1:]:
    check(name)
