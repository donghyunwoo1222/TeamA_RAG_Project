"""Split the two Brother manuals into section blocks (blocks.jsonl).

Usage (repository root):
    .\\.venv\\Scripts\\python.exe -m pipelines.jb.parse          # stage-1 default -> artifacts/blocks.jsonl

Stage-1 default (task 7): --extractor pymupdf_blocks --models c1 --clean d2 --tables e1.
The old baseline (task 3/4) is --extractor pymupdf --out pipelines/jb/artifacts/blocks_base.jsonl.

Variant options (defaults first):
    --extractor pymupdf_blocks
                          pymupdf + span size/bold from get_text("dict") -> line roles
                          (title / heading / figure / body). Headings anchor the model-group
                          split and are never merged; single figure numbers are dropped by d2.
                          Blocks get a "headings" list: heading lines ending with "/" are joined
                          with the next heading line; notice labels (중요/참고/경고/주의) and
                          letters/digits printed inside figures are left out of the list.
                pymupdf   text + line geometry from pymupdf (no roles)
                pypdf     text from pypdf (no geometry; wrapped lines guessed from line length);
                          TOC and table detection still come from pymupdf
    --models    c1       document default -> "관련 모델:" line -> ">> model group" heading
                c2        c1 without the model-group split ("관련 모델:" line only)
                c3        c1 + a section without "관련 모델:" inherits its nearest TOC ancestor's tags
                          (model_source "inherited")
    --clean     d2        drop blanks/figure numbers (runs of 2+, or one right after its "(n)"
                          reference), merge mid-word line breaks, NFC
                d1        minimal: drop blanks, strip, NFC (Home path, page number and 관련 정보
                          are still split off; no line merge, no figure-number removal)
    --tables    e1        tables stay as plain extracted text
                e2        pymupdf page.find_tables() -> Markdown table (rows/columns kept, header row
                          kept); the plain lines inside the table area are dropped from the body
                e3        e2 + pages with no detected table inside a table-like section (설정 테이블,
                          기능 테이블/표, 사양) are retried with pdfplumber's ruling-line strategy
                          (needs pdfplumber installed)
    --table-workers N     processes for find_tables() in e2/e3 (default min(8, CPUs)); same output
    --merge-page-tables   (off by default; e2 only) the last table on page p and the first table on p+1 of
                          one block become one table when: p's table ends in the bottom 20 % with nothing
                          below it (page number already removed), p+1's table starts in the top 20 % with
                          only Home path lines above it, both have the same column count, and p+1's first
                          row repeats p's header row (or p's first row when no header was detected;
                          dropped) or the label carried down p's first column
                          (shown blank). A cell of p's last row (blank cells take the value above) ending in
                          "/" or with "(" open is joined with the same column of p+1's first data row.
                          Anything else stays as it is. The merged table sits where p's table was; the block
                          gets "merged_tables" [{pdf_page_start, pdf_page_end, tables, header_rows_dropped,
                          rows_joined}]; its own page range is unchanged.
                          e.g. --tables e2 --merge-page-tables --out pipelines/jb/artifacts/blocks_e2m.jsonl
"""

import argparse
import json
import os
import re
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path


from pipelines.jb import models as catalog

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "pipelines" / "jb" / "artifacts" / "blocks.jsonl"

# targets / out_of_scope come from the model catalog (pipelines/jb/models.json via models.py).
DOCUMENTS = {
    "MAN-INKJET-CVT830": {
        "page_offset": 6,
        "targets": catalog.targets("MAN-INKJET-CVT830"),
        "out_of_scope": catalog.out_of_scope("MAN-INKJET-CVT830"),
        "reference": {"home_pages": 311, "related_model_pages": 126, "sections": 316},
    },
    "MAN-LASER-CVL2508": {
        "page_offset": 7,
        "targets": catalog.targets("MAN-LASER-CVL2508"),
        "out_of_scope": catalog.out_of_scope("MAN-LASER-CVL2508"),
        "reference": {"home_pages": 437, "related_model_pages": 226, "sections": 443},
    },
}

# PyMuPDF misses the continuation of the inkjet manual's "크기" table on PDF page 457
# (inside section MAN-INKJET-CVT830#s0314). The page is a ruled table continuation, but
# find_tables() returns no table there; use the existing pdfplumber rescue path for this page
# when building the normal e2 output. Keep the fallback scoped so other sections retain e2 output.
TARGETED_TABLE_FALLBACK_PAGES = {
    "MAN-INKJET-CVT830": frozenset({457}),
}

MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
HOME = re.compile(r"^\s*Home\s*>")
RELATED_MODELS = re.compile(r"^\s*관련\s*모델\s*:")
RELATED_INFO = re.compile(r"^\s*관련\s*정보\s*:?\s*$")
RELATED_HEADER = re.compile(r"^\s*관련\s*(?:정보|내용)\s*:?\s*$")
CONTENTS = "목차"
FIGURE_NUMBER = re.compile(r"^\s*\d{1,2}\s*$")
LIST_START = re.compile(r"^\s*(?:•|-|>>|\d+\.|[a-z]\.\s|관련\s*(?:모델|정보|내용))")


@dataclass
class Line:
    text: str
    page: int
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    size: float = 10.0
    full: bool = False  # reaches the right edge of its column (wrapped line)
    y1: float = 0.0
    table: tuple = None  # e2/e3: (table key, Markdown, TableInfo) when the line lies inside a detected table
    bold: bool = False  # pymupdf_blocks: every non-blank span is bold
    in_image: bool = False  # pymupdf_blocks: the line's centre lies on an image block
    role: str = None  # pymupdf_blocks: "title" / "heading" / "figure" / "body"


@dataclass
class TableInfo:
    """One detected table on one page, kept as cells for --merge-page-tables."""
    page: int
    bbox: tuple
    height: float
    header: list  # all "" when the table has no header row
    rows: list


@dataclass
class Section:
    number: int
    title: str
    path: list
    home_page: int
    body: list
    from_toc: bool
    warnings: list = field(default_factory=list)


def nfc(text):
    return unicodedata.normalize("NFC", text)


def ns(text):
    return re.sub(r"\s+", "", nfc(text))


def is_hangul(char):
    return "가" <= char <= "힣"


def unique(items):
    return list(dict.fromkeys(items))


# --------------------------------------------------------------------------- extractors


def read_toc(doc):
    return [(level, nfc(title).strip(), page) for level, title, page in doc.get_toc(simple=True)]


BOLD_FONT = re.compile(r"bold|black|heavy", re.I)


def is_bold(span):
    return bool(span.get("flags", 0) & 16) or bool(BOLD_FONT.search(span.get("font", "")))


