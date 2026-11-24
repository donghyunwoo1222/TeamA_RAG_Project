"""Recover verified continuations in Brother's extracted appendix tables."""

import re
from collections import defaultdict


SPEC_START = "Home > 부록 > 사양"
SECTION = re.compile(r"[가-힣A-Za-z ()-]+ 사양|지원되는 프로토콜 및 보안 기능")
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
GROUP = r"[•] \(?[A-Z0-9-]+(?:/[ \t]*\n?[A-Z0-9-]+)*\)?"
NUMBERED_NOTE = re.compile(r"(?m)^(?P<mark>[1-9]) (?P<body>[^\n]*)(?:\n(?![1-9] )[가-힣][^\n]*)*")


def appendix_tables(chunks, document):
    pages = sorted(
        (chunk for chunk in chunks if chunk["document_id"] == document), key=lambda c: c["pdf_page"],
    )
    tables = defaultdict(list)
    title = None
    previous_page = None
    for page in pages:
        body = re.sub(r"\n\d+\s*\Z", "", page["text"].strip())
        if body.startswith(SPEC_START):
            title = None
        elif previous_page is None:
            continue
        elif page["pdf_page"] != previous_page + 1 or body.startswith("Home >"):
            break
        previous_page = page["pdf_page"]
        for raw_line in body.split("\n"):
            line = raw_line.strip()
            if SECTION.fullmatch(line):
                title = line
            elif title and line:
                tables[title].append((page["pdf_page"], line))
    return tables


class Table:
    def __init__(self, lines):
        self.lines = lines
        self.text = "\n".join(line for _, line in lines)

    def match(self, pattern):
        return re.search(pattern, self.text, re.M)

    def extract(self, match, group=0):
        offset = self.text.count("\n", 0, match.start(group))
        return [(page, line) for (page, _), line in zip(self.lines[offset:], match[group].split("\n"))]

    def notes(self, marks):
        # Footnote numbering restarts in every named appendix table.
        notes = {}
        for match in NUMBERED_NOTE.finditer(self.text):
            mark = match["mark"]
            if mark in notes:
                return []
            notes[mark] = self.extract(match)
        return [line for mark in marks if mark in notes for line in notes[mark]] if set(marks) <= notes.keys() else []


def model_values(table, anchor, value_pattern, models):
    """Extract values belonging to the exact requested models under a named row."""
    start = table.match(anchor)
    if not start or not models:
        return []
    pattern = re.compile(
        rf"(?P<scope>{GROUP})\n(?:소비 전력\n\(평균\)\n)?(?P<value>{value_pattern})(?:\n|$)", re.M,
    )
    coverage = set()
    rows = []
    cursor = start.end()
    while match := pattern.match(table.text, cursor):
        matches = models & {model.upper() for model in MODEL.findall(match["scope"])}
        if matches:
            coverage |= matches
            rows.extend(table.extract(match, "scope"))
            rows.extend(table.extract(match, "value"))
        cursor = match.end()
    return rows if coverage == models else []


def general_rows(table, question, models):
    if re.search(r"비품|중량|무게|kg", question, re.I):
        return "중량(비품 포함)", model_values(table, r"^중량\(비품 포함\) ", r"\d+(?:\.\d+)? kg", models)
    if re.search(r"소비\s*전력", question) and re.search(r"\bOff\b|꺼|전원\s*끄", question, re.I):
        for match in re.finditer(
            rf"(?m)^(?:소비 전력 [1-9] )?(?P<scope>{GROUP})\n복사 [1-9]:[^\n]+\n대기 [1-9]:[^\n]+"
            r"\n절전 [1-9]:[^\n]+\n(?P<off>전원 Off (?P<marks>[1-9](?: [1-9])*):[^\n]+)",
            table.text,
        ):
            if models and models <= {model.upper() for model in MODEL.findall(match["scope"])}:
                notes = table.notes(match["marks"].split())
                if notes:
                    return "소비 전력 · 전원 Off", table.extract(match, "scope") + table.extract(match, "off") + notes
    if re.search(r"소비\s*전력", question) and "저소음" not in question and ("인쇄" in question or "복사" in question):
        rows = []
        modes = [mode for mode in ("인쇄", "복사") if mode in question]
        for mode in modes:
            part = model_values(table, rf"^{mode} [1-9] ", r"\d+(?:\.\d+)? °C에서 약 \d+(?:\.\d+)? W", models)
            if not part:
                return None
            rows.extend((page, f"{mode} | {line}") for page, line in part)
        return "평균 소비 전력", rows
    if re.search(r"ADF|자동 문서 공급장치", question, re.I) and re.search(r"몇\s*(?:장|매)|최대|용량", question):
        match = table.match(
            r"^자동 문서 공급장치\(ADF\) 최대 \d+매\n(?P<scope>\([\w/\n-]+\))\n용지: \d+gsm",
        )
        if match and models <= {model.upper() for model in MODEL.findall(match["scope"])}:
            return "자동 문서 공급장치(ADF) 용량", table.extract(match)
    return None


