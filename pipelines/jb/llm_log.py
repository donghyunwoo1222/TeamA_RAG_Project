"""jb LLM call log: every gpt-6-luna call made through generate.call() (rewrite, decompose, rerank, generate,
judge), with the messages sent, the raw response text and the SDK usage.

Off by default. On with jb.DEFAULTS["llm_log"] = True (read per answer() call) or JB_LLM_LOG=on in the
environment (also covers calls made outside answer(), e.g. the stage-4 judge).

File: data/.logs/jb/llm-YYYYMMDD.jsonl (KST date, ignored by Git), one line per call:
    ts, log_id (= retrieval.jsonl log_id of the same answer() call), request_id, purpose, api, model,
    max_output_tokens, reasoning_effort, schema, messages, response_text, status, attempts, latency_ms,
    usage {input_tokens, output_tokens, total_tokens}, raw_usage (SDK usage incl. reasoning / cached tokens),
    error
Writing never raises: a failed write prints one line to stderr and the call result is returned as is.

Viewer (from the project root):
    python -m pipelines.jb.llm_log --last 5                 # recent calls: purpose, tokens, latency
    python -m pipelines.jb.llm_log --log-id <id> --full     # messages and responses of one answer() call
    python -m pipelines.jb.llm_log --summary [--date 20261125]   # calls / tokens / P95 per purpose
"""

import argparse
import json
import math
import os
import re
import sys
import threading
from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[2] / "data" / ".logs" / "jb"
KST = timezone(timedelta(hours=9))
ENV_SWITCH = "JB_LLM_LOG"
# Set by jb.answer() for one question: {"log_id", "request_id", "enabled"}. Threads started for the
# rewrite / rerank / generate time limits copy the context (contextvars.copy_context().run).
CONTEXT = ContextVar("jb_llm_log_context", default=None)
SECRET = re.compile(r"(sk-[A-Za-z0-9_\-*]{4,}|Bearer\s+\S+)")
_LOCK = threading.Lock()


def full_trace():
    """DH_LLM_LOG=full (the dhs switch, 11/27): also write one trace row per question in the dhs format that
    eval/dhs_v2/llm_inputs.py reads (write_trace)."""
    return os.getenv("DH_LLM_LOG", "").strip().lower() == "full"


def trace_path(now=None):
    now = now or datetime.now(KST)
    return LOG_DIR / f"trace-{now:%Y%m%d}.jsonl"


def _cached_tokens(raw_usage):
    if not isinstance(raw_usage, dict):
        return 0
    for key in ("input_tokens_details", "prompt_tokens_details"):
        details = raw_usage.get(key)
        if isinstance(details, dict) and details.get("cached_tokens") is not None:
            return int(details["cached_tokens"])
    return 0


def write_trace(context, response=None):
    """One row of the question's calls (context["calls"], filled by record_call) to data/.logs/jb/trace-*.jsonl:
    {trace_id, log_id, calls: [{kind, request {instructions, input}, response {output_text}, usage, seconds}],
    events}. trace_id = request_id (the question id of main.py --eval) or log_id. Never raises."""
    if not context or context.get("calls") is None:
        return
    try:
        response = response or {}
        events = ["abstained" if response.get("abstained") else "answered"]
        row = {"ts": datetime.now(KST).isoformat(timespec="milliseconds"),
               "trace_id": context.get("request_id") or context.get("log_id"), "log_id": context.get("log_id"),
               "calls": context["calls"], "events": events}
        line = json.dumps(row, ensure_ascii=False, default=str) + "\n"
        path = trace_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(line)
    except Exception as failure:  # noqa: BLE001  a log failure must not fail the answer
        print(f"jb: trace not written: {type(failure).__name__}", file=sys.stderr)


def enabled():
    if os.getenv(ENV_SWITCH, "").strip().lower() in ("1", "on", "true", "yes") or full_trace():
        return True
    context = CONTEXT.get()
    return bool(context and context.get("enabled"))


def log_path(now=None):
    now = now or datetime.now(KST)
    return LOG_DIR / f"llm-{now:%Y%m%d}.jsonl"


