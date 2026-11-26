"""Per-question answer report: question, key, verdict, final answer, evidence trace and the LLM exchange.

    python eval/dhs_v2/llm_inputs.py --questions eval/dhs_v2/day4-practice-60.jsonl \
        --results eval/dhs_v2/runs/day4-practice/results.jsonl \
        [--graded eval/dhs_v2/runs/day4-practice/graded.jsonl] [--trace eval/dhs_v2/runs/day4-practice/trace.jsonl] \
        --out eval/dhs_v2/runs/day4-practice/answers.md

The LLM exchange comes from DH_LLM_LOG=full logs (data/.logs/dhs/llm-*.jsonl), joined by usage.trace_id:
instructions, input (question, page excerpts, draft, grounding), the raw model output before validation,
and the internal validation events. Long parts are folded in <details> blocks (VS Code / GitHub preview).
"""

import argparse
import glob
import json
from pathlib import Path

VERDICT = {"correct": "정답", "partial": "부분", "wrong": "오답", None: "미채점"}


def read_jsonl(path):
    with open(path, encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip().startswith("{")]


def block(text):
    return "```text\n" + str(text).replace("```", "'''") + "\n```"


def folded(summary, body):
    return ["<details>", f"<summary>{summary}</summary>", "", body, "", "</details>", ""]


def mark(value):
    return "-" if value is None else ("O" if value else "X")


def call_section(n, call):
    usage = call.get("usage") or {}
    lines = [f"#### LLM 호출 {n}: {call['kind']} · 입력 {usage.get('input_tokens', 0):,} / 출력 "
             f"{usage.get('output_tokens', 0):,} 토큰 (캐시 {usage.get('cached_tokens', 0):,}) · {call.get('seconds')}초", ""]
    request = call.get("request") or {}
    lines += folded("① 지시문 (instructions)", block(request.get("instructions", "")))
    payload = request.get("input")
    if isinstance(payload, dict) and isinstance(payload.get("pages"), dict) \
            and all(isinstance(v, str) for v in payload["pages"].values()):
        lines += [f"**② 입력: 질문** {payload.get('question', '')}", "",
                  f"**② 입력: 보낸 페이지** {', '.join(payload['pages']) or '-'}", ""]
        for key, text in payload["pages"].items():
            lines += folded(f"페이지 발췌 {key}", block(text))
        rest = {k: v for k, v in payload.items() if k not in ("question", "pages")}
        lines += folded("draft · grounding", block(json.dumps(rest, ensure_ascii=False, indent=1)))
    elif isinstance(payload, dict):
        items = payload.get("items") or {}
        for key, item in items.items():
            lines += [f"**② 입력: {key}** {item.get('question', '')} · 페이지 {', '.join(item.get('pages') or {}) or '-'}", ""]
        lines += folded("복합 질문 입력 전체 (items, source_texts)", block(json.dumps(payload, ensure_ascii=False, indent=1)))
    else:
        lines += folded("② 입력", block(payload))
    output = (call.get("response") or {}).get("output_text")
    lines += ["**③ LLM 원래 출력 (사후 검증 전)**", "", block(json.dumps(output, ensure_ascii=False, indent=1)), ""]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", required=True)
    parser.add_argument("--results", required=True)
    parser.add_argument("--graded")
    parser.add_argument("--trace")
    parser.add_argument("--logs", default=str(Path(__file__).resolve().parents[2] / "data/.logs/dhs/llm-*.jsonl"))
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    questions = {r["id"]: r for r in read_jsonl(args.questions)}
    graded = {r["id"]: r for r in read_jsonl(args.graded)} if args.graded else {}
    traced = {r["id"]: r for r in read_jsonl(args.trace)} if args.trace else {}
    logs = {}
    for path in sorted(glob.glob(args.logs)):
        for row in read_jsonl(path):
            logs[row.get("trace_id")] = row

    out = ["# 질문별 답변과 LLM 입출력", "",
           f"질문 `{args.questions}` · 결과 `{args.results}`", "",
           "문항마다 질문 · 정답 키 · 판정 · 최종 답 · 근거 추적(a 검색 후보 / b 모델 입력 / c 최종 인용) · LLM 입출력"
           "(① 지시문 ② 입력 ③ 검증 전 원래 출력) · 내부 검증 이벤트 순서입니다. 접힌 항목은 눌러서 펼칩니다.", ""]
    for result in read_jsonl(args.results):
        qid = result.get("id")
        question = questions.get(qid, {})
        grade = graded.get(qid, {})
        trace = logs.get((result.get("usage") or {}).get("trace_id"))
        title = f"## {qid} — {VERDICT.get(grade.get('verdict'), grade.get('verdict'))}"
        out += [title + (" (보류)" if result.get("abstained") else ""), "",
                f"**질문:** {question.get('question', '')}", ""]
        if question.get("answer_hint"):
            out += [f"**정답 키:** {question['answer_hint']}", ""]
        out += [f"**dhs 최종 답:** {result.get('answer', '')}", "",
                f"**최종 근거:** {', '.join(e['document_id'] + ' p.' + str(e['pdf_page']) for e in result.get('evidence') or []) or '-'}", ""]
        if grade.get("reason"):
            out += [f"**채점 사유:** {grade['reason']}", ""]
        if qid in traced:
            for item in traced[qid]["items"]:
                out.append(f"- 근거 추적 [{item['ask'][:40]}] 정답 {', '.join(item['gold'])} → "
                           f"a {mark(item['a'])} · b {mark(item['b'])} · c {mark(item['c'])} ({item['stage']})")
            out.append("")
        if trace is None:
            out += ["*LLM 로그 없음 (DH_LLM_LOG=full 실행이 아님)*", "", "---", ""]
            continue
        calls = [c for c in trace["calls"] if c["kind"] != "embedding"]
        if not calls:
            out += ["*LLM 호출 없음: 결정 규칙이 답함 (DH_RULE_FIRST)*", ""]
        for n, call in enumerate(calls, 1):
            out += call_section(n, call)
        out += [f"**④ 내부 검증 이벤트:** {', '.join(trace.get('events') or []) or '없음'}", "", "---", ""]
    Path(args.out).write_text("\n".join(out), encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
