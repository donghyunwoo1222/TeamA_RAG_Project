"""Show the text of dhs index chunks (read-only). Reads data/.indexes/dhs/*.json.gz.

    python eval/dhs_chunk_view.py --page LASER 622              # chunks of PDF page 622 (steps index)
    python eval/dhs_chunk_view.py --page QSG-INKJET 4           # QSG pages are split into setup steps
    python eval/dhs_chunk_view.py --find 피크 920                 # chunks containing every word
    python eval/dhs_chunk_view.py --index rows --find 전원 Off    # manual table rows (manual-rows.v4)
    python eval/dhs_chunk_view.py --stats

--index steps (default, brother-v2.steps.official: manual pages + QSG steps), pages (brother-v2.pages.official:
one chunk per PDF page) or rows (brother-v2.manual-rows.v4: spec-table rows). Add --offline for the
non-official indexes. --out FILE writes UTF-8 (PowerShell 5.1 may show Korean garbled).
"""

import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_DIR = ROOT / "data" / ".indexes" / "dhs"
DOCS = {"INKJET": "MAN-INKJET-CVT830", "LASER": "MAN-LASER-CVL2508",
        "QSG-INKJET": "QSG-INKJET-CVT830", "QSG-LASER": "QSG-LASER-CVL2480"}


def index_file(kind, offline):
    if kind == "rows":
        return INDEX_DIR / "brother-v2.manual-rows.v4.json.gz"
    return INDEX_DIR / f"brother-v2.{kind}{'' if offline else '.official'}.json.gz"


def pages_of(chunk):
    if "source_pages" in chunk:
        return [int(p) for p in chunk["source_pages"]]
    return [int(chunk["pdf_page"])]


def describe(n, chunk):
    head = f"=== #{n} {chunk['document_id']} p{','.join(map(str, pages_of(chunk)))}"
    if "row_id" in chunk:
        head += f"  [{chunk['row_id']}] {chunk.get('label', '')} | 모델: {', '.join(chunk.get('models') or [])}"
    return f"{head}  ({len(chunk.get('text', ''))}자)\n{chunk.get('text', '')}\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--page", nargs=2, metavar=("DOC", "PDF_PAGE"))
    what.add_argument("--find", nargs="+", metavar="WORD")
    what.add_argument("--stats", action="store_true")
    parser.add_argument("--index", choices=("steps", "pages", "rows"), default="steps")
    parser.add_argument("--offline", action="store_true", help="read the non-official index files")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    path = index_file(args.index, args.offline)
    if not path.is_file():
        parser.exit(1, f"{path} missing. Build dhs first (pipelines/dhs/README.md).\n")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        chunks = json.load(stream)["chunks"]
    lines = [f"# {path.name}: {len(chunks)} chunks\n"]
    if args.stats:
        count = Counter(c["document_id"] for c in chunks)
        lines += [f"{doc}: {n}" for doc, n in sorted(count.items())]
    else:
        if args.page:
            doc, page = DOCS.get(args.page[0].upper(), args.page[0]), int(args.page[1])
            found = [(i, c) for i, c in enumerate(chunks) if c["document_id"] == doc and page in pages_of(c)]
        else:
            found = [(i, c) for i, c in enumerate(chunks) if all(w in c.get("text", "") for w in args.find)]
        lines.append(f"{len(found)} found" + (f", showing {args.limit}" if len(found) > args.limit else ""))
        lines += [describe(i, c) for i, c in found[:args.limit]]
    text = "\n".join(lines)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
