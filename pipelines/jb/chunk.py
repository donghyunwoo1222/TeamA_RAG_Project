"""Turn section blocks (blocks.jsonl) into retrieval chunks (chunks_{strategy}.jsonl).

Usage (repository root):
    .\\.venv\\Scripts\\python.exe -m pipelines.jb.chunk                 # default Dp (D′) -> artifacts/chunks.jsonl
    .\\.venv\\Scripts\\python.exe -m pipelines.jb.chunk --strategy B    # -> artifacts/chunks_B.jsonl

Options (defaults first):
    --blocks       artifacts/blocks.jsonl       stage-1 blocks
    --tables-from  artifacts/blocks_e2.jsonl    blocks whose e2 text holds a Markdown table take
    (alias --tables-blocks)                     their text from here (same block_id); "" disables.
                                                artifacts/blocks_e2m.jsonl (parse.py --merge-page-tables)
                                                has the tables split across pages joined into one; the
                                                blocks also take its "merged_tables". A record of such a
                                                table stays in one piece across the page break: a row
                                                whose cut cell was joined with the next page's row is the
                                                rest of the record above it, not a new record, and the
                                                piece gets the pages the row spans (mark_joined_rows).
                                                Page breaks are never a cut point; records over budget are
                                                cut by the usual rules. e.g.
          --strategy Dp --tables-blocks pipelines/jb/artifacts/blocks_e2m.jsonl --out pipelines/jb/artifacts/chunks_Dpm.jsonl
          --strategy B  --tables-blocks pipelines/jb/artifacts/blocks_e2m.jsonl --out pipelines/jb/artifacts/chunks_Bm.jsonl
    --strategy     (omitted) Dp (D′), written to artifacts/chunks.jsonl (stage-3 Step-4 default)
                   A   one block = one chunk (whole); blocks over --max-tokens are cut at
                       paragraph (line) boundaries and every later piece starts with the section
                       title (paragraph)
                   B   structural split: units up to --target-tokens stay whole; larger ones are cut
                       by headings -> numbered steps -> table rows (error tables: one record per
                       chunk) -> paragraphs with ~12% overlap, stopping as soon as a piece fits.
                       Each piece starts with "절 제목 > 소제목"; table pieces repeat the header row.
                       Split pieces get the PDF pages of their own lines (read from data/*.pdf)
                   D   small chunks + parent expansion: every B chunk (built with the same options,
                       same chunk_ids as chunks_B.jsonl) up to --small-max tokens is one small chunk;
                       larger ones are cut to ~--small-tokens with B's order (steps -> table rows
                       with the header repeated -> lines / sentences). split_method "small",
                       parent_chunk_id = the B chunk; metadata inherited, pages narrowed to the
                       piece's own lines. The output holds only small chunks (parents: chunks_B)
    --max-tokens   2048
    --target-tokens 800   used by B/D (D: size of the parent B chunks)
    --small-tokens 300    D
    --small-max    400    D
    --page-range   pages of a split piece: piece (its own lines; default for B) | block (the whole
                   block range; default for A, so chunks_A.jsonl is unchanged)
    --no-glue-fallout     B: do not join plain lines between two tables to the record before them
    --out          artifacts/chunks.jsonl without --strategy, else artifacts/chunks_{strategy}.jsonl; excluded blocks go to <out stem>_excluded.jsonl

Shared rules (docs/jb-stage2-chunking-tasks.md sections 3-4), reused by every strategy:
    prepare_units()   short blocks (< 70 chars): outline-only pages (title + "•" list) are excluded,
                      others are merged into the next block of the same document with the same
                      applicable_models (merged); never across different tags
    embed_header()    "[document_id > section > path]" (no model codes)
    count_tokens()    tiktoken cl100k_base, else round(chars * 0.71)
    assign_chunk_ids() {document_id}#p{pdf_page_start}#{nn}, nn from 01 in document order per start page
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "pipelines" / "jb" / "artifacts"
DEFAULT_BLOCKS = ARTIFACTS / "blocks.jsonl"
DEFAULT_TABLES = ARTIFACTS / "blocks_e2.jsonl"
SOURCES_CSV = ROOT / "data" / "sources.csv"

DATASET_VERSION = "BROTHER10-PUBLIC-v1"
DOCUMENT_TYPE = "manual"
# Used when data/sources.csv is missing (columns: document_id, source_url, version, collected_at).
# collected_at: the PDFs were downloaded and checked against the official SHA-256 on 2026-11-20.
SOURCES = {
    "MAN-INKJET-CVT830": {
        "source_url": "https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpt830dw/kor/PDF/PDF.pdf",
        "version": "KOR 버전 0",
        "collected_at": "2026-11-20",
    },
    "MAN-LASER-CVL2508": {
        "source_url": "https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpl2508dw/kor/PDF/PDF.pdf",
        "version": "KOR 버전 0",
        "collected_at": "2026-11-20",
    },
}

STRATEGIES = ("A", "B", "D", "Dp")  # Dp = D′: D with the table-split fixes (split_parent_d)
# Stage-3 Step-4 default (artifacts/stage3_step4_summary.md): D′ (Dp), small chunks for search + B
# parents for answers. Hybrid MRR D 0.766 / D′ 0.755 / B 0.738: B not ahead, D vs D′ within 0.02, and
# the fixed tie rule (docs/jb-stage3-retrieval-tasks.md section 3, B -> D′ -> D) picks D′.
DEFAULT_STRATEGY = "Dp"
DEFAULT_OUT = ARTIFACTS / "chunks.jsonl"
SPLIT_METHODS = ("whole", "merged", "heading", "step", "table_row", "error_row", "paragraph", "small")
SHORT_CHARS = 70
TOKEN_RATIO = 0.71
TABLE_SEPARATOR = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$", re.M)
OUTLINE_LINE = re.compile(r"^\s*(?:•|관련\s*모델\s*:)")
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
MODEL_GROUP_LINE = re.compile(r"^\s*(?:DCP|MFC|HL)-[A-Z0-9]+(?:\s*/\s*(?:DCP|MFC|HL)-[A-Z0-9]+)*\s*$", re.ASCII | re.I)
SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)")

CHUNK_FIELDS = (
    "chunk_id", "strategy", "document_id", "document_type", "source_url", "version", "collected_at",
    "dataset_version", "block_id", "merged_block_ids", "parent_chunk_id", "section_path", "title",
    "pdf_page_start", "pdf_page_end", "printed_page_start", "applicable_models", "raw_models",
    "model_source", "split_method", "part_index", "part_count", "text", "embed_text", "tokens",
    "related_sections",
)


# ---------------------------------------------------------------- tokens

try:
    import tiktoken

    _ENCODING = tiktoken.get_encoding("cl100k_base")
    TOKEN_METHOD = "tiktoken cl100k_base"
except Exception:  # not installed, or the encoding file cannot be fetched
    _ENCODING = None
    TOKEN_METHOD = f"approximate: round(chars * {TOKEN_RATIO}) (tiktoken unavailable)"


def count_tokens(text):
    if _ENCODING is not None:
        return len(_ENCODING.encode(text))
    return round(len(text) * TOKEN_RATIO)


# ---------------------------------------------------------------- input

def read_jsonl(path):
    with open(path, encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load_sources():
    if not SOURCES_CSV.exists():
        return SOURCES
    import csv

    with open(SOURCES_CSV, encoding="utf-8-sig", newline="") as stream:
        rows = {row["document_id"]: row for row in csv.DictReader(stream)}
    return {doc: {key: rows.get(doc, {}).get(key) or SOURCES[doc][key] for key in SOURCES[doc]} for doc in SOURCES}


def has_table(text):
    return bool(TABLE_SEPARATOR.search(text))


def load_blocks(blocks_path, tables_path=None):
    """Blocks in file order; a block whose --tables-from text has a Markdown table takes that text,
    and its "merged_tables" (tables joined across pages by parse.py --merge-page-tables) with it."""
    blocks = read_jsonl(blocks_path)
    tables = {}
    if tables_path:
        tables = {block["block_id"]: block for block in read_jsonl(tables_path) if has_table(block["text"])}
    for block in blocks:
        block["text_source"] = "tables" if block["block_id"] in tables else "blocks"
        if block["block_id"] in tables:
            block["text"] = tables[block["block_id"]]["text"]
            if tables[block["block_id"]].get("merged_tables"):
                block["merged_tables"] = tables[block["block_id"]]["merged_tables"]
    return blocks, len(tables)


# ---------------------------------------------------------------- shared rules

def is_outline_only(block):
    """Title line followed only by "•" sub-section links (and an optional "관련 모델:" line)."""
    lines = [line for line in block["text"].split("\n")[1:] if line.strip()]
    return bool(lines) and all(OUTLINE_LINE.match(line) for line in lines)


def prepare_units(blocks, short_chars=SHORT_CHARS):
    """Apply the short-block rule. Returns (units, excluded).

    A unit is a list of blocks that become one chunk source: usually one block, or a run of short
    content blocks followed by the block they are merged into (same document, same applicable_models).
    """
    units, excluded, pending = [], [], []
    for block in blocks:
        if pending and (block["document_id"] != pending[0]["document_id"]
                        or block["applicable_models"] != pending[0]["applicable_models"]):
            units.extend([item] for item in pending)  # different tags: keep them as they are
            pending = []
        if len(block["text"]) < short_chars:
            if is_outline_only(block):
                excluded.append(excluded_record(block, f"short outline page (< {short_chars} chars, sub-section list only)"))
                continue
            pending.append(block)
            continue
        units.append(pending + [block])
        pending = []
    units.extend([item] for item in pending)
    return units, excluded


def excluded_record(block, reason):
    keep = ("block_id", "document_id", "section_path", "title", "pdf_page_start", "pdf_page_end", "applicable_models")
    record = {key: block[key] for key in keep}
    record["chars"] = len(block["text"])
    record["text"] = block["text"]
    record["reason"] = reason
    return record


def embed_header(document_id, section_path):
    parts = [document_id] + [part for part in section_path if not MODEL.search(part)]
    return "[" + " > ".join(parts) + "]"


def embed_text(document_id, section_path, text):
    return embed_header(document_id, section_path) + "\n" + text


def piece_prefix(block):
    """Repeated at the top of later pieces: the section title, plus the model-group line of a -g block."""
    lines = block["text"].split("\n")
    prefix = [block["title"]]
    if re.search(r"-g\d+$", block["block_id"]) and len(lines) > 1 and MODEL_GROUP_LINE.match(lines[1]):
        prefix.append(lines[1].strip())
    return "\n".join(prefix)


def split_long_line(line, budget, fix=False):
    """A single line over budget: cut at sentence ends, then by characters.

    fix (strategy Dp): a Markdown table row is first cut at its "•" items (split_table_row)."""
    if count_tokens(line) <= budget:
        return [line]
    if fix and TABLE_LINE.match(line):
        rows = split_table_row(line, budget)
        if rows:
            return rows
    sentences = [part for part in SENTENCE_END.split(line) if part]
    if len(sentences) > 1:
        return pack(sentences, budget, joiner=" ")
    size = max(1, int(budget / TOKEN_RATIO) - 1)
    while True:
        parts = [line[i : i + size] for i in range(0, len(line), size)]
        if all(count_tokens(part) <= budget for part in parts):
            return parts
        size = max(1, int(size * 0.9))


BULLET_SPLIT = re.compile(r"\s*(?=•)")


def split_table_row(line, budget):
    """Strategy Dp: a table row over budget -> rows cut at the "•" items of its cell with the most
    items. Every row keeps all the other cells (the row head in the first cell, and the values
    after the cut cell that apply to every item). None when the row has no such cell or one item
    alone is still over budget (the caller then falls back to sentences / characters)."""
    row = cells(line)
    counts = [cell.count("•") for cell in row]
    if not row or max(counts) < 2:
        return None
    column = counts.index(max(counts))
    parts = [part.strip() for part in BULLET_SPLIT.split(row[column]) if part.strip()]
    lead = [] if parts[0].startswith("•") else [parts.pop(0)]  # text before the first item stays

    def render_row(items):
        return "| " + " | ".join(row[:column] + [" ".join(lead + items)] + row[column + 1:]) + " |"

    out, current = [], []
    for item in parts:
        if current and count_tokens(render_row(current + [item])) > budget:
            out.append(render_row(current))
            current = []
        current.append(item)
    out.append(render_row(current))
    if len(out) < 2 or any(count_tokens(text) > budget for text in out):
        return None
    return out


def pack(items, budget, joiner="\n"):
    """Greedy packing into roughly equal pieces, each at most `budget` tokens.

    If line lengths force an extra piece, retry with one more equal-sized target so the last
    piece is not a tiny tail.
    """
    total = count_tokens(joiner.join(items))
    pieces_needed = max(1, math.ceil(total / budget))
    while True:
        pieces = _pack_to(items, budget, math.ceil(total / pieces_needed), joiner)
        if len(pieces) <= pieces_needed:
            return pieces
        pieces_needed = len(pieces)


def _pack_to(items, budget, target, joiner):
    pieces, current = [], []
    for item in items:
        for part in split_long_line(item, budget):
            candidate = joiner.join(current + [part])
            if current and (count_tokens(candidate) > budget or count_tokens(joiner.join(current)) >= target):
                pieces.append(joiner.join(current))
                current = []
            current.append(part)
    if current:
        pieces.append(joiner.join(current))
    return pieces


def split_paragraphs(block, text, max_tokens):
    """Cut text at line boundaries so that prefix + piece (and its embed header) fit in max_tokens."""
    prefix = piece_prefix(block)
    header = embed_header(block["document_id"], block["section_path"])
    budget = max_tokens - count_tokens(header + "\n" + prefix + "\n") - 2
    lines = [line for line in text.split("\n") if line.strip()]
    pieces = pack(lines, budget)
    return [piece if index == 0 else prefix + "\n" + piece for index, piece in enumerate(pieces)]


def make_chunk(strategy, unit, text, split_method, part_index, part_count, sources, parent_chunk_id=None):
    main = unit[-1]
    meta = sources[main["document_id"]]
    return {
        "chunk_id": None,
        "strategy": strategy,
        "document_id": main["document_id"],
        "document_type": DOCUMENT_TYPE,
        "source_url": meta["source_url"],
        "version": meta["version"],
        "collected_at": meta["collected_at"],
        "dataset_version": DATASET_VERSION,
        "block_id": main["block_id"],
        "merged_block_ids": [block["block_id"] for block in unit] if len(unit) > 1 else [],
        "parent_chunk_id": parent_chunk_id,
        "section_path": main["section_path"],
        "title": main["title"],
        "pdf_page_start": min(block["pdf_page_start"] for block in unit),
        "pdf_page_end": max(block["pdf_page_end"] for block in unit),
        "printed_page_start": unit[0]["printed_page_start"],
        "applicable_models": main["applicable_models"],
        "raw_models": sorted({model for block in unit for model in block["raw_models"]}),
        "model_source": main["model_source"],
        "split_method": split_method,
        "part_index": part_index,
        "part_count": part_count,
        "text": text,
        "embed_text": embed_text(main["document_id"], main["section_path"], text),
        "tokens": count_tokens(text),
        "related_sections": [section for block in unit for section in block["related_sections"]],
    }


def assign_chunk_ids(chunks):
    """{document_id}#p{pdf_page_start}#{nn}; nn counts from 01 per start page in document order."""
    seen = {}
    for chunk in chunks:
        key = (chunk["document_id"], chunk["pdf_page_start"])
        seen[key] = seen.get(key, 0) + 1
        chunk["_n"] = seen[key]
    for chunk in chunks:
        width = max(2, len(str(seen[(chunk["document_id"], chunk["pdf_page_start"])])))
        chunk["chunk_id"] = f"{chunk['document_id']}#p{chunk['pdf_page_start']}#{chunk.pop('_n'):0{width}d}"
    return chunks


