"""Step 1: 예상 질문 근거 쪽 후보(pool) 작성·검증·배정.

입력: pool_scan.py가 만든 page_signals.jsonl, used_pages.json + data/의 PDF(본문 대조용, 메모리에서만)
출력: pool.jsonl (후보 목록), pool.md (요약)

후보는 작업자가 PDF 텍스트를 직접 읽고 골랐습니다(아래 CANDIDATES). 이 스크립트는
  - 쪽·anchor 실재 확인, 모델이 그 쪽(또는 분기·관련 모델)에 나오는지 확인
  - 같은 쪽이 두 Step에 배정되지 않았는지 확인
  - 거절 후보 검색어가 설명서·QSG 전체에서 0건인지 확인(1건 이상이면 제외 처리)
  - 공개·비공개 질문이 쓴 쪽과의 겹침(같은 모델+같은 쪽) 표시
  - 구조·Step·모델·문서·근거 형태 분포 계산
을 하고 결과를 씁니다.

실행: .venv/Scripts/python.exe eval/expected/build_pool.py
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent
DOC = {"I": "MAN-INKJET-CVT830", "L": "MAN-LASER-CVL2508", "QI": "QSG-INKJET-CVT830", "QL": "QSG-LASER-CVL2480"}
MODELS = ["DCP-T530DW", "DCP-T730DW", "DCP-T830DW", "DCP-T835DW", "MFC-T930DW",
          "HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2885DW"]
SHORT = {m.split("-")[1]: m for m in MODELS}  # "T530DW" -> "DCP-T530DW"

TARGET = {  # 1절 구조별 수와 세부 구성
    "compound": {"diff": 15, "three": 3, "same": 4},
    "two_models": {"diff": 12, "only": 6},
    "conditional": {"": 10}, "false_premise": {"": 8}, "hard_answerable": {"": 7},
    "undeterminable": {"": 5}, "unanswerable": {"external": 3, "price_as": 3, "cert": 2, "elsewhere": 2},
    "single": {"procedure": 5, "condition": 4, "troubleshoot": 4, "setting": 3, "screen": 2, "spec": 2},
}
STEP_OF = {"compound": 2, "two_models": 2, "conditional": 3, "false_premise": 3, "undeterminable": 3,
           "hard_answerable": 3, "single": 4, "unanswerable": 4}

CANDIDATES: list[dict] = []


def C(pid, st, sub, pr, pages, models, ev, it, note, anchors=(), avoid="", terms=(), src=None):
    """pages: "L:515 L:528"  models: "L2605DW T930DW"  anchors: [("L:515", "문자열"), ...]"""
    pg = [{"document_id": DOC[p.split(":")[0]], "pdf_page": int(p.split(":")[1])} for p in pages.split()]
    CANDIDATES.append({
        "pool_id": pid, "structure": st, "sub": sub, "priority": pr,
        "document_id": DOC[src] if src else (pg[0]["document_id"] if pg else ""),
        "pages": pg, "models": [SHORT[m] for m in models.split()],
        "evidence_form": ev, "info_type": it, "note": note,
        "anchors": [(DOC[a.split(":")[0]], int(a.split(":")[1]), s) for a, s in anchors],
        "avoid": avoid, "search_terms": list(terms), "step": STEP_OF[st],
    })


# ===================== Step 2: 복합 =====================
# 서로 다른 쪽 두 항목 (primary 15)
C("P-CP01", "compound", "diff", 1, "L:528 L:515", "L2605DW", "multi_page", "메뉴 경로",
  "드럼 남은 수명 보는 메뉴 + 새 드럼으로 바꾼 뒤 카운터 재설정 방법(교체 안 했으면 재설정 금지)",
  [("L:528", "[부품 수명]"), ("L:515", "드럼 카운터를 재설정하지 마십시오")], avoid="Q07(MFC-L2805DW 드럼 카운터) 사실과 다른 모델로")
C("P-CP02", "compound", "diff", 1, "L:510 L:553", "L2464DW", "multi_page", "동작 조건·결과·제약",
  "토너 교체 순서(녹색 잠금 레버) + 새 토너 넣으면 '계속 모드'가 기본값으로 돌아감",
  [("L:510", "녹색 잠금 레버"), ("L:553", "출고시 초기 설정(\"Stop\")으로 돌아갑니다")])
C("P-CP03", "compound", "diff", 1, "L:541 L:543", "L2640DW", "multi_page", "동작 조건·결과·제약",
  "절전 진입 시간 바꾸는 메뉴(일반 설정>환경보호) + 자동 전원 꺼짐이 안 되는 조건(네트워크·전화선 연결, 보안 인쇄 데이터)",
  [("L:541", "[환경보호]"), ("L:543", "전원 Off 모드로 전환되지 않습니다")])
C("P-CP04", "compound", "diff", 1, "L:223 L:626", "L2805DW", "multi_page", "설정값·범위·기본값",
  "동보 전송 그룹 만드는 방법 + 그룹 최대 개수(20)",
  [("L:626", "그룹 최대 20")], avoid="D1-30(MFC-L2885DW 그룹 20)·D1-02(동보 위치 수) 사실 제외")
C("P-CP05", "compound", "diff", 1, "I:166 I:460", "T930DW", "multi_page", "사양 수치",
  "같은 팩스 여러 곳 보내는 방법 + 최대 몇 곳(90 = 주소록 40 + 수동 50)",
  [("I:460", "동보 전송 90")], avoid="DHS-4(주소록 40개) 사실은 묻지 않음")
C("P-CP06", "compound", "diff", 2,"I:421 I:422", "T930DW", "multi_page", "설정값·범위·기본값",
  "화면 밝기 단계(밝게/중간/진하게) + 백라이트 켜짐 유지 시간 선택지(10초~5분)",
  [("I:421", "[밝게], [중간] 또는 [진하게]"), ("I:422", "[조명타이머]")])
C("P-CP07", "compound", "diff", 1, "I:418 I:413", "T730DW", "multi_page", "동작 조건·결과·제약",
  "날짜·시간 설정 경로(Initial Setup>Date & Time) + 정전 뒤엔 다시 입력해야 함(DCP 모델)",
  [("I:418", "[Date & Time (날짜및시간)]"), ("I:413", "날짜 및 시간을 다시 입력해야 합니다")], avoid="D1-01(MFC-T930DW 24시간)과 다른 모델")
C("P-CP08", "compound", "diff", 1, "I:397 I:379", "T835DW", "multi_page", "절차 순서",
  "인쇄 품질 점검 시트 뽑는 경로 + 헤드 청소 색 선택(검정/3색/4색)과 잉크 소모",
  [("I:397", "[Check Quality (품질 확인)]"), ("I:379", "프린트 헤드 청소 시 잉크가 소모됩니다")])
C("P-CP09", "compound", "diff", 1, "I:405 I:401", "T730DW","multi_page", "문제 해결",
  "세로줄 → 용지 급지 조정(Correct Feed) + 인쇄 정렬 확인",
  [("I:405", "[Correct Feed (올바른 공급)]")])
C("P-CP10", "compound", "diff", 2,"I:269 I:368", "T830DW", "multi_page", "동작 조건·결과·제약",
  "네트워크만 초기화하는 경로 + 관리자 암호는 남고 [모든 설정]으로만 초기화됨",
  [("I:269", "[Network Reset (네트워크초기화)]"), ("I:368", "관리자 암호를 재설정할 수 있습니다")])
C("P-CP11", "compound", "diff", 1, "I:259 I:260", "T830DW","multi_page", "문제 해결",
  "무선 연결 보고서 인쇄 경로 + 보고서에 TS-02가 나왔을 때 조치(공유기 가까이, MAC 필터)",
  [("I:260", "TS-02")])
C("P-CP12", "compound", "diff", 1, "QL:2 L:298", "L2805DW", "multi_page", "설치(QSG)",
  "QSG 수동 무선 설정 LCD 경로(메뉴>네트워크>WLAN(Wi-Fi)>네트워크 찾기) + 설명서의 무선 LAN 켜기/끄기 경로",
  [("QL:2", "[네트워크 찾기]"), ("L:298", "무선 LAN 실행/해제")], src="QL",
  avoid="NEW-QSG-07(L2805 전화선 단계 건너뛰기) 제외 — 무선 경로만")
C("P-CP13", "compound", "diff", 1, "QI:7 I:259", "T830DW", "multi_page", "설치(QSG)",
  "QSG 수동 무선 설정(DCP): WLAN Enable? 질문에 On 선택 + 실패하면 설명서의 WLAN 보고서 인쇄 경로",
  [("QI:7", "[WLAN Enable? (WLAN 활성화?)]")], src="QI")
C("P-CP14", "compound", "diff", 1, "QI:5 I:397", "T530DW", "multi_page", "설치(QSG)",
  "첫 설치 때 품질 확인 시트 고르는 선택지(없음/조금/약 절반/많음) + 나중에 품질 점검 다시 하는 메뉴",
  [("QI:5", "About Half"), ("I:397", "[ImproveQuality (품질 향상)]")], src="QI",
  avoid="NEW-QSG-03(T730 정렬 시트)·NEW-QSG-02(T835 초기 청소)와 다른 항목")
C("P-CP15", "compound", "diff", 2,"L:143 L:145", "L2640DW", "multi_page", "절차 순서",
  "신분증 복사할 때 카드 위치(위·왼쪽 4.0mm 이상) + 복사 진하기 바꾸는 옵션",
  [("L:143", "4.0 mm 이상"), ("L:145", "[농도]")], avoid="DHS-19/23(잉크젯 ID 복사)와 다른 문서·모델")
C("P-CP16", "compound", "diff", 2, "L:135 L:626", "L2885DW", "multi_page", "기능 유무·지원 모델",
  "양면 복사 때 ADF에 넣어야 함·A4만 + 자동 양면 복사 지원 모델",
  [("L:135", "자동 양면 복사 기능을 사용하려면 문서를 ADF에 넣어야 합니다")],
  avoid="Q08(L2885 양면 스캔·스캐너 유리)·D1-02/25/30(팩스 수치) 제외")
C("P-CP17", "compound", "diff", 1, "L:175 L:212", "L2805DW", "multi_page", "절차 순서",
  "팩스/전화 모드에서 빠른 이중 벨 울리는 시간 설정 + 그때 외선 전화로 받는 방법(온훅, 내선은 #51)",
  [("L:212", "#51")])
C("P-CP18", "compound", "diff", 2, "L:204 L:206", "L2885DW", "multi_page", "절차 순서",
  "원격 액세스 코드 설정 + 밖에서 저장 팩스 받는 원격 명령(96 → 2)",
  [("L:206", "96 팩스 검색")])
C("P-CP19", "compound", "diff", 2, "I:195 I:460", "T930DW", "multi_page", "설정값·범위·기본값",
  "동보 전송 그룹 만들기 + 그룹 최대 6개", [("I:460", "그룹 최대 6")], avoid="DHS-4(주소록 40개) 제외")
C("P-CP20", "compound", "diff", 2, "L:536 L:537", "L2805DW", "multi_page", "설정값·범위·기본값",
  "기본 모드(팩스) 바꾸기 + 다른 모드 쓴 뒤 돌아오는 시간 선택지", [("L:537", "[모드 타이머]")])
C("P-CP21", "compound", "diff", 2, "L:555 L:557", "L2885DW", "multi_page", "메뉴 경로",
  "모든 번호 앞에 붙는 접두 번호 + 잘못 거는 것 막는 전화 걸기 제한")
C("P-CP22", "compound", "diff", 2, "L:540 L:544", "L2885DW", "multi_page", "메뉴 경로",
  "일광 절약 시간 자동 변경 + 날짜·시간 설정")
C("P-CP23", "compound", "diff", 2, "L:299 L:300", "L2464DW", "multi_page", "문제 해결",
  "WLAN 보고서 인쇄 + TS-01(무선 꺼짐, 유선 케이블 연결 해제) 조치", [("L:300", "TS-01")])
C("P-CP24", "compound", "diff", 2, "L:194 L:199", "L2885DW", "multi_page", "동작 조건·결과·제약",
  "받은 팩스를 다른 팩스기로 넘기기 + 메모리 수신을 끌 때 저장된 팩스 처리")
C("P-CP25", "compound", "diff", 1, "QL:2 L:299", "L2885DW", "multi_page", "설치(QSG)",
  "QSG: 무선 설정 실패 시 제품·공유기 재시작 후 반복 + 설명서의 WLAN 보고서 인쇄 경로(터치 모델)",
  [("QL:2", "설정에 실패한 경우"), ("L:299", "WLAN 보고서")], src="QL",
  avoid="NEW-QSG-09(L2885 언어 경로)·DHS-20(LINE 단자) 제외")
C("P-CP26", "compound", "diff", 1, "QI:5 I:401", "T830DW", "multi_page", "설치(QSG)",
  "QSG 인쇄 정렬 조정(권장) 단계 + 나중에 설명서 메뉴로 정렬 다시 확인하는 경로",
  [("QI:5", "정렬 확인 메시지가 표시되면"), ("I:401", "인쇄 정렬 확인")], src="QI",
  avoid="NEW-QSG-03(T730 정렬 시트 놓는 방향) 제외")
# 세 항목 이상 (primary 3)
C("P-CT1", "compound", "three", 1, "L:528 L:513 L:515", "L2464DW", "multi_page", "절차 순서",
  "드럼 수명 확인 → 드럼 교체(토너를 새 드럼에 끼우기) → 카운터 재설정, 세 단계",
  [("L:513", "새 드럼 유니트의 포장을 풉니다")])
C("P-CT2", "compound", "three", 1, "I:397 I:379 I:401", "T730DW", "multi_page", "문제 해결",
  "품질 점검 시트 → 헤드 청소 → 정렬 확인, 흐릿한 출력 대응 세 항목")
C("P-CT3", "compound", "three", 2, "I:418 I:420 I:413", "T835DW", "multi_page", "메뉴 경로",
  "날짜·시간, 시간대, 정전 후 재입력 여부 세 항목")
C("P-CT4", "compound", "three", 1, "QL:2", "L2464DW", "body", "설치(QSG)",
  "QSG 한 쪽: LCD 모델 언어 선택 경로 + 수동 무선 LCD 경로 + 기본 암호 위치(뒷면 Pwd)",
  [("QL:2", "[사용 언어]"), ("QL:2", "“Pwd”")], src="QL",
  avoid="NEW-QSG-08(L2640 언어)·09(L2885 터치 언어)·10(L2605 문자 입력)과 다른 모델")
C("P-CT5", "compound", "three", 2, "L:223 L:626 L:227", "L2805DW", "multi_page", "절차 순서",
  "동보 그룹 만들기·최대 그룹 수·그룹 삭제", avoid="D1-02(동보 위치)·D1-23(바로 가기 10)·D1-25(메모리 전송) 제외")
# 같은 쪽 두 항목 (primary 4)
C("P-CS1", "compound", "same", 1, "L:553", "L2640DW", "body", "설정값·범위·기본값",
  "토너 교체 표시 뒤 계속 인쇄 설정의 기본값(Stop) + 새 토너 넣으면 다시 Stop/품질 보장 안 됨",
  [("L:553", "인쇄 품질을 보장할 수 없습니다")])
C("P-CS2", "compound", "same", 1, "L:543", "L2805DW", "body", "동작 조건·결과·제약",
  "자동 전원 끄기 메뉴 경로 + 전화선 연결 상태면 전원 Off로 안 감", [("L:543", "[자동 전원 끄기]")])
C("P-CS3", "compound", "same", 1, "I:99", "T930DW", "body", "동작 조건·결과·제약",
  "USB 메모리 사진 인쇄: 인식하는 확장자(.JPG만) + 최대 파일 수(999)",
  [("I:99", "999개"), ("I:99", ".JPG")], avoid="D1-27(USB 표준·파일 시스템)과 다른 항목")
C("P-CS4", "compound", "same", 1, "I:201", "T930DW", "body", "동작 조건·결과·제약",
  "외부 자동응답기가 몇 번 울린 안에 받아야 하는지(4회, 2회 권장) + 상대 팩스가 신호음 보내는 시간(8-10초)",
  [("I:201", "8-10초")])
C("P-CS5", "compound", "same", 2, "L:178", "L2885DW", "body", "동작 조건·결과·제약",
  "받은 팩스 양면 인쇄 용지 조건(A4, 60-105 g/m2) + 켜면 자동 축소")
C("P-CS6", "compound", "same", 2, "I:146", "T830DW", "body", "동작 조건·결과·제약",
  "복사 배율 직접 입력 범위(25-400%) + Legal 원본엔 페이지 맞춤 불가", [("I:146", "Legal 크기 문서에는")])

# ===================== Step 2: 두 모델 비교 =====================
C("P-TM01", "two_models", "diff", 1, "I:421", "T530DW T930DW", "body", "메뉴 경로",
  "화면 밝기: DCP는 LCD Contrast(흐리게/진하게), MFC는 LCD 설정>조명(밝게/중간/진하게)", [("I:421", "[LCD Contrast (LCD 명암)]")])
C("P-TM02", "two_models", "diff", 2, "I:426", "T730DW T930DW", "body", "메뉴 경로",
  "표시 언어 변경 경로: 메뉴>Initial Setup>Local Language vs 설정>초기 설정>사용 언어")
C("P-TM03", "two_models", "diff", 2, "I:269", "T835DW T930DW", "body", "메뉴 경로",
  "네트워크 초기화 경로가 DCP/MFC 분기별로 다름")
C("P-TM04", "two_models", "diff", 1, "I:26", "T730DW T830DW", "body", "기능 유무·지원 모델",
  "USB 포트 위치: T730은 제품 바깥, T830은 스캐너 커버 열고 안쪽(이더넷 포함)", [("I:26", "USB 포트는 그림과 같이 제품 외부에 있습니다")])
C("P-TM05", "two_models", "diff", 1, "L:623", "L2805DW L2885DW", "table_row", "사양 수치",
  "비품 포함 무게 11.6kg vs 11.8kg", [("L:623", "11.6 kg")], avoid="DEV-07(HL-L2464DW·DCP-L2640DW 무게) 제외")
C("P-TM06", "two_models", "diff", 2, "L:623", "L2464DW L2885DW", "table_row", "사양 수치",
  "최대 절전 소비 전력 약 0.6W vs 0.7W", avoid="DEV-07(무게) 제외")
C("P-TM07", "two_models", "diff", 1, "L:624", "L2605DW L2885DW", "table_row", "사양 수치",
  "인쇄 소음(LpAm) 48 vs 49 dB(A)", [("L:624", "LpAm = 49 dB (A)")], avoid="D1-04(HL-L2464DW 48dB) 제외")
C("P-TM08", "two_models", "diff", 1, "L:627", "L2464DW L2805DW", "table_row", "사양 수치",
  "자동 양면 인쇄 속도: 최대 15면/분 vs 16페이지/분(A4)", [("L:627", "최대 15면/분")], avoid="D1-16(DCP-L2605DW 양면 속도) 제외")
C("P-TM09", "two_models", "diff", 1, "L:79", "L2464DW L2605DW", "body", "메뉴 경로",
  "시험 인쇄 경로: HL은 프린터>시험 인쇄, DCP-L2605DW는 프린터>인쇄 옵션>시험 인쇄", [("L:79", "[인쇄 옵션]")])
C("P-TM10", "two_models", "diff", 2, "L:515", "L2640DW L2885DW", "body", "절차 순서",
  "드럼 카운터 재설정: OK+▲ 동시 vs 터치스크린 오류 화면에서")
C("P-TM11", "two_models", "diff", 2, "L:528", "L2464DW L2885DW", "body", "메뉴 경로",
  "부품 수명 확인: LCD 모델은 토너/드럼 선택, 터치 모델은 드럼 수명 표시")
C("P-TM12", "two_models", "diff", 1, "L:172 L:212", "L2805DW L2885DW", "table_row", "절차 순서",
  "수동으로 팩스 받거나 음성 전화 받을 때 누르는 버튼: 온훅 vs [픽업]", [("L:212", "[픽업]")])
C("P-TM13", "two_models", "diff", 2, "L:241", "L2805DW L2885DW", "table_row", "절차 순서",
  "외선 전화로 받은 팩스를 기기가 받게 하기: 시작+b vs [팩스 시작]+[수신]")
C("P-TM14", "two_models", "diff", 1, "I:413 L:534", "T730DW L2885DW", "multi_page", "동작 조건·결과·제약",
  "정전 시 날짜·시간: T730은 다시 입력, L2885는 약 60시간 유지(지연 팩스도)",
  [("L:534", "약 60시간")], avoid="D1-13(MFC-L2805DW 2시간)·D1-01(T930 24시간) 제외")
C("P-TM15", "two_models", "diff", 1, "I:422 L:548", "T930DW L2885DW", "multi_page", "설정값·범위·기본값",
  "백라이트 유지 시간 선택지: 10초~5분 vs 10/20/30초", [("L:548", "[20초]")])
C("P-TM16", "two_models", "diff", 1, "I:51 L:55", "T530DW L2464DW", "multi_page", "사양 수치",
  "인쇄 안 되는 가장자리: 잉크젯 낱장 3mm vs 레이저 A4 4.2mm", [("I:51", "3mm"), ("L:55", "4.2 mm")])
C("P-TM18", "two_models", "diff", 1, "QL:2", "L2885DW L2640DW", "body", "설치(QSG)",
  "QSG 수동 무선 설정: 터치 모델 [Wi-Fi 네트워크 찾기] vs LCD 모델 메뉴>네트워크>WLAN(Wi-Fi)>네트워크 찾기",
  [("QL:2", "[Wi-Fi 네트워크 찾기]")], src="QL", avoid="NEW-QSG-08/09(언어 경로) 제외")
C("P-TM19", "two_models", "diff", 1, "QI:7", "T530DW T930DW", "body", "설치(QSG)",
  "QSG 수동 무선: DCP는 [Find Network]→WLAN Enable?→On, MFC는 [Wi-Fi 네트워크 찾기]→예",
  [("QI:7", "[Find Network (네트워크 찾기)]")], src="QI")
C("P-TM20", "two_models", "diff", 2, "I:267", "T530DW T930DW", "body", "메뉴 경로",
  "글로벌 IP 감지 경로 DCP/MFC 차이")
C("P-TO01", "two_models", "only", 1, "I:461", "T730DW T530DW", "footnote", "기능 유무·지원 모델",
  "ADF 스캔 해상도 1200×600dpi는 ADF 모델만(각주 3) — T530은 ADF 없음", [("I:461", "ADF 모델만 해당")])
C("P-TO02", "two_models", "only", 1, "I:460", "T930DW T835DW", "table_row", "기능 유무·지원 모델",
  "팩스 그룹 최대 6 — 팩스 사양은 MFC-T930DW만, DCP-T835DW는 해당 없음", [("I:460", "이 기능은 MFC-T930DW/MFC-T935DW에서 사용할 수 있습니다")],
  avoid="DHS-4(주소록 40개) 제외")
C("P-TO03", "two_models", "only", 1, "I:461", "T930DW T830DW", "table_row", "기능 유무·지원 모델",
  "USB 메모리 사진 인쇄 파일 형식(JPEG, Progressive JPEG 불가) — MFC만", [("I:461", "Progressive JPEG")], avoid="D1-27(T930 USB 표준·FAT) 제외")
C("P-TO04", "two_models", "only", 1, "I:157", "T835DW T530DW", "table_row", "기능 유무·지원 모델",
  "복사 옵션 [용지함 선택]은 DCP-T830DW/T835DW만 — T530 목록에 없음", [("I:157", "[Select Tray (용지함 선택)]")])
C("P-TO05", "two_models", "only", 1, "L:627", "L2640DW L2464DW", "table_row", "기능 유무·지원 모델",
  "프린터 에뮬레이션(PCL6/BR-Script3/PDF 1.7) — HL-L2464DW는 목록에 없음", [("L:627", "PCL6, BR-Script3")], avoid="D1-20(DCP-L2605DW 에뮬레이션) 제외")
C("P-TO06", "two_models", "only", 1, "L:626", "L2885DW L2805DW", "table_row", "기능 유무·지원 모델",
  "자동 양면 복사(ADF에서) — L2885만, L2805 목록에 없음", [("L:626", "자동 양면 복사")],
  avoid="D1-02/25/30(L2805·L2885 팩스 수치) 제외")
C("P-TO07", "two_models", "only", 2, "L:628", "L2885DW L2640DW", "table_row", "기능 유무·지원 모델",
  "NFC — MFC-L2885DW만", [("L:628", "NFC")])
C("P-TO08", "two_models", "only", 2, "L:77", "L2605DW L2464DW", "body", "기능 유무·지원 모델",
  "제어판에서 문서 종류(그래픽/문자) 인쇄 설정 — 관련 모델에 HL-L2464DW 없음")

# ===================== Step 3: 조건부 =====================
C("P-KD01", "conditional", "country", 1, "L:622", "L2464DW", "table_row", "사양 수치",
  "한국 구입 시 LCD 글자 수(10자(2바이트)×2줄) vs 한국 제외 16자×2줄", [("L:622", "(한국의 경우)")])
C("P-KD02", "conditional", "country", 1, "L:630", "L2640DW", "table_row", "소모품·수명",
  "인도에서 산 경우 표준 토너 코드 TN2570(기타 국가 TN2560), 약 1,200쪽", [("L:630", "TN2570 (인도의 경우)")], avoid="D1-10/D1-15(인박스 토너) 제외")
C("P-KD03", "conditional", "country", 1, "L:631", "L2464DW", "table_row", "소모품·수명",
  "호주·뉴질랜드 구입 시 드럼 코드 DR2530(인도 DR2570, 기타 DR2560)", [("L:631", "DR2530")], avoid="D1-12(L2640 드럼 수명) 제외")
C("P-KD04", "conditional", "country", 2, "L:630", "L2640DW", "table_row", "소모품·수명",
  "필리핀에서 산 DCP-L2640DW 기본 제공 토너 약 3,000쪽")
C("P-KD05", "conditional", "country", 2, "L:630", "L2464DW", "table_row", "소모품·수명",
  "호주에서 산 HL-L2464DW 기본 제공 토너 약 700쪽")
C("P-KD06", "conditional", "paper_size", 1, "I:61", "T835DW", "table_row", "설정값·범위·기본값",
  "다용도 용지함 일반 용지: A4/Letter 이하 80매, 그보다 큰 용지 1매(괄호 모델 목록)", [("I:61", "1(A4/Letter")], avoid="D1-14/22/05(용지함 150·수동 슬롯) 제외")
C("P-KD07", "conditional", "footnote", 1, "I:60", "T530DW", "footnote", "기능 유무·지원 모델",
  "Legal 크기 복사: 각주 2로 T730 이상만 — T530은 안 됨", [("I:60", "DCP-T730DW/DCP-T735DW/DCP-T830DW/DCP-T835DW/MFC-T930DW/MFC-T935DW만 해당")])
C("P-KD08", "conditional", "page_split", 1, "I:456 I:457 I:459", "T930DW", "page_split", "사양 수치",
  "전원 끈 상태 소비 전력(456 표가 457로 이어져 약 0.10W) + 각주 5: 꺼져 있어도 헤드 유지보수로 주기적으로 켜짐",
  [("I:457", "약 0.10W"), ("I:459", "자동으로 켜졌다가 꺼집니다")], avoid="D1-29(T930 대기 전력) 제외 — 전원 Off 행만")
C("P-KD09", "conditional", "page_split", 2, "I:457 I:458", "T830DW", "page_split", "사양 수치",
  "크기 행이 457→458로 이어짐(T830 치수는 458), 무게 9.6kg")
C("P-KD10", "conditional", "footnote", 1, "L:625", "L2805DW", "footnote", "동작 조건·결과·제약",
  "105 g/m2 이상 용지는 뒷면 커버 열고 페이스업 배지(각주 1)", [("L:625", "105 g/m2 이상인 경우")])
C("P-KD11", "conditional", "paper_weight", 1, "L:625", "L2605DW", "table_row", "설정값·범위·기본값",
  "200 g/m2 두꺼운 종이: 용지함 60-163, 수동 급지 슬롯 60-230 → 수동 슬롯만", [("L:625", "60 - 230 g/m2")])
C("P-KD12", "conditional", "country", 1, "L:416", "L2885DW", "footnote", "동작 조건·결과·제약",
  "한국(홍콩·대만 포함)에선 Web Connect가 영어 파일 이름만 지원, 한글 이름 파일은 다운로드 안 됨", [("L:416", "영어로 작성된 파일 이름만 지원")])
C("P-KD13", "conditional", "country", 2, "I:277", "T930DW", "body", "동작 조건·결과·제약",
  "MFC-T930DW Web Connect 한국 조건(파일 이름)")
C("P-KD14", "conditional", "paper_weight", 2, "I:61", "T530DW", "table_row", "설정값·범위·기본값",
  "광택지 평량: 용지함 최대 220gsm vs 수동 급지 슬롯 최대 300gsm", [("I:61", "최대 300gsm")],
  avoid="D1-22(T530 수동 슬롯 1매) 제외 — 평량만")
C("P-KD17", "conditional", "country", 2, "L:39", "L2605DW", "body", "동작 조건·결과·제약",
  "Legal/Folio 일부 지역 사용 불가 + 용지함 뒷면 늘리기", [("L:39", "일부 지역에서는 Legal 및 Folio")])
C("P-KD19", "conditional", "country", 1, "QI:1", "T930DW", "body", "설치(QSG)",
  "나라에 따라 전화선 코드가 상자에 없을 수 있음 → 팩스로 쓰려면 따로 구입", [("QI:1", "국가에 따라 전화선 코드가 포함되지 않을 수 있습니다")], src="QI",
  avoid="NEW-QSG-01(T930 전화선 연결 단계 필수 여부) 제외")
C("P-KD18", "conditional", "paren_models", 2,"L:41", "L2640DW", "body", "동작 조건·결과·제약",
  "양식지 방향: 단면은 인쇄면 아래·위쪽 가장자리 앞, 자동 양면은 인쇄면 위·아래쪽 가장자리 앞", [("L:41", "아래쪽 가장자리를 용지함의 전면 쪽으로")])

# ===================== Step 3: 전제 오류 =====================
C("P-FP01", "false_premise", "", 1, "I:64 I:66", "T530DW", "multi_page", "기능 유무·지원 모델",
  "T530에 ADF가 있다고 가정 → 관련 모델에 없음, 스캐너 유리에 한 장씩", [("I:66", "한 번에 한 페이지씩")], avoid="D1-07/D1-11(T730·T830 ADF) 제외")
C("P-FP02", "false_premise", "", 1, "I:47 I:44", "T530DW", "multi_page", "기능 유무·지원 모델",
  "T530 다용도 용지함 가정 → 없음, 수동 급지 슬롯(한 장씩)", [("I:44", "한 번에 한 장씩")], avoid="D1-05(T730 다용도 용지함)와 다른 모델")
C("P-FP03", "false_premise", "", 1, "I:44 I:47", "T835DW", "multi_page", "기능 유무·지원 모델",
  "T835 수동 급지 슬롯 가정 → 없음, 다용도 용지함 사용", [("I:47", "관련 모델: DCP-T830DW/DCP-T835DW")])
C("P-FP04", "false_premise", "", 1, "L:52 L:54", "L2464DW", "multi_page", "기능 유무·지원 모델",
  "HL-L2464DW ADF 가정 → 관련 모델에 없음, 스캐너 유리 사용", [("L:52", "관련 모델: DCP-L2640DW")], avoid="DHS-8/25·Q06·D1-28(L2640 ADF) 제외")
C("P-FP05", "false_premise", "", 2, "L:154 L:625", "L2805DW", "multi_page", "기능 유무·지원 모델",
  "L2805 ADF 자동 양면 팩스 가정 → L2885 등만(대체 수단 근거 약함)")
C("P-FP06", "false_premise", "", 2, "L:21 L:16", "L2805DW", "multi_page", "기능 유무·지원 모델",
  "L2805 NFC 카드 인증 가정 → L2885/L2920만")
C("P-FP07", "false_premise", "", 1, "QI:2", "T835DW", "body", "설치(QSG)",
  "T835 설치 중 전화선 꽂기 가정 → 이 단계는 MFC-T930DW만, 바로 전원 코드 연결로", [("QI:2", "이 단계는 MFC-T930DW / MFC-T935DW")], src="QI",
  avoid="NEW-QSG-01(MFC-T930DW 전화선) 제외")
C("P-FP08", "false_premise", "", 1, "L:36 L:625", "L2640DW", "multi_page", "기능 유무·지원 모델",
  "L2640 팩스용 LINE 단자 가정 → MFC 모델만, 팩스 기능 없음", [("L:36", "LINE 콘센트(MFC 모델의 경우)")])
C("P-FP09", "false_premise", "", 1, "QI:1", "T530DW", "body", "설치(QSG)",
  "T530 유선 LAN 케이블 가정 → 유선 케이블 안내는 T830/T835/T930만, USB(2m 이하) 또는 무선", [("QI:1", "2m 이하의 USB 2.0 케이블")], src="QI",
  avoid="Q09(T730·T830 유선 LAN) 제외")
C("P-FP10", "false_premise", "", 2, "I:97 I:100", "T830DW", "multi_page", "기능 유무·지원 모델",
  "T830 USB 메모리 직접 사진 인쇄 가정 → MFC-T930DW만")
C("P-FP11", "false_premise", "", 2, "L:64", "L2640DW", "body", "기능 유무·지원 모델",
  "L2640 보안 인쇄 가정 → 관련 모델에 없음", avoid="DHS-9/22(L2885 보안 인쇄) 제외")
C("P-FP12", "false_premise", "", 2, "L:99", "L2605DW", "body", "기능 유무·지원 모델",
  "L2605 FTP 스캔 가정 → 관련 모델에 없음(L2640/L2805/L2885는 있음)")
C("P-FP13", "false_premise", "", 1, "L:182 L:187", "L2805DW", "multi_page", "기능 유무·지원 모델",
  "L2805에 '등록 번호만 받기(허용 목록)' 가정 → L2885 등만, L2805는 차단 목록 사용",
  [("L:182", "관련 모델: MFC-L2820DW/MFC-L2885DW"), ("L:187", "차단 목록에 번호 등록")])

# ===================== Step 3: 확정 불가 =====================
C("P-UD01", "undeterminable", "", 1, "L:630", "L2605DW", "table_row", "소모품·수명",
  "한국 구입 DCP-L2605DW 인박스 토너: 제외 행(인도·한국·필리핀 제외)에 L2605 없음, 한국 행은 L2805만 → 확정 불가",
  [("L:630", "(인도, 한국 및 필리핀 제외)")], avoid="D1-10(MFC-L2885DW 한국)·D1-15(L2805 한국) 제외")
C("P-UD02", "undeterminable", "", 1, "L:630", "L2640DW", "table_row", "소모품·수명",
  "한국 구입 DCP-L2640DW 인박스 토너: 제외 행은 한국 제외, 한국 행은 L2805만 → 확정 불가")
C("P-UD03", "undeterminable", "", 1, "L:630", "L2464DW", "table_row", "소모품·수명",
  "한국 구입 HL-L2464DW 표준 토너 코드: '기타 국가' 표에 HL-L2464DW 없음(호주·뉴질랜드 표에만) → 확정 불가",
  [("L:630", "호주 및 뉴질랜드의 경우")])
C("P-UD04", "undeterminable", "", 1, "L:630", "L2885DW", "table_row", "소모품·수명",
  "인도 구입 MFC-L2885DW 인박스 토너: 인도 행은 DCP 3종만, 다른 행은 인도 제외 → 확정 불가")
C("P-UD08", "undeterminable", "", 1, "QI:1", "T730DW", "body", "설치(QSG)",
  "한국에서 산 T730 상자에 USB 케이블이 있나 → '일부 국가의 경우 포함'만 있고 어느 나라인지 없음 → 확정 불가(2m 이하 USB 2.0 권장은 답 가능)",
  [("QI:1", "(일부 국가의 경우 포함)")], src="QI")
C("P-UD05", "undeterminable", "", 2,"L:630", "L2605DW", "table_row", "소모품·수명",
  "필리핀 구입 DCP-L2605DW 인박스 토너: 필리핀 행은 L2640만, 제외 행엔 L2605 없음 → 확정 불가")
C("P-UD06", "undeterminable", "", 2, "L:630", "L2464DW", "table_row", "소모품·수명",
  "한국 구입 HL-L2464DW 인박스 토너: 기타 국가 표에 HL 행 없음 → 확정 불가")
C("P-UD07", "undeterminable", "", 2, "L:630 L:631", "L2805DW", "page_split", "소모품·수명",
  "인도 구입 MFC-L2805DW 인박스 토너: 인도 행 3,000쪽은 DCP만, 제외 행은 인도 제외(631 각주까지 이어짐) → 확정 불가",
  avoid="D1-15(L2805 한국 3,000쪽) 제외 — 인도 조건만")

# ===================== Step 3: 거절 함정 =====================
C("P-HA01", "hard_answerable", "", 1, "L:520", "L2805DW", "body", "문제 해결",
  "증상: 세로 줄무늬 + '드럼!' 표시 → 코로나 와이어 청소, 탭을 홈 위치로", [("L:520", "코로나 와이어")])
C("P-HA02", "hard_answerable", "", 1, "L:499", "L2640DW", "table_row", "문제 해결",
  "증상: 번개 뒤 전원이 안 켜짐 → 전원 코드 빼고 10분 뒤 다시", [("L:499", "10분 동안 기다린 후")])
C("P-HA03", "hard_answerable", "", 1, "I:408", "T830DW", "body", "동작 조건·결과·제약",
  "옮기려고 플러그 뽑기 전 기다릴 것: 헤드가 제자리로 갈 때까지 기계 소리 멈춤 확인", [("I:408", "홈포지셔닝")])
C("P-HA13", "hard_answerable", "", 1, "QL:1", "L2464DW", "body", "설치(QSG)",
  "'컴퓨터에 꽂을 선 아무거나 되나' → 2m 이하 USB 2.0(A/B) 권장, 유선 연결 케이블은 따로 구입",
  [("QL:1", "2m 이하의 USB 2.0 케이블(유형 A/B)")], src="QL", avoid="DEV-06(HL 유선 LAN 지원 여부) 제외 — USB만")
C("P-HA04", "hard_answerable", "", 2,"L:529", "L2464DW", "body", "동작 조건·결과·제약",
  "옮기기 전 얼마나 꺼 둬야 하나 → 열이 식도록 10분 이상", [("L:529", "10분 이상")])
C("P-HA05", "hard_answerable", "", 1, "I:372", "T730DW", "body", "소모품·수명",
  "잉크 언제 채우나(창으로 보고 최소 라인 이하이면)", [("I:372", "최소 라인")])
C("P-HA06", "hard_answerable", "", 2, "I:394", "T830DW", "body", "문제 해결",
  "종이 걸림 예방: 픽업 롤러를 물 적신 천으로 청소")
C("P-HA07", "hard_answerable", "", 1, "L:44", "L2885DW", "body", "절차 순서",
  "라벨지: 뒷면 커버 열고 수동 공급 슬롯에 인쇄면 위로 한 장씩", [("L:44", "인쇄면이 위로 향하도록")])
C("P-HA08", "hard_answerable", "", 2, "I:66", "T835DW", "body", "동작 조건·결과·제약",
  "스캐너 유리에 올릴 수 있는 무게(최대 2kg), 커버 강제로 누르지 말 것")
C("P-HA09", "hard_answerable", "", 2, "L:46", "L2605DW", "body", "절차 순서",
  "봉투 인쇄 전 뒤쪽 녹색 레버 2개 내리기", [("L:46", "2개의 녹색 레버")])
C("P-HA10", "hard_answerable", "", 2, "I:387", "T530DW", "body", "문제 해결",
  "플래튼 청소(플러그 뽑고 마른 천)")
C("P-HA12", "hard_answerable", "", 1, "QL:1", "L2605DW", "body", "설치(QSG)",
  "용지함에 종이를 얼마나 채우나 → 표시선을 넘지 않게(QSG 그림 문구)", [("QL:1", "이 표시를 초과하지 마십시오")], src="QL",
  avoid="NEW-QSG-06(HL 주황색 부품) 제외")

# ===================== Step 4: 단일 =====================
C("P-SG01", "single", "procedure", 1, "QI:3", "T530DW", "body", "설치(QSG)",
  "첫 설정에서 [Set up?] 표시 → ▲, [Set up using LCD] 선택 후 OK", [("QI:3", "[Set up?")], src="QI", avoid="NEW-QSG-05(macOS) 제외")
C("P-SG02", "single", "procedure", 1, "QI:3", "T930DW", "body", "설치(QSG)",
  "잉크 채우기 첫 동작: 탱크 커버 열고 캡을 빼서 커버 뒷면 안쪽에 둠", [("QI:3", "캡(1)을 제거하고")], src="QI")
C("P-SG03", "single", "condition", 1, "QI:4", "T835DW", "body", "설치(QSG)",
  "잉크가 안 들어가거나 너무 느리면 병을 뺐다가 다시 꽂기", [("QI:4", "너무 느리게 채")], src="QI", avoid="NEW-QSG-02(초기 청소 중 다음 단계) 제외")
C("P-SG04", "single", "procedure", 1, "QI:4", "T530DW", "body", "설치(QSG)",
  "1줄 LCD 모델 날짜·시간: OK 누른 뒤 ▲▼로 숫자 선택하고 OK", [("QI:4", "날짜 및 시간 설정")], src="QI")
C("P-SG05", "single", "setting", 1, "QI:6", "T830DW", "body", "설치(QSG)",
  "제품 설정 관리 기본 암호 위치(뒷면 Pwd)와 즉시 변경 권장", [("QI:6", "Pwd")], src="QI")
C("P-SG06", "single", "condition", 1, "QI:6", "T835DW", "body", "설치(QSG)",
  "수동 무선 설정 전 SSID·네트워크 키를 모르면 네트워크 관리자나 공유기 제조사에 문의", [("QI:6", "제조업체에 문의하십시오")], src="QI",
  avoid="NEW-QSG-03(T730 정렬 시트) 제외")
C("P-SG07", "single", "procedure", 2, "QI:3", "T930DW", "body", "설치(QSG)",
  "MFC 첫 설정: QR 코드 화면 → [제품에서 설정] 화면", src="QI")
C("P-SG08", "single", "condition", 1, "I:463", "T830DW", "footnote", "동작 조건·결과·제약",
  "맥에서 쓰려면: Mac 드라이버 없음, AirPrint로 인쇄·스캔(각주 7)", [("I:463", "Mac 드라이버가 제공되지 않습니다")])
C("P-SG09", "single", "spec", 1, "I:464", "T835DW", "table_row", "소모품·수명",
  "컬러 잉크 한 병 대략 5,000쪽(ISO/IEC 24712 기반)", [("I:464", "약 5000페이지")], avoid="DHS-2(T530 검정 7,500) 제외")
C("P-SG10", "single", "spec", 1, "I:462", "T835DW", "footnote", "사양 수치",
  "Wi-Fi Direct 보안은 WPA2-PSK(AES)만(각주)", [("I:462", "Wi-Fi Direct는 WPA2-PSK(AES)만 지원합니다")], avoid="D1-21/Q09(유선 LAN 케이블) 제외")
C("P-SG11", "single", "setting", 1, "I:211", "T930DW", "table_row", "설정값·범위·기본값",
  "송신 확인 보고서 옵션(오류만 등) + 실시간 송신이면 이미지가 안 나옴", [("I:211", "[오류만(+이미지)]")])
C("P-SG12", "single", "setting", 2, "I:177", "T930DW", "body", "설정값·범위·기본값",
  "수신 모드 선택지 4가지(팩스만/팩스전화/외부 TAD/수동)와 경로", [("I:177", "[외부 TAD]")])
C("P-SG13", "single", "setting", 2, "L:483", "L2805DW", "body", "설정값·범위·기본값", "다이얼 톤 감지 설정")
C("P-SG14", "single", "setting", 1, "L:484", "L2885DW", "body", "설정값·범위·기본값",
  "인터넷 전화(VoIP) 쓰면 호환성을 Basic(VoIP용)으로", [("L:484", "Basic으로 변경할 것을 권장")])
C("P-SG15", "single", "troubleshoot", 1, "I:298", "T730DW", "table_row", "문제 해결",
  "[Cannot Print ##] → 이물질 제거, 계속되면 플러그 뽑고 몇 분 뒤", [("I:298", "[Cannot Print ##")])
C("P-SG16", "single", "troubleshoot", 1, "I:342", "T530DW", "table_row", "문제 해결",
  "종이가 안 들어감 → 용지함 끝까지, 뒤쪽 걸림 해제 커버 닫힘 확인", [("I:342", "용지 걸림 해제 커버")])
C("P-SG17", "single", "troubleshoot", 1, "I:363", "T835DW", "table_row", "문제 해결",
  "복사본에 검은 줄 → 유리·흰 막대·흰 플라스틱 청소", [("I:363", "검은색 선")])
C("P-SG18", "single", "troubleshoot", 1, "L:472", "L2464DW", "table_row", "문제 해결",
  "출력이 안 나옴 → 전원 Off 모드인지 확인, 전원 버튼 누르고 다시 보내기", [("L:472", "전원 Off 모드")])
C("P-SG19", "single", "troubleshoot", 2, "L:475", "L2805DW", "table_row", "문제 해결", "전체가 흐림 → 토너 절약 모드 해제")
C("P-SG20", "single", "screen", 1, "L:442", "L2605DW", "table_row", "화면·표시등 상태",
  "[T1 용지 없음] 표시의 원인과 조치", [("L:442", "[T1 용지 없음]")])
C("P-SG21", "single", "screen", 1, "L:443", "L2805DW", "table_row", "화면·표시등 상태",
  "[드럼 교체] 표시 의미와 조치", [("L:443", "[드럼 교체]")], avoid="Q07(L2805 드럼 카운터) 사실 제외")
C("P-SG22", "single", "procedure", 1, "L:465", "L2640DW", "body", "절차 순서",
  "배출 쪽에 종이 걸림 → 양손으로 스캐너 열고 빼낸 뒤 닫기", [("L:465", "양손을 사용하여 스캐너를 엽니다")])
C("P-SG24", "single", "troubleshoot", 2, "L:480", "L2885DW", "table_row", "문제 해결", "다이얼 톤이 안 들림 → 코드·LINE 확인")
C("P-SG25", "single", "condition", 2, "I:170", "T930DW", "body", "동작 조건·결과·제약",
  "상대 회선 통화 중일 때 자동 재다이얼(5분 간격 최대 3회, 기본 설정)", [("I:170", "5분 간격으로 최대 3회")])
C("P-SG26", "single", "procedure", 2, "L:466", "L2605DW", "body", "절차 순서", "제품 뒤쪽 용지 걸림 빼는 순서")
C("P-SG29", "single", "procedure", 1, "QI:4", "T730DW", "body", "설치(QSG)",
  "잉크병 꽂는 법: 탱크 핀을 병 구멍에 맞추고 캡이 탱크 면과 수평이 될 때까지(처음엔 딸깍 소리)", [("QI:4", "딸깍 소리가 납니다")], src="QI",
  avoid="NEW-QSG-02(T835 초기 청소) 제외")
C("P-SG31", "single", "screen", 2, "L:442", "L2885DW","table_row", "화면·표시등 상태",
  "터치 모델 오류 메시지 표의 한 항목(원인·조치)")
C("P-SG32", "single", "spec", 2, "I:464", "T530DW", "table_row", "소모품·수명",
  "교체용 검정 잉크병 모델명(BTD100BK)", [("I:464", "BTD100BK")], avoid="DHS-2(T530 검정 7,500쪽) 제외 — 모델명만")
C("P-SG27", "single", "condition", 1, "L:629", "L2885DW", "footnote", "동작 조건·결과·제약",
  "맥에선 AirPrint만, Mac 드라이버 없음(각주 6)")
C("P-SG28", "single", "condition", 2, "I:181", "T930DW", "body", "동작 조건·결과·제약", "큰 팩스 자동 축소")

# ===================== Step 4: 거절 =====================
C("P-UN01", "unanswerable", "external", 1, "", "L2885DW", "none", "", "Teams 채팅 파일 바로 인쇄 연동", terms=["Teams", "팀즈"])
C("P-UN02", "unanswerable", "external", 1, "", "T730DW", "none", "", "카카오톡 사진 바로 인쇄", terms=["카카오", "KakaoTalk", "카톡"])
C("P-UN03", "unanswerable", "external", 1, "", "L2464DW", "none", "", "아이폰 Siri·단축어 음성 인쇄", terms=["Siri", "시리", "단축어"])
C("P-UN04", "unanswerable", "external", 2, "", "T835DW", "none", "", "삼성 SmartThings 연동", terms=["SmartThings", "스마트싱스"])
C("P-UN05", "unanswerable", "external", 2, "", "L2640DW", "none", "", "Linux(Ubuntu) 드라이버", terms=["Linux", "Ubuntu", "CUPS", "리눅스"])
C("P-UN19", "unanswerable", "external", 2, "", "T930DW", "none", "", "Chromebook 인쇄 — 레이저 사양(p.629)엔 Chrome OS가 있어 잉크젯만 후보",
  terms=["Chromebook", "크롬북", "Chrome OS", "ChromeOS"])
C("P-UN06", "unanswerable", "price_as", 1, "", "L2605DW", "none", "", "국내 출시일", terms=["출시", "발매"])
C("P-UN07", "unanswerable", "price_as", 1, "", "T930DW", "none", "", "무상 보증 기간", terms=["보증 기간", "보증기간", "무상 수리", "무상수리"])
C("P-UN08", "unanswerable", "price_as", 1, "", "T830DW", "none", "", "잉크병 판매 가격", terms=["가격", "판매가"])
C("P-UN09", "unanswerable", "price_as", 2, "", "L2805DW", "none", "", "렌탈·임대 요금", terms=["렌탈", "임대", "대여"])
C("P-UN10", "unanswerable", "price_as", 2, "", "T530DW", "none", "", "출장 수리비", terms=["출장", "방문 수리", "A/S"])
C("P-UN11", "unanswerable", "cert", 1, "", "L2640DW", "none", "", "KC 전파인증 번호", terms=["KC", "전파인증", "적합성평가"])
C("P-UN12", "unanswerable", "cert", 1, "", "L2805DW", "none", "", "EPEAT 등급", terms=["EPEAT"])
C("P-UN13", "unanswerable", "cert", 2, "", "T835DW", "none", "", "환경표지 인증", terms=["환경표지", "환경마크", "녹색인증"])
C("P-UN14", "unanswerable", "cert", 2, "", "L2464DW", "none", "", "TCO Certified 인증", terms=["TCO"])
C("P-UN20", "unanswerable", "cert", 2, "", "T730DW", "none", "", "ENERGY STAR 인증 — 레이저 p.624 각주에 시험 방법으로 1건 있음(제외 예상)",
  terms=["ENERGY STAR", "에너지스타"])
C("P-UN15", "unanswerable", "elsewhere", 1, "I:462", "T930DW", "none", "",
  "분당 인쇄 속도 → 설명서는 '현지 Brother 웹 사이트 참조'만 안내(p.462)", [("I:462", "현지 Brother 웹 사이트에서 사용하시는 모델의 페이지를 참조하십시오")],
  avoid="D1-03(T830 ppm)·D1-18(T730 첫 장)과 다른 모델")
C("P-UN16", "unanswerable", "elsewhere", 1, "I:463", "T835DW", "none", "",
  "지원 최신 OS(목록 밖 macOS 버전) → support.brother.com/os 안내만(p.463)", [("I:463", "support.brother.com/os")])
C("P-UN17", "unanswerable", "elsewhere", 2, "L:629", "L2605DW", "none", "",
  "최신 드라이버 버전 → support.brother.com/downloads 안내만(p.629)", [("L:629", "support.brother.com/downloads")])
C("P-UN18", "unanswerable", "elsewhere", 2, "L:632", "L2464DW", "none", "",
  "현지 Brother 사무소 연락처 → www.brother.com 안내만(p.632)", [("L:632", "현지 Brother 사무소")])


# ---------------------------------------------------------------------------
def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    import sys
    sys.path.insert(0, str(OUT))
    from pool_scan import load_texts  # PDF를 직접 다시 읽음(원문 캐시 파일 없음)
    idx = {f"{d}:{p}": t for (d, p), t in load_texts().items()}
    sig = {(r["document_id"], r["pdf_page"]): r for r in
           (json.loads(l) for l in (OUT / "page_signals.jsonl").read_text(encoding="utf-8").splitlines())}
    used = json.loads((OUT / "used_pages.json").read_text(encoding="utf-8"))
    used_by_page = defaultdict(list)
    for u in used:
        used_by_page[(u["document_id"], u["pdf_page"])].append(u)

    errors, warnings = [], []
    page_steps = defaultdict(set)
    rows = []
    for c in CANDIDATES:
        pages = [(p["document_id"], p["pdf_page"]) for p in c["pages"]]
        # anchors
        for d, p, s in c.pop("anchors"):
            t = idx.get(f"{d}:{p}", "")
            if norm(s) not in t and norm(s).replace(" ", "") not in t.replace(" ", ""):
                errors.append(f"{c['pool_id']}: anchor 없음 {d}:{p} '{s}'")
        # models on pages
        if pages:
            alltext = " ".join(idx.get(f"{d}:{p}", "") for d, p in pages)
            for m in c["models"]:
                is_qsg = any(d.startswith("QSG") for d, _ in pages)
                if m not in alltext and not is_qsg and c["structure"] not in ("false_premise", "two_models", "undeterminable", "unanswerable"):
                    c.setdefault("check", []).append(f"{m}가 근거 쪽 텍스트에 직접 없음(공통 절차 쪽 — 상위 절의 관련 모델로 적용 확인)")
        # step 배정 기록 (거절은 gold가 없지만 안내 쪽도 Step 4 소유로 기록)
        for k in pages:
            page_steps[k].add(c["step"])
        # signals 요약
        sigs = []
        for d, p in pages:
            s = sig[(d, p)]["signals"]
            tag = []
            if s.get("table"): tag.append("표")
            if s.get("footnotes"): tag.append("각주" + ",".join(s["footnotes"]))
            if s.get("paren_models"): tag.append("괄호모델")
            if s.get("country"): tag.append("국가:" + "/".join(s["country"])[:40])
            if s.get("table_continues"): tag.append("다음쪽으로 이어지는 표")
            if s.get("continued_from_prev") and d.startswith("MAN"): tag.append("앞쪽에서 이어짐")
            if s.get("branches"): tag.append(f"모델분기{len(s['branches'])}")
            if s.get("related_models"): tag.append("관련모델")
            if s.get("qsg_steps"): tag.append("QSG단계" + ",".join(s["qsg_steps"]))
            sigs.append(f"{d.split('-')[0][0]}{d.split('-')[1][0]}:{p} " + (" ".join(tag) or "본문"))
        c["signals"] = sigs
        # 공개·비공개 질문과 같은 쪽
        hits = []
        for k in pages:
            for u in used_by_page.get(k, []):
                same_model = bool(set(u["models"]) & set(c["models"]))
                hits.append({"id": u["id"], "page": f"{k[0]}:{k[1]}", "same_model": same_model})
        uniq = {(h["id"], h["page"]): h for h in hits}
        c["used_overlap"] = sorted(uniq.values(), key=lambda h: (h["page"], h["id"]))
        if any(h["same_model"] for h in c["used_overlap"]) and not c["avoid"]:
            warnings.append(f"{c['pool_id']}: 같은 모델·같은 쪽 기존 질문 {[h['id'] for h in c['used_overlap'] if h['same_model']]} — avoid 메모 필요")
        # 거절 검색어
        if c["structure"] == "unanswerable" and c["search_terms"]:
            res = {}
            for term in c["search_terms"]:
                pat = re.compile(re.escape(term), re.I) if re.fullmatch(r"[A-Za-z ]+", term) else None
                n = [k for k, t in idx.items() if (pat.search(t) if pat else term in t)]
                # 영문 약어(KC, TCO 등)는 단어 경계로 다시 확인
                if pat and len(term) <= 4:
                    wb = re.compile(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])")
                    n = [k for k in n if wb.search(idx[k])]
                res[term] = n
            c["search_hits"] = {t: len(v) for t, v in res.items()}
            c["search_hit_pages"] = {t: v[:5] for t, v in res.items() if v}
            c["zero_hit"] = all(len(v) == 0 for v in res.values())
            if not c["zero_hit"]:
                c["excluded"] = "검색어가 설명서에 있음"
        rows.append(c)

    conflicts = {f"{d}:{p}": sorted(s) for (d, p), s in page_steps.items() if len(s) > 1}
    if conflicts:
        errors.append(f"쪽이 두 Step에 배정됨: {conflicts}")

    with open(OUT / "pool.jsonl", "w", encoding="utf-8") as f:
        for c in rows:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    write_md(rows, used, page_steps, errors, warnings)
    print("candidates:", len(rows), "errors:", len(errors), "warnings:", len(warnings))
    for e in errors:
        print("ERROR", e)
    for w in warnings:
        print("WARN", w)


def write_md(rows, used, page_steps, errors, warnings) -> None:
    active = [r for r in rows if not r.get("excluded")]
    prim = [r for r in active if r["priority"] == 1]
    L = []
    w = L.append
    w("# 예상 질문 근거 쪽 후보 (Step 1)\n")
    w("2026-11-25 · `eval/expected/pool_scan.py`(쪽별 신호) → `build_pool.py`(후보·검증·배정) · 결과 `pool.jsonl`\n")
    w(f"- 후보 {len(rows)}개(거절 검색어가 설명서에 있어 제외 {len(rows) - len(active)}개), 이 중 우선 후보(priority 1) {len(prim)}개 = 1절 목표 문항 수와 같은 구성. 나머지는 예비.")
    w(f"- 검증: anchor·쪽 오류 {len(errors)}건, 경고 {len(warnings)}건, 두 Step에 걸친 쪽 {sum(1 for s in page_steps.values() if len(s) > 1)}개.")
    w("- 각 후보의 `note`는 물을 수 있는 사실 요지, `avoid`는 공개·비공개 질문이 이미 물은 사실(같은 쪽을 쓸 때 피할 것), `used_overlap`은 같은 쪽을 쓴 기존 질문 id입니다. 질문 문장은 Step 2·3·4에서 작업자가 직접 씁니다.\n")

    # 1. 구조별 후보 수
    w("## 1. 구조별 후보 수\n")
    w("| 구조 | 세부 | 목표 | 후보(유효) | 우선 | 예비 | 1.5배 충족 |")
    w("| --- | --- | ---: | ---: | ---: | ---: | --- |")
    for st, subs in TARGET.items():
        tot_t = sum(subs.values())
        tot_c = sum(1 for r in active if r["structure"] == st)
        for sub, t in subs.items():
            cs = [r for r in active if r["structure"] == st and (sub == "" or r["sub"] == sub)]
            if sub == "" and st in ("conditional",):
                pass
            w(f"| {st} | {sub or '-'} | {t} | {len(cs)} | {sum(1 for r in cs if r['priority'] == 1)} | {sum(1 for r in cs if r['priority'] == 2)} | |")
        w(f"| **{st} 합계** | | **{tot_t}** | **{tot_c}** | | | {'예' if tot_c >= 1.5 * tot_t else '아니요'} ({tot_c / tot_t:.2f}배) |")
    w("")
    w("조건부의 세부 유형(우선 후보): " + ", ".join(f"{k} {v}" for k, v in Counter(r['sub'] for r in prim if r['structure'] == 'conditional').items()) + "\n")

    # 2. Step별 배정
    w("## 2. Step별 배정\n")
    w("| Step | 구조 | 목표 문항 | 후보 | 우선 | 배정 쪽 수 |")
    w("| --- | --- | ---: | ---: | ---: | ---: |")
    for step in (2, 3, 4):
        sts = [s for s, v in STEP_OF.items() if v == step]
        pages = {k for k, s in page_steps.items() if step in s}
        w(f"| {step} | {', '.join(sts)} | {sum(sum(TARGET[s].values()) for s in sts)} | "
          f"{sum(1 for r in active if r['step'] == step)} | {sum(1 for r in prim if r['step'] == step)} | {len(pages)} |")
    w("\n같은 쪽이 두 Step에 가지 않도록 문서 쪽 단위로 나눴습니다(아래 `pool.jsonl`의 `step`). 주요 공유 쪽 배분:")
    w("- 잉크젯 사양: p.460·461 → Step 2(두 모델·복합), p.456~459 → Step 3(쪽 넘는 표·각주), p.462~464 → Step 4(단일·다른 곳 안내 거절)")
    w("- 레이저 사양: p.623·624·626·627·628 → Step 2, p.622·625·630·631 → Step 3(국가 행·평량 각주·확정 불가), p.629·632 → Step 4")
    w("- QSG: 레이저 p.2·잉크젯 p.5·p.7 → Step 2, 레이저 p.1·잉크젯 p.1·p.2 → Step 3, 잉크젯 p.3·p.4·p.6 → Step 4\n")
    for step in (2, 3, 4):
        pages = sorted((k for k, s in page_steps.items() if step in s), key=lambda k: (k[0], k[1]))
        by = defaultdict(list)
        for d, p in pages:
            by[d].append(p)
        w(f"- Step {step} 쪽: " + "; ".join(f"`{d}` " + ", ".join(map(str, ps)) for d, ps in by.items()))
    w("")

    # 3. 분포 예상 (우선 후보 기준)
    w("## 3. 분포 예상 (우선 후보 100개 기준)\n")
    mc = Counter(m for r in prim for m in r["models"])
    w("### 모델 등장 횟수 (목표 8~14회)\n")
    w("| 모델 | 횟수 | Step 2 | Step 3 | Step 4 | 목표 안 |")
    w("| --- | ---: | ---: | ---: | ---: | --- |")
    for m in MODELS:
        per = [sum(1 for r in prim if r["step"] == s and m in r["models"]) for s in (2, 3, 4)]
        w(f"| {m} | {mc[m]} | {per[0]} | {per[1]} | {per[2]} | {'예' if 8 <= mc[m] <= 14 else '아니요'} |")
    w("")
    w("### 문서 (목표: 설명서 75 — 잉크젯·레이저 반씩, QSG 25 — 반씩)\n")
    dc = Counter((r["document_id"] or "(거절: 문서 없음)") for r in prim)
    w("| 문서 | 우선 후보 | Step 2 | Step 3 | Step 4 |")
    w("| --- | ---: | ---: | ---: | ---: |")
    for d in sorted(dc):
        per = [sum(1 for r in prim if r["step"] == s and (r["document_id"] or "(거절: 문서 없음)") == d) for s in (2, 3, 4)]
        w(f"| {d} | {dc[d]} | {per[0]} | {per[1]} | {per[2]} |")
    w("")
    w("거절 10문항은 근거 문서가 없으므로, 질문의 모델 계열(잉크젯/레이저)로 설명서 몫에 넣어 계산하면 아래와 같습니다.\n")
    fam = Counter()
    for r in prim:
        d = r["document_id"]
        if not d or r["structure"] == "unanswerable":
            fam["설명서-잉크젯" if r["models"][0].startswith(("DCP-T", "MFC-T")) else "설명서-레이저"] += 1
        elif d.startswith("QSG"):
            fam["QSG-잉크젯" if "INKJET" in d else "QSG-레이저"] += 1
        else:
            fam["설명서-잉크젯" if "INKJET" in d else "설명서-레이저"] += 1
    w("| 구분 | 수 | 목표 |")
    w("| --- | ---: | ---: |")
    for k, t in [("설명서-잉크젯", "37~38"), ("설명서-레이저", "37~38"), ("QSG-잉크젯", "12~13"), ("QSG-레이저", "12~13")]:
        w(f"| {k} | {fam[k]} | {t} |")
    w("")
    w("### 근거 형태 (목표: 표 행·각주·쪽 넘는 표·여러 쪽 합계 50% 이상)\n")
    ec = Counter(r["evidence_form"] for r in prim)
    ans = [r for r in prim if r["structure"] != "unanswerable"]
    nonbody = sum(1 for r in ans if r["evidence_form"] in ("table_row", "footnote", "page_split", "multi_page"))
    w("| 근거 형태 | 수 |")
    w("| --- | ---: |")
    for k in ("table_row", "footnote", "page_split", "multi_page", "body", "none"):
        w(f"| {k} | {ec.get(k, 0)} |")
    w(f"\n답할 수 있는 우선 후보 {len(ans)}개 중 본문 외 형태 {nonbody}개({nonbody / len(ans):.0%}), 100문항 전체 기준 {nonbody}%.\n")
    w("### 정보 유형 (한 유형 25% 이하)\n")
    ic = Counter(r["info_type"] for r in prim if r["info_type"])
    w("| 정보 유형 | 수 |")
    w("| --- | ---: |")
    for k, v in ic.most_common():
        w(f"| {k} | {v} |")
    w("\n두 모델 비교 우선 18개의 조합: " + ", ".join(
        f"{k} {v}" for k, v in Counter(
            ("잉크젯끼리" if all(m.startswith(("DCP-T", "MFC-T")) for m in r["models"]) else
             "레이저끼리" if not any(m.startswith(("DCP-T", "MFC-T")) for m in r["models"]) else "섞음")
            for r in prim if r["structure"] == "two_models").items()) + "\n")

    # 4. 거절 검색어
    w("## 4. 거절 후보 검색어와 설명서 전체 검색 결과\n")
    w("설명서 2개 + QSG 2개 전체 텍스트(pymupdf, 공백 정규화)에서 대소문자 무시로 검색. 영문 4자 이하 약어는 단어 경계로 확인.\n")
    w("| id | 유형 | 모델 | 묻는 것 | 검색어(건수) | 결과 |")
    w("| --- | --- | --- | --- | --- | --- |")
    for r in rows:
        if r["structure"] != "unanswerable":
            continue
        if r["search_terms"]:
            terms = ", ".join(f"{t}({n})" for t, n in r["search_hits"].items())
            res = "0건 — 유지" if r.get("zero_hit") else "있음 — 제외 " + str(r.get("search_hit_pages"))
        else:
            terms = "(안내 쪽 확인)"
            res = "안내 쪽: " + ", ".join(f"{p['document_id']} p.{p['pdf_page']}" for p in r["pages"])
        w(f"| {r['pool_id']} | {r['sub']} | {r['models'][0]} | {r['note']} | {terms} | {res} |")
    w("\n이미 쓴 거절 주제(겹침 피함): 한국 판매 가격(MFC-L2885DW, Q10), A/S 운영 시간(DEV-09), 누적 판매량(DEV-10), Linux CUPS(T830, DHS-28), 스마트 스피커(L2885, DHS-29), Chromebook(HL-L2464DW, DHS-30), 에너지소비효율 등급(T930, DHS-31).")
    w("참고: 레이저 설명서 p.629 컴퓨터 요구 사항에 `Chrome OS`(인쇄·스캔)가 있어 레이저 Chromebook 질문은 거절 대상이 아닐 수 있습니다.\n")

    # 5. 겹쳐서 뺀 쪽
    w("## 5. 공개·비공개 질문과 겹쳐서 뺀 쪽\n")
    w("수집 대상: `dev-questions.jsonl`, `practice-questions.jsonl`(gold 없음 → 질문 사실을 PDF에서 검색해 쪽 지정), `brother10-public-v2-answer-key-review.jsonl`, `2026-11-23-day1-baseline.jsonl`(gold 비어 있음 → `2026-11-24-answer-key-review-4systems.jsonl`의 gold 사용), `dhs-portal-answer-check-2026-11-24.md`(DHS 칸 근거 쪽과 판정에 적힌 정답 쪽). 결과 `used_pages.json`.\n")
    used_pages = defaultdict(set)
    for u in used:
        used_pages[(u["document_id"], u["pdf_page"])].add(u["id"])
    in_pool = defaultdict(list)
    for r in active:
        for p in r["pages"]:
            in_pool[(p["document_id"], p["pdf_page"])].append(r["pool_id"])
    excluded = sorted((k for k in used_pages if k not in in_pool), key=lambda k: (k[0], k[1]))
    reused = sorted((k for k in used_pages if k in in_pool), key=lambda k: (k[0], k[1]))
    w(f"### 5-1. 후보에서 뺀 쪽 ({len(excluded)}쪽)\n")
    w("| 문서 | 쪽 | 기존 질문 id |")
    w("| --- | ---: | --- |")
    for d, p in excluded:
        w(f"| {d} | {p} | {', '.join(sorted(used_pages[(d, p)]))} |")
    w(f"\n### 5-2. 같은 쪽이지만 다른 모델·다른 항목으로만 쓰는 쪽 ({len(reused)}쪽)\n")
    w("사양 표·QSG처럼 한 쪽에 여러 사실이 있는 쪽은 뺄 수 없어 남겼습니다. 후보의 `avoid`에 피할 사실을 적었습니다.\n")
    w("| 문서 | 쪽 | 기존 질문 id | 이 쪽을 쓰는 후보 |")
    w("| --- | ---: | --- | --- |")
    for d, p in reused:
        w(f"| {d} | {p} | {', '.join(sorted(used_pages[(d, p)]))} | {', '.join(in_pool[(d, p)])} |")
    w("")

    # 6. 한계와 메모
    w("## 6. 한계와 Step 2·3·4 작업자 메모\n")
    qi = sum(1 for r in prim if r["document_id"] == DOC["QI"])
    ql = sum(1 for r in prim if r["document_id"] == DOC["QL"])
    w(f"- **QSG 몫 미달**: 우선 후보의 QSG는 잉크젯 {qi} + 레이저 {ql} = {qi + ql}개로 목표 25(반씩)에 {25 - qi - ql}개 모자랍니다. "
      "QSG 레이저는 2쪽뿐이고 대부분의 항목을 NEW-QSG-06~10·DHS-20이 이미 물어, 남은 항목(다른 모델의 LCD 무선·언어 경로, 기본 암호 위치, 실패 시 재시작, USB 케이블, 용지 채움 한계)만 썼습니다. "
      "또 쪽 단위 Step 배타 규칙 때문에 QSG 9쪽이 세 Step에 3쪽씩 나뉘어 Step 4에는 QSG 레이저 쪽이 없습니다. "
      "Step 5에서 문서 분포를 '설명서 79 · QSG 21'로 기록하거나, QSG 잉크젯 예비 후보(P-SG07 등)를 우선으로 올려 맞추는 것을 권합니다.")
    w("- 확정 불가 후보는 레이저 p.630(인박스·표준 토너 국가 행)에 몰려 있습니다. 설명서에서 '국가 제외 행 + 다른 모델만 있는 국가 행' 구조는 이 표가 사실상 유일합니다.")
    w("- 두 모델 비교 '한 모델만 해당' 후보는 설명서가 미지원을 직접 말하지 않는 경우가 많습니다(관련 모델·괄호 목록에서 빠짐). 정답은 '목록에 없음'으로 씁니다.")
    w("- `models`는 질문에 넣을 모델입니다. 공통 절차 쪽(모델명이 텍스트에 없는 쪽)은 경고로 표시했으며, 이런 쪽은 질문 모델이 그 절차의 적용 대상인지 분기·관련 모델 줄로 다시 확인하세요.")
    w("- anchor는 후보 확인용 문자열이며 Step 2·3·4에서 항목별 anchor를 다시 정합니다.\n")
    if errors or warnings:
        w("### 검증 메시지\n")
        for e in errors:
            w(f"- 오류: {e}")
        for x in warnings:
            w(f"- 경고: {x}")
    (OUT / "pool.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
