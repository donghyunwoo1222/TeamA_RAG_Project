from .qsg_procedure_chunks import ProcedureSearch, load_chunks


def test_verified_qsg_chunks_preserve_sources_and_scope():
    chunks = load_chunks()
    assert len(chunks) == 37
    assert all(chunk["source_ids"] and chunk["pdf_pages"] for chunk in chunks)
    assert all("미지원이라고 단정하지 않는다" in chunk["text"] for chunk in chunks)
    assert next(c for c in chunks if c["chunk_id"] == "B18")["pdf_pages"] == [5, 6]
    assert "대상 모델 공통" in next(c for c in chunks if c["chunk_id"] == "B24")["text"]
    assert "MFC 대상 모델 공통" in next(c for c in chunks if c["chunk_id"] == "B30")["text"]


def test_procedure_search_separates_lcd_and_touchscreen():
    search = ProcedureSearch(load_chunks())
    lcd = search.search("DCP-L2640DW LCD 언어 메뉴 초기 설정 사용 언어", 3)
    touch = search.search("MFC-L2885DW 터치스크린 설정 모든 설정 사용 언어", 3)
    assert "B28" in [x["chunk_id"] for x in lcd]
    assert "B29" in [x["chunk_id"] for x in touch]


def test_procedure_search_keeps_no_fax_transition():
    search = ProcedureSearch(load_chunks())
    found = search.search("MFC-L2805DW 팩스를 사용하지 않으면 7단계", 3)
    assert "B30" in [x["chunk_id"] for x in found]


def test_laser_lcd_dcp_character_entry_has_positive_model_scope():
    chunks = load_chunks()
    branch = next(c for c in chunks if c["chunk_id"] == "B37")
    assert "DCP-L2605DW" in branch["applicable_models"]
    assert "MFC-L2805DW" not in branch["applicable_models"]
    assert "DCP-L2605DW" in branch["text"]


def test_narrow_qsg_intents_exclude_neighboring_steps():
    search = ProcedureSearch(load_chunks())
    firmware = search.search("MFC-T930DW와 DCP-T530DW의 펌웨어 업데이트 알림 적용 범위", 5)
    characters = search.search("DCP-L2605DW 네트워크 키 문자를 어떤 버튼으로 선택하나요?", 5)
    assert [x["chunk_id"] for x in firmware] == ["B12"]
    assert [x["chunk_id"] for x in characters] == ["B37"]
