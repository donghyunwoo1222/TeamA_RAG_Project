from .validated import (
    CANDIDATE_PROMPT_SUFFIX,
    CANDIDATE_SYSTEM_PROMPT,
    search_validated,
    should_abstain_for_absence,
)
from . import generation_context


def page(number=1):
    return {"document_id": "MAN-LASER-CVL2508", "pdf_page": number, "text": "raw"}


def test_unrelated_question_keeps_default_page_results():
    pages = [page(i) for i in range(1, 7)]
    assert search_validated("토너가 번질 때 무엇을 하나요?", pages) == pages[:5]
    assert not any(x.get("validated_source") for x in search_validated("토너가 번질 때 무엇을 하나요?", pages))


def test_qsg_question_includes_verified_branch():
    found = search_validated("DCP-L2605DW 수동 무선 설정에서 네트워크 키 문자는 어떻게 고르나요?", [page()])
    assert any(x.get("chunk_id") == "B37" for x in found)


def test_table_question_includes_source_bound_record():
    found = search_validated("MFC-L2885DW 프린터 유형과 인쇄 방법은?", [page()])
    assert any(x.get("chunk_id") == "LASER-PRINT-METHOD" for x in found)


def test_display_comparison_activates_verified_table_record():
    found = search_validated(
        "DCP-L2605DW, MFC-L2885DW, MFC-L2880DW의 화면 종류와 크기를 비교해 주세요.",
        [page()],
    )
    assert any(x.get("chunk_id") == "LASER-DISPLAY-TYPE" for x in found)


def test_absent_model_claim_abstains_but_present_model_does_not():
    assert should_abstain_for_absence(
        "HL-L2464DW는 유선 LAN 모델 목록에 없으므로 미지원인가요?"
    )
    assert should_abstain_for_absence(
        "DCP-L2605DW는 ADF 목록에 없으니 용량이 0매인가요?"
    )
    assert not should_abstain_for_absence(
        "MFC-L2805DW는 유선 LAN 모델 목록에 없으므로 미지원인가요?"
    )


def test_candidate_prompt_preserves_unknown_not_unsupported():
    assert "미지원" in CANDIDATE_PROMPT_SUFFIX
    assert "abstained" in CANDIDATE_PROMPT_SUFFIX
    assert "validated_source" in CANDIDATE_SYSTEM_PROMPT
    assert "전제를 바로잡고" in CANDIDATE_SYSTEM_PROMPT
    assert "적용 모델 목록에 없음" in CANDIDATE_SYSTEM_PROMPT


def test_qsg_narrow_intents_keep_only_the_answer_branch():
    firmware = search_validated(
        "MFC-T930DW와 DCP-T530DW의 펌웨어 업데이트 알림 적용 범위", [page()]
    )
    characters = search_validated(
        "DCP-L2605DW 네트워크 키 문자를 어떤 버튼으로 선택하나요?", [page()]
    )
    assert [x.get("chunk_id") for x in firmware if x.get("validated_kind") == "qsg"] == ["B12"]
    assert [x.get("chunk_id") for x in characters if x.get("validated_kind") == "qsg"] == ["B37"]
    assert not any(x.get("validated_kind") == "table" for x in characters)
    assert all(x["document_id"] == "QSG-LASER-CVL2480" for x in characters)


def test_raw_page_is_not_reintroduced_over_verified_transcription():
    raw = {"document_id": "QSG-INKJET-CVT830", "pdf_page": 3, "text": "수동 설정 f"}
    found = search_validated("DCP-T830DW macOS 처음 설치 수동 설정 단계", [raw])
    assert any(x.get("chunk_id") == "B06" for x in found)
    assert raw not in found


def test_qsg_procedure_does_not_fall_back_to_manual_menu_page():
    manual = {"document_id": "MAN-LASER-CVL2508", "pdf_page": 560, "text": "사용 언어"}
    found = search_validated("DCP-L2640DW 초기 사용 언어 메뉴와 마지막 버튼", [manual])
    assert any(x.get("chunk_id") == "B28" for x in found)
    assert manual not in found


def test_validated_marker_reaches_generation_context():
    context = generation_context([{
        "chunk_id": "verified", "document_id": "QSG-LASER-CVL2480",
        "pdf_page": 2, "source_pages": [2], "validated_source": True, "text": "근거",
    }])
    assert context["verified"]["validated_source"] is True
