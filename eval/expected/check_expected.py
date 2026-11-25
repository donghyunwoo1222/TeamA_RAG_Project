"""Step 5: validate and merge the three expected-question drafts."""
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
DOCS = {"MAN-INKJET-CVT830", "MAN-LASER-CVL2508", "QSG-INKJET-CVT830", "QSG-LASER-CVL2480"}
MODELS = {
    "DCP-T530DW", "DCP-T730DW", "DCP-T830DW", "DCP-T835DW", "MFC-T930DW",
    "HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2885DW",
}
STRUCTURES = {
    "compound": 14, "two_models": 10, "near_model": 8, "table_cell": 12,
    "numeric": 8, "conditional": 6, "false_premise": 4, "undeterminable": 4,
    "figure": 14, "hard_answerable": 5, "unanswerable": 8, "single": 7,
}
EXPECTED_MODELS = (8, 14)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def load(path: Path) -> list[dict]:
    rows = []
    for no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}:{no}: invalid JSON: {exc}") from exc
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(os.getenv("DH_DATA_DIR", ROOT / "data")))
    parser.add_argument("--output", type=Path, default=OUT / "expected-100-restored.jsonl")
    parser.add_argument("--errors", type=Path, default=OUT / "check-errors-restored.md")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    paths = [OUT / "draft_a.jsonl", OUT / "draft_b.jsonl", OUT / "draft_c.jsonl"]
    drafts = [(p, load(p)) for p in paths if p.exists()]
    errors: list[str] = []
    valid: list[dict] = []
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    pdf_cache: dict[str, list[str]] = {}

    def page_text(doc_id: str, page: int) -> str:
        if doc_id not in pdf_cache:
            with fitz.open(args.data / f"{doc_id}.pdf") as pdf:
                pdf_cache[doc_id] = [norm(pdf[i].get_text()) for i in range(pdf.page_count)]
        if page < 1 or page > len(pdf_cache[doc_id]):
            return ""
        return pdf_cache[doc_id][page - 1]

    for path, rows in drafts:
        for row in rows:
            before = len(errors)
            rid = row.get("id", "(missing id)")
            required = ("id", "question", "structure", "models", "answerable", "gold", "items",
                        "evidence_form", "answer_hint")
            missing = [k for k in required if k not in row]
            if missing:
                errors.append(f"{rid}: required fields missing: {', '.join(missing)}")
            if not isinstance(row.get("id"), str) or not row["id"].strip():
                errors.append(f"{rid}: id must be a nonempty string")
            elif rid in seen_ids:
                errors.append(f"{rid}: duplicate id")
            else:
                seen_ids.add(rid)
            q = norm(str(row.get("question", "")))
            if not q:
                errors.append(f"{rid}: empty question")
            elif q in seen_questions:
                errors.append(f"{rid}: duplicate question")
            else:
                seen_questions.add(q)
            if row.get("structure") not in STRUCTURES:
                errors.append(f"{rid}: invalid structure {row.get('structure')!r}")
            if row.get("evidence_form") not in {"table_cell", "table_row", "footnote", "page_split", "multi_page", "figure", "body"}:
                errors.append(f"{rid}: invalid evidence_form {row.get('evidence_form')!r}")
            models = row.get("models")
            if not isinstance(models, list) or not models:
                errors.append(f"{rid}: models must be a nonempty list")
            elif any(m not in MODELS for m in models):
                errors.append(f"{rid}: models outside target set: {[m for m in models if m not in MODELS]}")
            answerable = row.get("answerable")
            gold = row.get("gold")
            items = row.get("items")
            if not isinstance(answerable, bool):
                errors.append(f"{rid}: answerable must be boolean")
            if not isinstance(gold, list) or not isinstance(items, list):
                errors.append(f"{rid}: gold and items must be lists")
                gold, items = [], []
            if row.get("structure") == "unanswerable":
                if answerable is not False or gold or items:
                    errors.append(f"{rid}: unanswerable requires answerable=false, gold=[], items=[]")
            elif answerable is True and not items:
                errors.append(f"{rid}: answerable item requires at least one item")
            refs = set()
            for ref in gold:
                if not isinstance(ref, dict) or ref.get("document_id") not in DOCS or not isinstance(ref.get("pdf_page"), int):
                    errors.append(f"{rid}: invalid gold reference {ref!r}")
                else:
                    refs.add((ref["document_id"], ref["pdf_page"]))
            for item_no, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    errors.append(f"{rid}: item {item_no} is not an object"); continue
                for k in ("ask", "gold", "hint", "anchor"):
                    if k not in item:
                        errors.append(f"{rid}: item {item_no} missing {k}")
                igold = item.get("gold", [])
                if not isinstance(igold, list) or not igold:
                    errors.append(f"{rid}: item {item_no} needs gold page(s)"); continue
                anchor = norm(str(item.get("anchor", "")))
                if not anchor:
                    errors.append(f"{rid}: item {item_no} empty anchor")
                if len(str(item.get("hint", ""))) > 80:
                    errors.append(f"{rid}: item {item_no} hint exceeds 80 characters")
                for ref in igold:
                    if not isinstance(ref, dict) or ref.get("document_id") not in DOCS or not isinstance(ref.get("pdf_page"), int):
                        errors.append(f"{rid}: item {item_no} invalid gold reference {ref!r}"); continue
                    key = (ref["document_id"], ref["pdf_page"])
                    if refs and key not in refs:
                        errors.append(f"{rid}: item {item_no} gold ref missing from question gold: {key}")
                    text = page_text(*key)
                    if anchor and anchor not in text:
                        errors.append(f"{rid}: item {item_no} anchor not in {key}: {anchor!r}")
            for k in ("hint", "answer_hint"):
                if k in row and len(str(row[k])) > 80:
                    errors.append(f"{rid}: {k} exceeds 80 characters")
            if len(errors) == before:
                valid.append(row)

    struct_counts = Counter(r.get("structure") for r in valid)
    model_counts = Counter(m for r in valid for m in r.get("models", []))
    summary_errors = []
    if len(valid) != 100:
        summary_errors.append(f"valid questions {len(valid)}/100")
    for st, target in STRUCTURES.items():
        if struct_counts[st] != target:
            summary_errors.append(f"{st} {struct_counts[st]}/{target}")
    for model in sorted(MODELS):
        if not EXPECTED_MODELS[0] <= model_counts[model] <= EXPECTED_MODELS[1]:
            summary_errors.append(f"{model} {model_counts[model]} (target 8-14)")
    if summary_errors:
        errors.extend("distribution: " + x for x in summary_errors)

    baseline = load(OUT / "expected-100.jsonl")
    previous_ids = {row["draft_id"]: row["id"] for row in baseline}
    last_id = max(int(row["id"].split("-")[1]) for row in baseline)
    merged = []
    for row in valid:
        draft_id = row["id"]
        case_id = previous_ids.get(draft_id)
        if case_id is None:
            last_id += 1
            case_id = f"EXP-{last_id:03d}"
        merged.append({**row, "id": case_id, "draft_id": draft_id})
    merged.sort(key=lambda row: row["id"])
    if len(valid) == 100:
        args.output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in merged), encoding="utf-8")
    args.errors.write_text("# 예상 질문 검증 오류\n\n" +
        ("\n".join(f"- {e}" for e in errors) if errors else "- 오류 없음") +
        f"\n\n유효 문항: {len(valid)} / 합계 초안: {sum(len(r) for _, r in drafts)}\n", encoding="utf-8")
    print(f"drafts={sum(len(r) for _, r in drafts)} valid={len(valid)} errors={len(errors)}")
    print("structures:", dict(struct_counts))
    print("models:", dict(model_counts))
    if errors:
        print("오류 목록:")
        print("\n".join(errors))
        if len(valid) != 100:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
