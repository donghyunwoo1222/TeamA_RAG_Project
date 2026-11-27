"""Lost control-panel icons (11/26, D4-22 / D4-11 review).

The manuals draw button icons (home, power, X, address book, Wi-Fi) as small vector shapes, so the text
layer keeps only "3. 를 누릅니다." / "을 길게 눌러 제품을 끕니다." without the button. This module finds those
lines in the PDFs, identifies the shape just left of each line by its geometry (ICON_NAMES: shape signature
-> button name, checked by rendering each shape), and writes artifacts/lost_icons.json:

    {"MAN-LASER-CVL2508": {"79": [{"prev": "2.[예]을누릅니다.3.", "icon": "홈 버튼"}, ...], ...}, ...}

"prev" = the last PREV_CHARS non-space characters before the lost line on that page. jb.restore_icons()
uses the table in the answer prompt: a 을/를 that starts a press phrase gets the button name back when the
text before it matches a record of the parent's pages. Shapes not in ICON_NAMES are left as they are.

Build (repository root, needs PyMuPDF and data/*.pdf):
    .\\.venv\\Scripts\\python.exe -m pipelines.jb.icons
"""

import hashlib
import json
import re
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "pipelines" / "jb" / "artifacts" / "lost_icons.json"
DOCS = ("MAN-LASER-CVL2508", "MAN-INKJET-CVT830", "QSG-LASER-CVL2480", "QSG-INKJET-CVT830")
PREV_CHARS = 15
LOST_LINE = re.compile(r"^\s*(?:[•·]\s*)?[을를]\s*(?:길게\s*)?(?:누르|눌러|누릅)")
# Shape signature -> button name (each shape rendered and checked on 11/26; counts over the 4 documents).
ICON_NAMES = {
    "c9c7981faf": "홈 버튼",          # house, 75 lines (touchscreen procedures end with it)
    "9534460a34": "전원 버튼",        # power symbol, 17
    "1a608372ae": "전원 버튼",        # power symbol, 8
    "c5fa202f23": "전원 버튼",        # power symbol (inkjet), 6
    "a1db60c616": "X 버튼",           # red X, 11
    "3545e05f9b": "X 버튼",           # red X, 4
    "cc0afd68b7": "주소록 버튼",      # open book, 3
    "587834fabb": "Wi-Fi 버튼",       # Wi-Fi (inkjet), 4
}


def squeeze(text):
    return re.sub(r"\s+", "", text or "")


def shape_signature(drawings, ox, oy):
    import pymupdf

    parts = []
    for d in drawings:
        items = []
        for it in d["items"]:
            pts = []
            for v in it[1:]:
                if isinstance(v, pymupdf.Point):
                    pts.append((round(v.x - ox), round(v.y - oy)))
                elif isinstance(v, pymupdf.Rect):
                    pts.append((round(v.x0 - ox), round(v.y0 - oy), round(v.x1 - ox), round(v.y1 - oy)))
            items.append((it[0], tuple(pts)))
        fill = tuple(round(c, 1) for c in (d.get("fill") or ()))
        parts.append((fill, tuple(items)))
    return hashlib.sha1(repr(sorted(parts)).encode()).hexdigest()[:10]


def build(data_dir=ROOT / "data", out=TABLE):
    """Scan the PDFs and write the lost-icon table; returns {signature: count}."""
    import pymupdf

    table, counts = defaultdict(lambda: defaultdict(list)), defaultdict(int)
    for doc_id in DOCS:
        path = Path(data_dir) / f"{doc_id}.pdf"
        if not path.is_file():
            continue
        doc = pymupdf.open(path)
        for pno in range(doc.page_count):
            page = doc[pno]
            lines = [(pymupdf.Rect(l["bbox"]), "".join(s["text"] for s in l["spans"]))
                     for b in page.get_text("dict")["blocks"] for l in b.get("lines", [])]
            targets = [(r, i) for i, (r, t) in enumerate(lines) if LOST_LINE.search(t)]
            if not targets:
                continue
            drawings = [d for d in page.get_drawings() if d["rect"].width < 30 and d["rect"].height < 30]
            for rect, i in targets:
                near = [d for d in drawings
                        if d["rect"].x1 <= rect.x0 + 3 and d["rect"].x0 >= rect.x0 - 40
                        and d["rect"].y1 >= rect.y0 - 6 and d["rect"].y0 <= rect.y1 + 6]
                if not near:
                    continue
                box = pymupdf.Rect(near[0]["rect"])
                for d in near[1:]:
                    box |= d["rect"]
                sig = shape_signature(near, box.x0, box.y0)
                counts[sig] += 1
                if sig not in ICON_NAMES:
                    continue
                prev = squeeze(" ".join(t for _r, t in lines[max(0, i - 2):i]))[-PREV_CHARS:]
                table[doc_id][str(pno + 1)].append({"prev": prev, "icon": ICON_NAMES[sig]})
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    return dict(counts)


@lru_cache(maxsize=1)
def load(path=TABLE):
    """The lost-icon table, or {} when it was not built."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    found = build()
    named = sum(n for s, n in found.items() if s in ICON_NAMES)
    print(f"lost-icon lines with a shape: {sum(found.values())}, named: {named} -> {TABLE}")
