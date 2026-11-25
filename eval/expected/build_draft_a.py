"""Step 2: draft_a.jsonl 작성(복합 14 + 두 모델 비교 10 + 유사 모델 8) 및 anchor 검증.

실행: .venv/Scripts/python.exe eval/expected/build_draft_a.py
"""
import collections
import json
import re
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "draft_a.jsonl"
MI, ML, QI, QL = "MAN-INKJET-CVT830", "MAN-LASER-CVL2508", "QSG-INKJET-CVT830", "QSG-LASER-CVL2480"


def g(*refs):
    return [{"document_id": d, "pdf_page": p} for d, p in refs]


def it(ask, refs, hint, anchor):
    return {"ask": ask, "gold": g(*refs), "hint": hint, "anchor": anchor}


Q = []


def add(question, structure, models, items, form, answer_hint, distractors=None):
    gold, seen = [], set()
    for i in items:
        for r in i["gold"]:
            k = (r["document_id"], r["pdf_page"])
            if k not in seen:
                seen.add(k)
                gold.append(r)
    row = {"id": f"EXP-A{len(Q) + 1:02d}", "question": question, "structure": structure, "models": models}
    if distractors is not None:
        row["distractor_models"] = distractors
    row.update({"answerable": True, "gold": gold, "items": items, "evidence_form": form, "answer_hint": answer_hint})
    Q.append(row)


# ---------------- 복합 compound (diff 9, three 2, same 3) ----------------
add("MFC-T930DW로 같은 팩스를 여러 군데 한꺼번에 보내려면 팩스 메뉴에서 뭘 고르나요? 그리고 최대 몇 곳까지 보낼 수 있죠?",
    "compound", ["MFC-T930DW"], [
        it("동보 전송 메뉴", [(MI, 166)], "팩스 > [브로드캐스팅] > [번호 추가]", "[브로드캐스팅]"),
        it("최대 수신처 수", [(MI, 460)], "90곳(주소록 40 + 수동 입력 50)", "90(40 주소록/50 수동 전화 걸기)"),
    ], "multi_page", "[브로드캐스팅] 선택, 최대 90곳(주소록 40+수동 50)")

add("DCP-T830DW 와이파이 연결이 안 돼서 무선 상태 보고서를 뽑아 보려는데 어떻게 하나요? 보고서에 TS-02가 찍혀 있으면 뭘 해 봐야 하죠?",
    "compound", ["DCP-T830DW"], [
        it("WLAN 보고서 인쇄 경로", [(MI, 259)], "메뉴 > [Print Reports] > [WLAN Report] > 시작", "[WLAN Report (WLAN 보고서)]"),
        it("TS-02 조치", [(MI, 260)], "공유기 전원 확인, 가까이 두기, MAC 필터 허용, SSID·보안 재확인, 공유기 재시작", "TS-02"),
    ], "multi_page", "보고서 메뉴로 WLAN 보고서 인쇄, TS-02는 공유기 감지 실패 → 가까이·MAC 필터 등")

add("DCP-T530DW 처음 설치할 때 품질 확인 시트를 보고 LCD에서 고르는 선택지가 뭐였죠? 나중에 이 점검을 다시 하려면 어느 메뉴로 들어가나요?",
    "compound", ["DCP-T530DW"], [
        it("초기 설치 시 선택지", [(QI, 5)], "없음/조금/약 절반/많음 중 시트와 가장 비슷한 것", "About Half (약 절반)"),
        it("나중에 품질 점검 메뉴", [(MI, 397)], "메뉴 > [Maintenance] > [ImproveQuality] > [Check Quality]", "[Check Quality (품질 확인)]"),
    ], "multi_page", "QSG 4단계 선택지, 설명서 유지 관리 > 품질 향상 > 품질 확인")

