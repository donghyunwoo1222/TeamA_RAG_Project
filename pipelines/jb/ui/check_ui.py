"""API-free check of the jb Streamlit UI: helpers on the real log, and the screen rendered headless with
streamlit.testing (no button is pressed, so answer() and the APIs are never called).

    .venv/Scripts/python.exe pipelines/jb/ui/check_ui.py
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from pipelines.jb.ui import helpers as h  # noqa: E402

results = []


def check(name, ok, info=""):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {info}")


# 1. question sets: only the two allowed files
for label in h.QUESTION_SETS:
    rows = h.load_question_set(label)
    check(f"질문셋 {label}", len(rows) > 0, f"{len(rows)}문항")
for bad in ("eval/dhs-portal-20261125.jsonl", str(ROOT / "eval" / "2026-11-23-day1-baseline.jsonl"), "../x"):
    try:
        h.load_question_set(bad)
        check(f"거부 {bad}", False)
    except ValueError:
        check(f"거부 {bad}", True)

# 2. log reading on the real retrieval.jsonl (last line, by request_id / log_id)
with open(h.LOG_PATH, "rb") as stream:
    stream.seek(max(0, h.LOG_PATH.stat().st_size - 4_000_000))
    tail = [json.loads(x) for x in stream.read().splitlines()[1:] if x.strip().startswith(b"{")]
last = tail[-1]
by_log = h.find_log_record(log_id=last["log_id"])
check("log_id로 찾기", by_log is not None and by_log["log_id"] == last["log_id"])
with_rid = next((r for r in reversed(tail) if r.get("request_id")), None)
if with_rid:
    found = h.find_log_record(request_id=with_rid["request_id"])
    check("request_id로 찾기", found is not None and found["request_id"] == with_rid["request_id"])
check("없는 id", h.find_log_record(request_id="ui-not-there", max_bytes=2_000_000) is None)
print("      최근 UI 요청:", len(h.recent_records(5)))

# 3. status kinds on real records + synthetic error records
kinds = {}
for r in tail:
    kind = h.classify({"abstained": r.get("abstained")}, r)[0]
    kinds[kind] = kinds.get(kind, 0) + 1
print("      로그 끝 4 MB 판정 분포:", kinds)
check("생성 오류 구분", h.classify({"abstained": False}, {"generation_error": "timeout",
                                                           "answer_kind": "guide_after_generation_error"})[0]
      == "generation_error")
check("검색 오류 구분", h.classify({"abstained": False}, {"embedding": {"ok": False, "fallback": "bm25"},
                                                        "answer_kind": "guide"})[0] == "search_error")
check("보류 구분", h.classify({"abstained": True}, {"abstain_reason": "low_score", "answer_kind": "abstain"})[0]
      == "abstain")
check("내부 오류 구분", h.classify(None, None, RuntimeError("x"))[0] == "internal_error")

# 4. late log keys present in the last record
missing = [k for k in h.LATE_LOG_KEYS + ("assist",) if k not in last]
print("      마지막 기록에 없는 11/27 키(그 구성에서 꺼짐):", missing)

# 5. config: ENV_APPLIED, override parse, restore, no secrets on screen
import pipelines.jb as jb  # noqa: E402

rows = h.env_applied_rows(jb.ENV_APPLIED, jb.ENV_SWITCHES)
check("ENV_APPLIED 행", len(rows) == len(jb.ENV_APPLIED), f"{len(rows)}개")
check("override 거부(없는 키)", h.parse_override('{"nope": 1}', jb.DEFAULTS)[1] is not None)
check("override 거부(import 상수)", h.parse_override('{"prompt_version": "v9"}', jb.DEFAULTS)[1] is not None)
before = json.dumps(jb.DEFAULTS, sort_keys=True, default=str)
with h.session_defaults(jb.DEFAULTS, {"followup": {"mode": "x"}}):
    inside = jb.DEFAULTS["followup"]
check("override 적용 후 복원", inside == {"mode": "x"}
      and json.dumps(jb.DEFAULTS, sort_keys=True, default=str) == before)
original = jb.build_messages
with h.capture_llm_parents(jb):
    pass
check("build_messages 원복", jb.build_messages is original)

# 6. headless render (no button pressed -> no API call)
from streamlit.testing.v1 import AppTest  # noqa: E402

app = AppTest.from_file(str(ROOT / "pipelines" / "jb" / "ui" / "app.py"), default_timeout=120)
app.run()
check("화면 렌더 예외 없음", not app.exception, str(app.exception)[:300] if app.exception else "")
texts = " ".join(str(getattr(e, "value", "")) for e in list(app.markdown) + list(app.caption) + list(app.info))
check("override 안내 문구", "제출 서버(8001)" in texts)
check("버튼", any(b.label == "답변 받기" for b in app.button))
check("질문셋 선택지", [o for o in app.selectbox[0].options] == ["(선택 안 함)"] + list(h.QUESTION_SETS),
      str(app.selectbox[0].options))
check("탭", [t.label for t in app.tabs][:2] == ["질문하기", "로그 보기 (API 호출 없음)"])

# 7. log tab with a record looked up by id (renders the debug panel without an API call)
app.text_input[0].set_value(last["log_id"]).run()
check("로그 보기 디버그 패널 렌더", not app.exception, str(app.exception)[:300] if app.exception else "")
shown = " ".join(str(getattr(e, "value", "")) for e in list(app.markdown))
check("UI 외 질문 숨김", (last.get("question") or "§") not in shown or h.is_ui_record(last))
labels = [t.label for t in app.tabs]
check("디버그 탭", "11/27 이후 로그 키" in labels and "보조 경로" in labels, str(labels))

# 8. no API key value anywhere on the rendered page
secrets = [v for k, v in os.environ.items() if h.SECRET_NAME.search(k) and v and len(v) >= 12]
page = json.dumps([str(e) for e in app.main] + [str(e) for e in app.sidebar], ensure_ascii=False)
check("API 키 값 미노출", not any(s in page for s in secrets), f"검사한 비밀 변수 {len(secrets)}개")

print(f"\n{sum(results)}/{len(results)} PASS")
sys.exit(0 if all(results) else 1)
