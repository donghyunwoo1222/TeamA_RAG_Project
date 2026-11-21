"""Quality checks for blocks_*.jsonl produced by pipelines/jb/parse.py.

Usage (repository root):
    # report for one file (saved with --out)
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_parse.py pipelines/jb/artifacts/blocks_base.jsonl --out pipelines/jb/artifacts/check_base.txt

    # side-by-side comparison of two files
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_parse.py pipelines/jb/artifacts/blocks_base.jsonl pipelines/jb/artifacts/blocks_c2.jsonl

    # write the tagging review sheet from the first file (never overwrites filled answers without --force)
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/check_parse.py pipelines/jb/artifacts/blocks_base.jsonl --make-tag-review

If tag_review.csv has correct_models filled in, tagging accuracy is reported for every file.
"""

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from pipelines.jb.parse import DOCUMENTS, RELATED_MODELS  # noqa: E402

SHORT_CHARS = 70  # about 50 tokens
SOURCES = ("default", "related_models", "group_heading", "inherited")
TARGETS = {doc: set(cfg["targets"]) for doc, cfg in DOCUMENTS.items()}
OUT_OF_SCOPE = {doc: set(cfg["out_of_scope"]) for doc, cfg in DOCUMENTS.items()}
ALL_TARGETS = set().union(*TARGETS.values())
TAG_REVIEW = HERE / "tag_review.csv"
TAG_COLUMNS = ["block_id", "document_id", "pdf_page_start", "title", "applicable_models", "correct_models", "note"]
LIST_LIMIT = 15


# --------------------------------------------------------------------------- loading


def read_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise SystemExit(f"{path}:{number}: invalid JSON ({error})")
    return rows


def excluded_path(path):
    path = Path(path)
    return path.with_name(f"{path.stem}_excluded.jsonl")


def base_id(block_id):
    return re.sub(r"-g\d+$", "", block_id)


def page_missing(block):
    value = block.get("pdf_page_start")
    return not isinstance(value, int) or isinstance(value, bool) or value < 1


def models(block):
    value = block.get("applicable_models")
    return value if isinstance(value, list) else []


# --------------------------------------------------------------------------- metrics


def related_model_pages(data_dir):
    """Pages with a "관련 모델:" line, counted straight from the PDFs (independent of the parser)."""
    try:
        import pymupdf
    except ImportError:
        return {}
    counts = {}
    for doc_id in DOCUMENTS:
        path = data_dir / f"{doc_id}.pdf"
        if not path.exists():
            continue
        with pymupdf.open(path) as pdf:
            counts[doc_id] = sum(
                1 for page in pdf if any(RELATED_MODELS.match(line) for line in page.get_text().splitlines())
            )
    return counts


def doc_metrics(blocks, excluded, doc_id):
    blocks = [b for b in blocks if b.get("document_id") == doc_id]
    excluded = [b for b in excluded if b.get("document_id") == doc_id]
    sources = Counter(b.get("model_source") for b in blocks)
    targets = TARGETS.get(doc_id, set())
    related_sections = {
        base_id(b["block_id"]) for b in blocks + excluded
        if b.get("model_source") == "related_models"
        or any(RELATED_MODELS.match(line) for line in b.get("text", "").splitlines())
    }
    m = {
        "blocks": len(blocks),
        "sections (block_id base)": len({base_id(b["block_id"]) for b in blocks}),
        "excluded entries": len(excluded),
        "pdf_page_start missing": sum(page_missing(b) for b in blocks),
        f"text < {SHORT_CHARS} chars": sum(len(b.get("text", "")) < SHORT_CHARS for b in blocks),
        "title only (no body)": sum(len(b.get("text", "").strip().splitlines()) <= 1 for b in blocks),
        "applicable_models empty": sum(not models(b) for b in blocks),
        "code outside 10 targets": sum(any(c not in ALL_TARGETS for c in models(b)) for b in blocks),
        "code of other document": sum(any(c in ALL_TARGETS and c not in targets for c in models(b)) for b in blocks),
        "duplicate block_id": sum(n - 1 for n in Counter(b["block_id"] for b in blocks).values() if n > 1),
    }
    for source in SOURCES:
        m[f"model_source {source}"] = sources.get(source, 0)
    other = sum(n for s, n in sources.items() if s not in SOURCES)
    if other:
        m["model_source (other)"] = other
    m["sections tagged by 관련 모델 (blocks+excluded)"] = len(related_sections)
    m["text chars total"] = sum(len(b.get("text", "")) for b in blocks)
    return m