add("MFC-L2805DW를 팩스/전화 모드로 쓰는데, 전화 왔을 때 울리는 빠른 이중 벨 시간은 어디서 바꾸나요? 다른 방 내선 전화기로 그 벨을 받으려면 뭘 누르죠?",
    "compound", ["MFC-L2805DW"], [
        it("F/T 벨 시간 설정 경로", [(ML, 175)], "팩스 > 메뉴 > [팩스] > [수신 설정] > [F/T 벨 시간]", "[F/T 벨 시간]"),
        it("내선 전화로 응답", [(ML, 212)], "벨 사이에 #51, 팩스면 *51로 제품에 넘김", "#51을 누릅니다"),
    ], "multi_page", "수신 설정의 F/T 벨 시간, 내선은 #51(팩스면 *51)")

add("MFC-L2885DW 무선 설정이 계속 실패하면 설치 안내서에선 뭘 하라고 하나요? 원인을 보려고 무선 보고서를 뽑으려면 화면에서 어디를 누르죠?",
    "compound", ["MFC-L2885DW"], [
        it("무선 설정 실패 시 조치(QSG)", [(QL, 2)], "제품과 공유기를 재시작하고 수동 무선 설정 반복", "Brother 제품과 무선 액세스 포인트 또는 라우터를 재시작하고"),
        it("WLAN 보고서 경로(터치)", [(ML, 299)], "[설정] > [모든 설정] > [보고서 인쇄] > [WLAN 보고서] > [예]", "[모든 설정] > [보고서 인쇄] > [WLAN 보고서]"),
    ], "multi_page", "제품·공유기 재시작 후 반복, 보고서는 모든 설정 > 보고서 인쇄")

add("DCP-T830DW 설치할 때 나오는 인쇄 정렬 조정은 꼭 해야 하나요? 나중에 옮기고 나서 글자가 번지면 정렬은 어느 메뉴에서 다시 하나요?",
    "compound", ["DCP-T830DW"], [
        it("초기 정렬 조정 여부", [(QI, 5)], "권장 단계, 조정 시트 인쇄 후 LCD 지침 따름", "정렬 확인 메시지가 표시되면"),
        it("나중에 정렬 메뉴", [(MI, 401)], "메뉴 > [Maintenance] > [ImproveQuality] > [Alignment]", "[Alignment (맞춤)]"),
    ], "multi_page", "QSG k단계는 권장, 이후 유지 관리 > 품질 향상 > 맞춤")

add("DCP-L2640DW로 신분증 복사할 때 글씨가 흐리게 나오면 어떤 옵션을 바꾸면 되나요? 그리고 카드는 유리 모서리에서 얼마나 띄워서 놓아야 하죠?",
    "compound", ["DCP-L2640DW"], [
        it("진하게 하는 복사 옵션", [(ML, 145)], "[농도]를 높임", "[농도]"),
        it("카드 위치 여백", [(ML, 143)], "왼쪽 위 모서리, 위·왼쪽 4.0mm 이상", "4.0 mm 이상"),
    ], "multi_page", "농도 올리기, 카드는 위·왼쪽 4.0mm 이상 띄움")

add("MFC-L2885DW는 양면 복사가 자동으로 되나요? 된다면 원본은 어디에 넣고 용지는 어떤 크기로 해야 하나요?",
    "compound", ["MFC-L2885DW"], [
        it("자동 양면 복사 지원", [(ML, 626)], "가능(ADF에서)", "자동 양면 복사 (MFC-L2885DW"),
        it("원본 위치와 용지 크기", [(ML, 135)], "원본은 ADF에, 용지는 A4 선택", "A4 크기의 용지를 선택합니다"),
    ], "multi_page", "자동 양면 복사 가능(ADF), 원본 ADF·용지 A4")

add("MFC-L2885DW를 밖에서 전화로 불러 저장된 팩스를 전부 받아 보려면 어떤 번호를 눌러야 하나요? 원격 접속 코드는 몇 자리로 정하고, 쓰면 안 되는 번호도 있나요?",
    "compound", ["MFC-L2885DW"], [
        it("저장 팩스 모두 받는 원격 명령", [(ML, 206)], "96 다음 2, 받을 팩스 번호 입력", "96 팩스 검색 2 모든 팩스 검색"),
        it("원격 액세스 코드 규칙", [(ML, 204)], "3자리+*(고정), *51·#51과 같으면 안 됨", "3자리 코드를 입력한 다음"),
    ], "multi_page", "명령 96→2, 코드는 3자리+*, *51/#51 사용 금지")

