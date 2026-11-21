"""Turn section blocks (blocks.jsonl) into retrieval chunks (chunks_{strategy}.jsonl).

Usage (repository root):
    .\\.venv\\Scripts\\python.exe -m pipelines.jb.chunk --strategy A --out pipelines/jb/artifacts/chunks_A.jsonl

Options (defaults first):
    --blocks       artifacts/blocks.jsonl       stage-1 blocks
    --tables-from  artifacts/blocks_e2.jsonl    blocks whose e2 text holds a Markdown table take
                                                their text from here (same block_id); "" disables
    --strategy     A   one block = one chunk (whole); blocks over --max-tokens are cut at
                       paragraph (line) boundaries and every later piece starts with the section
                       title (paragraph)
                   B   structural split (not implemented yet, stage-2 step 4)
                   D   small chunks + parent expansion (not implemented yet, stage-2 step 5)
    --max-tokens   2048
    --target-tokens 800   used by B/D
    --out          artifacts/chunks_{strategy}.jsonl; excluded blocks go to <out stem>_excluded.jsonl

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

STRATEGIES = ("A", "B", "D")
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
    """Blocks in file order; a block whose --tables-from text has a Markdown table takes that text."""
    blocks = read_jsonl(blocks_path)
    tables = {}
    if tables_path:
        tables = {block["block_id"]: block["text"] for block in read_jsonl(tables_path) if has_table(block["text"])}
    for block in blocks:
        block["text_source"] = "tables" if block["block_id"] in tables else "blocks"
        if block["block_id"] in tables:
            block["text"] = tables[block["block_id"]]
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


def split_long_line(line, budget):
    """A single line over budget: cut at sentence ends, then by characters."""
    if count_tokens(line) <= budget:
        return [line]
    sentences = [part for part in SENTENCE_END.split(line) if part]
    if len(sentences) > 1:
        return pack(sentences, budget, joiner=" ")
    size = max(1, int(budget / TOKEN_RATIO) - 1)
    while True:
        parts = [line[i : i + size] for i in range(0, len(line), size)]
        if all(count_tokens(part) <= budget for part in parts):
            return parts
        size = max(1, int(size * 0.9))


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

def chunk_a(units, sources, max_tokens, target_tokens):
    chunks = []
    for unit in units:
        text = "\n".join(block["text"] for block in unit)
        whole = "merged" if len(unit) > 1 else "whole"
        if count_tokens(embed_text(unit[-1]["document_id"], unit[-1]["section_path"], text)) <= max_tokens:
            chunks.append(make_chunk("A", unit, text, whole, 1, 1, sources))
            continue
        pieces = split_paragraphs(unit[-1], text, max_tokens)
        for index, piece in enumerate(pieces, 1):
            chunks.append(make_chunk("A", unit, piece, "paragraph", index, len(pieces), sources))
    return chunks


def chunk_b(units, sources, max_tokens, target_tokens):
    raise NotImplementedError("strategy B (structural split) is stage-2 step 4")


def chunk_d(units, sources, max_tokens, target_tokens):
    raise NotImplementedError("strategy D (small chunks + parent) is stage-2 step 5")


CHUNKERS = {"A": chunk_a, "B": chunk_b, "D": chunk_d}


def build_chunks(blocks_path, tables_path, strategy, max_tokens, target_tokens):
    blocks, table_blocks = load_blocks(blocks_path, tables_path)
    units, excluded = prepare_units(blocks)
    chunks = assign_chunk_ids(CHUNKERS[strategy](units, load_sources(), max_tokens, target_tokens))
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
    parser.add_argument("--tables-from", default=str(DEFAULT_TABLES))
    parser.add_argument("--strategy", choices=STRATEGIES, default="A")
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--target-tokens", type=int, default=800)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    out = Path(args.out or ARTIFACTS / f"chunks_{args.strategy}.jsonl")

    try:
        blocks, table_blocks, units, chunks, excluded = build_chunks(
            args.blocks, args.tables_from or None, args.strategy, args.max_tokens, args.target_tokens)
    except NotImplementedError as error:
        parser.exit(2, f"chunk.py: {error}\n")

    write_jsonl(out, chunks)
    write_jsonl(excluded_path(out), excluded)
    merged = [chunk for chunk in chunks if chunk["merged_block_ids"]]
    split = {chunk["block_id"] for chunk in chunks if chunk["part_count"] > 1}
    print(f"tokens: {TOKEN_METHOD}")
    tables_name = Path(args.tables_from).name if args.tables_from else "-"
    print(f"blocks {len(blocks)} (table text from {tables_name}: {table_blocks}) -> "
          f"chunks {len(chunks)}, excluded {len(excluded)}, merged chunks {len(merged)}, split blocks {len(split)}")
    print(f"max tokens {max(chunk['tokens'] for chunk in chunks)} (limit {args.max_tokens})")
    print(f"wrote {out} and {excluded_path(out)}")


if __name__ == "__main__":
    sys.exit(main())
