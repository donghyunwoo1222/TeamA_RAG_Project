"""Verify focused numeric claims against the specific table row in the item input."""

from decimal import Decimal
import re

from .setup_guide import MODEL_NAME

MARGIN_LABEL = re.compile(r"인쇄(?:가)?\s*불가능(?:한)?\s*영역")
MARGIN_INTENT = re.compile(rf"{MARGIN_LABEL.pattern}|(?:인쇄\s*)?여백")
SIDE = re.compile(r"상단|하단|왼쪽|오른쪽")
MEDIUM = re.compile(r"봉투(?:용지)?|낱장(?:\s*용지)?")
MARGIN_HEADER = re.compile(r"(?:(?:상단|하단|왼쪽|오른쪽)\s*\([1-4]\)\s*){4}")
MM = re.compile(r"(?<![\d.,-])([0-9]+(?:\.[0-9]+)?)\s*mm\b", re.I | re.ASCII)
MARGIN_ROW = re.compile(r"(낱장|봉투용지)\s+((?:[0-9]+(?:\.[0-9]+)?\s*mm\s*){4})", re.I)
MARGIN_CONFLICT = re.compile(r"스캔|복사|양면|테두리\s*없|여백\s*없이|\b(?:cm|inch(?:es)?|A[0-9]|Letter|Legal)\b", re.I)

STARTER = re.compile(r"인박스\s*토너|(?:동봉|기본\s*제공|제품과\s*함께\s*제공)(?:되는|된)?\s*토너")
OTHER_TONER = re.compile(r"(?:표준|대용량|초대용량|교체용|별매)\s*토너")
YIELD_CONFLICT = re.compile(r"최대|최소|양면|해외|전\s*세계|미국|캐나다|일본|중국|유럽|인도네시아")
NUMERIC_RANGE = re.compile(r"\d\s*(?:~|～|–|—|-)\s*\d")
PAGE_COUNT = re.compile(r"(?<![\d,.-])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*(?:페이지|쪽)")
YIELD_ROW = re.compile(r"^약\s+(?P<count>[\d,]+)\s*페이지(?:\s+\d+)*\s*(?P<scope>.*)$", re.M)
TONER_TABLE = re.compile(r"^비품 제품 코드\s+대략적인 수명\s+\(페이지 출력량\)\s+적용 가능한 모델\s*$", re.M)
STARTER_ROW = re.compile(r"^인박스\s*토너:\s*\n\(제품과 함께 제공됨\)\s*\n", re.M)
COUNTRIES = re.compile(r"한국|호주|뉴질랜드|인도(?!네시아)|필리핀")
REGION_INTENT = re.compile(r"국가|지역|국내|해외|기준|에서\s*(?:구입|구매|판매)|(?:구입|구매|판매)한")
SCOPE = re.compile(r"\(([^()]+)\)")
RENDERED_ROW = re.compile(r"^복원 표 행 · ", re.M)


def model_ids(text):
    return {match.upper() for match in MODEL_NAME.findall(text)}


def countries(text):
    result = set(COUNTRIES.findall(text))
    if "국내" in text:
        result.add("한국")
    return result


def paper_types(text):
    return {"봉투" if name.startswith("봉투") else "낱장" for name in MEDIUM.findall(text)}


def margin_table(text, medium):
    lines = text.splitlines()
    if not any(MARGIN_LABEL.fullmatch(line.strip()) for line in lines):
        return {}
    for i, line in enumerate(lines):
        if not MARGIN_HEADER.fullmatch(line.strip()):
            continue
        sides = SIDE.findall(line)
        if len(set(sides)) != 4:
            continue
        for row in lines[i + 1:]:
            match = MARGIN_ROW.fullmatch(row.strip())
            if not match:
                break
            if paper_types(match[1]) == {medium}:
                return dict(zip(sides, map(Decimal, MM.findall(match[2])), strict=True))
    return {}