add("MFC-L2805DW에서 여러 번호를 한 묶음으로 팩스 보내려고 그룹을 만들려면 어디서 하나요? 그룹은 몇 개까지 만들 수 있고, 필요 없어진 그룹은 어떻게 지우죠?",
    "compound", ["MFC-L2805DW"], [
        it("그룹 만들기 경로", [(ML, 223)], "팩스 > a 세 번 > [그룹 설정], 단축 다이얼/바로 가기에 저장", "[그룹 설정]"),
        it("최대 그룹 수", [(ML, 626)], "최대 20개", "그룹 최대 20"),
        it("그룹 삭제", [(ML, 227)], "[그룹 설정]에서 그룹 위치 선택 후 b, a로 확인", "그룹을 삭제하려면 b을 누릅니다"),
    ], "multi_page", "그룹 설정 메뉴, 최대 20그룹, 삭제는 b 후 a 확인")

add("HL-L2464DW 드럼이 얼마나 남았는지 확인하는 방법, 드럼을 새것으로 갈 때 토너는 어떻게 옮기는지, 다 갈고 나서 해야 할 일까지 알려 주세요.",
    "compound", ["HL-L2464DW"], [
        it("드럼 수명 확인", [(ML, 528)], "메뉴 > [기기 정보] > [부품 수명] > [드럼]", "[부품 수명]"),
        it("토너를 새 드럼에 옮기기", [(ML, 513)], "녹색 잠금 레버 눌러 빼고 새 드럼에 고정될 때까지 밀기", "녹색 잠금 레버"),
        it("교체 후 카운터 재설정", [(ML, 515)], "커버 닫고 OK+a 동시에 → [드럼] → a, 교체 안 했으면 재설정 금지", "OK 및 a을 동시에 누릅니다"),
    ], "multi_page", "부품 수명 확인 → 녹색 레버로 토너 이동 → OK+a로 드럼 카운터 재설정")

add("MFC-T930DW에 USB 메모리를 꽂아 사진을 바로 뽑으려는데, 어떤 확장자 파일만 알아보나요? 파일이 많으면 몇 개까지 읽나요?",
    "compound", ["MFC-T930DW"], [
        it("인식 확장자", [(MI, 99)], ".JPG만(.JPEG·.TIF·.GIF 불가)", ".JPG여야 합니다"),
        it("최대 파일 수", [(MI, 99)], "최대 999개, 폴더도 개수에 포함", "최대 999개"),
    ], "footnote", "확장자 .JPG만, 최대 999개(각주: 폴더도 셈)")

add("MFC-T930DW에 외부 자동응답기를 연결하면 응답기는 벨이 몇 번 울리기 전에 받아야 하나요? 그 이유가 되는 상대 팩스 신호는 몇 초 동안 오나요?",
    "compound", ["MFC-T930DW"], [
        it("응답 벨 횟수", [(MI, 201)], "4회 이내, 2회 설정 권장", "4회 벨소리 내에 응답해야"),
        it("CNG 톤 지속 시간", [(MI, 201)], "8-10초 동안만 보냄", "8-10초"),
    ], "body", "4회 안(2회 권장), CNG 톤 8~10초")

add("DCP-L2640DW에서 '토너 교체' 표시가 떠도 계속 인쇄되게 하려면 어디서 바꾸나요? 이렇게 바꿔 둔 설정은 새 토너를 넣은 뒤에도 그대로 유지되나요?",
    "compound", ["DCP-L2640DW"], [
        it("계속 모드 설정 경로", [(ML, 553)], "메뉴 > [일반 설정] > [토너 교체] > [계속]", "[토너 교체]"),
        it("새 토너 후 설정 유지 여부", [(ML, 553)], "유지 안 됨, 출고 기본값 Stop으로 돌아감", "토너 카트리지를 새로 교체한 후에 계속 모드가"),
    ], "body", "일반 설정 > 토너 교체 > 계속, 새 토너 후 Stop으로 복귀")