# ---------------------------------------------------------------- strategies

def chunk_a(units, sources, max_tokens, target_tokens, page_range="block"):
    """page_range "block" (default, as in stage-2 step 2) or "piece" (diagnostic: split pieces get
    the pages of their own lines, like strategy B)."""
    mapper = PageMapper() if page_range == "piece" else None
    chunks = []
    for unit in units:
        text = "\n".join(block["text"] for block in unit)
        whole = "merged" if len(unit) > 1 else "whole"
        if count_tokens(embed_text(unit[-1]["document_id"], unit[-1]["section_path"], text)) <= max_tokens:
            chunks.append(make_chunk("A", unit, text, whole, 1, 1, sources))
            continue
        pieces = split_paragraphs(unit[-1], text, max_tokens)
        ranges = piece_pages(unit, pieces, mapper) if mapper else None
        for index, piece in enumerate(pieces, 1):
            chunk = make_chunk("A", unit, piece, "paragraph", index, len(pieces), sources)
            if ranges:
                set_pages(chunk, *ranges[index - 1])
            chunks.append(chunk)
    return chunks


def piece_pages(unit, pieces, mapper):
    """Pages of each text piece, found by walking the unit's mapped lines in order."""
    lines = [line for block in unit for line in mapper.map(block)]
    position, ranges = 0, []
    for piece in pieces:
        pages = []
        for text in piece.split("\n"):
            for index in range(position, len(lines)):
                if lines[index].text == text:
                    pages.extend(line_pages([lines[index]]))
                    position = index + 1
                    break
        start = min(pages) if pages else unit[-1]["pdf_page_start"]
        ranges.append((start, max(pages) if pages else start))
    return ranges


