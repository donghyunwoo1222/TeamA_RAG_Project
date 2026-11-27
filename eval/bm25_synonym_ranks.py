"""BM25-only rank of the answer chunk / parent on the current index, the question as is vs jb.bm25_query()
(DEFAULTS["query_synonyms"]), with the question-model filter; plus the brochure route of each question
(route_names, and the route's BM25 rank inside BRO-* chunks). No API call.

    .venv/Scripts/python.exe eval/bm25_synonym_ranks.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines import jb  # noqa: E402
from pipelines.jb import retrieve as rt  # noqa: E402

CASES = [
    ("R2-P15", "DCP-T530DW 잉크병을 한 번 뜯은 뒤에는 얼마 안에 다 써야 하나요?", "MAN-INKJET-CVT830#p374#03"),
    ("R2-P16", "HL-L2464DW 뒤쪽에 종이가 걸렸을 때, 뒷면 커버를 열기 전에 먼저 얼마나 기다려야 하나요?",
     "MAN-LASER-CVL2508#p466#01"),
    ("R2-E07", "HL-L2464DW에서 무선 연결이 끊긴 그림 속 상황을 복구하려면 제어판의 Wi-Fi 버튼 다음에 어떤 메뉴를 "
               "실행하나요?", "MAN-LASER-CVL2508#p495#01"),
    ("JB-BRO-04", "제품 사진 위에 Wireless 표시가 있고, 아래 특징 목록에는 팩스와 1.8인치 컬러 LCD가 함께 적힌 잉크젯 "
                  "모델은 무엇인가요? 같은 사진 위의 나머지 배지도 알려 주세요.", "BRO-INKJET-T830#p4#models#MFC-T930DW"),
]
DEPTH = 300


def ranks(index, query, mask, gold):
    """(chunk rank, parent rank) of gold (a chunk id or a parent id), 1-based; None past DEPTH."""
    chunk_rank = parent_rank = None
    seen = []
    for r, (i, _s) in enumerate(index.bm25.search(query, mask, DEPTH), 1):
        chunk = index.chunks[i]
        pid = rt.parent_of(chunk, index.parents)["chunk_id"]
        if pid not in seen:
            seen.append(pid)
        if chunk_rank is None and gold in (chunk["chunk_id"], pid):
            chunk_rank = r
            parent_rank = seen.index(pid) + 1
            break
    return chunk_rank, parent_rank


def main():
    index = jb.current_index()
    print("index:", index.meta.get("index_run_id"))
    for case, question, gold in CASES:
        targets, _others = rt.question_models(question)
        mask = rt.model_mask(index.chunks, targets)
        query, log = jb.bm25_query(question)
        before, after = ranks(index, question, mask, gold), ranks(index, query, mask, gold)
        print(f"\n{case} models={sorted(targets)} gold={gold}")
        print(f"  synonyms: {log}")
        print(f"  BM25 (chunk, parent) rank  before={before}  after={after}")
        routes = jb.route_names(question)
        print(f"  routes={routes} triggers={jb.route_triggers(question)}")
        if "brochure" in routes:
            hits = jb.route_search(question, index, targets, None, {"routes": ["brochure"], "per_route": 1})
            print("  brochure route BM25 hits:", jb.route_hits_log(hits, index.chunks, index.parents).get("brochure"))
            bmask = [a and b for a, b in zip(jb.route_mask("brochure", index.chunks), mask or [True] * len(index.chunks))]
            print("  brochure-route BM25 rank (photo words kept):",
                  ranks(index, jb.ROUTE_STRIP["brochure"].sub(" ", question), bmask, gold))


if __name__ == "__main__":
    main()
