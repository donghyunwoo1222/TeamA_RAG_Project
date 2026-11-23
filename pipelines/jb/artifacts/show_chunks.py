"""Print chunks whose chunk_id starts with one of the given prefixes, file by file.

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/show_chunks.py \
        --files pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl \
        --ids MAN-INKJET-CVT830#p61 MAN-INKJET-CVT830#p397 MAN-INKJET-CVT830#p398
"""

import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", nargs="+", required=True)
    parser.add_argument("--ids", nargs="+", required=True, help="chunk_id prefixes")
    parser.add_argument("--width", type=int, default=0, help="cut each line to this many characters (0: no cut)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    for path in args.files:
        print(f"######## {path}")
        for raw in open(path, encoding="utf-8"):
            chunk = json.loads(raw)
            if not any(chunk["chunk_id"].startswith(prefix + "#") or chunk["chunk_id"] == prefix
                       for prefix in args.ids):
                continue
            print(f"=== {chunk['chunk_id']}  parent={chunk.get('parent_chunk_id')}  tokens={chunk['tokens']}"
                  f"  pages={chunk['pdf_page_start']}-{chunk['pdf_page_end']}")
            for line in chunk["text"].splitlines():
                print("  " + (line[: args.width] + " …" if args.width and len(line) > args.width else line))
        print()


if __name__ == "__main__":
    main()
