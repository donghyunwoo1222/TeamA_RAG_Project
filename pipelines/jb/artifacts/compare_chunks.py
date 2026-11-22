"""Compare chunk files under the same retrievers, filters and questions (stage 2).

Indexed text: `embed_text` of every chunk (chunks_*.jsonl). blocks.jsonl and the page
baseline have no embed_text, so they are indexed exactly as in compare_parse.py (block
title + text, page text). The TF-IDF index, hit test and metric helpers are imported from
compare_parse.py, so the page-baseline TF-IDF row reproduces the stage-1 numbers.

Usage (repository root):
    .\\.venv\\Scripts\\python.exe pipelines/jb/artifacts/compare_chunks.py --baseline-pages \\
        --chunks pipelines/jb/artifacts/blocks.jsonl pipelines/jb/artifacts/chunks_A.jsonl \\
        --questions pipelines/jb/artifacts/jb_questions.jsonl pipelines/jb/artifacts/jb_eval.jsonl \\
        --retriever tfidf bm25 --model-filter on off

Retrievers:
    tfidf  pipelines/jb TF-IDF cosine (same terms, idf/log-tf weights, quiet-mode query expansion)
    bm25   rank_bm25 BM25Okapi over kiwipiepy tokens: nouns (NN*), verb/adjective stems
           (VV*, VA*), foreign words (SL, lower-cased) and numbers (SN). Model codes are cut out
           with the jb MODEL regex first and kept as one upper-case token. No query expansion.
           Skipped (with a printed note) when kiwipiepy or rank_bm25 is missing.

Model filter (on): only units whose applicable_models contain a model code of the question
are searched; questions without a model code are searched unfiltered. Pages have no tags, so
the page baseline is always run with the filter off.

Metrics (docs/jb-stage2-chunking-tasks.md section 5):
    Hit@1, Hit@5, MRR@10   answerable questions; hit = same document_id and gold pdf_page within
                           the unit's page range (D: the small chunk's own range)
    Model@5                share of the top 5 whose models overlap the question models
    units, tokens median / p90 / max   per indexed file (LLM `text` tokens; chunk `tokens` field)
    Evidence@5             mean LLM input tokens of the top 5 per question; units with a
                           parent_chunk_id are replaced by their parent, each parent counted once
    Q03 / Q05 / Q06 rank   first-hit rank
    NoAns top1             mean top-1 score of unanswerable questions
"""

import argparse
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_parse as cp  # noqa: E402  (also puts the repository root on sys.path)
from pipelines.jb import MODEL  # noqa: E402
from pipelines.jb.chunk import TOKEN_METHOD, count_tokens  # noqa: E402

ROOT = cp.ROOT
TOP_K = cp.TOP_K
MRR_K = cp.MRR_K
FOCUS = ("Q03", "Q05", "Q06")
DEFAULT_OUT = HERE / "compare_chunks.md"
DEFAULT_QUESTIONS = HERE / "jb_eval.jsonl"


# ---------------------------------------------------------------- units

def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def chunk_unit(chunk):
    start = chunk.get("pdf_page_start")
    return {
        "id": chunk["chunk_id"],
        "document_id": chunk["document_id"],
        "start": start,
        "end": chunk.get("pdf_page_end") or start,
        "models": set(chunk.get("applicable_models") or []),
        "text": chunk.get("embed_text") or chunk.get("text") or "",
        "tokens": int(chunk["tokens"]) if chunk.get("tokens") is not None else count_tokens(chunk.get("text") or ""),
        "parent": chunk.get("parent_chunk_id"),
    }


def load_parents(path, records, parent_files=None):
    """Token counts of parent chunks: same file first, then `parent_files` (--parents) or, when
    none are given, sibling chunks_B*.jsonl files."""
    wanted = {r.get("parent_chunk_id") for r in records} - {None}
    if not wanted:
        return {}
    tokens = {r["chunk_id"]: int(r["tokens"]) for r in records if r["chunk_id"] in wanted}
    candidates = parent_files if parent_files else sorted(path.parent.glob("chunks_B*.jsonl"))
    for sibling in candidates:
        if wanted <= tokens.keys():
            break
        if sibling.resolve() == path.resolve() or "excluded" in sibling.stem:
            continue
        for r in read_jsonl(sibling):
            if r["chunk_id"] in wanted:
                tokens.setdefault(r["chunk_id"], int(r["tokens"]))
    missing = wanted - tokens.keys()
    if missing:
        print(f"note: {path.name}: {len(missing)} parent chunks not found, their small chunks count alone")
    return tokens


