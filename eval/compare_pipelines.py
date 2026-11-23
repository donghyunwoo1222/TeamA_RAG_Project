"""Run the team pipelines against one question file the way the official Runner does, then score them.

Each pipeline is served with `main.py --pipeline <name> --serve` (one at a time), called over HTTP
question by question (60 s per question, one retry on connection errors or 500/502/503/504 inside the
same 60 s), and scored with the official formula:

    score = 100 x (0.70 x Answer Accuracy + 0.30 x Evidence Accuracy)

- Format (Team Agent API v2): a question that fails the format check scores 0 for both parts.
  `usage` is reported separately because it becomes mandatory only on 11/24 09:00.
- Evidence: the first 5 evidence items contain one of the gold (document_id, pdf_page) pairs.
  Unanswerable questions count as evidence hits when the agent abstains with empty evidence.
- Answer: unanswerable questions are judged by `abstained`. An answerable question that the agent
  abstains on is wrong. Other answerable questions need a human judgment in judgments.csv
  (correct / partial / wrong); `--partial` sets the credit for "partial".

Usage (repository root):
    .venv/Scripts/python.exe eval/compare_pipelines.py --build            # build, run, score
    .venv/Scripts/python.exe eval/compare_pipelines.py                    # run and score (indexes exist)
    .venv/Scripts/python.exe eval/compare_pipelines.py --score-only data/.eval/<run>   # after filling judgments.csv

OPENAI_API_KEY is taken from the environment, or else from the repository-root .env (values are never
printed). DH_MODE defaults to "official". Results go to data/.eval/<run>/ (ignored by Git).
Hand-written notes in report.md below a line starting with "<!-- manual-analysis" survive --score-only.
"""

import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUESTIONS = ROOT / "eval" / "dev-questions.jsonl"
EVAL_DIR = ROOT / "data" / ".eval"
PIPELINES = ("sa", "dh", "jb")
DOCUMENT_IDS = {"MAN-INKJET-CVT830", "MAN-LASER-CVL2508"}
OFFICIAL_MODEL = "gpt-6-luna"
OFFICIAL_EMBEDDING = "text-embedding-3-small"
QUESTION_SECONDS = 60.0
RETRY_STATUS = {500, 502, 503, 504}
MAX_BYTES = 64_000
JUDGMENTS = ("correct", "partial", "wrong")
MANUAL_MARKER = "<!-- manual-analysis"   # report.md keeps this line and everything after it on re-score