# ---------------- 두 모델 비교 two_models (diff 7, only 3) ----------------
add("DCP-T730DW와 DCP-T830DW는 USB 케이블 꽂는 곳이 어디에 있나요?",
    "two_models", ["DCP-T730DW", "DCP-T830DW"], [
        it("DCP-T730DW", [(MI, 26)], "제품 바깥쪽", "USB 포트는 그림과 같이 제품 외부에 있습니다"),
        it("DCP-T830DW", [(MI, 26)], "스캐너 커버를 열고 안쪽(이더넷 포트도 안쪽)", "USB 및 이더넷 포트는 제품 내부에 있습니다"),
    ], "body", "T730 외부, T830 스캐너 커버 안쪽")

add("MFC-L2805DW랑 MFC-L2885DW 중에 어느 쪽이 더 무겁나요? 비품 포함 무게로 알려 주세요.",
    "two_models", ["MFC-L2805DW", "MFC-L2885DW"], [
        it("MFC-L2805DW", [(ML, 623)], "11.6kg", "(MFC-L2800DW/MFC-L2805DW/MFC-L2820DW) 11.6 kg"),
        it("MFC-L2885DW", [(ML, 623)], "11.8kg", "(MFC-L2885DW/MFC-L2880DW/MFC-L2920DW) 11.8 kg"),
    ], "table_row", "L2805 11.6kg, L2885 11.8kg(중량 행)")

add("DCP-L2605DW와 MFC-L2885DW는 인쇄할 때 소음이 각각 몇 dB 정도인가요?",
    "two_models", ["DCP-L2605DW", "MFC-L2885DW"], [
        it("DCP-L2605DW", [(ML, 624)], "LpAm 48 dB(A)", "(HL-L2464DW/DCP-L2605DW) LpAm = 48 dB (A)"),
        it("MFC-L2885DW", [(ML, 624)], "LpAm 49 dB(A)", "LpAm = 49 dB (A)"),
    ], "table_row", "음압 인쇄 행: L2605 48, L2885 49 dB(A)")

add("HL-L2464DW와 MFC-L2805DW로 A4 양면 인쇄를 하면 1분에 각각 얼마나 뽑히나요?",
    "two_models", ["HL-L2464DW", "MFC-L2805DW"], [
        it("HL-L2464DW", [(ML, 627)], "최대 15면/분(7.5매/분)", "최대 15면/분"),
        it("MFC-L2805DW", [(ML, 627)], "최대 16페이지/분(8매/분)", "최대 16페이지/분"),
    ], "table_row", "양면 인쇄 행: L2464 15면, L2805 16페이지(A4)")

add("MFC-L2805DW와 MFC-L2885DW를 수동 수신 모드로 두고 팩스를 받을 때, 수화기를 드는 대신 제품에서 누르는 버튼이 각각 뭔가요?",
    "two_models", ["MFC-L2805DW", "MFC-L2885DW"], [
        it("MFC-L2805DW", [(ML, 172)], "온훅", "MFC-L2800DW/MFC-L2805DW 온훅"),
        it("MFC-L2885DW", [(ML, 172)], "[후크]", "[후크]"),
    ], "table_row", "수동 모드 표: L2805 온훅, L2885 [후크]")

add("DCP-T530DW와 HL-L2464DW로 A4 일반 용지에 인쇄하면 가장자리에서 몇 mm 정도는 안 찍히나요?",
    "two_models", ["DCP-T530DW", "HL-L2464DW"], [
        it("DCP-T530DW", [(MI, 51)], "낱장 상하좌우 3mm(여백 없이 인쇄 켜면 예외)", "낱장 3mm 3mm 3mm 3mm"),
        it("HL-L2464DW", [(ML, 55)], "인쇄 A4 상하·좌우 4.2mm", "A4 4.2 mm 4.2 mm"),
    ], "multi_page", "잉크젯 낱장 3mm, 레이저 인쇄 A4 4.2mm")

