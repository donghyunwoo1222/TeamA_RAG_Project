"""Compare retrieval configurations over chunk files (stage 3).

Built on pipelines/jb/retrieve.py. Hit test and Hit@1 / Hit@5 / MRR@10 / Model@5 / Ans top1 /
NoAns top1 are the same as compare_chunks.py (compare_parse.is_hit / summarize), so the bm25 rows
reproduce compare_chunks.py for the same chunk file, filter and questions.

Added here:
    Evidence@5   answerable questions whose gold page lies in the page range of one of the top 5
                 parents (small chunks deduplicated by parent_chunk_id, retrieve.to_evidence)
    근거 토큰    mean `tokens` sum of those top 5 parents
    time         per-question search time (tokenize + score + filter), median and P95 (nearest rank)

Model filter (on): retrieve.question_models keeps only the 10 target models; a question with no
target code (none printed, or only out-of-scope codes such as MFC-L2750DW) is searched
unfiltered. Multi-model questions use one union filter (per-model RRF comes with Step 4).

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py \\
        --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_B.jsonl \\
        --parents pipelines/jb/artifacts/chunks_B.jsonl \\
        --questions pipelines/jb/artifacts/jb_questions.jsonl pipelines/jb/artifacts/jb_eval.jsonl \\
        --retriever bm25 --model-filter on off --log pipelines/jb/artifacts/compare_retrieval.jsonl

--parents: one file for every chunk file, or one per chunk file ("-" = none, the chunk file is
its own parent). Default artifacts/chunks_B.jsonl.
"""

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_parse as cp  # noqa: E402  (also puts the repository root on sys.path)
from pipelines.jb import retrieve as rt  # noqa: E402

ROOT = cp.ROOT
TOP_K = cp.TOP_K
MRR_K = cp.MRR_K
CANDIDATES = 50  # candidates kept per stage (log, evidence, retrieved_chunk_ids)
DEFAULT_OUT = HERE / "compare_retrieval.md"
DEFAULT_PARENTS = HERE / "chunks_B.jsonl"
DEFAULT_QUESTIONS = [HERE / "jb_questions.jsonl", HERE / "jb_eval.jsonl"]
RETRIEVERS = ("bm25",)

fmt = cp.fmt
table = cp.table