def set_pages(chunk, start, end):
    shift = start - chunk["pdf_page_start"]
    chunk["pdf_page_start"], chunk["pdf_page_end"] = start, end
    if chunk["printed_page_start"] is not None:
        chunk["printed_page_start"] += shift


# ---------------------------------------------------------------- strategy B: structural split
#
# A unit over --target-tokens is cut in this order, and a piece that fits stops there:
#   1. heading    the block's `headings` that stand on their own line ("절 제목 > 소제목" on top)
#   2. step       numbered steps ("1." / "a.") are never cut inside; model conditions go with their step
#   3. table_row  Markdown rows grouped by record (first cell + continuation rows), header repeated;
#      error_row  error-message tables ("오류 메시지 | 원인 | 조치"): one record = one chunk
#   4. paragraph  glued lines, ~12% overlap between pieces
# Every piece is narrowed to the PDF pages its own lines come from (see PageMapper).

STEP_LINE = re.compile(r"^\s*(?:\d{1,2}|[a-h])\.\s")
TABLE_LINE = re.compile(r"^\s*\|")
SEPARATOR_LINE = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")
MODEL_CONDITION = re.compile(r"^\s*(?:•\s*)?\(?\s*(?:(?:DCP|MFC|HL)-[A-Z0-9]+\s*/?\s*)+\)?\s*$", re.ASCII | re.I)
HANGUL = re.compile(r"[가-힣]")
MIN_SECTION_TOKENS = 60   # a smaller heading section / packed group joins its neighbour
MIN_INTRO_TOKENS = 150    # a smaller intro (text before the first heading) joins the first section
OVERLAP = 0.12
GLUE_MAX = 6


class Line:
    """A text line and the PDF page it comes from. A joined row of a table merged across pages
    (mark_joined_rows) starts on `page` and ends on `page_end`; it continues the record above it."""
    __slots__ = ("text", "page", "page_end", "joined")

    def __init__(self, text, page=None, page_end=None, joined=False):
        self.text = text
        self.page = page
        self.page_end = page_end
        self.joined = joined


class PartLine(Line):
    """Strategy Dp: a piece of a line cut because it is over budget; `source` is the original line."""
    __slots__ = ("source",)

    def __init__(self, text, page=None, source=None):
        super().__init__(text, page, source.page_end if source is not None else None,
                         source.joined if source is not None else False)
        self.source = source


def line_pages(lines):
    """Every page the lines lie on (a joined row adds its end page); copies without a page are skipped."""
    pages = []
    for line in lines:
        if line.page is not None:
            pages.append(line.page)
        if line.page_end is not None:
            pages.append(line.page_end)
    return pages


class PageMapper:
    """Map block lines to PDF pages by finding each line's text on the block's pages.

    Text is compared with whitespace, "|" and "•" removed. Lines are searched in order from the
    page of the previous line onward (the nearest page wins), table rows by their longest cell.
    Lines that are too short or not found take the page of the line before them.
    """

    def __init__(self, data_dir=ROOT / "data"):
        self.data_dir = Path(data_dir)
        self.pages = {}

    @staticmethod
    def norm(text):
        return re.sub(r"[\s|•]+", "", text)

    def page_text(self, document_id, number):
        if document_id not in self.pages:
            import pymupdf

            path = self.data_dir / f"{document_id}.pdf"
            if not path.exists():
                self.pages[document_id] = None
            else:
                with pymupdf.open(path) as pdf:
                    self.pages[document_id] = [self.norm(page.get_text()) for page in pdf]
        texts = self.pages[document_id]
        if texts is None or not 1 <= number <= len(texts):
            return None
        return texts[number - 1]

    def probe(self, line):
        if TABLE_LINE.match(line):
            if SEPARATOR_LINE.match(line):
                return ""
            cells = [self.norm(cell) for cell in line.strip().strip("|").split("|")]
            line = max(cells, key=len, default="")
            return line[:30]
        return self.norm(line)[:30]

    def map(self, block):
        start, end = block["pdf_page_start"], block["pdf_page_end"]
        texts = block["text"].split("\n")
        if start == end or self.page_text(block["document_id"], start) is None:
            return mark_joined_rows([Line(text, start) for text in texts], block.get("merged_tables"))
        current, lines = start, []
        for text in texts:
            probe = self.probe(text)
            page = None
            if len(probe) >= 4:
                for number in range(current, end + 1):
                    if probe in (self.page_text(block["document_id"], number) or ""):
                        page = current = number
                        break
            lines.append(Line(text, page if page is not None else current))
        return mark_joined_rows(lines, block.get("merged_tables"))


