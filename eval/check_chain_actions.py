"""Chain link Step 2 check: the action phrases (CHAIN_ACTION) of manual troubleshooting tables that resolve to a
parent title, and chain_links() on P1127-02 (MAN-LASER-CVL2508#p476#02 -> "코로나 와이어 청소").

    .venv/Scripts/python.exe -m eval.check_chain_actions
"""
import json
from pathlib import Path

import pipelines.jb as jb

QUESTIONS = Path("data/.eval/portal-20261127/portal-20261127-q.jsonl")


def main():
    parents = {}
    with open(jb.PARENTS_FILE, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                p = json.loads(line)
                parents[p["chunk_id"]] = p
    by_doc = {}
    for p in parents.values():
        by_doc.setdefault(p.get("document_id"), set()).add(p.get("title"))

    tables = [p for p in parents.values() if jb.is_trouble_table(p)]
    phrases = resolved = 0
    for p in tables:
        titles = {t for t in by_doc.get(p["document_id"], ()) if t}
        for group in jb.table_groups(p.get("text"), titles):
            for row in group["rows"]:
                for sentence in jb.CHAIN_SENTENCE_SPLIT.split(row):
                    phrases += len(list(jb.CHAIN_ACTION.finditer(sentence)))
                resolved += len(jb.action_titles(row, titles))
    print(f"trouble tables {len(tables)}, action phrases {phrases}, resolved to a title {resolved}")

    src = parents.get("MAN-LASER-CVL2508#p475#03")      # the parent with the "완전 검게 인쇄됨" row
    print("p475#03 is_trouble_table:", jb.is_trouble_table(src) if src else "missing")
    question = None
    if QUESTIONS.exists():
        for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
            if line.strip() and json.loads(line).get("id") == "P1127-02":
                question = json.loads(line).get("question")
    question = question or "완전 검게 인쇄되는데 어떻게 청소하나요?"
    print("question:", question)
    if src:
        targets = set(src.get("applicable_models") or ())
        evidence = [{"parent_chunk_id": src["chunk_id"], "_record": src}]
        for q in (question, "DCP-L2640DW에서 완전 검게 인쇄됩니다. 어떻게 청소하나요?"):
            _ev, log = jb.chain_links(q, evidence, parents, targets)
            print(q)
            print(json.dumps({k: log.get(k) for k in ("symptom", "links", "actions", "added", "reason")},
                             ensure_ascii=False))


if __name__ == "__main__":
    main()
