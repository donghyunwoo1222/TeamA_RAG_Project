"""Local-only v2 coverage and retrieval checks. Does not call a model API."""
import json
from collections import Counter
from pathlib import Path

from . import dataset_version, index_location, load_index, search, DOCUMENT_PAGES

CASES = [
    ("QSG01", "DCP-T530DW 빠른 설정에서 잉크가 자동으로 채워지지 않거나 너무 느리면 어떻게 하나요?", "QSG-INKJET-CVT830", 4),
    ("QSG02", "MFC-T930DW 빠른 설정 가이드에서 전화선은 어느 표시의 콘센트에 꽂나요?", "QSG-INKJET-CVT830", 2),
    ("QSG03", "DCP-T830DW 빠른 설정에서 기본 암호는 어디에 있고 무엇으로 표시되나요?", "QSG-INKJET-CVT830", 6),
    ("QSG04", "MFC-L2885DW 빠른 설정 가이드의 무선 연결이 실패하면 무엇을 재시작하나요?", "QSG-LASER-CVL2480", 2),
    ("QSG05", "HL-L2464DW 빠른 설정에서 권장하는 USB 케이블 종류와 최대 길이는?", "QSG-LASER-CVL2480", 1),
]


def main():
    if dataset_version() != "v2":
        raise SystemExit("Set SA_DATASET_VERSION=v2 first")
    data = load_index(*index_location())
    counts = Counter(x["document_id"] for x in data["chunks"])
    assert dict(counts) == DOCUMENT_PAGES, counts
    assert data["dataset_version"] == "v2"
    for doc, count in DOCUMENT_PAGES.items():
        assert {x["pdf_page"] for x in data["chunks"] if x["document_id"] == doc} == set(range(1, count + 1))
    rows = []
    for ident, question, doc, page in CASES:
        hits = search(question, retriever="bm25", spec_boost=False, limit=5)
        rows.append({"id": ident, "question": question, "expected": [doc, page],
                     "hit_at_5": any(x["document_id"] == doc and x["pdf_page"] == page for x in hits),
                     "retrieved": [[x["document_id"], x["pdf_page"]] for x in hits]})
    result = {"coverage": dict(counts), "page_count": len(data["chunks"]),
              "retrieval_only": True, "results": rows}
    Path(__file__).with_name("artifacts").joinpath("day2_check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(__file__).with_name("artifacts").joinpath("day2_questions.jsonl").write_text(
        "".join(json.dumps({"id": ident, "question": question, "answerable": True,
                            "gold": [{"document_id": doc, "pdf_page": page}]},
                           ensure_ascii=False) + "\n"
                for ident, question, doc, page in CASES), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