def load_units(path, parent_files=None):
    """Return (units, parent_tokens). chunks_* use embed_text; blocks.jsonl is read like stage 1."""
    records = read_jsonl(path)
    if records and "chunk_id" in records[0]:
        return [chunk_unit(r) for r in records], load_parents(path, records, parent_files)
    units = cp.load_blocks(path)
    for unit in units:
        unit["tokens"] = count_tokens(unit["text"])
        unit["parent"] = None
    return units, {}


def load_page_units(data_dir):
    units, source = cp.load_pages(data_dir)
    for unit in units:
        unit["tokens"] = count_tokens(unit["text"])
        unit["parent"] = None
    return units, source


# ---------------------------------------------------------------- retrievers

class TfidfIndex(cp.Index):
    """Stage-1 TF-IDF index, unchanged."""


class Bm25Index:
    def __init__(self, units, tokenizer):
        from rank_bm25 import BM25Okapi

        self.units = units
        self.tokenize = tokenizer
        self.bm25 = BM25Okapi([tokenizer(unit["text"]) or ["\u0000"] for unit in units])

    def search(self, question, allowed_models=None, k=MRR_K):
        query = self.tokenize(question)
        if not query:
            return []
        scores = self.bm25.get_scores(query)
        ranked = [
            (i, s) for i, s in enumerate(scores)
            if s > 0 and (not allowed_models or self.units[i]["models"] & allowed_models)
        ]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return [(self.units[i], float(s)) for i, s in ranked[:k]]


def make_bm25_tokenizer():
    """Return a tokenizer, or (None, reason) when kiwipiepy / rank_bm25 is missing."""
    try:
        import rank_bm25  # noqa: F401
    except ImportError:
        return None, "rank_bm25 is not installed"
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        return None, "kiwipiepy is not installed"
    kiwi = Kiwi()
    keep = ("NN", "VV", "VA")

    def tokenize(text):
        codes = [code.upper() for code in MODEL.findall(text)]
        rest = MODEL.sub(" ", text)
        tokens = list(codes)
        for token in kiwi.tokenize(rest):
            if token.tag.startswith(keep):
                tokens.append(token.form)
            elif token.tag in ("SL", "SN"):
                tokens.append(token.form.lower())
        return tokens

    return tokenize, None


# ---------------------------------------------------------------- evaluation

def evidence_tokens(results, parent_tokens):
    total, seen = 0, set()
    for unit, _ in results[:TOP_K]:
        parent = unit.get("parent")
        if parent and parent in parent_tokens:
            if parent not in seen:
                seen.add(parent)
                total += parent_tokens[parent]
        else:
            total += unit["tokens"]
    return total


def evaluate(index, questions, use_filter, parent_tokens):
    rows = []
    for q in questions:
        allowed = cp.question_models(q["question"]) if use_filter else None
        results = index.search(q["question"], allowed or None)
        gold = q.get("gold") or []
        rank = next((r for r, (unit, _) in enumerate(results, 1) if cp.is_hit(unit, gold)), None)
        expected = set(q.get("models") or []) or cp.question_models(q["question"])
        top = results[:TOP_K]
        share = (sum(bool(u["models"] & expected) for u, _ in top) / len(top)) if expected and top else None
        top1 = results[0][0] if results else None
        rows.append({
            "id": q["id"],
            "type": q.get("type", ""),
            "answerable": q.get("answerable", bool(gold)),
            "rank": rank,
            "model_share": share,
            "top1_score": results[0][1] if results else 0.0,
            "top1_id": top1["id"] if top1 else "-",
            "top1_hit": bool(top1 and cp.is_hit(top1, gold)),
            "evidence": evidence_tokens(results, parent_tokens),
        })
    return rows


