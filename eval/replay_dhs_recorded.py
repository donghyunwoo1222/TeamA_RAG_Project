"""Replay DHS provider outputs from a local JSONL file without contacting a provider."""
import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines.dhs import official


def records(path):
    for row in map(json.loads, path.read_text(encoding="utf-8-sig").splitlines()):
        if "generation_request" in row:
            yield "compound-archive", row, row["generation_request"]
        for label in ("baseline", "patched"):
            if label in row:
                for case in row[label]["evaluation"]["results"]:
                    yield label, case, case["generation_input"]


def replay(case, request):
    raw = case["provider_output"]
    if isinstance(raw, str):
        raw = json.loads(raw)
    compound = "items" in request
    requests = []
    for item in request["items"].values() if compound else (request,):
        pages = []
        for key, excerpt in item["pages"].items():
            document, page = key.rsplit("#p", 1)
            pages.append({"document_id": document, "pdf_page": int(page),
                          "text": request["source_texts"][excerpt] if compound else excerpt})
        draft = item["draft"]
        requests.append((item["question"], pages, {**(draft or {}), "abstained": not draft},
                         item.get("grounding")))

    def respond(_client, regenerated, _schema, _instructions):
        if regenerated != request:
            raise ValueError("Reconstructed input differs from the archived request")
        return raw, SimpleNamespace(model="offline-replay", usage=SimpleNamespace(
            input_tokens=0, output_tokens=0, total_tokens=0))

    events = []
    token = official.EVALUATION_EVENTS.set(events)
    try:
        with (patch.object(official, "request_answer", side_effect=respond) as stub,
              patch.object(official, "openai_client", side_effect=AssertionError("Replay is offline"))):
            if compound:
                answer = official.generate_compound(None, request["original_question"], requests, "offline-replay")
            else:
                question, pages, draft, grounding = requests[0]
                answer = official.generate(None, question, pages, draft, "offline-replay", grounding=grounding)
            if stub.call_count != 1:
                raise ValueError("Expected one recorded model response")
    finally:
        official.EVALUATION_EVENTS.reset(token)
    return {**{key: answer[key] for key in ("answer", "evidence", "abstained")}, "validation_events": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recorded", type=Path)
    args = parser.parse_args()
    for origin, case, request in records(args.recorded):
        try:
            result = replay(case, request)
        except (KeyError, TypeError, ValueError) as exc:
            result = {"error": type(exc).__name__, "detail": str(exc)}
        print(json.dumps({"id": case["id"], "origin": origin, **result}, ensure_ascii=True))


if __name__ == "__main__":
    main()
