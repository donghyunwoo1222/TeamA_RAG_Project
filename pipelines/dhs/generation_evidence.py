"""Select evidence excerpts from the pages already retrieved for generation."""

from collections import Counter
from math import log
import re

from .settings import get_setting


ERROR_HEADER = "오류 메시지 원인 조치"
ERROR_ROW = re.compile(r"^\[[^\]]+\]", re.M)
REFERENCE_HEADER = re.compile(r"^\s*(?:관련 정보|관련 내용:)[ \t]*$", re.M)
SCOPE_LINE = re.compile(r"^(?:관련 모델:|적용 모델:|>>|(?:DCP|MFC|HL)-[A-Z0-9])")
TABLE_LINE = re.compile(r"적용 가능한 모델|운영 체제|상단 \(1\)|용지 유형 용지 크기 용도|^오류 메시지")
STRUCTURED_TABLE = re.compile(
    r"^적용 가능한 모델|^운영 체제 |^용지 유형 용지 크기 용도|^비품 제품 코드 "
    r"|^컴퓨터 요구|^인쇄 용지 사양|^상단 \(1\)", re.M,
)
FOOTNOTE = re.compile(r"^\d+[ \t]+[^\d\s]")
STEP = re.compile(r"^\s*(?:\d+|[a-z])\.")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?\s*(?:mm|cm|dpi|°C|MB|kg|개|매|자|초|분|회|쪽|페이지|시간|g/m[²2])", re.I)
STEP_ASK = re.compile(r"첫\s*단계|메뉴\s*(?:경로|까지)|들어가")
QUESTIONS = re.compile(r"어떻게|무엇|얼마|몇|하나요|되나요|있습니까|있는가")


def page_key(ref):
    return f"{ref['document_id']}#p{ref['pdf_page']}"


def required_pages(draft, grounding):
    keys = {page_key(ref) for ref in draft["evidence"]} if not draft["abstained"] else set()
    if grounding:
        for row in grounding["rows"].values():
            keys.update(row["core"])
            keys.update(row["scope"])
            keys.update(key for notes in row["notes"].values() for key in notes)
    return keys


def evidence_rerank():
    return get_setting("DH_EVIDENCE_RERANK", "off") == "on"


def model_documents(question, original_question=None):
    """Documents whose model catalog covers a requested model, or None when no known model is named."""
    from . import MODEL
    from .setup_guide import INK, LASER, MODELS

    catalog = {**MODELS, "MAN-INKJET-CVT830": MODELS[INK], "MAN-LASER-CVL2508": MODELS[LASER]}
    models = {model.upper() for model in MODEL.findall(question) or MODEL.findall(original_question or "")}
    return {doc for doc, scope in catalog.items() if models.intersection(scope.split())} or None


def scoped_procedure_pages(question, context, grounding):
    from .manual_facts import (
        adf_loading_model, adf_loading_sources, feed_slot_model, feed_slot_sources,
        legal_copy_model, legal_copy_sources, paper_weight_request, paper_weight_sources,
    )

    pages = context.values()
    if legal_copy_model(question):
        return legal_copy_sources(pages)
    if adf_model := adf_loading_model(question):
        return adf_loading_sources(pages, adf_model)
    from . import manual_table_mode, read_row_index

    if grounding is not None and manual_table_mode() == "rows":
        if request := paper_weight_request(question):
            return paper_weight_sources(pages, request[0], read_row_index())
        if slot_model := feed_slot_model(question):
            slot, tray, specs = feed_slot_sources(pages, slot_model, read_row_index())
            return [*slot, tray, *specs]
    return ()


def excerpt_scores(texts, question):
    from . import MODEL, terms

    def keywords(text):
        return set(terms(QUESTIONS.sub(" ", MODEL.sub(" ", text))))

    query = keywords(question)
    bags = {key: keywords(text) & query for key, text in texts.items()}
    frequencies = Counter(word for words in bags.values() for word in words)
    weights = {word: 1 + log((len(texts) + 1) / (count + 1)) for word, count in frequencies.items()}

    def score(words):
        return sum(weights[word] for word in sorted(words & weights.keys()))

    return {key: score(words) for key, words in bags.items()}, lambda text: score(keywords(text))


def error_excerpt(text, question):
    if ERROR_HEADER not in text:
        return None
    rows = list(ERROR_ROW.finditer(text))
    selected = []
    for index, row in enumerate(rows):
        label = " ".join(row[0][1:-1].split())
        # Preserve the complete cause/action row for named display messages.
        aliases = [label, label.split(" (", 1)[0].strip()]
        if any(alias and alias.casefold() in question.casefold() for alias in aliases):
            end = rows[index + 1].start() if index + 1 < len(rows) else len(text)
            selected.append(text[row.start():end].strip())
    if selected:
        if "토너 부족" in question:
            for index, row in enumerate(rows):
                if row[0] == "[토너 교체]":
                    end = rows[index + 1].start() if index + 1 < len(rows) else len(text)
                    selected.insert(0, text[row.start():end].strip())
                    break
        return "\n".join([ERROR_HEADER, *selected])
    return None


WRAPPED_MODELS = re.compile(r"/[ \t]*\n(?=(?:DCP|MFC|HL)-)")


def model_branches(text, models):
    """Split a page with per-model procedures into (lead, requested branches).

    Branches are titled by a bare model list that repeats one of the page's
    ">>" headers. Returns None unless a requested model has its own branch.
    """
    lines = WRAPPED_MODELS.sub("/", text).splitlines()
    headers = {line[2:].strip() for line in lines if line.startswith(">>")}
    starts = [index for index, line in enumerate(lines) if not line.startswith(">>") and line.strip() in headers]
    if len(starts) < 2:
        return None
    from . import MODEL

    kept = []
    ends = [*starts[1:], len(lines)]
    for start, end in zip(starts, ends):
        if models.intersection(model.upper() for model in MODEL.findall(lines[start])):
            kept.extend(lines[start:end])
    if kept and not models.intersection(model.upper() for model in MODEL.findall(lines[starts[-1]])):
        kept.extend(common_tail([lines[start:end] for start, end in zip(starts, ends)]))
    return ("\n".join(lines[:starts[0]]), "\n".join(kept)) if kept else None


