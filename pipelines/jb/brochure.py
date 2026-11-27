"""브로슈어 PDF 사양표를 줄 좌표로 복원한다.

pymupdf get_text("dict")의 줄 bbox만으로 표를 다시 짠다.

- 열: 모델명 줄(맨 위 머리 행)의 x 중심. "A/B" 머리는 한 열에 모델 여러 개.
- 행: 왼쪽 열(행 이름) 줄. y0 간격이 ROW_GAP 이하인 행 이름 줄은 한 행으로 합친다.
- 칸: 값 줄을 x 중심이 같고(SPAN_TOL) y0 간격이 ROW_GAP 이하이면 한 칸으로 합친 뒤,
  칸 중심 y가 가장 가까운 행에 배정한다.
- 공통 값: 칸 중심이 연속 열 구간 [a, b]의 가운데((c_a + c_b) / 2)와 SPAN_TOL 안이면
  그 구간이 후보다. 한 행의 칸들이 서로 겹치지 않으면서 가장 많은 열을 덮는 조합을 고르고,
  덮는 열 수가 같으면 공통 구간이 적은 쪽을 고른다. 두 열 이상 구간 = 공통 값(shared).
- 값 칸 없이 행 이름만 있는 행은 분류 제목(section)이다.
- "―", "-" 칸은 "미지원"(raw에 원래 기호).
- 각주 표시: 본문 안 "(i)"~"(xii)", 기호 #, ^, *. 작은 글씨 단독 표시 줄(레이저)은
  바로 왼쪽 줄 끝에 "(i)"로 붙인다. 설명은 같은 쪽 각주 영역을 먼저, 없으면 같은 문서의
  다른 대상 쪽 각주 영역에서 찾는다. 찾으면 표시를 빼고 값 뒤에 "(i: 설명)"을 붙이고,
  못 찾으면 표시를 그대로 두고 검토표에 적는다. 행 이름의 각주는 그 행의 모든 값에 붙는다
  (단 "미지원" 값에는 설명을 붙이지 않고 footnotes 필드에만 남긴다).

실행: .venv/Scripts/python.exe -m pipelines.jb.brochure [--merge | --merge-only]
  --merge: 빌드 뒤 합본도 쓴다. chunks_Dp_qsg_bro.jsonl = qsg/chunks_Dp_qsg.jsonl + chunks_bro.jsonl,
           chunks_B_qsg_bro.jsonl = qsg/chunks_B_qsg.jsonl + chunks_bro_B.jsonl (두 파일의 바이트를 그대로 이어 붙임).
  --merge-only: PDF를 읽지 않고 기존 chunks_bro*.jsonl로 합본만 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
OUT_DIR = ROOT / "pipelines" / "jb" / "artifacts" / "brochure"

DOCS = {
    "BRO-LASER-L2805": {
        "sha256": "74f6a2f8f628ae346593f52b6d330a0cba95e2f8f9f4edc53d5f2c27e9988949",
        "pages": {5: [["MFC-L2805DW"], ["HL-L2400D"]]},
    },
    "BRO-INKJET-T830": {
        "sha256": "9e91abc9a92ca6fa0e7ff5178b2228d5fa931732b4cde043a616051524f7adad",
        "pages": {
            6: [["DCP-T236"], ["DCP-T436W"], ["DCP-T536DW"], ["DCP-T730DW"]],
            7: [["DCP-T830DW"], ["MFC-T930DW", "MFC-T935DW"]],
        },
    },
}

ROW_GAP = 7.6        # 같은 행으로 합치는 y0 간격(pt). 실측: 줄바꿈 7.0, 행 간격 8.5 이상
TABLE_GAP = 20.0     # 이보다 큰 세로 빈칸이 나오면 표 끝(각주·안내문 시작)
LABEL_SLACK = 8.0    # 행 이름 줄: x0 <= 첫 행 이름 x0 + LABEL_SLACK
SPAN_TOL = 0.1       # 열 중심 허용 오차 = 최소 열 간격 x SPAN_TOL
MARK_SIZE = 0.8      # 본문 글자 크기 x MARK_SIZE 미만 = 작은 각주 표시 줄
HOST_GAP = 2.5       # 작은 표시 줄 x0과 왼쪽 줄 x1의 최대 거리
ROW_FAR = 12.0       # 칸과 배정된 행의 y 거리가 이보다 크면 검토
DASHES = {"―", "-", "–", "—"}
UNSUPPORTED = "미지원"
NO_JOIN = {"및", "약", "등", "또", "중", "시"}

ROMAN = r"(?:xi{0,3}|ix|vi{0,3}|iv|i{1,3})"
MODEL_ONE = r"(?:DCP|MFC|HL)-[A-Z0-9]+"
MODEL_CELL = re.compile(rf"{MODEL_ONE}(?:/{MODEL_ONE})*")
MARK_TOKEN = re.compile(rf"\(?({ROMAN})\)?|([#^*+])")
FOOT_INLINE = re.compile(rf"(?:\(({ROMAN})\)|({ROMAN})|([#^*+]))\s+(\S.*)")
INLINE_ROMAN = re.compile(rf"\(({ROMAN})\)")
INLINE_SYMBOL = re.compile(r"[#^*]")
HANGUL = re.compile(r"[가-힣]")


class BrochureError(ValueError):
    pass


@dataclass(eq=False)
class Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float = 5.0

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


@dataclass(eq=False)
class Group:
    lines: list = field(default_factory=list)

    @property
    def cx(self):
        return statistics.fmean(l.cx for l in self.lines)

    @property
    def cy(self):
        return statistics.fmean(l.cy for l in self.lines)

    @property
    def text(self):
        out = ""
        for l in self.lines:
            out = join_text(out, l.text)
        return out

    @property
    def raw(self):
        return "\n".join(l.text for l in self.lines)


def join_text(a, b):
    """두 줄을 잇는다. '/', '-'로 끝나거나 한 글자 한글 조각이 끊긴 경우는 붙여 쓴다."""
    a, b = a.strip(), b.strip()
    if not a:
        return b
    if a.endswith(("/", "-")):
        return a + b
    last = a.split()[-1]
    if len(last) == 1 and HANGUL.fullmatch(last) and last not in NO_JOIN and HANGUL.match(b):
        return a + b
    return f"{a} {b}"


def mark_key(text):
    return text.strip().strip("()")


# ---------- 줄 추출 / 영역 나누기 ----------

def extract_lines(page):
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for ln in block.get("lines", []):
            text = "".join(s["text"] for s in ln["spans"]).strip()
            if text:
                size = max(s["size"] for s in ln["spans"])
                lines.append(Line(text, *ln["bbox"], size=size))
    return lines


def split_page(lines):
    """(columns, table_lines, foot_lines, label_x0). columns = [(models, cx)]."""
    heads = [l for l in lines if MODEL_CELL.fullmatch(l.text)]
    if len(heads) < 2:
        raise BrochureError("모델명 머리 행을 찾지 못함")
    top = min(l.y0 for l in heads)
    heads = sorted((l for l in heads if l.y0 - top <= 3), key=lambda l: l.cx)
    columns = [(l.text.split("/"), l.cx) for l in heads]
    rest = sorted((l for l in lines if l.y0 > top + 3), key=lambda l: (l.y0, l.x0))
    if not rest:
        raise BrochureError("머리 행 아래 줄이 없음")
    label_x0 = min(l.x0 for l in rest if l.y0 - rest[0].y0 <= 5)
    table, foot, last = [], [], top
    for i, l in enumerate(rest):
        footish = l.x0 <= label_x0 + LABEL_SLACK and (
            MARK_TOKEN.fullmatch(l.text) or FOOT_INLINE.fullmatch(l.text))
        if footish or l.y0 - last > TABLE_GAP:
            foot = rest[i:]
            break
        table.append(l)
        last = max(last, l.y0)
    return columns, table, foot, label_x0


def attach_marks(table):
    """작은 글씨 단독 각주 표시 줄을 왼쪽 줄 끝에 '(i)'로 붙인다."""
    body = statistics.median(l.size for l in table)
    tiny = [l for l in table if l.size < body * MARK_SIZE and MARK_TOKEN.fullmatch(l.text)]
    others = [l for l in table if l not in tiny]
    attached, orphans = [], []
    for m in tiny:
        hosts = [h for h in others
                 if h.y0 < m.y1 and m.y0 < h.y1 and abs(h.x1 - m.x0) <= HOST_GAP]
        key = mark_key(m.text)
        if not hosts:
            orphans.append(m)
            others.append(m)
            continue
        host = min(hosts, key=lambda h: abs(h.x1 - m.x0))
        before = host.text
        host.text += f"({key})" if re.fullmatch(ROMAN, key) else key
        attached.append((before, key))
    return others, attached, orphans


def parse_footnotes(foot):
    """각주 영역 → ({표시: 설명}, [표시 없는 안내문])."""
    notes, anchors, plain = {}, [], []
    for l in foot:
        if MARK_TOKEN.fullmatch(l.text):
            anchors.append((mark_key(l.text), l, []))
        elif m := FOOT_INLINE.fullmatch(l.text):
            notes[m.group(1) or m.group(2) or m.group(3)] = m.group(4).strip()
        else:
            plain.append(l)
    general = []
    for l in plain:
        cands = [a for a in anchors
                 if a[1].x1 <= l.x0 + 1 and l.x0 - a[1].x1 < 15 and a[1].cy <= l.cy + 2.5]
        if cands:
            max(cands, key=lambda a: a[1].cy)[2].append(l)
        else:
            general.append(l.text)
    for key, _, body in anchors:
        text = ""
        for l in sorted(body, key=lambda l: l.y0):
            text = join_text(text, l.text)
        if text:
            notes[key] = text
    return notes, general


# ---------- 행 / 칸 ----------

def group_labels(labels):
    rows = []
    for l in sorted(labels, key=lambda l: l.cy):
        if rows and l.cy - rows[-1].lines[-1].cy <= ROW_GAP:
            rows[-1].lines.append(l)
        else:
            rows.append(Group([l]))
    return rows


def group_cells(values, tol):
    cells = []
    for l in sorted(values, key=lambda l: (l.cy, l.x0)):
        for c in reversed(cells):
            if abs(c.cx - l.cx) <= tol and 0 <= l.cy - c.lines[-1].cy <= ROW_GAP:
                c.lines.append(l)
                break
        else:
            cells.append(Group([l]))
    return cells


def span_candidates(cx, cxs, tol):
    n = len(cxs)
    return [(a, b) for a in range(n) for b in range(a, n)
            if abs(cx - (cxs[a] + cxs[b]) / 2) <= tol]


def place(cells, cxs, tol):
    """칸마다 열 구간을 고른다. → [(cell, (a, b) | None, candidates)] (cx 순)."""
    cells = sorted(cells, key=lambda c: c.cx)
    cands = [span_candidates(c.cx, cxs, tol) for c in cells]

    def best(i, free):
        if i == len(cells):
            return (0, 0), []
        options = []
        for a, b in cands[i]:
            if a >= free:
                score, rest = best(i + 1, b + 1)
                options.append(((score[0] + b - a + 1, score[1] - (b > a)), [(a, b)] + rest))
        score, rest = best(i + 1, free)
        options.append(((score[0], score[1] - 1000), [None] + rest))
        return max(options, key=lambda o: o[0])

    _, spans = best(0, 0)
    return list(zip(cells, spans, cands))


def apply_notes(text, lookup):
    """각주 표시를 찾아 (정리한 글, [(표시, 설명, 쪽)], [못 찾은 표시])."""
    found, missing = [], []

    def roman(m):
        hit = lookup(m.group(1))
        if hit:
            found.append((m.group(1), *hit))
            return ""
        missing.append(m.group(1))
        return m.group(0)

    text = INLINE_ROMAN.sub(roman, text)
    for sym in INLINE_SYMBOL.findall(text):
        hit = lookup(sym)
        if hit:
            found.append((sym, *hit))
            text = text.replace(sym, "", 1)
        else:
            missing.append(sym)
    text = re.sub(r"\s{2,}", " ", text).strip()
    seen, uniq = set(), []
    for f in found:
        if f[0] not in seen:
            seen.add(f[0])
            uniq.append(f)
    return text, uniq, list(dict.fromkeys(missing))


def make_lookup(note_sources):
    def lookup(key):
        for page, notes in note_sources:
            if key in notes:
                return notes[key], page
        return None
    return lookup


def build_page(lines, document_id, pdf_page, note_sources=None, expected=None):
    """한 쪽의 표를 복원한다. note_sources = [(쪽, {표시: 설명})] 우선순위 순.
    None이면 같은 쪽 각주만 쓴다."""
    columns, table, foot, label_x0 = split_page(lines)
    models = [m for m, _ in columns]
    if expected is not None and models != expected:
        raise BrochureError(f"{document_id} p.{pdf_page} 열 머리 불일치: {models} != {expected}")
    own_notes, general = parse_footnotes(foot)
    if note_sources is None:
        note_sources = [(pdf_page, own_notes)]
    lookup = make_lookup(note_sources)
    table, attached, orphans = attach_marks(table)
    cxs = [cx for _, cx in columns]
    gap = min(b - a for a, b in zip(cxs, cxs[1:])) if len(cxs) > 1 else 200.0
    tol = gap * SPAN_TOL
    rows = group_labels([l for l in table if l.x0 <= label_x0 + LABEL_SLACK])
    cells = group_cells([l for l in table if l.x0 > label_x0 + LABEL_SLACK], tol)
    if not rows:
        raise BrochureError("행 이름 줄이 없음")
    row_cells = {id(r): [] for r in rows}
    review = {"far": [], "boundary": [], "unplaced": [], "empty": [], "missing": [],
              "merged": [], "attached": attached, "orphans": [o.text for o in orphans],
              "notes": own_notes, "general": general}
    for c in cells:
        r = min(rows, key=lambda r: abs(r.cy - c.cy))
        row_cells[id(r)].append(c)
        if abs(r.cy - c.cy) > ROW_FAR:
            review["far"].append((r.text, c.text, round(abs(r.cy - c.cy), 1)))

    records, view, section = [], [], ""
    for r in rows:
        if len(r.lines) > 1:
            review["merged"].append(("행 이름", r.raw, r.text))
        rc = row_cells[id(r)]
        if not rc:
            section = r.text
            view.append({"section": section, "title": True})
            continue
        label, lfound, lmissing = apply_notes(r.text, lookup)
        for k in lmissing:
            review["missing"].append((label, "(행 이름)", k))
        vrow = {"section": section, "label": label, "title": False,
                "values": [None] * len(columns), "shared": []}
        covered = set()
        for cell, span, cands in place(rc, cxs, tol):
            if len(cell.lines) > 1:
                review["merged"].append((f"{label} 값", cell.raw, cell.text))
            if span is None:
                k = min(range(len(cxs)), key=lambda k: abs(cxs[k] - cell.cx))
                span = (k, k)
                review["unplaced"].append((label, cell.text, round(cell.cx, 1)))
            a, b = span
            if len(cands) > 1:
                review["boundary"].append({
                    "label": label, "value": cell.text, "cx": round(cell.cx, 1),
                    "chosen": span, "candidates": cands})
            raw = cell.raw
            unsupported = cell.text.strip() in DASHES
            if unsupported:
                value, vfound, vmissing = UNSUPPORTED, [], []
            else:
                value, vfound, vmissing = apply_notes(cell.text, lookup)
            for k in vmissing:
                review["missing"].append((label, value, k))
            notes = ([{"mark": m, "text": t, "page": p, "on": "label"} for m, t, p in lfound]
                     + [{"mark": m, "text": None, "page": None, "on": "label"} for m in lmissing]
                     + [{"mark": m, "text": t, "page": p, "on": "value"} for m, t, p in vfound]
                     + [{"mark": m, "text": None, "page": None, "on": "value"} for m in vmissing])
            if not unsupported:
                value += "".join(f" ({m}: {t})" for m, t, _ in lfound + vfound)
            if b > a:
                vrow["shared"].append({"span": (a, b), "value": value, "cx": round(cell.cx, 1),
                                       "mid": round((cxs[a] + cxs[b]) / 2, 1)})
            for k in range(a, b + 1):
                covered.add(k)
                vrow["values"][k] = value
                records.append({
                    "document_id": document_id, "pdf_page": pdf_page, "section": section,
                    "label": label, "column_models": models[k], "value": value, "raw": raw,
                    "shared": b > a, "footnotes": notes})
        empty = [k for k in range(len(columns)) if k not in covered]
        if empty:
            review["empty"].append((label, [models[k] for k in empty]))
        view.append(vrow)
    return {"document_id": document_id, "pdf_page": pdf_page, "columns": models,
            "records": records, "view": view, "review": review, "tol": round(tol, 1)}


# ---------- 실행 ----------

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def convert(data_dir=DATA):
    pages = []
    for doc_id, spec in DOCS.items():
        path = data_dir / f"{doc_id}.pdf"
        digest = sha256(path)
        if digest != spec["sha256"]:
            raise BrochureError(f"{doc_id} SHA256 불일치: {digest}")
        pdf = pymupdf.open(path)
        lines = {p: extract_lines(pdf[p - 1]) for p in spec["pages"]}
        notes = {p: parse_footnotes(split_page(ls)[2])[0] for p, ls in lines.items()}
        for p, expected in spec["pages"].items():
            sources = [(p, notes[p])] + [(q, notes[q]) for q in sorted(notes) if q != p]
            pages.append(build_page(lines[p], doc_id, p, sources, expected))
    return pages


def md(text):
    return "" if text is None else str(text).replace("|", "\\|").replace("\n", " / ")


def col_name(models):
    return "/".join(models)


def render_review(pages):
    out = ["# 브로슈어 사양표 복원 검토표", "",
           "PDF와 나란히 놓고 칸마다 대조합니다. 생성: `python -m pipelines.jb.brochure`.", "",
           "## 공통 값 판정 기준", "",
           "- 열 중심 = 머리 행 모델명 줄의 x 중심. 허용 오차 = 최소 열 간격 x "
           f"{SPAN_TOL} (쪽마다 아래 표기).",
           "- 값 칸 중심이 연속 열 구간 [a, b]의 가운데 (c_a + c_b) / 2와 허용 오차 안이면 후보.",
           "- 한 행 안의 칸들이 겹치지 않으면서 덮는 열이 가장 많은 조합을 고르고, 같으면 공통 구간이"
           " 적은 쪽을 고름. 두 열 이상 구간 = 공통 값(걸친 열 모두에 복사, shared = true).",
           "- 경계 사례: 후보 구간이 둘 이상인 칸(예: 4열 표에서 2열 중심은 [2]와 [1-3] 둘 다 후보,"
           " 2-3열 가운데는 [2-3]과 [1-4] 둘 다 후보). 같은 행의 이웃 열이 비어 있으면 넓은 구간을 고름.",
           "- 행 합치기: y0 간격 <= " f"{ROW_GAP}pt (실측 줄바꿈 7.0pt, 행 간격 8.5pt 이상).",
           "- 레이저 쪽의 작은 글씨 각주 표시 줄(i, ii, iii)은 바로 왼쪽 줄 끝에 `(i)`로 붙여 raw에 남김.",
           "- 각주 설명은 같은 쪽 → 같은 문서의 다른 대상 쪽 순으로 찾음. '미지원' 값에는 설명을 붙이지 않음.",
           ""]
    for pg in pages:
        rv = pg["review"]
        cols = pg["columns"]
        out += [f"## {pg['document_id']} p.{pg['pdf_page']}", "",
                f"열: {' | '.join(col_name(c) for c in cols)} (허용 오차 {pg['tol']}pt)", "",
                "| 분류 | 행 이름 | " + " | ".join(md(col_name(c)) for c in cols) + " | 공통 값 판정 |",
                "|" + "---|" * (len(cols) + 3)]
        for v in pg["view"]:
            if v["title"]:
                out.append(f"| **{md(v['section'])}** |" + " |" * (len(cols) + 2))
                continue
            shared = "; ".join(
                f"{s['span'][0] + 1}-{s['span'][1] + 1}열 공통 (중심 {s['cx']}, 구간 가운데 {s['mid']})"
                for s in v["shared"])
            vals = " | ".join(md(x) if x is not None else "(빈 칸)" for x in v["values"])
            out.append(f"| {md(v['section'])} | {md(v['label'])} | {vals} | {shared} |")
        out += ["", "### 공통 값 경계 사례(후보 구간 둘 이상)", ""]
        if rv["boundary"]:
            out += ["| 행 이름 | 값 | 칸 중심 x | 고른 구간 | 후보 구간 |", "|---|---|---|---|---|"]
            for b in rv["boundary"]:
                span = lambda s: f"{s[0] + 1}-{s[1] + 1}" if s[1] > s[0] else f"{s[0] + 1}"
                out.append(f"| {md(b['label'])} | {md(b['value'])} | {b['cx']} | {span(b['chosen'])}"
                           f" | {', '.join(span(c) for c in b['candidates'])} |")
        else:
            out.append("없음")
        out += ["", "### 각주를 못 찾은 칸", ""]
        out += [f"- {md(l)} / {md(v)}: 표시 `{k}`" for l, v, k in rv["missing"]] or ["없음"]
        out += ["", "### 기타 검토", ""]
        extra = ([f"- 빈 칸: {md(l)} → {', '.join(col_name(m) for m in ms)}" for l, ms in rv["empty"]]
                 + [f"- 열 배정 실패(가장 가까운 열로 넣음): {md(l)} / {md(v)} (x {x})"
                    for l, v, x in rv["unplaced"]]
                 + [f"- 행과 거리 큼: {md(l)} / {md(v)} ({d}pt)" for l, v, d in rv["far"]]
                 + [f"- 붙일 곳 없는 작은 표시: {md(t)}" for t in rv["orphans"]])
        out += extra or ["없음"]
        out += ["", "### 합친 줄", "", "| 종류 | 원래 줄 | 합친 결과 |", "|---|---|---|"]
        out += [f"| {md(k)} | {md(r)} | {md(t)} |" for k, r, t in rv["merged"]]
        out += ["", "### 붙인 작은 각주 표시", ""]
        out += [f"- `{k}` → {md(h)}" for h, k in rv["attached"]] or ["없음"]
        out += ["", "### 이 쪽 각주 영역", ""]
        out += [f"- `{k}`: {md(t)}" for k, t in rv["notes"].items()] or ["없음"]
        out += [f"- (표시 없음) {md(t)}" for t in rv["general"]]
        out.append("")
    return "\n".join(out)


def summarize(pages):
    out = []
    for pg in pages:
        data_rows = [v for v in pg["view"] if not v["title"]]
        per_col = Counter(col_name(r["column_models"]) for r in pg["records"])
        out.append({
            "page": f"{pg['document_id']} p.{pg['pdf_page']}",
            "rows": len(data_rows),
            "sections": sum(v["title"] for v in pg["view"]),
            "values_per_column": {col_name(c): per_col[col_name(c)] for c in pg["columns"]},
            "shared_cells": sum(len(v["shared"]) for v in data_rows),
            "boundary": len(pg["review"]["boundary"]),
            "missing_footnotes": pg["review"]["missing"],
            "empty": pg["review"]["empty"],
            "unplaced": pg["review"]["unplaced"],
            "far": pg["review"]["far"],
        })
    return out


# ---------- 청크 (Step 2) ----------
#
# 사양표: 작은 청크 = 대상 모델 열 1개 x 분류 1개, 부모 = 같은 쪽·분류의 대상 열만 담은 Markdown 표.
# 홍보 쪽: 줄을 정렬(왼쪽·가운데·오른쪽 끝 중 하나가 WRAP_ALIGN 안)과 세로 간격으로 묶는다.
#   제목 줄(SIZE_HEAD 이상, Light/Thin 글꼴 아님)이 새 묶음을 시작하고, 아래 본문이 붙는다.
#   본문 없는 큰 제목(SIZE_SECTION 이상) = 아래 묶음의 상위 제목. 제목 없는 짧은 묶음(아이콘 설명,
#   배지)은 쪽마다 "주요 특징 표시" 청크 하나로 모은다. 1쪽(표지)은 쪽 전체를 청크 하나로 한다.
#   모델명 + 글머리표 목록 = 모델별 특징 목록(대상 모델만 청크). 그 밖의 모델명 줄 = 그 쪽의 모델 태그.
# 각주 표시(*, **, ***, #, ^, +)는 본문에 남기고 설명을 청크 끝에 "* A4 전용"처럼 붙인다.

TARGETS = {"BRO-LASER-L2805": ["MFC-L2805DW"],
           "BRO-INKJET-T830": ["DCP-T730DW", "DCP-T830DW", "MFC-T930DW"]}
PROMO_PAGES = {"BRO-LASER-L2805": [1, 2, 3, 4], "BRO-INKJET-T830": [1, 2, 3, 4, 5]}
OTHER_PAGES = {"BRO-LASER-L2805": [6], "BRO-INKJET-T830": [8]}
SECTION_SLUG = {
    "": "main", "일반": "general", "컬러 인쇄 기능": "print", "복사 기능": "copy",
    "컬러 복사 기능": "copy", "스캔 기능": "scan", "컬러 스캔 기능": "scan", "팩스 기능": "fax",
    "연결/네트워크": "network", "용지 사용": "paper", "지원되는 OS 및 소프트웨어": "os",
    "기타": "misc", "소모품": "supplies", "크기 및 무게": "size", "크기[W X D X H(무게)]": "size"}
MAIN_SECTION = "주요 사양"
SPEC_LABEL = "제품 브로슈어 사양표"
PROMO_LABEL = "제품 브로슈어"
# 제품 사진 위 배지(이미지라 텍스트로 추출되지 않음). 2026-11-27 PDF 4쪽 렌더링으로 사람이 확인.
# (문서, 쪽) → {모델: [배지]}. 적힌 모델의 특징 목록이 그 쪽에 없으면 BrochureError(PDF 변경 감지).
PHOTO_BADGES = {("BRO-INKJET-T830", 4): {"DCP-T730DW": ["ADF", "Wireless", "Duplex"],
                                          "DCP-T830DW": ["ADF", "Wireless", "Duplex"],
                                          "MFC-T930DW": ["ADF", "Wireless", "Duplex"]}}
BADGE_GLOSS = {"ADF": "자동 문서 급지대", "Wireless": "무선", "Duplex": "양면 인쇄"}
EXTRA_CHUNK_FIELDS = ("doc_type", "content_kind", "footnotes")
WARN_TOKENS = 400
# 표지 배지처럼 줄 순서가 깨지는 곳의 고친 글(검토표에 남김)
TEXT_FIXES = {("BRO-INKJET-T830", 1): [
    ("7,500매# 5,000매# 최대 인쇄 매수흑백 컬러", "최대 인쇄 매수 흑백 7,500매#, 컬러 5,000매#")]}

SIZE_HEAD = 11.5
SIZE_SECTION = 18.0
WRAP_ALIGN = 5.0
WRAP_GAP = 8.0       # 다음 줄 y0 - 앞 줄 y1 (pymupdf 줄 상자는 위아래로 넉넉해 보통 음수)
BADGE_WIDTH = 20.0
SHORT_TEXT = 40
NOTE_LINE = re.compile(r"(\*{1,3}|#|\^|\+)\s*(\S.*)")
# "A5+, A6+"의 +도 각주 표시다(p.6 각주 "+ 일부 모델만 해당", 사용자 확인 2026-11-26).
PROMO_MARK = re.compile(r"(?<=[0-9A-Za-z가-힣%])(\*{1,3}|#|\^|\+)(?![0-9A-Za-z*])")
PAGE_NO = re.compile(r"\d{2}")
OTHER_RULES = [("템플릿 안내", ("템플릿",)), ("상표", ("상표",)),
               ("면책", ("예고 없이", "권장합니다", "청구될", "예시용", "발행 당시")),
               ("환경 활동 소개", ("5R", "SBTi", "글로벌 콤팩트", "이산화탄소", "brotherearth",
                              "better environment")),
               ("연락처", ("Tel", "고객센터", "brother-korea.com", "(주)", "서울특별시"))]


@dataclass(eq=False)
class PLine(Line):
    head: bool = False


def promo_lines(page):
    out = []
    for block in page.get_text("dict")["blocks"]:
        for ln in block.get("lines", []):
            text = "".join(s["text"] for s in ln["spans"]).strip()
            if not text:
                continue
            size = max(s["size"] for s in ln["spans"])
            font = ln["spans"][0]["font"]
            light = any(k in font for k in ("Lt", "Light", "Thin", "Th"))
            out.append(PLine(text, *ln["bbox"], size=size, head=size >= SIZE_HEAD and not light))
    return out


def merge_inline(lines):
    """같은 높이에 맞붙은 줄("AirPrint" + "®")과 좁은 세로 배지("최대"/"34"/"ppm")를 합친다."""
    lines = sorted(lines, key=lambda l: (l.x0, l.y0))
    out = []
    for l in lines:
        for o in out:
            if abs(o.y0 - l.y0) <= 2 and -2 <= l.x0 - o.x1 <= 3:
                o.text += l.text.strip()
                o.x1 = max(o.x1, l.x1)
                break
        else:
            out.append(l)
    badges = [l for l in out if l.x1 - l.x0 <= BADGE_WIDTH]
    used = set()
    for l in sorted(badges, key=lambda l: l.y0):
        if id(l) in used:
            continue
        stack = [l]
        for o in sorted(badges, key=lambda l: l.y0):
            if id(o) not in used and o is not l and o.y0 > stack[-1].y0 and o.y0 - stack[-1].y0 <= 14 \
                    and min(o.x1, l.x1) > max(o.x0, l.x0):
                stack.append(o)
        if len(stack) > 1:
            for o in stack[1:]:
                used.add(id(o))
            l.text = " ".join(o.text for o in stack)
            l.y1 = stack[-1].y1
            l.head = False
    return [l for l in out if id(l) not in used]


def aligned(a, b):
    return min(abs(a.x0 - b.x0), abs(a.cx - b.cx), abs(a.x1 - b.x1)) <= WRAP_ALIGN


def cluster(lines):
    """[{"head": [줄], "body": [줄]}] — 제목 줄이 새 묶음을 시작한다."""
    groups = []
    for l in sorted(lines, key=lambda l: (l.y0, l.x0)):
        target = None
        for g in reversed(groups):
            last = (g["head"] + g["body"])[-1]
            if aligned(last, l) and l.y0 - last.y1 <= WRAP_GAP and l.y0 >= last.y0:
                target = g
                break
        if target is not None and (not l.head or not target["body"]):
            target["body" if not l.head else "head"].append(l)
        else:
            groups.append({"head": [l] if l.head else [], "body": [] if l.head else [l]})
    return groups


def joined(lines):
    out = ""
    for l in lines:
        out = join_text(out, l.text)
    return out


def note_footer(text, lookup, review, where):
    """본문의 각주 표시 → (붙일 설명 줄들, footnotes)."""
    lines, notes = [], []
    for mark in dict.fromkeys(m.group(1) for m in PROMO_MARK.finditer(text)):
        hit = lookup(mark)
        if hit:
            lines.append(f"{mark} {hit[0]}")
            notes.append({"mark": mark, "text": hit[0], "page": hit[1]})
        else:
            notes.append({"mark": mark, "text": None, "page": None})
            review.append(f"{where}: 각주 표시 `{mark}` 설명 없음")
    return lines, notes


def page_parts(doc_id, pno, lines):
    """한 홍보 쪽 → (blocks, model_lists, page_models, notes, review)."""
    review = []
    lines = [l for l in lines if l.text != "•" and not (PAGE_NO.fullmatch(l.text) and l.y0 < 60)]
    notes, note_lines, body = {}, [], []
    for l in lines:
        m = NOTE_LINE.fullmatch(l.text)
        if m and l.size <= 11:
            notes[m.group(1)] = m.group(2).strip()
            note_lines.append(l)
        else:
            body.append(l)
    model_heads = [l for l in body if re.fullmatch(MODEL_ONE, l.text)]
    list_heads = [h for h in model_heads if h.size >= 12 and any(
        o.y0 > h.y0 and o.y0 - h.y0 < 40 and o is not h and o not in model_heads
        and h.x0 - 80 <= o.x0 <= h.x1 for o in body)]
    page_models = list(dict.fromkeys(h.text for h in model_heads))
    rest = [l for l in body if l not in model_heads]
    model_lists = []
    if list_heads:
        top = min(h.y0 for h in list_heads)
        items = [l for l in rest if l.y0 > top]
        rest = [l for l in rest if l.y0 <= top]
        for h in sorted(list_heads, key=lambda h: h.x0):
            mine = [l for l in items if min(list_heads, key=lambda k: abs(k.x0 - l.x0)) is h]
            model_lists.append((h, sorted(mine, key=lambda l: l.y0)))
    if pno == 1:
        text = " ".join(l.text for l in sorted(rest, key=lambda l: (round(l.y0), l.x0)))
        for old, new in TEXT_FIXES.get((doc_id, pno), []):
            if old in text:
                text = text.replace(old, new)
                review.append(f"p.{pno} 표지: 줄 순서가 깨진 배지를 고침 `{old}` → `{new}`")
        blocks = [{"title": "표지", "section": None, "body": text, "y0": 0, "kind": "cover"}]
        return blocks, model_lists, page_models, notes, note_lines, review
    groups = cluster(rest)
    sections = [g for g in groups if g["head"] and not g["body"]
                and max(l.size for l in g["head"]) >= SIZE_SECTION]
    blocks, small = [], []
    for g in groups:
        y0 = (g["head"] + g["body"])[0].y0
        if g in sections and any(o is not g and (o["head"] + o["body"])[0].y0 > y0 for o in groups) \
                or g in sections and any(h.y0 > y0 for h, _ in model_lists):
            continue
        if not g["head"] and len(joined(g["body"])) < SHORT_TEXT:
            small.append(g)
            continue
        above = [s for s in sections if s["head"][0].y0 < y0 and s is not g]
        sec = joined(max(above, key=lambda s: s["head"][0].y0)["head"]) if above else None
        blocks.append({"title": joined(g["head"]) if g["head"] else None, "section": sec,
                       "body": joined(g["body"]), "y0": y0, "kind": "promo"})
        if not g["head"]:
            review.append(f"p.{pno}: 제목 없는 문단 `{joined(g['body'])[:30]}…`")
    if small:
        blocks.append({"title": "주요 특징 표시", "section": None, "kind": "features",
                       "body": " / ".join(joined(g["body"]) for g in sorted(
                           small, key=lambda g: (g["body"][0].y0, g["body"][0].x0))),
                       "y0": min(g["body"][0].y0 for g in small)})
    secs_for_lists = [s for s in sections if any(h.y0 > s["head"][0].y0 for h, _ in model_lists)]
    for i, (h, items) in enumerate(model_lists):
        above = [s for s in secs_for_lists if s["head"][0].y0 < h.y0]
        model_lists[i] = (h, items, joined(max(above, key=lambda s: s["head"][0].y0)["head"])
                          if above else None)
    return blocks, model_lists, page_models, notes, note_lines, review


def chunk_record(*, chunk_id, doc_id, parent_id, title, section_path, page, models, text,
                 split_method, kind, footnotes=(), part=(1, 1)):
    rec = {
        "chunk_id": chunk_id, "strategy": "brochure", "document_id": doc_id,
        "document_type": "brochure", "source_url": None, "version": None, "collected_at": None,
        "dataset_version": None, "block_id": parent_id or chunk_id, "merged_block_ids": [],
        "parent_chunk_id": parent_id, "section_path": section_path, "title": title,
        "pdf_page_start": page, "pdf_page_end": page, "printed_page_start": None,
        "applicable_models": list(models), "raw_models": list(models),
        "model_source": "brochure_column" if kind == "spec" else "brochure_page",
        "split_method": split_method, "part_index": part[0], "part_count": part[1],
        "text": text, "embed_text": text, "tokens": count_tokens(text),
        "related_sections": [PROMO_LABEL],
        "doc_type": "brochure", "content_kind": kind, "footnotes": list(footnotes)}
    return rec


def count_tokens(text):
    from pipelines.jb.chunk import count_tokens as ct
    return ct(text)


def is_target(doc_id, models):
    return any(m in TARGETS[doc_id] for m in models)


def target_models(doc_id, col):
    """열 모델 중 대상 모델만 (["MFC-T930DW", "MFC-T935DW"] → ["MFC-T930DW"])."""
    return [m for m in col if m in TARGETS[doc_id]]


def off_target_models(doc_id):
    """그 문서 사양표 열에 나오지만 TARGETS에 없는 모델 이름."""
    cols = DOCS[doc_id]["pages"].values()
    return {m for page in cols for col in page for m in col if m not in TARGETS[doc_id]}


MODEL_LIST = re.compile(rf"{MODEL_ONE}(?:(?:, |/){MODEL_ONE})+")


def drop_listed_models(doc_id, value):
    """값 안에서 대상 모델과 함께 나열된 대상 밖 모델 이름(off_target_models)을 구분자와 함께 뺀다.
    → (새 값, 뺀 이름 목록). 대상 모델이 없는 나열·DOCS 열에 없는 이름은 그대로."""
    off, targets, dropped = off_target_models(doc_id), TARGETS[doc_id], []

    def fix(m):
        parts = re.split(r"(, |/)", m.group(0))
        names, seps = parts[0::2], parts[1::2]
        if not any(n in targets for n in names) or not any(n in off for n in names):
            return m.group(0)
        dropped.extend(n for n in names if n in off)
        out = [n for n in names if n not in off]
        sep = seps[0] if len(set(seps)) == 1 else ", "
        return sep.join(out)

    return MODEL_LIST.sub(fix, value), list(dict.fromkeys(dropped))


def clean_shared_models(doc_id, pno, rows, keep):
    """대상 열 레코드의 값에서 대상 밖 모델 이름을 뺀 사본 → (rows, excluded "shared_column_model").
    원래 값은 사본의 raw_value에 남는다(raw = PDF 칸 글은 그대로). 열 이름의 대상 밖 모델
    (MFC-T930DW/MFC-T935DW의 MFC-T935DW)도 열마다 한 번 기록한다."""
    out, log = [], {}
    for r in rows:
        col = tuple(r["column_models"])
        if col not in keep:
            out.append(r)
            continue
        value, dropped = drop_listed_models(doc_id, r["value"])
        if dropped:
            entry = log.setdefault(col, {"dropped": [], "values": []})
            entry["dropped"] += dropped
            entry["values"].append({"section": r["section"], "label": r["label"],
                                    "raw_value": r.get("raw_value", r["value"]), "value": value})
            r = {**r, "value": value, "raw_value": r.get("raw_value", r["value"])}
        out.append(r)
    excluded = []
    for col in keep:
        kept = target_models(doc_id, col)
        entry = log.get(col, {"dropped": [], "values": []})
        dropped = list(dict.fromkeys([m for m in col if m not in kept] + entry["dropped"]))
        if not dropped:
            continue
        excluded.append({
            "document_id": doc_id, "pdf_page": pno, "kind": "shared_column_model",
            "column_models": list(col), "kept": kept, "dropped": dropped,
            "reason": "대상 밖 모델 이름 제거(열 이름·값 나열)", "values": entry["values"],
            "text": f"{col_name(col)} → {col_name(kept)}; 값 {len(entry['values'])}개에서 "
                    f"{', '.join(entry['dropped']) or '-'} 제거"})
    return out, excluded


# (문서, 쪽, 행 이름, 원래 값) 전체 일치 → 칸 값. 괄호 조건이 어느 항목에 붙는지 밝히는 설명만
# 뒤에 붙인다(원래 문구 유지). 일반 규칙이 아니라 이 칸 하나만. 키가 적용되지 않으면 BrochureError.
CELL_NOTES = {("BRO-INKJET-T830", 7, "최대 팩스 크기", "A4, LTR, LEGAL(ADF 사용 시)"):
              "A4, LTR, LEGAL(ADF 사용 시) [ADF 사용 시 조건은 LEGAL에만 표기됨]"}


def apply_cell_notes(records, notes=None):
    """spec_rows 레코드 → CELL_NOTES를 적용한 사본 목록. 원래 값은 사본의 raw_value에 남는다.
    입력 레코드는 바꾸지 않는다. 적용되지 않은 키가 있으면(PDF 값 변경) BrochureError."""
    notes = CELL_NOTES if notes is None else notes
    out, used = [], set()
    for r in records:
        key = (r["document_id"], r["pdf_page"], r["label"], r["value"])
        if key in notes:
            used.add(key)
            r = {**r, "value": notes[key], "raw_value": r["value"]}
        out.append(r)
    unused = [k for k in notes if k not in used]
    if unused:
        raise BrochureError(f"CELL_NOTES 키가 사양표 칸과 일치하지 않음(PDF 변경?): {unused}")
    return out


def build_spec_chunks(records):
    """spec_rows 레코드 → (children, parents, excluded)."""
    children, parents, excluded = [], [], []
    by_page = {}
    for r in records:
        by_page.setdefault((r["document_id"], r["pdf_page"]), []).append(r)
    for (doc_id, pno), rows in by_page.items():
        cols = list(dict.fromkeys(tuple(r["column_models"]) for r in rows))
        for col in cols:
            if not is_target(doc_id, col):
                mine = [r for r in rows if tuple(r["column_models"]) == col]
                excluded.append({"document_id": doc_id, "pdf_page": pno, "kind": "spec_column",
                                 "column_models": list(col), "reason": "대상이 아닌 모델 열",
                                 "rows": len(mine),
                                 "text": " / ".join(f"{r['label']}: {r['value']}" for r in mine)})
        keep = [c for c in cols if is_target(doc_id, c)]
        rows, shared = clean_shared_models(doc_id, pno, rows, keep)
        excluded += shared
        sections = list(dict.fromkeys(r["section"] for r in rows))
        for sec in sections:
            if sec not in SECTION_SLUG:
                raise BrochureError(f"{doc_id} p.{pno} 분류 slug 없음: {sec!r}")
            name = sec or MAIN_SECTION
            pid = f"{doc_id}#p{pno}#{SECTION_SLUG[sec]}"
            srows = [r for r in rows if r["section"] == sec]
            labels = list(dict.fromkeys(r["label"] for r in srows))
            cell = {(r["label"], tuple(r["column_models"])): r for r in srows}
            kids = []
            for n, col in enumerate(keep, start=1):
                vals = [cell[(lb, col)] for lb in labels if (lb, col) in cell]
                if not vals:
                    continue
                tcol = target_models(doc_id, col)
                name_col = col_name(tcol)
                text = (f"[{name_col} {SPEC_LABEL}] {name} — "
                        + " / ".join(f"{r['label']}: {r['value']}" for r in vals))
                notes = [dict(f, label=r["label"]) for r in vals for f in r["footnotes"]]
                kids.append(chunk_record(
                    chunk_id=f"{pid}#{name_col}", doc_id=doc_id, parent_id=pid, title=name,
                    section_path=[SPEC_LABEL, name], page=pno, models=tcol, text=text,
                    split_method="brochure_spec_column", kind="spec", footnotes=notes,
                    part=(n, len(keep))))
            if not kids:
                continue
            head = ("| 항목 | " + " | ".join(md(col_name(target_models(doc_id, c))) for c in keep)
                    + " |")
            table = [head, "|---|" + "---|" * len(keep)]
            for lb in labels:
                vs = [cell.get((lb, c)) for c in keep]
                if any(vs):
                    table.append(f"| {md(lb)} | "
                                 + " | ".join(md(v["value"]) if v else "" for v in vs) + " |")
            ptext = f"[{SPEC_LABEL} · {doc_id} p.{pno}] {name}\n" + "\n".join(table)
            models = [m for c in keep for m in target_models(doc_id, c)]
            parents.append(chunk_record(
                chunk_id=pid, doc_id=doc_id, parent_id=None, title=name,
                section_path=[SPEC_LABEL, name], page=pno, models=models, text=ptext,
                split_method="brochure_spec_table", kind="spec",
                footnotes=[f for k in kids for f in k["footnotes"]]))
            children += kids
    return children, parents, excluded


def models_label(models):
    return ", ".join(models)


def build_promo_page(doc_id, pno, lines, doc_notes):
    """한 홍보 쪽 → (children, parent | None, excluded, review)."""
    blocks, lists, page_models, notes, _, review = page_parts(doc_id, pno, merge_inline(lines))
    lookup = make_lookup([(pno, notes)] + doc_notes)
    targets = TARGETS[doc_id]
    tagged = [m for m in page_models if m in targets]
    if doc_id == "BRO-LASER-L2805":
        models, src = targets, "문서 대상 모델"
    elif pno == 1:
        # 표지 그림 아래 모델명은 예시 사진 설명일 뿐이다. 표지 수치(BTD100 흑백 7,500매/컬러 5,000매)는
        # 사양표 p.6·p.7 "잉크" 행에서 대상 3종 공통이므로 문서 대상 모델 전부로 태그한다.
        models, src = targets, f"표지 → 문서 대상 모델 전부(그림 설명 모델 {tagged}은 태그에 쓰지 않음)"
    elif tagged:
        models, src = tagged, f"쪽에 나온 대상 모델 {tagged}"
    else:
        models, src = targets, "쪽에 대상 모델 표기 없음 → 3종 모두"
    if models == tagged and len(tagged) < len(targets) and blocks:
        review.append(f"p.{pno}: 모델명 없는 블록을 {tagged}로만 태그함(그 쪽 모델명 줄 기준)")
    pid = f"{doc_id}#p{pno}"
    children, excluded, used_notes = [], [], set()
    items = sorted(blocks, key=lambda b: b["y0"])
    for n, b in enumerate(items, start=1):
        title = " > ".join(t for t in (b["section"], b["title"]) if t) or "본문"
        body = b["body"]
        foot, fn = note_footer(f"{b['title'] or ''} {body}", lookup, review, f"p.{pno} {title[:20]}")
        used_notes |= {f["mark"] for f in fn}
        text = (f"[{models_label(models)} {PROMO_LABEL}] {title}" + (f"\n{body}" if body else "")
                + "".join(f"\n{x}" for x in foot))
        children.append(chunk_record(
            chunk_id=f"{pid}#b{n}", doc_id=doc_id, parent_id=pid, title=title,
            section_path=[PROMO_LABEL, title], page=pno, models=models, text=text,
            split_method=f"brochure_{b['kind']}", kind=b["kind"], footnotes=fn))
    badges = PHOTO_BADGES.get((doc_id, pno), {})
    missing = [m for m in badges if m not in {h.text for h, _, _ in lists}]
    if missing:
        raise BrochureError(f"{doc_id} p.{pno} 배지 대상 모델의 특징 목록이 쪽에 없음: {missing}")
    for h, its, sec in lists:
        body = " / ".join(l.text for l in its)
        if h.text not in targets:
            excluded.append({"document_id": doc_id, "pdf_page": pno, "kind": "model_features",
                             "column_models": [h.text], "reason": "대상이 아닌 모델 특징 목록",
                             "text": body})
            continue
        title = " > ".join(t for t in (sec, f"{h.text} 주요 특징") if t)
        text = f"[{h.text} {PROMO_LABEL}] {title}\n{body}"
        if h.text in badges:
            text += "\n제품 사진 위 배지: " + ", ".join(
                f"{b}({BADGE_GLOSS[b]})" for b in badges[h.text])
        children.append(chunk_record(
            chunk_id=f"{pid}#models#{h.text}", doc_id=doc_id, parent_id=pid, title=title,
            section_path=[PROMO_LABEL, title], page=pno, models=[h.text], text=text,
            split_method="brochure_model_features", kind="model_features"))
    unused = {k: v for k, v in notes.items() if k not in used_notes}
    if unused and children:
        host = children[-1] if len(children) == 1 else max(
            (c for c in children if c["content_kind"] == "promo"), key=lambda c: c["chunk_id"],
            default=children[-1])
        for k, v in unused.items():
            host["text"] += f"\n{k} {v}"
            host["embed_text"] = host["text"]
            host["tokens"] = count_tokens(host["text"])
            host["footnotes"].append({"mark": k, "text": v, "page": pno, "unreferenced": True})
            review.append(f"p.{pno}: 본문에 표시 없는 각주 `{k} {v}`를 {host['chunk_id']}에 붙임")
    if not children:
        return [], None, excluded, review
    for i, c in enumerate(children, start=1):
        c["part_index"], c["part_count"] = i, len(children)
    pmodels = list(dict.fromkeys(m for c in children for m in c["applicable_models"]))
    ptext = f"[{models_label(pmodels)} {PROMO_LABEL} · {doc_id} p.{pno}]\n" + "\n\n".join(
        c["text"].partition("] ")[2] for c in children)
    parent = chunk_record(
        chunk_id=pid, doc_id=doc_id, parent_id=None, title=f"{PROMO_LABEL} p.{pno}",
        section_path=[PROMO_LABEL, f"p.{pno}"], page=pno, models=pmodels, text=ptext,
        split_method="brochure_page", kind="promo_page",
        footnotes=[f for c in children for f in c["footnotes"]])
    review.insert(0, f"p.{pno}: 모델 태그 = {src}")
    return children, parent, excluded, review


def classify_other(text):
    if len(text.strip()) <= 2:
        return "조각"
    for reason, keys in OTHER_RULES:
        if any(k in text for k in keys):
            return reason
    return "미분류"


def build_other_page(doc_id, pno, blocks, general=()):
    """기타 쪽 블록 글 → (children, parent | None, excluded, review)."""
    contact, excluded, review = [], [], []
    for text in blocks:
        reason = classify_other(text)
        if reason == "연락처":
            contact.append(text)
            continue
        excluded.append({"document_id": doc_id, "pdf_page": pno, "kind": "other",
                         "reason": reason, "text": text})
        if reason in ("미분류", "조각"):
            review.append(f"p.{pno}: {reason} 블록 제외 `{text[:30]}`")
    for text in general:
        excluded.append({"document_id": doc_id, "pdf_page": pno, "kind": "spec_general",
                         "reason": classify_other(text), "text": text})
    if not contact:
        return [], None, excluded, review
    models = TARGETS[doc_id]
    pid = f"{doc_id}#p{pno}"
    body = " / ".join(contact)
    text = f"[{models_label(models)} {PROMO_LABEL}] 브라더 연락처\n{body}"
    child = chunk_record(chunk_id=f"{pid}#contact", doc_id=doc_id, parent_id=pid,
                         title="브라더 연락처", section_path=[PROMO_LABEL, "연락처"], page=pno,
                         models=models, text=text, split_method="brochure_contact", kind="contact")
    parent = chunk_record(chunk_id=pid, doc_id=doc_id, parent_id=None, title="브라더 연락처",
                          section_path=[PROMO_LABEL, "연락처"], page=pno, models=models,
                          text=f"[{models_label(models)} {PROMO_LABEL} · {doc_id} p.{pno}] 브라더 연락처\n{body}",
                          split_method="brochure_page", kind="contact")
    return [child], parent, excluded, review


def block_texts(page):
    out = []
    for block in page.get_text("dict")["blocks"]:
        lines = [Line("".join(s["text"] for s in ln["spans"]).strip(), *ln["bbox"])
                 for ln in block.get("lines", [])]
        text = joined([l for l in lines if l.text])
        if text:
            out.append(text)
    return out


def build_chunks(records, pages, data_dir=DATA):
    """→ (children, parents, excluded, review{doc: [str]})."""
    children, parents, excluded = build_spec_chunks(apply_cell_notes(records))
    review = {}
    general = {(pg["document_id"], pg["pdf_page"]): pg["review"]["general"] for pg in pages}
    spec_notes = {}
    for pg in pages:
        spec_notes.setdefault(pg["document_id"], []).append((pg["pdf_page"], pg["review"]["notes"]))
    for doc_id in DOCS:
        pdf = pymupdf.open(data_dir / f"{doc_id}.pdf")
        rv = review.setdefault(doc_id, [])
        promo = {p: promo_lines(pdf[p - 1]) for p in PROMO_PAGES[doc_id]}
        promo_notes = {p: page_parts(doc_id, p, merge_inline(promo_lines(pdf[p - 1])))[3]
                       for p in promo}
        for p, lines in promo.items():
            doc_notes = [(q, promo_notes[q]) for q in promo if q != p] + spec_notes.get(doc_id, [])
            c, par, ex, r = build_promo_page(doc_id, p, lines, doc_notes)
            children += c
            parents += [par] if par else []
            excluded += ex
            rv += r
        for p in OTHER_PAGES[doc_id]:
            c, par, ex, r = build_other_page(doc_id, p, block_texts(pdf[p - 1]))
            children += c
            parents += [par] if par else []
            excluded += ex
            rv += r
        for (d, p), gen in general.items():
            if d == doc_id:
                for text in gen:
                    excluded.append({"document_id": d, "pdf_page": p, "kind": "spec_general",
                                     "reason": classify_other(text), "text": text})
    ids = [c["chunk_id"] for c in children + parents]
    dup = [k for k, v in Counter(ids).items() if v > 1]
    if dup:
        raise BrochureError(f"chunk_id 중복: {dup}")
    for c in children + parents:
        if c["tokens"] > WARN_TOKENS:
            print(f"경고: {c['chunk_id']} {c['tokens']} tokens > {WARN_TOKENS}", file=sys.stderr)
    return children, parents, excluded, review


def chunk_summary(children, parents, excluded, review):
    out = {"documents": {}, "excluded": dict(Counter(e["reason"] for e in excluded)),
           "review": review}
    for doc_id in DOCS:
        c = [x["tokens"] for x in children if x["document_id"] == doc_id]
        p = [x["tokens"] for x in parents if x["document_id"] == doc_id]
        out["documents"][doc_id] = {
            "children": len(c), "parents": len(p),
            "children_tokens": {"max": max(c, default=0), "mean": round(statistics.fmean(c), 1) if c else 0},
            "parents_tokens": {"max": max(p, default=0), "mean": round(statistics.fmean(p), 1) if p else 0},
            "by_kind": dict(Counter(x["content_kind"] for x in children if x["document_id"] == doc_id))}
    return out


def render_chunk_review(children, excluded, review):
    out = ["# 브로슈어 청크 검토표", "", "생성: `python -m pipelines.jb.brochure`.", ""]
    for doc_id in DOCS:
        out += [f"## {doc_id}", "", "### 판단이 필요한 블록", ""]
        out += [f"- {md(r)}" for r in review.get(doc_id, [])] or ["없음"]
        out += ["", "### 홍보·기타 쪽 청크", "", "| chunk_id | 모델 | 토큰 | 글 |", "|---|---|---|---|"]
        out += [f"| {c['chunk_id']} | {', '.join(c['applicable_models'])} | {c['tokens']} | "
                f"{md(c['text'][:120])} |" for c in children
                if c["document_id"] == doc_id and c["content_kind"] != "spec"]
        out += ["", "### 제외", "", "| 쪽 | 사유 | 글 |", "|---|---|---|"]
        out += [f"| {e['pdf_page']} | {e['reason']} | {md(e['text'][:80])} |"
                for e in excluded if e["document_id"] == doc_id]
        out.append("")
    return "\n".join(out)


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


QSG_DIR = ROOT / "pipelines" / "jb" / "artifacts" / "qsg"
# Merged chunking "Dp_qsg_bro" (brochure Step 4): {merged name: (base file, brochure file name)}.
MERGED = {
    "chunks_Dp_qsg_bro.jsonl": (QSG_DIR / "chunks_Dp_qsg.jsonl", "chunks_bro.jsonl"),
    "chunks_B_qsg_bro.jsonl": (QSG_DIR / "chunks_B_qsg.jsonl", "chunks_bro_B.jsonl"),
}


def merge_files(base_path, extra_path, out_path):
    """out = base bytes + extra bytes, both copied unchanged (like qsg.merge_file). Both must end with a
    newline and the merged chunk_ids must stay unique. Written to a temp name, then renamed. Returns
    (base records, extra records)."""
    base, extra = Path(base_path).read_bytes(), Path(extra_path).read_bytes()
    for path, data in ((base_path, base), (extra_path, extra)):
        if not data or not data.endswith(b"\n"):
            raise BrochureError(f"{path} is empty or does not end with a newline")
    ids = [json.loads(line)["chunk_id"] for line in (base + extra).decode("utf-8").splitlines() if line.strip()]
    dup = sorted(i for i, n in Counter(ids).items() if n > 1)
    if dup:
        raise BrochureError(f"{out_path}: duplicate chunk_id after merge, e.g. {dup[:3]}")
    out_path = Path(out_path)
    tmp = out_path.with_name(f"{out_path.stem}.building{out_path.suffix}")
    try:
        tmp.write_bytes(base + extra)
        tmp.replace(out_path)
    finally:
        tmp.unlink(missing_ok=True)
    n_base = sum(1 for line in base.decode("utf-8").splitlines() if line.strip())
    return n_base, len(ids) - n_base


def merge(out_dir=OUT_DIR):
    """Write the two merged files of chunking "Dp_qsg_bro" into out_dir from the brochure files there."""
    out_dir = Path(out_dir)
    for name, (base, extra) in MERGED.items():
        n_base, n_extra = merge_files(base, out_dir / extra, out_dir / name)
        print(f"  wrote {(out_dir / name).as_posix()}: {base.name} {n_base} + {extra} {n_extra} = {n_base + n_extra}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", "--out", dest="out", type=Path, default=OUT_DIR)
    ap.add_argument("--merge", action="store_true",
                    help="after building, also write chunks_Dp_qsg_bro.jsonl / chunks_B_qsg_bro.jsonl")
    ap.add_argument("--merge-only", action="store_true",
                    help="only merge the existing brochure chunk files with the QSG merged files (no PDF read)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.merge_only:
        try:
            return merge(args.out)
        except BrochureError as e:
            print(f"중단: {e}", file=sys.stderr)
            return 1
    try:
        pages = convert()
    except BrochureError as e:
        print(f"중단: {e}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.out / "spec_rows.jsonl", [r for pg in pages for r in pg["records"]])
    (args.out / "spec_review.md").write_text(render_review(pages), encoding="utf-8", newline="\n")
    print(json.dumps(summarize(pages), ensure_ascii=False, indent=1))
    try:
        children, parents, excluded, review = build_chunks(
            read_jsonl(args.out / "spec_rows.jsonl"), pages)
    except BrochureError as e:
        print(f"중단: {e}", file=sys.stderr)
        return 1
    write_jsonl(args.out / "chunks_bro.jsonl", children)
    write_jsonl(args.out / "chunks_bro_B.jsonl", parents)
    write_jsonl(args.out / "brochure_excluded.jsonl", excluded)
    (args.out / "chunk_review.md").write_text(render_chunk_review(children, excluded, review),
                                              encoding="utf-8", newline="\n")
    print(json.dumps(chunk_summary(children, parents, excluded, review), ensure_ascii=False, indent=1))
    if args.merge:
        try:
            return merge(args.out)
        except BrochureError as e:
            print(f"중단: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
