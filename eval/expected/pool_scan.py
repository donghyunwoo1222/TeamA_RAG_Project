"""Step 1: 예상 질문 근거 쪽 후보용 쪽별 신호 추출.

data/의 PDF 4개를 pymupdf로 읽어 쪽마다 신호를 뽑고, 공개·비공개 질문이 이미 쓴 쪽을 모읍니다.

출력 (eval/expected/ 아래):
  page_signals.jsonl  쪽마다 {document_id, pdf_page, title, models, signals{...}}
  used_pages.json     공개·비공개 질문이 쓴 (문서, 쪽, 모델, 출처 id) 목록
  (설명서 원문은 파일로 남기지 않음 — build_pool.py가 PDF를 직접 다시 읽음)

실행: .venv/Scripts/python.exe eval/expected/pool_scan.py
"""
from __future__ import annotations

import json
import re
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
try:
    import pymupdf as fitz  # type: ignore
except ImportError:  # pragma: no cover
    import fitz  # type: ignore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
OUT = Path(__file__).resolve().parent

DOCS = ["MAN-INKJET-CVT830", "MAN-LASER-CVL2508", "QSG-INKJET-CVT830", "QSG-LASER-CVL2480"]
TARGET_MODELS = [
    "DCP-T530DW", "DCP-T730DW", "DCP-T830DW", "DCP-T835DW", "MFC-T930DW",
    "HL-L2464DW", "DCP-L2605DW", "DCP-L2640DW", "MFC-L2805DW", "MFC-L2885DW",
]
INKJET = TARGET_MODELS[:5]
LASER = TARGET_MODELS[5:]

MODEL_RE = re.compile(r"(?:DCP|MFC|HL)-[TL]\d{3,4}[A-Z]{0,4}")
# 괄호 안 모델 목록: "(DCP-T730DW/DCP-T735DW/…)" — 줄바꿈 허용
PAREN_RE = re.compile(r"\(\s*((?:DCP|MFC|HL)-[TL]\d{3,4}[A-Z]*(?:\s*/\s*(?:DCP|MFC|HL)-[TL]\d{3,4}[A-Z]*)+)\s*\)")
COUNTRY_WORDS = "한국|인도|필리핀|호주|뉴질랜드|중국|대만|일본|미국|캐나다|유럽|영국|싱가포르|말레이시아|태국|인도네시아|베트남|홍콩|중동|아시아|기타 국가"
COUNTRY_RE = re.compile(rf"(?:\(?(?:{COUNTRY_WORDS})(?:[, 및]+(?:{COUNTRY_WORDS}))*\s*(?:의 경우|제외|에서만|만 해당)\)?)|국가(?:에 따라| 및 지역에 따라)|기타 국가의 경우")
BRANCH_RE = re.compile(r"^>>\s*(.+)$", re.M)
RELATED_RE = re.compile(r"관련 모델\s*:\s*([^\n]+(?:\n(?:DCP|MFC|HL)-[^\n]+)*)")
FOOTDEF_RE = re.compile(r"^\s*(\d{1,2})\s*\n(?=\S)", re.M)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def targets_in(s: str) -> list[str]:
    found = set(MODEL_RE.findall(s.replace("\n", "")))
    return [m for m in TARGET_MODELS if m in found]


