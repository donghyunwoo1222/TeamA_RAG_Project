"""Compare parser variants under one fixed retriever.

The retriever is the TF-IDF cosine ranking of pipelines/jb/__init__.py (same `terms`,
same idf/log-tf weighting, same quiet-mode query expansion). Only the indexed unit
changes: PDF pages for the baseline, parser blocks for every blocks_*.jsonl file.

Usage (repository root):
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/compare_parse.py \\
        --blocks pipelines/jb/artifacts/blocks_base.jsonl \\
        --questions pipelines/jb/artifacts/jb_questions.jsonl --model-filter on off

    # several variants, filter on only
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/compare_parse.py \\
        --blocks pipelines/jb/artifacts/blocks_base.jsonl pipelines/jb/artifacts/blocks_c2.jsonl --model-filter on

Metrics (answerable questions only, except the last one):
    Hit@1, Hit@5  a retrieved unit hits when its document_id equals a gold document_id and
                  the gold pdf_page lies in [pdf_page_start, pdf_page_end]
    MRR@10        reciprocal rank of the first hit within the top 10
    Model@5       share of the top 5 units whose models include a model of the question
                  (questions with a `models` field only)
    NoAns top1    top-1 score of unanswerable questions (lower is better; compare it with the
                  answerable top-1 mean of the same row, scores of different rows are not on
                  the same scale)

Model filter (on): model codes are extracted from the question text with the jb MODEL regex;
only blocks whose applicable_models contain one of them are searched. Questions without a
model code are searched unfiltered. The page baseline has no tags, so it is always run with
the filter off; for Model@5 a page counts the target model codes printed on it, or the
manual's five target models when none are printed.
"""

import argparse
import gzip
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from pipelines.jb import MODEL, QUIET_MODE, terms  # noqa: E402
from pipelines.jb.parse import DOCUMENTS  # noqa: E402

TOP_K = 5
MRR_K = 10
TARGETS = {doc: set(cfg["targets"]) for doc, cfg in DOCUMENTS.items()}
PAGE_INDEX = ROOT / "data" / ".indexes" / "jb" / "pages.json.gz"
DEFAULT_OUT = HERE / "compare_results.md"


# ---------------------------------------------------------------- units

def load_blocks(path):
    units = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            block = json.loads(line)
            start = block.get("pdf_page_start")
            end = block.get("pdf_page_end") or start
            title = block.get("title") or ""
            text = block.get("text") or ""
            if title and not text.lstrip().startswith(title):
                text = f"{title}\n{text}"
            units.append({
                "id": block["block_id"],
                "document_id": block["document_id"],
                "start": start,
                "end": end,
                "models": set(block.get("applicable_models") or []),
                "text": text,
            })
    return units


def load_pages(data_dir):
    """Pages exactly as the current jb index holds them; extract with pypdf if it is missing."""
    index_path = data_dir / ".indexes" / "jb" / "pages.json.gz"
    if index_path.is_file():
        with gzip.open(index_path, "rt", encoding="utf-8") as stream:
            chunks = json.load(stream)["chunks"]
        source = str(index_path.relative_to(ROOT)) if index_path.is_relative_to(ROOT) else str(index_path)
    else:
        from pypdf import PdfReader

        chunks = []
        for doc in DOCUMENTS:
            for number, page in enumerate(PdfReader(data_dir / f"{doc}.pdf").pages, 1):
                body = (page.extract_text() or "").strip()
                if body:
                    chunks.append({"document_id": doc, "pdf_page": number, "text": body})
        source = "pypdf extraction (no jb index found)"
    units = []
    for chunk in chunks:
        doc = chunk["document_id"]
        printed = {code.upper() for code in MODEL.findall(chunk["text"])} & TARGETS.get(doc, set())
        units.append({
            "id": f"{doc}#p{chunk['pdf_page']}",
            "document_id": doc,
            "start": chunk["pdf_page"],
            "end": chunk["pdf_page"],
            "models": printed or set(TARGETS.get(doc, ())),
            "text": chunk["text"],
        })
    return units, source


# ---------------------------------------------------------------- retriever (same math as pipelines/jb)

