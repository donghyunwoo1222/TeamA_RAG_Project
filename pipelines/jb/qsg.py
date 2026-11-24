"""Quick setup guide (QSG) adapter, Step Q5 of docs/jb-qsg-chunking-strategy.md.

Reads the reviewed region spec (pipelines/jb/qsg_spec.json), takes the PDF text blocks inside each
step / branch region and writes one parent per step and one child per branch (a step without
branches gets one child with the parent's text). The manual path (parse.py / chunk.py) is untouched.

Usage (repository root):
    .venv/Scripts/python.exe -m pipelines.jb.qsg [--supplement on|off] [--out-dir DIR] [--merge]

Outputs in --out-dir (default pipelines/jb/artifacts/qsg/), "_sup" added when --supplement on:
    chunks_qsg.jsonl      children (searched)
    chunks_qsg_B.jsonl    parents (one per step)
    qsg_excluded.jsonl    chunks with no in-scope model left
    --merge: chunks_Dp_qsg.jsonl = manual chunks_Dp.jsonl + children,
             chunks_B_qsg.jsonl  = manual chunks_B.jsonl + parents (manual bytes copied unchanged)

Choices made in Q5 (spec_review.md 5절):
  - inkjet step 2: the 2-A / 2-B branches hold only their model line, so they stay in one child
    (MERGED_BRANCHES); the child is tagged with the union of the branch models.
  - laser step 8 "LCD DCP 모델의 경우" (text entry) is its own child.
  - inline conditions (a single line inside a block) only stay in the text; tags are not narrowed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pymupdf

from pipelines.jb import models as catalog_models
from pipelines.jb.chunk import CHUNK_FIELDS, count_tokens, write_jsonl

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "pipelines" / "jb" / "qsg_spec.json"
ARTIFACTS = ROOT / "pipelines" / "jb" / "artifacts"
DEFAULT_OUT = ARTIFACTS / "qsg"
MANUAL_CHILDREN = ARTIFACTS / "chunks_Dp.jsonl"
MANUAL_PARENTS = ARTIFACTS / "chunks_B.jsonl"

TOL = 1.0
# A QSG step is one task, so it is not cut by tokens (2026-11-24 decision, strategy 4.3). 400 is only a
# warning; the build stops above MAX_TOKENS (the manual parent limit, check_chunks default).
WARN_TOKENS = 400
MAX_TOKENS = 2048
DOC_LABEL = "빠른 설정 가이드"
FAMILY_LABEL = {"inkjet": "잉크젯", "laser": "레이저"}
EXTRA_FIELDS = ("doc_type", "step", "condition_text", "supplemented")
MERGED_BRANCHES = {("cv_dcpt830dw_kor_qsg_a", "2")}
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII)
LETTER_REF = re.compile(r"(?<![0-9A-Za-z])([a-m]) ?단계로")
BRACKET = re.compile(r"\[[^\]]*\]")
ATTRS = ("display", "wired_lan", "wireless")


class QSGError(ValueError):
    pass


# ---------------------------------------------------------------- geometry / blocks

def norm(text):
    return " ".join(text.split())


def inside(b, r):
    return b[0] >= r[0] - TOL and b[1] >= r[1] - TOL and b[2] <= r[2] + TOL and b[3] <= r[3] + TOL


def overlaps(b, r):
    return min(b[2], r[2]) - max(b[0], r[0]) > TOL and min(b[3], r[3]) - max(b[1], r[1]) > TOL


def extract_blocks(pdf_path):
    """Text blocks of a PDF: [{page, bno, bbox, text}] (text whitespace-normalised)."""
    out = []
    with pymupdf.open(pdf_path) as pdf:
        for pno, page in enumerate(pdf, start=1):
            for x0, y0, x1, y1, text, bno, btype in page.get_text("blocks"):
                if btype == 0 and norm(text):
                    out.append({"page": pno, "bno": bno, "bbox": (x0, y0, x1, y1), "text": norm(text)})
    return out


def ignore_match(rule, block):
    if "pages" in rule and block["page"] not in rule["pages"]:
        return False
    if "bbox" in rule and not inside(block["bbox"], rule["bbox"]):
        return False
    return not ("pattern" in rule and not re.fullmatch(rule["pattern"], block["text"]))


def where(doc_id, block):
    return f"{doc_id} p{block['page']}[{block['bno']}] {tuple(round(v, 1) for v in block['bbox'])} {block['text'][:50]!r}"


def assign(doc, blocks):
    """Attach each non-ignored block to exactly one step (and at most one branch of that step).
    Returns {step: [(region index, block, branch or None)]}. Raises QSGError for a block in no
    region, in regions of two steps / two branches, or straddling a region edge."""
    doc_id = doc["document_id"]
    out = {s["step"]: [] for s in doc["steps"]}
    for block in blocks:
        rules = [r["id"] for r in doc.get("ignore", []) if ignore_match(r, block)]
        if len(rules) > 1:
            raise QSGError(f"several ignore rules {rules}: {where(doc_id, block)}")
        if rules:
            continue
        hits, cuts = [], []
        for step in doc["steps"]:
            for index, region in enumerate(step["regions"]):
                if region["page"] != block["page"]:
                    continue
                if inside(block["bbox"], region["bbox"]):
                    hits.append((step, index))
                elif overlaps(block["bbox"], region["bbox"]):
                    cuts.append(step["step"])
        if cuts:
            raise QSGError(f"block straddles a region of step {sorted(set(cuts))}: {where(doc_id, block)}")
        steps = {step["step"] for step, _ in hits}
        if not steps:
            raise QSGError(f"block in no region: {where(doc_id, block)}")
        if len(steps) > 1:
            raise QSGError(f"block in regions of several steps {sorted(steps)}: {where(doc_id, block)}")
        step, index = hits[0]
        branch_hits, branch_cuts = set(), set()
        for branch in step.get("branches", []):
            for region in branch["regions"]:
                if region["page"] != block["page"]:
                    continue
                if inside(block["bbox"], region["bbox"]):
                    branch_hits.add(branch["branch"])
                elif overlaps(block["bbox"], region["bbox"]):
                    branch_cuts.add(branch["branch"])
        if branch_cuts or len(branch_hits) > 1:
            raise QSGError(f"block straddles / repeats branches {sorted(branch_cuts | branch_hits)} "
                           f"in step {step['step']}: {where(doc_id, block)}")
        out[step["step"]].append((index, block, next(iter(branch_hits), None)))
    for items in out.values():
        items.sort(key=lambda item: (item[0], item[1]["bbox"][1], item[1]["bbox"][0]))
    return out


# ---------------------------------------------------------------- text rules (5.2, 5.3)

def circled(number):
    return chr(0x2460 + int(number) - 1)


def step_label(doc, step):
    if step == "common":
        return "공통"
    return circled(step) if doc.get("step_letter_map") else step


def convert_letters(text, letter_map, step_head=None):
    """Inkjet: a leading step letter of the step's head block (step_head = the letter) and in-text
    references "f 단계로" become circled numbers. Returns (text, references converted)."""
    if not letter_map:
        return text, 0
    if step_head and re.match(rf"{step_head} ", text):
        text = circled(letter_map[step_head]) + " " + text[len(step_head) + 1:]
    count = 0

    def ref(match):
        nonlocal count
        count += 1
        return circled(letter_map[match.group(1)]) + "단계로"

    return LETTER_REF.sub(ref, text), count


def loose(text):
    """Regex matching text with any whitespace (or none) between its characters."""
    return r"\s*".join(re.escape(ch) for ch in re.sub(r"\s+", "", text))


def apply_supplement(text, target, supplement):
    """Insert the bracketed icon names of `supplement` at `target` inside `text` (whitespace-
    insensitive). Brackets already in the target are original text. Returns the new text or None."""
    span = re.search(loose(target), text)
    if not span:
        return None
    # Only the added tokens are inserted; the original characters (and their spaces) stay as they are.
    target_flat = re.sub(r"\s+", "", target)
    pattern, added, last = [], [], 0
    for token in BRACKET.finditer(supplement):
        if re.sub(r"\s+", "", token.group()) in target_flat:
            continue  # bracketed text that is already in the original
        pattern.append(loose(supplement[last:token.start()]))
        pattern.append("()")
        spaced = supplement[token.end():token.end() + 1].isspace()
        added.append(token.group() + (" " if spaced else ""))
        last = token.end()
    pattern.append(loose(supplement[last:]))
    piece = re.search(r"\s*".join(p for p in pattern if p), text[span.start():span.end()])
    if not piece or not added:
        return None
    for index in range(len(added), 0, -1):
        at = span.start() + piece.start(index)
        while at < len(text) and text[at].isspace():
            at += 1  # put the token after the original space, right before the next word
        text = text[:at] + added[index - 1] + text[at:]
    return text


# ---------------------------------------------------------------- models

def document_models(doc, assigned):
    """Model codes printed in the common (cover) step, in print order; all must be in the catalog."""
    catalog = catalog_models.load_catalog()
    text = " ".join(block["text"] for _, block, _ in assigned["common"])
    codes = list(dict.fromkeys(MODEL.findall(text)))
    unknown = [code for code in codes if code not in catalog]
    if unknown or not codes:
        raise QSGError(f"{doc['document_id']}: cover models unknown {unknown} / none found")
    return codes


def condition_models(condition_text, doc_models):
    """models_for_condition over the cover models whose display / LAN / wireless are known; models
    with null attributes (not in either manual, all out of scope) cannot be decided and are left out."""
    catalog = catalog_models.load_catalog()
    known = [code for code in doc_models if all(catalog[code][key] is not None for key in ATTRS)]
    return catalog_models.models_for_condition(condition_text, known)


def has_label(text):
    return bool(text) and bool(catalog_models.CONDITION.search(text))


def raw_for(doc_models, step, branch):
    """(models before the scope filter, model_source) for a step and one of its branches (or None)."""
    pool, source = list(doc_models), "qsg_document"
    if step.get("models"):
        pool, source = [m for m in doc_models if m in step["models"]] or list(step["models"]), "qsg_spec_models"
    elif has_label(step.get("condition_text")):
        pool, source = list(condition_models(step["condition_text"], doc_models)), "qsg_condition"
    if branch is None:
        return pool, source
    if branch.get("models"):
        chosen = [m for m in pool if m in branch["models"]]
        return chosen, "qsg_spec_models"
    if has_label(branch.get("condition_text")):
        allowed = set(condition_models(branch["condition_text"], doc_models))
        return [m for m in pool if m in allowed], "qsg_condition"
    return pool, source


# ---------------------------------------------------------------- build

def header(doc, family, step, condition, models):
    line = f"[{DOC_LABEL} · {FAMILY_LABEL[family]}] {step_label(doc, step['step'])} {step['title']}"
    if condition:
        line += f" > {condition}"
    return line + "\n적용 모델: " + (", ".join(models) if models else "-")


def make_record(doc, family, step, *, chunk_id, parent_id, condition, section_extra, body, pages,
                raw, source, in_scope, split_method, part_index, part_count, supplemented):
    models = [m for m in raw if m in in_scope]
    text = header(doc, family, step, condition, models) + "\n" + body
    printed = pages[0] if doc.get("step_letter_map") else None
    record = {
        "chunk_id": chunk_id, "strategy": "qsg", "document_id": doc["document_id"], "document_type": "qsg",
        "source_url": None, "version": None, "collected_at": None, "dataset_version": None,
        "block_id": parent_id or chunk_id, "merged_block_ids": [], "parent_chunk_id": parent_id,
        "section_path": [DOC_LABEL, f"{step_label(doc, step['step'])} {step['title']}"] + section_extra,
        "title": step["title"], "pdf_page_start": pages[0], "pdf_page_end": pages[-1],
        "printed_page_start": printed, "applicable_models": models, "raw_models": list(raw),
        "model_source": source, "split_method": split_method, "part_index": part_index,
        "part_count": part_count, "text": text, "embed_text": text, "tokens": count_tokens(text),
        "related_sections": [DOC_LABEL],
        "doc_type": "qsg", "step": step["step"], "condition_text": condition, "supplemented": supplemented,
    }
    assert tuple(record) == CHUNK_FIELDS + EXTRA_FIELDS
    if record["tokens"] > MAX_TOKENS:
        raise QSGError(f"{chunk_id}: {record['tokens']} tokens > {MAX_TOKENS}; split the step in the spec")
    return record


def clean_blocks(doc, assigned, supplement):
    """Apply the letter map and (optionally) the supplements to the assigned blocks in place.
    Returns {id(block): True} for supplemented blocks."""
    letter_map = doc.get("step_letter_map") or {}
    head_letter = {v: k for k, v in letter_map.items()}
    refs = 0
    for step_id, items in assigned.items():
        for position, (_, block, _) in enumerate(items):
            block["text"], n = convert_letters(block["text"], letter_map,
                                               head_letter.get(step_id) if position == 0 else None)
            refs += n
    if letter_map and refs != len(doc.get("letter_refs", [])):
        raise QSGError(f"{doc['document_id']}: {refs} step-letter references converted, "
                       f"spec lists {len(doc.get('letter_refs', []))}")
    touched = {}
    if not supplement:
        return touched
    for sup in doc.get("supplements", []):
        if sup["kind"] == "step_ref" and letter_map and LETTER_REF.search(sup["target"]):
            continue  # already turned into a circled number by the letter map
        items = assigned[sup["step"]]
        for _, block, branch in items:
            if sup.get("branch") and branch != sup["branch"]:
                continue
            new = apply_supplement(block["text"], sup["target"], sup["supplement"])
            if new is not None:
                block["text"] = new
                touched[id(block)] = True
                break
        else:
            raise QSGError(f"{doc['document_id']} supplement target not found in step {sup['step']}: {sup['target']}")
    return touched


def build_document(doc, supplement=False, blocks=None):
    """-> (children, parents, excluded) for one spec document."""
    if blocks is None:
        blocks = extract_blocks(ROOT / doc["source_pdf"])
    assigned = assign(doc, blocks)
    touched = clean_blocks(doc, assigned, supplement)
    doc_models = document_models(doc, assigned)
    catalog = catalog_models.load_catalog()
    family = catalog[doc_models[0]]["family"]
    in_scope = {code for code, attrs in catalog.items() if attrs["in_scope"]}
    children, parents, excluded = [], [], []

    for step in doc["steps"]:
        items = assigned[step["step"]]
        if not items:
            raise QSGError(f"{doc['document_id']} step {step['step']}: no text block")
        parent_id = f"{doc['document_id']}#s{step['step']}"
        merged = (doc["document_id"], step["step"]) in MERGED_BRANCHES
        branches = [] if merged else step.get("branches", [])

        groups = []  # (branch or None, blocks)
        if branches:
            for branch in branches:
                groups.append((branch, [b for _, b, name in items if name in (None, branch["branch"])]))
        else:
            groups.append((None, [b for _, b, _ in items]))

        child_records = []
        for n, (branch, chosen) in enumerate(groups, start=1):
            if branch is None and merged:
                raw = list(dict.fromkeys(m for br in step["branches"] for m in raw_for(doc_models, step, br)[0]))
                raw = [m for m in doc_models if m in raw]
                source = "qsg_spec_models"
            else:
                raw, source = raw_for(doc_models, step, branch)
            condition = branch["condition_text"] if branch else step.get("condition_text")
            child_records.append(make_record(
                doc, family, step, chunk_id=f"{parent_id}-b{n}", parent_id=parent_id, condition=condition,
                section_extra=[branch["condition_text"]] if branch else [],
                body="\n".join(b["text"] for b in chosen),
                pages=sorted({b["page"] for b in chosen}), raw=raw, source=source, in_scope=in_scope,
                split_method="qsg_branch" if branch else "qsg_step", part_index=n, part_count=len(groups),
                supplemented=any(id(b) in touched for b in chosen)))

        kept = [c for c in child_records if c["applicable_models"]]
        for c in child_records:
            if not c["applicable_models"]:
                excluded.append({"chunk_id": c["chunk_id"], "document_id": c["document_id"], "step": c["step"],
                                 "condition_text": c["condition_text"], "raw_models": c["raw_models"],
                                 "reason": "no in-scope model", "text": c["text"]})
        all_blocks = [b for _, b, _ in items]
        raw_parent = [m for m in doc_models if any(m in c["raw_models"] for c in child_records)]
        parent = make_record(
            doc, family, step, chunk_id=parent_id, parent_id=None,
            condition=step.get("condition_text"), section_extra=[],
            body="\n".join(b["text"] for b in all_blocks), pages=sorted({b["page"] for b in all_blocks}),
            raw=raw_parent, source=child_records[0]["model_source"] if len(child_records) == 1 else "qsg_branch_union",
            in_scope={m for c in kept for m in c["applicable_models"]}, split_method="qsg_step",
            part_index=1, part_count=1, supplemented=any(id(b) in touched for b in all_blocks))
        if kept:
            children.extend(kept)
            parents.append(parent)
        else:
            excluded.append({"chunk_id": parent_id, "document_id": doc["document_id"], "step": step["step"],
                             "condition_text": step.get("condition_text"), "raw_models": raw_parent,
                             "reason": "parent: every child excluded", "text": parent["text"]})
    return children, parents, excluded


def load_spec(path=SPEC):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if not str(spec.get("status", "")).startswith("reviewed"):
        raise QSGError(f"spec status is {spec.get('status')!r}, not reviewed")
    for doc in spec["documents"]:
        if doc.get("unresolved"):
            raise QSGError(f"{doc['document_id']}: unresolved items remain")
    return spec


def build(spec, supplement=False):
    children, parents, excluded = [], [], []
    for doc in spec["documents"]:
        c, p, e = build_document(doc, supplement)
        children += c
        parents += p
        excluded += e
    return children, parents, excluded


def output_names(supplement):
    suffix = "_sup" if supplement else ""
    return {key: f"{stem}{suffix}.jsonl" for key, stem in (
        ("children", "chunks_qsg"), ("parents", "chunks_qsg_B"), ("excluded", "qsg_excluded"),
        ("merged_children", "chunks_Dp_qsg"), ("merged_parents", "chunks_B_qsg"))}


def merge_file(manual_path, records, out_path):
    """Manual bytes copied unchanged, then the QSG records (same JSON form as chunk.write_jsonl)."""
    data = Path(manual_path).read_bytes()
    if data and not data.endswith(b"\n"):
        raise QSGError(f"{manual_path} does not end with a newline")
    tail = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8")
    Path(out_path).write_bytes(data + tail)


def main(argv=None):
    global MAX_TOKENS
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--supplement", choices=("on", "off"), default="off")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--spec", default=str(SPEC))
    parser.add_argument("--manual-children", default=str(MANUAL_CHILDREN))
    parser.add_argument("--manual-parents", default=str(MANUAL_PARENTS))
    parser.add_argument("--max-tokens", type=int, default=None,
                        help=f"stop above this many tokens (default {MAX_TOKENS}; {WARN_TOKENS}+ is a warning)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.max_tokens is not None:
        MAX_TOKENS = args.max_tokens

    supplement = args.supplement == "on"
    children, parents, excluded = build(load_spec(args.spec), supplement)
    out = Path(args.out_dir)
    names = output_names(supplement)
    write_jsonl(out / names["children"], children)
    write_jsonl(out / names["parents"], parents)
    write_jsonl(out / names["excluded"], excluded)
    if args.merge:
        merge_file(args.manual_children, children, out / names["merged_children"])
        merge_file(args.manual_parents, parents, out / names["merged_parents"])
    print(f"supplement {args.supplement}: children {len(children)}, parents {len(parents)}, excluded {len(excluded)}, "
          f"max tokens {max(c['tokens'] for c in children + parents)}")
    over = [r for r in children + parents if r["tokens"] > WARN_TOKENS]
    print(f"  warning: {len(over)} chunks over {WARN_TOKENS} tokens (kept whole): "
          + ", ".join(f"{r['chunk_id']} {r['tokens']}" for r in over))
    for key, name in names.items():
        if (out / name).exists() and (args.merge or not key.startswith("merged")):
            print(f"  wrote {(out / name).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
