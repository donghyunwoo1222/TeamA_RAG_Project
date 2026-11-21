"""Quality checks for chunks_*.jsonl produced by pipelines/jb/chunk.py.

Usage (repository root):
    # report for one file (saved with --out)
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_A.jsonl --out pipelines/jb/artifacts/check_chunks_A.txt

    # side-by-side comparison of two files
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_A.jsonl pipelines/jb/artifacts/chunks_B.jsonl

    # also rebuild each file twice with chunk.py and compare chunk_id + text (determinism)
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_A.jsonl --determinism

Parent blocks come from --blocks (default artifacts/blocks.jsonl) with table text from --tables-from
(default artifacts/blocks_e2.jsonl), the same inputs chunk.py uses. Excluded blocks are read from
<chunk file stem>_excluded.jsonl. Items under "errors" must be 0.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from pipelines.jb.chunk import (  # noqa: E402
    CHUNK_FIELDS, DEFAULT_BLOCKS, DEFAULT_TABLES, SPLIT_METHODS, TOKEN_METHOD,
    count_tokens, excluded_path, load_blocks, read_jsonl,
)
from pipelines.jb.parse import DOCUMENTS  # noqa: E402

MAX_TOKENS = 2048
SMALL_TOKENS = 50
TARGETS = {doc: set(cfg["targets"]) for doc, cfg in DOCUMENTS.items()}
MODEL_GROUP_SPLITS = {"heading", "step", "table_row", "error_row", "small"}  # may narrow tags (B/D)
LIST_LIMIT = 15
CHUNK_ID = re.compile(r"^(?P<doc>[A-Z0-9-]+)#p(?P<page>\d+)#(?P<n>\d{2,})$")


def rel(path):
    path = Path(path).resolve()
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def percentile(values, q):
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def parents_of(chunk):
    return chunk.get("merged_block_ids") or [chunk.get("block_id")]


def analyse(path, blocks_path, tables_path, max_tokens):
    chunks = read_jsonl(path)
    excluded_file = excluded_path(path)
    excluded = read_jsonl(excluded_file) if excluded_file.exists() else []
    blocks, _ = load_blocks(blocks_path, tables_path)
    by_id = {block["block_id"]: block for block in blocks}
    excluded_ids = {record["block_id"] for record in excluded}
    tokens = [chunk.get("tokens", 0) for chunk in chunks]
    embed_tokens = [count_tokens(chunk.get("embed_text", "")) for chunk in chunks]

    errors = {name: [] for name in (
        "duplicate chunk_id", "missing fields", "chunk_id format", "unknown split_method",
        "tokens field != recount", f"tokens > {max_tokens}", f"embed_text tokens > {max_tokens}",
        "unknown parent block", "pages outside parent block", "models differ from parent",
        "empty applicable_models", "codes outside the 10 targets", "embed header has model code",
        "block neither chunked nor excluded", "block both chunked and excluded",
        "part_index/part_count mismatch",
    )}
    notes = {name: [] for name in ("models narrowed by model-group split", f"tokens < {SMALL_TOKENS}")}

    for chunk_id, count in Counter(chunk.get("chunk_id") for chunk in chunks).items():
        if count > 1:
            errors["duplicate chunk_id"].append(f"{chunk_id} x{count}")

    order = {}
    for chunk in chunks:
        cid = chunk.get("chunk_id")
        missing = [field for field in CHUNK_FIELDS if field not in chunk]
        if missing:
            errors["missing fields"].append(f"{cid}: {', '.join(missing)}")
        match = CHUNK_ID.match(cid or "")
        if not match or match["doc"] != chunk.get("document_id") or int(match["page"]) != chunk.get("pdf_page_start"):
            errors["chunk_id format"].append(str(cid))
        if chunk.get("split_method") not in SPLIT_METHODS:
            errors["unknown split_method"].append(f"{cid}: {chunk.get('split_method')}")
        if chunk.get("tokens") != count_tokens(chunk.get("text", "")):
            errors["tokens field != recount"].append(f"{cid}: {chunk.get('tokens')} vs {count_tokens(chunk.get('text', ''))}")
        if chunk.get("tokens", 0) > max_tokens:
            errors[f"tokens > {max_tokens}"].append(f"{cid}: {chunk['tokens']}")
        if count_tokens(chunk.get("embed_text", "")) > max_tokens:
            errors[f"embed_text tokens > {max_tokens}"].append(cid)
        if chunk.get("tokens", 0) < SMALL_TOKENS:
            notes[f"tokens < {SMALL_TOKENS}"].append(f"{cid}: {chunk.get('tokens')} {chunk.get('text', '')[:40]!r}")
        header = chunk.get("embed_text", "").split("\n", 1)[0]
        if re.search(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", header):
            errors["embed header has model code"].append(cid)
        if not 1 <= chunk.get("part_index", 0) <= chunk.get("part_count", 0):
            errors["part_index/part_count mismatch"].append(cid)
        order.setdefault(chunk.get("block_id"), []).append(chunk.get("part_index"))

        models = chunk.get("applicable_models") or []
        if not models:
            errors["empty applicable_models"].append(cid)
        outside = sorted(set(models) - TARGETS.get(chunk.get("document_id"), set()))
        if outside:
            errors["codes outside the 10 targets"].append(f"{cid}: {outside}")

        parents = [by_id.get(block_id) for block_id in parents_of(chunk)]
        if None in parents:
            errors["unknown parent block"].append(f"{cid}: {parents_of(chunk)}")
            continue
        low = min(parent["pdf_page_start"] for parent in parents)
        high = max(parent["pdf_page_end"] for parent in parents)
        if not low <= chunk.get("pdf_page_start", -1) <= chunk.get("pdf_page_end", -1) <= high:
            errors["pages outside parent block"].append(
                f"{cid}: p{chunk.get('pdf_page_start')}-{chunk.get('pdf_page_end')} vs block p{low}-{high}")
        parent_models = set(parents[-1]["applicable_models"])
        if set(models) != parent_models:
            narrowed = set(models) < parent_models and chunk.get("split_method") in MODEL_GROUP_SPLITS
            (notes["models narrowed by model-group split"] if narrowed else errors["models differ from parent"]).append(
                f"{cid}: {sorted(models)} vs {sorted(parent_models)}")

    for block_id, parts in order.items():
        if sorted(parts) != list(range(1, len(parts) + 1)) and not any(
                chunk.get("parent_chunk_id") for chunk in chunks if chunk.get("block_id") == block_id):
            errors["part_index/part_count mismatch"].append(f"{block_id}: parts {parts}")

    chunked_ids = {block_id for chunk in chunks for block_id in parents_of(chunk)}
    for block in blocks:
        if block["block_id"] not in chunked_ids and block["block_id"] not in excluded_ids:
            errors["block neither chunked nor excluded"].append(block["block_id"])
        if block["block_id"] in chunked_ids and block["block_id"] in excluded_ids:
            errors["block both chunked and excluded"].append(block["block_id"])

    # Character preservation: per chunked block, chunk text chars / source text chars, and the share
    # of source lines that appear in the block's chunks (catches dropped text; prefixes add a little).
    kept = [block for block in blocks if block["block_id"] in chunked_ids]
    source_chars = sum(len(block["text"]) for block in kept)
    chunk_chars = sum(len(chunk.get("text", "")) for chunk in chunks)
    texts_by_block = {}
    for chunk in chunks:
        for block_id in parents_of(chunk):
            texts_by_block.setdefault(block_id, []).append(chunk.get("text", ""))
    lines_total = lines_found = 0
    lost = []
    for block in kept:
        body = "\n".join(texts_by_block.get(block["block_id"], []))
        for line in (line.strip() for line in block["text"].split("\n")):
            if not line:
                continue
            lines_total += 1
            if line in body:
                lines_found += 1
            else:
                lost.append(f"{block['block_id']}: {line[:50]!r}")

    split_counter = Counter(chunk.get("split_method") for chunk in chunks)
    return {
        "path": path,
        "chunks": chunks,
        "excluded": excluded,
        "blocks": len(blocks),
        "per_document": Counter(chunk.get("document_id") for chunk in chunks),
        "split_methods": split_counter,
        "strategy": Counter(chunk.get("strategy") for chunk in chunks),
        "tokens": tokens,
        "embed_tokens": embed_tokens,
        "errors": errors,
        "notes": notes,
        "excluded_count": len(excluded),
        "merged": [chunk for chunk in chunks if chunk.get("merged_block_ids")],
        "split_blocks": sorted({chunk["block_id"] for chunk in chunks if chunk.get("part_count", 1) > 1}),
        "char_ratio": chunk_chars / source_chars if source_chars else 0,
        "source_chars": source_chars,
        "chunk_chars": chunk_chars,
        "line_ratio": lines_found / lines_total if lines_total else 0,
        "lines_total": lines_total,
        "lost_lines": lost,
    }


def summary_rows(result):
    tokens = result["tokens"]
    rows = [
        ("chunks", len(result["chunks"])),
        ("source blocks", result["blocks"]),
        ("excluded blocks", result["excluded_count"]),
        ("merged chunks", len(result["merged"])),
        ("split blocks (part_count > 1)", len(result["split_blocks"])),
    ]
    rows += [(f"chunks {doc}", count) for doc, count in sorted(result["per_document"].items())]
    rows += [(f"split_method {method}", result["split_methods"].get(method, 0)) for method in SPLIT_METHODS
             if result["split_methods"].get(method)]
    rows += [
        ("tokens median", round(statistics.median(tokens)) if tokens else 0),
        ("tokens p90", percentile(tokens, 0.9)),
        ("tokens max", max(tokens, default=0)),
        ("embed_text tokens max", max(result["embed_tokens"], default=0)),
        (f"tokens > {MAX_TOKENS}", sum(token > MAX_TOKENS for token in tokens)),
        (f"tokens < {SMALL_TOKENS}", sum(token < SMALL_TOKENS for token in tokens)),
        ("chunk/block chars", f"{result['char_ratio']:.3f}"),
        ("block lines found in chunks", f"{result['line_ratio']:.4f}"),
        ("errors total", sum(len(items) for items in result["errors"].values())),
    ]
    return rows


def report_one(result, lines):
    lines.append(f"== {rel(result['path'])} (strategy {dict(result['strategy'])})")
    lines.append(f"tokens: {TOKEN_METHOD}")
    lines.append("")
    lines.append("-- summary")
    for name, value in summary_rows(result):
        lines.append(f"{name:<36} {value}")
    lines.append(f"{'chars (chunk / block)':<36} {result['chunk_chars']} / {result['source_chars']}")
    lines.append("")
    lines.append("-- errors (must be 0)")
    for name, items in result["errors"].items():
        lines.append(f"{name:<36} {len(items)}")
        lines.extend(f"    {item}" for item in items[:LIST_LIMIT])
    lines.append("")
    lines.append("-- notes")
    for name, items in result["notes"].items():
        lines.append(f"{name:<36} {len(items)}")
        lines.extend(f"    {item}" for item in items[:LIST_LIMIT])
    lines.append(f"{'block lines not found in chunks':<36} {len(result['lost_lines'])}")
    lines.extend(f"    {item}" for item in result["lost_lines"][:LIST_LIMIT])
    lines.append("")
    lines.append(f"-- excluded blocks ({len(result['excluded'])})")
    for record in result["excluded"]:
        lines.append(f"    {record['block_id']} p{record['pdf_page_start']} {record['title']!r} "
                     f"({record.get('chars', '?')} chars): {record['reason']}")
    lines.append(f"-- merged chunks ({len(result['merged'])})")
    for chunk in result["merged"]:
        lines.append(f"    {chunk['chunk_id']}: {' + '.join(chunk['merged_block_ids'])}")
    lines.append(f"-- split blocks ({len(result['split_blocks'])})")
    parts = Counter(chunk["block_id"] for chunk in result["chunks"] if chunk.get("part_count", 1) > 1)
    for block_id in result["split_blocks"]:
        sizes = [chunk["tokens"] for chunk in result["chunks"] if chunk["block_id"] == block_id]
        lines.append(f"    {block_id}: {parts[block_id]} parts, tokens {sizes}")
    lines.append("")


def report_compare(results, lines):
    lines.append("== side by side")
    names = [Path(result["path"]).name for result in results]
    rows = [dict(summary_rows(result)) for result in results]
    keys = list(dict.fromkeys(key for row in rows for key in row))
    width = max(len(name) for name in names) + 2
    lines.append(f"{'':<36}" + "".join(f"{name:>{width}}" for name in names))
    for key in keys:
        lines.append(f"{key:<36}" + "".join(f"{str(row.get(key, '-')):>{width}}" for row in rows))
    lines.append("")


def determinism(path, blocks_path, tables_path, max_tokens):
    chunks = read_jsonl(path)
    strategy = Counter(chunk["strategy"] for chunk in chunks).most_common(1)[0][0]
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        for run in (1, 2):
            out = Path(tmp) / f"run{run}.jsonl"
            command = [sys.executable, "-m", "pipelines.jb.chunk", "--strategy", strategy,
                       "--blocks", str(blocks_path), "--tables-from", str(tables_path or ""),
                       "--max-tokens", str(max_tokens), "--out", str(out)]
            subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
            runs.append([(chunk["chunk_id"], chunk["text"]) for chunk in read_jsonl(out)])
    given = [(chunk["chunk_id"], chunk["text"]) for chunk in chunks]
    return {
        "strategy": strategy,
        "run1 == run2": runs[0] == runs[1],
        "run1 == file": runs[0] == given,
        "chunks": [len(run) for run in runs],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="one or two chunks_*.jsonl files")
    parser.add_argument("--blocks", default=str(DEFAULT_BLOCKS))
    parser.add_argument("--tables-from", default=str(DEFAULT_TABLES))
    parser.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    parser.add_argument("--determinism", action="store_true", help="rebuild each file twice and compare chunk_id + text")
    parser.add_argument("--out", help="also write the report here")
    args = parser.parse_args(argv)
    if len(args.files) > 2:
        parser.error("give one or two files")

    tables = args.tables_from or None
    results = [analyse(Path(file), args.blocks, tables, args.max_tokens) for file in args.files]
    lines = [f"blocks: {rel(args.blocks)}, table text: {rel(tables) if tables else '-'}", ""]
    for result in results:
        report_one(result, lines)
    if len(results) == 2:
        report_compare(results, lines)
    failed = any(items for result in results for items in result["errors"].values())
    if args.determinism:
        lines.append("== determinism (chunk.py run twice, chunk_id + text)")
        for result in results:
            outcome = determinism(result["path"], args.blocks, tables, args.max_tokens)
            lines.append(f"{rel(result['path'])}: strategy {outcome['strategy']}, chunks {outcome['chunks']}, "
                         f"run1 == run2: {outcome['run1 == run2']}, run1 == file: {outcome['run1 == file']}")
            failed |= not (outcome["run1 == run2"] and outcome["run1 == file"])
        lines.append("")
    lines.append("RESULT: " + ("FAIL" if failed else "OK (errors 0)"))

    text = "\n".join(lines) + "\n"
    sys.stdout.write(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
