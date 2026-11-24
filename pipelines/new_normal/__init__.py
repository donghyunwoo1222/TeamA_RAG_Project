"""new_normal: route each question to sa (manuals) or dhs (quick setup guides).

Two-run comparison on eval/brother10-public-v2-answer-key-review.jsonl
(eval/2026-11-24-answer-key-review-3pipelines-run2.md): sa scored highest on the manual questions
(DEV 96.5, D1 98.3) and dhs on the quick setup guide questions (QSG 96.5 vs sa 83.0). This pipeline
keeps both untouched and only chooses which one answers:

    QSG question  -> dhs.answer()   (README setup: official / hybrid / rows / supplement off)
    otherwise     -> sa.answer()    (pipelines/sa/.env, dataset v2)

A question is a QSG question when QSG_KEYWORDS matches it, or when sa's local BM25 (no API call)
ranks a QSG page first. If the chosen pipeline raises, the other one answers. The response is the
chosen pipeline's response unchanged (same Team Agent API fields, usage of the calls actually made);
the route is logged to data/.logs/new_normal/route.jsonl, never added to the response.

Settings (environment wins; applied only while sa / dhs run, see scoped_env; nothing is printed):
    NEW_NORMAL_ROUTE   auto (default) | sa | dhs     force one pipeline for every question
    DH_MODE / DH_QSG_MODE / DH_MANUAL_TABLES / DH_SEARCH_SUPPLEMENT
                       default to the dhs README setup when unset
    SA_DATASET_VERSION forced to v2 (the QSG documents exist only in the v2 index)
    OPENAI_API_KEY     from the environment, else the project-root .env (dhs reads no .env file)
"""

import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = ROOT / "data" / ".logs" / "new_normal" / "route.jsonl"
ROUTES = ("auto", "sa", "dhs")

DHS_DEFAULTS = {
    "DH_MODE": "official",
    "DH_QSG_MODE": "hybrid",
    "DH_MANUAL_TABLES": "rows",
    "DH_SEARCH_SUPPLEMENT": "off",
}

# Words of first-time setup that the quick setup guides cover. Checked on the v2 answer key (10/10 QSG
# questions, 0 false routes) and pipelines/jb/artifacts/qsg/qsg_eval.jsonl; a wrong route is not fatal
# because both pipelines index all four documents.
QSG_KEYWORDS = re.compile(
    r"빠른\s*설정\s*가이드|퀵\s*가이드|처음\s*(?:설치|설정)|초기\s*(?:설치|설정|잉크|청소|사용\s*언어)|"
    r"설치\s*(?:할|하는|시|중)|포장|보호\s*(?:테이프|필름)|잉크\s*탱크.{0,12}채우|전화선|인쇄\s*정렬|"
    r"간편\s*설정|펌웨어\s*업데이트\s*알림|(?:화면|LCD|사용)\s*언어|수동\s*(?:으로\s*)?무선\s*설정"
)
QSG_PREFIX = "QSG-"


def root_api_key():
    """OPENAI_API_KEY from the project-root .env (value never printed); "" when absent."""
    path = ROOT / ".env"
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() == "OPENAI_API_KEY":
            return value.strip().strip("\"'")
    return ""


@contextmanager
def scoped_env(values):
    """Set `values` in os.environ only while the block runs, then restore. The settings are applied per
    call, not at import, so other pipelines in the same process (dh reads the same DH_* names) never
    see them."""
    saved = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def sa_env():
    return {"SA_DATASET_VERSION": "v2"}


def dhs_env():
    values = {name: os.environ.get(name) or default for name, default in DHS_DEFAULTS.items()}
    if not os.environ.get("OPENAI_API_KEY"):
        key = root_api_key()
        if key:
            values["OPENAI_API_KEY"] = key
    return values


ENVS = {"sa": sa_env, "dhs": dhs_env}

from pipelines import dhs, sa  # noqa: E402


def route_setting():
    value = os.environ.get("NEW_NORMAL_ROUTE", "auto").strip().lower()
    if value not in ROUTES:
        raise ValueError(f"NEW_NORMAL_ROUTE must be one of {ROUTES}")
    return value


def bm25_top_document(question):
    """Document id of sa's BM25 top page (local index, no API call); None when the search fails."""
    try:
        with scoped_env(sa_env()):
            results = sa.search(question, retriever="bm25", limit=1)
    except Exception:  # noqa: BLE001  routing must never fail the question
        return None
    return results[0]["document_id"] if results else None


def choose(question):
    """("dhs" | "sa", reason)."""
    setting = route_setting()
    if setting != "auto":
        return setting, "forced"
    if QSG_KEYWORDS.search(question):
        return "dhs", "keyword"
    top = bm25_top_document(question)
    if top and top.startswith(QSG_PREFIX):
        return "dhs", "bm25_top1"
    return "sa", "default"


PIPELINES = {"sa": lambda: sa, "dhs": lambda: dhs}


def write_log(record):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def call(name, question):
    with scoped_env(ENVS[name]()):
        return PIPELINES[name]().answer(question)


def answer(question):
    started = time.perf_counter()
    target, reason = choose(question)
    record = {"ts": datetime.now().isoformat(timespec="milliseconds"), "question": question,
              "route": target, "reason": reason}
    try:
        response = call(target, question)
    except Exception as error:  # noqa: BLE001  the other pipeline answers instead
        fallback = "sa" if target == "dhs" else "dhs"
        record.update({"error": f"{type(error).__name__}: {str(error)[:200]}", "fallback": fallback})
        response = call(fallback, question)
        record["route"] = fallback
    record["seconds"] = round(time.perf_counter() - started, 3)
    record["abstained"] = response.get("abstained")
    write_log(record)
    return response


def build_index(data_dir):
    """Build both indexes: sa v2 pages (BM25, no API) and dhs (official vectors reuse the cache)."""
    data_dir = Path(data_dir)
    print("new_normal: building sa (dataset v2)")
    with scoped_env(sa_env()):
        sa.build_index(data_dir)
    env = dhs_env()
    print("new_normal: building dhs ({})".format(", ".join(f"{name}={env[name]}" for name in DHS_DEFAULTS)))
    with scoped_env(env):
        dhs.build_index(data_dir)