def open_cell(cell):
    """A cell cut by a page break: ends with "/" or leaves "(" open (parse.open_cell)."""
    cell = re.sub(r"[\s,\-]+$", "", cell or "")
    return cell.endswith("/") or cell.count("(") > cell.count(")")


def mark_joined_rows(lines, merged_tables):
    """Tables merged across pages (parse.py --merge-page-tables): find the rows where a cell cut at
    the page break was joined with the next page's first row.

    Such a row repeats the cut cell's text in full ("수동 급지 슬롯 (… DCP-T536DW/" above, then
    "수동 급지 슬롯 (… DCP-T536DW/DCP-T730DW/DCP-T735DW) | 최대 용지용량 | 최대 1매" below), so it
    looks like the start of a new record although it is the rest of the record above it. A row is
    marked `joined` when one of its cells starts with the open cell (open_cell) carried down that
    column from the rows above (blank cells take the value above, the header row counts) and is
    longer, and the carried row's page p and p + 1 lie in one merged table that joined a row
    (rows_joined > 0). Its pages become p .. p + 1 (page_end). Only blocks with such a merged table
    are looked at, so every other block keeps its lines as they are."""
    spans = [(merge["pdf_page_start"], merge["pdf_page_end"]) for merge in merged_tables or []
             if merge.get("rows_joined")]
    if not spans:
        return lines
    carried, header_text = None, None  # carried: [(cell text, line)] per column

    def carry(row, line):
        for column, cell in enumerate(row):
            if column < len(carried) and cell:
                carried[column] = (cell, line)

    for index, line in enumerate(lines):
        text = line.text.strip()
        if not TABLE_LINE.match(text):
            carried, header_text = None, None  # the table ended
            continue
        if SEPARATOR_LINE.match(text):
            continue
        row = cells(text)
        if index + 1 < len(lines) and SEPARATOR_LINE.match(lines[index + 1].text.strip()):
            if text != header_text:  # a new table (a header repeated by render() is the same table)
                header_text, carried = text, [("", None)] * len(row)
                carry(row, line)
            continue
        if carried is None:
            continue
        for column, cell in enumerate(row[: len(carried)]):
            before, source = carried[column]
            if not cell or source is None or not open_cell(before):
                continue
            short, long = PageMapper.norm(before), PageMapper.norm(cell)
            if not (long.startswith(short) and len(long) > len(short)):
                continue
            page = source.page
            if page is not None and any(start <= page < end for start, end in spans):
                line.joined = True
                line.page = min(line.page, page) if line.page is not None else page
                line.page_end = max(line.page, page + 1)
                break
        carry(row, line)
    return lines


def is_model_group_line(text):
    return bool(MODEL_GROUP_LINE.match(text))


def heading_candidates(block, lines):
    """Headings usable as boundaries: the "»" outline items if the block has them, otherwise the
    headings that stand alone on a line (menu paths "설정 > [..]" first). Model-group lines and
    glyph noise are left out."""
    texts = [line.text.strip() for line in lines]
    outline = [text[2:].strip() for text in texts if text.startswith(">>")]
    standalone = set(texts)
    headings = []
    for heading in block.get("headings") or []:
        heading = heading.strip()
        if heading in headings or heading not in standalone or is_model_group_line(heading):
            continue
        if heading == block["title"] or not (HANGUL.search(heading) or len(re.sub(r"\W", "", heading)) >= 4):
            continue
        headings.append(heading)
    if outline:
        return [heading for heading in outline if heading in headings]
    menus = [heading for heading in headings if " > " in heading]
    return menus or headings


def heading_sections(block, lines):
    """[(label, lines)]: label None for the part before the first heading."""
    candidates = heading_candidates(block, lines)
    cuts, position = [], 0
    for heading in candidates:
        for index in range(position, len(lines)):
            text = lines[index].text.strip()
            if text == heading and not lines[index].text.startswith(">>"):
                cuts.append((index, heading))
                position = index + 1
                break
    if not cuts:
        return [(None, lines)]
    sections = [(None, lines[: cuts[0][0]])] if cuts[0][0] > 0 else []
    for number, (index, heading) in enumerate(cuts):
        stop = cuts[number + 1][0] if number + 1 < len(cuts) else len(lines)
        sections.append((heading, lines[index:stop]))
    # The intro joins the first section when it is only the title / outline list or under
    # MIN_INTRO_TOKENS; any other section under MIN_SECTION_TOKENS joins the one before it.
    merged = []
    for label, part in sections:
        if merged and merged[-1][0] is None and (
                is_outline_part(block, merged[-1][1]) or tokens_of(merged[-1][1]) < MIN_INTRO_TOKENS):
            merged[-1] = (label, merged[-1][1] + part)
        elif merged and tokens_of(part) < MIN_SECTION_TOKENS:
            merged[-1] = (merged[-1][0], merged[-1][1] + part)
        else:
            merged.append((label, part))
    return merged


def is_outline_part(block, lines):
    return all(not line.text.strip() or line.text.strip() == block["title"] or OUTLINE_LINE.match(line.text)
               or line.text.startswith(">>") or is_model_group_line(line.text) for line in lines)


def tokens_of(lines):
    return count_tokens("\n".join(line.text for line in lines))


def glue_lines(lines):
    """Atoms of lines that must stay together: an unclosed "(", a line ending in "/", a bare "•",
    and a model condition line go with the line after them."""
    atoms, current = [], []
    for line in lines:
        current.append(line)
        text = line.text.strip()
        joined = " ".join(item.text for item in current)
        open_paren = joined.count("(") > joined.count(")")
        glue = open_paren or text.endswith("/") or text in ("•", "-") or bool(MODEL_CONDITION.match(text))
        if not glue or len(current) >= GLUE_MAX:
            atoms.append(current)
            current = []
    if current:
        atoms.append(current)
    return atoms


class Atom:
    """Lines that are never cut apart. Row atoms remember the table they start and end in."""
    __slots__ = ("lines", "first_table", "last_table", "error")

    def __init__(self, lines, first_table=None, last_table=None, error=False):
        self.lines = lines
        self.first_table = first_table
        self.last_table = last_table if last_table is not None else first_table
        self.error = error