class Index:
    def __init__(self, units):
        self.units = units
        counts = [terms(unit["text"]) for unit in units]
        frequency = Counter(term for vector in counts for term in vector)
        self.idf = {t: math.log((len(units) + 1) / (df + 1)) + 1 for t, df in frequency.items()}
        norms = [math.sqrt(sum(((1 + math.log(c)) * self.idf[t]) ** 2 for t, c in v.items())) or 1.0
                 for v in counts]
        self.postings = defaultdict(list)
        for i, vector in enumerate(counts):
            for term, count in vector.items():
                self.postings[term].append((i, (1 + math.log(count)) * self.idf[term] / norms[i]))

    def search(self, question, allowed_models=None, k=MRR_K):
        query = question
        if QUIET_MODE.search(question):
            query += " 인쇄 소음 감소 정숙 모드 저소음 모드 인쇄 속도 설정"
        scores = Counter()
        for term, count in terms(query).items():
            if term in self.idf:
                weight = (1 + math.log(count)) * self.idf[term]
                for i, document_weight in self.postings[term]:
                    if allowed_models and not (self.units[i]["models"] & allowed_models):
                        continue
                    scores[i] += weight * document_weight
        return [(self.units[i], score) for i, score in scores.most_common(k)]


# ---------------------------------------------------------------- evaluation

def question_models(question):
    return {code.upper() for code in MODEL.findall(question)}


def is_hit(unit, gold):
    return any(
        unit["document_id"] == g["document_id"] and unit["start"] is not None
        and unit["start"] <= g["pdf_page"] <= unit["end"]
        for g in gold
    )


def evaluate(index, questions, use_filter):
    rows = []
    for q in questions:
        allowed = question_models(q["question"]) if use_filter else None
        results = index.search(q["question"], allowed or None)
        rank = next((r for r, (unit, _) in enumerate(results, 1) if is_hit(unit, q.get("gold") or [])), None)
        expected = set(q.get("models") or []) or question_models(q["question"])
        top = results[:TOP_K]
        model_share = (sum(bool(u["models"] & expected) for u, _ in top) / len(top)) if expected and top else None
        rows.append({
            "id": q["id"],
            "type": q.get("type", ""),
            "answerable": q.get("answerable", bool(q.get("gold"))),
            "rank": rank,
            "model_share": model_share,
            "top1_score": results[0][1] if results else 0.0,
            "top1_id": results[0][0]["id"] if results else "-",
        })
    return rows


def summarize(rows):
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    shares = [r["model_share"] for r in rows if r["model_share"] is not None]

    def mean(values):
        return statistics.fmean(values) if values else None

    return {
        "n": len(answerable),
        "hit1": mean([r["rank"] == 1 for r in answerable]),
        "hit5": mean([r["rank"] is not None and r["rank"] <= TOP_K for r in answerable]),
        "mrr": mean([1 / r["rank"] if r["rank"] else 0.0 for r in answerable]),
        "model5": mean(shares),
        "ans_top1": mean([r["top1_score"] for r in answerable]),
        "noans_top1": mean([r["top1_score"] for r in unanswerable]),
        "noans_n": len(unanswerable),
    }


# ---------------------------------------------------------------- report

def fmt(value, digits=3):
    return "-" if value is None else f"{value:.{digits}f}"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