def problem_lists(blocks):
    return {
        "pdf_page_start missing": [b for b in blocks if page_missing(b)],
        "applicable_models empty": [b for b in blocks if not models(b)],
        "code outside 10 targets": [b for b in blocks if any(c not in ALL_TARGETS for c in models(b))],
        "code of other document": [
            b for b in blocks
            if any(c in ALL_TARGETS and c not in TARGETS.get(b.get("document_id"), set()) for c in models(b))
        ],
        f"text < {SHORT_CHARS} chars": sorted(
            (b for b in blocks if len(b.get("text", "")) < SHORT_CHARS), key=lambda b: len(b.get("text", ""))
        ),
    }


# --------------------------------------------------------------------------- report


def table(rows, header):
    widths = [max(len(str(row[i])) for row in rows + [header]) for i in range(len(header))]
    line = lambda row: "  ".join(  # noqa: E731
        str(cell).ljust(widths[i]) if i == 0 else str(cell).rjust(widths[i]) for i, cell in enumerate(row)
    ).rstrip()
    return [line(header), line(["-" * w for w in widths])] + [line(row) for row in rows]


def describe(block):
    return (f"{block['block_id']}  p{block.get('pdf_page_start')}  {len(block.get('text', ''))}자  "
            f"{block.get('model_source')} {models(block)}  {block.get('title', '')}")


def metrics_section(files, pdf_pages):
    out = []
    names = [f.name for f in files]
    two = len(files) == 2
    for doc_id in list(DOCUMENTS) + ["TOTAL"]:
        docs = list(DOCUMENTS) if doc_id == "TOTAL" else [doc_id]
        per_file = []
        for f in files:
            merged = Counter()
            for d in docs:
                merged.update(doc_metrics(f.blocks, f.excluded, d))
            per_file.append(merged)
        keys = list(dict.fromkeys(k for m in per_file for k in m))
        rows = []
        for key in keys:
            values = [m.get(key, 0) for m in per_file]
            rows.append([key] + values + ([f"{values[1] - values[0]:+d}"] if two else []))
        if doc_id != "TOTAL":
            ref = DOCUMENTS[doc_id]["reference"]["related_model_pages"]
            found = pdf_pages.get(doc_id, "n/a")
            rows.append([f"'관련 모델:' pages in PDF (ref {ref})"] + [found] * len(files) + (["" ] if two else []))
        else:
            ref = sum(cfg["reference"]["related_model_pages"] for cfg in DOCUMENTS.values())
            found = sum(pdf_pages.values()) if len(pdf_pages) == len(DOCUMENTS) else "n/a"
            rows.append([f"'관련 모델:' pages in PDF (ref {ref})"] + [found] * len(files) + ([""] if two else []))
        header = ["metric"] + names + (["diff"] if two else [])
        out += [f"== {doc_id}"] + table(rows, header) + [""]
    return out


def file_details(f):
    out = [f"== details: {f.name}"]
    for label, items in problem_lists(f.blocks).items():
        out.append(f"-- {label}: {len(items)}")
        out += [f"   {describe(b)}" for b in items[:LIST_LIMIT]]
        if len(items) > LIST_LIMIT:
            out.append(f"   ... {len(items) - LIST_LIMIT} more")
    out.append("-- longest 10 blocks")
    longest = sorted(f.blocks, key=lambda b: len(b.get("text", "")), reverse=True)[:10]
    rows = [[b["block_id"], len(b.get("text", "")), b.get("title", "")] for b in longest]
    out += ["   " + line for line in table(rows, ["block_id", "chars", "title"])]
    reasons = Counter(e.get("reason", "?") for e in f.excluded)
    out.append(f"-- excluded: {len(f.excluded)} " + ", ".join(f"{k} {v}" for k, v in reasons.items()))
    out.append("")
    return out