def percentile(values, p):
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)] if ordered else None


def token_stats(units):
    tokens = [u["tokens"] for u in units]
    return {
        "median": statistics.median(tokens) if tokens else None,
        "p90": percentile(tokens, 90),
        "max": max(tokens) if tokens else None,
    }


# ---------------------------------------------------------------- report

fmt = cp.fmt
table = cp.table


def num(value):
    return "-" if value is None else f"{value:,.0f}"


def answerable(q):
    return q.get("answerable", bool(q.get("gold")))


def report_set(name, questions, variants):
    out = [f"## 질문셋 `{name}` ({len(questions)}개, 답 있음 {sum(answerable(q) for q in questions)}개)", ""]

    out += ["### 요약", ""]
    header = ["변형", "검색기", "필터", "단위 수", "토큰 중앙값", "p90", "최대", "Hit@1", f"Hit@{TOP_K}", "MRR",
              f"Model@{TOP_K}", f"근거 토큰@{TOP_K}", "Ans top1", "NoAns top1"]
    rows = []
    for v in variants:
        s, t = v["summary"], v["tokens"]
        rows.append([v["name"], v["retriever"], v["filter"], v["units"], num(t["median"]), num(t["p90"]),
                     num(t["max"]), fmt(s["hit1"]), fmt(s["hit5"]), fmt(s["mrr"]), fmt(s["model5"]),
                     num(v["evidence"]), fmt(s["ans_top1"]), fmt(s["noans_top1"])])
    out += table(header, rows)

    types = list(dict.fromkeys(q.get("type", "") for q in questions if answerable(q)))
    out += ["", f"### 유형별 Hit@1 / Hit@{TOP_K} / MRR (답 있는 질문)", ""]
    header = ["변형", "검색기", "필터"] + [f"{t} (n={sum(1 for q in questions if q.get('type', '') == t)})" for t in types]
    rows = []
    for v in variants:
        cells = []
        for t in types:
            s = cp.summarize([r for r in v["rows"] if r["type"] == t])
            cells.append(f"{fmt(s['hit1'], 2)} / {fmt(s['hit5'], 2)} / {fmt(s['mrr'], 2)}")
        rows.append([v["name"], v["retriever"], v["filter"]] + cells)
    out += table(header, rows)

    focus = [i for i, q in enumerate(questions) if q["id"] in FOCUS]
    if focus:
        out += ["", f"### {' · '.join(questions[i]['id'] for i in focus)} 첫 적중 순위 (- = 상위 {MRR_K}개 밖)", ""]
        header = ["변형", "검색기", "필터"] + [f"{questions[i]['id']} ({questions[i].get('type', '')})" for i in focus]
        rows = []
        for v in variants:
            rows.append([v["name"], v["retriever"], v["filter"]]
                        + [str(v["rows"][i]["rank"]) if v["rows"][i]["rank"] else "-" for i in focus])
        out += table(header, rows)

    out += ["", "### 질문별 1위 청크 (✓ = 적중, 답 없는 질문은 1위 점수)", ""]
    header = ["질문", "정답 쪽"] + [f"{v['name']} {v['retriever']} {v['filter']}" for v in variants]
    rows = []
    for i, q in enumerate(questions):
        gold = ", ".join(f"{g['document_id'].split('-')[1]} p{g['pdf_page']}" for g in q.get("gold") or []) or "없음"
        cells = []
        for v in variants:
            r = v["rows"][i]
            if r["answerable"]:
                cells.append(f"{r['top1_id']}{' ✓' if r['top1_hit'] else ''}")
            else:
                cells.append(f"{r['top1_id']} ({r['top1_score']:.3f})")
        rows.append([q["id"], gold] + cells)
    out += table(header, rows)
    return out + [""]


