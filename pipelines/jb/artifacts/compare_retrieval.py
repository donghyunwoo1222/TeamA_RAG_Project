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
unfiltered. bm25 / vector use one union filter for multi-model questions; hybrid follows
--multi-model (per_model = one search per model fused with RRF + per-model evidence guarantee,
union = one union-filter search; retrieve.search_question).

--retriever hybrid: retrieve.HybridRetriever (BM25 + vector of each --embedder, RRF). Grid over
--k-rrf, --hybrid-candidates, --weights (BM25:Vector) and --multi-model; non-default settings are
added to the label, e.g. "hybrid-gemini k20 c50 w1:2 [union]". --only-multi keeps only questions
with two or more target models.

--retriever rerank: search C, the hybrid grid above re-ranked by retrieve.Reranker
(bge-reranker-v2-m3) over --rerank-top-n x --rerank-input (text = small chunk, parent = parent text).
Adds a per-stage latency table (bm25 / embed_query / vector / rrf / rerank), the largest first-hit
rank changes against the hybrid base (--rerank-base) and a top-1 score abstention table.

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py \\
        --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_B.jsonl \\
        --parents pipelines/jb/artifacts/chunks_B.jsonl \\
        --questions eval/dev-questions.jsonl pipelines/jb/artifacts/jb_questions.jsonl pipelines/jb/artifacts/jb_eval.jsonl \\
        --retriever bm25 vector --embedder openai kure --model-filter on off \\
        --log pipelines/jb/artifacts/compare_retrieval.jsonl

--retriever vector: chunk vectors come from pipelines/jb/embed.py (cache under data/.indexes/jb/,
rebuilt only when the chunk file hash changes). --text-field text embeds `text` instead of
`embed_text` (E1 re-check; vector labels get a "[text]" suffix). --focus lists the question ids
of the separate bm25 vs vector rank table.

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
from pipelines.jb import embed as emb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402

ROOT = cp.ROOT
TOP_K = cp.TOP_K
MRR_K = cp.MRR_K
CANDIDATES = 50  # candidates kept per stage (log, evidence, retrieved_chunk_ids)
DEFAULT_OUT = HERE / "compare_retrieval.md"
DEFAULT_PARENTS = HERE / "chunks_B.jsonl"
DEFAULT_QUESTIONS = [ROOT / "eval" / "dev-questions.jsonl", HERE / "jb_questions.jsonl", HERE / "jb_eval.jsonl"]
RETRIEVERS = ("bm25", "vector", "hybrid", "rerank")
STAGES = ("bm25", "embed_query", "vector", "rrf", "rerank")
FOCUS = ["N04", "N01", "E07", "E04", "Q08"]

fmt = cp.fmt
table = cp.table


class QueryCache:
    """Query vectors per embedder. The first call for a text is a real, timed embed_query call;
    later variants (other chunk files, filter on/off) reuse the vector and that first time."""

    def __init__(self, embedder):
        self.embedder = embedder
        self.store = {}
        self.tokens = 0

    def get(self, text):
        if text not in self.store:
            vector, seconds = rt.timed(self.embedder.embed_query, text)
            self.store[text] = (vector, seconds)
            self.tokens += int(getattr(self.embedder, "last_tokens", 0) or 0)
        return self.store[text]

    def times_ms(self):
        return [s * 1000 for _, s in self.store.values()]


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


def hybrid_suffix(k_rrf, candidates, weights, multi_model):
    parts = []
    if k_rrf != rt.HYBRID_K_RRF:
        parts.append(f"k{k_rrf}")
    if candidates != rt.HYBRID_CANDIDATES:
        parts.append(f"c{candidates}")
    if tuple(weights) != tuple(rt.HYBRID_WEIGHTS):
        parts.append(f"w{weights[0]}:{weights[1]}")
    text = (" " + " ".join(parts)) if parts else ""
    return text + (" [union]" if multi_model == "union" else "")


# ---------------------------------------------------------------- evaluation