def render(atoms, headers):
    """Atoms -> lines, inserting a table's header rows when a piece starts inside that table."""
    out, table = [], None
    for atom in atoms:
        if atom.first_table is not None and atom.first_table != table:
            out.extend(Line(line.text) for line in headers[atom.first_table])  # page None: a copy
        out.extend(atom.lines)
        table = atom.last_table
    return out


def cells(text):
    return [cell.strip() for cell in text.strip().strip("|").split("|")]


def table_atoms(lines, glue_fallout=True):
    """Split lines into Atoms: table records (a row with a first cell plus the rows under it whose
    first cell is empty, also across a table break) and glued plain lines. Header + separator rows
    go to `headers`; a table whose header text repeats the previous table's (page break) is the
    same table and its repeated header rows are dropped (they are re-inserted by render()).

    glue_fallout: plain lines between two tables (cell text that fell out of a table, e.g. the
    "전원 Off ..." / "크기" values of the inkjet spec) join the table record before them.
    """
    headers, errors, atoms, plain = [], [], [], []
    table, in_table = None, False

    def flush_plain(before_table):
        if not plain:
            return
        if glue_fallout and before_table and atoms and atoms[-1].first_table is not None:
            atoms[-1].lines.extend(plain)
        else:
            atoms.extend(Atom(atom) for atom in glue_lines(plain))
        plain.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        if (TABLE_LINE.match(line.text) and index + 1 < len(lines)
                and SEPARATOR_LINE.match(lines[index + 1].text.strip())):
            flush_plain(before_table=True)
            header_text = line.text.strip()
            if table is None or header_text != headers[table][0].text.strip():
                headers.append([line, lines[index + 1]])
                header_cells = cells(header_text)
                errors.append(bool(header_cells) and "오류" in header_cells[0])
                table = len(headers) - 1
            in_table = True
            index += 2
            continue
        if in_table and TABLE_LINE.match(line.text):
            first_cell = cells(line.text)[0] if cells(line.text) else ""
            previous = atoms[-1] if atoms else None
            # a joined row (mark_joined_rows) is the rest of the record above it, even when the cut
            # cell is the first one
            if (not first_cell or line.joined) and previous is not None and previous.first_table is not None:
                if previous.last_table != table:  # continuation in a table with another header
                    previous.lines.extend(headers[table])
                    previous.last_table = table
                previous.lines.append(line)
            else:
                atoms.append(Atom([line], table, table, errors[table]))
            index += 1
            continue
        in_table = False
        plain.append(line)
        index += 1
    flush_plain(before_table=False)
    return atoms, headers


def pack_atoms(atoms, budget, size):
    """Balanced greedy packing of atoms (never split) into groups of at most `budget` tokens
    (an atom over budget stands alone)."""
    total = sum(size(atom) for atom in atoms)
    needed = max(1, math.ceil(total / budget))
    while True:
        target = math.ceil(total / needed)
        groups, current, current_size = [], [], 0
        for atom in atoms:
            atom_size = size(atom)
            if current and (current_size + atom_size > budget or current_size >= target):
                groups.append(current)
                current, current_size = [], 0
            current.append(atom)
            current_size += atom_size
        if current:
            groups.append(current)
        if len(groups) <= needed or needed >= len(atoms):
            return merge_small_groups(groups, budget, size)
        needed = len(groups)


def merge_small_groups(groups, budget, size):
    """A group under MIN_SECTION_TOKENS joins the previous (else the next) group if that fits."""
    def total(group):
        return sum(size(atom) for atom in group)

    out = []
    for group in groups:
        if out and (total(group) < MIN_SECTION_TOKENS or total(out[-1]) < MIN_SECTION_TOKENS) \
                and total(out[-1]) + total(group) <= budget:
            out[-1] = out[-1] + group
        else:
            out.append(group)
    return out


def stage_step(lines, budget):
    """Numbered steps as atoms; model-condition lines right before a step move into it."""
    if sum(bool(STEP_LINE.match(line.text)) for line in lines) < 2 or has_error_table(lines):
        return None
    before, steps, current = [], [], None
    for line in lines:
        if STEP_LINE.match(line.text):
            source = current if current is not None else before
            carry = []
            while source and MODEL_CONDITION.match(source[-1].text.strip()):
                carry.insert(0, source.pop())
            if current:
                steps.append(current)
            current = carry + [line]
        elif current is None:
            before.append(line)
        else:
            current.append(line)
    if current:
        steps.append(current)
    groups = pack_atoms(keep_tables(before) + steps, budget, tokens_of)
    return [([line for atom in group for line in atom], "step") for group in groups]


def has_error_table(lines):
    for index in range(len(lines) - 1):
        if TABLE_LINE.match(lines[index].text) and SEPARATOR_LINE.match(lines[index + 1].text.strip()):
            header = cells(lines[index].text)
            if header and "오류" in header[0]:
                return True
    return False


def keep_tables(lines):
    """Glued line atoms, except that a run of Markdown table lines stays one atom."""
    atoms, plain, table = [], [], []
    for line in lines:
        if TABLE_LINE.match(line.text):
            if plain:
                atoms.extend(glue_lines(plain))
                plain = []
            table.append(line)
        else:
            if table:
                atoms.append(table)
                table = []
            plain.append(line)
    atoms.extend(glue_lines(plain))
    if table:
        atoms.append(table)
    return atoms


def split_record(atom, room):
    """A non-error table record over `room` is cut before rows whose second cell is filled (the
    next menu level), so each part still renders under the table header. A joined row
    (mark_joined_rows) is never a cut point: it is the rest of the part above it."""
    if atom.first_table is None or atom.error or tokens_of(atom.lines) <= room:
        return [atom]
    groups, current = [], []
    for line in atom.lines:
        row = cells(line.text) if TABLE_LINE.match(line.text) and not SEPARATOR_LINE.match(line.text.strip()) else []
        if current and len(row) > 1 and not row[0] and row[1] and not line.joined:
            groups.append(current)
            current = []
        current.append(line)
    groups.append(current)
    if len(groups) == 1:
        return [atom]
    return [Atom(group, atom.first_table, atom.last_table if number == len(groups) - 1 else atom.first_table)
            for number, group in enumerate(groups)]


def stage_table(lines, budget, glue_fallout=True):
    if not any(TABLE_LINE.match(line.text) for line in lines):
        return None
    atoms, headers = table_atoms(lines, glue_fallout)
    if not any(atom.first_table is not None for atom in atoms):
        return None
    header_cost = max((tokens_of(header) for header in headers), default=0)
    room = budget - header_cost
    atoms = [piece for atom in atoms for piece in split_record(atom, room)]
    parts, run = [], []

    def flush_run():
        nonlocal run
        if run:
            groups = pack_atoms(run, room, lambda atom: tokens_of(atom.lines))
            method = "table_row" if any(atom.first_table is not None for atom in run) else "paragraph"
            parts.extend((render(group, headers), method) for group in groups)
            run = []

    for atom in atoms:
        if atom.error:
            flush_run()
            parts.append((render([atom], headers), "error_row"))
        else:
            run.append(atom)
    flush_run()
    return parts