def report(variants, questions, args, page_source):
    out = [
        "# 파서 변형별 검색 비교",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M}",
        f"- 질문: `{args.questions}` ({len(questions)}개, 답 있음 {sum(q.get('answerable', bool(q.get('gold'))) for q in questions)}개)",
        f"- 기준선 쪽 텍스트: {page_source}",
        "- 검색기: pipelines/jb TF-IDF 코사인(같은 terms·가중치·저소음 질의 확장), 색인 단위만 다름",
        f"- 지표: Hit@1·Hit@{TOP_K}·MRR@{MRR_K}는 답 있는 질문만, Model@{TOP_K}는 질문 모델과 태그가 겹치는 상위 {TOP_K}개 비율,"
        " NoAns top1은 답 없는 질문의 1위 점수 평균(같은 행의 Ans top1 평균과 비교, 행끼리는 척도가 다름)",
        "",
        "## 요약",
        "",
    ]
    header = ["변형", "필터", "단위 수", f"Hit@1", f"Hit@{TOP_K}", "MRR", f"Model@{TOP_K}", "Ans top1", "NoAns top1"]
    summary_rows = []
    for v in variants:
        s = v["summary"]
        summary_rows.append([v["name"], v["filter"], v["units"], fmt(s["hit1"]), fmt(s["hit5"]), fmt(s["mrr"]),
                             fmt(s["model5"]), fmt(s["ans_top1"]), fmt(s["noans_top1"])])
    out += table(header, summary_rows)

    types = list(dict.fromkeys(q.get("type", "") for q in questions if q.get("answerable", bool(q.get("gold")))))
    out += ["", f"## 유형별 Hit@1 / Hit@{TOP_K} / MRR (답 있는 질문)", ""]
    header = ["변형", "필터"] + [f"{t} (n={sum(1 for q in questions if q.get('type', '') == t)})" for t in types]
    type_rows = []
    for v in variants:
        cells = []
        for t in types:
            s = summarize([r for r in v["rows"] if r["type"] == t])
            cells.append(f"{fmt(s['hit1'], 2)} / {fmt(s['hit5'], 2)} / {fmt(s['mrr'], 2)}")
        type_rows.append([v["name"], v["filter"]] + cells)
    out += table(header, type_rows)

    spec = [i for i, q in enumerate(questions) if str(q.get("type", "")).startswith("spec")]
    if spec:
        out += ["", "## 사양표 값 질문 (type spec*)", ""]
        header = ["변형", "필터", "Hit@1", f"Hit@{TOP_K}", "MRR"] + [questions[i]["id"] for i in spec]
        spec_rows = []
        for v in variants:
            rows = [v["rows"][i] for i in spec]
            s = summarize(rows)
            ranks = [str(r["rank"]) if r["rank"] else "-" for r in rows]
            spec_rows.append([v["name"], v["filter"], fmt(s["hit1"]), fmt(s["hit5"]), fmt(s["mrr"])] + ranks)
        out += table(header, spec_rows)

    out += ["", f"## 질문별 첫 적중 순위 (- = 상위 {MRR_K}개 안에 없음, 답 없는 질문은 1위 점수)", ""]
    header = ["질문", "유형"] + [f"{v['name']} ({v['filter']})" for v in variants]
    per_q = []
    for i, q in enumerate(questions):
        cells = []
        for v in variants:
            r = v["rows"][i]
            if r["answerable"]:
                cell = str(r["rank"]) if r["rank"] else "-"
            else:
                cell = f"{r['top1_score']:.3f}"
            if r["model_share"] is not None:
                cell += f" · M{r['model_share']:.1f}"
            cells.append(cell)
        per_q.append([q["id"], q.get("type", "")] + cells)
    out += table(header, per_q)
    out += ["", f"셀 형식: 순위 · M(상위 {TOP_K}개 모델 일치 비율)", ""]

    out += ["## 질문별 1위 단위", ""]
    header = ["질문", "정답 쪽"] + [f"{v['name']} ({v['filter']})" for v in variants]
    tops = []
    for i, q in enumerate(questions):
        gold = ", ".join(f"{g['document_id'].split('-')[1]} p{g['pdf_page']}" for g in q.get("gold") or []) or "없음"
        tops.append([q["id"], gold] + [v["rows"][i]["top1_id"] for v in variants])
    out += table(header, tops)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Compare retrieval quality of parser variants.")
    parser.add_argument("--blocks", type=Path, nargs="+", required=True, help="blocks_*.jsonl files")
    parser.add_argument("--questions", type=Path, default=HERE / "jb_questions.jsonl")
    parser.add_argument("--model-filter", nargs="+", choices=("on", "off"), default=["on", "off"],
                        help="run blocks with the filter on, off, or both (default both)")
    parser.add_argument("--no-baseline", action="store_true", help="skip the page baseline")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def load_questions(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def main(argv=None):
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    questions = load_questions(args.questions)
    filters = list(dict.fromkeys(args.model_filter))

    variants = []
    page_source = "사용 안 함"
    if not args.no_baseline:
        pages, page_source = load_pages(args.data_dir)
        rows = evaluate(Index(pages), questions, use_filter=False)
        variants.append({"name": "pages", "filter": "off", "units": len(pages), "rows": rows})
    for path in args.blocks:
        units = load_blocks(path)
        index = Index(units)
        for mode in filters:
            rows = evaluate(index, questions, use_filter=mode == "on")
            variants.append({"name": path.stem, "filter": mode, "units": len(units), "rows": rows})
    for v in variants:
        v["summary"] = summarize(v["rows"])

    text = report(variants, questions, args, page_source)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
