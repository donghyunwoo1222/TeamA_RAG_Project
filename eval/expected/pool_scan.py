"""Step 1: 예상 질문 근거 쪽 후보용 쪽별 신호 추출.

data/의 PDF 4개를 pymupdf로 읽어 쪽마다 신호를 뽑고, 공개·비공개 질문이 이미 쓴 쪽을 모읍니다.

출력 (eval/expected/ 아래):
  page_signals.jsonl  쪽마다 {document_id, pdf_page, title, models, signals{...}}
  used_pages.json     공개·비공개 질문이 쓴 (문서, 쪽, 모델, 출처 id) 목록
  day3_signals.jsonl  쪽마다 Day-3 신호(표 머리글·수치·유사 모델·그림) 캐시 — build_pool_day3.py가 읽음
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


# ---------------- Step 1-B: Day-3 구조 신호 (build_pool_day3.py가 import, 파일로 남기지 않음) ----------------
UNIT = r"(?:mm|cm|kg|g/m2|gsm|W|dB\s*\(A\)|dB|dpi|ppm|°C|%|매|장|쪽|페이지|면/분|초|분|시간|자|개|회|MB|GB)"
NUM_RE = re.compile(rf"(?:(?:약|최대|최소)\s*)?\d[\d,.]*(?:\s*[-~x×]\s*\d[\d,.]*)?\s*{UNIT}(?:\s*(?:미만|이상|이하|까지))?")
BOUND_RE = re.compile(r"미만|이상|이하|최대|최소|약")


def _near(m: str) -> bool:
    """대상 밖이면서 대상 모델과 같은 계열·끝자리 하나 차이인 모델 (예: DCP-T735DW, MFC-L2800DW)."""
    if m in TARGET_MODELS:
        return False
    for t in TARGET_MODELS:
        if m[:5] == t[:5] and len(m) == len(t) and sum(a != b for a, b in zip(m, t)) <= 2:
            return True
    return False


def day3_signals(doc_id: str) -> list[dict]:
    """쪽마다 표 머리글·수치·유사 모델·그림 신호."""
    d = fitz.open(DATA / f"{doc_id}.pdf")
    out = []
    for i in range(d.page_count):
        page = d[i]
        text = page.get_text()
        lines = [norm(l) for l in text.splitlines() if l.strip()]
        sig: dict = {}
        # 표: 열 머리 2개 이상(행 머리 칸 제외)
        if table_like(page)[0]:
            tabs = []
            for tb in page.find_tables().tables:
                heads = [norm(h or "") for h in tb.header.names]
                heads = [h for h in heads if h and not h.startswith("Col")]
                ext = tb.extract()
                if len(heads) < 3 and ext:  # 머리글 미인식(사양 표 등) → 첫 행을 머리글로
                    heads = [norm(h or "") for h in ext[0] if h and norm(h)]
                rows = [norm(r[0] or "") for r in ext[1:] if r and r[0]]
                if len(heads) >= 3 and rows:
                    tabs.append({"heads": [h[:30] for h in heads], "rows": [r[:30] for r in rows[:8]],
                                 "n_rows": tb.row_count, "models": targets_in(" ".join(heads + rows))})
            if tabs:
                sig["table_heads"] = tabs
        # 수치: 단위 붙은 수 + 경계 표현
        nums = [norm(m) for m in NUM_RE.findall(text.replace("\n", " "))]
        bounded = [n for n in dict.fromkeys(nums) if BOUND_RE.search(n)]
        if nums:
            sig["numeric"] = {"n": len(nums), "bounded": bounded[:10]}
        # 유사 모델: 같은 줄(표 행)·괄호 목록에 대상과 대상 밖 유사 모델이 함께
        groups = lines + [norm(p) for p in re.findall(r"\(([^()]{8,200})\)", text)]
        near = []
        for g in groups:
            ms = set(MODEL_RE.findall(g.replace(" ", "")))
            tg, nr = [m for m in TARGET_MODELS if m in ms], sorted(m for m in ms if _near(m))
            if tg and nr:
                near.append({"text": g[:120], "targets": tg, "near": nr})
        if near:
            sig["near_model"] = list({n["text"]: n for n in near}.values())[:6]
        # 그림: 이미지 + 번호 설명·캡션 줄
        n_img = len(page.get_images())
        if not n_img and doc_id.startswith("QSG") and len(page.get_drawings()) > 200:
            n_img = -1  # QSG 그림은 벡터 도형 — 도형이 많은 쪽을 그림 쪽으로 (렌더링 없음)
        if n_img:
            # 번호만 있는 줄("1")은 다음 줄과 합쳐 "1 설명"으로
            merged = [f"{l} {lines[j + 1]}" if re.fullmatch(r"\d{1,2}|[a-h]", l) and j + 1 < len(lines) else l
                      for j, l in enumerate(lines)]
            cap = [l[:60] for l in merged if re.match(r"^(?:\d{1,2}|[a-h])[.)]?\s+\S", l) or re.search(r"LED|아이콘|표시등|그림", l)]
            sig["figure"] = {"images": n_img, "captions": cap[:10]}
        out.append({"document_id": doc_id, "pdf_page": i + 1, "models": targets_in(text), "day3": sig})
    return out


# ---------------- Day-3 신호 캐시 ----------------
# day3_signals()는 모든 쪽에 find_tables()·get_images()를 돌려 느림 → 한 번 뽑아 파일로 저장해 두고 재사용.
# 첫 줄은 {"_meta": ...}: PDF 크기·수정 시각과 이 파일(pool_scan.py)의 해시. 하나라도 다르면 다시 만듦.
DAY3_CACHE = OUT / "day3_signals.jsonl"


def _day3_fingerprint() -> dict:
    import hashlib
    pdfs = {}
    for doc in DOCS:
        st = (DATA / f"{doc}.pdf").stat()
        pdfs[doc] = [st.st_size, st.st_mtime_ns]
    return {"pool_scan_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "pdfs": pdfs}


def write_day3_signals() -> list[dict]:
    rows = [r for doc in DOCS for r in day3_signals(doc)]
    with open(DAY3_CACHE, "w", encoding="utf-8") as f:
        f.write(json.dumps({"_meta": _day3_fingerprint()}, ensure_ascii=False) + "\n")
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def load_day3_signals(rebuild: bool = False) -> list[dict]:
    """day3_signals.jsonl을 읽음. 없거나 PDF·pool_scan.py가 바뀌었으면 PDF를 다시 읽어 새로 만듦."""
    if not rebuild and DAY3_CACHE.exists():
        lines = [l for l in DAY3_CACHE.read_text(encoding="utf-8").splitlines() if l.strip()]
        if lines and json.loads(lines[0]).get("_meta") == _day3_fingerprint():
            return [json.loads(l) for l in lines[1:]]
        print(f"{DAY3_CACHE.name}: PDF나 pool_scan.py가 바뀌어 다시 만듭니다 (몇 분 걸림)", flush=True)
    else:
        print(f"{DAY3_CACHE.name}: 새로 만듭니다 (몇 분 걸림)", flush=True)
    return write_day3_signals()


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
    load_day3_signals()  # 캐시가 없거나 오래됐을 때만 다시 만듦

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
