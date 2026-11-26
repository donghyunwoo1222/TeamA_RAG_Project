"""Per-question log of every OpenAI call dhs makes (DH_LLM_LOG=off|meta|full).

One JSON line per answer() in data/.logs/dhs/llm-YYYYMMDD.jsonl:
- meta: settings, each call's kind, model, parameters, timing, token usage and payload sizes,
  the internal validation events and the final abstained/evidence.
- full: additionally the instructions and input sent, and the raw model output before validation.
API keys and request headers are never written. A logging failure never fails the answer.
"""

import json
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter

from .settings import effective_settings, get_setting


LOG_DIR = Path(__file__).resolve().parents[2] / "data" / ".logs" / "dhs"
KST = timezone(timedelta(hours=9))
CURRENT = ContextVar("dhs_llm_trace", default=None)
_LOCK = threading.Lock()


def log_level():
    return get_setting("DH_LLM_LOG", "meta")


def log_path(now=None):
    now = now or datetime.now(KST)
    return LOG_DIR / f"llm-{now:%Y%m%d}.jsonl"


def _write(record):
    try:
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        path = log_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(line)
    except Exception:  # noqa: BLE001
        pass


def _now():
    return datetime.now(KST).isoformat(timespec="milliseconds")


def _usage(usage):
    if usage is None:
        return None
    result = {}
    for field in ("input_tokens", "output_tokens", "total_tokens", "prompt_tokens"):
        value = getattr(usage, field, None)
        if value is not None:
            result[field] = value
    cached = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", None)
    reasoning = getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None)
    if cached is not None:
        result["cached_tokens"] = cached
    if reasoning is not None:
        result["reasoning_tokens"] = reasoning
    return result


def _decoded(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


class Trace:
    def __init__(self, question, level):
        self.id = f"t-{uuid.uuid4().hex[:16]}"
        self.question = question
        self.level = level
        self.calls = []
        self.events = []
        self.result = None

    def add(self, call):
        call["seq"] = len(self.calls) + 1
        self.calls.append(call)

    def llm_usage(self):
        """Token totals of every Responses call, including optional ones such as query rewrite."""
        totals = {"calls": 0, "input_tokens": 0, "output_tokens": 0}
        by_kind = {}
        for call in self.calls:
            usage = call.get("usage") or {}
            if call["kind"] == "embedding" or "input_tokens" not in usage:
                continue
            totals["calls"] += 1
            totals["input_tokens"] += usage["input_tokens"]
            totals["output_tokens"] += usage.get("output_tokens", 0)
            kind = by_kind.setdefault(call["kind"], {"input_tokens": 0, "output_tokens": 0})
            kind["input_tokens"] += usage["input_tokens"]
            kind["output_tokens"] += usage.get("output_tokens", 0)
        totals["by_kind"] = by_kind
        return totals

    def finish(self, result):
        """Link the response to this trace and expose the full LLM cost next to the answer usage."""
        self.result = result
        usage = result.get("usage")
        if isinstance(usage, dict):
            usage["trace_id"] = self.id
            usage["llm_calls"] = self.llm_usage()
        return result

    def record(self, error=None):
        result = self.result or {}
        record = {
            "ts": _now(),
            "trace_id": self.id,
            "level": self.level,
            "question": self.question,
            "settings": effective_settings(),
            "calls": self.calls,
            "events": self.events,
            "result": {
                "abstained": result.get("abstained"),
                "evidence": result.get("evidence"),
                "retrieved_chunk_ids": result.get("retrieved_chunk_ids"),
            },
        }
        if self.level == "full":
            record["result"]["answer"] = result.get("answer")
        if error is not None:
            record["error"] = f"{type(error).__name__}: {str(error)[:300]}"
        return record


@contextmanager
def trace(question):
    level = log_level()
    if level == "off":
        yield None
        return
    current = Trace(question, level)
    token = CURRENT.set(current)
    try:
        yield current
    except Exception as exc:
        _write(current.record(exc))
        raise
    else:
        _write(current.record())
    finally:
        CURRENT.reset(token)


def _call_record(kind, kwargs, started):
    params = {key: kwargs[key] for key in ("max_output_tokens", "reasoning", "timeout", "store") if key in kwargs}
    fmt = kwargs.get("text", {}).get("format", {})
    if fmt.get("name"):
        params["schema"] = fmt["name"]
    return {"kind": kind, "model": kwargs.get("model"), "params": params,
            "seconds": round(perf_counter() - started, 3)}


def responses_create(client, kind, **kwargs):
    """client.responses.create with the call added to the current trace."""
    current = CURRENT.get()
    started = perf_counter()
    try:
        response = client.responses.create(**kwargs)
    except Exception as exc:
        if current is not None:
            call = _call_record(kind, kwargs, started)
            call.update(status="error", error=f"{type(exc).__name__}: {str(exc)[:300]}")
            if current.level == "full":
                call["request"] = {"instructions": kwargs.get("instructions"), "input": _decoded(kwargs.get("input"))}
            current.add(call)
        raise
    if current is not None:
        call = _call_record(kind, kwargs, started)
        output_text = getattr(response, "output_text", None)
        call.update(status=getattr(response, "status", None), response_model=getattr(response, "model", None),
                    usage=_usage(getattr(response, "usage", None)),
                    request_chars=len(kwargs.get("instructions") or "") + len(kwargs.get("input") or ""),
                    response_chars=len(output_text or ""))
        if current.level == "full":
            call["request"] = {"instructions": kwargs.get("instructions"), "input": _decoded(kwargs.get("input"))}
            call["response"] = {"output_text": _decoded(output_text)}
        current.add(call)
    return response


def embeddings_create(client, **kwargs):
    """client.embeddings.create; logs inputs (never vectors). Calls outside a question get a meta line."""
    current = CURRENT.get()
    started = perf_counter()
    texts = kwargs.get("input") or []
    response = client.embeddings.create(**kwargs)
    if current is None and log_level() == "off":
        return response
    call = _call_record("embedding", kwargs, started)
    call.update(status="completed", count=len(texts), usage=_usage(getattr(response, "usage", None)))
    if current is not None:
        if current.level == "full":
            call["request"] = {"input": texts}
        current.add(call)
    else:
        _write({"ts": _now(), "trace_id": None, "level": "meta", "calls": [call]})
    return response