def evaluate(retriever, chunks, parents, questions, use_filter, meta, log, qcache=None, multi_model="per_model",
             catalog_boost=False, post=()):
    """post: post-ranking experiments for hybrid, applied in this order:
    "expand" (BM25 query expansion, before the search), "demote" (error tables), "fusion" (same-parent
    chunks); catalog_boost runs last."""
    rows = []
    hybrid = isinstance(retriever, (rt.HybridRetriever, rt.RerankRetriever))
    for q in questions:
        targets, others = rt.question_models(q["question"])
        mask = rt.model_mask(chunks, targets) if use_filter else None
        embed_seconds = None
        detail = None
        if hybrid:
            qvec, embed_seconds = qcache.get(q["question"])
            detail = {}
            query = rt.expand_query(q["question"]) if "expand" in post else q["question"]
            ranked, seconds = rt.timed(rt.search_question, retriever, query, chunks, parents,
                                       targets if use_filter else None, CANDIDATES, qvec, multi_model, detail)
            if "demote" in post:
                ranked = rt.demote_error_sections(ranked, chunks, q["question"])
            if "fusion" in post:
                ranked = rt.section_fusion(ranked, chunks, parents)
            if catalog_boost:
                sources = rt.attribute_sources(q["question"], targets)
                bonus = 1.0 if isinstance(retriever, rt.RerankRetriever) else None  # re-ranker score scale
                ranked = rt.catalog_boost(ranked, chunks, sources, mask, bonus=bonus)[:CANDIDATES]
        elif qcache is not None:
            qvec, embed_seconds = qcache.get(q["question"])
            ranked, seconds = rt.timed(retriever.search, q["question"], mask, CANDIDATES, query_vector=qvec)
        else:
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
            "embed_seconds": embed_seconds,
        }
        if detail is not None:
            stage_ms = {s: v * 1000 for s, v in detail.get("timings", {}).items()}
        elif qcache is not None:
            stage_ms = {"vector": seconds * 1000}
        else:
            stage_ms = {"bm25": seconds * 1000}
        if embed_seconds is not None:
            stage_ms["embed_query"] = embed_seconds * 1000
        row["stage_ms"] = stage_ms
        rows.append(row)
        if log is not None:
            record = rt.new_record(
                q["question"], request_id=f"{meta['question_set']}:{q['id']}:{meta['name']}:{meta['retriever']}:{meta['filter']}",
                question_id=q["id"], **meta, models=sorted(targets), out_of_scope_models=sorted(others),
                filter_applied=mask is not None,
            )
            if hybrid:
                record["hybrid_config"] = {**retriever.config(), "multi_model": multi_model}
                rt.add_hybrid_detail(record, detail, chunks, keep=CANDIDATES)
                record["timings_ms"]["search_total"] = round(seconds * 1000, 3)
            else:
                stage = "vector" if meta["retriever"].startswith("vector") else meta["retriever"]
                rt.add_stage(record, stage, ranked, chunks, seconds)
            if embed_seconds is not None:
                record["timings_ms"]["embed_query"] = round(embed_seconds * 1000, 3)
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
    embed = [r["embed_seconds"] * 1000 for r in rows if r.get("embed_seconds") is not None]
    s["embed_ms_median"] = statistics.median(embed) if embed else None
    s["embed_ms_p95"] = percentile(embed, 95)
    return s


# ---------------------------------------------------------------- report

def answerable(q):
    return q.get("answerable", bool(q.get("gold")))


def short_doc(document_id):
    """MAN-LASER-CVL2508 -> LASER, QSG-LASER-CVL2480 -> QSG-LASER; other ids as is."""
    parts = document_id.split("-")
    if len(parts) < 2:
        return document_id
    return f"QSG-{parts[1]}" if parts[0] == "QSG" else parts[1]


