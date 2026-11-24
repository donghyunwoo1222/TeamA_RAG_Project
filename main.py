import argparse
import json
import math
import sys
from importlib import import_module
from pathlib import Path
from time import perf_counter


DATA_DIR = Path(__file__).resolve().parent / "data"


def question_text(question):
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a non-empty string")
    return question.strip()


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
            result = answer(question)
            elapsed = perf_counter() - start
            latencies.append(elapsed)
            print(json.dumps({"id": row.get("id", line_number), "latency_seconds": elapsed, **result}, ensure_ascii=False))
    if not latencies:
        raise ValueError(f"{path}: no questions found")
    p95 = sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
    print(f"{len(latencies)} questions, P95 {p95:.3f}s", file=sys.stderr)


def serve(answer, host, port):
    import uvicorn
    from fastapi import FastAPI, HTTPException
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
    def invoke(request: InvokeRequest):
        try:
            question = question_text(request.question)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        try:
            response = JSONResponse(answer(question))
        except FileNotFoundError as exc:
            raise HTTPException(503, "Build the pipeline index before invoking the agent") from exc
        if len(response.body) > 64_000:
            raise HTTPException(500, "Pipeline response exceeds 64 KB")
        return response

    uvicorn.run(app, host=host, port=port)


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
        if args.build:
            pipeline.build_index(DATA_DIR)
        elif args.question is not None:
            print(json.dumps(pipeline.answer(question_text(args.question)), ensure_ascii=False, indent=2))
        elif args.eval is not None:
            evaluate(pipeline.answer, args.eval)
        else:
            serve(pipeline.answer, args.host, args.port)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
