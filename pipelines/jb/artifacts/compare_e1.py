"""Stage-2 step 6: exact MRR per question, E1 header effect, top-5 concentration (-> compare_e1.md).

Usage (repository root):
    .venv/Scripts/python.exe pipelines/jb/artifacts/compare_e1.py pipelines/jb/artifacts pipelines/jb/artifacts/compare_e1.md

<chunks_dir> holds chunks_B.jsonl and chunks_D.jsonl. For B and D it reports
  - exact MRR / Hit@1 / Hit@5 (jb_questions + jb_eval, tfidf + bm25, filter on)
  - E1 check: the same chunks indexed with `embed_text` vs `text` only
  - concentration of the top 5: distinct blocks (sections) and parents, and the share of
    questions whose top 5 all come from one block
"""

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compare_chunks as cc  # noqa: E402
import compare_parse as cp  # noqa: E402

TOP_K = cc.TOP_K


def load(path, field):
    records = cc.read_jsonl(path)
    units = []
    for r in records:
        unit = cc.chunk_unit(r)
        unit["text"] = r[field] or ""
        unit["block"] = r["block_id"]
        units.append(unit)
    return units, cc.load_parents(path, records)


def run(index, questions):
    rows = []
    for q in questions:
        allowed = cp.question_models(q["question"]) or None
        results = index.search(q["question"], allowed)
        gold = q.get("gold") or []
        rank = next((i for i, (u, _) in enumerate(results, 1) if cp.is_hit(u, gold)), None)
        top = [u for u, _ in results[:TOP_K]]
        rows.append({
            "id": q["id"], "answerable": q.get("answerable", bool(gold)), "rank": rank,
            "blocks": len({u["block"] for u in top}),
            "parents": len({u.get("parent") or u["id"] for u in top}),
            "n": len(top),
        })
    return rows


def summary(rows):
    ans = [r for r in rows if r["answerable"]]
    mrr = sum(1 / r["rank"] for r in ans if r["rank"]) / len(ans)
    h1 = sum(r["rank"] == 1 for r in ans) / len(ans)
    h5 = sum(bool(r["rank"]) and r["rank"] <= 5 for r in ans) / len(ans)
    full = [r for r in rows if r["n"] == TOP_K]
    blocks = statistics.mean(r["blocks"] for r in full)
    parents = statistics.mean(r["parents"] for r in full)
    one = sum(r["blocks"] == 1 for r in full) / len(full)
    return h1, h5, mrr, blocks, parents, one


def main():
    chunks_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    question_sets = {name: cc.read_jsonl(HERE / name) for name in ("jb_questions.jsonl", "jb_eval.jsonl")}
    tokenizer, reason = cc.make_bm25_tokenizer()
    if tokenizer is None:
        sys.exit(f"bm25 unavailable: {reason}")
    lines = ["# 2단계 Step 6 보조 측정", "",
             f"- 입력: `{chunks_dir.name}/chunks_B.jsonl`, `chunks_D.jsonl`, 필터 on, 상위 {TOP_K}개 기준",
             "- 몰림: 상위 5개 안의 서로 다른 block_id(절) 수 평균, 부모(D) 기준 서로 다른 수 평균, "
             "상위 5개가 모두 한 절인 질문 비율", ""]
    per_question = {}
    header = "| 전략 | 색인 필드 | 검색기 | 질문셋 | Hit@1 | Hit@5 | MRR | 절 수@5 | 부모 수@5 | 한 절 몰림 |"
    lines += [header, "|" + "---|" * 10]
    for strategy in ("B", "D"):
        for field in ("embed_text", "text"):
            units, _ = load(chunks_dir / f"chunks_{strategy}.jsonl", field)
            indexes = {"tfidf": cc.TfidfIndex(units), "bm25": cc.Bm25Index(units, tokenizer)}
            for retriever, index in indexes.items():
                for name, questions in question_sets.items():
                    rows = run(index, questions)
                    per_question[(strategy, field, retriever, name)] = {r["id"]: r["rank"] for r in rows}
                    h1, h5, mrr, blocks, parents, one = summary(rows)
                    lines.append(f"| {strategy} | {field} | {retriever} | {name} | {h1:.3f} | {h5:.3f} | "
                                 f"{mrr:.4f} | {blocks:.2f} | {parents:.2f} | {one:.3f} |")
    lines += ["", "## 질문별 첫 적중 순위 (jb_eval, 필터 on, - = 10위 밖)", ""]
    keys = [k for k in per_question if k[3] == "jb_eval.jsonl"]
    lines.append("| 질문 | " + " | ".join(f"{s} {f} {r}" for s, f, r, _ in keys) + " |")
    lines.append("|" + "---|" * (len(keys) + 1))
    for qid in per_question[keys[0]]:
        cells = [per_question[k][qid] for k in keys]
        lines.append(f"| {qid} | " + " | ".join("-" if c is None else str(c) for c in cells) + " |")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