add("설치 안내서대로 와이파이를 직접 잡으려면 MFC-L2885DW와 DCP-L2640DW에서 각각 어떤 메뉴를 누르나요?",
    "two_models", ["MFC-L2885DW", "DCP-L2640DW"], [
        it("MFC-L2885DW", [(QL, 2)], "터치스크린: [Wi-Fi 네트워크 찾기]", "[Wi-Fi 네트워크 찾기]"),
        it("DCP-L2640DW", [(QL, 2)], "LCD: 메뉴 > [네트워크] > [WLAN(Wi-Fi)] > [네트워크 찾기]", "[WLAN(Wi-Fi)] > [네트워크 찾기]"),
    ], "body", "QSG 8단계: 터치 모델 vs LCD 모델 경로")

add("DCP-T730DW와 DCP-T530DW에서 자동 급지(ADF)로 스캔하면 해상도가 최대 얼마까지 되나요?",
    "two_models", ["DCP-T730DW", "DCP-T530DW"], [
        it("DCP-T730DW", [(MI, 461)], "ADF 최대 1200 × 600dpi(광학)", "최대 1200 × 600dpi(광학)"),
        it("DCP-T530DW", [(MI, 64)], "목록에 없음(ADF 모델이 아님)", "관련 모델: DCP-T730DW"),
    ], "footnote", "각주3 ADF 모델만: T730 1200×600dpi, T530은 목록에 없음")

add("MFC-T930DW와 DCP-T835DW에서 팩스 그룹은 각각 몇 개까지 만들 수 있나요?",
    "two_models", ["MFC-T930DW", "DCP-T835DW"], [
        it("MFC-T930DW", [(MI, 460)], "최대 6개", "그룹 최대 6"),
        it("DCP-T835DW", [(MI, 460)], "목록에 없음(팩스 사양은 MFC 모델만)", "이 기능은 MFC-T930DW/MFC-T935DW에서 사용할 수 있습니다"),
    ], "table_row", "팩스 사양 그룹 행: T930 6, T835 목록에 없음")

add("DCP-T835DW와 DCP-T530DW에서 복사할 때 어느 용지함을 쓸지 고르는 옵션이 있나요?",
    "two_models", ["DCP-T835DW", "DCP-T530DW"], [
        it("DCP-T835DW", [(MI, 157)], "있음: [Select Tray (용지함 선택)]", "[Select Tray (용지함 선택)]"),
        it("DCP-T530DW", [(MI, 157)], "목록에 없음(T830/T835만)", "용지 종류 및 크기를 가진 용지함을 선택합니다"),
    ], "table_row", "복사 설정 표: 용지함 선택은 T830/T835만, T530 목록에 없음")

# ---------------- 유사 모델 near_model (잉크젯 4, 레이저 4) ----------------
add("DCP-T530DW 제어판에 있는 경고 표시등은 언제, 무슨 색으로 깜박이나요?",
    "near_model", ["DCP-T530DW"], [
        it("경고 LED", [(MI, 17)], "LCD에 오류·중요 상태 메시지 표시 시 주황색 깜박임", "주황색으로 깜박입니다"),
    ], "body", "T530/T535/T536… 공통 제어판 목록 2번 경고 LED: 주황 깜박", ["DCP-T535DW", "DCP-T536DW"])

add("DCP-T730DW로 A4에 복사하면 해상도가 최대 얼마인가요?",
    "near_model", ["DCP-T730DW"], [
        it("복사 해상도", [(MI, 460)], "최대 1200 × 2400dpi", "최대 1200 × 2400dpi 인쇄"),
    ], "table_row", "복사 사양 해상도: T730/T735… 행 1200×2400, T536 행 1200×1800 아님", ["DCP-T735DW", "DCP-T536DW"])