def table_like(page) -> tuple[bool, int, int]:
    h = v = 0
    for dr in page.get_drawings():
        for it in dr["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 1 and abs(a.x - b.x) > 20:
                    h += 1
                elif abs(a.x - b.x) < 1 and abs(a.y - b.y) > 5:
                    v += 1
            elif it[0] == "re":
                r = it[1]
                if r.width > 20 and r.height < 2:
                    h += 1
                elif r.height > 5 and r.width < 2:
                    v += 1
    return (h >= 10 and v >= 6), h, v


def superscripts(page) -> list[str]:
    """위첨자 플래그(flags&1)가 있는 숫자 스팬 = 각주 참조 번호."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                t = sp["text"].strip()
                if t and (sp["flags"] & 1) and re.fullmatch(r"\d{1,2}(?:\s*,?\s*\d{1,2})*", t):
                    out.extend(re.findall(r"\d{1,2}", t))
    return sorted(set(out), key=int)


def title_of(text: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    if first.startswith("Home >"):
        return first.split(">")[-1].strip()
    return ""


def scan_manual(doc_id: str) -> list[dict]:
    d = fitz.open(DATA / f"{doc_id}.pdf")
    rows = []
    texts = [d[i].get_text() for i in range(d.page_count)]
    tables = [table_like(d[i]) for i in range(d.page_count)]
    last_title = ""
    for i, text in enumerate(texts):
        page = d[i]
        t = title_of(text)
        starts_new = text.lstrip().startswith("Home >")
        if t:
            last_title = t
        nxt_cont = i + 1 < len(texts) and not texts[i + 1].lstrip().startswith("Home >") and texts[i + 1].strip() != ""
        branches = [norm(b) for b in BRANCH_RE.findall(text)]
        branch_models = [targets_in(b) for b in branches]
        paren = [norm(p) for p in PAREN_RE.findall(text)]
        related = RELATED_RE.search(text)
        sup = superscripts(page)
        footdefs = sorted(set(FOOTDEF_RE.findall(text[len(text) // 2:])), key=int)
        country = sorted(set(norm(c) for c in COUNTRY_RE.findall(text)))
        is_table, h, v = tables[i]
        sig = {
            "table": is_table,
            # 위첨자 참조와 쪽 아래 정의가 둘 다 있거나, 표 쪽에서 아래 정의만 있는 경우(위첨자 플래그가 빠진 PDF)
            "footnotes": sorted(set(sup) & set(footdefs), key=int) if sup else (footdefs if is_table else []),
            "paren_models": [targets_in(p) for p in paren if targets_in(p)],
            "country": country,
            "table_continues": bool(is_table and nxt_cont),
            "continued_from_prev": not starts_new,
            "branches": [{"label": b[:120], "models": m} for b, m in zip(branches, branch_models) if m],
            "related_models": targets_in(related.group(1)) if related else [],
            "chars": len(norm(text)),
        }
        rows.append({
            "document_id": doc_id,
            "pdf_page": i + 1,
            "title": t or f"(이어짐) {last_title}",
            "models": targets_in(text),
            "signals": sig,
        })
    return rows


QSG_STEP_RE = re.compile(r"^\s*([1-9]|1[0-9])\s*$", re.M)
QSG_SUBSTEP_RE = re.compile(r"^\s*([a-h])\s+(\S[^\n]{2,60})$", re.M)


def scan_qsg(doc_id: str) -> list[dict]:
    d = fitz.open(DATA / f"{doc_id}.pdf")
    rows = []
    for i in range(d.page_count):
        text = d[i].get_text()
        paren = [norm(p) for p in PAREN_RE.findall(text)]
        # "(MFC-T930DW / MFC-T935DW)" 처럼 공백 섞인 목록도 잡음
        paren += [norm(p) for p in re.findall(r"\(\s*((?:DCP|MFC|HL)-[^()]{4,120})\)", text) if "/" in p]
        steps = sorted(set(QSG_STEP_RE.findall(text)), key=int)
        substeps = [f"{a} {norm(b)[:40]}" for a, b in QSG_SUBSTEP_RE.findall(text)]
        model_lines = [norm(l)[:100] for l in text.splitlines() if targets_in(l)]
        rows.append({
            "document_id": doc_id,
            "pdf_page": i + 1,
            "title": f"QSG p.{i + 1}",
            "models": targets_in(text),
            "signals": {
                "table": table_like(d[i])[0],
                "qsg_steps": steps,
                "qsg_substeps": substeps[:20],
                "paren_models": [targets_in(p) for p in dict.fromkeys(paren) if targets_in(p)],
                "model_lines": model_lines[:20],
                "country": sorted(set(norm(c) for c in COUNTRY_RE.findall(text))),
                "chars": len(norm(text)),
            },
        })
    return rows


# ---------------- 이미 쓴 쪽 수집 ----------------
EVAL = ROOT / "eval"


def page_ref(e) -> tuple[str, int] | None:
    if isinstance(e, dict) and "document_id" in e:
        return e["document_id"], int(e["pdf_page"])
    if isinstance(e, str) and ":" in e:
        a, b = e.split(":")
        return a, int(b)
    return None


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


# practice-questions.jsonl에는 gold가 없어 질문의 사실이 있는 쪽을 직접 찾아 고정함 (PDF 검색으로 확인)
PRACTICE_GOLD = {
    "Q01": [("MAN-INKJET-CVT830", ["저소음 모드"])],
    "Q02": [("MAN-INKJET-CVT830", ["ADF 길이", "297mm보다 큰 문서"])],
    "Q03": [("MAN-INKJET-CVT830", ["다용도 용지함", "용지 걸림"])],
    "Q04": [("MAN-INKJET-CVT830", ["0.0.0.0"])],
    "Q05": [("MAN-LASER-CVL2508", ["인쇄 속도", "HL-L2464DW"])],
    "Q06": [("MAN-LASER-CVL2508", ["최대 50매", "인쇄면이 위로"])],
    "Q07": [("MAN-LASER-CVL2508", ["드럼 카운터"])],
    "Q08": [("MAN-LASER-CVL2508", ["양면", "스캐너 유리", "MFC-L2885DW"])],
    "Q09": [("MAN-INKJET-CVT830", ["유선 LAN", "UTP"])],
}
PRACTICE_MODELS = {
    "Q01": ["DCP-T530DW"], "Q02": ["DCP-T730DW", "DCP-T830DW"], "Q03": ["DCP-T835DW"],
    "Q04": ["MFC-T930DW"], "Q05": ["HL-L2464DW", "DCP-L2605DW"], "Q06": ["DCP-L2640DW"],
    "Q07": ["MFC-L2805DW"], "Q08": ["MFC-L2885DW"], "Q09": ["DCP-T730DW", "DCP-T830DW"],
    "Q10": ["MFC-L2885DW"],
}


def collect_used(pages: dict[tuple[str, int], str]) -> list[dict]:
    used: list[dict] = []

    def add(src, qid, q, doc, page, models):
        used.append({"source": src, "id": qid, "document_id": doc, "pdf_page": page,
                     "models": models, "question": q[:120]})

    # 1) dev / brother10 / day1 (gold·evidence 필드)
    for name in ["dev-questions.jsonl", "brother10-public-v2-answer-key-review.jsonl", "2026-11-23-day1-baseline.jsonl"]:
        for x in load_jsonl(EVAL / name):
            refs = [page_ref(e) for e in (x.get("gold") or []) + (x.get("evidence") or [])]
            ms = x.get("models") or targets_in(x["question"])
            for r in filter(None, refs):
                add(name, x["id"], x["question"], r[0], r[1], ms)
    # 2) day1·DEV·NEW-QSG 정답 쪽: 4systems 검토 파일의 gold (day1 원본은 gold가 비어 있음)
    ak = EVAL / "2026-11-24-answer-key-review-4systems.jsonl"
    if ak.exists():
        seen = set()
        for x in load_jsonl(ak):
            for e in x.get("gold") or []:
                r = page_ref(e)
                if r and (x["id"], r) not in seen:
                    seen.add((x["id"], r))
                    add(ak.name, x["id"], x["question"], r[0], r[1], targets_in(x["question"]))
    # 3) practice: 키워드로 쪽 찾기
    for x in load_jsonl(EVAL / "practice-questions.jsonl"):
        ms = PRACTICE_MODELS.get(x["id"], targets_in(x["question"]))
        for doc, keys in PRACTICE_GOLD.get(x["id"], []):
            hits = [p for (d, p), t in pages.items()
                    if d == doc and all(k in t for k in keys) and t.count("....") < 5]  # 목차 쪽 제외
            for p in hits[:8]:
                add("practice-questions.jsonl", x["id"], x["question"], doc, p, ms)
    # 4) DHS Portal 검토 md: DHS 칸의 근거 쪽과 판정에 적힌 정답 쪽
    md = (EVAL / "dhs-portal-answer-check-2026-11-24.md").read_text(encoding="utf-8")
    for line in md.splitlines():
        m = re.match(r"\|\s+(\d+)\s+\|", line)
        if not m:
            continue
        cells = [c.strip() for c in line.split("|")]
        q, dhs = cells[2], cells[3]
        ms = targets_in(q)
        refs = [(a, int(b)) for a, b in re.findall(r"((?:MAN|QSG)-[A-Z]+-[A-Z0-9]+)\s*p\.(\d+)", dhs)]
        default_doc = "MAN-INKJET-CVT830" if any(mm in INKJET for mm in ms) else "MAN-LASER-CVL2508"
        refs += [(default_doc, int(b)) for b in re.findall(r"p\.\s*(\d+)", re.sub(r"(?:MAN|QSG)-[A-Z]+-[A-Z0-9]+\s*p\.\d+", "", dhs))]
        for r in dict.fromkeys(refs):
            add("dhs-portal-answer-check-2026-11-24.md", f"DHS-{m.group(1)}", q, r[0], r[1], ms)
    return used


def load_texts() -> dict[tuple[str, int], str]:
    """문서·쪽별 공백 정규화 텍스트 (메모리에서만 사용)."""
    texts: dict[tuple[str, int], str] = {}
    for doc in DOCS:
        d = fitz.open(DATA / f"{doc}.pdf")
        for i in range(d.page_count):
            texts[(doc, i + 1)] = norm(d[i].get_text())
    return texts


def main() -> None:
    rows: list[dict] = []
    for doc in DOCS:
        rows += scan_qsg(doc) if doc.startswith("QSG") else scan_manual(doc)
    texts = load_texts()

    used = collect_used(texts)
    used_keys = {(u["document_id"], u["pdf_page"]) for u in used}
    for r in rows:
        r["signals"]["used_by"] = sorted({u["id"] for u in used if (u["document_id"], u["pdf_page"]) == (r["document_id"], r["pdf_page"])})

    with open(OUT / "page_signals.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (OUT / "used_pages.json").write_text(json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")

    # 요약 출력
    for doc in DOCS:
        rs = [r for r in rows if r["document_id"] == doc]
        s = lambda k: sum(1 for r in rs if r["signals"].get(k))
        print(f"{doc}: pages={len(rs)} table={s('table')} footnotes={s('footnotes')} paren={s('paren_models')} "
              f"country={s('country')} continues={s('table_continues')} branches={s('branches')} "
              f"related={s('related_models')} used={sum(1 for r in rs if r['signals']['used_by'])}")
    print("used page refs:", len(used), "distinct pages:", len(used_keys))


if __name__ == "__main__":
    main()
