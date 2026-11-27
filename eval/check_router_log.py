"""Replay router / ask_slots parent picks of past answer() calls without any API call.

    .venv/Scripts/python.exe eval/check_router_log.py --since 2026-11-26T23:5
    .venv/Scripts/python.exe eval/check_router_log.py --log data/.logs/jb/retrieval.jsonl --limit 200

For every line of the retrieval log (data/.logs/jb/retrieval.jsonl) whose ts starts at or after --since:
- candidates: the recorded final ranking (stages.rerank, else stages.hybrid) mapped onto jb.current_index()
  and turned into parents with retrieve.to_evidence(..., SEARCH_K) - what _answer() hands to the router.
- recompute with the current code: route_search(question, index, models, None) (BM25 only: the question
  vector is not in the log) -> route_slots(..., k) -> ask_slots(..., k + route extra), k = recorded llm_k.k.
- compare with the recorded values: router.added (+ assist.router.added = route parents; older logs:
  route.added / route.parents) and llm_k.ask_slots.parents.
  A difference whose recorded parent never shows up among the BM25 route hits (or router.hits marks it "by":
  "vector") is counted as "vector-only" (a route hit the replay cannot see).
Lines without the expected fields (abstentions, compound questions, older logs, unknown chunk ids) are skipped
and counted by reason. Output: Korean markdown tables on stdout; no file is written.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_LOG = ROOT / "data" / ".logs" / "jb" / "retrieval.jsonl"


def read_log(path, since, limit):
    """Yield (line number, record or None) for lines with ts >= since (None = JSON parse failure)."""
    count = 0
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            if rec is not None and since and str(rec.get("ts") or "") < since:
                continue
            if rec is None and since:
                continue        # a broken line has no ts: only counted without --since
            yield number, rec
            count += 1
            if limit and count >= limit:
                return


def recorded_route(rec):
    """(router added, router parents, error) as logged. Current logs: record["router"] (added / error) and
    record["assist"]["router"]["added"] (= route_slots parents); older logs also had record["route"]
    (added / parents / error), which is still read when present."""
    old = rec.get("route")
    if isinstance(old, dict):
        return list(old.get("added") or []), list(old.get("parents") or []), old.get("error")
    router = rec.get("router") or {}
    assist = (rec.get("assist") or {}).get("router") or {}
    return list(router.get("added") or []), list(assist.get("added") or []), router.get("error")


def recorded_values(rec):
    """(route added, route parents, ask parents, route hits log or None) as logged."""
    added, parents, _error = recorded_route(rec)
    ask = ((rec.get("llm_k") or {}).get("ask_slots") or {})
    hits = (rec.get("router") or {}).get("hits") or None
    return added, parents, list(ask.get("parents") or []), hits


def skip_reason(rec):
    if rec is None:
        return "JSON 파싱 실패"
    if not rec.get("question"):
        return "question 없음"
    if not isinstance(rec.get("llm_k"), dict) or "k" not in rec["llm_k"]:
        return "llm_k 없음 (답변 LLM 미호출·예전 로그)"
    if rec.get("compound"):
        return "compound 질문 (router 미적용)"
    stages = rec.get("stages") or {}
    if not any(isinstance(stages.get(s), list) and stages[s] for s in ("rerank", "hybrid")):
        return "stages.rerank/hybrid 없음"
    if recorded_route(rec)[2]:
        return "기록된 router 오류"
    return None


def replay(rec, index, chunk_pos):
    """(route added, route parents, ask parents, BM25 route-hit parents) with the current code, or a skip reason."""
    import pipelines.jb as jb
    from pipelines.jb import retrieve as rt

    stages = rec["stages"]
    stage = "rerank" if isinstance(stages.get("rerank"), list) and stages["rerank"] else "hybrid"
    ranked = []
    for row in stages[stage]:
        i = chunk_pos.get(row.get("chunk_id"))
        if i is None:
            return "현재 인덱스에 없는 chunk_id"
        ranked.append((i, float(row.get("score") or 0.0)))
    chunks, parents = index.chunks, index.parents
    question = rec["question"]
    targets = list(rec.get("models") or [])
    k = int(rec["llm_k"]["k"] or 0)
    candidates, _ids = rt.to_evidence(ranked, chunks, parents, jb.SEARCH_K, jb.MAX_RETRIEVED_IDS)

    llm_candidates, extra_k = candidates, 0
    route_added, route_parents, bm25_parents = [], [], set()
    if jb.DEFAULTS.get("router") and k:
        route_hits = jb.route_search(question, index, targets, None)
        for hits in route_hits.values():
            bm25_parents.update(rt.parent_of(chunks[h[0]], parents)["chunk_id"] for h in hits)
        if route_hits:
            llm_candidates, routed = jb.route_slots(candidates, jb.route_indices(route_hits), chunks, parents, k)
            route_added = list(routed.get("added") or [])
            route_parents = list(routed.get("parents") or [])
            extra_k += routed.get("extra", 0)
    ask_parents = []
    if len(targets) < 2 and k and (jb.DEFAULTS.get("llm_evidence") or {}).get("ask_slots"):
        _cands, slots = jb.ask_slots(question, llm_candidates, index, targets, k + extra_k)
        ask_parents = list((slots or {}).get("parents") or [])
    return route_added, route_parents, ask_parents, bm25_parents


def vector_only(rec_route, new_route, bm25_parents, hits_log):
    """True when every route parent the replay misses is one BM25 cannot reach (vector hit)."""
    missing = [p for p in rec_route if p not in new_route]
    if not missing:
        return False
    vector_parents = set()
    if hits_log:
        by = {}
        for rows in hits_log.values():
            for row in rows:
                by.setdefault(row.get("parent"), set()).add(row.get("by"))
        vector_parents = {p for p, kinds in by.items() if kinds == {"vector"}}
    return all(p in vector_parents or p not in bm25_parents for p in missing)


def fmt(values):
    return ", ".join(values) if values else "-"


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay router / ask_slots picks from the retrieval log (no API).")
    parser.add_argument("--log", default=str(DEFAULT_LOG), help="retrieval log (default data/.logs/jb/retrieval.jsonl)")
    parser.add_argument("--since", default="", help="ISO time prefix, lines with ts >= this (e.g. 2026-11-26T23:5)")
    parser.add_argument("--limit", type=int, default=0, help="at most this many log lines after --since (0 = all)")
    args = parser.parse_args(argv)

    import pipelines.jb as jb

    index = jb.current_index()
    chunk_pos = {c["chunk_id"]: i for i, c in enumerate(index.chunks)}
    index_run = (getattr(index, "meta", None) or {}).get("index_run_id")

    totals = Counter()
    skipped = Counter()
    other_runs = 0
    mismatches = []
    parents_diff = 0
    for number, rec in read_log(args.log, args.since, args.limit):
        totals["lines"] += 1
        reason = skip_reason(rec)
        result = None if reason else replay(rec, index, chunk_pos)
        if isinstance(result, str):
            reason = result
        if reason:
            skipped[reason] += 1
            continue
        if index_run and rec.get("index_run_id") and rec["index_run_id"] != index_run:
            other_runs += 1
        new_added, new_parents, new_ask, bm25_parents = result
        rec_added, rec_parents, rec_ask, hits_log = recorded_values(rec)
        totals["checked"] += 1
        if rec_parents != new_parents:
            parents_diff += 1
        route_ok, ask_ok = rec_added == new_added, rec_ask == new_ask
        if route_ok and ask_ok:
            totals["match"] += 1
            continue
        # A vector-only route hit changes route parents and the k handed to ask_slots; both differences count
        # as vector-only when the recorded route parents the replay lacks are out of BM25's reach.
        vec = vector_only(rec_parents + rec_added, new_parents + new_added, bm25_parents, hits_log)
        totals["vector-only" if vec else "mismatch"] += 1
        mismatches.append({
            "line": number, "ts": rec.get("ts", ""), "question": rec["question"][:40],
            "kind": "vector-only" if vec else "불일치",
            "what": "+".join(n for n, ok in (("route", route_ok), ("ask", ask_ok)) if not ok),
            "rec": f"route[{fmt(rec_added)}] ask[{fmt(rec_ask)}]",
            "new": f"route[{fmt(new_added)}] ask[{fmt(new_ask)}]",
        })

    print("# router·ask_slots 로그 재현 점검\n")
    print(f"- 로그: `{args.log}`  since: `{args.since or '(전체)'}`  limit: `{args.limit or '(없음)'}`")
    print(f"- 현재 인덱스 index_run_id: `{index_run or '?'}` (다른 run_id로 기록된 비교 줄: {other_runs})")
    print("- 재계산: route_search(벡터 제외, BM25만) → route_slots → ask_slots, 후보 = stages.rerank(없으면 hybrid)\n")
    print("| 구분 | 개수 |")
    print("|---|---:|")
    print(f"| 읽은 줄 | {totals['lines']} |")
    print(f"| 비교한 줄 | {totals['checked']} |")
    print(f"| 일치 | {totals['match']} |")
    print(f"| 불일치 | {totals['mismatch']} |")
    print(f"| vector-only (벡터에서만 나온 router 근거) | {totals['vector-only']} |")
    print(f"| 건너뜀 | {sum(skipped.values())} |")
    print(f"| (참고) route.parents 차이 | {parents_diff} |")
    if skipped:
        print("\n## 건너뛴 이유\n")
        print("| 이유 | 개수 |")
        print("|---|---:|")
        for reason, n in skipped.most_common():
            print(f"| {cell(reason)} | {n} |")
    if mismatches:
        print("\n## 불일치 질문\n")
        print("| 줄 | ts | 구분 | 항목 | 질문(앞 40자) | 기록값 | 재계산값 |")
        print("|---:|---|---|---|---|---|---|")
        for m in mismatches:
            print(f"| {m['line']} | {m['ts']} | {m['kind']} | {m['what']} | {cell(m['question'])} | "
                  f"{cell(m['rec'])} | {cell(m['new'])} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
