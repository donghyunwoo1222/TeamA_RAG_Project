"""jb pipeline Streamlit UI - demo and debugging only (grading uses the API).

Run from the project root:
    .venv/Scripts/python.exe -m streamlit run pipelines/jb/ui/app.py

Calls pipelines.jb.answer() in this Streamlit process. answer() and DEFAULTS in the code are unchanged; a
session override changes DEFAULTS in memory for one call and restores it. The 8001 submission server is a
separate process and is not affected.
"""
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from pipelines.jb.ui import helpers as h  # noqa: E402

st.set_page_config(page_title="jb RAG 시연·디버깅", layout="wide")


@st.cache_resource(show_spinner="jb 파이프라인과 색인 불러오는 중…")
def load_pipeline():
    import pipelines.jb as jb
    try:
        index = jb.current_index()
        index_error = None
    except FileNotFoundError as error:
        index, index_error = None, str(error)
    return jb, index, index_error


jb, INDEX, INDEX_ERROR = load_pipeline()
PARENTS = INDEX.parents if INDEX is not None else {}
MODELS = sorted({m for p in PARENTS.values() for m in (p.get("applicable_models") or [])})
SOURCES = h.load_sources()

STATUS_STYLE = {
    "answer": ("success", "✅"),
    "abstain": ("warning", "🟡"),
    "search_error": ("error", "🔍"),
    "generation_error": ("error", "🧠"),
    "internal_error": ("error", "⛔"),
    "index_missing": ("error", "📂"),
}


def show_json(value, expanded=False):
    if value in (None, {}, []):
        st.caption("(없음)")
    else:
        st.json(value, expanded=expanded)


# --------------------------------------------------------------------------- sidebar: config panel

with st.sidebar:
    st.header("구성")
    st.info("이 패널의 override는 **이 Streamlit 세션의 answer() 호출에만** 적용됩니다. "
            "제출 서버(8001)와 코드의 DEFAULTS는 바뀌지 않습니다.")
    if INDEX is not None:
        st.caption(f"index_run_id: `{INDEX.meta.get('index_run_id')}` · 부모 {len(PARENTS)} · "
                   f"청크 {len(INDEX.chunks)}")
    else:
        st.error(f"색인 없음: {INDEX_ERROR}")

    st.subheader(".env로 바뀐 값 (ENV_APPLIED)")
    env_rows = h.env_applied_rows(jb.ENV_APPLIED, jb.ENV_SWITCHES)
    if env_rows:
        st.dataframe(env_rows, hide_index=True, width="stretch")
    else:
        st.caption(".env 스위치 없음 (모두 코드 DEFAULTS 값)")

    with st.expander("DEFAULTS 요약 (읽기 전용, .env 반영 후)", expanded=False):
        applied_keys = {row["DEFAULTS 키"] for row in env_rows}
        summary = [{"키": k, ".env": "●" if k in applied_keys else "",
                    "값": json.dumps(h.mask_secrets(v), ensure_ascii=False)[:160]}
                   for k, v in jb.DEFAULTS.items()]
        st.dataframe(summary, hide_index=True, width="stretch")
        st.caption(f"모듈 상수: PROMPT_VERSION={jb.PROMPT_VERSION}, LLM_EVIDENCE_K={jb.LLM_EVIDENCE_K}, "
                   f"EVIDENCE_K={jb.EVIDENCE_K}, ABSTAIN={jb.ABSTAIN_SIGNAL}/{jb.ABSTAIN_THRESHOLD}")

    st.subheader("세션 override (JSON)")
    override_text = st.text_area(
        "DEFAULTS 최상위 키 → 값", height=120,
        placeholder='{"followup": null, "evidence_cap": {"max": 6}}', key="override_text")
    OVERRIDE, OVERRIDE_ERROR = h.parse_override(override_text, jb.DEFAULTS)
    if OVERRIDE_ERROR:
        st.error(OVERRIDE_ERROR)
    elif OVERRIDE:
        st.success(f"다음 호출에 적용: {list(OVERRIDE)}")
    st.caption(f"바꿀 수 없는 키(import 시 상수로 복사): {', '.join(h.IMPORT_TIME_KEYS)}")


# --------------------------------------------------------------------------- main

st.title("jb RAG 시연·디버깅 UI")
st.caption("평가는 API로 합니다. 이 화면은 시연·디버깅용입니다. 질문 1건마다 gpt-6-luna·임베딩 API를 호출합니다.")

tab_ask, tab_log = st.tabs(["질문하기", "로그 보기 (API 호출 없음)"])

