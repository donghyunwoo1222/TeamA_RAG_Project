"""Local imitation of the Portal Preflight (docs/official-submission.md sections 5 and 6).

Checks GET /health and POST /agent/invoke (Team Agent API v2) over real HTTP, one question at a time.

Usage (repository root, after main.py --pipeline jb --build):
    .venv/Scripts/python.exe pipelines/jb/artifacts/preflight_check.py --spawn
    .venv/Scripts/python.exe pipelines/jb/artifacts/preflight_check.py --base-url http://127.0.0.1:8001
Options:
    --base-url   server address (default http://127.0.0.1:8001)
    --questions  JSONL with a "question" field per line (default eval/practice-questions.jsonl)
    --spawn      start `main.py --pipeline jb --serve --host 0.0.0.0 --port <port>` and stop it at the end
    --summary    also write the result tables to this Markdown file
Exit code 1 if any check fails.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[3]
# Manuals + quick setup guides (QSG allowed as evidence, docs/official-submission.md section 8, 11/24;
# the Dp_qsg index cites them, e.g. QSG-INKJET-CVT830 in the stage-4 Step 7 runs).
DOC_IDS = {"MAN-INKJET-CVT830", "MAN-LASER-CVL2508", "QSG-INKJET-CVT830", "QSG-LASER-CVL2480",
           "BRO-INKJET-T830", "BRO-LASER-L2805"}   # Day-5 brochures (index Dp_qsg_bro, brochure.DOCS)
HEALTH_TIMEOUT = 10.0
QUESTION_BUDGET = 60.0
MAX_BYTES = 64_000          # main.py and preflight_step3 use 64,000; stricter than 65,536
MAX_CHUNK_IDS = 20
RETRY_STATUS = {500, 502, 503, 504}
KEY_PATTERNS = [re.compile(p) for p in (
    r"sk-[A-Za-z0-9_\-]{16,}",          # OpenAI (sk-..., sk-proj-...)
    r"AIza[0-9A-Za-z_\-]{30,}",         # Google API key
    r"gh[pousr]_[A-Za-z0-9]{30,}",      # GitHub token
    r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}",
)]
CHECKS = ["http", "json_utf8", "size", "no_redirect", "answer", "evidence", "abstained",
          "chunk_ids", "usage_model", "usage_tokens", "no_secret", "time"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                     # surface 3xx as HTTPError instead of following it


OPENER = urllib.request.build_opener(NoRedirect)


def http(method, url, body=None, timeout=QUESTION_BUDGET):
    """Return (status, headers, raw bytes); raises URLError/TimeoutError on connection problems."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with OPENER.open(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read() or b""


def wait_health(base_url, total_wait):
    """Poll /health until it answers (used after --spawn); returns True once reachable."""
    deadline = time.monotonic() + total_wait
    while time.monotonic() < deadline:
        try:
            http("GET", base_url + "/health", timeout=2)
            return True
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            time.sleep(1)
    return False