def common_tail(branches):
    """Lines the last branch adds after the result lines every branch ends with.

    A page-wide note ("보고서가 인쇄되지 않으면…") follows the last branch only. Every branch must
    end its steps with the same non-empty lines, so a branch's own wrapped step never qualifies.
    """
    tails = []
    for branch in branches:
        last = max((index for index, line in enumerate(branch) if STEP.match(line)), default=None)
        if last is None:
            return []
        tails.append(branch[last + 1:])
    *earlier, final = tails
    shared = earlier[0]
    if not shared or any(tail != shared for tail in earlier) or final[:len(shared)] != shared:
        return []
    return final[len(shared):]


def relevant_excerpt(text, question, score):
    text = REFERENCE_HEADER.split(text, maxsplit=1)[0].rstrip()
    lines = text.splitlines()
    from . import MODEL

    requested = set(MODEL.findall(question.upper()))
    if (STRUCTURED_TABLE.search(text) or len(requested) > 1
            and requested <= set(MODEL.findall(text)) and any(STEP.match(line) for line in lines)):
        return text
    if (evidence_rerank() and len(requested) > 1 and STEP_ASK.search(question)
            and requested & set(MODEL.findall(text)) and any(STEP.match(line) for line in lines)):
        # A cross-line comparison ("각 제품의 첫 단계") names a model from each manual, so one
        # page never lists both; keep its procedure steps for the model it does cover.
        return text
    if len(text) <= 360 or len(lines) < 5:
        return text
    scores = [score(line) for line in lines]
    best = max(scores)
    relevant = set()
    if lines[0].startswith("Home >"):
        relevant.update(range(min(2, len(lines))))
    for index, line in enumerate(lines):
        if SCOPE_LINE.match(line) or TABLE_LINE.search(line) or FOOTNOTE.match(line):
            relevant.add(index)
            if index + 1 < len(lines) and (line.endswith("/") or TABLE_LINE.search(line)):
                relevant.add(index + 1)
        if not scores[index] or scores[index] < best * 0.60:
            continue
        # Keep the local lead-in, wrapped lines and conditions following a match.
        lead = index - 1 if index and not STEP.match(line) else index
        tail = index + 2
        if NUMBER.search(line) or TABLE_LINE.search(line):
            tail += 1
        relevant.update(range(lead, min(tail + 1, len(lines))))
    excerpt = []
    previous = -1
    for index in sorted(relevant):
        if excerpt and index > previous + 1:
            excerpt.append("")
        excerpt.append(lines[index])
        previous = index
    return "\n".join(excerpt) or lines[0]


def select_excerpts(question, context, draft, grounding, original_question=None):
    if not context:
        return {}
    query = question if not original_question else f"{original_question}\n{question}"
    texts = {key: page["text"] for key, page in context.items()}
    scores, score = excerpt_scores(texts, query)
    from .claim_evidence import MARGIN_INTENT, margin_sides, paper_types

    required = required_pages(draft, grounding)
    required.update(page_key(page) for page in scoped_procedure_pages(question, context, grounding) if page)
    margin = bool(MARGIN_INTENT.search(query) and margin_sides(query) and paper_types(query))
    if margin:
        required.update(key for key, text in texts.items() if "상단 (1)" in text and "봉투용지" in text)
    best = max(scores.values())
    # A question naming an inkjet and a laser model weighs each manual on its own: the half with
    # rarer words ("수동 공급 슬롯") otherwise sets a cut the other manual's pages cannot reach.
    tops = {}
    if len({doc for doc in model_documents(question, original_question) or () if doc.startswith("MAN-")}) == 2:
        for key, value in scores.items():
            if key.startswith("MAN-"):
                document = key.partition("#")[0]
                tops[document] = max(tops.get(document, 0), value)
    first = next(iter(texts))
    from . import MODEL

    rerank = evidence_rerank()
    models = {model.upper() for model in MODEL.findall(question) or MODEL.findall(original_question or "")}
    excerpts = {}
    for key, text in texts.items():
        error = error_excerpt(text, query)
        if key in required:
            # Restored row fragments, their destinations and footnotes retain
            # their original model scope and source-page mappings.
            excerpts[key] = text
        elif error:
            excerpts[key] = error
        elif key == first or 0 < scores[key] >= tops.get(key.partition("#")[0], best) * (
                0.30 if key.startswith("QSG-") else 0.57):
            # Retain the strongest topic's complete procedure so lexical gaps
            # do not remove a condition or option. The short guide passages
            # already preserve step boundaries from indexing.
            full = scores[key] == best or key.startswith("QSG-")
            body = REFERENCE_HEADER.split(text, maxsplit=1)[0].rstrip()
            if rerank and (branches := model_branches(body, models)):
                # Send the requested model's procedure whole, without other models' branches.
                lead, kept = branches
                excerpts[key] = f"{lead if full else relevant_excerpt(lead, query, score)}\n{kept}"
            elif full:
                excerpts[key] = body
            else:
                excerpts[key] = relevant_excerpt(text, query, score)
    if not rerank:
        return excerpts
    # Another product line's manual or guide cannot support the requested model.
    documents = model_documents(question, original_question)
    return {key: text for key, text in excerpts.items()
            if documents is None or key in required or key.partition("#")[0] in documents}