def report(sets, args, page_source, notes):
    out = [
        "# 청크 파일별 검색 비교",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M}",
        f"- 입력: {', '.join(f'`{p.name}`' for p in args.chunks)}"
        + (f" + 쪽 기준선({page_source})" if args.baseline_pages else ""),
        "- 색인 텍스트: chunks_*는 `embed_text`, blocks.jsonl은 1단계와 같은 제목+본문, 쪽은 쪽 텍스트",
        "- tfidf: pipelines/jb TF-IDF 코사인(1단계와 같은 terms·가중치·저소음 질의 확장)",
        "- bm25: BM25Okapi + kiwipiepy NN*·VV*·VA*·SL·SN, 모델 코드는 한 토큰, 질의 확장 없음",
        f"- 토큰: {TOKEN_METHOD}; chunks_*는 파일의 `tokens`(LLM `text` 기준)",
        f"- 근거 토큰@{TOP_K}: 질문마다 상위 {TOP_K}개의 LLM 입력 토큰 합의 평균(parent_chunk_id가 있으면 부모를 중복 없이)",
        "- Hit·MRR은 답 있는 질문만, NoAns top1은 답 없는 질문의 1위 점수 평균(같은 행의 Ans top1과 비교, 행끼리는 척도가 다름)",
        "- 쪽 기준선은 모델 태그가 없어 항상 필터 off",
    ]
    if args.parents:
        out.append("- 부모 파일(--parents): " + ", ".join(f"`{p.name}`" for p in args.parents))
    out += [f"- 참고: {note}" for note in notes]
    out.append("")
    for name, questions, variants in sets:
        out += report_set(name, questions, variants)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Compare retrieval quality of chunk files.")
    parser.add_argument("--chunks", type=Path, nargs="+", required=True,
                        help="chunks_*.jsonl files (blocks*.jsonl also accepted)")
    parser.add_argument("--questions", type=Path, nargs="+", default=[DEFAULT_QUESTIONS],
                        help="question files (default artifacts/jb_eval.jsonl)")
    parser.add_argument("--retriever", nargs="+", choices=("tfidf", "bm25"), default=["tfidf", "bm25"])
    parser.add_argument("--model-filter", nargs="+", choices=("on", "off"), default=["on", "off"])
    parser.add_argument("--baseline-pages", action="store_true", help="include the page baseline")
    parser.add_argument("--parents", type=Path, nargs="+",
                        help="files holding the parent chunks (parent_chunk_id) for Evidence@5; "
                             "default: the chunk file itself, then sibling chunks_B*.jsonl")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    retrievers = list(dict.fromkeys(args.retriever))
    filters = list(dict.fromkeys(args.model_filter))
    notes = []

    tokenizer = None
    if "bm25" in retrievers:
        tokenizer, reason = make_bm25_tokenizer()
        if tokenizer is None:
            note = f"bm25 skipped: {reason}"
            print(note)
            notes.append(note)
            retrievers.remove("bm25")
    if TOKEN_METHOD.startswith("approximate"):
        notes.append(f"tokens {TOKEN_METHOD}")

    inputs = []  # (name, units, parent_tokens, filters)
    page_source = "사용 안 함"
    if args.baseline_pages:
        pages, page_source = load_page_units(args.data_dir)
        inputs.append(("pages", pages, {}, ["off"]))
    for path in args.chunks:
        units, parents = load_units(path, args.parents)
        inputs.append((path.stem, units, parents, filters))

    indexes = []  # (name, retriever, units, parents, filters, index)
    for name, units, parents, modes in inputs:
        for retriever in retrievers:
            index = TfidfIndex(units) if retriever == "tfidf" else Bm25Index(units, tokenizer)
            indexes.append((name, retriever, units, parents, modes, index))

    sets = []
    for qpath in args.questions:
        questions = read_jsonl(qpath)
        variants = []
        for name, retriever, units, parents, modes, index in indexes:
            for mode in modes:
                rows = evaluate(index, questions, mode == "on", parents)
                variants.append({
                    "name": name, "retriever": retriever, "filter": mode, "units": len(units),
                    "tokens": token_stats(units), "rows": rows, "summary": cp.summarize(rows),
                    "evidence": statistics.fmean(r["evidence"] for r in rows) if rows else None,
                })
        sets.append((qpath.name, questions, variants))

    text = report(sets, args, page_source, notes)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
