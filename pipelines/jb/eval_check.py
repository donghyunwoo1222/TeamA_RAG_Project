"""jb_eval.jsonl 확장 점검: 기존 문항 보존, 유형 비율, 설명서 문장 복사(18자 이상), gold 쪽 핵심어.

사용: python -m pipelines.jb.eval_check
"""
import json
from collections import Counter
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
ART = Path(__file__).resolve().parent / "artifacts"
DOCS = {
    "MAN-INKJET-CVT830": ROOT / "data" / "MAN-INKJET-CVT830.pdf",
    "MAN-LASER-CVL2508": ROOT / "data" / "MAN-LASER-CVL2508.pdf",
}
GROUP = {
    "spec": "사양·설정", "settings": "사양·설정",
    "model_procedure": "사용법·오류", "troubleshooting": "사용법·오류",
    "model_distinction": "유사 모델",
    "comparison": "복합 조건", "multi_condition": "복합 조건",
    "no_answer": "답 없음",
}
TARGET = {"사양·설정": 25, "사용법·오류": 25, "유사 모델": 20, "복합 조건": 20, "답 없음": 10}
# 신규 문항별로 gold 쪽에서 찾을 핵심어
KEYWORDS = {
    "T01": ["터치스크린 초기화 실패", "부스러기"],
    "T02": ["전면 용지걸림", "팩스"],
    "T03": ["WPS/누름 버튼", "무선으로 전환", "[연결됨]"],
    "T04": ["조명타이머", "30초"],
    "T05": ["사진 용지가 올바로 급지되지", "한 장 더"],
    "T06": ["메모리 부족", "메모리에 있는 팩스를 인쇄"],
    "T07": ["DCP-T830DW/DCP-T835DW", "1열 LCD", "0.8W"],
    "T08": ["MFC-L2885DW", "[드럼]", "[예]"],
    "T09": ["NFC", "MFC-L2885DW/MFC-L2920DW"],
    "T10": ["관련 모델: MFC-T930DW/MFC-T935DW", "사진"],
    "T11": ["관련 모델: DCP-L2640DW", "자동 문서 공급장치"],
    "T12": ["128 MB", "256 MB", "x 2줄"],
    "T13": ["사진 용지를 최대 20매", "다용도 용지함"],
    "T14": ["한 번에 하나의 연결", "Wi-Fi Direct 연결을 동시에"],
    "T15": ["녹색 봉투 레버", "봉투 위치"],
    "T16": ["드럼 교체", "카운터", "OK 및 a을 동시에"],
    "T17": ["관련 모델: MFC-T930DW/MFC-T935DW", "미디어로 스캔"],
}


def flat(s: str) -> str:
    return " ".join(s.split())


def main() -> None:
    old = (ART / "jb_eval_stage2.jsonl").read_text(encoding="utf-8").splitlines()
    new = (ART / "jb_eval.jsonl").read_text(encoding="utf-8").splitlines()
    print("기존 32문항 보존:", new[: len(old)] == old, f"({len(old)}→{len(new)})")
    rows = [json.loads(x) for x in new]
    ids = [r["id"] for r in rows]
    print("id 중복 없음:", len(ids) == len(set(ids)))

    cnt = Counter(GROUP[r["type"]] for r in rows)
    print("\n| 유형 | 개수 | 비율 | 목표 |")
    for g, t in TARGET.items():
        print(f"| {g} | {cnt[g]} | {cnt[g] / len(rows) * 100:.1f}% | {t}% |")

    docs = {k: pymupdf.open(p) for k, p in DOCS.items()}
    full = {k: flat(" ".join(pg.get_text() for pg in d)).replace(" ", "") for k, d in docs.items()}
    added = rows[len(old):]
    print("\n18자 이상 같은 구절(공백 무시):")
    hits = 0
    for r in added:
        q = r["question"].replace(" ", "")
        for i in range(len(q) - 17):
            frag = q[i : i + 18]
            if any(frag in t for t in full.values()):
                print(" ", r["id"], frag)
                hits += 1
                break
    print("  건수:", hits)

    print("\ngold 쪽 핵심어:")
    for r in added:
        if not r["gold"]:
            print(f"  {r['id']} (답 없음)")
            continue
        text = flat(" ".join(docs[g["document_id"]][g["pdf_page"] - 1].get_text() for g in r["gold"]))
        res = {k: (k in text) for k in KEYWORDS.get(r["id"], [])}
        print(f"  {r['id']} {[g['pdf_page'] for g in r['gold']]} {res}")


if __name__ == "__main__":
    main()