def footnoted_rows(table, title, question, models):
    selected_groups = (0,)
    if title == "인터페이스 사양" and re.search(r"\bUSB\b", question, re.I) and re.search(
        r"USB\s*1\.1|타사|허브", question, re.I,
    ):
        row_title = "USB"
        pattern = r"^USB 유형:[^\n]+\n버전: USB 2\.0 고속 (?P<marks>[1-9](?: [1-9])*)"
    elif title == "프린터 사양" and re.search(r"인쇄\s*폭|인쇄하는\s*폭|인쇄\s*너비", question):
        row_title = "인쇄 폭"
        pattern = (
            r"^인쇄 폭 (?P<mark>[1-9]) \d+(?:\.\d+)?\s*mm\n"
            r"여백 없이 인쇄 (?P<marks>[1-9]): \d+(?:\.\d+)?\s*mm"
        )
    elif title == "인쇄 용지 사양" and re.search(r"다용도\s*용지함|\bMP\b", question, re.I) and re.search(
        r"용량|최대|몇\s*(?:장|매)|한\s*번에", question,
    ):
        row_title = "다용도 용지함 용량"
        pattern = (
            r"^(?P<tray>다용도 용지함 [1-9]\n(?P<scope>\([\w/\n-]+\)))"
            r"\n(?:(?!^수동 급지 슬롯).+\n){1,12}?"
            r"(?P<capacity>최대 용지\n용량 (?P<marks>[1-9])\n최대 \d+매[^\n]+)"
        )
        selected_groups = ("tray", "capacity")
    else:
        return None
    match = table.match(pattern)
    if not match:
        return None
    groups = match.groupdict()
    if groups.get("scope") and not models <= {model.upper() for model in MODEL.findall(groups["scope"])}:
        return None
    marks = [mark for mark in (groups.get("mark"), *groups["marks"].split()) if mark]
    notes = table.notes(marks)
    if notes:
        rows = [record for group in selected_groups for record in table.extract(match, group)]
        return f"{title} · {row_title}", rows + notes
    return None


def supplement_tables(context, chunks, question, manual_ids):
    models = {model.upper() for model in MODEL.findall(question)}
    selected = defaultdict(set)
    for page in context:
        if page["document_id"] in manual_ids:
            selected[page["document_id"]].add(page["pdf_page"])
    excerpts = defaultdict(dict)
    for document, candidates in selected.items():
        tables = appendix_tables(chunks, document)
        known = {model.upper() for lines in tables.values() for _, line in lines for model in MODEL.findall(line)}
        requested = models & known
        if models and not requested:
            continue
        for title, lines in tables.items():
            if not candidates.intersection(page for page, _ in lines):
                continue
            table = Table(lines)
            match = (
                general_rows(table, question, requested) if title == "일반 사양"
                else footnoted_rows(table, title, question, requested)
            )
            if not match:
                continue
            label, rows = match
            pages = {page for page, _ in rows}
            if len(pages) < 2 or max(pages) - min(pages) > 3 or not pages & candidates:
                continue
            for page, line in rows:
                excerpts[(document, page)].setdefault(label, {})[line] = None

    original = {(page["document_id"], page["pdf_page"]): page for page in context}
    for (document, page), sections in excerpts.items():
        excerpt = "\n\n".join(f"표 연결 근거 · {label}\n" + "\n".join(lines) for label, lines in sections.items())
        source = original.get((document, page))
        if source:
            excerpt += "\n\n" + source["text"]
        original[(document, page)] = {"document_id": document, "pdf_page": page, "text": excerpt}
    return list(original.values())
