"""Pure helpers for the jb Streamlit UI (pipelines/jb/ui/app.py): no Streamlit import, no API calls.

- read the retrieval.jsonl line of one request_id / log_id from the end of the file (the log is large),
- classify a response as answer / abstain (evidence missing) / search error / generation error,
- summarise DEFAULTS, ENV_APPLIED and the 11/27+ log keys for the panels,
- load the two allowed question sets (dev 10, expected-100); any other path is refused.
"""
import copy
import csv
import json
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LOG_PATH = ROOT / "data" / ".logs" / "jb" / "retrieval.jsonl"
SOURCES_CSV = ROOT / "data" / "sources.csv"

# Question sets the UI may open (WP7 5: private Portal / day1 / D4 questions stay out). Fixed list, no
# file picker or free path: anything not in this dict cannot be loaded.
QUESTION_SETS = {
    "dev 10문항 (eval/dev-questions.jsonl)": ROOT / "eval" / "dev-questions.jsonl",
    "expected-100 (eval/expected/expected-100.jsonl)": ROOT / "eval" / "expected" / "expected-100.jsonl",
}
ALLOWED_SET_FILES = frozenset(p.resolve() for p in QUESTION_SETS.values())

UI_REQUEST_PREFIX = "ui-"

# 11/27+ log keys asked for in the debug panel (plus record["assist"] as a whole).
LATE_LOG_KEYS = ("bm25_slot", "chain_link", "prereq_link", "section_next", "evidence_cap", "spec_main_row",
                 "env_switches")
ASSIST_PATHS = ("router", "ask_slots", "followup", "procedure_head")

# DEFAULTS keys copied into module constants at import (pipelines/jb/__init__.py 581-627): a session override
# of these does not change answer() in this process, so the UI refuses them.
IMPORT_TIME_KEYS = ("retriever", "chunking", "embedder", "hybrid", "neighbor", "prompt_version", "llm_evidence",
                    "abstain")

ABSTAIN_REASONS = {
    "low_score": "검색 점수가 기준 미만",
    "out_of_scope": "지원 범위 밖 모델",
    "unknown_model": "알 수 없는 모델 코드",
    "no_candidates": "검색 후보 없음",
    "llm_no_answer": "LLM이 근거 부족으로 보류",
    "internal_error": "내부 오류",
}

SECRET_NAME = re.compile(r"key|token|secret|password|passwd|credential", re.I)
SECRET_VALUE = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}")

_DEFAULTS_LOCK = threading.Lock()


# --------------------------------------------------------------------------- log

def find_log_record(request_id=None, log_id=None, path=LOG_PATH, max_bytes=64 * 1024 * 1024, block=1 << 20):
    """The last retrieval.jsonl record whose request_id (or log_id) matches, read backwards from the end in
    `block`-sized pieces up to `max_bytes`; None when not found. Lines that do not parse are skipped."""
    if not (request_id or log_id):
        return None
    path = Path(path)
    if not path.is_file():
        return None
    needles = []
    if request_id:
        needles.append(b'"request_id": ' + json.dumps(request_id).encode())
    if log_id:
        needles.append(b'"log_id": ' + json.dumps(log_id).encode())
    with open(path, "rb") as stream:
        stream.seek(0, 2)
        end = stream.tell()
        pos, carry, read = end, b"", 0
        while pos > 0 and read < max_bytes:
            size = min(block, pos)
            pos -= size
            stream.seek(pos)
            data = stream.read(size) + carry
            read += size
            lines = data.split(b"\n")
            carry = lines[0] if pos > 0 else b""
            body = lines[1:] if pos > 0 else lines
            for line in reversed(body):
                if any(n in line for n in needles):
                    record = _parse(line)
                    if record is not None and _matches(record, request_id, log_id):
                        return record
    return None


def recent_records(n=20, path=LOG_PATH, prefix=UI_REQUEST_PREFIX, max_bytes=32 * 1024 * 1024, block=1 << 20):
    """Last `n` records whose request_id starts with `prefix` (UI requests only: other lines may hold private
    Portal questions), newest first."""
    path = Path(path)
    if not path.is_file():
        return []
    needle = b'"request_id": "' + prefix.encode()
    out = []
    with open(path, "rb") as stream:
        stream.seek(0, 2)
        pos, carry, read = stream.tell(), b"", 0
        while pos > 0 and read < max_bytes and len(out) < n:
            size = min(block, pos)
            pos -= size
            stream.seek(pos)
            data = stream.read(size) + carry
            read += size
            lines = data.split(b"\n")
            carry = lines[0] if pos > 0 else b""
            for line in reversed(lines[1:] if pos > 0 else lines):
                if needle in line:
                    record = _parse(line)
                    if record is not None:
                        out.append(record)
                        if len(out) >= n:
                            break
    return out