def check_health(base_url):
    start = time.monotonic()
    try:
        status, _, raw = http("GET", base_url + "/health", timeout=HEALTH_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        return False, f"health 연결 실패: {exc}", time.monotonic() - start
    seconds = time.monotonic() - start
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = None
    if status != 200:
        return False, f"health HTTP {status}", seconds
    if body != {"status": "ok"}:
        return False, f"health 본문 {raw[:100]!r}", seconds
    if seconds > HEALTH_TIMEOUT:
        return False, f"health {seconds:.1f}s > 10s", seconds
    return True, "", seconds


def invoke(base_url, question):
    """POST once, retrying once inside the same 60 s on connection failure or 5xx (Portal rule)."""
    payload = {"question": question, "request_id": str(uuid.uuid4())}
    start = time.monotonic()
    attempts, result, error = 0, None, None
    while attempts < 2:
        attempts += 1
        remaining = QUESTION_BUDGET - (time.monotonic() - start)
        if remaining <= 0:
            break
        try:
            result, error = http("POST", base_url + "/agent/invoke", payload, timeout=remaining), None
        except Exception as exc:  # noqa: BLE001 - connection failure / timeout
            result, error = None, f"{type(exc).__name__}: {exc}"
            continue
        if result[0] not in RETRY_STATUS:
            break
    return result, error, time.monotonic() - start, attempts


def is_int(value):
    return type(value) is int


def check_response(status, headers, raw, seconds):
    """Return {check: reason or ''} for every name in CHECKS."""
    fail = {name: "" for name in CHECKS}
    if 300 <= status < 400:
        fail["no_redirect"] = f"리다이렉트 {status} → {headers.get('Location') or headers.get('location')}"
    if status != 200:
        fail["http"] = f"HTTP {status}"
    if len(raw) > MAX_BYTES:
        fail["size"] = f"{len(raw):,} bytes > {MAX_BYTES:,}"
    if seconds > QUESTION_BUDGET:
        fail["time"] = f"{seconds:.1f}s > 60s"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", "replace")
        fail["json_utf8"] = "UTF-8 아님"
    for pattern in KEY_PATTERNS:
        if pattern.search(text):
            fail["no_secret"] = f"키 모양 문자열 ({pattern.pattern[:12]}...)"
            break
    secret = os.environ.get("OPENAI_API_KEY")
    if secret and len(secret) >= 8 and secret in text:
        fail["no_secret"] = "OPENAI_API_KEY 값이 응답에 포함"
    content_type = headers.get("Content-Type") or headers.get("content-type") or ""
    if "json" not in content_type.lower() and not fail["json_utf8"]:
        fail["json_utf8"] = f"Content-Type {content_type!r}"
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = None
    if not isinstance(body, dict):
        fail["json_utf8"] = fail["json_utf8"] or "JSON 객체 아님"
        for name in ("answer", "evidence", "abstained", "chunk_ids", "usage_model", "usage_tokens"):
            fail[name] = "본문 없음"
        return fail, body

    answer = body.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        fail["answer"] = "answer 누락/빈 값/문자열 아님"

    evidence = body.get("evidence")
    if not isinstance(evidence, list):
        fail["evidence"] = "evidence 누락/배열 아님"
    else:
        for i, item in enumerate(evidence):
            if not isinstance(item, dict):
                fail["evidence"] = f"evidence[{i}] 객체 아님"
                break
            if item.get("document_id") not in DOC_IDS:
                fail["evidence"] = f"evidence[{i}].document_id {item.get('document_id')!r}"
                break
            page = item.get("pdf_page")
            if page is not None and not (is_int(page) and page >= 1):
                fail["evidence"] = f"evidence[{i}].pdf_page {page!r}"
                break

    if not isinstance(body.get("abstained"), bool):
        fail["abstained"] = f"abstained {body.get('abstained')!r}"

    chunk_ids = body.get("retrieved_chunk_ids")
    if chunk_ids is not None and (not isinstance(chunk_ids, list) or len(chunk_ids) > MAX_CHUNK_IDS):
        fail["chunk_ids"] = f"retrieved_chunk_ids {len(chunk_ids) if isinstance(chunk_ids, list) else type(chunk_ids).__name__}"

    usage = body.get("usage")
    if not isinstance(usage, dict):
        fail["usage_model"] = fail["usage_tokens"] = "usage 누락"
    else:
        problems = []
        if usage.get("model") != "gpt-6-luna":
            problems.append(f"model {usage.get('model')!r}")
        if usage.get("embedding_model") != "text-embedding-3-small":
            problems.append(f"embedding_model {usage.get('embedding_model')!r}")
        if "cache_hit" in usage and not isinstance(usage["cache_hit"], bool):
            problems.append(f"cache_hit {usage['cache_hit']!r}")
        fail["usage_model"] = ", ".join(problems)
        tokens = [usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")]
        if not all(is_int(t) and t >= 0 for t in tokens):
            fail["usage_tokens"] = f"토큰 비정수/음수/누락 {tokens}"
        elif tokens[2] != tokens[0] + tokens[1]:
            fail["usage_tokens"] = f"total {tokens[2]} != {tokens[0]}+{tokens[1]}"
        elif usage.get("cache_hit") is True and tokens[2] != 0:
            fail["usage_tokens"] = "cache_hit true인데 토큰 > 0"
    return fail, body


def p95(values):
    values = sorted(values)
    return values[math.ceil(0.95 * len(values)) - 1] if values else 0.0


def read_questions(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    return [(row.get("id") or f"#{i + 1}", row["question"]) for i, row in enumerate(rows)]


def run(base_url, questions):
    lines, all_pass = [], True
    ok, reason, health_s = check_health(base_url)
    all_pass &= ok
    lines += ["## /health", "", f"- {'PASS' if ok else 'FAIL'} ({health_s:.3f}s){' — ' + reason if reason else ''}", ""]
    print(lines[2], flush=True)

    results = []
    for qid, question in questions:
        result, error, seconds, attempts = invoke(base_url, question)
        if result is None:
            fail = {name: "" for name in CHECKS}
            fail["http"] = f"연결 실패 ({error})"
            fail["time"] = f"{seconds:.1f}s" if seconds > QUESTION_BUDGET else ""
            body, size = None, 0
        else:
            status, headers, raw = result
            fail, body = check_response(status, headers, raw, seconds)
            size = len(raw)
        reasons = [f"{k}: {v}" for k, v in fail.items() if v]
        passed = not reasons
        all_pass &= passed
        usage = (body or {}).get("usage") or {}
        row = {"id": qid, "pass": passed, "fail": fail, "reasons": reasons, "seconds": seconds, "bytes": size,
               "attempts": attempts, "abstained": (body or {}).get("abstained"),
               "evidence": len((body or {}).get("evidence") or []),
               "tokens": f"{usage.get('input_tokens')}/{usage.get('output_tokens')}/{usage.get('total_tokens')}"}
        results.append(row)
        print(f"{qid} {'PASS' if passed else 'FAIL'} {seconds:.2f}s {size:,}B tokens {row['tokens']}"
              + ("" if passed else " — " + "; ".join(reasons)), flush=True)

    lines += ["## 문항별", "", "| ID | 결과 | 시간(s) | 바이트 | 시도 | abstained | evidence | 토큰 in/out/total | 실패 사유 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {'PASS' if r['pass'] else 'FAIL'} | {r['seconds']:.2f} | {r['bytes']:,} | "
                     f"{r['attempts']} | {r['abstained']} | {r['evidence']} | {r['tokens']} | "
                     f"{'; '.join(r['reasons']) or '-'} |")
    n = len(results)
    latencies = [r["seconds"] for r in results]
    lines += ["", "## 항목별 합계", "", "| 항목 | PASS | FAIL |", "|---|---|---|"]
    for name in CHECKS:
        failed = sum(bool(r["fail"][name]) for r in results)
        lines.append(f"| {name} | {n - failed}/{n} | {failed} |")
    total_pass = sum(r["pass"] for r in results)
    lines += [f"| **문항 전체** | **{total_pass}/{n}** | **{n - total_pass}** |", "",
              f"- 지연: P95 {p95(latencies):.2f}s, 최대 {max(latencies, default=0):.2f}s, "
              f"평균 {sum(latencies) / max(1, n):.2f}s (한도 60s)",
              f"- 최대 응답 {max((r['bytes'] for r in results), default=0):,} bytes (한도 {MAX_BYTES:,})",
              f"- 최종: {'ALL PASS' if all_pass else 'FAIL 있음'}", ""]
    return all_pass, lines


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--questions", type=Path, default=ROOT / "eval" / "practice-questions.jsonl")
    parser.add_argument("--spawn", action="store_true")
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    questions = read_questions(args.questions)

    server = None
    if args.spawn:
        port = str(urlparse(base_url).port or 8001)
        server = subprocess.Popen([sys.executable, "main.py", "--pipeline", "jb", "--serve",
                                   "--host", "0.0.0.0", "--port", port], cwd=ROOT,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_health(base_url, 120):
            server.kill()
            raise SystemExit(f"server did not start on {base_url} within 120 s")
    try:
        all_pass, lines = run(base_url, questions)
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()

    header = ["# Preflight 로컬 검사 (preflight_check.py)", "",
              f"- 대상 {base_url}{' (--spawn: main.py --pipeline jb --serve --host 0.0.0.0)' if args.spawn else ''}",
              f"- 질문 `{args.questions.resolve().relative_to(ROOT) if args.questions.resolve().is_relative_to(ROOT) else args.questions}` "
              f"{len(questions)}문항, 실행 {time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
    text = "\n".join(header + lines) + "\n"
    print(text)
    if args.summary:
        args.summary.write_text(text, encoding="utf-8")
    sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
