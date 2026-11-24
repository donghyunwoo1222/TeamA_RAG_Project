"""Build and search parent/child chunks from the existing SA page index."""

import argparse
import gzip
import json
import re
import tempfile
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .retrieval import MODEL, bm25_ranking, bm25_weights, models_in, search_query, terms


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PAGE_INDEX = DATA_DIR / ".indexes" / "sa" / "pages.json.gz"
STRUCTURED_INDEX = DATA_DIR / ".indexes" / "sa" / "structured.json.gz"
HOME = re.compile(r"^Home\s*>\s*(.+)$", re.I)
STEP = re.compile(r"^\d+\.\s+")
CALLOUT = re.compile(r"^(?:중요|참고|경고|주의)$")
MODEL_ONLY = re.compile(r"^[A-Z0-9\-/\s]+$", re.ASCII)
MAX_CHILD_CHARS = 900
MAX_CONTEXT_CHARS = 7000
SEARCH_CHILD_LIMIT = 50
MAX_SELECTED_CHILDREN = 3
NEIGHBOR_RADIUS = 1


def read_page_index():
    with gzip.open(PAGE_INDEX, "rt", encoding="utf-8") as stream:
        return json.load(stream)["chunks"]


def page_lines(chunk):
    return [
        {"page": chunk["pdf_page"], "text": line.strip()}
        for line in chunk["text"].splitlines() if line.strip()
    ]


def is_model_marker(text):
    if text.startswith(">>") or not MODEL_ONLY.fullmatch(text):
        return False
    found = MODEL.findall(text)
    return bool(found) and not MODEL.sub("", text).strip("/ ")


def sections(pages):
    current = None
    for chunk in pages:
        lines = page_lines(chunk)
        match = HOME.match(lines[0]["text"]) if lines else None
        if match:
            if current is not None:
                yield current
            path = tuple(part.strip() for part in match.group(1).split(">"))
            current = {
                "document_id": chunk["document_id"],
                "section_path": path,
                "lines": [],
            }
        elif current is None or current["document_id"] != chunk["document_id"]:
            if current is not None:
                yield current
            current = {
                "document_id": chunk["document_id"],
                "section_path": (),
                "lines": [],
            }
        current["lines"].extend(lines)
    if current is not None:
        yield current


def parent_groups(section):
    lines = section["lines"]
    markers = [index for index, line in enumerate(lines) if is_model_marker(line["text"])]
    if not markers:
        return [((), lines)]
    preamble = lines[:markers[0]]
    groups = []
    for position, start in enumerate(markers):
        end = markers[position + 1] if position + 1 < len(markers) else len(lines)
        marker = lines[start]["text"]
        groups.append((tuple(sorted(models_in(marker))), preamble + lines[start:end]))
    return groups


def logical_blocks(lines):
    blocks = []
    current = []
    for line in lines:
        starts = STEP.match(line["text"]) or CALLOUT.match(line["text"])
        if starts and current:
            blocks.append(current)
            current = []
        current.append(line)
    if current:
        blocks.append(current)
    return blocks


def pack_blocks(blocks):
    packed = []
    current = []
    current_chars = 0
    for block in blocks:
        size = sum(len(line["text"]) + 1 for line in block)
        if size > MAX_CHILD_CHARS:
            if current:
                packed.append(current)
                current = []
                current_chars = 0
            piece = []
            piece_chars = 0
            for line in block:
                line_size = len(line["text"]) + 1
                if piece and piece_chars + line_size > MAX_CHILD_CHARS:
                    packed.append(piece)
                    piece = []
                    piece_chars = 0
                piece.append(line)
                piece_chars += line_size
            if piece:
                packed.append(piece)
            continue
        if current and current_chars + size > MAX_CHILD_CHARS:
            packed.append(current)
            current = []
            current_chars = 0
        current.extend(block)
        current_chars += size
    if current:
        packed.append(current)
    return packed


def lines_text(lines, *, page_labels=False):
    output = []
    last_page = None
    for line in lines:
        if page_labels and line["page"] != last_page:
            output.append(f"[PDF p.{line['page']}]")
            last_page = line["page"]
        output.append(line["text"])
    return "\n".join(output)


def make_index(pages):
    parents = []
    children = []
    parent_number = 0
    for section in sections(pages):
        title = section["section_path"][-1] if section["section_path"] else "문서"
        for applicable_models, lines in parent_groups(section):
            if not lines:
                continue
            parent_number += 1
            parent_id = f"{section['document_id']}#section-{parent_number:04d}"
            parent = {
                "parent_id": parent_id,
                "document_id": section["document_id"],
                "title": title,
                "section_path": section["section_path"],
                "applicable_models": applicable_models,
                "source_pages": sorted({line["page"] for line in lines}),
                "child_ids": [],
            }
            for child_number, block in enumerate(pack_blocks(logical_blocks(lines)), 1):
                child_id = f"{parent_id}/child-{child_number:03d}"
                prefix = [f"제목: {title}"]
                if applicable_models:
                    prefix.append("관련 모델: " + ", ".join(applicable_models))
                body = lines_text(block)
                child = {
                    "chunk_id": child_id,
                    "parent_id": parent_id,
                    "document_id": section["document_id"],
                    "position": child_number - 1,
                    "source_pages": sorted({line["page"] for line in block}),
                    "text": "\n".join(prefix + [body]),
                    "body": lines_text(block, page_labels=True),
                    "applicable_models": applicable_models,
                }
                parent["child_ids"].append(child_id)
                children.append(child)
            parents.append(parent)
    return {"version": 1, "parents": parents, "children": children}