def diff_section(a, b):
    out = [f"== diff: {a.name} -> {b.name}"]
    ia, ib = {x["block_id"]: x for x in a.blocks}, {x["block_id"]: x for x in b.blocks}
    only_a, only_b = [k for k in ia if k not in ib], [k for k in ib if k not in ia]
    for label, keys, rows in (("only in " + a.name, only_a, ia), ("only in " + b.name, only_b, ib)):
        out.append(f"-- {label}: {len(keys)}")
        out += [f"   {describe(rows[k])}" for k in keys[:LIST_LIMIT]]
        if len(keys) > LIST_LIMIT:
            out.append(f"   ... {len(keys) - LIST_LIMIT} more")

    # Compare by section so a split section (s0123-g1, -g2) lines up with its unsplit form (s0123).
    sa, sb = Counter(), Counter()
    tags_a, tags_b = {}, {}
    for rows, counts, tags in ((a.blocks, sa, tags_a), (b.blocks, sb, tags_b)):
        for x in rows:
            counts[base_id(x["block_id"])] += 1
            tags.setdefault(base_id(x["block_id"]), []).append(models(x))
    split = [k for k in sa.keys() & sb.keys() if sa[k] != sb[k]]
    out.append(f"-- sections with a different number of blocks: {len(split)}")
    out += [f"   {k}  {sa[k]} -> {sb[k]}  {tags_a[k]} -> {tags_b[k]}" for k in sorted(split)[:LIST_LIMIT]]

    common = [k for k in ia if k in ib]
    changed = [k for k in common if models(ia[k]) != models(ib[k]) or ia[k].get("model_source") != ib[k].get("model_source")]
    out.append(f"-- same block_id, different applicable_models/model_source: {len(changed)}")
    out += [f"   {k}  {ia[k].get('model_source')} {models(ia[k])} -> {ib[k].get('model_source')} {models(ib[k])}  "
            f"{ia[k].get('title', '')}" for k in changed[:LIST_LIMIT]]
    pages = [k for k in common if ia[k].get("pdf_page_start") != ib[k].get("pdf_page_start")
             or ia[k].get("pdf_page_end") != ib[k].get("pdf_page_end")]
    out.append(f"-- same block_id, different page range: {len(pages)}")
    out += [f"   {k}  p{ia[k].get('pdf_page_start')}-{ia[k].get('pdf_page_end')} -> "
            f"p{ib[k].get('pdf_page_start')}-{ib[k].get('pdf_page_end')}" for k in pages[:LIST_LIMIT]]
    texts = sorted((k for k in common if ia[k].get("text") != ib[k].get("text")),
                   key=lambda k: -abs(len(ib[k].get("text", "")) - len(ia[k].get("text", ""))))
    out.append(f"-- same block_id, different text: {len(texts)} (largest length change first)")
    out += [f"   {k}  {len(ia[k].get('text', ''))} -> {len(ib[k].get('text', ''))}자  {ia[k].get('title', '')}"
            for k in texts[:10]]
    out.append("")
    return out


# --------------------------------------------------------------------------- tagging review sheet


def split_models(value):
    return sorted({code.strip().upper() for code in re.split(r"[/,;\s]+", value or "") if code.strip()})


def read_review():
    if not TAG_REVIEW.exists():
        return []
    with TAG_REVIEW.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def make_tag_review(f, size, seed, force):
    existing = read_review()
    if any(row.get("correct_models", "").strip() for row in existing) and not force:
        raise SystemExit(f"{TAG_REVIEW} already has correct_models filled in; use --force to overwrite")

    pool = f.blocks + f.excluded
    chosen, reasons = {}, {}
    rng = random.Random(seed)

    def take(block, reason):
        if block["block_id"] not in chosen:
            chosen[block["block_id"]] = block
            reasons[block["block_id"]] = reason

    def mixes_out_of_scope(block):
        raw, doc = set(block.get("raw_models") or []), block.get("document_id")
        return bool(raw & TARGETS.get(doc, set()) and raw & OUT_OF_SCOPE.get(doc, set()))

    # 1) model-group splits: the base file has ~170 split sections but only a dozen distinct ways of
    #    splitting (the sequence of group headings), so take one section per pattern with all its parts
    #    (blocks and excluded parts). Groups that mix targets with out-of-scope models
    #    (e.g. MFC-L2800DW/MFC-L2805DW) are marked in the reason.
    sections = {}
    for block in pool:
        if block.get("model_source") == "group_heading":
            sections.setdefault(base_id(block["block_id"]), []).append(block)
    patterns = {}
    for key in sorted(sections):
        parts = sorted(sections[key], key=lambda b: b["block_id"])
        signature = (parts[0].get("document_id"), tuple("/".join(p.get("raw_models") or []) for p in parts))
        patterns.setdefault(signature, []).append(parts)
    for n, (signature, members) in enumerate(sorted(patterns.items(), key=lambda kv: -len(kv[1])), 1):
        for part in rng.choice(members):
            mixed = ", out-of-scope in group" if mixes_out_of_scope(part) else ""
            take(part, f"group pattern {n} ({len(members)} sec){mixed}")
    # 2) a few "관련 모델:" lists mixing targets with out-of-scope models, outside group splits
    for doc_id in DOCUMENTS:
        candidates = [b for b in pool if b.get("document_id") == doc_id and mixes_out_of_scope(b)
                      and b.get("model_source") != "group_heading" and b["block_id"] not in chosen]
        for block in rng.sample(candidates, min(2, len(candidates))):
            take(block, "out-of-scope model in same list")
    # 3) the rest evenly per document at random (at least 2 per document so defaults are covered too)
    docs = list(DOCUMENTS)
    remaining = max(2 * len(docs), size - len(chosen))
    for n, doc_id in enumerate(docs):
        quota = remaining // len(docs) + (1 if n < remaining % len(docs) else 0)
        candidates = [b for b in f.blocks if b.get("document_id") == doc_id and b["block_id"] not in chosen]
        for block in rng.sample(candidates, min(quota, len(candidates))):
            take(block, "random")

    rows = sorted(chosen.values(), key=lambda b: (list(DOCUMENTS).index(b["document_id"]), b["block_id"]))
    with TAG_REVIEW.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(TAG_COLUMNS)
        for b in rows:
            writer.writerow([b["block_id"], b["document_id"], b.get("pdf_page_start"), b.get("title", ""),
                             "/".join(models(b)), "", ""])
    picked = Counter(re.sub(r"^group pattern.*", "group split", reasons[b["block_id"]]) for b in rows)
    return [f"== wrote {TAG_REVIEW.name}: {len(rows)} rows (" + ", ".join(f"{k} {v}" for k, v in picked.items()) + ")",
            *(f"   {reasons[b['block_id']]:<48} {describe(b)}" for b in rows), ""]


