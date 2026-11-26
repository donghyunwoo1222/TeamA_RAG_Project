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

실행: .venv/Scripts/python.exe -m pipelines.jb.brochure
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    try:
        pages = convert()
    except BrochureError as e:
        print(f"중단: {e}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "spec_rows.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for pg in pages:
            for r in pg["records"]:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (args.out / "spec_review.md").write_text(render_review(pages), encoding="utf-8", newline="\n")
    print(json.dumps(summarize(pages), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