def report_set(name, questions, variants):
    out = [f"## 질문셋 `{name}` ({len(questions)}개, 답 있음 {sum(answerable(q) for q in questions)}개)", ""]
    out += ["### 요약", ""]
    header = ["청크", "검색기", "필터", "단위 수", "Hit@1", f"Hit@{TOP_K}", "MRR", f"Evidence@{TOP_K}",
              f"Model@{TOP_K}", f"부모 토큰@{TOP_K}", "Ans top1", "NoAns top1", "검색 ms 중앙값", "P95",
              "질문 임베딩 ms 중앙값", "P95"]
    rows = []
    for v in variants:
        s = v["summary"]
        rows.append([v["name"], v["retriever"], v["filter"], v["units"], fmt(s["hit1"]), fmt(s["hit5"]),
                     fmt(s["mrr"]), fmt(s["evidence5"]), fmt(s["model5"]), f"{s['evidence_tokens']:,.0f}",
                     fmt(s["ans_top1"]), fmt(s["noans_top1"]), fmt(s["ms_median"], 1), fmt(s["ms_p95"], 1),
                     fmt(s["embed_ms_median"], 1), fmt(s["embed_ms_p95"], 1)])
    out += table(header, rows)

    staged = [v for v in variants if any(r.get("stage_ms") for r in v["rows"])]
    if staged:
        out += ["", "### 단계별 검색 시간 ms (질문당 중앙값 / P95, 합계는 질문마다 단계 합의 중앙값 / P95)", ""]
        header = ["청크", "검색기", "필터"] + list(STAGES) + ["합계"]
        rows = []
        for v in staged:
            cells = []
            for stage in STAGES:
                values = [r["stage_ms"][stage] for r in v["rows"] if stage in r["stage_ms"]]
                cells.append(f"{fmt(statistics.median(values), 1)} / {fmt(percentile(values, 95), 1)}" if values else "-")
            totals = [sum(r["stage_ms"].values()) for r in v["rows"]]
            cells.append(f"{fmt(statistics.median(totals), 1)} / {fmt(percentile(totals, 95), 1)}")
            rows.append([v["name"], v["retriever"], v["filter"]] + cells)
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
        gold = ", ".join(f"{short_doc(g['document_id'])} p{g['pdf_page']}" for g in q.get("gold") or []) or "없음"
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


def cell(r):
    return f"{r['rank'] or '-'} · {r['evidence_rank'] or '-'}" if r["answerable"] else f"({r['top1_score']:.2f})"


def report_focus(sets, focus):
    """bm25 vs vector ranks of the focus questions, one table per filter mode."""
    out = []
    found = [(name, q, i, variants) for name, questions, variants in sets
             for i, q in enumerate(questions) if q["id"] in focus]
    found.sort(key=lambda item: focus.index(item[1]["id"]))
    if not found:
        return out
    variants = found[0][3]
    for mode in dict.fromkeys(v["filter"] for v in variants):
        cols = [j for j, v in enumerate(variants) if v["filter"] == mode]
        out += [f"## 대표 질문 bm25 대 vector (필터 {mode}, 첫 적중 순위 · 근거 적중 순위)", ""]
        header = ["질문", "질문셋", "유형", "질문 내용"] + [f"{variants[j]['name']} {variants[j]['retriever']}" for j in cols]
        rows = []
        for name, q, i, vs in found:
            text = q["question"] if len(q["question"]) <= 40 else q["question"][:40] + "…"
            rows.append([q["id"], name, q.get("type", ""), text] + [cell(vs[j]["rows"][i]) for j in cols])
        out += table(header, rows) + [""]
    return out


def report_cost(index_info, qcaches):
    out = ["## 색인 비용 (청크 임베딩)", ""]
    header = ["모델", "청킹", "색인 텍스트", "청크 수", "차원", "장치", "임베딩 시간 s", "API 토큰", "예상 비용 USD", "캐시"]
    rows = [[m["model"], m["chunking"], m["text_field"], m["count"], m["dim"], m.get("device", "-"),
             f"{m['build_seconds']:.1f}", f"{m['tokens']:,}" if m.get("tokens") is not None else "-",
             f"{m['cost_usd']:.4f}" if m.get("cost_usd") is not None else "-",
             "이번 실행에서 생성" if built else f"재사용({m['created_at']} 생성)"] for m, built in index_info]
    out += table(header, rows)
    out += ["", "임베딩 시간·토큰·비용은 캐시를 만든 실행의 값(.json 메타)입니다. 비용은 text-embedding-3-small "
            f"${emb.OPENAI_USD_PER_1M} / 1M 토큰, gemini-embedding-2 ${emb.GEMINI_USD_PER_1M} / 1M 토큰(텍스트 입력, "
            "구글 공식 표가 아니라 집계 사이트 값)으로 계산했습니다. 토큰은 API가 돌려준 값입니다. "
            "KURE-v1은 로컬 실행이라 API 비용이 없습니다.", ""]
    if qcaches:
        out += ["## 질문 임베딩 시간 (질문마다 첫 호출 1회, 두 질문셋 합계)", ""]
        header = ["모델", "질문 수", "중앙값 ms", "P95 ms", "최대 ms", "API 토큰"]
        rows = []
        for key, qc in qcaches.items():
            times = qc.times_ms()
            tokens = qc.tokens if qc.embedder.usd_per_1m is not None else None
            rows.append([qc.embedder.name, len(times), fmt(statistics.median(times) if times else None, 1),
                         fmt(percentile(times, 95), 1), fmt(max(times) if times else None, 1),
                         f"{tokens:,}" if tokens is not None else "-"])
        out += table(header, rows) + [""]
    return out