def record_call(*, purpose, api, model, messages, max_output_tokens, reasoning_effort, schema,
                text=None, status=None, attempts=None, latency_ms=None, usage=None, raw_usage=None, error=None):
    """Append one call to today's log when logging is on. Never raises."""
    if not enabled():
        return
    try:
        context = CONTEXT.get() or {}
        total = (usage["input_tokens"] + usage["output_tokens"]) if usage else None
        record = {
            "ts": datetime.now(KST).isoformat(timespec="milliseconds"),
            "log_id": context.get("log_id"), "request_id": context.get("request_id"),
            "purpose": purpose or "other", "api": api, "model": model,
            "max_output_tokens": max_output_tokens, "reasoning_effort": reasoning_effort,
            "schema": schema[0] if schema else None,
            "messages": messages, "response_text": text, "status": status, "attempts": attempts,
            "latency_ms": latency_ms,
            "usage": {**usage, "total_tokens": total} if usage else None, "raw_usage": raw_usage,
            "error": SECRET.sub("[redacted]", f"{type(error).__name__}: {error}")[:500] if error else None,
        }
        if isinstance(context.get("calls"), list):     # DH_LLM_LOG=full: kept for write_trace()
            msgs = messages or []
            context["calls"].append({
                "kind": purpose or "other",
                "request": {"instructions": "\n\n".join(str(m.get("content", "")) for m in msgs
                                                        if isinstance(m, dict) and m.get("role") == "system"),
                            "input": "\n\n".join(str(m.get("content", "")) for m in msgs
                                                 if isinstance(m, dict) and m.get("role") != "system")},
                "response": {"output_text": text},
                "usage": {"input_tokens": (usage or {}).get("input_tokens", 0),
                          "output_tokens": (usage or {}).get("output_tokens", 0),
                          "cached_tokens": _cached_tokens(raw_usage)},
                "seconds": round(latency_ms / 1000, 3) if latency_ms else None})
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        path = log_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(line)
    except Exception as failure:  # noqa: BLE001  a log failure must not fail the call
        print(f"jb: llm log not written: {type(failure).__name__}", file=sys.stderr)


# ---------------------------------------------------------------- viewer

def read(date=None):
    path = log_path(datetime.strptime(date, "%Y%m%d")) if date else log_path()
    if not path.is_file():
        sys.exit(f"no log file: {path}")
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def tokens(row):
    usage = row.get("usage") or {}
    return usage.get("input_tokens") or 0, usage.get("output_tokens") or 0


def p95(values):
    values = sorted(values)
    return values[max(0, math.ceil(0.95 * len(values)) - 1)] if values else 0


def show_brief(rows):
    for r in rows:
        tin, tout = tokens(r)
        flag = f" ERROR {r['error']}" if r.get("error") else ("" if r.get("status") == "completed" else f" status={r.get('status')}")
        print(f"{r['ts'][11:23]} {r['purpose']:<9} in {tin:>6} out {tout:>5} {r.get('latency_ms') or 0:>8.0f} ms "
              f"log_id={r.get('log_id')}{flag}")


def show_full(rows):
    for r in rows:
        tin, tout = tokens(r)
        print(f"===== {r['ts']} {r['purpose']} ({r['model']}, {r.get('status')}, in {tin} / out {tout}, "
              f"{r.get('latency_ms')} ms)")
        for message in r.get("messages") or []:
            print(f"--- {message.get('role')}\n{message.get('content')}")
        print(f"--- response\n{r.get('response_text')}")
        if r.get("raw_usage"):
            print(f"--- raw_usage {json.dumps(r['raw_usage'], ensure_ascii=False)}")
        if r.get("error"):
            print(f"--- error {r['error']}")
        print()


def show_summary(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["purpose"]].append(r)
    print(f"{'purpose':<10}{'calls':>6}{'errors':>7}{'input':>10}{'output':>9}{'in/call':>9}{'P95 ms':>9}")
    total_in = total_out = 0
    for purpose, items in sorted(by.items()):
        tin = sum(tokens(r)[0] for r in items)
        tout = sum(tokens(r)[1] for r in items)
        total_in, total_out = total_in + tin, total_out + tout
        errors = sum(bool(r.get("error")) for r in items)
        print(f"{purpose:<10}{len(items):>6}{errors:>7}{tin:>10,}{tout:>9,}{tin / len(items):>9,.0f}"
              f"{p95([r.get('latency_ms') or 0 for r in items]):>9,.0f}")
    answers = len({r["log_id"] for r in rows if r.get("log_id")})
    print(f"total: {len(rows)} calls, input {total_in:,}, output {total_out:,} tokens; {answers} answer() calls")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="jb LLM call log viewer")
    parser.add_argument("--date", help="YYYYMMDD (default: today, KST)")
    parser.add_argument("--last", type=int, help="show the last N calls")
    parser.add_argument("--log-id", help="calls of one answer() call (retrieval.jsonl log_id)")
    parser.add_argument("--purpose", help="rewrite / decompose / rerank / generate / judge")
    parser.add_argument("--full", action="store_true", help="print messages and responses")
    parser.add_argument("--summary", action="store_true", help="calls, tokens and P95 per purpose")
    args = parser.parse_args()
    rows = read(args.date)
    if args.log_id:
        rows = [r for r in rows if r.get("log_id") == args.log_id]
    if args.purpose:
        rows = [r for r in rows if r.get("purpose") == args.purpose]
    if args.summary:
        show_summary(rows)
        return
    rows = rows[-args.last:] if args.last else rows
    (show_full if args.full else show_brief)(rows)


if __name__ == "__main__":
    main()