# ---------------------------------------------------------------- inputs
def read_jsonl(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def dotenv_values(path):
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            values[key.strip()] = value
    return values


def pipeline_env():
    env = dict(os.environ)
    for key, value in dotenv_values(ROOT / ".env").items():
        env.setdefault(key, value)
    env.setdefault("DH_MODE", "official")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# ---------------------------------------------------------------- HTTP client (Runner-like)
def http(method, url, payload=None, timeout=10.0):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def wait_for_health(base, process, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return None
        start = time.perf_counter()
        try:
            status, body = http("GET", f"{base}/health", timeout=10)
            if status == 200:
                return {"status": status, "seconds": time.perf_counter() - start,
                        "body": body.decode("utf-8", "replace")}
        except (urllib.error.URLError, OSError, TimeoutError):
            pass
        time.sleep(1)
    return None


def invoke(base, question, request_id):
    """One question inside a 60 s budget, retrying once on connection errors or 5xx."""
    start = time.perf_counter()
    attempts, last = 0, {}
    while attempts < 2:
        remaining = QUESTION_SECONDS - (time.perf_counter() - start)
        if remaining <= 0:
            break
        attempts += 1
        try:
            status, body = http("POST", f"{base}/agent/invoke",
                                {"question": question, "request_id": request_id}, timeout=remaining)
            last = {"status": status, "body": body.decode("utf-8", "replace"), "bytes": len(body), "error": None}
            if status not in RETRY_STATUS:
                break
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            last = {"status": None, "body": None, "bytes": 0, "error": f"{type(exc).__name__}: {exc}"}
    last.update(attempts=attempts, seconds=time.perf_counter() - start)
    return last


# ---------------------------------------------------------------- running one pipeline
def build(name, python, env, out_dir):
    log = out_dir / f"{name}_build.log"
    print(f"[{name}] build ... (log {log.relative_to(ROOT)})", flush=True)
    start = time.perf_counter()
    with log.open("w", encoding="utf-8") as stream:
        code = subprocess.call([python, "main.py", "--pipeline", name, "--build"], cwd=ROOT, env=env,
                               stdout=stream, stderr=subprocess.STDOUT)
    print(f"[{name}] build exit {code} in {time.perf_counter() - start:.1f}s", flush=True)
    return code


def run_pipeline(name, port, questions, python, env, out_dir, run_id, startup_seconds):
    base = f"http://127.0.0.1:{port}"
    log = out_dir / f"{name}_server.log"
    print(f"[{name}] serve on {base} (log {log.relative_to(ROOT)})", flush=True)
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen([python, "main.py", "--pipeline", name, "--serve", "--host", "127.0.0.1",
                                    "--port", str(port)], cwd=ROOT, env=env, stdout=stream,
                                   stderr=subprocess.STDOUT)
        try:
            health = wait_for_health(base, process, startup_seconds)
            rows = []
            if health is None:
                print(f"[{name}] server did not become healthy; see the log", flush=True)
            else:
                print(f"[{name}] /health {health['seconds']:.2f}s", flush=True)
                for q in questions:
                    result = invoke(base, q["question"], f"{run_id}-{name}-{q['id']}")
                    rows.append({"id": q["id"], **result})
                    print(f"[{name}] {q['id']} status {result['status']} {result['seconds']:.1f}s", flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
    with (out_dir / f"{name}_responses.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    (out_dir / f"{name}_health.json").write_text(json.dumps(health, ensure_ascii=False), encoding="utf-8")
    return rows


# ---------------------------------------------------------------- checks
def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def format_problems(row):
    """API v2 format problems that fail the question (usage is checked separately)."""
    if row.get("error"):
        return [row["error"]], None
    if row.get("seconds", 0) > QUESTION_SECONDS:
        return ["over 60 s"], None
    if row.get("status") != 200:
        return [f"HTTP {row.get('status')}"], None
    if row.get("bytes", 0) > MAX_BYTES:
        return ["over 64 KB"], None
    try:
        body = json.loads(row["body"])
    except (TypeError, ValueError):
        return ["not JSON"], None
    if not isinstance(body, dict):
        return ["not a JSON object"], None
    problems = []
    if not isinstance(body.get("answer"), str) or not body["answer"].strip():
        problems.append("answer missing or empty")
    evidence = body.get("evidence")
    if not isinstance(evidence, list):
        problems.append("evidence not a list")
    else:
        for item in evidence:
            if not isinstance(item, dict) or item.get("document_id") not in DOCUMENT_IDS:
                problems.append("evidence document_id invalid")
                break
            page = item.get("pdf_page")
            if page is not None and (not is_int(page) or page < 1):
                problems.append("evidence pdf_page invalid")
                break
    if "abstained" in body and not isinstance(body["abstained"], bool):
        problems.append("abstained not boolean")
    ids = body.get("retrieved_chunk_ids")
    if ids is not None and (not isinstance(ids, list) or len(ids) > 20):
        problems.append("retrieved_chunk_ids not a list of at most 20")
    return problems, body


def usage_problems(body):
    usage = body.get("usage") if body else None
    if not isinstance(usage, dict):
        return ["usage missing"]
    problems = []
    if usage.get("model") != OFFICIAL_MODEL:
        problems.append(f"usage.model {usage.get('model')!r}")
    if usage.get("embedding_model") != OFFICIAL_EMBEDDING:
        problems.append(f"usage.embedding_model {usage.get('embedding_model')!r}")
    tokens = [usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")]
    if not all(is_int(t) and t >= 0 for t in tokens):
        problems.append("token fields missing, non-integer or negative")
    elif tokens[0] + tokens[1] != tokens[2]:
        problems.append("total_tokens != input + output")
    if "cache_hit" in usage and not isinstance(usage["cache_hit"], bool):
        problems.append("cache_hit not boolean")
    return problems


def evidence_hit(body, question):
    evidence = (body or {}).get("evidence") or []
    if not question.get("answerable", True):
        return bool(body and body.get("abstained") is True and not evidence)
    gold = {(g["document_id"], g["pdf_page"]) for g in question.get("gold", [])}
    top = {(e.get("document_id"), e.get("pdf_page")) for e in evidence[:5] if isinstance(e, dict)}
    return bool(gold & top)


def gold_coverage(body, question):
    gold = {(g["document_id"], g["pdf_page"]) for g in question.get("gold", [])}
    if not gold:
        return None
    top = {(e.get("document_id"), e.get("pdf_page")) for e in ((body or {}).get("evidence") or [])[:5]
           if isinstance(e, dict)}
    return len(gold & top) / len(gold)


# ---------------------------------------------------------------- scoring
def load_judgments(path):
    judgments = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                value = (row.get("judgment") or "").strip().lower()
                if value:
                    judgments[(row["pipeline"], row["id"])] = value
    return judgments


def auto_judgment(question, body, problems):
    """Answer judgment that needs no human, or None."""
    if problems:
        return "wrong"
    abstained = body.get("abstained") is True
    if not question.get("answerable", True):
        return "correct" if abstained else "wrong"
    if abstained:
        return "wrong"
    return None


def score(out_dir, questions, names, partial):
    judgments_path = out_dir / "judgments.csv"
    human = load_judgments(judgments_path)
    credit = {"correct": 1.0, "partial": partial, "wrong": 0.0}
    by_id = {q["id"]: q for q in questions}
    per_question, summary, template = [], [], []
    for name in names:
        path = out_dir / f"{name}_responses.jsonl"
        rows = read_jsonl(path) if path.exists() else []
        answered = {r["id"]: r for r in rows}
        stats = {"pipeline": name, "format_fail": 0, "usage_fail": 0, "evidence": 0, "answer": 0.0,
                 "judged": 0, "pending": 0, "latencies": [], "tokens": 0}
        for q in questions:
            row = answered.get(q["id"], {"error": "not run"})
            problems, body = format_problems(row)
            usage = usage_problems(body) if not problems else []
            auto = auto_judgment(q, body or {}, problems)
            judgment = auto or human.get((name, q["id"]))
            if judgment not in credit:
                judgment = None
            hit = (not problems) and evidence_hit(body, q)
            if row.get("seconds") is not None:
                stats["latencies"].append(row["seconds"])
            if body and isinstance(body.get("usage"), dict) and is_int(body["usage"].get("total_tokens")):
                stats["tokens"] += body["usage"]["total_tokens"]
            stats["format_fail"] += bool(problems)
            stats["usage_fail"] += bool(usage)
            stats["evidence"] += hit
            if judgment is None:
                stats["pending"] += 1
            else:
                stats["judged"] += 1
                stats["answer"] += credit[judgment]
            per_question.append({
                "pipeline": name, "id": q["id"], "type": q.get("type"), "answerable": q.get("answerable", True),
                "format_problems": problems, "usage_problems": usage, "evidence_hit": hit,
                "gold_coverage": None if problems else gold_coverage(body, q),
                "abstained": (body or {}).get("abstained"), "judgment": judgment, "auto": auto is not None,
                "seconds": row.get("seconds"),
                "answer": (body or {}).get("answer"),
                "evidence": [(e.get("document_id"), e.get("pdf_page")) for e in ((body or {}).get("evidence") or [])[:5]
                             if isinstance(e, dict)],
            })
            template.append({"pipeline": name, "id": q["id"],
                             "judgment": judgment or "", "auto": "yes" if auto else ""})
        n = len(questions)
        lat = sorted(stats["latencies"])
        stats["p95"] = lat[math.ceil(0.95 * len(lat)) - 1] if lat else None
        stats["evidence_acc"] = stats["evidence"] / n
        stats["answer_acc"] = stats["answer"] / n
        stats["score"] = 100 * (0.70 * stats["answer_acc"] + 0.30 * stats["evidence_acc"])
        # Pending judgments counted as correct give the upper bound.
        stats["score_max"] = 100 * (0.70 * (stats["answer"] + stats["pending"]) / n + 0.30 * stats["evidence_acc"])
        summary.append(stats)

    if not judgments_path.exists():
        with judgments_path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["pipeline", "id", "judgment", "auto"])
            writer.writeheader()
            writer.writerows(template)
    with (out_dir / "per_question.jsonl").open("w", encoding="utf-8") as stream:
        for row in per_question:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_report(out_dir, questions, by_id, names, summary, per_question, partial)
    return summary


def write_report(out_dir, questions, by_id, names, summary, per_question, partial):
    lines = [f"# 파이프라인 비교: {out_dir.name}", "",
             f"- 질문: {len(questions)}개 (답 있음 {sum(q.get('answerable', True) for q in questions)})",
             f"- 점수 = 100 × (0.70 × Answer + 0.30 × Evidence). partial = {partial}점",
             "- 형식 실패 문항은 Answer·Evidence 모두 0. usage는 11/24 09:00부터 필수라 따로 셉니다.",
             "- 판정 대기 문항은 Answer 0으로 계산하고, 모두 맞았다고 볼 때의 상한을 같이 적습니다.", "",
             "## 요약", "",
             "| 파이프라인 | 점수 (상한) | Answer | Evidence | 형식 실패 | usage 실패 | 판정 대기 | P95 s | 토큰 합 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        p95 = f"{s['p95']:.1f}" if s["p95"] is not None else "-"
        lines.append(f"| {s['pipeline']} | {s['score']:.1f} ({s['score_max']:.1f}) | {s['answer_acc']:.2f} | "
                     f"{s['evidence_acc']:.2f} | {s['format_fail']} | {s['usage_fail']} | {s['pending']} | "
                     f"{p95} | {s['tokens']:,} |")
    lines += ["", "## 문항별", "",
              "판정: ✓ correct, △ partial, ✗ wrong, ? 대기. E = 근거 적중. 괄호는 지연 초.", "",
              "| 질문 | 유형 | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    cell = {(r["pipeline"], r["id"]): r for r in per_question}
    mark = {"correct": "✓", "partial": "△", "wrong": "✗", None: "?"}
    for q in questions:
        cells = []
        for name in names:
            r = cell[(name, q["id"])]
            if r["format_problems"]:
                cells.append("형식 실패")
                continue
            seconds = f"{r['seconds']:.1f}" if r["seconds"] is not None else "-"
            cells.append(f"{mark[r['judgment']]} {'E' if r['evidence_hit'] else '·'} "
                         f"{'거절 ' if r['abstained'] else ''}({seconds})")
        lines.append(f"| {q['id']} | {q.get('type', '')} | " + " | ".join(cells) + " |")

    lines += ["", "## 문제 목록", ""]
    for r in per_question:
        if r["format_problems"] or r["usage_problems"]:
            lines.append(f"- {r['pipeline']} {r['id']}: " + "; ".join(r["format_problems"] + r["usage_problems"]))
    lines += ["", "## 답변 판정용", "",
              "`judgments.csv`의 빈 judgment 칸에 correct / partial / wrong을 적고 `--score-only`로 다시 채점합니다.", ""]
    for q in questions:
        gold = ", ".join(f"{g['document_id']} p{g['pdf_page']}" for g in q.get("gold", [])) or "없음"
        lines += [f"### {q['id']} ({q.get('type', '')})", "", f"- 질문: {q['question']}",
                  f"- 정답 요지: {q.get('answer_hint', '')}", f"- 정답 근거: {gold}", ""]
        for name in names:
            r = cell[(name, q["id"])]
            answer = (r["answer"] or "").replace("\n", " ").strip()
            if len(answer) > 700:
                answer = answer[:700] + " …"
            pages = ", ".join(f"{d.split('-')[1] if d else '?'} p{p}" for d, p in r["evidence"]) or "없음"
            judged = f"{r['judgment']}{' (자동)' if r['auto'] else ''}" if r["judgment"] else "대기"
            lines.append(f"- **{name}** [{judged}] 근거 {pages}{' · 거절' if r['abstained'] else ''}: {answer or '(형식 실패)'}")
        lines.append("")
    report = out_dir / "report.md"
    # Keep hand-written analysis: everything from the MANUAL_MARKER line on survives a re-score.
    if report.exists():
        old = report.read_text(encoding="utf-8")
        at = old.find(MANUAL_MARKER)
        if at >= 0:
            lines += ["", old[at:].rstrip()]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- main
def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--pipelines", nargs="+", choices=PIPELINES, default=list(PIPELINES))
    parser.add_argument("--build", action="store_true", help="run main.py --build for each pipeline first")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--base-port", type=int, default=8101)
    parser.add_argument("--startup-seconds", type=float, default=300)
    parser.add_argument("--partial", type=float, default=0.5, help="credit for a 'partial' judgment")
    parser.add_argument("--out", type=Path, help="run folder (default data/.eval/<timestamp>)")
    parser.add_argument("--score-only", type=Path, metavar="RUN_DIR", help="re-score an existing run")
    args = parser.parse_args()

    questions = read_jsonl(args.questions)
    if args.score_only:
        out_dir = args.score_only
        names = [n for n in PIPELINES if (out_dir / f"{n}_responses.jsonl").exists()]
    else:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        out_dir = args.out or EVAL_DIR / run_id
        out_dir.mkdir(parents=True, exist_ok=True)
        names = args.pipelines
        env = pipeline_env()
        if not env.get("OPENAI_API_KEY"):
            print("warning: OPENAI_API_KEY is not set (environment or root .env)", flush=True)
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        (out_dir / "run.json").write_text(json.dumps({
            "run_id": run_id, "commit": commit, "questions": str(args.questions), "pipelines": names,
            "dh_mode": env.get("DH_MODE"), "started": datetime.now().isoformat(timespec="seconds"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        for offset, name in enumerate(names):
            if args.build and build(name, args.python, env, out_dir) != 0:
                print(f"[{name}] build failed; serving anyway to record the failure", flush=True)
            run_pipeline(name, args.base_port + offset, questions, args.python, env, out_dir, run_id,
                         args.startup_seconds)

    summary = score(out_dir, questions, names, args.partial)
    print(f"\nreport: {out_dir / 'report.md'}")
    for s in summary:
        print(f"{s['pipeline']}: score {s['score']:.1f} (max {s['score_max']:.1f}), answer {s['answer_acc']:.2f}, "
              f"evidence {s['evidence_acc']:.2f}, format fail {s['format_fail']}, usage fail {s['usage_fail']}, "
              f"pending {s['pending']}")


if __name__ == "__main__":
    main()