def stage_paragraph(lines, budget, fix=False):
    """Glued lines packed with ~12% overlap; a single atom over budget is cut by sentences.
    fix (strategy Dp): table rows are cut at "•" items first and the pieces remember their line."""
    headers = [lines[i:i + 2] for i in range(len(lines) - 1)
               if TABLE_LINE.match(lines[i].text) and SEPARATOR_LINE.match(lines[i + 1].text.strip())]
    header_cost = max((tokens_of(header) for header in headers), default=0)
    overlap_budget = int(budget * OVERLAP)
    room = budget - overlap_budget - header_cost
    atoms = []
    for atom in glue_lines(lines):
        if tokens_of(atom) <= room:
            atoms.append(atom)
            continue
        for line in atom:
            if not fix:
                atoms.extend([[Line(piece, line.page, line.page_end, line.joined)]
                              for piece in split_long_line(line.text, room)])
                continue
            pieces = split_long_line(line.text, room, fix=True)
            if len(pieces) == 1:
                atoms.append([line])
            else:
                atoms.extend([[PartLine(piece, line.page, line)] for piece in pieces])
    # the table header in force at each atom (reset by a plain line), re-inserted when a piece
    # starts inside a table
    active, current = [], None
    for index, atom in enumerate(atoms):
        first = atom[0].text
        if not TABLE_LINE.match(first):
            current = None
        elif index + 1 < len(atoms) and SEPARATOR_LINE.match(atoms[index + 1][0].text.strip()) \
                and not SEPARATOR_LINE.match(first.strip()):
            current = [atom[0], atoms[index + 1][0]]
        active.append(current)
    groups = pack_atoms(atoms, room, tokens_of)
    parts, position = [], 0
    for number, group in enumerate(groups):
        body = [line for atom in group for line in atom]
        if number:
            tail, size = [], 0
            for atom in reversed(groups[number - 1]):
                atom_size = tokens_of(atom)
                if size + atom_size > overlap_budget:
                    break
                tail = atom + tail
                size += atom_size
            body = tail + body
            header = active[position]
            starts_with_header = len(body) > 1 and SEPARATOR_LINE.match(body[1].text.strip())
            if header and TABLE_LINE.match(body[0].text) and not starts_with_header:
                body = [Line(line.text) for line in header] + body
        parts.append((body, "paragraph"))
        position += len(group)
    return parts


def cascade(lines, budget, stage, glue_fallout, fix=False):
    """Cut `lines` with the first applicable stage from `stage` on; recurse into pieces that are
    still over budget. Returns [(lines, method)]; method None when nothing had to be cut.
    fix (strategy Dp): see stage_paragraph."""
    if tokens_of(lines) <= budget:
        return [(lines, None)]
    stages = (
        stage_step,
        lambda part, room: stage_table(part, room, glue_fallout),
        lambda part, room: stage_paragraph(part, room, fix),
    )
    for number in range(stage, len(stages)):
        parts = stages[number](lines, budget)
        if not parts or len(parts) < 2:
            continue
        out = []
        for part, method in parts:
            if tokens_of(part) <= budget:
                out.append((part, method))
            else:
                deeper = cascade(part, budget, number + 1, glue_fallout, fix)
                out.extend((piece, inner or method) for piece, inner in deeper)
        return out
    return stage_paragraph(lines, budget, fix)


def prefix_parts(prefix):
    return {text.strip() for text in prefix} | {part.strip() for text in prefix for part in text.split(" > ")}


def strip_prefix_lines(prefix, body):
    """Drop body lines at the start that only repeat the prefix (title, heading, model group)."""
    parts = prefix_parts(prefix)
    start = 0
    while start < len(body) and body[start].text.strip() in parts:
        start += 1
    return body[start:]


def piece_text(prefix, body):
    """Prefix lines on top, then the body without lines that repeat the prefix at its start."""
    return "\n".join(prefix + [line.text for line in strip_prefix_lines(prefix, body)])


def split_unit_b(unit, mapper, target_tokens, glue_fallout=True):
    """Return [(text, method, page_start, page_end)] for a unit over the target."""
    main = unit[-1]
    lines = []
    for block in unit:
        lines.extend(mapper.map(block))
    group_line = [heading for heading in main.get("headings") or [] if is_model_group_line(heading)][:1] \
        if re.search(r"-g\d+$", main["block_id"]) else []
    out = []
    sections = heading_sections(main, lines)
    for label, section in sections:
        prefix = [f"{main['title']} > {label}" if label else main["title"]] + group_line
        budget = target_tokens - count_tokens("\n".join(prefix)) - 2
        method = "heading" if len(sections) > 1 else None
        section = strip_prefix_lines(prefix, section) or section
        for body, inner in cascade(section, budget, 0, glue_fallout):
            pages = line_pages(body)
            start = min(pages) if pages else main["pdf_page_start"]
            end = max(pages) if pages else start
            out.append((piece_text(prefix, body), inner or method or "paragraph", start, end))
    return out


def chunk_b(units, sources, max_tokens, target_tokens, glue_fallout=True, page_range="piece"):
    mapper = PageMapper()
    chunks = []
    for unit in units:
        text = "\n".join(block["text"] for block in unit)
        if count_tokens(text) <= target_tokens:
            chunks.append(make_chunk("B", unit, text, "merged" if len(unit) > 1 else "whole", 1, 1, sources))
            continue
        pieces = split_unit_b(unit, mapper, min(target_tokens, max_tokens), glue_fallout)
        for index, (piece, method, start, end) in enumerate(pieces, 1):
            chunk = make_chunk("B", unit, piece, method, index, len(pieces), sources)
            if page_range == "piece":
                set_pages(chunk, start, end)
            chunks.append(chunk)
    return chunks


# ---------------------------------------------------------------- strategy D: small chunks + parent
#
# Parents are the strategy-B chunks (same units, same options, same chunk_ids as chunks_B.jsonl).
# A parent of at most --small-max tokens becomes one small chunk with the same text; a larger one is
# cut to about --small-tokens with B's cascade (step groups -> table rows with the header repeated ->
# glued lines / sentences). Small chunks keep the parent's metadata, point to it with
# parent_chunk_id and are narrowed to the PDF pages of their own lines (within the parent's range).
# chunks_D.jsonl holds only the small chunks; the parents stay in chunks_B.jsonl.

SMALL_TOKENS = 300
SMALL_MAX = 400


def parent_prefix(parent):
    """Lines repeated on top of every small piece: the parent's first line (title, or
    "title > heading" for a B piece) plus a model-group line right under it."""
    lines = parent["text"].split("\n")
    prefix = [lines[0]]
    if len(lines) > 2 and is_model_group_line(lines[1]):
        prefix.append(lines[1].strip())
    return prefix


