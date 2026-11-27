import argparse
import inspect
import json
import math
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from importlib import import_module
from pathlib import Path
from time import perf_counter


DATA_DIR = Path(__file__).resolve().parent / "data"
LOG_DIR = DATA_DIR / ".logs"
KST = timezone(timedelta(hours=9))
_LOG_LOCK = threading.Lock()


def question_text(question):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    return question.strip()


def log_path(pipeline, now=None):
    """data/.logs/<pipeline>/invoke-YYYYMMDD.jsonl (KST date): one file per pipeline and day."""
    now = now or datetime.now(KST)
    return LOG_DIR / pipeline / f"invoke-{now:%Y%m%d}.jsonl"


def write_log(pipeline, record):
    """Append one JSON line. Never raises: a log failure must not fail the answer. Only the question, the
    response and request metadata are written (no headers, keys or tokens)."""
    try:
        path = log_path(pipeline)
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        with _LOG_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(line)
    except Exception as exc:  # noqa: BLE001
        print(f"warning: could not write the {pipeline} invoke log: {type(exc).__name__}", file=sys.stderr)


def logged_answer(answer, pipeline, mode):
    """Wrap a pipeline's answer() so every call (serve / question / eval) is logged with its response."""

    def call(question, request_id=None, client=None):
        started = perf_counter()
        record = {"ts": datetime.now(KST).isoformat(timespec="milliseconds"), "pipeline": pipeline,
                  "mode": mode, "request_id": request_id, "client": client, "question": question}
        try:
            # pass the request / question id on when the pipeline takes it (jb: retrieval log request_id and the
            # DH_LLM_LOG=full trace_id that eval/dhs_v2/llm_inputs.py joins on; it was dropped here before 11/27)
            if request_id is not None and "request_id" in inspect.signature(answer).parameters:
                response = answer(question, request_id=request_id)
            else:
                response = answer(question)
        except Exception as exc:
            record.update({"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:300]}",
                           "seconds": round(perf_counter() - started, 3)})
            write_log(pipeline, record)
            raise
        body = json.dumps(response, ensure_ascii=False, default=str)
        record.update({"status": "ok", "seconds": round(perf_counter() - started, 3),
                       "response_bytes": len(body.encode("utf-8")), "response": response})
        write_log(pipeline, record)
        return response

    return call


def evaluate(answer, path):
    latencies = []
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                question = question_text(row["question"])
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"{path}:{line_number}: invalid question record ({exc})") from exc
            start = perf_counter()
            result = answer(question, request_id=row.get("id"))
            elapsed = perf_counter() - start
            # DH_LLM_LOG=full (eval only, never the server): usage.trace_id = question id so that
            # eval/dhs_v2/llm_inputs.py can join the jb trace rows (data/.logs/jb/trace-*.jsonl).
            usage = result.get("usage") if isinstance(result, dict) else None
            if (isinstance(usage, dict) and "trace_id" not in usage and row.get("id") is not None
                    and os.getenv("DH_LLM_LOG", "").strip().lower() == "full"):
                result = {**result, "usage": {**usage, "trace_id": row.get("id")}}
            latencies.append(elapsed)
            print(json.dumps({"id": row.get("id", line_number), "latency_seconds": elapsed, **result}, ensure_ascii=False))
    if not latencies:
        raise ValueError(f"{path}: no questions found")
    p95 = sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
    print(f"{len(latencies)} questions, P95 {p95:.3f}s", file=sys.stderr)


def create_app(answer):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel

    class InvokeRequest(BaseModel):
        question: str
        request_id: str | None = None

    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/agent/invoke")
    def invoke(request: InvokeRequest, http_request: Request):
        try:
            question = question_text(request.question)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        client = http_request.client.host if http_request.client else None
        try:
            response = JSONResponse(answer(question, request_id=request.request_id, client=client))
        except FileNotFoundError as exc:
            raise HTTPException(503, "Build the pipeline index before invoking the agent") from exc
        if len(response.body) > 64_000:
            raise HTTPException(500, "Pipeline response exceeds 64 KB")
        return response

    return app


def serve(answer, host, port):
    import uvicorn

    uvicorn.run(create_app(answer), host=host, port=port)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Run a Brother RAG pipeline")
    parser.add_argument("--pipeline", required=True, choices=("sa", "dh", "jb", "dhs", "new_normal"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--question")
    mode.add_argument("--eval", type=Path)
    mode.add_argument("--serve", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()

    module_name = f"pipelines.{args.pipeline}"
    try:
        pipeline = import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name not in ("pipelines", module_name):
            raise
        parser.error(f"{args.pipeline} is not implemented yet")

    try:
        # Pipelines that expose startup_report() validate their settings before any work.
        if report := getattr(pipeline, "startup_report", None):
            print(report(), file=sys.stderr)
        if args.build:
            pipeline.build_index(DATA_DIR)
        elif args.question is not None:
            answer = logged_answer(pipeline.answer, args.pipeline, "question")
            print(json.dumps(answer(question_text(args.question)), ensure_ascii=False, indent=2))
        elif args.eval is not None:
            evaluate(logged_answer(pipeline.answer, args.pipeline, "eval"), args.eval)
        else:
            serve(logged_answer(pipeline.answer, args.pipeline, "serve"), args.host, args.port)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
