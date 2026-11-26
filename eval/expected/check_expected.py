"""Step 5: validate draft_a/b/c.jsonl and merge the valid rows into expected-100.jsonl.

Checks (docs/expected-questions-tasks.md section 1):
- required fields, structure value, model codes (10 targets), document IDs (4), duplicate id
- every item anchor appears in the text of each of its gold pages (whitespace-normalized)

Rows with errors are listed and left out. Merged ids are renumbered EXP-001.. and the
original id is kept as draft_id.

Usage: .venv/Scripts/python.exe eval/expected/check_expected.py [--data DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
DRAFTS = ["draft_a.jsonl", "draft_b.jsonl", "draft_c.jsonl"]
DOCS = {"MAN-INKJET-CVT830", "MAN-LASER-CVL2508", "QSG-INKJET-CVT830", "QSG-LASER-CVL2480"}
MODELS = [
    "DCP-T530DW", "DCP-T730DW", "DCP-T830DW", "DCP-T835DW", "MFC-T930DW",
    "HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2885DW",
]
STRUCTURES = {
    "compound": 14, "two_models": 10, "near_model": 8, "table_cell": 12,
    "numeric": 8, "conditional": 6, "false_premise": 4, "undeterminable": 4,
    "figure": 14, "hard_answerable": 5, "unanswerable": 8, "single": 7,
}
REQUIRED = ("id", "question", "structure", "models", "answerable", "gold", "items",
            "evidence_form", "answer_hint")
ITEM_REQUIRED = ("ask", "gold", "hint", "anchor")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def load(path: Path) -> list[dict]:
    rows = []
    for no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path.name}:{no}: invalid JSON: {exc}")
    return rows


class Pages:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.cache: dict[str, list[str]] = {}

    def text(self, doc_id: str, page: int) -> str | None:
        if doc_id not in self.cache:
            with fitz.open(self.data_dir / f"{doc_id}.pdf") as pdf:
                self.cache[doc_id] = [norm(p.get_text()) for p in pdf]
        pages = self.cache[doc_id]
        return pages[page - 1] if 1 <= page <= len(pages) else None


def check_ref(ref, where: str, errs: list[str]) -> tuple[str, int] | None:
    if not isinstance(ref, dict):
        errs.append(f"{where}: gold entry is not an object: {ref!r}")
        return None
    doc, page = ref.get("document_id"), ref.get("pdf_page")
    if doc not in DOCS:
        errs.append(f"{where}: unknown document_id {doc!r}")
        return None
    if not isinstance(page, int) or isinstance(page, bool):
        errs.append(f"{where}: pdf_page must be int, got {page!r}")
        return None
    return doc, page


def check_row(row: dict, pages: Pages) -> list[str]:
    errs: list[str] = []
    missing = [k for k in REQUIRED if k not in row]
    if missing:
        errs.append(f"missing fields: {', '.join(missing)}")
    if "structure" in row and row["structure"] not in STRUCTURES:
        errs.append(f"invalid structure {row['structure']!r}")
    if "models" in row:
        models = row["models"]
        if not isinstance(models, list):
            errs.append("models is not a list")
        else:
            bad = [m for m in models if m not in MODELS]
            if bad:
                errs.append(f"models outside target 10: {bad}")
            if not models and row.get("answerable") is not False:
                errs.append("models is empty")
    for ref in row.get("gold") or []:
        check_ref(ref, "gold", errs)
    items = row.get("items")
    if items is not None and not isinstance(items, list):
        errs.append("items is not a list")
        items = []
    for no, item in enumerate(items or [], 1):
        where = f"item {no}"
        if not isinstance(item, dict):
            errs.append(f"{where}: not an object")
            continue
        miss = [k for k in ITEM_REQUIRED if k not in item]
        if miss:
            errs.append(f"{where}: missing fields: {', '.join(miss)}")
        igold = item.get("gold")
        if not isinstance(igold, list) or not igold:
            errs.append(f"{where}: gold is empty")
            continue
        anchor = norm(str(item.get("anchor") or ""))
        if not anchor:
            errs.append(f"{where}: anchor is empty")
        for ref in igold:
            key = check_ref(ref, where, errs)
            if key is None or not anchor:
                continue
            text = pages.text(*key)
            if text is None:
                errs.append(f"{where}: page out of range {key[0]} p.{key[1]}")
            elif anchor not in text:
                errs.append(f"{where}: anchor not in {key[0]} p.{key[1]}: {anchor!r}")
    return errs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=Path(os.getenv("DH_DATA_DIR", ROOT / "data")))
    parser.add_argument("--output", type=Path, default=OUT / "expected-100.jsonl")
    parser.add_argument("--errors", type=Path, default=OUT / "check-errors.md")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    pages = Pages(args.data)
    rows: list[tuple[str, dict]] = []
    for name in DRAFTS:
        rows += [(name, r) for r in load(OUT / name)]

    id_count = Counter(r.get("id") for _, r in rows)
    errors: list[str] = []
    valid: list[dict] = []
    for name, row in rows:
        rid = row.get("id")
        errs = check_row(row, pages)
        if not isinstance(rid, str) or not rid.strip():
            errs.insert(0, "id missing or empty")
        elif id_count[rid] > 1:
            errs.insert(0, f"duplicate id (x{id_count[rid]})")
        if errs:
            errors += [f"{rid} ({name}): {e}" for e in errs]
        else:
            valid.append(row)

    merged = []
    for no, row in enumerate(valid, 1):
        out = {"id": f"EXP-{no:03d}", "draft_id": row["id"]}
        out.update({k: v for k, v in row.items() if k != "id"})
        merged.append(out)
    args.output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in merged), encoding="utf-8")

    struct_counts = Counter(r["structure"] for r in merged)
    model_counts = Counter(m for r in merged for m in r["models"])
    bad_ids = sorted({e.split(" ", 1)[0] for e in errors})
    lines = [f"drafts={len(rows)} valid={len(merged)} excluded={len(bad_ids)} errors={len(errors)}"]
    lines.append("")
    lines.append("## 오류 목록")
    lines += [f"- {e}" for e in errors] or ["- 없음"]
    lines.append("")
    lines.append("## 구조별 개수 (실제/목표)")
    lines += [f"- {s}: {struct_counts[s]}/{t}" for s, t in STRUCTURES.items()]
    lines.append("")
    lines.append("## 모델별 개수 (목표 8~14)")
    lines += [f"- {m}: {model_counts[m]}" for m in MODELS]
    report = "\n".join(lines)
    print(report)
    args.errors.write_text("# 예상 질문 검증 결과\n\n" + report + "\n", encoding="utf-8")
    print(f"\nwrote {args.output.relative_to(ROOT)} and {args.errors.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
