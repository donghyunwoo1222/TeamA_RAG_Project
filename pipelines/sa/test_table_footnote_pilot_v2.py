from .table_footnote_pilot_v2 import TableSearch, build_records, extraction_method_comparison


def test_records_are_source_bound_and_preserve_footnotes():
    records = build_records()
    assert len(records) == 27
    assert all(record["source_rows"] for record in records)
    assert len(next(r for r in records if r["record_id"] == "FAX-MEMORY")["footnotes"]) == 1
    assert len(next(r for r in records if r["record_id"] == "SIMPLEX-SPEED-1")["footnotes"]) == 3


def test_a4_boundary_conflict_and_absence_guard_are_explicit():
    records = build_records()
    tray = next(r for r in records if r["record_id"] == "INK-MP-GENERAL-RECYCLED")
    shortcut = next(r for r in records if r["record_id"] == "FAX-SHORTCUT")
    assert "충돌" in tray["conflict"]
    assert "absence is unknown" in shortcut["scope_status"]
    assert "미지원" in shortcut["text"]


def test_table_search_finds_high_value_rows():
    search = TableSearch(build_records())
    assert "FAX-SHORTCUT" in [r["record_id"] for r in search.search("MFC-L2805DW 팩스 바로 가기 위치", 4)]
    assert "DUPLEX-SCAN" in [r["record_id"] for r in search.search("MFC-L2885DW 자동 양면 스캔 ADF", 4)]
    assert "LASER-PRINT-METHOD" in [r["record_id"] for r in search.search("MFC-L2885DW 프린터 유형 인쇄 방법", 4)]
    assert "DUPLEX-FAX-SEND" in [r["record_id"] for r in search.search("MFC-L2885DW 자동 양면 팩스 송신 ADF", 4)]
    assert "LASER-ADF-CAPACITY" in [r["record_id"] for r in search.search("MFC-L2885DW ADF 최대 몇 매", 4)]
    assert "INK-MANUAL-FEED-CAPACITY" in [r["record_id"] for r in search.search("DCP-T530DW 보조 급지 장치 최대 몇 매", 4)]
    assert "FIRST-PRINT-COPY-SCOPE" in [r["record_id"] for r in search.search("HL-L2464DW 첫 장 인쇄 시간과 첫 복사본 출력 시간", 4)]
    assert "LASER-DISPLAY-TYPE" in [r["record_id"] for r in search.search("DCP-L2640DW LCD 모델 사용 언어", 4)]
    assert "DUPLEX-PRINT-SPEED-1" in [r["record_id"] for r in search.search("DCP-L2605DW 자동 양면 인쇄 속도", 4)]


def test_absent_wired_lan_model_is_not_claimed_unsupported():
    record = next(r for r in build_records() if r["record_id"] == "WIRED-LAN-MODELS")
    assert "HL-L2464DW" not in record["models"]
    assert "미지원이라고 단정하지 않음" in record["facts"][1]


def test_first_copy_time_links_model_scope_and_both_standby_footnotes():
    record = next(r for r in build_records() if r["record_id"] == "FIRST-PRINT-COPY-SCOPE")
    assert "HL-L2464DW" in record["models"]
    assert record["pdf_pages"] == [132, 626, 627]
    assert len(record["footnotes"]) == 2
    assert all("대기 모드 및 표준 용지함" in note["text"] for note in record["footnotes"])


def test_method_comparison_covers_all_pages():
    rows = extraction_method_comparison()
    assert len(rows) == 18
    assert {(r["document_id"], r["pdf_page"]) for r in rows} == {
        ("MAN-INKJET-CVT830", 61), ("MAN-INKJET-CVT830", 459), ("MAN-INKJET-CVT830", 460),
        ("MAN-LASER-CVL2508", 625), ("MAN-LASER-CVL2508", 626), ("MAN-LASER-CVL2508", 627),
    }