def _parse(line):
    try:
        return json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None


def _matches(record, request_id, log_id):
    return (request_id and record.get("request_id") == request_id) or (log_id and record.get("log_id") == log_id)


def is_ui_record(record):
    return str((record or {}).get("request_id") or "").startswith(UI_REQUEST_PREFIX)


# --------------------------------------------------------------------------- status

def classify(response, record, exception=None):
    """("kind", "label", "detail") - kind is one of answer / abstain / search_error / generation_error /
    internal_error / index_missing (WP7 4: required feature 3 keeps these apart)."""
    if exception is not None:
        if isinstance(exception, FileNotFoundError):
            return "index_missing", "색인 없음", "data/.indexes/jb 색인이 없습니다 (사람이 빌드)."
        return "internal_error", "내부 오류", type(exception).__name__
    record = record or {}
    kind = record.get("answer_kind")
    embedding = record.get("embedding") or {}
    if kind == "error" or record.get("abstain_reason") == "internal_error":
        return "internal_error", "내부 오류", record.get("internal_error") or ""
    if record.get("generation_error") or kind == "guide_after_generation_error":
        return "generation_error", "생성 오류", record.get("generation_error") or kind
    if embedding.get("fallback") or embedding.get("ok") is False:
        return ("search_error", "검색 오류",
                f"질문 임베딩 실패 → {embedding.get('fallback') or 'fallback 없음'}: {embedding.get('error') or ''}")
    if (response or {}).get("abstained"):
        reason = record.get("abstain_reason")
        return "abstain", "근거 부족(보류)", ABSTAIN_REASONS.get(reason, reason or "")
    return "answer", "정상 답변", kind or ""


# --------------------------------------------------------------------------- evidence