def best_threshold(ans, noans, max_false=1):
    """Threshold (reject when top-1 < t) that rejects the most no-answer questions with at most
    `max_false` answerable rejections; ties -> fewer false rejections, then the widest gap midpoint."""
    values = sorted(set(ans) | set(noans))
    cuts = [(a + b) / 2 for a, b in zip(values, values[1:])] + ([values[0] - 1e-9] if values else [])
    best = None
    for t in cuts:
        false = sum(a < t for a in ans)
        hit = sum(n < t for n in noans)
        if false > max_false:
            continue
        key = (hit, -false)
        if best is None or key > best[0]:
            best = (key, t, hit, false)
    return best


def report_abstain(sets):
    out = ["## 거절 신호: 1위 점수 분포 (필터 on)", "",
           "검색 A는 Vector 코사인, B는 RRF 점수, C는 re-ranker 점수입니다. 임계값은 3절 규칙(부당 거절 1건 이하에서 "
           "답 없는 질문을 가장 많이 거절)으로 고른 값이며 범위 밖 모델 질문(규칙으로 먼저 거절)도 포함한 단순 계산입니다.", ""]
    header = ["질문셋", "검색기", "답 있음 최소", "답 있음 5번째 낮은 값", "답 없음 최대", "임계값", "답 없음 거절", "부당 거절"]
    rows = []
    for name, _, variants in sets:
        for v in variants:
            if v["filter"] != "on":
                continue
            ans = [r["top1_score"] for r in v["rows"] if r["answerable"]]
            noans = [r["top1_score"] for r in v["rows"] if not r["answerable"]]
            if not noans:
                continue
            best = best_threshold(ans, noans)
            low = sorted(ans)
            rows.append([name, v["retriever"], f"{low[0]:.4f}", f"{low[min(4, len(low) - 1)]:.4f}", f"{max(noans):.4f}",
                         f"{best[1]:.4f}" if best else "-", f"{best[2]}/{len(noans)}" if best else "-",
                         str(best[3]) if best else "-"])
    return out + table(header, rows) + [""]


def report_rank_changes(sets, base_label=None, n=3):
    """Largest first-hit rank changes of one rerank variant against its hybrid base (filter on)."""
    import re

    changes, chosen = [], None
    for name, questions, variants in sets:
        reranks = [v for v in variants if v["retriever"].startswith("rerank-") and v["filter"] == "on"]
        if base_label:
            reranks = [v for v in reranks if v["retriever"] == base_label]
        if not reranks:
            continue
        new = reranks[0]
        chosen = new["retriever"]
        base_name = re.sub(r" n\d+ \[\w+\]", "", new["retriever"]).replace("rerank-", "hybrid-", 1)
        base = next((v for v in variants if v["retriever"] == base_name and v["filter"] == "on"
                     and v["name"] == new["name"]), None)
        if base is None:
            continue
        for q, b, r in zip(questions, base["rows"], new["rows"]):
            if not q.get("answerable", bool(q.get("gold"))):
                continue
            before, after = b["rank"] or MRR_K + 1, r["rank"] or MRR_K + 1
            changes.append((before - after, name, q, b, r))
    if not changes:
        return []
    out = [f"## Re-ranking으로 순위가 크게 바뀐 질문 (`{chosen}` 대 같은 설정의 Hybrid, 필터 on)", "",
           f"첫 적중 순위 · 근거 적중 순위, - = 상위 {MRR_K}개 밖(차이 계산은 {MRR_K + 1}위로 봄)", ""]
    header = ["구분", "질문", "질문셋", "유형", "질문 내용", "Hybrid", "Re-rank", "변화"]
    rows = []
    better = sorted([c for c in changes if c[0] > 0], key=lambda c: -c[0])[:n]
    worse = sorted([c for c in changes if c[0] < 0], key=lambda c: c[0])[:n]
    for label, group in (("좋아짐", better), ("나빠짐", worse)):
        for delta, name, q, b, r in group:
            text = q["question"] if len(q["question"]) <= 40 else q["question"][:40] + "…"
            rows.append([label, q["id"], name, q.get("type", ""), text, cell(b), cell(r), f"{delta:+d}"])
    moved = sum(1 for c in changes if c[0])
    out += table(header, rows)
    out += ["", f"답 있는 질문 {len(changes)}개 중 첫 적중 순위가 바뀐 질문 {moved}개(좋아짐 "
            f"{sum(c[0] > 0 for c in changes)}, 나빠짐 {sum(c[0] < 0 for c in changes)}).", ""]
    return out