def split_parent_d(parent, mapper, small_tokens, glue_fallout=True, fix=False, merged_tables=None):
    """Return [(text, page_start, page_end)] for a parent B chunk over the small maximum.

    merged_tables: the "merged_tables" of the parent's block (tables merged across pages), so a
    joined row stays with its record here too (mark_joined_rows).

    fix (strategy Dp), on top of D:
      - a table row over the budget is cut at its "•" items, each piece keeping the row head
        (split_table_row) instead of being cut by characters;
      - a blank-header table's column-name row joins the header that is repeated on every piece
        (column_rows);
      - a piece whose first table row is a continuation row (empty first cell) gets the record's
        row-head cell back (fill_row_head);
      - model-group lines left at the end of a piece move to the start of the next piece
        (carry_group_lines)."""
    lines = mapper.map({**parent, "merged_tables": merged_tables})  # pages searched inside the parent's own range
    prefix = parent_prefix(parent)
    body = lines[len(prefix):]
    headers = row_headers(body)
    carry_blank_header = fix and parent.get("block_id") == "MAN-INKJET-CVT830#s0314"
    columns = column_rows(body, headers) if fix else {}
    if carry_blank_header:
        # The dimensions table continues on PDF page 458 with a blank merged-cell header.
        # Its first model/value row looks like a column-name row to column_rows(); keep it as data
        # so fill_row_head can inherit "크기" across the blank page-continuation header.
        column_texts = {line.text.strip() for line in columns.values()}
        for index, header in headers.items():
            key = id(header[0])
            if (key in columns and row_head(body, index, header[0].text.strip(), column_texts,
                                            carry_blank_header=True) == "크기"):
                columns.pop(key)
    header_texts = {line.text.strip() for header in headers.values() for line in header}
    header_texts |= {line.text.strip() for line in columns.values()}
    budget = small_tokens - count_tokens("\n".join(prefix)) - 2
    pieces = []
    for piece, _ in cascade(body, budget, 0, glue_fallout, fix):
        # a row over the budget is cut by sentences and its header can end up alone in a piece;
        # drop that piece (the header is repeated on the next one)
        if all(not line.text.strip() or line.text.strip() in header_texts for line in piece):
            continue
        piece = repeat_row_header(piece, body, headers, fix)  # may go over the budget by one header
        if fix:
            piece = fill_row_head(add_column_row(piece, body, headers, columns), body, headers, columns,
                                  carry_blank_header=carry_blank_header)
        pieces.append(piece)
    if fix:
        pieces = carry_group_lines(pieces)
    out = []
    for piece in pieces:
        pages = line_pages(piece)
        start = min(pages) if pages else parent["pdf_page_start"]
        out.append((piece_text(prefix, piece), start, max(pages) if pages else start))
    return out


def body_index(line, body):
    """Index of `line` (or, for a PartLine, the line it was cut from) in `body`, else None."""
    target = line.source if isinstance(line, PartLine) else line
    return next((i for i, item in enumerate(body) if item is target), None)


def is_header_row(lines, index):
    return (TABLE_LINE.match(lines[index].text) and index + 1 < len(lines)
            and SEPARATOR_LINE.match(lines[index + 1].text.strip())
            and not SEPARATOR_LINE.match(lines[index].text.strip()))


def column_rows(body, headers):
    """Strategy Dp: {id(header line): column-name row} for tables whose Markdown header is blank
    ("|  |  |") and whose first row has an empty first cell but other cells filled - the real
    column names ("|  | 용지 크기 | 용지 종류 | 매수 |"), which then go with the header."""
    out = {}
    for index in range(len(body) - 2):
        if not is_header_row(body, index) or any(cells(body[index].text)):
            continue
        row = body[index + 2]
        row_cells = cells(row.text) if TABLE_LINE.match(row.text) else []
        if row_cells and not row_cells[0] and any(row_cells[1:]) and index + 2 in headers:
            out[id(body[index])] = row
    return out


def add_column_row(piece, body, headers, columns):
    """Insert the table's column-name row after a repeated header that lacks it."""
    out = list(piece)
    for position in range(len(out) - 1, 0, -1):
        if not SEPARATOR_LINE.match(out[position].text.strip()):
            continue
        following = out[position + 1] if position + 1 < len(out) else None
        index = body_index(following, body) if following is not None else None
        header = headers.get(index) if index is not None else None
        column = columns.get(id(header[0])) if header else None
        if column is not None and following is not column and following.text.strip() != column.text.strip():
            out.insert(position + 1, Line(column.text))
    return out


def fill_row_head(piece, body, headers, columns, carry_blank_header=False):
    """If the first data row of the piece's table has an empty first cell (a continuation row),
    put back the first cell of the nearest earlier row of that table that has one (the row
    head, with its model condition)."""
    column_texts = {line.text.strip() for line in columns.values()}
    separator = next((i for i, line in enumerate(piece) if SEPARATOR_LINE.match(line.text.strip())), None)
    if separator is None:
        return piece
    position = separator + 1
    while position < len(piece) and piece[position].text.strip() in column_texts:
        position += 1
    if position >= len(piece) or not TABLE_LINE.match(piece[position].text):
        return piece
    row = piece[position]
    if cells(row.text)[0]:
        return piece
    index = body_index(row, body)
    if index is None or index not in headers:
        return piece
    head = row_head(body, index, headers[index][0].text.strip(), column_texts,
                    carry_blank_header=carry_blank_header)
    if not head:
        return piece
    text = row.text.strip()
    filled = Line("| " + head + " " + text[text.index("|", 1):], row.page, row.page_end, row.joined)
    return piece[:position] + [filled] + piece[position + 1:]


def row_head(body, index, header_text, column_texts, carry_blank_header=False):
    """First cell of the nearest row before body[index] that has one, within the same table
    (a repeated header with the same text is the same table; another header ends the search)."""
    for i in range(index - 1, -1, -1):
        text = body[i].text.strip()
        if SEPARATOR_LINE.match(text) or text in column_texts:
            continue
        if is_header_row(body, i):
            if text == header_text:
                continue
            if carry_blank_header and not any(cells(text)) and not any(cells(header_text)):
                continue
            return None
        if not TABLE_LINE.match(text):
            continue  # cell text that fell out of the table (glue_fallout)
        first = cells(text)[0]
        if first:
            return first
    return None


def carry_group_lines(pieces):
    """Model-group lines ("DCP-T730DW/DCP-T735DW/…") at the end of a piece head the next piece."""
    pieces = [list(piece) for piece in pieces]
    for number in range(len(pieces) - 1):
        carry = []
        while pieces[number] and (is_model_group_line(pieces[number][-1].text)
                                  or not pieces[number][-1].text.strip()):
            carry.insert(0, pieces[number].pop())
        carry = [line for line in carry if line.text.strip()]
        pieces[number + 1] = carry + pieces[number + 1]
    return [piece for piece in pieces if any(line.text.strip() for line in piece)]


def row_headers(lines):
    """{index of a table row: its header + separator lines} for rows under a Markdown header."""
    headers, current = {}, None
    for index, line in enumerate(lines):
        if TABLE_LINE.match(line.text):
            if index + 1 < len(lines) and SEPARATOR_LINE.match(lines[index + 1].text.strip()) \
                    and not SEPARATOR_LINE.match(line.text.strip()):
                current = [line, lines[index + 1]]
            elif current is not None and not SEPARATOR_LINE.match(line.text.strip()):
                headers[index] = current
        else:
            current = None
    return headers


