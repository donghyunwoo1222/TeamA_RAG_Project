"""Check that small chunks (D / Dp) point to parent B chunks and compare chunk_ids with another file.

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/check_parents.py pipelines/jb/artifacts/chunks_Dp.jsonl \
        --parents pipelines/jb/artifacts/chunks_B.jsonl --compare pipelines/jb/artifacts/chunks_D.jsonl
"""

import argparse
import json
from collections import Counter


def read(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("chunks")
    parser.add_argument("--parents", required=True)
    parser.add_argument("--compare")
    args = parser.parse_args()
    chunks, parents = read(args.chunks), {r["chunk_id"]: r for r in read(args.parents)}
    missing_field = sum(1 for c in chunks if not c.get("parent_chunk_id"))
    unknown = [c["chunk_id"] for c in chunks if c.get("parent_chunk_id") and c["parent_chunk_id"] not in parents]
    meta = [c["chunk_id"] for c in chunks if c.get("parent_chunk_id") in parents and any(
        c[key] != parents[c["parent_chunk_id"]][key] for key in ("document_id", "block_id", "applicable_models"))]
    used = Counter(c["parent_chunk_id"] for c in chunks)
    print(f"chunks {len(chunks)}, parents in {args.parents}: {len(parents)}")
    print(f"parent_chunk_id missing        {missing_field}")
    print(f"parent not in parent file      {len(unknown)} {unknown[:5]}")
    print(f"metadata differs from parent   {len(meta)} {meta[:5]}")
    print(f"parents without a small chunk  {len(set(parents) - set(used))}")
    if args.compare:
        other = {r["chunk_id"]: r["text"] for r in read(args.compare)}
        mine = {c["chunk_id"]: c["text"] for c in chunks}
        same_text = sum(1 for key in mine.keys() & other.keys() if mine[key] == other[key])
        changed_parents = {c["parent_chunk_id"] for c in chunks if other.get(c["chunk_id"]) != c["text"]}
        print(f"vs {args.compare}: shared chunk_id {len(mine.keys() & other.keys())}, same id+text {same_text}, "
              f"only here {len(mine.keys() - other.keys())}, only there {len(other.keys() - mine.keys())}, "
              f"parents with any change {len(changed_parents)}")


if __name__ == "__main__":
    main()