def report(sets, args, notes, index_info=(), qcaches=None):
    out = [
        "# 검색 구성 비교",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M}",
        "- 입력: " + ", ".join(f"`{c.name}` (부모 `{p.name if p else '자기 자신'}`)" for c, p in args.pairs),
        f"- 색인 텍스트: bm25 `embed_text`, vector `{args.text_field}`",
        "- bm25: BM25Okapi + kiwipiepy NN*·VV*·VA*·SL·SN, 모델 코드는 한 토큰, 질의 확장 없음(retrieve.BM25Retriever)",
        "- vector: 정규화한 벡터의 내적(코사인) 정확 검색(retrieve.VectorRetriever), 필터는 bm25와 같은 마스크. "
        "vector-openai = text-embedding-3-small(1,536), vector-kure = nlpai-lab/KURE-v1(1,024): 접두어 없음. "
        "vector-gemini = gemini-embedding-2(1,536으로 줄여 받고 다시 정규화), task_type 없이 접두어 사용: "
        "문서 `title: {절 경로} | text: {본문}`(embed_text 머리말 줄을 title로), 질문 `task: search result | query: {질문}`. "
        "vector-gemini-raw = 같은 모델에 접두어 없이 원문 그대로",
        "- hybrid: BM25와 vector 각각 상위 c개 후보를 가중 RRF(score = Σ w / (k + rank))로 합침(retrieve.HybridRetriever). "
        f"기본 k={rt.HYBRID_K_RRF}, c={rt.HYBRID_CANDIDATES}, BM25:Vector={rt.HYBRID_WEIGHTS[0]}:{rt.HYBRID_WEIGHTS[1]}. "
        "다중 모델 질문은 per_model(모델별 hybrid 검색 → RRF → 모델마다 상위 5개 부모 안에 근거 1개 이상 보장)이 기본, "
        "[union]은 합집합 필터 한 번 검색. hybrid 검색 ms는 BM25+vector+RRF(질문 임베딩 제외)",
        "- vector의 검색 ms는 질문 벡터가 있는 상태의 내적+마스크+정렬 시간. 질문 임베딩 ms는 질문마다 처음 한 번 실제로 호출한 시간"
        "(다른 청킹·필터 변형은 같은 벡터와 같은 시간을 재사용)",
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
    if index_info or qcaches:
        out += report_cost(index_info, qcaches)
    if args.focus:
        out += report_focus(sets, args.focus)
    if any(v["retriever"].startswith("rerank-") for _, _, vs in sets for v in vs):
        out += report_rank_changes(sets, args.rerank_base)
        out += report_abstain(sets)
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
    parser.add_argument("--embedder", nargs="+", choices=emb.EMBEDDERS + emb.EXTRA_EMBEDDERS,
                        default=list(emb.EMBEDDERS),
                        help="embedding backends for --retriever vector")
    parser.add_argument("--text-field", choices=("embed_text", "text"), default="embed_text",
                        help="chunk field embedded for vector (bm25 always uses embed_text)")
    parser.add_argument("--focus", nargs="*", default=FOCUS, help="question ids for the bm25 vs vector table")
    parser.add_argument("--k-rrf", type=int, nargs="+", default=[rt.HYBRID_K_RRF])
    parser.add_argument("--hybrid-candidates", type=int, nargs="+", default=[rt.HYBRID_CANDIDATES])
    parser.add_argument("--weights", nargs="+", default=[f"{rt.HYBRID_WEIGHTS[0]}:{rt.HYBRID_WEIGHTS[1]}"],
                        help="BM25:Vector RRF weights, e.g. 1:1 1:2 2:1")
    parser.add_argument("--multi-model", nargs="+", choices=rt.MULTI_MODEL_MODES, default=["per_model"])
    parser.add_argument("--rerank-top-n", type=int, nargs="+", default=[rt.RERANK_TOP_N])
    parser.add_argument("--rerank-input", nargs="+", choices=rt.RERANK_INPUTS, default=["text"],
                        help="re-ranker input: small-chunk text or parent text")
    parser.add_argument("--rerank-batch", type=int, default=rt.RERANK_BATCH)
    parser.add_argument("--rerank-max-length", type=int, default=rt.RERANK_MAX_LENGTH)
    parser.add_argument("--rerank-base", help="rerank label compared with its hybrid base in the rank-change "
                        "table (default: the first rerank variant)")
    parser.add_argument("--only-multi", action="store_true", help="only questions with 2+ target models")
    parser.add_argument("--model-filter", nargs="+", choices=("on", "off"), default=["on", "off"])
    parser.add_argument("--catalog-boost", action="store_true",
                        help="hybrid only: spec questions (retrieve.attribute_sources) add the catalog source "
                             "pages as one more RRF list (retrieve.catalog_boost). Off by default; label gets ' +catalog'")
    parser.add_argument("--post", nargs="*", choices=("expand", "demote", "fusion"), default=[],
                        help="hybrid only, off by default: expand = BM25 query expansion (retrieve.expand_query), "
                             "demote = error-table sections x0.5 for non-error questions, fusion = same-parent "
                             "chunks add 0.5 x their best 2 sibling scores. Label gets ' +<name>'")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--log", type=Path, help="per-question JSONL log")
    parser.add_argument("--quiet", action="store_true", help="do not echo the report to stdout")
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

    rerankers = {}  # top_n -> Reranker (one CrossEncoder shared by all)
    if "rerank" in retrievers:
        try:
            for top_n in dict.fromkeys(args.rerank_top_n):
                rerankers[top_n] = rt.Reranker(top_n=top_n, batch_size=args.rerank_batch,
                                               max_length=args.rerank_max_length)
        except ImportError as error:
            print(f"skip rerank: {error}")
            notes.append(f"rerank 건너뜀: sentence-transformers를 불러올 수 없음({error}). 구현만 있고 실행하지 못함")
            retrievers.remove("rerank")
        else:
            r = next(iter(rerankers.values()))
            notes.append(f"rerank: `{r.model_name}` CrossEncoder, 장치 {r.device}, 배치 {r.batch_size}, "
                         f"max_length {r.max_length} 토큰(넘는 입력은 잘림). Hybrid 상위 top_n개만 재정렬하고 그 아래는 Hybrid 순서 그대로")

    tokenizer = None
    if {"bm25", "hybrid", "rerank"} & set(retrievers):
        tokenizer, reason = rt.make_bm25_tokenizer()
        if tokenizer is None:
            raise SystemExit(f"bm25 unavailable: {reason}")

    embedders = {}  # key -> embedder
    if {"vector", "hybrid", "rerank"} & set(retrievers):
        for key in dict.fromkeys(args.embedder):
            embedder, reason = emb.make_embedder(key)
            if embedder is None:
                print(f"skip embedder {key}: {reason}")
                notes.append(f"임베딩 `{key}` 건너뜀: {reason}")
            else:
                embedders[key] = embedder
    qcaches = {key: QueryCache(e) for key, e in embedders.items()}
    suffix = "" if args.text_field == "embed_text" else f"[{args.text_field}]"

    indexes = []  # (name, retriever label, chunks, parents, retriever, query cache, multi_model)
    grid = [(k, c, tuple(int(x) for x in w.split(":")), mm) for k in args.k_rrf for c in args.hybrid_candidates
            for w in args.weights for mm in args.multi_model]
    index_info = []  # (cache meta, built in this run)
    for chunks_path, parents_path in args.pairs:
        chunks, parents = rt.load_chunks(chunks_path, parents_path)
        n_parents = len({rt.parent_of(c, parents)["chunk_id"] for c in chunks})
        print(f"{chunks_path.name}: {len(chunks)} chunks, {n_parents} parents")
        bm25 = make_retriever("bm25", chunks, tokenizer) if tokenizer is not None else None
        vectors = {}
        if embedders:
            chunking = chunks_path.stem.removeprefix("chunks_") + ("" if not suffix else f"-{args.text_field}")
            for key, embedder in embedders.items():
                matrix, meta, built = emb.load_or_build(embedder, chunks, chunks_path, chunking, args.text_field)
                state = "built" if built else "cache"
                cost = f", {meta['tokens']:,} tokens, ${meta['cost_usd']:.4f}" if meta.get("tokens") is not None else ""
                print(f"  {key} {chunking}: {state}, {meta['build_seconds']:.1f}s{cost}")
                index_info.append((meta, built))
                vectors[key] = rt.VectorRetriever(matrix, embedder)
        for name in retrievers:
            if name == "bm25":
                indexes.append((chunks_path.stem, name, chunks, parents, bm25, None, None))
            elif name == "vector":
                for key, vector in vectors.items():
                    indexes.append((chunks_path.stem, f"vector-{key}{suffix}", chunks, parents, vector, qcaches[key], None))
            elif name == "hybrid":
                for key, vector in vectors.items():
                    for k_rrf, cand, weights, mm in grid:
                        label = (f"hybrid-{key}{suffix}" + hybrid_suffix(k_rrf, cand, weights, mm)
                                 + "".join(f" +{p}" for p in args.post)
                                 + (" +catalog" if args.catalog_boost else ""))
                        retriever = rt.HybridRetriever(bm25, vector, k_rrf=k_rrf, candidates=cand, weights=weights)
                        indexes.append((chunks_path.stem, label, chunks, parents, retriever, qcaches[key], mm))
            else:
                texts = {field: rt.rerank_texts(chunks, parents, field) for field in dict.fromkeys(args.rerank_input)}
                for key, vector in vectors.items():
                    for k_rrf, cand, weights, mm in grid:
                        base = rt.HybridRetriever(bm25, vector, k_rrf=k_rrf, candidates=cand, weights=weights)
                        for top_n, reranker in rerankers.items():
                            for field, field_texts in texts.items():
                                label = (f"rerank-{key}{suffix} n{top_n} [{field}]"
                                         + hybrid_suffix(k_rrf, cand, weights, mm)
                                         + (" +catalog" if args.catalog_boost else ""))
                                retriever = rt.RerankRetriever(base, reranker, field_texts)
                                indexes.append((chunks_path.stem, label, chunks, parents, retriever, qcaches[key], mm))

    log = None
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        log = args.log.open("w", encoding="utf-8")
    try:
        sets = []
        for qpath in args.questions:
            questions = rt.read_jsonl(qpath)
            if args.only_multi:
                questions = [q for q in questions if len(rt.question_models(q["question"])[0]) >= 2]
            out_of_scope = [q["id"] for q in questions if rt.question_models(q["question"])[1]]
            if out_of_scope:
                notes.append(f"`{qpath.name}` 범위 밖 모델 코드가 있는 질문: {', '.join(out_of_scope)}")
            variants = []
            for name, rname, chunks, parents, retriever, qcache, mm in indexes:
                for mode in filters:
                    meta = {"question_set": qpath.name, "name": name, "retriever": rname, "filter": mode}
                    rows = evaluate(retriever, chunks, parents, questions, mode == "on", meta, log, qcache,
                                    mm or "per_model", args.catalog_boost and rname.startswith(("hybrid-", "rerank-")),
                                    tuple(args.post) if rname.startswith("hybrid-") else ())
                    variants.append({"name": name, "retriever": rname, "filter": mode, "units": len(chunks),
                                     "rows": rows, "summary": summarize(rows)})
            sets.append((qpath.name, questions, variants))
    finally:
        if log is not None:
            log.close()

    text = report(sets, args, notes, index_info, qcaches)
    if not args.quiet:
        print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
