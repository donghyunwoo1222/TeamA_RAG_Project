"""평가 문항 작성용: PDF에서 키워드가 모두 들어간 쪽을 찾아 짧게 보여 준다.

사용: python -m pipelines.jb.eval_find INKJET|LASER 키워드1 [키워드2 ...] [~제외어] [--show N]
"""
import sys
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[2]
DOCS = {
    "INKJET": ROOT / "data" / "MAN-INKJET-CVT830.pdf",
    "LASER": ROOT / "data" / "MAN-LASER-CVL2508.pdf",
}


def main() -> None:
    args = sys.argv[1:]
    show = 0
    if "--show" in args:
        i = args.index("--show")
        show = int(args[i + 1])
        del args[i : i + 2]
    doc_key, kws = args[0], args[1:]
    doc = fitz.open(DOCS[doc_key])
    if show:
        print(doc[show - 1].get_text()[:2500])
        return
    for pno in range(doc.page_count):
        text = doc[pno].get_text()
        flat = " ".join(text.split())
        inc = [k for k in kws if not k.startswith("~")]
        exc = [k[1:] for k in kws if k.startswith("~")]
        if all(k in flat for k in inc) and not any(k in flat for k in exc):
            idx = flat.find(inc[0])
            print(pno + 1, "|", flat[max(0, idx - 60) : idx + 140])


if __name__ == "__main__":
    main()