def margin_supported(question, answer, medium, text):
    asked = set(SIDE.findall(question))
    explicit = paper_types(answer)
    if (not asked or explicit - {medium} or MARGIN_CONFLICT.search(question)
            or MARGIN_CONFLICT.search(MARGIN_LABEL.sub("", answer)) or NUMERIC_RANGE.search(answer)):
        return False
    table = margin_table(text, medium)
    verified = set()
    start = 0
    for match in MM.finditer(answer):
        sides = set(SIDE.findall(answer[start:match.start()])) or (asked if len(asked) == 1 else set())
        if not sides or any(table.get(side) != Decimal(match[1]) for side in sides):
            return False
        verified.update(sides)
        start = match.end()
    return asked <= verified


def starter_yield_rows(text, model, regions):
    """Yield each source row's value and the regions it supports for this model."""
    matches = list(TONER_TABLE.finditer(text))
    headings = [text[:header.start()].rstrip().rsplit("\n", 1)[-1] for header in matches]
    section_regions = set().union(*(countries(heading) for heading in headings))
    for i, (header, heading) in enumerate(zip(matches, headings, strict=True)):
        group = countries(heading)
        if "기타 국가" in heading:
            group = regions - section_regions
        if not regions & group:
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[header.end():end]
        start = STARTER_ROW.search(block)
        if not start:
            continue
        rows = block[start.end():]
        # Stop at footnotes, another part, or the next geographic table.
        rows = re.split(r"\n(?:\d+\s+대략적인|\d+\s+A4|[^\n]+의 경우\s*\n|드럼 유니트|관련 정보)", rows, maxsplit=1)[0]
        values = list(YIELD_ROW.finditer(rows))
        for j, value in enumerate(values):
            ending = values[j + 1].start() if j + 1 < len(values) else len(rows)
            model_text = value["scope"] + " " + rows[value.end():ending]
            supported = set()
            scope = group
            for pos, segment in enumerate(SCOPE.split(model_text)):
                if pos % 2:
                    explicit = countries(segment)
                    # Unknown annotations must not inherit the surrounding region.
                    scope = group - explicit if "제외" in segment and explicit else group & explicit
                elif model in model_ids(segment):
                    supported.update(scope)
            if supported:
                yield int(value["count"].replace(",", "")), supported


def selected_citations(question, original_question, answer, cited, context, grounding):
    """Return None for other intents, or pages that prove this numeric item."""
    parent = original_question or question
    media = paper_types(question) or paper_types(parent)
    margin = bool(SIDE.search(question) and MARGIN_INTENT.search(parent) and media)
    toner = bool(STARTER.search(question) and (countries(question) or REGION_INTENT.search(question)))
    if not (margin or toner):
        return None
    requested = model_ids(question)
    if len(requested) != 1 or model_ids(answer) - requested or grounding["unknown_models"]:
        return []
    if margin:
        if len(media) != 1:
            return []
        medium = next(iter(media))

        def supports(text):
            return margin_supported(question, answer, medium, text)
    else:
        regions = countries(question)
        numbers = {int(n.replace(",", "")) for n in PAGE_COUNT.findall(answer)}
        if (len(regions) != 1 or len(numbers) != 1
                or OTHER_TONER.search(answer) or YIELD_CONFLICT.search(answer) or NUMERIC_RANGE.search(answer)):
            return []
        country = next(iter(regions))
        claimed_regions = regions | countries(answer)
        model = next(iter(requested))

        def supports(text):
            rows = list(starter_yield_rows(text, model, claimed_regions))
            values = {value for value, scope in rows if country in scope}
            return numbers == values and any(
                value in numbers and claimed_regions <= scope for value, scope in rows
            )

    # Search only this item's input. Prefer a supporting citation the model chose,
    # then a direct alternative. Table prefixes are summaries, not raw table text.
    for key in dict.fromkeys([*cited, *context]):
        if key not in context or not requested <= set(grounding["source_models"].get(key, ())):
            continue
        text = context[key]["text"]
        if RENDERED_ROW.search(text):
            # This parser is for raw tables. Restored rows keep their own validation.
            _, marker, original = text.partition("\n\nHome >")
            if not marker:
                continue
            text = "Home >" + original
        if supports(text):
            return [key]
    return []
