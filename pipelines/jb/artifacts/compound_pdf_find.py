"""PDF page finder for the compound question set (read-only helper, compound Step 1).

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_pdf_find.py --page LASER 64 [--grep 암호]
    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_pdf_find.py --find INKJET "자동 전원" "8시간"

--page prints the text of one PDF page (optionally only the lines around --grep matches);
--find lists the pages whose text matches every regex. Documents: INKJET, LASER, QSG-INKJET, QSG-LASER.
"""

import argparse
import re
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[3]
DOCS = {"INKJET": "MAN-INKJET-CVT830", "LASER": "MAN-LASER-CVL2508",
        "QSG-INKJET": "QSG-INKJET-CVT830", "QSG-LASER": "QSG-LASER-CVL2480"}
sys.stdout.reconfigure(encoding="utf-8")


def doc_id(name):
    return DOCS.get(name.upper(), name)


def open_doc(name):
    return pymupdf.open(ROOT / "data" / f"{doc_id(name)}.pdf")


def page_text(name, page):
    with open_doc(name) as doc:
        return doc[page - 1].get_text()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--page", nargs=2, metavar=("DOC", "PAGE"))
    parser.add_argument("--grep", default=None)
    parser.add_argument("--context", type=int, default=3)
    parser.add_argument("--find", nargs="+", metavar="DOC_THEN_REGEX")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--batch", help="text file: one 'DOC PAGE [REGEX]' per line (page dump or grep)")
    args = parser.parse_args()
    if args.batch:
        for raw in Path(args.batch).read_text(encoding="utf-8").splitlines():
            if not raw.strip() or raw.startswith("#"):
                continue
            name, page, *rest = raw.split(maxsplit=2)
            print(f"===== {doc_id(name)} p{page}" + (f"  /{rest[0]}/" if rest else ""))
            text = page_text(name, int(page))
            if not rest:
                print(text)
                continue
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(rest[0], line):
                    lo, hi = max(0, i - args.context), min(len(lines), i + args.context + 1)
                    print(f"--- line {i}: " + " | ".join(lines[lo:hi]))
        return
    if args.page:
        text = page_text(args.page[0], int(args.page[1]))
        if not args.grep:
            print(text)
            return
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if re.search(args.grep, line):
                lo, hi = max(0, i - args.context), min(len(lines), i + args.context + 1)
                print(f"--- line {i}")
                print("\n".join(lines[lo:hi]))
        return
    if args.find:
        name, pats = args.find[0], args.find[1:]
        hits = []
        with open_doc(name) as doc:
            for n, page in enumerate(doc, 1):
                t = page.get_text()
                if all(re.search(p, t) for p in pats):
                    first = re.search(pats[-1], t)
                    snippet = t[max(0, first.start() - 60): first.end() + 60].replace("\n", " ")
                    hits.append(f"p{n}: {snippet}")
        print(f"{doc_id(name)} {len(hits)} pages")
        for h in hits[: args.limit]:
            print(" ", h)


if __name__ == "__main__":
    main()
