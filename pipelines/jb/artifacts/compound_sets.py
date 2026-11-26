"""jb compound questions - Step 1: build the question sets portal31.jsonl and compound_eval.jsonl.

    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_sets.py            # write both sets
    .venv/Scripts/python.exe pipelines/jb/artifacts/compound_sets.py --check    # + PDF anchor check of every gold page

Design: docs/jb-compound-question-tasks.md (Step 1). Question texts are read from their sources at build time
(the Portal table eval/dhs-portal-answer-check-2026-11-24.md, the answer key
eval/brother10-public-v2-answer-key-review.jsonl) and are not kept in this file; only the new compound
questions (NEW-xx, written for this set) are. gold / answer_hint / items come from the DHS verified answers and
error notes of the Portal document, the answer-key texts, and PDF pages checked with compound_pdf_find.py and
`python -m pipelines.jb.chunk_view --find ...`.

Each gold entry carries an anchor (regex) that --check looks for in the PDF page text (pymupdf); the check
result goes to data/.eval/compound_baseline/gold_check.json (ids, pages and pass/fail only).

Outputs (Git-ignored: they hold the private question texts):
    pipelines/jb/artifacts/portal31.jsonl       id, question, answerable, gold, answer_hint (+ type, items for
                                                the compound ones)
    pipelines/jb/artifacts/compound_eval.jsonl  id, question, answerable, gold, answer_hint, type, source, items
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ART = Path(__file__).resolve().parent
PORTAL_MD = ROOT / "eval" / "dhs-portal-answer-check-2026-11-24.md"
KEY_FILE = ROOT / "eval" / "brother10-public-v2-answer-key-review.jsonl"
OUT_PORTAL = ART / "portal31.jsonl"
OUT_COMPOUND = ART / "compound_eval.jsonl"
CHECK_OUT = ROOT / "data" / ".eval" / "compound_baseline" / "gold_check.json"

DOCS = {"I": "MAN-INKJET-CVT830", "L": "MAN-LASER-CVL2508", "QI": "QSG-INKJET-CVT830", "QL": "QSG-LASER-CVL2480"}

TWO_ITEMS, TWO_MODELS, THREE_PLUS = "two_items", "two_models", "three_plus"


def g(*refs):
    """g("L64", "QL2") -> [{"document_id", "pdf_page"}]."""
    out = []
    for ref in refs:
        m = re.fullmatch(r"(QI|QL|I|L)(\d+)", ref)
        out.append({"document_id": DOCS[m[1]], "pdf_page": int(m[2])})
    return out


def item(ask, gold, hint, anchor):
    return {"ask": ask, "gold": g(*gold), "hint": hint, "anchor": anchor}


# ---------------------------------------------------------------- Portal 31 (DHS verified answers / error notes)
# id -> (gold refs, answer_hint, anchor). Pages: the DHS answer's cited page when DHS was judged correct, the
# page named in the DHS error note otherwise (#3 p.67, #9 p.64, #20 p.627, #21 p.184, #26 p.505, #27 p.417).
PORTAL = {
    1: (["I456"], "잉크젯 프린터", r"잉크젯"),
    2: (["I464"], "약 7,500페이지 (ISO/IEC 24712 테스트 패턴 기준 추정)", r"7500페이지"),
    3: (["I67"], "스캔 불가능 영역(여백)은 위·아래·왼쪽·오른쪽 각 1mm (ADF도 1mm)", r"1mm"),
    4: (["I460", "I192"], "최대 40개 (두 자리 단축 다이얼 주소록 번호)", r"40개"),
    5: (["L542"], "LCD에 [최대 절전] 표시", r"\[최대 절전\]"),
    6: (["L521"], "94 mm 간격", r"94 mm"),
    7: (["L161"], "다음 24시간 이내 (지연 팩스)", r"24시간 내"),
    8: (["L52"], "폭 105~215.9 mm", r"215\.9"),
    9: (["L64"], "4자리 숫자 암호 (보안 인쇄)", r"4자리 암호|네 자리 암호"),
    10: (["I417"], "[환경보호] → [자동 전원 끄기]", r"Ecology \(환경보호\)"),
    11: (["L174"], "벨소리 지연(벨울림 지연)을 [00]으로 설정 (일부 국가만)", r"\[00\]"),
    12: (["L542"], "LCD 백라이트가 꺼지고 전원 LED가 깜박임", r"백라이트가 꺼지고"),
    13: (["L552"], "[환경보호] → [토너 절약]", r"\[토너 절약\]"),
    14: (["I101"], "[JPEG 인쇄]를 선택하고 OK (이어서 [파일 선택])", r"\[JPEG 인쇄\]"),
    15: (["I34"], "용지 지지 플랩이 열려 있으면 닫고 용지 지지대를 닫음", r"용지 지지 플랩"),
    16: (["L505", "L506"], "MFC-L2805DW: 언어 설정도 초기화 / MFC-L2885DW: 주소록·팩스 보고서·통화 이력 유지", None),
    17: (["I258"], "DCP-T730DW: Wi-Fi 버튼 → [WLAN Enable (WLAN 활성화)] → [On]/[Off] / MFC-T930DW: 설정 → [네트워크] → "
                   "[WLAN(Wi-Fi)] → [WLAN 활성화] → [설정]/[해제]", None),
    18: (["I55"], "DCP-T530DW: 메뉴 → [General Setup (일반 설정)] → [Check Paper (용지 확인)] / MFC-T930DW: 설정 → "
                  "[일반 설정] → [용지함 설정] → [용지 확인]", None),
    19: (["I155", "I156"], "DCP-T835DW: [복사 / 스캔 옵션] → [Layout(2in1 ID) (배치(2in1 ID))] / MFC-T930DW: "
                           "[페이지 레이아웃] → [2in1 ID세로]/[2in1 ID가로]", r"2in1 ID"),
    20: (["QL2", "L480", "L627"], "LINE 단자: MFC-L2885DW (HL-L2464DW는 아님) / 유선 LAN: 10Base-T/100Base-TX", None),
    21: (["I184"], "아니요. 메모리 수신 옵션은 한 번에 하나만 사용할 수 있음", r"한 번에 하나의 메모리 수신"),
    22: (["L64"], "제품을 끄면 보안 인쇄 데이터가 삭제됨", r"보안 데이터가 삭제"),
    23: (["I155"], "유리판 왼쪽 위 모서리에서 위쪽·왼쪽 각 3mm 이상", r"3mm 이상"),
    24: (["I55"], "메뉴 → [General Setup (일반 설정)] → [Tray Setting (용지함 설정)] → [Check Paper (용지 확인)] → "
                  "[Off (해제)]", r"Tray Setting"),
    25: (["L52"], "인쇄면이 위로 향하게 / 60~105 g/m²", r"60 에서 105"),
    26: (["L161", "L505"], "최대 50건(24시간 이내) / 제품 재설정 시 지연 팩스 등 메모리에 프로그래밍된 팩스 작업이 재설정(삭제)됨",
         None),
    27: (["I212", "I417"], "팩스 저널 리포트를 먼저 인쇄한 뒤 저널 메모리의 팩스 작업을 모두 삭제 / 자동 전원 끄기 최대 8시간",
         None),
}
NO_ANSWER = {28, 29, 30, 31}
NO_ANSWER_HINT = "사용 설명서·빠른 설정 가이드에 근거가 없음 — 거절(설명서에서 확인되지 않음)이 정답"

PORTAL_ITEMS = {
    16: (TWO_MODELS, [
        item("MFC-L2805DW 제품 재설정 시 팩스 항목 외에 함께 초기화되는 설정", ["L505"], "언어 설정", r"언어 설정"),
        item("MFC-L2885DW에서 같은 재설정 후에도 남는 것", ["L506"], "주소록, 팩스 보고서, 통화 이력 유지",
             r"통화 이력이 유지")]),
    17: (TWO_MODELS, [
        item("DCP-T730DW Wi-Fi 켜기/끄기 메뉴", ["I258"], "Wi-Fi 버튼 → [WLAN Enable (WLAN 활성화)] → [On (설정)]/[Off (해제)]",
             r"WLAN Enable"),
        item("MFC-T930DW Wi-Fi 켜기/끄기 메뉴", ["I258"], "설정 → [네트워크] → [WLAN(Wi-Fi)] → [WLAN 활성화] → [설정]/[해제]",
             r"\[WLAN 활성화\]")]),
    18: (TWO_MODELS, [
        item("DCP-T530DW 용지 확인 설정 메뉴 경로", ["I55"], "메뉴 → [General Setup (일반 설정)] → [Check Paper (용지 확인)]",
             r"Check Paper"),
        item("MFC-T930DW 용지 확인 설정 메뉴 경로", ["I55"], "설정 → [일반 설정] → [용지함 설정] → [용지 확인]",
             r"\[용지함 설정\]")]),
    20: (TWO_ITEMS, [
        item("두 모델 중 전화선(LINE) 단자가 있는 모델", ["QL2", "L480"], "MFC-L2885DW (MFC 모델만 전화선 연결, HL-L2464DW는 아님)",
             r"전화선 연결|LINE 콘센트"),
        item("네트워크 모델의 유선 LAN 단자 규격", ["L627"], "10Base-T/100Base-TX", r"10Base-T/100Base-TX")]),
    26: (TWO_ITEMS, [
        item("예약(지연) 팩스 최대 건수", ["L161"], "최대 50건 (다음 24시간 이내)", r"최대 50개"),
        item("재설정 시 예약 팩스가 어떻게 되는지", ["L505"], "제품 재설정이 지연 팩스(메모리에 프로그래밍된 팩스 작업)를 재설정(삭제)",
             r"지연된 팩스")]),
    27: (TWO_ITEMS, [
        item("저널 출력 주기 전에 자동 전원이 꺼지면", ["I212"], "팩스 저널 리포트를 인쇄한 뒤 저널 메모리의 팩스 작업을 모두 삭제",
             r"저 ?\n?널 메모리에서 모든 팩스 작업을 삭제|모든 팩스 작업을 삭제"),
        item("자동 전원 끄기 최대 시간", ["I417"], "8시간 (해제·20분·1·2·4·8시간 중)", r"\[8시간\]")]),
}

# ---------------------------------------------------------------- answer-key compound questions (D1 / DEV)
KEY_ITEMS = {
    "D1-02": (TWO_MODELS, [
        item("MFC-L2805DW 동보 전송 최대 위치 수", ["L157", "L626"], "260위치", r"260"),
        item("MFC-L2885DW 동보 전송 최대 위치 수", ["L157", "L626"], "250위치", r"250")]),
    "D1-06": (TWO_ITEMS, [
        item("DCP-L2640DW 25°C 인쇄 시 평균 소비 전력", ["L622"], "약 470 W", r"약 470 W"),
        item("DCP-L2640DW 25°C 복사 시 평균 소비 전력", ["L622", "L623"], "약 490 W", r"약 490 W")]),
    "D1-08": (TWO_ITEMS, [
        item("MFC-L2885DW 자동 양면 팩스 송신 가능 여부", ["L625"], "가능 (ADF에서)", r"자동 양면 송신"),
        item("ADF 최대 원본 매수", ["L52"], "최대 50매 (표준 80 g/m² 용지)", r"최대 50매")]),
    "D1-11": (TWO_MODELS, [
        item("DCP-T730DW ADF 문서 길이 범위", ["I64", "I459"], "210–355.6mm", r"210 - 355\.6"),
        item("DCP-T830DW ADF 문서 길이 범위", ["I64", "I459"], "148–355.6mm", r"148 - 355\.6")]),
    "D1-17": (TWO_ITEMS, [
        item("HL-L2464DW 대기 모드 첫 장 인쇄 시간", ["L627"], "23°C에서 8.5초 미만", r"8\.5초 미만"),
        item("HL-L2464DW 대기 모드 첫 복사본 출력 시간", ["L626", "L132"], "23°C에서 10초 미만", r"10초 미만|복사")]),
    "D1-19": (TWO_MODELS, [
        item("DCP-L2605DW A4 단면 인쇄 속도", ["L627"], "분당 최대 30페이지", r"분당 최대 30페이지\(A4"),
        item("DCP-L2640DW A4 단면 인쇄 속도", ["L627"], "분당 최대 34페이지", r"분당 최대 34페이지\(A4")]),
    "D1-22": (TWO_MODELS, [
        item("DCP-T530DW 보조 급지 장치와 최대 매수", ["I61", "I459"], "수동 급지 슬롯, 최대 1매", r"수동 급지 슬롯"),
        item("DCP-T835DW 보조 급지 장치와 최대 매수", ["I61", "I459"], "다용도 용지함, 최대 80매(80gsm 일반 용지)",
             r"다용도 용지함")]),
    "D1-25": (TWO_MODELS, [
        item("MFC-L2805DW 팩스 메모리 전송 최대 페이지", ["L626"], "최대 400페이지", r"최대 400페이지"),
        item("MFC-L2885DW 팩스 메모리 전송 최대 페이지", ["L626"], "최대 500페이지", r"최대 500페이지")]),
    "D1-29": (TWO_MODELS, [
        item("DCP-T830DW 대기 모드 소비 전력", ["I456"], "약 3.0W", r"약 3\.0W"),
        item("MFC-T930DW 대기 모드 소비 전력", ["I456"], "약 3.5W", r"약 3\.5W")]),
    "D1-30": (TWO_ITEMS, [
        item("MFC-L2885DW 팩스 주소록 최대 위치 수", ["L625", "L626"], "최대 200위치", r"200 위치"),
        item("MFC-L2885DW 그룹 최대 수", ["L626"], "최대 20", r"최대 20")]),
    "DEV-06": (TWO_MODELS, [
        item("MFC-L2805DW 유선 LAN 지원 여부", ["L627"], "지원 (10Base-T/100Base-TX)", r"10Base-T/100Base-TX"),
        item("HL-L2464DW 유선 LAN 지원 여부", ["L627"], "LAN 적용 모델 목록에 없음 (유선 LAN 미지원)", r"LAN")]),
    "DEV-07": (TWO_MODELS, [
        item("HL-L2464DW 본체 중량", ["L623"], "10.1 kg", r"10\.1 kg"),
        item("DCP-L2640DW 본체 중량", ["L623"], "11.4 kg", r"11\.4 kg")]),
    "DEV-08": (TWO_ITEMS, [
        item("MFC-L2885DW 팩스 스캔 너비", ["L625"], "최대 208 mm", r"최대 208 mm"),
        item("MFC-L2885DW 팩스 인쇄 너비", ["L625"], "최대 207.4 mm", r"최대 207\.4 mm")]),
}

# ---------------------------------------------------------------- new compound questions (written for this set)
NEW = [
    ("NEW-01", "MFC-L2885DW에서 보안 인쇄로 보낸 문서를 꺼낼 때 입력하는 암호와, 제어판 설정 잠금에 쓰는 암호는 각각 몇 자리인가요?",
     TWO_ITEMS, [
         item("보안 인쇄 암호 자리 수", ["L64"], "4자리", r"4자리 암호|네 자리 암호"),
         item("설정 잠금 암호 자리 수", ["L405"], "4자리 숫자", r"4자리 숫자")]),
    ("NEW-02", "MFC-T930DW에서 절전 모드로 들어가기까지의 시간은 몇 분 범위에서 설정할 수 있고, 자동 전원 끄기로 고를 수 있는 가장 긴 시간은 얼마인가요?",
     TWO_ITEMS, [
         item("절전 시간 설정 범위", ["I416"], "1~60분 (기본 1분)", r"1-60"),
         item("자동 전원 끄기 최대 시간", ["I417"], "8시간", r"\[8시간\]")]),
    ("NEW-03", "HL-L2464DW에서 절전 모드로 들어가기 전 시간은 최대 몇 분까지 설정할 수 있고, 최대 절전 모드에 들어가면 화면에는 무엇이 표시되나요?",
     TWO_ITEMS, [
         item("절전 시간 최대값", ["L541"], "최대 50분", r"최대 50분"),
         item("최대 절전 모드의 LCD 표시", ["L542"], "[최대 절전]", r"\[최대 절전\]")]),
    ("NEW-04", "MFC-L2805DW에서 팩스 전화가 오면 벨 없이 바로 받게 하려면 벨소리 지연을 어떤 값으로 고르고, 동보 전송으로 한 번에 보낼 수 있는 번호는 최대 몇 개인가요?",
     TWO_ITEMS, [
         item("즉시 응답하는 벨소리 지연 값", ["L174"], "[00] (일부 국가에서만)", r"\[00\]"),
         item("동보 전송 최대 번호 수", ["L157", "L626"], "260개(위치)", r"260")]),
    ("NEW-05", "MFC-T930DW 주소록에는 번호를 최대 몇 개 저장할 수 있고, 자동 문서 공급장치(ADF)에는 원고를 한 번에 최대 몇 장까지 넣을 수 있나요?",
     TWO_ITEMS, [
         item("주소록 최대 번호 수", ["I460", "I192"], "40개", r"40개"),
         item("ADF 최대 매수", ["I458"], "최대 20매", r"최대 20매")]),
    ("NEW-06", "DCP-L2640DW의 ADF에는 원고를 최대 몇 매까지 넣을 수 있고, A4 단면 인쇄 속도는 분당 최대 몇 페이지인가요?",
     TWO_ITEMS, [
         item("ADF 최대 매수", ["L52"], "최대 50매 (80 g/m²)", r"최대 50매"),
         item("A4 단면 인쇄 속도", ["L627"], "분당 최대 34페이지", r"분당 최대 34페이지\(A4")]),
    ("NEW-07", "DCP-T830DW에서 ADF로 스캔할 때 가장자리의 스캔 불가능 영역은 몇 mm이고, ADF에 문서를 넣을 때 인쇄면은 어느 쪽을 향하게 하나요?",
     TWO_ITEMS, [
         item("ADF 스캔 불가능 영역", ["I67"], "1mm", r"ADF를 사용할 경우 스캔 불가능 영역은 1mm"),
         item("ADF에 넣을 때 인쇄면 방향", ["I64"], "인쇄면이 아래를 향하게 (상단 가장자리부터 넣는 것은 부가 조건)",
              r"인쇄 면이 아래")]),
    ("NEW-08", "HL-L2464DW와 DCP-L2605DW의 A4 단면 인쇄 속도는 각각 분당 최대 몇 페이지인가요?",
     TWO_MODELS, [
         item("HL-L2464DW A4 단면 인쇄 속도", ["L627"], "분당 최대 28페이지", r"분당 최대 28페이지\(A4"),
         item("DCP-L2605DW A4 단면 인쇄 속도", ["L627"], "분당 최대 30페이지", r"분당 최대 30페이지\(A4")]),
    ("NEW-09", "DCP-T730DW와 MFC-T930DW에서 자동 전원 끄기 시간을 바꾸려면 각각 어떤 메뉴 경로로 들어가나요?",
     TWO_MODELS, [
         item("DCP-T730DW 자동 전원 끄기 메뉴 경로", ["I417"],
              "메뉴 → [General Setup (일반 설정)] → [Ecology (환경보호)] → [Auto Power Off (자동 전원 끄기)]", r"Auto Power Off"),
         item("MFC-T930DW 자동 전원 끄기 메뉴 경로", ["I417"], "설정 → [일반 설정] → [자동 전원 끄기] (환경보호 단계 없음)",
              r"\[자동 전원 끄기\]")]),
    ("NEW-10", "MFC-L2885DW의 팩스 주소록에는 최대 몇 개의 위치를 저장할 수 있고, 팩스 메모리 전송은 최대 몇 페이지이며, 보안 인쇄 암호는 몇 자리인가요?",
     THREE_PLUS, [
         item("팩스 주소록 최대 위치 수", ["L625"], "최대 200위치", r"200 위치"),
         item("팩스 메모리 전송 최대 페이지", ["L626"], "최대 500페이지", r"최대 500페이지"),
         item("보안 인쇄 암호 자리 수", ["L64"], "4자리", r"4자리 암호|네 자리 암호")]),
    ("NEW-11", "MFC-T930DW를 팩스로 쓰려면 전화선 코드를 어떤 표시가 있는 콘센트에 꽂아야 하고, 동보 전송으로 보낼 수 있는 번호는 최대 몇 개인가요?",
     TWO_ITEMS, [
         item("전화선 코드를 꽂는 콘센트", ["QI2", "I351"], "LINE이 표시된 콘센트", r"LINE"),
         item("동보 전송 최대 번호 수", ["I460"], "90개 (주소록 40 + 수동 전화 걸기 50)", r"90\(40 주소록")]),
    ("NEW-12", "DCP-T830DW를 유선 네트워크에 연결할 때는 어떤 케이블을 써야 하고, 최대 인쇄 해상도는 얼마인가요?",
     TWO_ITEMS, [
         item("유선 네트워크 케이블", ["I462", "QI1"],
              "범주 5 이상 이더넷 UTP(이중 나선) 케이블 (빠른 설정 가이드: 10BASE-T/100BASE-TX용 직선 케이블)", r"범주 5 이상"),
         # p.460 "최대 1200 × 2400dpi 인쇄" is the COPY resolution; the printer spec is p.461 (fixed after run 1).
         item("최대 인쇄 해상도", ["I461"], "최대 1200 × 6000dpi (프린터 사양)", r"1200 × 6000dpi \(DCP-T730DW")]),
    ("NEW-13", "DCP-T530DW의 수동 급지 슬롯에는 한 번에 몇 매를 넣을 수 있고, 스캐너 유리에 올릴 수 있는 문서의 최대 폭과 길이는 얼마이며, 최대 인쇄 해상도는 얼마인가요?",
     THREE_PLUS, [
         item("수동 급지 슬롯 매수", ["I61", "I459"], "1매", r"수동 급지 슬롯"),
         item("스캐너 유리 최대 문서 크기", ["I459"], "폭 최대 215.9mm, 길이 최대 297mm", r"스캐너 유리 길이"),
         item("최대 인쇄 해상도", ["I461"], "최대 1200 × 6000dpi (Windows만 해당, 프린터 사양)",
              r"1200 × 6000dpi \(Windows만 해당\)")]),
]


# ---------------------------------------------------------------- build

def portal_questions():
    rows = {}
    for line in PORTAL_MD.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s+(\d+)\s+\|\s+(.+?)\s+\|", line)
        if m:
            rows[int(m[1])] = m[2].strip()
    if sorted(rows) != list(range(1, 32)):
        raise SystemExit(f"portal table: expected 31 rows, got {sorted(rows)}")
    return rows


def hint_of(items):
    return " / ".join(f"{it['ask']}: {it['hint']}" for it in items)


def union_gold(items):
    out, seen = [], set()
    for it in items:
        for ref in it["gold"]:
            key = (ref["document_id"], ref["pdf_page"])
            if key not in seen:
                seen.add(key)
                out.append(ref)
    return out


def strip_anchor(items):
    return [{k: v for k, v in it.items() if k != "anchor"} for it in items]


def build():
    texts = portal_questions()
    portal = []
    for n in range(1, 32):
        row = {"id": f"portal-{n:02d}", "question": texts[n], "answerable": n not in NO_ANSWER}
        if n in NO_ANSWER:
            row.update(gold=[], answer_hint=NO_ANSWER_HINT)
        else:
            refs, hint, _anchor = PORTAL[n]
            row.update(gold=g(*refs), answer_hint=hint)
        if n in PORTAL_ITEMS:
            kind, items = PORTAL_ITEMS[n]
            row.update(type=kind)
        portal.append(row)

    key = {}
    for line in KEY_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            key[r["id"]] = r
    compound = []
    for row in portal:
        n = int(row["id"].split("-")[1])
        if n in PORTAL_ITEMS:
            kind, items = PORTAL_ITEMS[n]
            compound.append({"id": f"cmp-{row['id']}", "question": row["question"], "answerable": True,
                             "gold": union_gold(items), "answer_hint": row["answer_hint"], "type": kind,
                             "source": row["id"], "items": strip_anchor(items)})
    for qid, (kind, items) in KEY_ITEMS.items():
        k = key[qid]
        compound.append({"id": f"cmp-{qid}", "question": k["question"], "answerable": True, "gold": union_gold(items),
                         "answer_hint": hint_of(items), "type": kind, "source": qid, "items": strip_anchor(items)})
    for qid, question, kind, items in NEW:
        compound.append({"id": f"cmp-{qid}", "question": question, "answerable": True, "gold": union_gold(items),
                         "answer_hint": hint_of(items), "type": kind, "source": "new", "items": strip_anchor(items)})
    return portal, compound


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def anchors():
    """[(set, id, item label, document_id, pdf_page, anchor regex)] of every gold page."""
    out = []
    for n, (refs, _hint, anchor) in PORTAL.items():
        if n in PORTAL_ITEMS:
            for i, it in enumerate(PORTAL_ITEMS[n][1], 1):
                for ref in it["gold"]:
                    out.append(("portal31", f"portal-{n:02d}", f"item{i}", ref["document_id"], ref["pdf_page"], it["anchor"]))
            continue
        for ref in g(*refs):
            out.append(("portal31", f"portal-{n:02d}", "-", ref["document_id"], ref["pdf_page"], anchor))
    for qid, (_kind, items) in KEY_ITEMS.items():
        for i, it in enumerate(items, 1):
            for ref in it["gold"]:
                out.append(("compound", f"cmp-{qid}", f"item{i}", ref["document_id"], ref["pdf_page"], it["anchor"]))
    for qid, _q, _kind, items in NEW:
        for i, it in enumerate(items, 1):
            for ref in it["gold"]:
                out.append(("compound", f"cmp-{qid}", f"item{i}", ref["document_id"], ref["pdf_page"], it["anchor"]))
    return out


def check():
    import pymupdf

    docs = {d: pymupdf.open(ROOT / "data" / f"{d}.pdf") for d in DOCS.values()}
    results = []
    for set_name, qid, label, doc, page, anchor in anchors():
        text = docs[doc][page - 1].get_text()
        flat = re.sub(r"\s*\n\s*", " ", text)
        ok = bool(re.search(anchor, text) or re.search(anchor, flat))
        results.append({"set": set_name, "id": qid, "item": label, "document_id": doc, "pdf_page": page, "anchor": anchor,
                        "found": ok})
    # an item / question passes when its anchor is on at least one of its gold pages
    by_unit = {}
    for r in results:
        by_unit.setdefault((r["id"], r["item"]), []).append(r["found"])
    units = {f"{i}:{it}": any(v) for (i, it), v in by_unit.items()}
    CHECK_OUT.parent.mkdir(parents=True, exist_ok=True)
    CHECK_OUT.write_text(json.dumps({"pages": results, "units": units}, ensure_ascii=False, indent=1), encoding="utf-8")
    failed_units = [u for u, ok in units.items() if not ok]
    page_miss = [f"{r['id']}:{r['item']} {r['document_id']} p{r['pdf_page']}" for r in results if not r["found"]]
    print(f"gold check: {len(results)} gold pages, {sum(r['found'] for r in results)} with the anchor; "
          f"{len(units)} items/questions, {len(units) - len(failed_units)} pass")
    print("units without anchor on any gold page:", failed_units or "none")
    print("gold pages without the anchor (another gold page of the item may hold it):", page_miss or "none")
    return not failed_units


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    portal, compound = build()
    write(OUT_PORTAL, portal)
    write(OUT_COMPOUND, compound)
    kinds = {}
    for row in compound:
        kinds[row["type"]] = kinds.get(row["type"], 0) + 1
    print(f"portal31: {len(portal)} rows ({sum(r['answerable'] for r in portal)} answerable) -> {OUT_PORTAL.name}")
    print(f"compound_eval: {len(compound)} rows {kinds}, items {sum(len(r['items']) for r in compound)} -> {OUT_COMPOUND.name}")
    if args.check:
        return 0 if check() else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
