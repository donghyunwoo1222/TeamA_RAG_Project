"""Step 1-B: Day-3 구조 후보 추가와 Step 재할당.

입력: pool.jsonl(Step 1), page_signals.jsonl, day3_signals.jsonl(pool_scan이 만든 캐시 — 없거나 PDF·pool_scan.py가 바뀌면 자동으로 다시 만듦)
출력: pool_day3.jsonl, pool_day3.md  (기존 파일은 바꾸지 않음)

- 구조별 후보 수 = ceil(docs/expected-questions-tasks.md 1절 수량 × 1.2)
- 기존 구조는 pool.jsonl에서 표·각주·쪽 경계 신호가 있는 후보를 먼저 옮김(source_pool)
- 새 구조(table_cell, numeric, near_model, figure)는 day3 신호에서 새 후보를 만듦
- 같은 쪽이 두 Step에 가지 않게 하고, 기존 질문이 쓴 쪽은 새 후보에서 뺌

실행: .venv/Scripts/python.exe eval/expected/build_pool_day3.py
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT))
from pool_scan import INKJET, LASER, TARGET_MODELS, load_day3_signals  # noqa: E402

QTY = {"compound": 14, "two_models": 10, "near_model": 8, "table_cell": 12, "numeric": 8,
       "conditional": 6, "false_premise": 4, "undeterminable": 4, "figure": 14,
       "hard_answerable": 5, "unanswerable": 8, "single": 7}
STEP = {"compound": 2, "two_models": 2, "near_model": 2, "table_cell": 3, "numeric": 3, "conditional": 3,
        "false_premise": 3, "undeterminable": 3, "figure": 4, "hard_answerable": 4, "unanswerable": 4, "single": 4}
NEED = {k: math.ceil(v * 1.2) for k, v in QTY.items()}
OLD = ["compound", "two_models", "conditional", "false_premise", "undeterminable", "hard_answerable", "single", "unanswerable"]
# 1절 세부 구성 (1.2배로 나눔)
SUB_NEED = {"compound": {"diff": 9, "three": 2, "same": 3}, "two_models": {"diff": 7, "only": 3},
            "near_model": {"inkjet": 4, "laser": 4}, "figure": {"numbered": 6, "led_icon": 4, "qsg_step": 4},
            "unanswerable": {"external": 3, "price_as": 2, "cert": 1, "elsewhere": 2},
            "single": {"procedure": 3, "condition": 2, "troubleshoot": 2}}

owner: dict[tuple[str, int], int] = {}
model_use: Counter = Counter()


def keys(c):
    return [(p["document_id"], p["pdf_page"]) for p in c["pages"]]


def free(c, step):
    return all(owner.get(k, step) == step for k in keys(c))


def take(c, step):
    for k in keys(c):
        owner[k] = step
    model_use.update(c["models"])


def structural(c) -> bool:
    s = " ".join(c.get("signals", []))
    return c["evidence_form"] in ("table_row", "footnote", "page_split") or any(t in s for t in ("표", "각주", "이어"))


def pick_old(pool):
    out = []
    for st in OLD:
        cs = [c for c in pool if c["structure"] == st and not c.get("excluded")]
        cs.sort(key=lambda c: (not structural(c), c["priority"]))
        subs = {k: math.ceil(v * 1.2) for k, v in SUB_NEED.get(st, {}).items()}
        chosen = []
        for c in cs:  # 세부 구성 먼저 채우고 남는 자리는 순서대로
            if subs.get(c.get("sub"), 0) > 0 and len(chosen) < NEED[st] and free(c, STEP[st]):
                subs[c["sub"]] -= 1
                chosen.append(c); take(c, STEP[st])
        for c in cs:
            if len(chosen) >= NEED[st]:
                break
            if c not in chosen and free(c, STEP[st]):
                chosen.append(c); take(c, STEP[st])
        for c in chosen:
            out.append({"pool_id": "", "structure": st, "sub": c.get("sub", ""), "step": STEP[st],
                        "document_id": c["document_id"], "pages": c["pages"], "models": c["models"],
                        "evidence_form": c["evidence_form"], "note": c["note"],
                        "source_pool": c["pool_id"], "signals": c.get("signals", []),
                        **({"avoid": c["avoid"]} if c.get("avoid") else {})})
    return out


def page_models(r, ps):
    ms = r["models"] or ps.get("related_models") or sorted({m for b in ps.get("branches", []) for m in b["models"]})
    return [m for m in TARGET_MODELS if m in ms]


def best(cands, n, step, used_pages, key=lambda c: 0, dedupe=lambda c: id(c)):
    """미사용 쪽 후보를 먼저 고르고, 부족한 구조만 기존 사용 쪽의 새 사실로 보충한다."""
    chosen, seen = [], set()
    # used_pages = {(쪽, 모델)}. 보충 단계에서는 기존 질문이 그 쪽에서 쓴 모델을 빼고 남는 모델로만
    used_pg = {k for k, _ in used_pages}
    fallback = []
    for c in cands:
        if any(k in used_pg for k in keys(c)):
            ms = [m for m in c["models"] if not any((k, m) in used_pages for k in keys(c))]
            if ms:
                fallback.append({**c, "models": ms})
    buckets = [[c for c in cands if not any(k in used_pg for k in keys(c))], fallback]
    for bucket_no, bucket in enumerate(buckets):
        while len(chosen) < n and bucket:
            bucket.sort(key=lambda c: (key(c), min(model_use[m] for m in c["models"])))
            c = bucket.pop(0)
            if dedupe(c) in seen:
                continue
            if free(c, step) and not any(set(keys(c)) & set(keys(x)) for x in chosen):
                seen.add(dedupe(c))
                c["step"] = step
                if bucket_no:
                    c["used_page_fallback"] = True
                chosen.append(c); take(c, step)
    return chosen


def short(d):
    return d.split("-")[0][0] + d.split("-")[1][0]


def main() -> None:
    pool = [json.loads(l) for l in (OUT / "pool.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    psig = {(r["document_id"], r["pdf_page"]): r["signals"] for r in
            (json.loads(l) for l in (OUT / "page_signals.jsonl").read_text(encoding="utf-8").splitlines())}
    used = json.loads((OUT / "used_pages.json").read_text(encoding="utf-8"))
    used_pages = {((u["document_id"], u["pdf_page"]), m) for u in used for m in (u["models"] or TARGET_MODELS)}
    d3 = load_day3_signals()

    rows = pick_old(pool)
    pg = lambda r: [{"document_id": r["document_id"], "pdf_page": r["pdf_page"]}]

    # near_model (Step 2): 잉크젯 5, 레이저 5
    nm = {"inkjet": [], "laser": []}
    for r in d3:
        for n in r["day3"].get("near_model", []):
            fam = "inkjet" if n["targets"][0] in INKJET else "laser"
            src = "related" if n["text"].startswith("관련 모델") else "branch" if n["text"].startswith(">>") else (
                "table_row" if psig[(r["document_id"], r["pdf_page"])].get("table") else "paren_list")
            nm[fam].append({"structure": "near_model", "sub": fam, "document_id": r["document_id"], "pages": pg(r),
                            "models": n["targets"][:2], "distractor_models": n["near"], "list_kind": src,
                            "evidence_form": "table_row" if psig[(r["document_id"], r["pdf_page"])].get("table") else "body",
                            "note": f"{'/'.join(n['targets'][:2])} 값 — 같은 줄·목록의 {'/'.join(n['near'][:3])}와 혼동: '{n['text'][:70]}'"})
    for fam in nm:
        rows += best(nm[fam], math.ceil(SUB_NEED["near_model"][fam] * 1.2), 2, used_pages,
                     key=lambda c: ["table_row", "paren_list", "branch", "related"].index(c["list_kind"]),
                     dedupe=lambda c: (c["list_kind"], tuple(c["models"]), tuple(c["distractor_models"])))

    # table_cell (Step 3): 열 머리 2개 이상 표의 행 × 열
    tc = []
    for r in d3:
        ps = psig[(r["document_id"], r["pdf_page"])]
        for t in r["day3"].get("table_heads", []):
            ms = t["models"] or page_models(r, ps)
            # 값 열 머리 2개 이상 (설명·원인·조치·용도·레벨 같은 서술 열은 빼고)
            cols = [h for h in t["heads"][1:] if h not in ("설명", "원인", "조치", "용도", "내용")
                    and not h.startswith("레벨") and not any(ch in h for ch in "'\",")]
            rws = [x for x in t["rows"] if x and x not in t["heads"] and not x.isdigit()]
            sub = "model_col" if t["models"] and len(cols) >= 2 else "row_col"
            if len(cols) < 2 and {"원인", "조치"} <= set(t["heads"]):  # 보충: 오류 행 × 원인/조치 열
                cols, sub = ["원인", "조치"], "msg_cause_action"
            if not ms or len(cols) < 2 or not rws:
                continue
            tc.append({"structure": "table_cell", "sub": sub,
                       "document_id": r["document_id"], "pages": pg(r), "models": ms[:2],
                       "evidence_form": "table_cell", "table_heads": t["heads"][:8],
                       "note": f"'{rws[0]}' 행 × '{cols[0]}'/'{cols[1]}' 열 중 한 칸 (열 머리: {' / '.join(cols[:5])})"})
    rows += best(tc, NEED["table_cell"], 3, used_pages,
                 key=lambda c: ["model_col", "row_col", "msg_cause_action"].index(c["sub"]),
                 dedupe=lambda c: (tuple(c["table_heads"]), c["note"] if c["sub"] == "msg_cause_action" else ""))

    # numeric (Step 3): 경계 표현이 붙은 단위 수치 2개 이상
    nu = []
    for r in d3:
        b = r["day3"].get("numeric", {}).get("bounded", [])
        ps = psig[(r["document_id"], r["pdf_page"])]
        ms = page_models(r, ps)
        phys = [x for x in b if not re.search(r"\d\s*(?:자|개)\b|\d\s*(?:자|개)$", x)]  # 글자 수·개수 제한 말고 물리 단위 우선
        if len(b) >= 2 and ms:
            v = (phys + [x for x in b if x not in phys])[:6]
            nu.append({"structure": "numeric", "sub": "physical" if len(phys) >= 2 else "count",
                       "document_id": r["document_id"], "pages": pg(r),
                       "models": ms[:2], "evidence_form": "table_cell" if ps.get("table") else "body",
                       "numeric_values": v,
                       "note": f"'{v[0]}'·'{v[1]}'의 단위와 경계 표현 그대로 묻기"})
    rows += best(nu, NEED["numeric"], 3, used_pages, key=lambda c: (c["sub"] != "physical", -len(c["numeric_values"])),
                 dedupe=lambda c: tuple(c["numeric_values"][:2]))

    # figure (Step 4): 번호 설명 7 · LED·아이콘 5 · QSG 그림 단계 5
    fg = defaultdict(list)
    for r in d3:
        f = r["day3"].get("figure")
        ps = psig[(r["document_id"], r["pdf_page"])]
        if not f:
            continue
        qsg = r["document_id"].startswith("QSG")
        ms = page_models(r, ps) or (INKJET if "INKJET" in r["document_id"] else LASER) if qsg else page_models(r, ps)
        if not ms:
            continue
        caps = [c for c in f["captions"] if re.search(r"[가-힣]{2}", c) and "다음 열에서 계속" not in c]
        led = [c for c in caps if any(w in c for w in ("LED", "표시등"))] or \
              [c for c in caps if "아이콘" in c and "클릭" not in c and "트레이" not in c]
        # 그림 번호 설명: "(1)" 참조나 번호만 있던 줄 + 명사구(절차 문장 "…니다." 제외)
        num = [c for c in caps if re.search(r"\(\d\)", c) or re.match(r"^\d{1,2} [^\d.]", c) and not c.rstrip().endswith("니다.")]
        sub = "qsg_step" if qsg else ("led_icon" if led else ("numbered" if len(num) >= 2 else ""))
        if not sub:
            continue
        lab = led if sub == "led_icon" else (caps if qsg else num)
        fg[sub].append({"structure": "figure", "sub": sub, "document_id": r["document_id"], "pages": pg(r),
                        "models": ms[:2], "evidence_form": "figure", "captions": lab[:6],
                        "note": f"그림의 번호·표시와 설명을 함께 봐야 답하는 항목: '{lab[0] if lab else ''}'"})
    got = []
    for sub, n in SUB_NEED["figure"].items():
        got += best(fg[sub], math.ceil(n * 1.2), 4, used_pages,
                    key=lambda c: -len(c["captions"]), dedupe=lambda c: tuple(c["captions"][:2]))
    # 세부 수량이 모자라면(QSG 쪽이 적음) 나머지 그림 후보로 채움
    seen_pg = {k for c in got for k in keys(c)}
    rest = [c for s in ("numbered", "led_icon") for c in fg[s] if not set(keys(c)) & seen_pg]
    got += best(rest, NEED["figure"] - len(got), 4, used_pages,
                key=lambda c: -len(c["captions"]), dedupe=lambda c: tuple(c["captions"][:2]))
    rows += got

    # id 부여, 순서: Step → 구조
    order = list(STEP)
    rows.sort(key=lambda c: (c["step"], order.index(c["structure"])))
    cnt = Counter()
    pref = {"compound": "CP", "two_models": "TM", "near_model": "NM", "table_cell": "TC", "numeric": "NU",
            "conditional": "KD", "false_premise": "FP", "undeterminable": "UD", "figure": "FG",
            "hard_answerable": "HA", "unanswerable": "UN", "single": "SG"}
    for c in rows:
        cnt[c["structure"]] += 1
        c["pool_id"] = f"D3-{pref[c['structure']]}{cnt[c['structure']]:02d}"
        c.setdefault("source_pool", None)
        c["step"] = STEP[c["structure"]]

    # 검사: 쪽-Step 충돌
    ps_ = defaultdict(set)
    for c in rows:
        for k in keys(c):
            ps_[k].add(c["step"])
    bad = {f"{d}:{p}": sorted(s) for (d, p), s in ps_.items() if len(s) > 1}
    assert not bad, bad

    with open(OUT / "pool_day3.jsonl", "w", encoding="utf-8") as f:
        for c in rows:
            f.write(json.dumps({k: c[k] for k in ["pool_id", "structure", "sub", "step", "document_id", "pages", "models", "note"]}
                               | {k: v for k, v in c.items() if k not in ("pool_id", "structure", "sub", "step", "document_id", "pages", "models", "note")},
                               ensure_ascii=False) + "\n")

    # md
    by_st = Counter(c["structure"] for c in rows)
    moved = Counter(c["structure"] for c in rows if c["source_pool"])
    L = ["# Day-3 후보 pool (Step 1-B)", "", "`build_pool_day3.py`가 만든 `pool_day3.jsonl` 요약.", "",
         "| 구조 | 1절 수량 | 목표(×1.2) | 후보 | 기존 pool에서 | 새 후보 | Step |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for st in order:
        L.append(f"| {st} | {QTY[st]} | {NEED[st]} | {by_st[st]} | {moved[st]} | {by_st[st] - moved[st]} | {STEP[st]} |")
    L.append(f"| 합계 | {sum(QTY.values())} | {sum(NEED.values())} | {len(rows)} | {sum(moved.values())} | {len(rows) - sum(moved.values())} | |")
    L += ["", "| Step | 구조 | 후보 수 | 쪽 수 |", "| --- | --- | --- | --- |"]
    for s in (2, 3, 4):
        cs = [c for c in rows if c["step"] == s]
        sts = ", ".join(f"{st} {by_st[st]}" for st in order if STEP[st] == s)
        L.append(f"| {s} | {sts} | {len(cs)} | {len({k for c in cs for k in keys(c)})} |")
    (OUT / "pool_day3.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    print("\n".join(L))
    print("models:", dict(Counter(m for c in rows for m in c["models"])))
    print("docs:", dict(Counter(short(c["document_id"]) for c in rows if c["document_id"])))
    short_ = [c["pool_id"] for c in rows if by_st[c["structure"]] < NEED[c["structure"]]]
    for st in order:
        if by_st[st] < NEED[st]:
            print("부족:", st, by_st[st], "/", NEED[st])


if __name__ == "__main__":
    main()
