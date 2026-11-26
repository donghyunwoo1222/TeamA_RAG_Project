"""Show the text of jb chunks (read-only). Reads the chunk files the current index was built from.

    python -m pipelines.jb.chunk_view --page LASER 622          # chunks that start on PDF page 622
    python -m pipelines.jb.chunk_view --id "MAN-LASER-CVL2508#p622#01"
    python -m pipelines.jb.chunk_view --find 피크 소비 전력       # chunks containing every word
    python -m pipelines.jb.chunk_view --page QSG-LASER 2 --parents
    python -m pipelines.jb.chunk_view --stats
    python -m pipelines.jb.chunk_view --chunking Dp_qsg_bro --find ESAT   # brochure chunks before the rebuild

Documents: INKJET, LASER, QSG-INKJET, QSG-LASER, BRO-INKJET, BRO-LASER (or a full document_id). The chunk
files are those of the current index's chunking (chunk_index.json), or --chunking. Small chunks (children) are
shown by default; --parents shows the parent chunks the LLM and the evidence use. --out FILE writes the
result to a UTF-8 file instead of the screen (PowerShell 5.1 may show Korean garbled).
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from pipelines import jb

DOCS = {"INKJET": "MAN-INKJET-CVT830", "LASER": "MAN-LASER-CVL2508",
        "QSG-INKJET": "QSG-INKJET-CVT830", "QSG-LASER": "QSG-LASER-CVL2480",
        "BRO-INKJET": "BRO-INKJET-T830", "BRO-LASER": "BRO-LASER-L2805"}


def index_chunking(index_dir=jb.DATA_DIR / ".indexes" / "jb"):
    """Chunking recorded in the current index meta (chunk_index.json) when it is a known one, else None."""
    path = Path(index_dir) / jb.INDEX_META_NAME
    try:
        chunking = json.loads(path.read_text(encoding="utf-8"))["config"]["chunking"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return chunking if chunking in jb.CHUNKINGS else None


def load(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def describe(chunk):
    pages = chunk.get("pdf_page_start"), chunk.get("pdf_page_end")
    page = f"p{pages[0]}" if pages[0] == pages[1] else f"p{pages[0]}-{pages[1]}"
    path = " > ".join(chunk.get("section_path") or [])
    return (f"=== {chunk['chunk_id']}  ({page}, {chunk.get('tokens')} tokens, parent {chunk.get('parent_chunk_id')})\n"
            f"절: {path}\n모델: {', '.join(chunk.get('applicable_models') or [])}\n\n{chunk.get('text', '')}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--page", nargs=2, metavar=("DOC", "PDF_PAGE"))
    what.add_argument("--id")
    what.add_argument("--find", nargs="+", metavar="WORD")
    what.add_argument("--stats", action="store_true")
    parser.add_argument("--parents", action="store_true", help="show parent chunks instead of small chunks")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--out", type=Path, help="write to this UTF-8 file")
    parser.add_argument("--chunking", choices=tuple(jb.CHUNKINGS),
                        help="chunk files to read (default: the current index's chunking, else DEFAULTS)")
    args = parser.parse_args(argv)

    chunks_file, parents_file = jb.chunking_files(args.chunking or index_chunking())
    children, parents = load(chunks_file), load(parents_file)
    rows = parents if args.parents else children
    lines = [f"# {chunks_file.name} ({len(children)} chunks) / {parents_file.name} ({len(parents)} parents)\n"]
    if args.stats:
        for name, data in (("chunks", children), ("parents", parents)):
            count = Counter(c["document_id"] for c in data)
            lines.append(f"{name}: " + ", ".join(f"{doc} {n}" for doc, n in sorted(count.items())))
    else:
        if args.id:
            found = [c for c in children + parents if c["chunk_id"] == args.id]
        elif args.page:
            doc = DOCS.get(args.page[0].upper(), args.page[0])
            page = int(args.page[1])
            found = [c for c in rows if c["document_id"] == doc and c["pdf_page_start"] <= page <= c["pdf_page_end"]]
        else:
            found = [c for c in rows if all(word in c.get("text", "") for word in args.find)]
        lines.append(f"{len(found)} found" + (f", showing {args.limit}" if len(found) > args.limit else ""))
        lines += [describe(c) for c in found[:args.limit]]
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
