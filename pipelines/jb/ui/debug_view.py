"""Debug panel of the jb Streamlit UI: renders one retrieval.jsonl record (no API calls)."""
from pipelines.jb.ui import helpers as h


def _json(st, value, expanded=False):
    if value in (None, {}, []):
        st.caption("(없음 / 이 구성에서 실행 안 됨)")
    else:
        st.json(value, expanded=expanded)


def render_debug(st, record, llm_calls, parents):
    st.caption(f"log_id `{record.get('log_id')}` · request_id `{record.get('request_id')}` · "
               f"index_run_id `{record.get('index_run_id')}` · answer_kind `{record.get('answer_kind')}` · "
               f"models {record.get('models')} · filter {record.get('filter_applied')}")
    abstain = record.get("abstain") or {}
    st.markdown(f"**abstain_reason**: `{record.get('abstain_reason')}` · signal {abstain.get('signal')} "
                f"value {abstain.get('value')} / threshold {abstain.get('threshold')}")
    if record.get("generation_error"):
        st.error(f"generation_error: {record['generation_error']}")
    if record.get("internal_error"):
        st.error(f"internal_error: {record['internal_error']}")

    t_search, t_llm, t_assist, t_late, t_raw = st.tabs(
        ["검색 단계", "LLM 입력·인용", "보조 경로", "11/27 이후 로그 키", "기록 전체"])

    with t_search:
        st.caption(f"timings_ms: {record.get('timings_ms')}")
        st.caption(f"signal: {record.get('signal')} · embedding: {record.get('embedding')}")
        st.markdown("**Hybrid 상위 10** (RRF 점수, BM25·Vector 순위)")
        st.dataframe(h.stage_rows(record, "hybrid"), hide_index=True, width="stretch")
        rerank = record.get("rerank")
        if (record.get("stages") or {}).get("rerank"):
            st.markdown("**리랭크 후 상위 10**")
            st.dataframe(h.stage_rows(record, "rerank"), hide_index=True, width="stretch")
        st.markdown("**리랭크 정보**")
        _json(st, rerank)
        cols = st.columns(2)
        with cols[0]:
            st.markdown("**BM25 상위 10**")
            st.dataframe(h.stage_rows(record, "bm25"), hide_index=True, width="stretch")
        with cols[1]:
            st.markdown("**Vector 상위 10**")
            st.dataframe(h.stage_rows(record, "vector"), hide_index=True, width="stretch")
        st.markdown("**doc_hint / query_synonyms / page_route**")
        _json(st, {k: record.get(k) for k in ("doc_hint", "query_synonyms", "page_route") if k in record})

    with t_llm:
        gen = record.get("generation") or {}
        cited = gen.get("cited") or {}
        st.markdown("**LLM에 넘긴 부모 목록**")
        if llm_calls:
            for n, call in enumerate(llm_calls, 1):
                st.caption(f"호출 {n} (UI 세션 캡처, build_messages 입력 순서 = [번호])")
                st.dataframe([{"[n]": i, **item,
                               "절 경로": " > ".join((parents.get(item.get("parent_chunk_id")) or {})
                                                   .get("section_path") or [])}
                              for i, item in enumerate(call, 1)], hide_index=True, width="stretch")
        else:
            st.caption("세션 캡처 없음(로그 보기 탭이거나 캐시 적중). 로그의 llm_k·생성 정보로 대신 표시합니다.")
        st.caption(f"llm_k: {record.get('llm_k')}")
        st.markdown(f"**인용 줄**: `{cited.get('line')}`")
        st.caption(f"status {cited.get('status')} · numbers {cited.get('numbers')} · dropped {cited.get('dropped')}")
        st.markdown("**인용된 부모** (generation.cited.parents)")
        st.write(cited.get("parents") or [])
        st.markdown("**생성 정보** (generation)")
        _json(st, {k: v for k, v in gen.items() if k != "cited"})
        st.markdown("**evidence_order / evidence_page / neighbor / sibling**")
        _json(st, {k: record.get(k) for k in ("evidence_order", "evidence_page", "neighbor", "sibling")
                   if k in record})

    with t_assist:
        for name, (used, detail) in h.assist_paths(record).items():
            st.markdown(f"{'🟢' if used else '⚪'} **{name}** — {'사용' if used else '사용 안 함'}")
            if detail:
                _json(st, detail)
        st.markdown("**record[\"assist\"] 전체**")
        _json(st, record.get("assist"), expanded=True)
        for key in ("abstain_retry", "out_of_scope_note", "compound", "rewrite", "cache"):
            if key in record:
                st.markdown(f"**{key}**")
                _json(st, record.get(key))

    with t_late:
        for key in h.LATE_LOG_KEYS:
            st.markdown(f"**record[\"{key}\"]**")
            _json(st, h.mask_secrets(record.get(key)) if key == "env_switches" else record.get(key),
                  expanded=key != "env_switches")
        st.markdown("**record[\"assist\"]**")
        _json(st, record.get("assist"), expanded=True)

    with t_raw:
        slim = {k: v for k, v in record.items() if k not in ("stages", "hybrid_components")}
        slim["evidence"] = [{k: v for k, v in item.items() if k != "_child_text"}
                            for item in slim.get("evidence") or []]
        st.json(slim, expanded=False)