with tab_ask:
    with st.expander("질문셋에서 불러오기 (dev 10문항 · expected-100만 허용)"):
        set_label = st.selectbox("질문셋", ["(선택 안 함)"] + list(h.QUESTION_SETS))
        if set_label != "(선택 안 함)":
            rows = h.load_question_set(set_label)
            options = {f"{r['id']} · {(r['question'] or '')[:60]}": r for r in rows}
            pick = st.selectbox("문항", list(options))
            row = options[pick]
            st.caption(f"answerable={row.get('answerable')} · models={row.get('models')} · "
                       f"gold={json.dumps(row.get('gold'), ensure_ascii=False)[:200]}")
            if st.button("이 문항을 질문란에 넣기"):
                st.session_state["question"] = row["question"]
                st.session_state["picked_id"] = row["id"]
                st.rerun()

    question = st.text_area("질문", key="question", height=100)
    model = st.selectbox("모델 (선택 사항: 질문에 없으면 앞에 붙임)", ["(선택 안 함)"] + MODELS)
    sent_question = question.strip()
    if model != "(선택 안 함)" and sent_question and model.upper() not in sent_question.upper():
        sent_question = f"{model} {sent_question}"
    if sent_question != question.strip():
        st.caption(f"보낼 질문: {sent_question}")

    run = st.button("답변 받기", type="primary", disabled=not sent_question or bool(OVERRIDE_ERROR))
    if run:
        request_id = f"{h.UI_REQUEST_PREFIX}{uuid.uuid4().hex[:16]}"
        response = exception = None
        started = time.perf_counter()
        with st.spinner("answer() 실행 중…"):
            try:
                with h.session_defaults(jb.DEFAULTS, OVERRIDE), h.capture_llm_parents(jb) as llm_calls:
                    response = jb.answer(sent_question, request_id=request_id)
            except Exception as error:  # noqa: BLE001  shown as an error kind below
                exception = error
                llm_calls = []
        seconds = time.perf_counter() - started
        st.session_state["last"] = {"request_id": request_id, "question": sent_question, "response": response,
                                    "exception": repr(exception) if exception else None,
                                    "exception_obj": exception, "seconds": seconds, "llm_calls": llm_calls,
                                    "override": OVERRIDE, "picked_id": st.session_state.get("picked_id")}

    last = st.session_state.get("last")
    if last:
        record = h.find_log_record(request_id=last["request_id"])
        response = last["response"]
        kind, label, detail = h.classify(response, record, last.get("exception_obj"))
        style, icon = STATUS_STYLE[kind]
        getattr(st, style)(f"{icon} **{label}** — {detail}")

        cols = st.columns(4)
        usage = (response or {}).get("usage") or {}
        cols[0].metric("소요 시간", f"{last['seconds']:.2f} s")
        cols[1].metric("입력 토큰", usage.get("input_tokens", 0))
        cols[2].metric("출력 토큰", usage.get("output_tokens", 0))
        cols[3].metric("abstained", str((response or {}).get("abstained")))
        st.caption(f"request_id `{last['request_id']}` · model `{usage.get('model')}` · "
                   f"embedding `{usage.get('embedding_model')}` · cache_hit {usage.get('cache_hit')}"
                   + (f" · override {list(last['override'])}" if last.get("override") else ""))

        if response:
            st.subheader("답변")
            st.markdown(response.get("answer") or "")
            st.subheader("근거 (evidence)")
            rows = h.evidence_rows(response, record, PARENTS, jb.MANUAL_LABELS, SOURCES)
            if rows:
                st.dataframe(rows, hide_index=True, width="stretch",
                             column_config={"source_url": st.column_config.LinkColumn("source_url")})
            else:
                st.caption("evidence [] (보류이거나 근거 없음)")
            with st.expander("API 응답 원문 (JSON)"):
                st.json(response)

        with st.expander("디버그 패널", expanded=False):
            if record is None:
                st.warning("retrieval.jsonl에서 이 request_id 줄을 찾지 못했습니다.")
            else:
                from pipelines.jb.ui.debug_view import render_debug
                render_debug(st, record, last.get("llm_calls"), PARENTS)

with tab_log:
    st.caption("data/.logs/jb/retrieval.jsonl을 끝에서부터 읽습니다. 목록에는 UI 요청(request_id `ui-…`)만 "
               "나옵니다(다른 줄에는 비공개 문항이 있을 수 있음). id로 직접 찾은 UI 외 줄은 질문 문장을 숨깁니다.")
    recent = h.recent_records(20)
    choice = st.selectbox("최근 UI 요청", ["(선택 안 함)"] + [
        f"{r.get('request_id')} · {r.get('ts')} · {(r.get('question') or '')[:50]}" for r in recent])
    lookup = st.text_input("또는 request_id / log_id 직접 입력")
    found = None
    if choice != "(선택 안 함)":
        found = recent[[f"{r.get('request_id')} · {r.get('ts')} · {(r.get('question') or '')[:50]}"
                        for r in recent].index(choice)]
    elif lookup.strip():
        found = h.find_log_record(request_id=lookup.strip(), log_id=lookup.strip())
        if found is None:
            st.warning("찾지 못했습니다 (끝에서 64 MB 안).")
    if found is not None:
        from pipelines.jb.ui.debug_view import render_debug
        if not h.is_ui_record(found):
            found = {**found, "question": "(UI 외 요청: 질문 문장 숨김)"}
        st.markdown(f"**질문**: {found.get('question')}")
        kind, label, detail = h.classify({"abstained": found.get("abstained")}, found)
        style, icon = STATUS_STYLE[kind]
        getattr(st, style)(f"{icon} **{label}** — {detail}")
        st.markdown(found.get("answer") or "")
        render_debug(st, found, None, PARENTS)