def extract_pymupdf(path, page_offset, stats, tables=None, styled=False):
    import pymupdf

    pages = []
    with pymupdf.open(path) as doc:
        toc = read_toc(doc)
        table_like = table_like_pages(toc, doc.page_count) if tables and tables.fallback else set()
        stats["table_like_pages"] = len(table_like)
        for number, page in enumerate(doc, 1):
            height = page.rect.height
            lines = []
            blocks = page.get_text("dict")["blocks"]
            images = [block["bbox"] for block in blocks if block.get("type", 0) == 1] if styled else []
            for block in blocks:
                if block.get("type", 0) != 0:
                    continue
                for raw in block.get("lines", []):
                    spans = raw.get("spans", [])
                    text = nfc("".join(span["text"] for span in spans)).rstrip()
                    if not text.strip():
                        continue
                    x0, y0, x1, y1 = raw["bbox"]
                    size = max((span["size"] for span in spans), default=10.0)
                    line = Line(text, number, x0, y0, x1, size, y1=y1)
                    if styled:
                        filled = [span for span in spans if span["text"].strip()]
                        line.bold = bool(filled) and all(is_bold(span) for span in filled)
                        line.in_image = any(inside(line, bbox) for bbox in images)
                    lines.append(line)
            lines = drop_page_number(lines, number, page_offset, height, stats)
            if tables:
                tables.mark(page, number, lines, number in table_like, stats)
            pages.append({"pdf_page": number, "text": "\n".join(line.text for line in lines), "lines": lines})
    if tables:
        tables.close()
    mark_full_lines(pages)
    if styled:
        assign_roles(pages, stats)
    return pages, toc


def extract_pymupdf_blocks(path, page_offset, stats, tables=None):
    return extract_pymupdf(path, page_offset, stats, tables=tables, styled=True)


def assign_roles(pages, stats):
    """pymupdf_blocks: classify each line from its font size and weight.

    The body size is the most common span size of the document, weighted by characters.
    figure  1-2 digit line on an image or in a size other than the body size (callout number)
    title   at least 2 pt above the body size
    heading bold, short, not a list item, not inside a detected table
    """
    weight = Counter()
    for page in pages:
        for line in page["lines"]:
            weight[round(line.size, 1)] += len(line.text.strip())
    body = weight.most_common(1)[0][0] if weight else 10.0
    stats["body_font_size"] = body
    for page in pages:
        for line in page["lines"]:
            text = line.text.strip()
            if FIGURE_NUMBER.match(text) and (line.in_image or abs(line.size - body) >= 1.0):
                role = "figure"
            elif protected(line) or line.table is not None:
                role = "body"
            elif line.size >= body + 2:
                role = "title"
            elif line.bold and 2 <= len(text) <= 80 and not LIST_START.match(text):
                role = "heading"
            else:
                role = "body"
            line.role = role
            stats[f"role_{role}"] += 1


def extract_pypdf(path, page_offset, stats, tables=None):
    """pypdf text per page. pypdf gives no line geometry, so tables are matched by text."""
    import pymupdf
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    with pymupdf.open(path) as doc:
        toc = read_toc(doc)
        table_like = table_like_pages(toc, doc.page_count) if tables and tables.fallback else set()
        stats["table_like_pages"] = len(table_like)
        for number, (page, mupdf_page) in enumerate(zip(reader.pages, doc), 1):
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001 - a broken page must not stop the whole parse
                stats["pypdf_error_pages"] += 1
                text = ""
            lines = [Line(nfc(part).rstrip(), number) for part in text.split("\n") if part.strip()]
            lines = drop_page_number_text(lines, number, page_offset, stats)
            if tables:
                tables.mark(mupdf_page, number, lines, number in table_like, stats, by_text=True)
            pages.append({"pdf_page": number, "text": "\n".join(line.text for line in lines), "lines": lines})
    if tables:
        tables.close()
    mark_full_by_length(pages)
    return pages, toc


def drop_page_number_text(lines, number, page_offset, stats):
    """pypdf: the printed page number is a digit-only line among the first 2 or last 3 lines."""
    edge = [i for i in range(len(lines)) if i < 2 or i >= len(lines) - 3]
    bottom = [i for i in edge if re.fullmatch(r"\d+", lines[i].text.strip())]
    exact = [i for i in bottom if int(lines[i].text) == number - page_offset]
    drop = exact[-1:] or bottom[-1:]
    if exact:
        stats["page_number_lines_removed"] += 1
    elif drop:
        stats["page_number_mismatch"] += 1
    return [line for i, line in enumerate(lines) if i not in drop]


def text_width(text):
    return sum(2 if is_hangul(char) else 1 for char in text)


def mark_full_by_length(pages):
    """pypdf: a line counts as wrapped when its width (Hangul = 2) is near the widest body lines."""
    widths = [max((text_width(l.text.strip()) for l in p["lines"]), default=0) for p in pages]
    margin = statistics.median([w for w in widths if w] or [0])
    for page in pages:
        for line in page["lines"]:
            text = line.text.strip()
            line.full = len(text) >= 6 and text_width(text) >= 0.85 * margin


def drop_page_number(lines, number, page_offset, height, stats):
    bottom = [i for i, line in enumerate(lines) if re.fullmatch(r"\d+", line.text.strip()) and line.y0 > 0.85 * height]
    exact = [i for i in bottom if int(lines[i].text) == number - page_offset]
    drop = exact[-1:] or bottom[-1:]
    if exact:
        stats["page_number_lines_removed"] += 1
    elif drop:
        stats["page_number_mismatch"] += 1
    return [line for i, line in enumerate(lines) if i not in drop]


def mark_full_lines(pages):
    """Mark lines that end at their column's right edge, i.e. lines the layout wrapped."""
    widths = [max((l.x1 for l in p["lines"] if len(l.text.strip()) >= 15), default=0) for p in pages]
    margin = statistics.median([w for w in widths if w] or [0])
    for page in pages:
        buckets = defaultdict(list)
        for line in page["lines"]:
            buckets[round(line.x0 / 4)].append(line)
        for group in buckets.values():
            column = max(line.x1 for line in group)
            for line in group:
                tolerance = line.size
                body = line.x1 >= margin - tolerance
                cell = len(group) >= 3 and line.x1 >= column - tolerance
                line.full = len(line.text.strip()) >= 6 and (body or cell)


EXTRACTORS = {"pymupdf": extract_pymupdf, "pypdf": extract_pypdf, "pymupdf_blocks": extract_pymupdf_blocks}


# --------------------------------------------------------------------------- table detection (e2, e3)

TABLE_LIKE = re.compile(r"설정\s*(?:테이블|표)|기능\s*(?:테이블|표)|사양")


def table_like_pages(toc, page_count):
    """PDF pages covered by a TOC entry whose title looks like a table section (e3 fallback scope)."""
    pages = set()
    for i, (level, title, start) in enumerate(toc):
        if not TABLE_LIKE.search(title) or start < 1:
            continue
        end = page_count
        for later_level, _, later_page in toc[i + 1 :]:
            if later_level <= level and later_page > start:
                end = later_page - 1
                break
        pages.update(range(start, end + 1))
    return pages