def repeat_row_header(piece, body, headers, fix=False):
    """A piece that starts at a table row (or inside a row cut by sentences because it is over the
    budget) without the header gets that table's header rows on top, like any other table piece.
    fix (strategy Dp): a row piece cut at "•" items is traced back through PartLine.source."""
    first = piece[0] if piece else None
    if first is None or not first.text.strip() or (piece[1:2] and SEPARATOR_LINE.match(piece[1].text.strip())):
        return piece
    index = body_index(first, body) if fix else next((i for i, line in enumerate(body) if line is first), None)
    if index is None:  # a sentence piece of a long line: find the row it was cut from
        index = next((i for i, line in enumerate(body) if i in headers and first.text.strip() in line.text), None)
    if index is None or index not in headers:
        return piece
    return [Line(header.text) for header in headers[index]] + piece


def chunk_d(units, sources, max_tokens, target_tokens, glue_fallout=True, small_tokens=SMALL_TOKENS,
            small_max=SMALL_MAX, fix=False):
    """fix=True is strategy Dp (D′): D with the table-split fixes of split_parent_d."""
    strategy = "Dp" if fix else "D"
    parents = assign_chunk_ids(chunk_b(units, sources, max_tokens, target_tokens, glue_fallout, "piece"))
    merged = {unit[-1]["block_id"]: unit[-1]["merged_tables"] for unit in units if unit[-1].get("merged_tables")}
    mapper = PageMapper()
    chunks = []
    for parent in parents:
        if parent["tokens"] <= small_max:
            pieces = [(parent["text"], parent["pdf_page_start"], parent["pdf_page_end"])]
        else:
            pieces = split_parent_d(parent, mapper, min(small_tokens, max_tokens), glue_fallout, fix,
                                    merged.get(parent["block_id"]))
        for index, (text, start, end) in enumerate(pieces, 1):
            chunk = dict(parent)
            chunk.update({
                "chunk_id": None, "strategy": strategy, "parent_chunk_id": parent["chunk_id"],
                "split_method": "small", "part_index": index, "part_count": len(pieces), "text": text,
                "embed_text": embed_text(parent["document_id"], parent["section_path"], text),
                "tokens": count_tokens(text),
            })
            set_pages(chunk, start, end)
            chunks.append(chunk)
    return chunks


def chunk_dp(units, sources, max_tokens, target_tokens, **options):
    """Strategy Dp (D′): D whose table pieces keep row heads, model-group lines and "•" items."""
    return chunk_d(units, sources, max_tokens, target_tokens, fix=True, **options)


CHUNKERS = {"A": chunk_a, "B": chunk_b, "D": chunk_d, "Dp": chunk_dp}


def build_chunks(blocks_path, tables_path, strategy, max_tokens, target_tokens, **options):
    """options (B): glue_fallout=True, page_range="piece" | "block"."""
    blocks, table_blocks = load_blocks(blocks_path, tables_path)
    units, excluded = prepare_units(blocks)
    chunks = assign_chunk_ids(CHUNKERS[strategy](units, load_sources(), max_tokens, target_tokens, **options))
    return blocks, table_blocks, units, chunks, excluded


def excluded_path(out):
    out = Path(out)
    return out.with_name(out.stem + "_excluded" + out.suffix)


def write_jsonl(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--blocks", default=str(DEFAULT_BLOCKS))
    parser.add_argument("--tables-from", "--tables-blocks", dest="tables_from", default=str(DEFAULT_TABLES),
                        help="table text source (default blocks_e2.jsonl); blocks_e2m.jsonl gives the tables "
                             "merged across pages (parse.py --merge-page-tables)")
    parser.add_argument("--strategy", choices=STRATEGIES,
                        help=f"default {DEFAULT_STRATEGY} (stage-3 Step-4 choice), written to artifacts/chunks.jsonl")
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--target-tokens", type=int, default=800)
    parser.add_argument("--page-range", choices=("piece", "block"),
                        help="pages of a split piece: its own lines (piece, default for B) or the whole "
                             "block (block, default for A)")
    parser.add_argument("--no-glue-fallout", action="store_true",
                        help="B/D: keep plain lines between two tables apart from the table record before them")
    parser.add_argument("--small-tokens", type=int, default=SMALL_TOKENS,
                        help="D: size of the small chunks cut from a parent over --small-max")
    parser.add_argument("--small-max", type=int, default=SMALL_MAX,
                        help="D: a parent B chunk up to this many tokens stays one small chunk")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    if args.strategy is None:
        args.strategy = DEFAULT_STRATEGY
        out = Path(args.out or DEFAULT_OUT)
    else:
        out = Path(args.out or ARTIFACTS / f"chunks_{args.strategy}.jsonl")
    options = {}
    if args.strategy == "A":
        options = {"page_range": args.page_range or "block"}
    elif args.strategy == "B":
        options = {"glue_fallout": not args.no_glue_fallout, "page_range": args.page_range or "piece"}
    else:
        options = {"glue_fallout": not args.no_glue_fallout, "small_tokens": args.small_tokens,
                   "small_max": args.small_max}

    try:
        blocks, table_blocks, units, chunks, excluded = build_chunks(
            args.blocks, args.tables_from or None, args.strategy, args.max_tokens, args.target_tokens, **options)
    except NotImplementedError as error:
        parser.exit(2, f"chunk.py: {error}\n")

    write_jsonl(out, chunks)
    write_jsonl(excluded_path(out), excluded)
    merged = [chunk for chunk in chunks if chunk["merged_block_ids"]]
    split = {chunk["block_id"] for chunk in chunks if chunk["part_count"] > 1}
    print(f"tokens: {TOKEN_METHOD}")
    tables_name = Path(args.tables_from).name if args.tables_from else "-"
    merged_blocks = sum(bool(block.get("merged_tables")) for block in blocks)
    joined = sum(merge.get("rows_joined", 0) for block in blocks for merge in block.get("merged_tables") or [])
    merged_note = f", tables merged across pages in {merged_blocks} blocks, joined rows {joined}" if merged_blocks else ""
    print(f"blocks {len(blocks)} (table text from {tables_name}: {table_blocks}{merged_note}) -> "
          f"chunks {len(chunks)}, excluded {len(excluded)}, merged chunks {len(merged)}, split blocks {len(split)}")
    print(f"max tokens {max(chunk['tokens'] for chunk in chunks)} (limit {args.max_tokens})")
    if args.strategy in ("D", "Dp"):
        parents = {chunk["parent_chunk_id"] for chunk in chunks}
        cut = {chunk["parent_chunk_id"] for chunk in chunks if chunk["part_count"] > 1}
        print(f"parents (B chunks) {len(parents)}: {len(parents) - len(cut)} kept whole (<= {args.small_max} tokens), "
              f"{len(cut)} cut to ~{args.small_tokens}; small chunks over {args.small_max}: "
              f"{sum(c['tokens'] > args.small_max for c in chunks)}; options {options}")
    if args.strategy == "B":
        from collections import Counter

        methods = Counter(chunk["split_method"] for chunk in chunks)
        print("split_method: " + ", ".join(f"{name} {methods[name]}" for name in SPLIT_METHODS if methods[name]))
        print(f"target {args.target_tokens}: {sum(c['tokens'] > args.target_tokens for c in chunks)} chunks over "
              f"(whole blocks under target are not cut); options {options}")
    print(f"wrote {out} and {excluded_path(out)}")


if __name__ == "__main__":
    sys.exit(main())