def percentile(values, p):
    ordered = sorted(values)
    return ordered[max(0, -(-p * len(ordered) // 100) - 1)] if ordered else None


def unit(chunk):
    start = chunk.get("pdf_page_start")
    return {"document_id": chunk["document_id"], "start": start, "end": chunk.get("pdf_page_end") or start}


def evidence_hit(evidence, gold):
    return any(
        e["document_id"] == g["document_id"] and e["pdf_page"] is not None
        and e["pdf_page"] <= g["pdf_page"] <= e["pdf_page_end"]
        for e in evidence for g in gold
    )


def make_retriever(name, chunks, tokenizer):
    if name == "bm25":
        return rt.BM25Retriever.from_chunks(chunks, tokenizer)
    raise ValueError(name)


# ---------------------------------------------------------------- evaluation

def evaluate(retriever, chunks, parents, questions, use_filter, meta, log):
    rows = []
    for q in questions:
        targets, others = rt.question_models(q["question"])
        mask = rt.model_mask(chunks, targets) if use_filter else None
        ranked, seconds = rt.timed(retriever.search, q["question"], mask, CANDIDATES)
        gold = q.get("gold") or []
        top = ranked[:MRR_K]
        rank = next((r for r, (i, _) in enumerate(top, 1) if cp.is_hit(unit(chunks[i]), gold)), None)
        expected = set(q.get("models") or []) or cp.question_models(q["question"])
        top5 = ranked[:TOP_K]
        share = (sum(bool(expected & set(chunks[i].get("applicable_models") or ())) for i, _ in top5) / len(top5)
                 if expected and top5 else None)
        evidence, retrieved = rt.to_evidence(ranked, chunks, parents)
        top1 = chunks[ranked[0][0]] if ranked else None
        row = {
            "id": q["id"],
            "type": q.get("type", ""),
            "answerable": q.get("answerable", bool(gold)),
            "rank": rank,
            "model_share": share,
            "top1_score": ranked[0][1] if ranked else 0.0,
            "top1_id": top1["chunk_id"] if top1 else "-",
            "top1_hit": bool(top1 and cp.is_hit(unit(top1), gold)),
            "evidence_hit": evidence_hit(evidence, gold),
            "evidence_rank": next((r for r, e in enumerate(evidence, 1) if evidence_hit([e], gold)), None),
            "evidence_tokens": sum(int(parents[e["parent_chunk_id"]].get("tokens") or 0) for e in evidence),
            "seconds": seconds,
        }
        rows.append(row)
        if log is not None:
            record = rt.new_record(
                q["question"], request_id=f"{meta['question_set']}:{q['id']}:{meta['name']}:{meta['retriever']}:{meta['filter']}",
                question_id=q["id"], **meta, models=sorted(targets), out_of_scope_models=sorted(others),
                filter_applied=mask is not None,
            )
            rt.add_stage(record, meta["retriever"], ranked, chunks, seconds)
            record.update({
                "evidence": evidence, "retrieved_chunk_ids": retrieved, "gold": gold,
                "first_hit_rank": rank, "evidence_hit_rank": row["evidence_rank"],
            })
            log.write(json.dumps(record, ensure_ascii=False) + "\n")
    return rows


def summarize(rows):
    s = cp.summarize(rows)
    answerable = [r for r in rows if r["answerable"]]
    times = [r["seconds"] * 1000 for r in rows]
    s.update({
        "evidence5": statistics.fmean(r["evidence_hit"] for r in answerable) if answerable else None,
        "evidence_tokens": statistics.fmean(r["evidence_tokens"] for r in rows) if rows else None,
        "ms_median": statistics.median(times) if times else None,
        "ms_p95": percentile(times, 95),
    })
    return s


# ---------------------------------------------------------------- report

def answerable(q):
    return q.get("answerable", bool(q.get("gold")))


def report_set(name, questions, variants):
    out = [f"## 질문셋 `{name}` ({len(questions)}개, 답 있음 {sum(answerable(q) for q in questions)}개)", ""]
    out += ["### 요약", ""]
    header = ["청크", "검색기", "필터", "단위 수", "Hit@1", f"Hit@{TOP_K}", "MRR", f"Evidence@{TOP_K}",
              f"Model@{TOP_K}", f"부모 토큰@{TOP_K}", "Ans top1", "NoAns top1", "검색 ms 중앙값", "P95"]
    rows = []
    for v in variants:
        s = v["summary"]
        rows.append([v["name"], v["retriever"], v["filter"], v["units"], fmt(s["hit1"]), fmt(s["hit5"]),
                     fmt(s["mrr"]), fmt(s["evidence5"]), fmt(s["model5"]), f"{s['evidence_tokens']:,.0f}",
                     fmt(s["ans_top1"]), fmt(s["noans_top1"]), fmt(s["ms_median"], 1), fmt(s["ms_p95"], 1)])
    out += table(header, rows)

    types = list(dict.fromkeys(q.get("type", "") for q in questions if answerable(q)))
    out += ["", f"### 유형별 Hit@1 / Hit@{TOP_K} / MRR / Evidence@{TOP_K} (답 있는 질문)", ""]
    header = ["청크", "검색기", "필터"] + [f"{t} (n={sum(1 for q in questions if q.get('type', '') == t)})" for t in types]
    rows = []
    for v in variants:
        cells = []
        for t in types:
            s = summarize([r for r in v["rows"] if r["type"] == t])
            cells.append(f"{fmt(s['hit1'], 2)} / {fmt(s['hit5'], 2)} / {fmt(s['mrr'], 2)} / {fmt(s['evidence5'], 2)}")
        rows.append([v["name"], v["retriever"], v["filter"]] + cells)
    out += table(header, rows)

    out += ["", f"### 질문별 첫 적중 순위 · 근거 적중 순위 (- = 상위 {MRR_K}개 / 근거 {TOP_K}개 밖, 답 없는 질문은 1위 점수)", ""]
    header = ["질문", "유형", "정답 쪽"] + [f"{v['name']} {v['retriever']} {v['filter']}" for v in variants]
    rows = []
    for i, q in enumerate(questions):
        gold = ", ".join(f"{g['document_id'].split('-')[1]} p{g['pdf_page']}" for g in q.get("gold") or []) or "없음"
        cells = []
        for v in variants:
            r = v["rows"][i]
            if r["answerable"]:
                cells.append(f"{r['rank'] or '-'} · {r['evidence_rank'] or '-'}")
            else:
                cells.append(f"({r['top1_score']:.2f})")
        rows.append([q["id"], q.get("type", ""), gold] + cells)
    out += table(header, rows)
    return out + [""]


def report(sets, args, notes):
    out = [
        "# 검색 구성 비교",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M}",
        "- 입력: " + ", ".join(f"`{c.name}` (부모 `{p.name if p else '자기 자신'}`)" for c, p in args.pairs),
        "- 색인 텍스트: `embed_text`",
        "- bm25: BM25Okapi + kiwipiepy NN*·VV*·VA*·SL·SN, 모델 코드는 한 토큰, 질의 확장 없음(retrieve.BM25Retriever)",
        "- 필터 on: 질문 속 대상 모델 10개 중 하나라도 `applicable_models`에 있는 청크만. 대상 모델이 없으면(범위 밖 코드만 있어도) 필터 없음. 다중 모델은 합집합 필터 한 번",
        f"- Hit·MRR: 작은 청크 자신의 쪽 범위로 판정(compare_chunks.py와 같음), MRR은 상위 {MRR_K}개",
        f"- Evidence@{TOP_K}: 작은 청크를 parent_chunk_id로 중복 제거한 상위 {TOP_K}개 부모의 쪽 범위에 gold가 있는 비율. 부모 토큰@{TOP_K}은 그 부모들의 `tokens` 합 평균",
        "- 검색 ms: 질문 하나의 토큰화+점수+필터 시간(색인 생성 제외), P95는 nearest-rank",
        "- Ans top1 / NoAns top1: 답 있는/없는 질문의 1위 점수 평균",
    ]
    if args.log:
        out.append(f"- 질문별 기록: `{args.log.name}`")
    out += [f"- 참고: {note}" for note in notes]
    out.append("")
    for name, questions, variants in sets:
        out += report_set(name, questions, variants)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- main

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Compare retrieval configurations over chunk files.")
    parser.add_argument("--chunks", type=Path, nargs="+", required=True, help="chunks_*.jsonl (retrieval units)")
    parser.add_argument("--parents", nargs="+", default=[str(DEFAULT_PARENTS)],
                        help='parent file for all chunk files, or one per chunk file ("-" = none)')
    parser.add_argument("--questions", type=Path, nargs="+", default=DEFAULT_QUESTIONS)
    parser.add_argument("--retriever", nargs="+", choices=RETRIEVERS, default=["bm25"])
    parser.add_argument("--model-filter", nargs="+", choices=("on", "off"), default=["on", "off"])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--log", type=Path, help="per-question JSONL log")
    args = parser.parse_args(argv)
    if len(args.parents) not in (1, len(args.chunks)):
        parser.error("--parents takes one file or one per --chunks file")
    parents = args.parents * len(args.chunks) if len(args.parents) == 1 else args.parents
    args.pairs = [(c, None if p == "-" else Path(p)) for c, p in zip(args.chunks, parents)]
    return args


def main(argv=None):
    args = parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    retrievers = list(dict.fromkeys(args.retriever))
    filters = list(dict.fromkeys(args.model_filter))
    notes = []

    tokenizer = None
    if "bm25" in retrievers:
        tokenizer, reason = rt.make_bm25_tokenizer()
        if tokenizer is None:
            raise SystemExit(f"bm25 unavailable: {reason}")

    indexes = []  # (name, retriever name, chunks, parents, retriever)
    for chunks_path, parents_path in args.pairs:
        chunks, parents = rt.load_chunks(chunks_path, parents_path)
        n_parents = len({rt.parent_of(c, parents)["chunk_id"] for c in chunks})
        print(f"{chunks_path.name}: {len(chunks)} chunks, {n_parents} parents")
        for name in retrievers:
            indexes.append((chunks_path.stem, name, chunks, parents, make_retriever(name, chunks, tokenizer)))

    log = None
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        log = args.log.open("w", encoding="utf-8")
    try:
        sets = []
        for qpath in args.questions:
            questions = rt.read_jsonl(qpath)
            out_of_scope = [q["id"] for q in questions if rt.question_models(q["question"])[1]]
            if out_of_scope:
                notes.append(f"`{qpath.name}` 범위 밖 모델 코드가 있는 질문: {', '.join(out_of_scope)}")
            variants = []
            for name, rname, chunks, parents, retriever in indexes:
                for mode in filters:
                    meta = {"question_set": qpath.name, "name": name, "retriever": rname, "filter": mode}
                    rows = evaluate(retriever, chunks, parents, questions, mode == "on", meta, log)
                    variants.append({"name": name, "retriever": rname, "filter": mode, "units": len(chunks),
                                     "rows": rows, "summary": summarize(rows)})
            sets.append((qpath.name, questions, variants))
    finally:
        if log is not None:
            log.close()

    text = report(sets, args, notes)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