add("DCP-T830DW 품질 점검 시트에 줄이 빠져 있어서 헤드 청소를 몇 번 했는데도 그대로예요. 다음엔 뭘 하라고 되어 있나요?",
    "near_model", ["DCP-T830DW"], [
        it("반복 청소 실패 시", [(MI, 398)], "특수 청소 방법을 시도", "특수 청소 방법"),
    ], "body", "T730/T735/T830/T835 패턴 목록 쪽 7~8단계: 개선 없으면 특수 청소", ["DCP-T835DW", "DCP-T735DW"])

add("MFC-T930DW 액정 화면은 크기가 얼마나 되나요?",
    "near_model", ["MFC-T930DW"], [
        it("LCD 크기", [(MI, 15)], "4.5cm(1.8인치)", "4.5cm(1.8인치)"),
    ], "body", "MFC-T930DW/MFC-T935DW 제어판 1번 LCD: 4.5cm(1.8인치)", ["MFC-T935DW"])

add("MFC-L2805DW로 A4 한쪽 면만 인쇄하면 1분에 몇 장까지 나오나요?",
    "near_model", ["MFC-L2805DW"], [
        it("단면 인쇄 속도", [(ML, 627)], "분당 최대 34페이지(A4)", "분당 최대 34페이지(A4 크기)"),
    ], "table_row", "단면 인쇄 L2640/L2805/L2885… 행 34ppm, MFC-L2800DW 행 32 아님", ["MFC-L2800DW"])

add("HL-L2464DW가 최대 절전 상태일 때 전기는 얼마나 쓰나요?",
    "near_model", ["HL-L2464DW"], [
        it("최대 절전 소비 전력", [(ML, 623)], "약 0.6W", "약 0.6 W"),
    ], "table_row", "최대 절전 L2464/L2605/L2640/L2800/L2805 행 0.6W, HL-L2480DW 행 0.7W 아님", ["HL-L2480DW"])

add("DCP-L2605DW가 인쇄할 때 음향 파워 수치는 얼마로 나와 있나요?",
    "near_model", ["DCP-L2605DW"], [
        it("음향 파워(인쇄)", [(ML, 624)], "LWAc = 6.50 B(A)", "LWAc = 6.50 B (A)"),
    ], "table_row", "음향 파워 인쇄 (HL-L2464DW/DCP-L2605DW) 행 6.50, DCP-L2680DW 행 6.63 아님", ["DCP-L2680DW"])

add("MFC-L2885DW로 양면 원고를 팩스로 보낼 때 팩스 옵션에서 양면 설정을 할 수 있나요?",
    "near_model", ["MFC-L2885DW"], [
        it("양면 팩스 옵션", [(ML, 168), (ML, 627)], "가능: [옵션] > [양면 팩스](자동 양면 스캔 모델)", "[양면 팩스]"),
    ], "table_row", "팩스 옵션 표 [양면 팩스]는 자동 양면 스캔 모델만, 같은 목록 MFC-L2820DW는 해당 없음", ["MFC-L2820DW", "MFC-L2880DW"])


# ---------------- 검증 ----------------
def norm(s):
    return re.sub(r"\s+", " ", s).strip()


cache = {}


def page_text(doc, p):
    if (doc, p) not in cache:
        cache[(doc, p)] = norm(fitz.open(ROOT / "data" / f"{doc}.pdf")[p - 1].get_text())
    return cache[(doc, p)]


bad = 0
for q in Q:
    for i in q["items"]:
        if not any(norm(i["anchor"]) in page_text(r["document_id"], r["pdf_page"]) for r in i["gold"]):
            print("ANCHOR MISS", q["id"], i["anchor"], i["gold"])
            bad += 1
        if len(i["hint"]) > 80:
            print("HINT>80", q["id"])
    if len(q["answer_hint"]) > 80:
        print("ANSWER_HINT>80", q["id"])

with OUT.open("w", encoding="utf-8") as f:
    for q in Q:
        f.write(json.dumps(q, ensure_ascii=False) + "\n")

print("written", len(Q), "anchor misses", bad)
print(collections.Counter(q["structure"] for q in Q))
print(collections.Counter(m for q in Q for m in q["models"]))
print(collections.Counter(q["gold"][0]["document_id"] for q in Q))