def cell_text(value):
    """One cell as one line: join wrapped lines (no space between two Hangul syllables), escape pipes."""
    if value is None:
        return ""
    text = ""
    for part in nfc(str(value)).split("\n"):
        part = part.strip()
        if not part:
            continue
        if text:
            text += "" if is_hangul(text[-1]) and is_hangul(part[0]) else " "
        text += part
    return text.replace("|", "\\|")


def looks_like_header(row):
    return all(cell and len(cell) <= 30 for cell in row)


def table_markdown(rows, header=None):
    """Rows (lists of cell values) -> Markdown table, or None when it is not a real table.

    `header` is a separate header row (pymupdf "external" header). Without one the first row
    is kept as the header when every cell is short and filled; otherwise the header is blank.
    """
    grid = table_grid(rows, header)
    return None if grid is None else render_markdown(*grid)


def render_markdown(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def table_grid(rows, header=None):
    """table_markdown() before rendering: (header cells, row cells), or None. A blank header is all ""."""
    rows = [[cell_text(cell) for cell in row] for row in rows if row]
    header = [cell_text(cell) for cell in header] if header else None
    width = max([len(row) for row in rows] + [len(header) if header else 0], default=0)
    rows = [row + [""] * (width - len(row)) for row in rows]
    if header:
        header = header + [""] * (width - len(header))
    rows = [row for row in rows if any(row)]
    keep = [c for c in range(width) if any(row[c] for row in rows) or (header and header[c])]
    rows = [[row[c] for c in keep] for row in rows]
    if header:
        header = [header[c] for c in keep]
    if len(keep) < 2 or len(rows) + (1 if header else 0) < 2:
        return None
    if header is None:
        header = rows.pop(0) if len(rows) >= 2 and looks_like_header(rows[0]) else [""] * len(keep)
    return header, rows


def inside(line, bbox, tolerance=1.0):
    cx, cy = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
    x0, y0, x1, y1 = bbox
    return x0 - tolerance <= cx <= x1 + tolerance and y0 - tolerance <= cy <= y1 + tolerance


def protected(line):
    """Lines the section splitter and model tagger rely on never go into a table."""
    text = line.text.strip()
    return bool(HOME.match(text) or RELATED_MODELS.match(text) or RELATED_HEADER.match(text) or text.startswith(">>"))


def detect_pages(job):
    """Worker: run pymupdf find_tables() on some pages and return plain (picklable) data.

    {pdf_page: [table, ...]} where a table is {"bbox", "header", "cells", "extracted"};
    a page whose detection raised maps to None.
    """
    import pymupdf

    path, numbers = job
    found = {}
    with pymupdf.open(path) as doc:
        for number in numbers:
            page = doc[number - 1]  # keep a reference: table.header reads the page lazily
            try:
                tables = page.find_tables().tables
            except Exception:  # noqa: BLE001 - a broken page must not stop the whole parse
                found[number] = None
                continue
            items = []
            for table in tables:
                bbox, header = tuple(table.bbox), None
                info = getattr(table, "header", None)
                if info is not None and info.external and any(info.names):
                    header = list(info.names)
                    hx0, hy0, hx1, hy1 = info.bbox
                    bbox = (min(bbox[0], hx0), min(bbox[1], hy0), max(bbox[2], hx1), max(bbox[3], hy1))
                cells = [[None if box is None else tuple(box) for box in row.cells] for row in table.rows]
                items.append({"bbox": bbox, "header": header, "cells": cells, "extracted": table.extract()})
            found[number] = items
    return found


def detect_all(path, page_count, workers):
    """find_tables() takes 0.5-1 s per page, so the pages are spread over worker processes."""
    numbers = list(range(1, page_count + 1))
    if workers <= 1:
        return detect_pages((path, numbers))
    from concurrent.futures import ProcessPoolExecutor

    chunks = [numbers[i :: workers * 2] for i in range(workers * 2)]
    found = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(detect_pages, [(str(path), chunk) for chunk in chunks if chunk]):
            found.update(part)
    return found


class TableDetector:
    """Detect tables per page and tag the lines inside each table with its Markdown."""

    def __init__(self, path, fallback=False, workers=1, fallback_pages=None):
        import pymupdf

        self.fallback = fallback
        self.fallback_pages = None if fallback_pages is None else frozenset(fallback_pages)
        self.plumber = None
        with pymupdf.open(path) as doc:
            page_count = doc.page_count
        self.found = detect_all(path, page_count, workers)
        if fallback:
            import pdfplumber

            self.plumber = pdfplumber.open(path)

    def close(self):
        if self.plumber is not None:
            self.plumber.close()
            self.plumber = None

    @staticmethod
    def rows_from_lines(table, lines):
        """Cell texts rebuilt from our extracted lines (centre inside the cell box).

        table.extract() re-assembles characters itself and moves "-" and "." to the end of a cell
        line when a superscript footnote digit sits on it ("AC 220 240V 50/60Hz -", "약 2 .5W");
        the lines from get_text("dict") keep the right order. A cell without any line falls back
        to the extract() text; a merged (None) cell stays empty.
        """
        extracted = table["extracted"]
        rows = []
        for r, row in enumerate(table["cells"]):
            cells = []
            for c, box in enumerate(row):
                if box is None:
                    cells.append(None)
                    continue
                inner = [line for line in lines if inside(line, box)]  # extraction order, like e1
                if inner:
                    cells.append("\n".join(line.text.strip() for line in inner))
                else:
                    cells.append(extracted[r][c] if r < len(extracted) and c < len(extracted[r]) else None)
            rows.append(cells)
        return rows

    def pymupdf_tables(self, number, stats, lines=None):
        found = self.found.get(number, [])
        if found is None:
            stats["tables_error_pages"] += 1
            return []
        tables = []
        for table in found:
            rows = self.rows_from_lines(table, lines) if lines else table["extracted"]
            grid = table_grid(rows, table["header"])
            if grid is None:
                stats["tables_rejected_shape"] += 1
                continue
            tables.append((table["bbox"], render_markdown(*grid), grid))
        return tables

    def plumber_tables(self, number, stats):
        page = self.plumber.pages[number - 1]
        dx, dy = page.bbox[0], page.bbox[1]  # pdfplumber is relative to the media box; pymupdf to the page origin
        # ruling lines only: on these manuals the "text" strategy turned bullet lists into tables
        # (inkjet p430 "설정 및 기능 표") and found nothing the lines strategy missed
        for name, settings in (("lines", None),):
            tables = []
            for table in page.find_tables(settings):
                grid = table_grid(table.extract())
                markdown = None if grid is None else render_markdown(*grid)
                if markdown is None or (name == "text" and markdown.count("\n") < 4):
                    stats["tables_rejected_shape"] += 1
                    continue
                x0, y0, x1, y1 = table.bbox
                tables.append(((x0 - dx, y0 - dy, x1 - dx, y1 - dy), markdown, grid))
            if tables:
                stats[f"fallback_found_{name}"] += 1
                return tables
        return []

    @staticmethod
    def flat(text):
        return ns(re.sub(r"[|\\]|\s-{3}\s", "", text))

    def members(self, lines, bbox, markdown, by_text):
        if not by_text:
            return [line for line in lines if line.table is None and inside(line, bbox)]
        # pypdf lines have no geometry: a line belongs to the table when its text is in the table
        cells = self.flat(markdown)
        return [line for line in lines
                if line.table is None and len(ns(line.text)) >= 2 and ns(line.text) in cells]

    def mark(self, page, number, lines, table_like, stats, by_text=False):
        # pypdf lines have no geometry, so only pymupdf lines can rebuild the cell texts
        tables = self.pymupdf_tables(number, stats, None if by_text else lines)
        stats["tables_pymupdf"] += len(tables)
        if tables:
            stats["table_pages_pymupdf"] += 1
        elif (table_like and self.plumber is not None
              and (self.fallback_pages is None or number in self.fallback_pages)):
            stats["fallback_pages_tried"] += 1
            tables = self.plumber_tables(number, stats)
            stats["tables_pdfplumber"] += len(tables)
        for k, (bbox, markdown, grid) in enumerate(tables):
            members = self.members(lines, bbox, markdown, by_text)
            if any(HOME.match(line.text) for line in members):
                stats["tables_rejected_home"] += 1  # a frame around the whole page, not a table
                continue
            members = [line for line in members if not protected(line)]
            if not members:
                stats["tables_rejected_empty"] += 1
                continue
            info = TableInfo(number, tuple(bbox), page.rect.height, list(grid[0]), [list(r) for r in grid[1]])
            for line in members:
                line.table = ((number, k), markdown, info)
            stats["tables_used"] += 1
            stats["table_lines_replaced"] += len(members)


# --------------------------------------------------------------------------- sections


def build_toc(toc):
    # A single level-1 entry ("온라인 사용자 설명서 <all models>") is the manual itself, i.e. "Home".
    root_levels = 1 if sum(1 for level, _, _ in toc if level == 1) == 1 else 0
    entries, stack = [], []
    for level, title, page in toc:
        stack = stack[: level - 1] + [title]
        path = [t for t in stack[root_levels:] if t != "Home"]
        entries.append({"title": title, "path": path or [title], "page": page, "used": False})
    by_page = defaultdict(list)
    for entry in entries:
        by_page[entry["page"]].append(entry)
    return entries, by_page


def match_title(lines, title_ns, first=1, last=4):
    for start in range(first, min(len(lines), last)):
        joined = ""
        for end in range(start, min(len(lines), start + 4)):
            joined += ns(lines[end].text)
            if joined == title_ns:
                return start, end + 1
            if not title_ns.startswith(joined):
                break
    return None


def path_end(lines):
    """Index after the Home path, which may wrap over several lines."""
    j = 1
    while j < len(lines) and (lines[j - 1].text.rstrip().endswith(">") or re.match(r"^\s*>(?!>)", lines[j].text)):
        j += 1
    return j


def resolve_title(lines, by_page):
    page = lines[0].page
    for delta in (0, 1, -1):
        for entry in by_page.get(page + delta, []):
            if entry["used"]:
                continue
            span = match_title(lines, ns(entry["title"]))
            if span:
                entry["used"] = True
                start, end = span
                again = match_title(lines, ns(entry["title"]), first=end, last=end + 1)
                return entry, start, again[1] if again else end
    j = path_end(lines)
    for entry in by_page.get(page, []):
        if not entry["used"]:
            entry["used"] = True
            return entry, j, j
    return None, j, min(j + 1, len(lines))


def split_sections(pages, toc, stats):
    stream = [line for page in pages for line in page["lines"]]
    starts = [i for i, line in enumerate(stream) if HOME.match(line.text)]
    _, by_page = build_toc(toc)
    stats["toc_entries"] = len(toc)
    stats["home_pages"] = len({stream[i].page for i in starts})
    stats["related_model_pages"] = len({line.page for line in stream if RELATED_MODELS.match(line.text)})

    sections = []
    for number, start in enumerate(starts, 1):
        end = starts[number] if number < len(starts) else len(stream)
        lines = stream[start:end]
        entry, title_start, title_end = resolve_title(lines, by_page)
        if entry:
            title, path = entry["title"], entry["path"]
        else:
            home = " ".join(line.text.strip() for line in lines[:title_start])
            title = lines[title_start].text.strip() if title_start < len(lines) else home.split(">")[-1].strip()
            path = [part.strip() for part in home.split(">") if part.strip() and part.strip() != "Home"]
            if not path or path[-1] != title:
                path.append(title)
            stats["toc_fallback"] += 1
        sections.append(Section(number, title, path, lines[0].page, lines[title_end:], entry is not None))
    stats["sections"] = len(sections)
    stats["toc_unused"] = sum(1 for entries in by_page.values() for e in entries if not e["used"])
    return sections


def split_related(body):
    """Separate the trailing "관련 정보" link list into related_sections."""
    index = next((i for i, line in enumerate(body) if RELATED_INFO.match(line.text)), None)
    if index is None:
        return body, []
    items = []
    for line in body[index + 1 :]:
        text = line.text.strip()
        if RELATED_HEADER.match(text):
            continue
        if text.startswith("•"):
            items.append(text[1:].strip())
        elif items and items[-1]:
            glue = "" if is_hangul(items[-1][-1]) and is_hangul(text[0]) else " "
            items[-1] += glue + text
        elif items:
            items[-1] = text
        else:
            items.append(text)
    return body[:index], [item for item in items if item]


# --------------------------------------------------------------------------- model tagging (c1)


def join_slash_lines(lines, index):
    """Join a line ending with "/" with the following lines; return (text, end index)."""
    text, end = lines[index].text.strip(), index + 1
    while text.endswith("/") and end < len(lines) and not lines[end].text.strip().startswith(">>"):
        text += lines[end].text.strip()
        end += 1
    return text, end


def codes(text):
    return unique(code.upper() for code in MODEL.findall(text))


def narrow(models, targets):
    return [model for model in targets if model in models]


HEADING_ROLES = ("heading", "title")


def find_heading(lines, start, target_ns):
    """First run of lines from `start` whose joined text equals target_ns.

    With pymupdf_blocks roles, a match starting on a heading line wins; any match is the fallback.
    """
    if any(line.role for line in lines):
        found = scan_heading(lines, start, target_ns, roles=HEADING_ROLES)
        if found:
            return found
    return scan_heading(lines, start, target_ns)


def scan_heading(lines, start, target_ns, roles=None):
    for i in range(start, len(lines)):
        if roles and lines[i].role not in roles:
            continue
        joined = ""
        for k in range(i, min(len(lines), i + 4)):
            joined += ns(lines[k].text)
            if joined == target_ns:
                return i, k + 1
            if not target_ns.startswith(joined):
                break
    return None


def section_tags(section, body, cfg):
    """Document default, overridden by the "관련 모델:" line. Returns (body, applicable, raw, source, line)."""
    targets, known = cfg["targets"], set(cfg["targets"]) | set(cfg["out_of_scope"])
    applicable, raw, source = list(targets), [], "default"

    index = next((i for i, line in enumerate(body) if RELATED_MODELS.match(line.text)), None)
    related_line = None
    if index is not None:
        text, end = join_slash_lines(body, index)
        related_line = replace(body[index], text=text, full=False)
        body = body[:index] + [related_line] + body[end:]
        raw = codes(text.split(":", 1)[1])
        applicable, source = narrow(raw, targets), "related_models"

    for code in raw:
        if code not in known:
            section.warnings.append(f"unknown model code {code}")
    return body, applicable, raw, source, related_line


def inherit_tags(section, tags, inherited, stats):
    """c3: a section without its own "관련 모델:" line takes the tags of its nearest TOC ancestor.

    `inherited` maps a section path to the tags that section ended up with (own or inherited),
    so inheritance chains down several levels. An ancestor that only has the document default
    passes the default on, which leaves the child unchanged.
    """
    applicable, raw, source = tags
    if source == "default":
        for depth in range(len(section.path) - 1, 0, -1):
            parent = inherited.get(tuple(section.path[:depth]))
            if parent is not None:
                if parent[2] != "default":
                    applicable, raw, source = list(parent[0]), list(parent[1]), "inherited"
                    stats["inherited_sections"] += 1
                break
    inherited[tuple(section.path)] = (applicable, raw, source)
    return applicable, raw, source


def tag_models_c2(section, body, cfg, stats, context):
    """Document default -> "관련 모델:" line; no model-group split."""
    body, applicable, raw, source, _ = section_tags(section, body, cfg)
    return [{"lines": body, "applicable": applicable, "raw": raw, "source": source, "group": None}]


def tag_models_c3(section, body, cfg, stats, context):
    """c1 with parent inheritance for sections that have no "관련 모델:" line."""
    inherited = context.setdefault("inherited", {})
    return tag_models_c1(section, body, cfg, stats, context, inherited=inherited)


def tag_models_c1(section, body, cfg, stats, context=None, inherited=None):
    """Return parts: dicts with lines, applicable/raw models and model_source."""
    known = set(cfg["targets"]) | set(cfg["out_of_scope"])
    body, applicable, raw, source, related_line = section_tags(section, body, cfg)
    if inherited is not None:
        applicable, raw, source = inherit_tags(section, (applicable, raw, source), inherited, stats)

    # ">>" table of contents at the top of the section; entries with model codes are model groups.
    entries, i = [], 0
    while i < len(body):
        if body[i].text.strip().startswith(">>"):
            text, end = join_slash_lines(body, i)
            entries.append((i, end, text[2:].strip()))
            i = end
        else:
            i += 1
    groups = [(start, end, text) for start, end, text in entries if MODEL.search(text)]
    if not groups or not applicable:
        return [{"lines": body, "applicable": applicable, "raw": raw, "source": source, "group": None}]

    search_from = max(end for _, end, _ in groups)
    headings, cursor = [], search_from
    for _, _, text in groups:
        found = find_heading(body, cursor, ns(text)) or find_heading(body, search_from, ns(text))
        if not found:
            section.warnings.append(f"model group heading not found in body: {text}")
            continue
        headings.append((found[0], found[1], text))
        cursor = found[1]
    headings = sorted({h[0]: h for h in headings}.values())
    if not headings:
        stats["group_heading_missing_sections"] += 1
        return [{"lines": body, "applicable": applicable, "raw": raw, "source": source, "group": None}]

    skip = {i for start, end, _ in groups for i in range(start, end)}
    preamble = [line for i, line in enumerate(body[: headings[0][0]]) if i not in skip and line is not related_line]
    parts = []
    for n, (start, _, text) in enumerate(headings):
        stop = headings[n + 1][0] if n + 1 < len(headings) else len(body)
        group_raw = codes(text)
        for code in group_raw:
            if code not in known:
                section.warnings.append(f"unknown model code {code}")
        parts.append({
            "lines": preamble + body[start:stop],
            "first_page": body[start].page,
            "applicable": narrow(group_raw, applicable),
            "raw": group_raw,
            "source": "group_heading",
            "group": n + 1,
        })
    return parts


MODEL_RULES = {"c1": tag_models_c1, "c2": tag_models_c2, "c3": tag_models_c3}


# --------------------------------------------------------------------------- cleaning (d2) and tables (e1)


def should_join(previous, current):
    a, b = previous.text.rstrip(), current.text.strip()
    if not a or not b or not (is_hangul(a[-1]) and is_hangul(b[0])) or LIST_START.match(b):
        return False
    if previous.role in HEADING_ROLES or current.role in HEADING_ROLES:
        return False  # pymupdf_blocks: a heading is never part of a wrapped body line
    unbalanced = a.count("(") > a.count(")") or a.count("[") > a.count("]")
    return previous.full or unbalanced


def clean_d1(lines):
    """Minimal cleaning: blanks out, strip, NFC. No line merge, no figure-number removal."""
    return [replace(line, text=nfc(line.text.strip())) for line in lines if line.text.strip()]


def clean_d2(lines):
    # pymupdf_blocks marks single callout numbers by font/image; the run rule below covers the rest
    lines = [line for line in lines if line.text.strip() and line.role != "figure"]

    kept, i = [], 0  # figure callouts: runs of lines holding only a 1-2 digit number
    while i < len(lines):
        j = i
        while j < len(lines) and FIGURE_NUMBER.match(lines[j].text):
            j += 1
        if j - i >= 2:
            i = j
            continue
        kept.extend(lines[i : max(j, i + 1)])
        i = max(j, i + 1)

    # a single callout number right after the line that refers to it: "...커버(1)를 엽니다." + "1".
    # Footnote digits inside a line ("첫 복사본 출력 시간 1") never stand alone, so they stay.
    kept = [line for n, line in enumerate(kept)
            if not (n and FIGURE_NUMBER.match(line.text)
                    and f"({line.text.strip()})" in kept[n - 1].text)]

    bullets = []  # "•" alone on a line belongs to the next line
    for line in kept:
        if bullets and bullets[-1].text.strip() == "•":
            # a bulleted item (often a bold link list) is a list entry, never a heading
            role = "body" if line.role in HEADING_ROLES else line.role
            bullets[-1] = replace(line, text="• " + line.text.strip(), role=role)
        else:
            bullets.append(line)

    merged = []  # lines broken in the middle of a word
    for line in bullets:
        if merged and should_join(merged[-1], line):
            previous = merged[-1]
            merged[-1] = replace(line, text=previous.text.rstrip() + line.text.strip(), page=previous.page)
        else:
            merged.append(line)
    return [replace(line, text=nfc(line.text.strip())) for line in merged]


def tables_e1(lines):
    return lines


def tables_markdown(lines):
    """e2/e3: replace the lines of each detected table by one line holding its Markdown table.

    The table appears where its first line was. A table cut by a model-group split appears in
    every part that holds some of its lines.
    """
    out, seen = [], set()
    for line in lines:
        if line.table is None:
            out.append(line)
            continue
        key, markdown = line.table[:2]
        if key not in seen:
            seen.add(key)
            # the first table line may be a callout-sized digit (role "figure"); the table itself is
            # body text, otherwise clean_d2 would drop the whole table with that role
            role = None if line.role is None else "body"
            out.append(replace(line, text=markdown, full=False, table=None, role=role))
    return out


# --------------------------------------------------------------------------- tables across pages (--merge-page-tables)

PAGE_EDGE = 0.2  # previous table ends in the bottom 20 % of its page, next one starts in the top 20 %
PATH_LINE = re.compile(r"^\s*(?:Home\s*>|>(?!>))")


def cell_key(text):
    """Letters and digits only, for comparing a repeated header/label (spaces and hyphens differ by page)."""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", nfc(text or ""))


def grid_rows(header, rows):
    """All rows of a table grid; a non-blank header counts as a row (it is often the first data row)."""
    return ([list(header)] if any(header) else []) + [list(row) for row in rows]


def carried_last_row(header, rows):
    """Last row, blank (merged) cells filled with the last non-blank value above them in the same column."""
    every = grid_rows(header, rows)
    out = []
    for c in range(len(header)):
        out.append(next((row[c] for row in reversed(every) if c < len(row) and row[c]), ""))
    return out


def open_cell(cell):
    """A cell cut by the page break: ends with "/" or leaves "(" open."""
    cell = re.sub(r"[\s,\-]+$", "", cell or "")
    return cell.endswith("/") or cell.count("(") > cell.count(")")


def join_cell(before, after):
    """Continue a cut cell; a model list "A/ B/" + "C/ D)" becomes "A/B/C/D)"."""
    before, after = before.rstrip(), after.strip()
    text = before + ("" if before.endswith("/") else " ") + after
    return re.sub(r"/\s+(?=\S)", "/", text)


def merge_grids(a_header, a_rows, b_header, b_rows):
    """Merge table B (top of page p+1) into table A (bottom of page p), or explain why not.

    Returns ((header, rows, detail), None) or (None, reason).
    1. same column count
    2. B's first row repeats A's header row - or A's first row when the header was left blank - (dropped),
       or its first cell repeats the label carried down
       A's first column (the label of a merged cell cut by the page; shown blank like the other rows)
    3. a cell of A's carried last row that ends with "/" or leaves "(" open is continued by the same column
       of B's first data row: one row with the joined cell and B's other cells
    """
    if len(a_header) != len(b_header):
        return None, "columns"
    b_all = grid_rows(b_header, b_rows)
    if not b_all:
        return None, "empty"
    first, carried = b_all[0], carried_last_row(a_header, a_rows)
    a_all = grid_rows(a_header, a_rows)
    # A's header row; when table_markdown left the header blank (a long or empty cell), A's first row
    header_key = cell_key("".join(a_all[0])) if a_all else ""
    if header_key and cell_key("".join(first)) == header_key:
        rule, data = "header", b_all[1:]
    elif first[0] and cell_key(first[0]) and cell_key(first[0]) == cell_key(carried[0]):
        rule, data = "first_cell", [[""] + first[1:]] + b_all[1:]
    else:
        return None, "no_repeat"
    joined = 0
    cut = [c for c, cell in enumerate(carried) if open_cell(cell)]
    if cut:
        if not data:
            return None, "open_cell_no_next_row"
        row = list(data[0])
        for c in cut:
            if not row[c]:
                return None, "open_cell_next_blank"
            row[c] = join_cell(carried[c], row[c])
            if row[c].count("(") > row[c].count(")"):
                return None, "open_cell_still_open"
        data, joined = [row] + data[1:], 1
    detail = {"rule": rule, "header_rows_dropped": int(rule == "header"), "rows_joined": joined}
    return (list(a_header), [list(r) for r in a_rows] + data, detail), None


def at_page_bottom(info, others):
    """Table ends in the bottom band of its page and no other line of the block lies below it."""
    bottom = info.bbox[3]
    return (bottom >= info.height * (1 - PAGE_EDGE)
            and not any(line.page == info.page and line.y0 >= bottom - 1 for line in others))


def at_page_top(info, others):
    """Table starts in the top band of its page and only Home path lines lie above it."""
    top = info.bbox[1]
    return (top <= info.height * PAGE_EDGE
            and not any(line.page == info.page and line.y1 <= top + 1 and not PATH_LINE.match(line.text)
                        for line in others))


def tables_markdown_merged(lines, stats, log=None):
    """e2 + --merge-page-tables: like tables_markdown, but the last table on page p and the first table on
    page p+1 of the same block become one table (merge_grids) when they sit at the page edges.

    The merged table appears where the first part was; the lines of the later parts are dropped.
    Returns (lines, merges) where merges lists the page range of every merged table. Every page boundary
    that was looked at is appended to `log` as (page, "merged:<rule>" or "skipped:<reason>").
    """
    log = [] if log is None else log
    tables, order = {}, []
    for line in lines:
        if line.table is not None:
            key = line.table[0]
            if key not in tables:
                tables[key] = {"info": line.table[2], "markdown": line.table[1], "lines": set()}
                order.append(key)
            tables[key]["lines"].add(id(line))
    by_page = defaultdict(list)
    for key in order:
        by_page[key[0]].append(key)

    head_of, merged = {}, {}  # later part -> first part; first part -> merged state
    for page in sorted(by_page):
        if page + 1 not in by_page:
            continue
        a_key = max(by_page[page], key=lambda k: (tables[k]["info"].bbox[3], k))
        b_key = min(by_page[page + 1], key=lambda k: (tables[k]["info"].bbox[1], k))
        a, b = tables[a_key]["info"], tables[b_key]["info"]
        stats["page_tables_candidates"] += 1
        a_others = [line for line in lines if id(line) not in tables[a_key]["lines"]]
        b_others = [line for line in lines if id(line) not in tables[b_key]["lines"]]
        if not (at_page_bottom(a, a_others) and at_page_top(b, b_others)):
            stats["page_tables_skipped_position"] += 1
            log.append((page, "skipped:position"))
            continue
        head = head_of.get(a_key, a_key)
        state = merged.get(head) or {"header": a.header, "rows": a.rows, "pdf_page_start": a.page,
                                     "tables": 1, "header_rows_dropped": 0, "rows_joined": 0}
        result, reason = merge_grids(state["header"], state["rows"], b.header, b.rows)
        if result is None:
            stats[f"page_tables_skipped_{reason}"] += 1
            log.append((page, f"skipped:{reason}"))
            continue
        header, rows, detail = result
        merged[head] = {**state, "header": header, "rows": rows, "pdf_page_end": b.page,
                        "tables": state["tables"] + 1,
                        "header_rows_dropped": state["header_rows_dropped"] + detail["header_rows_dropped"],
                        "rows_joined": state["rows_joined"] + detail["rows_joined"]}
        head_of[b_key] = head
        stats["page_tables_merged"] += 1
        stats[f"page_tables_rule_{detail['rule']}"] += 1
        stats["page_tables_rows_joined"] += detail["rows_joined"]
        log.append((page, f"merged:{detail['rule']}" + ("+row_joined" if detail["rows_joined"] else "")))

    out, seen = [], set()
    for line in lines:
        if line.table is None:
            out.append(line)
            continue
        key = line.table[0]
        if key in head_of or key in seen:
            continue
        seen.add(key)
        markdown = render_markdown(merged[key]["header"], merged[key]["rows"]) if key in merged \
            else tables[key]["markdown"]
        role = None if line.role is None else "body"
        out.append(replace(line, text=markdown, full=False, table=None, role=role))
    merges = [{k: merged[key][k] for k in ("pdf_page_start", "pdf_page_end", "tables",
                                           "header_rows_dropped", "rows_joined")}
              for key in order if key in merged]
    return out, merges


NOTICE_LABELS = {"중요", "참고", "경고", "주의"}
HANGUL = re.compile(r"[가-힣]")
ALPHABET = "abcdefghijklmnopqrstuvwxyz"


def join_heading_lines(lines):
    """pymupdf_blocks: a heading ending with "/" continues on the next heading line.

    Model-group headings wrap as "DCP-T530DW/…/DCP-T735DW/" + "DCP-T830DW/DCP-T835DW"; menu
    names do the same ("[SSL/" + "TLS]"). The pair becomes one heading line (also in the text).
    """
    out = []
    for line in lines:
        previous = out[-1] if out else None
        if (previous is not None and previous.role in HEADING_ROLES and line.role in HEADING_ROLES
                and previous.text.rstrip().endswith("/")):
            out[-1] = replace(previous, text=previous.text.rstrip() + line.text.strip())
        else:
            out.append(line)
    return out


def alphabet_run(word):
    """'ABCDEFGH', 'efghijk', 'A': consecutive letters of one case (callout letters in a figure)."""
    return word.isascii() and word.isalpha() and (word.islower() or word.isupper()) \
        and word.lower() in ALPHABET


def is_heading(text):
    """Heading lines worth listing: no notice labels, no letters/digits printed inside figures."""
    text = text.strip()
    if text in NOTICE_LABELS:
        return False
    if HANGUL.search(text):
        return True
    compact = re.sub(r"\s+", "", text)
    if len(compact) <= 3 or re.fullmatch(r"[\d\s]+", text):
        return False  # "a", "2 1", "0 1 2 3 4", "Max"
    return not all(alphabet_run(word) for word in text.split())  # "ABCDEFGH", "abc efghijk"


CLEANERS = {"d1": clean_d1, "d2": clean_d2}
TABLE_RULES = {"e1": tables_e1, "e2": tables_markdown, "e3": tables_markdown}


# --------------------------------------------------------------------------- pipeline


def parse_document(doc_id, path, cfg, args):
    stats = Counter()
    targeted_fallback = (TARGETED_TABLE_FALLBACK_PAGES.get(doc_id, frozenset())
                         if args.tables == "e2" else None)
    use_fallback = args.tables == "e3" or bool(targeted_fallback)
    tables = (TableDetector(path, fallback=use_fallback, workers=args.table_workers,
                            fallback_pages=targeted_fallback)
              if args.tables in ("e2", "e3") else None)
    pages, toc = EXTRACTORS[args.extractor](path, cfg["page_offset"], stats, tables=tables)
    stats["pages"] = len(pages)
    merge_tables = args.merge_page_tables and args.tables == "e2"
    blocks, excluded, warnings, context = [], [], [], {}
    for section in split_sections(pages, toc, stats):
        if section.path[0] == CONTENTS:
            # "Home > 목차": the manual's own link list, not body text
            stats["contents_pages"] += 1
            excluded.append({
                "block_id": f"{doc_id}#s{section.number:04d}", "document_id": doc_id,
                "section_path": section.path, "title": section.title,
                "pdf_page_start": section.home_page, "pdf_page_end": section.home_page,
                "printed_page_start": section.home_page - cfg["page_offset"],
                "applicable_models": [], "raw_models": [], "model_source": None, "reason": "contents page",
            })
            continue
        body, related = split_related(section.body)
        parts = MODEL_RULES[args.models](section, body, cfg, stats, context)
        base_id = f"{doc_id}#s{section.number:04d}"
        for part in parts:
            block_id = base_id if part["group"] is None else f"{base_id}-g{part['group']}"
            page_start = part.get("first_page", section.home_page)
            page_end = max([page_start] + [line.page for line in part["lines"]])
            meta = {
                "block_id": block_id,
                "document_id": doc_id,
                "section_path": section.path,
                "title": section.title,
                "pdf_page_start": page_start,
                "pdf_page_end": page_end,
                "printed_page_start": page_start - cfg["page_offset"],
                "applicable_models": part["applicable"],
                "raw_models": part["raw"],
                "model_source": part["source"],
            }
            if not part["applicable"]:
                excluded.append({**meta, "reason": "no target model"})
                continue
            merges = []
            if merge_tables:
                log = []
                table_lines, merges = tables_markdown_merged(part["lines"], stats, log)
                stats.setdefault("page_tables_log", []).extend(
                    f"{block_id} p{page}->p{page + 1} {result}" for page, result in log)
            else:
                table_lines = TABLE_RULES[args.tables](part["lines"])
            lines = CLEANERS[args.clean](table_lines)
            if args.extractor == "pymupdf_blocks":
                lines = join_heading_lines(lines)
            text = "\n".join([section.title] + [line.text for line in lines])
            block = {**meta, "text": nfc(text), "related_sections": [nfc(item) for item in related]}
            if merges:
                # pages each merged table spans; the block's own page range is unchanged
                block["merged_tables"] = merges
                stats["blocks_with_merged_tables"] += 1
            if args.extractor == "pymupdf_blocks":
                heads = [line.text for line in lines if line.role in HEADING_ROLES]
                block["headings"] = [h for h in heads if is_heading(h)]
                stats["headings_raw"] += len(heads)
                stats["headings_kept"] += len(block["headings"])
            blocks.append(block)
        warnings.extend(f"{base_id} {section.title}: {warning}" for warning in section.warnings)
    return blocks, excluded, warnings, stats


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Split the Brother manuals into section blocks.")
    parser.add_argument("--extractor", choices=sorted(EXTRACTORS), default="pymupdf_blocks")
    parser.add_argument("--models", choices=sorted(MODEL_RULES), default="c1")
    parser.add_argument("--clean", choices=sorted(CLEANERS), default="d2")
    parser.add_argument("--tables", choices=sorted(TABLE_RULES), default="e1")
    parser.add_argument("--table-workers", type=int, default=min(8, os.cpu_count() or 1),
                        help="processes for pymupdf table detection (e2/e3); results do not depend on it")
    parser.add_argument("--merge-page-tables", action="store_true",
                        help="e2 only: join a table continued on the next page into one table")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    args = parse_args(argv)
    if args.tables == "e3":
        try:
            import pdfplumber  # noqa: F401
        except ImportError:
            print("e3 skipped: pdfplumber is not installed in this environment "
                  "(pip install pdfplumber, then run --tables e3 again). Nothing was written.")
            return 2
    if args.merge_page_tables and args.tables != "e2":
        print(f"note: --merge-page-tables works with --tables e2 only; ignored for --tables {args.tables}")
    all_blocks, all_excluded = [], []
    for doc_id, cfg in DOCUMENTS.items():
        blocks, excluded, warnings, stats = parse_document(doc_id, args.data_dir / f"{doc_id}.pdf", cfg, args)
        all_blocks += blocks
        all_excluded += excluded
        ref = cfg["reference"]
        sources = Counter(block["model_source"] for block in blocks)
        print(f"== {doc_id} ({stats['pages']} pages)")
        contents = stats["contents_pages"]
        print(f"  Home pages          {stats['home_pages']:>4}  (ref {ref['home_pages']}; "
              f"{stats['home_pages'] - contents} without the {contents} '목차' pages)")
        print(f"  '관련 모델:' pages   {stats['related_model_pages']:>4}  (ref {ref['related_model_pages']})")
        print(f"  sections            {stats['sections']:>4}  (ref ~{ref['sections']}; "
              f"{stats['sections'] - contents} body sections)")
        print(f"  TOC entries {stats['toc_entries']}, unused {stats['toc_unused']}, title fallback {stats['toc_fallback']}")
        print(f"  page number lines removed {stats['page_number_lines_removed']}, mismatched {stats['page_number_mismatch']}")
        no_model = [e for e in excluded if e["reason"] == "no target model"]
        print(f"  blocks {len(blocks)}, excluded {len(excluded)} ("
              f"'목차' pages {contents}, no target model: whole sections "
              f"{sum(1 for e in no_model if '-g' not in e['block_id'])}, "
              f"model-group parts {sum(1 for e in no_model if '-g' in e['block_id'])})")
        print("  model_source " + ", ".join(f"{k} {sources.get(k, 0)}"
                                             for k in ("default", "related_models", "group_heading", "inherited")))
        if args.extractor == "pymupdf_blocks":
            print(f"  roles (body size {stats['body_font_size']}): "
                  + ", ".join(f"{k} {stats['role_' + k]}" for k in ("title", "heading", "figure", "body")))
            print(f"  headings listed {stats['headings_kept']} of {stats['headings_raw']} heading lines "
                  "(notice labels and figure letters/digits left out)")
        if args.extractor == "pypdf" and stats["pypdf_error_pages"]:
            print(f"  pypdf extract_text errors on {stats['pypdf_error_pages']} pages")
        if args.models == "c3":
            print(f"  sections inheriting a parent's tags {stats['inherited_sections']}")
        if args.tables in ("e2", "e3"):
            markdown_blocks = sum(1 for block in blocks if "\n| --- |" in block["text"])
            print(f"  tables: pymupdf {stats['tables_pymupdf']} on {stats['table_pages_pymupdf']} pages, "
                  f"used {stats['tables_used']} ({stats['table_lines_replaced']} lines replaced), "
                  f"blocks with a Markdown table {markdown_blocks}")
            print(f"  tables rejected: shape {stats['tables_rejected_shape']}, page frame {stats['tables_rejected_home']}, "
                  f"no lines {stats['tables_rejected_empty']}, find_tables errors {stats['tables_error_pages']}")
            if args.merge_page_tables and args.tables == "e2":
                skipped = sorted((k[len("page_tables_skipped_"):], v) for k, v in stats.items()
                                 if k.startswith("page_tables_skipped_"))
                print(f"  tables across pages: candidates {stats['page_tables_candidates']}, "
                      f"merged {stats['page_tables_merged']} (repeated header {stats['page_tables_rule_header']}, "
                      f"repeated first cell {stats['page_tables_rule_first_cell']}; "
                      f"rows joined {stats['page_tables_rows_joined']}) in {stats['blocks_with_merged_tables']} blocks; "
                      "skipped " + (", ".join(f"{k} {v}" for k, v in skipped) or "0"))
                for entry in stats.get("page_tables_log", []):
                    if " skipped:" in entry or "row_joined" in entry:
                        print(f"    {entry}")
            if args.tables == "e3" or stats["fallback_pages_tried"]:
                print(f"  pdfplumber fallback: table-like pages {stats['table_like_pages']}, "
                      f"tried {stats['fallback_pages_tried']} (no pymupdf table), "
                      f"found lines {stats['fallback_found_lines']} / text {stats['fallback_found_text']}, "
                      f"tables {stats['tables_pdfplumber']}")
        for warning in warnings:
            print(f"  ! {warning}")
        quiet = [b for b in blocks + excluded if "소음" in b["title"]]
        for block in quiet:
            state = "excluded" if block in excluded else "block"
            print(f"  [소음] {block['block_id']} p{block['pdf_page_start']}-{block['pdf_page_end']} "
                  f"{block['model_source']} {block['applicable_models']} ({state}) {block['title']}")

    write_jsonl(args.out, all_blocks)
    excluded_path = args.out.with_name(f"{args.out.stem}_excluded.jsonl")
    write_jsonl(excluded_path, all_excluded)
    print(f"wrote {len(all_blocks)} blocks to {args.out}")
    print(f"wrote {len(all_excluded)} excluded entries to {excluded_path}")


if __name__ == "__main__":
    sys.exit(main())