def load_sources():
    """{document_id: source_url} from data/sources.csv (all rows) with chunk.SOURCES as fallback."""
    urls = {}
    try:
        from pipelines.jb import chunk
        urls.update({doc: meta.get("source_url") for doc, meta in chunk.SOURCES.items()})
    except Exception:  # noqa: BLE001
        pass
    if SOURCES_CSV.is_file():
        with open(SOURCES_CSV, encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("document_id") and row.get("source_url"):
                    urls[row["document_id"]] = row["source_url"]
    return urls


def evidence_rows(response, record, parents, labels, sources):
    """One dict per response evidence item: document, title, PDF page, section path, source_url (#page=N)."""
    logged = (record or {}).get("evidence") or []
    rows = []
    for pos, item in enumerate((response or {}).get("evidence") or [], 1):
        log_item = logged[pos - 1] if pos - 1 < len(logged) else {}
        pid = log_item.get("parent_chunk_id")
        parent = parents.get(pid) or {}
        doc, page = item.get("document_id"), item.get("pdf_page")
        url = sources.get(doc)
        rows.append({
            "#": pos,
            "문서": f"{labels.get(doc, '')} ({doc})" if labels.get(doc) else doc,
            "제목": parent.get("title") or "",
            "PDF 쪽": page,
            "절 경로": " > ".join(parent.get("section_path") or []),
            "parent_chunk_id": pid or "",
            "source_url": f"{url}#page={page}" if url else "",
        })
    return rows


def stage_rows(record, name, n=10):
    """Top `n` of record["stages"][name] with the Hybrid BM25 / Vector components when present."""
    stage = ((record or {}).get("stages") or {}).get(name) or []
    comps = {c.get("chunk_id"): c for c in (record or {}).get("hybrid_components") or []}
    rows = []
    for item in stage[:n]:
        comp = comps.get(item.get("chunk_id")) or {}
        row = {"rank": item.get("rank"), "chunk_id": item.get("chunk_id"), "score": item.get("score")}
        if name == "hybrid" and comp:
            row.update({"bm25_rank": comp.get("bm25_rank"), "vector_rank": comp.get("vector_rank"),
                        "vector_score": comp.get("vector_score")})
        rows.append(row)
    return rows


def assist_paths(record):
    """{path: (used, detail)} for router / ask_slots / followup / procedure_head (WP7 2)."""
    record = record or {}
    assist = record.get("assist") or {}
    router = record.get("router") or {}
    ask = assist.get("ask_slots") or ((record.get("llm_k") or {}).get("ask_slots"))
    followup = record.get("followup")
    neighbor = json.dumps(record.get("neighbor") or {}, ensure_ascii=False)
    return {
        "router": (bool(router.get("routes")) or "router" in assist, router or None),
        "ask_slots": (bool(ask) and bool((ask or {}).get("added", ask)), ask),
        "followup": ("followup" in assist, followup),
        "procedure_head": ("procedure_head" in neighbor, record.get("neighbor")),
    }


# --------------------------------------------------------------------------- config

def mask_secrets(value, name=""):
    """Copy of `value` with secret-looking names / values replaced (API keys never reach the screen)."""
    if isinstance(value, dict):
        return {k: ("***" if SECRET_NAME.search(str(k)) and not isinstance(v, (dict, list, bool)) and v
                    else mask_secrets(v, k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_secrets(v, name) for v in value]
    if isinstance(value, str):
        return SECRET_VALUE.sub("***", value)
    return value


def env_applied_rows(env_applied, env_switches):
    """ENV_APPLIED as table rows: env name, DEFAULTS key, value used."""
    rows = []
    for name, value in (env_applied or {}).items():
        key = (env_switches.get(name) or (None,))[0] if name in env_switches else (
            "llm_log" if name == "DH_LLM_LOG" else "")
        rows.append({"env": name, "DEFAULTS 키": key,
                     "적용 값": json.dumps(mask_secrets(value), ensure_ascii=False)})
    return rows


def parse_override(text, defaults):
    """(override dict, error message). Top-level DEFAULTS keys only; import-time keys are refused."""
    text = (text or "").strip()
    if not text:
        return {}, None
    try:
        data = json.loads(text)
    except ValueError as error:
        return None, f"JSON 형식 오류: {error}"
    if not isinstance(data, dict):
        return None, "JSON 객체({...})여야 합니다."
    unknown = [k for k in data if k not in defaults]
    if unknown:
        return None, f"DEFAULTS에 없는 키: {unknown}"
    fixed = [k for k in data if k in IMPORT_TIME_KEYS]
    if fixed:
        return None, f"import 시 상수로 복사되는 키라 세션 override로 바꿀 수 없음: {fixed}"
    return data, None


class session_defaults:
    """Context manager: DEFAULTS updated with `override` for one answer() call, restored afterwards (in this
    Streamlit process only; the 8001 submission server is a different process and is never touched)."""

    def __init__(self, defaults, override):
        self.defaults, self.override, self.saved = defaults, override or {}, None

    def __enter__(self):
        _DEFAULTS_LOCK.acquire()
        self.saved = copy.deepcopy(self.defaults)
        self.defaults.update(copy.deepcopy(self.override))
        return self.defaults

    def __exit__(self, *exc):
        self.defaults.clear()
        self.defaults.update(self.saved)
        _DEFAULTS_LOCK.release()
        return False


class capture_llm_parents:
    """Records the parent ids of every build_messages() call during one answer() (the list sent to the LLM is
    not in retrieval.jsonl). Wraps the module attribute for the call only; answer() itself is unchanged."""

    def __init__(self, module):
        self.module, self.calls, self.original = module, [], None

    def __enter__(self):
        self.original = self.module.build_messages
        original, calls = self.original, self.calls

        def wrapped(question, evidence, *args, **kwargs):
            calls.append([{"parent_chunk_id": e.get("parent_chunk_id"), "document_id": e.get("document_id"),
                           "pdf_page": e.get("pdf_page")} for e in evidence])
            return original(question, evidence, *args, **kwargs)

        self.module.build_messages = wrapped
        return self.calls

    def __exit__(self, *exc):
        self.module.build_messages = self.original
        return False


# --------------------------------------------------------------------------- question sets

def load_question_set(label):
    """Rows of an allowed question set; ValueError for anything else (Portal / day1 / D4 files)."""
    path = QUESTION_SETS.get(label)
    if path is None or path.resolve() not in ALLOWED_SET_FILES:
        raise ValueError("허용되지 않은 질문셋입니다 (dev 10문항, expected-100만 허용).")
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows.append({k: row.get(k) for k in ("id", "question", "models", "answerable", "gold", "type",
                                                  "structure", "answer_hint")})
    return rows
