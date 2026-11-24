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


# ---------------------------------------------------------------- QSG (Step Q5)

QSG_PARENT_ID = re.compile(r"^(?P<doc>[a-z0-9_]+)#s(?P<step>common|\d+)$")
QSG_CHILD_ID = re.compile(r"^(?P<parent>[a-z0-9_]+#s(?:common|\d+))-b(?P<n>\d+)$")


def qsg_paths(children_path):
    """chunks_qsg[_sup].jsonl -> (parents, excluded, merged children, merged parents, supplement on)."""
    path = Path(children_path)
    sup = path.stem.endswith("_sup")
    suffix = "_sup" if sup else ""
    return (path.with_name(f"chunks_qsg_B{suffix}.jsonl"), path.with_name(f"qsg_excluded{suffix}.jsonl"),
            path.with_name(f"chunks_Dp_qsg{suffix}.jsonl"), path.with_name(f"chunks_B_qsg{suffix}.jsonl"), sup)


def body_lines(record):
    return [line for line in record["text"].split("\n")[2:] if line.strip()]  # skip the 2 header lines


def check_qsg(children_path, determinism_run, lines):
    """Schema, parent agreement, scope and merge checks for one QSG children file. Returns failed."""
    import hashlib

    from pipelines.jb import qsg
    from pipelines.jb.models import load_catalog

    parents_path, excluded_path_, merged_children, merged_parents, sup = qsg_paths(children_path)
    children, parents = read_jsonl(children_path), read_jsonl(parents_path)
    excluded = read_jsonl(excluded_path_) if excluded_path_.exists() else []
    in_scope = {code for code, attrs in load_catalog().items() if attrs["in_scope"]}
    fields = CHUNK_FIELDS + qsg.EXTRA_FIELDS
    by_parent = {p["chunk_id"]: p for p in parents}
    errors = {name: [] for name in (
        "duplicate chunk_id", "missing / extra fields", "chunk_id format", "doc_type != qsg",
        "tokens field != recount", f"tokens > {qsg.MAX_TOKENS}", "empty applicable_models",
        "codes outside the in-scope models", "unknown parent", "pages outside parent",
        "models not in parent", "parent models != union of children", "child line missing in parent",
        "part_index/part_count mismatch", "parent without child", "supplemented flag",
        "merged manual part changed", "merged QSG part != chunks file",
    )}
    for name, records in (("children", children), ("parents", parents)):
        for cid, count in Counter(r["chunk_id"] for r in records).items():
            if count > 1:
                errors["duplicate chunk_id"].append(f"{name}: {cid} x{count}")
    for record in children + parents:
        cid = record.get("chunk_id")
        if tuple(record) != fields:
            errors["missing / extra fields"].append(cid)
        if record.get("doc_type") != "qsg":
            errors["doc_type != qsg"].append(cid)
        if record["tokens"] != count_tokens(record["text"]):
            errors["tokens field != recount"].append(cid)
        if record["tokens"] > qsg.MAX_TOKENS:
            errors[f"tokens > {qsg.MAX_TOKENS}"].append(f"{cid}: {record['tokens']}")
        if not record["applicable_models"]:
            errors["empty applicable_models"].append(cid)
        outside = sorted(set(record["applicable_models"]) - in_scope)
        if outside:
            errors["codes outside the in-scope models"].append(f"{cid}: {outside}")
        if record["supplemented"] and not sup:
            errors["supplemented flag"].append(cid)
    for p in parents:
        m = QSG_PARENT_ID.match(p["chunk_id"])
        if not m or m["doc"] != p["document_id"] or m["step"] != p["step"] or p["parent_chunk_id"] is not None:
            errors["chunk_id format"].append(p["chunk_id"])
    kids = {}
    for c in children:
        m = QSG_CHILD_ID.match(c["chunk_id"])
        if not m or m["parent"] != c["parent_chunk_id"]:
            errors["chunk_id format"].append(c["chunk_id"])
        parent = by_parent.get(c["parent_chunk_id"])
        if parent is None:
            errors["unknown parent"].append(c["chunk_id"])
            continue
        kids.setdefault(parent["chunk_id"], []).append(c)
        if not parent["pdf_page_start"] <= c["pdf_page_start"] <= c["pdf_page_end"] <= parent["pdf_page_end"]:
            errors["pages outside parent"].append(c["chunk_id"])
        if not set(c["applicable_models"]) <= set(parent["applicable_models"]):
            errors["models not in parent"].append(c["chunk_id"])
        parent_body = "\n".join(body_lines(parent))
        missing = [line for line in body_lines(c) if line not in parent_body]
        if missing:
            errors["child line missing in parent"].append(f"{c['chunk_id']}: {missing[0][:40]!r}")
        if c["supplemented"] and not parent["supplemented"]:
            errors["supplemented flag"].append(c["chunk_id"])
    for p in parents:
        group = kids.get(p["chunk_id"], [])
        if not group:
            errors["parent without child"].append(p["chunk_id"])
            continue
        union = {m for c in group for m in c["applicable_models"]}
        if union != set(p["applicable_models"]):
            errors["parent models != union of children"].append(p["chunk_id"])
        if sorted(c["part_index"] for c in group) != list(range(1, len(group) + 1)) and not excluded:
            errors["part_index/part_count mismatch"].append(p["chunk_id"])

    merge_lines = []
    for merged, manual, qsg_file in ((merged_children, qsg.MANUAL_CHILDREN, Path(children_path)),
                                     (merged_parents, qsg.MANUAL_PARENTS, parents_path)):
        if not merged.exists():
            merge_lines.append(f"  {rel(merged)}: not written (run with --merge)")
            continue
        data, manual_bytes = merged.read_bytes(), manual.read_bytes()
        same = data[:len(manual_bytes)] == manual_bytes
        if not same:
            errors["merged manual part changed"].append(rel(merged))
        if data[len(manual_bytes):] != qsg_file.read_bytes():
            errors["merged QSG part != chunks file"].append(rel(merged))
        merge_lines.append(f"  {rel(merged)}: manual {rel(manual)} sha256 {hashlib.sha256(manual_bytes).hexdigest()[:16]}… "
                           f"prefix {'same' if same else 'DIFFERENT'}, lines {data.count(b'\n')} "
                           f"= {manual_bytes.count(b'\n')} manual + {data.count(b'\n') - manual_bytes.count(b'\n')} qsg")

    tokens = [r["tokens"] for r in children]
    lines.append(f"== QSG {rel(children_path)} (parents {rel(parents_path)}, supplement {'on' if sup else 'off'})")
    for doc in sorted({r["document_id"] for r in parents}):
        dc = [r["tokens"] for r in children if r["document_id"] == doc]
        lines.append(f"  {doc}: parents {sum(r['document_id'] == doc for r in parents)}, children {len(dc)}, "
                     f"child tokens min/median/max {min(dc)}/{statistics.median(dc):g}/{max(dc)}")
    lines.append(f"  excluded: {len(excluded)}" + "".join(f"\n    {e['chunk_id']}: {e['reason']}" for e in excluded))
    over = [f"{r['chunk_id']} {r['tokens']}" for r in children + parents if r["tokens"] > qsg.WARN_TOKENS]
    lines.append(f"  note: tokens > {qsg.WARN_TOKENS} (kept whole, 4.3 decision): {len(over)}")
    lines.extend(f"    {item}" for item in over)
    lines.append(f"  supplemented chunks: children {sum(r['supplemented'] for r in children)}, "
                 f"parents {sum(r['supplemented'] for r in parents)}")
    lines.append(f"  tokens (children): {min(tokens)}–{max(tokens)}")
    lines.append("  merge:")
    lines.extend(merge_lines)
    lines.append("  errors:")
    for name, items in errors.items():
        lines.append(f"    {name}: {len(items)}" + "".join(f"\n      {item}" for item in items[:LIST_LIMIT]))
    failed = any(errors.values())
    if determinism_run:
        outs = []
        with tempfile.TemporaryDirectory() as tmp:
            for run in ("run1", "run2"):
                command = [sys.executable, "-m", "pipelines.jb.qsg", "--merge", "--out-dir", str(Path(tmp) / run),
                           "--supplement", "on" if sup else "off"]
                subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
                outs.append({p.name: p.read_bytes() for p in sorted((Path(tmp) / run).iterdir())})
        given = {name: (Path(children_path).parent / name).read_bytes() for name in outs[0]
                 if (Path(children_path).parent / name).exists()}
        same_runs, same_file = outs[0] == outs[1], outs[0] == given
        lines.append(f"  determinism (qsg.py --merge run twice, all {len(outs[0])} files byte-compared): "
                     f"run1 == run2: {same_runs}, run1 == files: {same_file}")
        failed |= not (same_runs and same_file)
    lines.append("")
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="one or two chunks_*.jsonl files (with --qsg: chunks_qsg*.jsonl files)")
    parser.add_argument("--qsg", action="store_true",
                        help="check QSG chunk files from pipelines/jb/qsg.py (parents, excluded and merged files are found by name)")
    parser.add_argument("--blocks", default=str(DEFAULT_BLOCKS))
    parser.add_argument("--tables-from", default=str(DEFAULT_TABLES))
    parser.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    parser.add_argument("--determinism", action="store_true", help="rebuild each file twice and compare chunk_id + text")
    parser.add_argument("--out", help="also write the report here")
    args = parser.parse_args(argv)
    if args.qsg:
        lines = []
        failed = False
        for file in args.files:
            failed |= check_qsg(Path(file), args.determinism, lines)
        lines.append("RESULT: " + ("FAIL" if failed else "OK (errors 0)"))
        text = "\n".join(lines) + "\n"
        sys.stdout.write(text)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8", newline="\n")
        return 1 if failed else 0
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
