"""Step 3 작성 B: 기존 draft_b.jsonl을 Step 3 규칙에 맞게 다시 씁니다.

- pool 밖·행×열 교차가 아니던 표 교차 6문항(B01~B04, B06, B10)을 step=3 후보로 교체
- answer_hint를 구조별 규칙(행 × 열 / 단위+경계 / 조건 / 없음 + 대체 / 확정할 수 없음 + 이유)으로 통일
- source_pool 채움
"""
import json
from collections import Counter

PATH = "eval/expected/draft_b.jsonl"
INK, LAS = "MAN-INKJET-CVT830", "MAN-LASER-CVL2508"


def g(doc, page):
    return [{"document_id": doc, "pdf_page": page}]


# id -> (question, models, doc, page, hint, anchor, source_pool)
NEW_TC = {
    "EXP-B01": ("DCP-T730DW를 WPA3-SAE 공유기에 수동으로 연결하려는데, 암호화 방식은 무엇을 고르면 되나요?",
                ["DCP-T730DW"], INK, 250, "WPA3-SAE 행 × 암호화 모드 열: AES", "WPA3-SAE AES", "D3-TC01"),
    "EXP-B02": ("DCP-T730DW 화면에 '흑백 인쇄만' 메시지가 떠 있는 동안 복사는 어떻게 할 수 있나요?",
                ["DCP-T730DW"], INK, 297, "[B&W Print Only] 행 × 원인 열: 용지 종류가 일반 용지면 흑백 복사 가능",
                "흑백으로 복사", "D3-TC06"),
    "EXP-B03": ("MFC-T930DW로 웹 서비스에 접속하다 '연결 오류 07'이 뜨면 무엇을 고쳐야 하나요?",
                ["MFC-T930DW"], INK, 311, "[연결 오류 07] 행 × 조치 열: 날짜와 시간을 올바르게 설정",
                "날짜와 시간을 올바르게 설정", "D3-TC10"),
    "EXP-B04": ("HL-L2464DW에 Wi-Fi Direct로 휴대폰을 붙이려는데 '연결된 장치의 최대 수 제한에 도달했습니다'가 떠요. 왜 그런가요?",
                ["HL-L2464DW"], LAS, 487, "해당 메시지 행 × 원인 열: 그룹 소유자일 때 모바일 장치 두 개가 이미 연결됨",
                "모바일 장치 두 개가 이미", "D3-TC08"),
    "EXP-B06": ("DCP-L2605DW가 최대 절전 모드로 들어가 있으면 무엇을 해야 다시 깨어나나요?",
                ["DCP-L2605DW"], LAS, 542, "HL-L2464DW/DCP-L2605DW… 행 × 절전 해제 조건 열: 작업 수신 또는 제어판 버튼 누름",
                "제어판에서 버튼 하나를", "D3-TC12"),
    "EXP-B10": ("MFC-T930DW로 A4 원본을 팩스로 보낼 때 위아래 가장자리는 몇 mm가 읽히지 않나요?",
                ["MFC-T930DW"], INK, 67, "팩스 A4 행 × 상단(1)·하단(3) 열: 3mm", "스캔 불가능 영역", "D3-TC14"),
}