def build_structured_index():
    from . import dataset_version
    if dataset_version() != "v1":
        raise ValueError("sa: v2 structured build is not validated; use the separate v2 page index")
    data = make_index(read_page_index())
    STRUCTURED_INDEX.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STRUCTURED_INDEX.parent, delete=False) as stream:
        pending = Path(stream.name)
    try:
        with gzip.open(pending, "wt", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
        pending.replace(STRUCTURED_INDEX)
    finally:
        pending.unlink(missing_ok=True)
    load_structured_index.cache_clear()
    structured_weights.cache_clear()
    print(
        f"sa: structured index has {len(data['parents'])} parents and "
        f"{len(data['children'])} children in {STRUCTURED_INDEX}"
    )


@lru_cache(maxsize=1)
def load_structured_index(path, modified_ns):
    del modified_ns
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def structured_location():
    if not STRUCTURED_INDEX.is_file():
        raise FileNotFoundError(
            f"{STRUCTURED_INDEX} missing. Run python -m pipelines.sa.structured --build first."
        )
    return STRUCTURED_INDEX, STRUCTURED_INDEX.stat().st_mtime_ns


@lru_cache(maxsize=1)
def structured_weights(path, modified_ns):
    data = load_structured_index(path, modified_ns)
    return bm25_weights(data["children"])


def parent_packets(data, child_ranking, *, limit, query_models, model_filter):
    children = data["children"]
    parents = {parent["parent_id"]: parent for parent in data["parents"]}
    child_by_id = {child["chunk_id"]: child for child in children}
    candidates = defaultdict(list)
    scores = defaultdict(float)
    for rank, child_index in enumerate(child_ranking[:SEARCH_CHILD_LIMIT], 1):
        child = children[child_index]
        candidates[child["parent_id"]].append((rank, child))
        scores[child["parent_id"]] += 1 / (60 + rank)

    ordered = sorted(scores, key=lambda parent_id: -scores[parent_id])
    if model_filter and query_models:
        ordered = sorted(
            ordered,
            key=lambda parent_id: not query_models.intersection(
                set(parents[parent_id]["applicable_models"])
                or set().union(*(models_in(child_by_id[cid]["text"]) for cid in parents[parent_id]["child_ids"]))
            ),
        )

    bundles = []
    for parent_id in ordered[:limit]:
        parent = parents[parent_id]
        siblings = [child_by_id[child_id] for child_id in parent["child_ids"]]
        chosen = [child for _, child in sorted(candidates[parent_id])[:MAX_SELECTED_CHILDREN]]
        positions = set()
        for child in chosen:
            start = max(0, child["position"] - NEIGHBOR_RADIUS)
            end = min(len(siblings), child["position"] + NEIGHBOR_RADIUS + 1)
            positions.update(range(start, end))
        included = [siblings[position] for position in sorted(positions)]
        header = [f"제목: {parent['title']}"]
        if parent["applicable_models"]:
            header.append("관련 모델: " + ", ".join(parent["applicable_models"]))
        def packet(child):
            return {
                "chunk_id": child["chunk_id"],
                "parent_id": parent_id,
                "document_id": parent["document_id"],
                "pdf_page": child["source_pages"][0],
                "source_pages": child["source_pages"],
                "text": "\n".join(header + [child["body"]]),
                "button_glyphs_fixed": True,
            }

        primary = chosen[:1]
        primary_ids = {child["chunk_id"] for child in primary}
        bundles.append((
            [packet(child) for child in primary],
            [packet(child) for child in chosen[1:]]
            + [packet(child) for child in included if child["chunk_id"] not in primary_ids
               and child not in chosen[1:]],
        ))

    packets = []
    used_chars = 0
    for group in (0, 1):
        for bundle in bundles:
            for packet in bundle[group]:
                size = len(packet["text"])
                if packets and used_chars + size > MAX_CONTEXT_CHARS:
                    continue
                packets.append(packet)
                used_chars += size
    return packets


def search_structured(question, *, limit=5, model_filter=True):
    path, modified_ns = structured_location()
    data = load_structured_index(path, modified_ns)
    ranking = bm25_ranking(
        structured_weights(path, modified_ns),
        terms(search_query(question)),
    )
    return parent_packets(
        data, ranking, limit=limit, query_models=models_in(question), model_filter=model_filter,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    if not args.build:
        parser.error("use --build")
    build_structured_index()


if __name__ == "__main__":
    main()