def review_accuracy(files):
    rows = [r for r in read_review() if r.get("correct_models", "").strip()]
    if not rows:
        return []
    out = [f"== tagging accuracy against {TAG_REVIEW.name} ({len(rows)} answered rows)"]
    for f in files:
        by_id = {b["block_id"]: b for b in f.blocks + f.excluded}
        by_base = {}
        for b in f.blocks + f.excluded:
            by_base.setdefault(base_id(b["block_id"]), b)
        exact, missing, wrong = 0, 0, []
        for row in rows:
            block = by_id.get(row["block_id"]) or by_base.get(base_id(row["block_id"]))
            if block is None:
                missing += 1
                continue
            if sorted(models(block)) == split_models(row["correct_models"]):
                exact += 1
            else:
                wrong.append(f"   {row['block_id']}  parsed {models(block)}  correct {split_models(row['correct_models'])}")
        found = len(rows) - missing
        out.append(f"-- {f.name}: exact {exact}/{found}" + (f", {missing} rows not found" if missing else ""))
        out += wrong[:LIST_LIMIT]
    out.append("")
    return out


# --------------------------------------------------------------------------- main


class BlockFile:
    def __init__(self, path):
        self.path = Path(path)
        self.name = self.path.name
        self.blocks = read_jsonl(self.path)
        ex = excluded_path(self.path)
        self.excluded = read_jsonl(ex) if ex.exists() else []


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Check blocks_*.jsonl quality; compare two files side by side.")
    parser.add_argument("files", nargs="+", type=Path, help="one blocks file, or two to compare")
    parser.add_argument("--out", type=Path, help="also save the report to this file")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data", help="PDFs for the '관련 모델:' page count")
    parser.add_argument("--make-tag-review", action="store_true", help=f"write {TAG_REVIEW.name} from the first file")
    parser.add_argument("--review-size", type=int, default=25)
    parser.add_argument("--seed", type=int, default=20261120)
    parser.add_argument("--force", action="store_true", help="overwrite a tag_review.csv that has answers")
    args = parser.parse_args(argv)
    if len(args.files) > 2:
        parser.error("give one file, or two files to compare")
    return args


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    files = [BlockFile(path) for path in args.files]
    pdf_pages = related_model_pages(args.data_dir)

    lines = ["check_parse report: " + " vs ".join(str(f.path) for f in files),
             f"targets: {len(ALL_TARGETS)} models; short block = text < {SHORT_CHARS} chars (~50 tokens)", ""]
    for f in files:
        if not f.excluded:
            lines.append(f"note: {excluded_path(f.path).name} not found; excluded counts are 0")
    lines += metrics_section(files, pdf_pages)
    for f in files:
        lines += file_details(f)
    if len(files) == 2:
        lines += diff_section(*files)
    if args.make_tag_review:
        lines += make_tag_review(files[0], args.review_size, args.seed, args.force)
    lines += review_accuracy(files)

    report = "\n".join(lines).rstrip() + "\n"
    print(report, end="")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8", newline="\n")
        print(f"saved {args.out}")


if __name__ == "__main__":
    main()