# id -> (answer_hint, source_pool[, new question])
HINTS = {
    "EXP-B05": ("오픈 시스템 행 × 암호화 모드 열: 없음 또는 WEP", None),
    "EXP-B07": ("PC Fax 수신 행 × macOS 열: 지원 안 됨", "D3-TC03"),
    "EXP-B08": ("WPA-Personal 행 × 암호화 모드 열: TKIP+AES 또는 AES", None),
    "EXP-B09": ("EAP-FAST/NONE 행 × 암호화 모드 열: AES, TKIP", "D3-TC02"),
    "EXP-B11": ("[T1 용지 없음] 행 × 원인 열: 용지 부족 또는 잘못 적재", "D3-TC05"),
    "EXP-B12": ("[양면 비활성화] 행 × 조치 열: 양면 용지함을 끝까지 단단히 장착", "D3-TC09"),
    "EXP-B13": ("최대 15자(영숫자)", "D3-NU03"),
    "EXP-B14": ("최대 16자", "D3-NU05"),
    "EXP-B15": ("최대 39개(번호)", "D3-NU06"),
    "EXP-B16": ("최대 200개(번호)", "D3-NU04"),
    "EXP-B17": ("최대 10매(봉투)", "D3-NU01"),
    "EXP-B18": ("최대 500개(팩스)", "D3-NU07"),
    "EXP-B19": ("최대 20자", None),
    "EXP-B20": ("최대 20자", "D3-NU09"),
    "EXP-B21": ("한국 구입 조건: 10자(2바이트) × 2줄 (한국 제외는 16자 × 2줄)", "D3-KD01"),
    "EXP-B22": ("인도 구입 조건: TN2570 (기타 국가는 TN2560)", "D3-KD02"),
    "EXP-B23": ("일반 용지: A4/Letter 이하 80매, 그보다 큰 크기 1매", "D3-KD04"),
    "EXP-B24": ("각주 2: Legal은 DCP-T730DW 이상만 → DCP-T530DW는 불가", "D3-KD05"),
    "EXP-B25": ("전원 Off 약 0.10W; 꺼져 있어도 헤드 유지보수로 주기적으로 켜짐", "D3-KD06"),
    "EXP-B26": ("200 g/m²: 용지함 60-163 밖, 수동 급지 슬롯 60-230 → 수동 급지 슬롯", "D3-KD08"),
    "EXP-B27": ("ADF 없음 + 스캐너 유리에 한 번에 한 장씩", "D3-FP01"),
    "EXP-B28": ("다용도 용지함 없음 + 수동 급지 슬롯에 한 장씩", "D3-FP02"),
    "EXP-B29": ("수동 급지 슬롯 없음 + 다용도 용지함 사용", "D3-FP03",
                "DCP-T835DW 수동 급지 슬롯에 두꺼운 봉투를 한 장 넣으려면 어떻게 하나요?"),
    "EXP-B30": ("ADF 없음 + 스캐너 유리에 한 장씩", "D3-FP04"),
    "EXP-B31": ("확정할 수 없음: 한국 행은 MFC-L2805DW만, 제외 행에도 DCP-L2605DW 없음", "D3-UD01"),
    "EXP-B32": ("확정할 수 없음: 제외 행은 한국을 빼고, 한국 행은 MFC-L2805DW만", "D3-UD02"),
    "EXP-B33": ("확정할 수 없음: HL-L2464DW는 호주·뉴질랜드 행에만 있고 한국 해당 행 없음", "D3-UD03"),
    "EXP-B34": ("확정할 수 없음: 인도 행은 DCP 3종만, 다른 행은 인도 제외", "D3-UD04"),
}

rows = [json.loads(l) for l in open(PATH, encoding="utf-8")]
out = []
for x in rows:
    i = x["id"]
    if i in NEW_TC:
        q, models, doc, page, hint, anchor, sp = NEW_TC[i]
        x = {"id": i, "question": q, "structure": "table_cell", "models": models, "answerable": True,
             "gold": g(doc, page),
             "items": [{"ask": q, "gold": g(doc, page), "hint": hint, "anchor": anchor}],
             "evidence_form": "table_cell", "answer_hint": hint, "source_pool": sp}
    else:
        h = HINTS[i]
        x["answer_hint"] = h[0]
        x["source_pool"] = h[1]
        if len(h) > 2:
            x["question"] = h[2]
            x["items"][0]["ask"] = h[2]
        if len(x["items"]) == 1:
            x["items"][0]["hint"] = h[0]
    assert len(x["answer_hint"]) <= 80, i
    out.append(x)

with open(PATH, "w", encoding="utf-8", newline="\n") as f:
    for x in out:
        f.write(json.dumps(x, ensure_ascii=False) + "\n")
print(len(out), dict(Counter(x["structure"] for x in out)))
