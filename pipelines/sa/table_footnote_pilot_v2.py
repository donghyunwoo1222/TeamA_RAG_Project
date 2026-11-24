"""Opt-in, source-bound table/footnote pilot for six high-value manual pages.

The rules are intentionally narrow.  A missing model/value means unknown and
must never be converted to an unsupported claim.
"""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

import pymupdf
from pypdf import PdfReader

from . import DATA_DIR, MANUALS
from .retrieval import bm25_ranking, bm25_weights, models_in, terms


TARGET_PAGES = {
    "MAN-INKJET-CVT830": [61, 459, 460],
    "MAN-LASER-CVL2508": [625, 626, 627],
}


def compact(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", text).lower()


def row_source(page, table, row_index: int) -> dict:
    cells = [list(map(float, cell)) for cell in table.rows[row_index].cells if cell]
    return {"pdf_page": page.number + 1, "cells": cells,
            "text": " | ".join(" ".join((cell or "").split()) for cell in table.extract()[row_index])}


def require(source: str, *anchors: str) -> None:
    normalized = compact(source)
    for anchor in anchors:
        if compact(anchor) not in normalized:
            raise ValueError(f"verified anchor missing: {anchor}")


@lru_cache(maxsize=1)
def build_records() -> list[dict]:
    for doc, expected in MANUALS.items():
        if hashlib.sha256((DATA_DIR / f"{doc}.pdf").read_bytes()).hexdigest() != expected:
            raise ValueError(f"official manual hash mismatch: {doc}")

    records = []
    ink_models_mp = ["DCP-T830DW", "DCP-T835DW", "MFC-T930DW", "MFC-T935DW"]
    ink_models_manual = ["DCP-T530DW", "DCP-T535DW", "DCP-T536DW", "DCP-T730DW", "DCP-T735DW"]
    laser_mfc = ["MFC-L2800DW", "MFC-L2805DW", "MFC-L2820DW", "MFC-L2885DW",
                 "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"]
    duplex_models = ["MFC-L2885DW", "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"]

    with pymupdf.open(DATA_DIR / "MAN-INKJET-CVT830.pdf") as pdf:
        p61 = pdf[60]
        t61 = p61.find_tables().tables[0]
        p456 = pdf[455]
        t456 = p456.find_tables().tables[0]
        ink_type = row_source(p456, t456, 0)
        require(ink_type["text"], "프린터 유형", "잉크젯")
        records.append({
            "record_id": "INK-PRINT-TYPE", "document_id": "MAN-INKJET-CVT830",
            "pdf_page": 456, "pdf_pages": [456],
            "models": ["DCP-T530DW", "DCP-T535DW", "DCP-T536DW", "DCP-T730DW", "DCP-T735DW",
                       "DCP-T830DW", "DCP-T835DW", "MFC-T930DW", "MFC-T935DW"],
            "scope_status": "manual-wide general specification",
            "subject": "프린터 유형과 방식", "facts": ["프린터 유형: 잉크젯"],
            "conflict": None, "source_rows": [ink_type], "footnotes": [],
        })
        r11 = row_source(p61, t61, 11)
        require(r11["text"], "다용도 용지함", "80(A4/Letter 이하)", "1(A4/Letter 보다 큰 용지)", "64", "120gsm")
        p459 = pdf[458]
        t459 = p459.find_tables().tables[1]
        r459 = row_source(p459, t459, 5)
        require(r459["text"], "최대 80매", "80gsm 일반 용지")
        p460 = pdf[459]
        note460 = "한 번에 Letter/A4 크기 이상인 용지 1매만 다용도 용지함에 넣을 수 있습니다."
        require(p460.get_text(), note460)
        records.append({
            "record_id": "INK-MP-GENERAL-RECYCLED", "document_id": "MAN-INKJET-CVT830",
            "pdf_page": 61, "pdf_pages": [61, 459, 460], "models": ink_models_mp,
            "scope_status": "explicit models on multipurpose-tray row",
            "subject": "다용도 용지함 일반/재생 용지 용량과 무게",
            "facts": ["PDF 61: A4/Letter 이하 80매, 그보다 큰 용지 1매, 64-120gsm",
                      "PDF 459: 80gsm 일반 용지 최대 80매",
                      "PDF 460 각주 3: Letter/A4 크기 이상은 한 번에 1매"],
            "conflict": "A4/Letter 경계가 PDF 61의 이하 80매와 PDF 460의 이상 1매로 충돌하므로 정확한 A4/Letter 질문은 단일 값으로 단정하지 않는다.",
            "source_rows": [r11, r459],
            "footnotes": [{"pdf_page": 460, "number": 3, "text": note460,
                           "rects": [list(r) for r in p460.search_for("한 번에 Letter/A4 크기 이상인 용지 1매만")]}],
        })
        r8 = row_source(p61, t61, 8)
        require(r8["text"], "광택지", "Photo", "1", "최대 300gsm")
        records.append({
            "record_id": "INK-MANUAL-GLOSSY", "document_id": "MAN-INKJET-CVT830",
            "pdf_page": 61, "pdf_pages": [61], "models": ink_models_manual,
            "scope_status": "explicit models on manual-feed-slot section",
            "subject": "수동 급지 슬롯 광택지/Photo",
            "facts": ["최대 1매", "최대 300gsm", "최대 두께 0.30mm"],
            "conflict": None, "source_rows": [r8], "footnotes": [],
        })
        r6 = row_source(p61, t61, 6)
        require(r6["text"], "수동 급지 슬롯", "DCP-T530DW", "일반 용지", "1")
        continued459 = row_source(p459, t459, 6)
        continued460 = row_source(p460, p460.find_tables().tables[0], 0)
        require(continued459["text"], "수동 급지 슬롯", "DCP-T530DW")
        require(continued460["text"], "DCP-T730DW", "DCP-T735DW", "최대 1매")
        records.append({
            "record_id": "INK-MANUAL-FEED-CAPACITY", "document_id": "MAN-INKJET-CVT830",
            "pdf_page": 61, "pdf_pages": [61, 459, 460], "models": ink_models_manual,
            "scope_status": "explicit models; specification row continues from PDF 459 to 460",
            "subject": "수동 급지 슬롯 최대 용지 용량",
            "facts": ["명시 모델의 보조 급지는 다용도 용지함이 아니라 수동 급지 슬롯", "일반 용지 최대 1매"],
            "conflict": None, "source_rows": [r6, continued459, continued460], "footnotes": [],
        })

    with pymupdf.open(DATA_DIR / "MAN-LASER-CVL2508.pdf") as pdf:
        p52, p132, p622, p625, p626, p627 = pdf[51], pdf[131], pdf[621], pdf[624], pdf[625], pdf[626]
        general622 = p622.find_tables().tables[0]
        tables625, tables626, tables627 = p625.find_tables().tables, p626.find_tables().tables, p627.find_tables().tables
        printer_type = row_source(p622, general622, 0)
        print_method = row_source(p622, general622, 1)
        display_type = row_source(p622, general622, 3)
        require(printer_type["text"], "프린터 유형", "레이저")
        require(print_method["text"], "인쇄 방법", "전자사진 레이저 프린터")
        require(display_type["text"], "DCP-L2640DW", "MFC-L2885DW", "LCD", "터치스크린")
        records.append({"record_id": "LASER-PRINT-METHOD", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 622, "pdf_pages": [622], "models": [],
            "scope_status": "manual-wide general specification; no model exclusion stated",
            "subject": "프린터 유형과 인쇄 방법", "facts": ["프린터 유형: 레이저", "인쇄 방법: 전자사진 레이저 프린터"],
            "conflict": None, "source_rows": [printer_type, print_method], "footnotes": []})
        records.append({"record_id": "LASER-DISPLAY-TYPE", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 622, "pdf_pages": [622],
            "models": ["HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2800DW", "MFC-L2805DW",
                       "HL-L2480DW", "DCP-L2680DW", "MFC-L2820DW", "MFC-L2885DW", "MFC-L2880DW",
                       "MFC-L2880DWXL", "MFC-L2920DW"],
            "scope_status": "explicit model groups in display row",
            "subject": "LCD와 터치스크린 모델 구분",
            "facts": ["HL-L2464DW/DCP-L2605DW/DCP-L2640DW/MFC-L2800DW/MFC-L2805DW: 2줄 LCD",
                      "HL-L2480DW/DCP-L2680DW/MFC-L2820DW/MFC-L2885DW: 2.7인치 TFT 컬러 터치스크린 LCD",
                      "MFC-L2880DW/MFC-L2880DWXL/MFC-L2920DW: 3.5인치 TFT 컬러 터치스크린 LCD"],
            "conflict": None, "source_rows": [display_type], "footnotes": []})
        r0, r1 = row_source(p625, tables625[0], 0), row_source(p625, tables625[0], 1)
        require(r0["text"], "용지함", "60", "163 g/m2")
        require(r1["text"], "80 g/m2", "최대 250매")
        records.append({"record_id": "LASER-STANDARD-TRAY", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 625, "pdf_pages": [625], "models": [], "scope_status": "manual-wide common specification",
            "subject": "표준 용지함", "facts": ["용지 무게 60-163g/m²", "80g/m² 일반 용지 최대 250매"],
            "conflict": None, "source_rows": [r0, r1], "footnotes": []})
        manual_rows = [row_source(p625, tables625[0], i) for i in range(2, 6)]
        manual_text = " ".join(x["text"] for x in manual_rows)
        require(manual_text, "76.2~215.9 mm", "127~355.6 mm", "60", "230 g/m2", "한 번에 한 장씩")
        records.append({"record_id": "LASER-MANUAL-SLOT", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 625, "pdf_pages": [625], "models": [], "scope_status": "manual-wide common specification",
            "subject": "수동 급지 슬롯", "facts": ["너비 76.2-215.9mm", "길이 127-355.6mm", "용지 무게 60-230g/m²", "한 번에 한 장"],
            "conflict": None, "source_rows": manual_rows, "footnotes": []})
        address = row_source(p625, tables625[1], 10)
        require(address["text"], "주소록", "200 위치")
        records.append({"record_id": "FAX-ADDRESS", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 625, "pdf_pages": [625], "models": laser_mfc, "scope_status": "explicit models in row",
            "subject": "팩스 주소록", "facts": ["200 위치"], "conflict": None,
            "source_rows": [address], "footnotes": []})
        duplex_fax = row_source(p625, tables625[1], 4)
        require(duplex_fax["text"], "자동 양면 송신", "MFC-L2885DW", "가능", "ADF")
        records.append({"record_id": "DUPLEX-FAX-SEND", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 625, "pdf_pages": [625], "models": duplex_models,
            "scope_status": "explicit models in row", "subject": "자동 양면 팩스 송신",
            "facts": ["가능(ADF에서)"], "conflict": None,
            "source_rows": [duplex_fax], "footnotes": []})
        adf_text = p52.get_text()
        require(adf_text, "MFC-L2885DW", "ADF", "최대 50매", "80 g/m2")
        records.append({"record_id": "LASER-ADF-CAPACITY", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 52, "pdf_pages": [52],
            "models": ["DCP-L2640DW", "MFC-L2800DW", "MFC-L2805DW", "MFC-L2820DW", "MFC-L2885DW",
                       "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"],
            "scope_status": "explicit related-model list on procedure page", "subject": "ADF 문서 최대 용량",
            "facts": ["최대 50매", "표준 80g/m² 용지"], "conflict": None,
            "source_rows": [{"pdf_page": 52, "text": "ADF 최대 50매; 표준 80g/m² 용지",
                             "rects": [list(r) for r in p52.search_for("최대 50매")]}], "footnotes": []})
        shortcut = row_source(p626, tables626[0], 0)
        require(shortcut["text"], "MFC-L2800DW", "MFC-L2805DW", "10 위치")
        p218_text = pdf[217].get_text()
        require(p218_text, "MFC-L2805DW", "10개의 단축키", "바로가기 버튼")
        records.append({"record_id": "FAX-SHORTCUT", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 626, "pdf_pages": [218, 626], "models": ["MFC-L2800DW", "MFC-L2805DW"],
            "scope_status": "explicit models only; absence is unknown, not unsupported",
            "subject": "팩스 바로 가기", "facts": ["10 위치"], "conflict": None,
            "source_rows": [shortcut, {"pdf_page": 218, "text": "관련 모델 MFC-L2800DW/MFC-L2805DW; 10개의 단축키",
                                        "rects": [list(r) for r in pdf[217].search_for("10개의 단축키")]}],
            "footnotes": []})
        group = row_source(p626, tables626[0], 1)
        require(group["text"], "그룹", "최대 20")
        records.append({"record_id": "FAX-GROUP", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 626, "pdf_pages": [626], "models": laser_mfc,
            "scope_status": "fax-section common row; verified within section",
            "subject": "팩스 그룹", "facts": ["최대 20"], "conflict": None,
            "source_rows": [group], "footnotes": []})
        broadcast = row_source(p626, tables626[0], 2)
        require(broadcast["text"], "260 위치", "250 위치")
        records.append({"record_id": "FAX-BROADCAST", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 626, "pdf_pages": [626], "models": laser_mfc,
            "scope_status": "two explicit model groups in row", "subject": "팩스 동보 전송",
            "facts": ["MFC-L2800DW/MFC-L2805DW: 260 위치",
                      "MFC-L2820DW/MFC-L2885DW/MFC-L2880DW/MFC-L2880DWXL/MFC-L2920DW: 250 위치"],
            "conflict": None, "source_rows": [broadcast], "footnotes": []})
        memory = row_source(p626, tables626[0], 4)
        require(memory["text"], "최대 400페이지", "최대 500페이지")
        note626 = "‘페이지’는 ‘ITU-T 테스트 차트 문서 No.1’(일반적인 비즈니스 레터, 표준 해상도, JBIG 코드)을 말합니다."
        require(p626.get_text(), note626)
        records.append({"record_id": "FAX-MEMORY", "document_id": "MAN-LASER-CVL2508",
            "pdf_page": 626, "pdf_pages": [626], "models": laser_mfc,
            "scope_status": "two explicit model groups in row", "subject": "팩스 메모리 전송",
            "facts": ["MFC-L2800DW/MFC-L2805DW/MFC-L2820DW: 최대 400페이지",
                      "MFC-L2885DW/MFC-L2880DW/MFC-L2880DWXL/MFC-L2920DW: 최대 500페이지"],
            "conflict": None, "source_rows": [memory],
            "footnotes": [{"pdf_page": 626, "number": 1, "text": note626,
                           "rects": [list(r) for r in p626.search_for("ITU-T 테스트 차트 문서 No.1")]}]})
        copy = row_source(p626, tables626[1], 1)
        first_copy = row_source(p626, tables626[1], 5)
        scan = row_source(p627, tables627[0], 1)
        first_print = row_source(p627, tables627[1], 5)
        wired_lan = row_source(p627, tables627[2], 1)
        require(copy["text"], "자동 양면 복사", "가능", "ADF")
        require(first_copy["text"], "첫 복사본 출력 시간", "10초 미만")
        require(scan["text"], "자동 양면 스캔", "가능", "ADF")
        require(first_print["text"], "첫장 인쇄 시간", "8", "5초 미만")
        require(wired_lan["text"], "LAN", "10Base-T", "100Base-TX")
        copy_scope_models = [
            "HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2800DW", "MFC-L2805DW",
            "HL-L2480DW", "DCP-L2680DW", "MFC-L2820DW", "MFC-L2885DW", "MFC-L2880DW",
            "MFC-L2880DWXL", "MFC-L2920DW",
        ]
        copy_scope_text = p132.get_text()
        require(copy_scope_text, "HL-L2464DW", "DCP-L2605DW", "MFC-L2885DW", "용지의 단면에 복사")
        copy_scope = {
            "pdf_page": 132,
            "text": "복사 절 적용 모델: " + ", ".join(copy_scope_models),
            "rects": [list(r) for r in p132.search_for("HL-L2464DW")],
        }
        standby_note = "대기 모드 및 표준 용지함에서."
        require(p626.get_text(), standby_note)
        require(p627.get_text(), standby_note)
        copy_note = {"pdf_page": 626, "number": 1, "text": standby_note,
                     "rects": [list(r) for r in p626.search_for(standby_note)]}
        print_note = {"pdf_page": 627, "number": 4, "text": standby_note,
                      "rects": [list(r) for r in p627.search_for(standby_note)]}
        records.extend([
            {"record_id": "DUPLEX-COPY", "document_id": "MAN-LASER-CVL2508", "pdf_page": 626,
             "pdf_pages": [626], "models": duplex_models, "scope_status": "explicit models in row",
             "subject": "자동 양면 복사", "facts": ["가능(ADF에서)"], "conflict": None,
             "source_rows": [copy], "footnotes": []},
            {"record_id": "DUPLEX-SCAN", "document_id": "MAN-LASER-CVL2508", "pdf_page": 627,
             "pdf_pages": [627], "models": duplex_models, "scope_status": "explicit models in row",
             "subject": "자동 양면 스캔", "facts": ["가능(ADF에서)"], "conflict": None,
             "source_rows": [scan], "footnotes": []},
            {"record_id": "FIRST-COPY-TIME", "document_id": "MAN-LASER-CVL2508", "pdf_page": 626,
             "pdf_pages": [132, 626], "models": copy_scope_models,
             "scope_status": "copy section model headings on page 132 linked to the specification value on page 626",
             "subject": "첫 복사본 출력 시간", "facts": ["23°C에서 10초 미만"],
             "conflict": None, "source_rows": [copy_scope, first_copy], "footnotes": [copy_note]},
            {"record_id": "FIRST-PRINT-TIME", "document_id": "MAN-LASER-CVL2508", "pdf_page": 627,
             "pdf_pages": [627], "models": [],
             "scope_status": "printer specification common row; no model exclusion stated",
             "subject": "첫장 인쇄 시간", "facts": ["23°C에서 8.5초 미만"],
             "conflict": None, "source_rows": [first_print], "footnotes": [print_note]},
            {"record_id": "FIRST-PRINT-COPY-SCOPE", "document_id": "MAN-LASER-CVL2508", "pdf_page": 626,
             "pdf_pages": [132, 626, 627], "models": copy_scope_models,
             "scope_status": "page 132 copy-section model headings linked to the copy and print specification rows",
             "subject": "첫장 인쇄 시간과 첫 복사본 출력 시간 비교",
             "facts": ["첫장 인쇄: 23°C에서 8.5초 미만",
                        "첫 복사본: 23°C에서 10초 미만",
                        "두 값 모두 대기 모드 및 표준 용지함 조건"],
             "conflict": None, "source_rows": [copy_scope, first_copy, first_print],
             "footnotes": [copy_note, print_note]},
            {"record_id": "WIRED-LAN-MODELS", "document_id": "MAN-LASER-CVL2508", "pdf_page": 627,
             "pdf_pages": [627],
             "models": ["DCP-L2605DW", "DCP-L2640DW", "HL-L2480DW", "DCP-L2680DW", "MFC-L2800DW",
                        "MFC-L2805DW", "MFC-L2820DW", "MFC-L2885DW", "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"],
             "scope_status": "explicit models in row; an absent model is unknown, not proven unsupported",
             "subject": "유선 LAN 인터페이스", "facts": ["명시 모델: 10Base-T/100Base-TX", "목록에 없는 모델은 이 행만으로 미지원이라고 단정하지 않음"],
             "conflict": None, "source_rows": [wired_lan], "footnotes": []},
        ])
        speed = row_source(p627, tables627[1], 3)
        duplex_speed = row_source(p627, tables627[1], 4)
        require(speed["text"], "HL-L2464DW", "28페이지", "DCP-L2605DW", "30페이지", "MFC-L2885DW", "36페이지")
        require(duplex_speed["text"], "DCP-L2605DW", "15면", "DCP-L2640DW", "16페이지")
        notes = [
            "인쇄 속도는 인쇄하는 문서 종류에 따라 다를 수 있습니다.",
            "제품이 무선 LAN으로 연결되면 인쇄 속도가 느려질 수 있습니다.",
            "이러한 인쇄 속도는 단면 인쇄용이며 ISO/IEC 24734 표준에 따라 측정됩니다.",
        ]
        for note in notes:
            require(p627.get_text(), note)
        groups = [
            (["HL-L2464DW"], 28, 30), (["DCP-L2605DW"], 30, 32),
            (["MFC-L2800DW", "MFC-L2820DW"], 32, 34),
            (["DCP-L2640DW", "HL-L2480DW", "DCP-L2680DW", "MFC-L2805DW", "MFC-L2885DW",
              "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"], 34, 36),
        ]
        for index, (models, a4, letter) in enumerate(groups, 1):
            records.append({"record_id": f"SIMPLEX-SPEED-{index}", "document_id": "MAN-LASER-CVL2508",
                "pdf_page": 627, "pdf_pages": [627], "models": models, "scope_status": "explicit model group in row",
                "subject": "단면 인쇄 속도", "facts": [f"A4 최대 {a4}페이지/분", f"Letter 최대 {letter}페이지/분"],
                "conflict": None, "source_rows": [speed],
                "footnotes": [{"pdf_page": 627, "number": i, "text": note,
                               "rects": [list(r) for r in p627.search_for(note)]}
                              for i, note in enumerate(notes, 1)]})
        records.extend([
            {"record_id": "DUPLEX-PRINT-SPEED-1", "document_id": "MAN-LASER-CVL2508",
             "pdf_page": 627, "pdf_pages": [627], "models": ["HL-L2464DW", "DCP-L2605DW"],
             "scope_status": "explicit model group in row", "subject": "자동 양면 인쇄 속도",
             "facts": ["최대 15면/분", "최대 7.5매/분", "Letter 또는 A4"],
             "conflict": None, "source_rows": [duplex_speed], "footnotes": []},
            {"record_id": "DUPLEX-PRINT-SPEED-2", "document_id": "MAN-LASER-CVL2508",
             "pdf_page": 627, "pdf_pages": [627],
             "models": ["DCP-L2640DW", "HL-L2480DW", "DCP-L2680DW", "MFC-L2800DW", "MFC-L2805DW",
                        "MFC-L2820DW", "MFC-L2885DW", "MFC-L2880DW", "MFC-L2880DWXL", "MFC-L2920DW"],
             "scope_status": "explicit model group in row", "subject": "자동 양면 인쇄 속도",
             "facts": ["A4 최대 16페이지/분(8매/분)", "Letter 최대 17페이지/분(8.5매/분)"],
             "conflict": None, "source_rows": [duplex_speed], "footnotes": []},
        ])

    for record in records:
        if record["models"]:
            model_text = ", ".join(record["models"])
        elif any(marker in record["scope_status"] for marker in (
            "manual-wide", "common row; no model exclusion", "printer specification common",
        )):
            model_text = "설명서 공통 사양; 별도 모델 제외 없음"
        else:
            model_text = "특정 질문 모델 적용 여부는 별도 확인"
        record["text"] = "\n".join([
            f"항목: {record['subject']}", f"명시 모델/범위: {model_text}",
            f"범위 검증: {record['scope_status']}",
            *record["facts"], *(f"각주: {x['text']}" for x in record["footnotes"]),
            f"충돌/주의: {record['conflict']}" if record["conflict"] else "충돌 없음",
            "모델 목록에 없다는 이유만으로 미지원 또는 0이라고 단정하지 않는다.",
        ])
    return records


class TableSearch:
    def __init__(self, records: list[dict]):
        self.records = records
        self.postings = bm25_weights(records)
        self.models = [models_in(record["text"]) for record in records]

    def search(self, question: str, limit: int = 4) -> list[dict]:
        expanded = question
        if re.search(r"(?:원본|문서).*(?:급지|ADF).*(?:최대|몇\s*매)|(?:급지|ADF).*(?:원본|문서).*(?:최대|몇\s*매)", question, re.I):
            expanded += " ADF 문서 최대 용량 최대 50매 표준 용지"
        ranking = bm25_ranking(self.postings, terms(expanded))
        query_models = models_in(question)
        if query_models:
            # Common rows do not name every applicable model. Keep them beside
            # exact matches and only demote rows that explicitly name different
            # models. Absence from a row is not evidence of non-support.
            ranking = sorted(ranking, key=lambda i: bool(
                self.records[i]["models"] and not query_models.intersection(self.models[i])
            ))
        return [self.records[i] for i in ranking[:limit]]


@lru_cache(maxsize=1)
def extraction_method_comparison() -> list[dict]:
    anchors = {
        ("MAN-INKJET-CVT830", 61): ["다용도 용지함", "80(A4/Letter 이하)", "1(A4/Letter 보다 큰 용지)", "최대 300gsm"],
        ("MAN-INKJET-CVT830", 459): ["최대 80매", "80gsm 일반 용지", "다용도 용지함"],
        ("MAN-INKJET-CVT830", 460): ["Letter/A4 크기 이상인 용지 1매", "최대 170매"],
        ("MAN-LASER-CVL2508", 625): ["최대 250매", "60 - 230 g/m2", "한 번에 한 장씩", "200 위치"],
        ("MAN-LASER-CVL2508", 626): ["10 위치", "최대 20", "260 위치", "250 위치", "최대 500페이지"],
        ("MAN-LASER-CVL2508", 627): ["자동 양면 스캔", "분당 최대 28페이지", "분당 최대 36페이지", "ISO/IEC 24734"],
    }
    readers = {doc: PdfReader(str(DATA_DIR / f"{doc}.pdf")) for doc in TARGET_PAGES}
    rows = []
    for (doc, number), expected in anchors.items():
        with pymupdf.open(DATA_DIR / f"{doc}.pdf") as pdf:
            page = pdf[number - 1]
            page_text = page.get_text()
            tables = page.find_tables().tables
            table_text = "\n".join(" | ".join(cell or "" for row in table.extract() for cell in row) for table in tables)
        secondary = readers[doc].pages[number - 1].extract_text(extraction_mode="layout") or ""
        for method, text in (("pymupdf_page_text", page_text), ("pymupdf_find_tables", table_text),
                             ("pypdf_layout", secondary)):
            matched = [anchor for anchor in expected if compact(anchor) in compact(text)]
            rows.append({"document_id": doc, "pdf_page": number, "method": method,
                         "anchors_total": len(expected), "anchors_matched": len(matched),
                         "matched": matched, "missing": [x for x in expected if x not in matched],
                         "table_count": len(tables) if method == "pymupdf_find_tables" else None})
    return rows
