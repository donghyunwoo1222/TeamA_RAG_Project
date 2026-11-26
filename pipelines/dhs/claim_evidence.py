"""Verify focused numeric claims against the specific table row in the item input."""

from decimal import Decimal
import re

from .setup_guide import MODEL_NAME

MARGIN_LABEL = re.compile(r"인쇄(?:가)?\s*불가능(?:한)?\s*영역")
MARGIN_INTENT = re.compile(rf"{MARGIN_LABEL.pattern}|인쇄(?:가)?\s*되지\s*않는\s*영역|(?:인쇄\s*)?여백")
SIDE = re.compile(r"상단|하단|왼쪽|오른쪽")
SIDE_WORD = re.compile(rf"{SIDE.pattern}|위\s*쪽|아래\s*쪽")
SIDE_ALIASES = {"위쪽": "상단", "아래쪽": "하단"}
MEDIUM = re.compile(r"봉투(?:용지)?|낱장(?:\s*용지)?")
MARGIN_HEADER = re.compile(r"(?:(?:상단|하단|왼쪽|오른쪽)\s*\([1-4]\)\s*){4}")
MM = re.compile(r"(?<![\d.,-])([0-9]+(?:\.[0-9]+)?)\s*mm\b", re.I | re.ASCII)
MARGIN_ROW = re.compile(r"(낱장|봉투용지)\s+((?:[0-9]+(?:\.[0-9]+)?\s*mm\s*){4})", re.I)
MARGIN_CONFLICT = re.compile(r"스캔|복사|양면|테두리\s*없|여백\s*없이|\b(?:cm|inch(?:es)?|A[0-9]|Letter|Legal)\b", re.I)

TONER_STATUS = re.compile(r"토너\s*(부족|교체)")
TONER_ACTION = re.compile(r"할\s*일|해\s*둘\s*일|무엇을|뭘|어떻게|어떤\s*조치|준비")
TONER_STOP_ASK = re.compile(r"멈춰|멈추|중단|정지")
TONER_OTHER_TOPIC = re.compile(r"팩스|메모리")
TONER_CONTINUES = re.compile(r"인쇄(?:를|는)?\s*계속할\s*수\s*있(?:습니다|다|어요|으며|고|지만|으나|는데)")
TONER_STOPS = re.compile(
    r"인쇄(?:\s*작업)?(?:이|은|가)?\s*중단(?:됩(?:니다)?|되(?:지만|나|는데))"
    r"|인쇄(?:를|는)?\s*중단(?:해야|하세요)"
)
TONER_ORDER = re.compile(
    r"(?:교체용|새)\s*토너(?:\s*카트리지)?(?:를|는)?\s*(?:(?:미리|지금)\s*)?"
    r"주문(?:해\s*두|하세요|하십시오|하는\s*(?:것|게))"
)
TONER_NO_ORDER = re.compile(r"주문(?:할\s*필요(?:가)?\s*없|하지\s*않아도)")
# "[토너 교체]가 표시될 때 … 사용할 수 있도록" or "… 때 사용할 새 토너" names when the ordered
# cartridge is used, not when to order.
TONER_READY = re.compile(
    r"\[?토너\s*교체\]?\s*(?:메시지)?(?:가|이)?\s*(?:표시될|나타날|뜰)\s*(?:때|경우)[^.,]*?"
    r"(?:수\s*있도록|대비(?:해|하여)|위해(?:서)?"
    r"|(?:사용|교체)할\s*(?=(?:새|교체용)?\s*(?:토너|카트리지))|쓸\s*(?=(?:새|교체용)?\s*(?:토너|카트리지)))"
)
TONER_CLAUSE_BREAK = re.compile(r"[.!?。;\n]|(?:(?<=지만)|(?<=으나)|(?<=는데)|(?<=이며)|(?<=이고))[ \t]*,?[ \t]*")
MESSAGE_TABLE_GROUP = re.compile(
    r"^((?:[A-Z]+-[A-Z0-9]+/\s*\n?)*[A-Z]+-[A-Z0-9]+)\s*\n오류 메시지 원인 조치$", re.M
)

BLOCK_LIST = r"(?:차단|수신\s*거부)\s*(?:목록|리스트)|블랙\s*리스트"
CALLER_MEMORY = r"(?:호출자|발신자)\s*ID\s*메\s*모리"
NUMBER_STORES = re.compile(rf"(?P<block>{BLOCK_LIST})|(?P<caller>{CALLER_MEMORY})", re.I)
NUMBER_LIMIT_ASK = re.compile(r"최대|한도|상한|몇\s*(?:개|건|명)")
NUMBER_COUNT = re.compile(r"(\d+(?:,\d{3})*)\s*(?:개|건)")
NUMBER_LIMIT = re.compile(rf"(?:최대|한도\s*[은는이가:]?|상한\s*[은는이가:]?)\s*{NUMBER_COUNT.pattern}")

STARTER = re.compile(r"인박스\s*토너|(?:동봉|기본\s*제공|제품과\s*함께\s*제공)(?:되는|된)?\s*토너")
OTHER_TONER = re.compile(r"(?:표준|대용량|초대용량|교체용|별매)\s*토너")
YIELD_CONFLICT = re.compile(r"최대|최소|양면|해외|전\s*세계|미국|캐나다|일본|중국|유럽|인도네시아")
NUMERIC_RANGE = re.compile(r"\d\s*(?:~|～|–|—|-)\s*\d")
PAGE_COUNT = re.compile(r"(?<![\d,.-])([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*(?:페이지|쪽)")
YIELD_ROW = re.compile(r"^약\s+(?P<count>[\d,]+)\s*페이지(?:\s+\d+)*\s*(?P<scope>.*)$", re.M)
TONER_TABLE = re.compile(r"^비품 제품 코드\s+대략적인 수명\s+\(페이지 출력량\)\s+적용 가능한 모델\s*$", re.M)
TONER_KIND = re.compile(r"(표준|초대용량|대용량)\s*토너")
TONER_CODE = re.compile(r"\bTN-?\d+[A-Z]*\b", re.I | re.ASCII)
TONER_CODE_LINE = re.compile(rf"^({TONER_CODE.pattern})(?:[ \t]+\(([^()\n]+)\))?[ \t]*$", re.M | re.I | re.ASCII)
TONER_CODE_ROW = re.compile(
    rf"^{TONER_KIND.pattern}:[ \t]*\n"
    rf"(?P<codes>(?:{TONER_CODE.pattern}(?:[ \t]+\([^()\n]+\))?[ \t]*\n)+)"
    rf"약[ \t]+[\d,]+페이지(?:[ \t]+\d+)*[ \t]+"
    rf"(?P<models>{MODEL_NAME.pattern}(?:/[ \t]*\n?[ \t]*{MODEL_NAME.pattern})*)[ \t]*$",
    re.M | re.ASCII,
)
DRUM_YIELD_ROW = re.compile(
    rf"^약[ \t]+(?P<count>[\d,]+)페이지(?:[ \t]+\d+)*[ \t]+"
    rf"(?P<models>{MODEL_NAME.pattern}(?:/[ \t]*\n?[ \t]*{MODEL_NAME.pattern})*)[ \t]*$",
    re.M | re.ASCII,
)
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


def margin_sides(text):
    words = ("".join(word.split()) for word in SIDE_WORD.findall(text))
    return {SIDE_ALIASES.get(word, word) for word in words}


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
    asked = margin_sides(question)
    explicit = paper_types(answer)
    if (not asked or explicit - {medium} or MARGIN_CONFLICT.search(question)
            or MARGIN_CONFLICT.search(MARGIN_LABEL.sub("", answer)) or NUMERIC_RANGE.search(answer)):
        return False
    table = margin_table(text, medium)
    verified = set()
    start = 0
    for match in MM.finditer(answer):
        sides = margin_sides(answer[start:match.start()]) or (asked if len(asked) == 1 else set())
        if not sides or any(table.get(side) != Decimal(match[1]) for side in sides):
            return False
        verified.update(sides)
        start = match.end()
    return asked <= verified


def toner_codes_for_region(text, model, kind, region):
    headers = list(TONER_TABLE.finditer(text))
    headings = [text[:header.start()].rstrip().rsplit("\n", 1)[-1] for header in headers]
    named_regions = set().union(*(countries(heading) for heading in headings))
    codes = set()
    for i, (header, heading) in enumerate(zip(headers, headings, strict=True)):
        other_countries = heading == "기타 국가의 경우"
        if region not in countries(heading) and not (other_countries and region not in named_regions):
            continue
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        for row in TONER_CODE_ROW.finditer(text, header.end(), end):
            if row[1] != kind or model not in model_ids(row["models"]):
                continue
            options = TONER_CODE_LINE.findall(row["codes"])
            named_options = set().union(*(countries(scope) for _, scope in options))
            for code, scope in options:
                if (not scope or region in countries(scope)
                        or scope == "기타 국가의 경우" and region not in named_options):
                    codes.add(code.upper().replace("-", ""))
    return codes


def standard_toner_yields(text, model, code, region):
    """Return page yields only for the requested region, model and toner code."""
    headers = list(TONER_TABLE.finditer(text))
    headings = [text[:header.start()].rstrip().rsplit("\n", 1)[-1] for header in headers]
    named_regions = set().union(*(countries(heading) for heading in headings))
    yields = set()
    for i, (header, heading) in enumerate(zip(headers, headings, strict=True)):
        other_countries = heading == "기타 국가의 경우"
        if region not in countries(heading) and not (other_countries and region not in named_regions):
            continue
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        for row in TONER_CODE_ROW.finditer(text, header.end(), end):
            if row[1] != "표준" or model not in model_ids(row["models"]):
                continue
            options = TONER_CODE_LINE.findall(row["codes"])
            named_options = set().union(*(countries(scope) for _, scope in options))
            if not any(value.upper().replace("-", "") == code and
                       (not scope or region in countries(scope) or
                        scope == "기타 국가의 경우" and region not in named_options)
                       for value, scope in options):
                continue
            values = PAGE_COUNT.findall(row.group(0))
            if len(values) == 1:
                yields.add(int(values[0].replace(",", "")))
    return yields


def drum_yields(text, model):
    """Read the model-scoped drum table, not a nearby generic life estimate."""
    _, marker, rows = text.partition("드럼 유니트:\n")
    if not marker:
        return set()
    return {int(row["count"].replace(",", "")) for row in DRUM_YIELD_ROW.finditer(rows)
            if model in model_ids(row["models"])}


def consumables_count_citations(question, answer, cited, context, grounding, requested):
    """Validate a starter-to-drum standard-cartridge calculation from cited tables."""
    regions = countries(question)
    codes = {code.upper().replace("-", "") for code in TONER_CODE.findall(question)}
    claimed_codes = {code.upper().replace("-", "") for code in TONER_CODE.findall(answer)}
    if (len(requested) != 1 or len(regions) != 1 or len(codes) != 1
            or claimed_codes - codes or countries(answer) - regions):
        return []
    model, region, code = next(iter(requested)), next(iter(regions)), next(iter(codes))
    starters, standards, drums = set(), set(), set()
    proof = {}
    for key in dict.fromkeys(cited):
        if key not in context or not requested <= set(grounding["source_models"].get(key, ())):
            continue
        raw = context[key]["text"]
        found = (starter_yield_rows(raw, model, regions),
                 standard_toner_yields(raw, model, code, region), drum_yields(raw, model))
        starter = {value for value, scope in found[0] if region in scope}
        for kind, values in (("starter", starter), ("standard", found[1]), ("drum", found[2])):
            if values:
                proof.setdefault(kind, key)
                {"starter": starters, "standard": standards, "drum": drums}[kind].update(values)
    if not all(len(values) == 1 for values in (starters, standards, drums)):
        return []
    starter, standard, drum = next(iter(starters)), next(iter(standards)), next(iter(drums))
    if standard <= 0 or drum <= starter:
        return []
    expected = (drum - starter + standard - 1) // standard
    counts = {int(value.replace(",", "")) for value in NUMBER_COUNT.findall(answer)}
    pages = {int(value.replace(",", "")) for value in PAGE_COUNT.findall(answer)}
    if counts != {expected} or pages - {1, starter, standard, drum, drum - starter}:
        return []
    return list(dict.fromkeys(proof[kind] for kind in ("starter", "standard", "drum")))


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


def toner_status_task(question, original_question):
    """Resolve the device message for a print-status or preparation question."""
    statuses = set(TONER_STATUS.findall(question) or TONER_STATUS.findall(original_question or ""))
    if len(statuses) != 1:
        return None
    status = next(iter(statuses))
    if TONER_OTHER_TOPIC.search(question):
        # "인쇄가 멈췄습니다" is then the premise; the question asks about incoming faxes or memory.
        return None
    if "인쇄" in question and (TONER_STOP_ASK.search(question) or "계속" in question):
        return status, "print"
    if status == "부족" and TONER_ACTION.search(question):
        return status, "order"
    return None


def toner_message_model_scopes(chunks):
    """Keep each continuation page under its own error-table model heading."""
    scopes = {}
    in_messages = False
    models = set()
    for chunk in sorted((c for c in chunks if c["document_id"] == "MAN-LASER-CVL2508"),
                        key=lambda c: c["pdf_page"]):
        text = chunk["text"]
        if text.startswith("Home >"):
            in_messages = text.splitlines()[0].strip().endswith("> 오류 및 유지보수 메시지")
            models = set()
        if in_messages:
            if group := MESSAGE_TABLE_GROUP.search(text):
                models = model_ids(group[1])
            scopes[f"{chunk['document_id']}#p{chunk['pdf_page']}"] = models
    return scopes


def toner_status_supported(task, answer, text, requested):
    status, action = task
    row = re.search(rf"^\[토너\s*{status}\](.*?)(?=^\[|\Z)", text, re.M | re.S)
    if "오류 메시지 원인 조치" not in text or not row:
        return False
    if (scoped := model_ids(row[1])) and not requested <= scoped:
        return False
    # A contrast can start a new condition before the sentence ends.
    condition = status
    print_claim = order_claim = False
    for clause in TONER_CLAUSE_BREAK.split(answer):
        scopes = set(TONER_STATUS.findall(clause))
        continues, stops = TONER_CONTINUES.search(clause), TONER_STOPS.search(clause)
        orders, no_order = TONER_ORDER.search(clause), TONER_NO_ORDER.search(clause)
        ready = TONER_READY.search(clause)
        if (orders and ready and ready.end() <= orders.start()
                and not (continues or stops or no_order)):
            scopes = set(TONER_STATUS.findall(clause[:ready.start()] + clause[ready.end():]))
        if len(scopes) > 1:
            if continues or stops or orders or no_order:
                return False
            continue
        if scopes:
            condition = next(iter(scopes))
        if (continues and condition != "부족") or (stops and condition != "교체"):
            return False
        if condition == "부족" and no_order:
            return False
        print_claim |= condition == status and bool(continues or stops)
        order_claim |= condition == status and bool(orders)
    if status == "교체":
        return print_claim and bool(re.search(r"모든\s*인쇄\s*작업이\s*중단됩니다", row[1]))
    if action == "order":
        return order_claim and bool(re.search(r"지금\s*새\s*토너\s*카트리지를\s*주문하\s*십시오", row[1]))
    return print_claim and bool(TONER_CONTINUES.search(row[1]))


def number_store_task(question):
    cue = NUMBER_LIMIT_ASK.search(question)
    if not cue:
        return None
    stores = list(NUMBER_STORES.finditer(question))
    if stores:
        before_cue = [match for match in stores if match.start() < cue.start()]
        return (before_cue or stores)[-1].lastgroup
    if re.search(r"차단(?:할|하는|할 수 있는)\s*(?:전화\s*|팩스\s*)?번호", question):
        return "block"
    return None


BLOCK_SECTION = re.compile(BLOCK_LIST)


def section_title(text):
    """The breadcrumb and heading lines that open a manual page excerpt."""
    return "\n".join(text.splitlines()[:3])


def block_list_limits(limits, number_store, scope):
    """In a block-list context, the caller ID memory count is the block-list limit.

    The laser manual's 「차단 목록에 번호 등록」 section states the block-list capacity as
    "호출자 ID 메모리에 최대 100개". Outside such a context the two stores stay distinct.
    """
    if number_store != "block" or not BLOCK_SECTION.search(scope):
        return limits
    return {("block" if store == "caller" else store, value) for store, value in limits}


def number_store_limits(text, default_store=None):
    limits = set()
    # Source counts must explicitly be limits; a terse answer can say "100개".
    amounts = NUMBER_LIMIT if default_store is None else NUMBER_COUNT
    for sentence in re.split(r"[.!?。]|\n\s*•", text):
        store = default_store
        start = 0
        for amount in amounts.finditer(sentence):
            labels = list(NUMBER_STORES.finditer(sentence, start, amount.start()))
            if labels:
                store = labels[-1].lastgroup
            tail = sentence[amount.end():]
            if store and not re.match(r"\s*(?:가|는|도)?\s*(?:아니|아닙)", tail):
                limits.add((store, int(amount[1].replace(",", ""))))
            start = amount.end()
    return limits


def selected_citations(question, original_question, answer, cited, context, grounding):
    """Return None for other intents, or pages that prove this numeric item."""
    parent = original_question or question
    media = paper_types(question) or paper_types(parent)
    margin = bool(margin_sides(question) and MARGIN_INTENT.search(parent) and media)
    toner = bool(STARTER.search(question) and (countries(question) or REGION_INTENT.search(question)))
    code_kind = TONER_KIND.search(question)
    toner_code = bool(code_kind and re.search(r"코드|품번", question)
                      and (countries(question) or REGION_INTENT.search(question)))
    status_task = toner_status_task(question, original_question)
    number_store = number_store_task(question)
    if not (margin or toner or toner_code or status_task or number_store):
        return None
    requested = model_ids(question)
    if len(requested) != 1 or model_ids(answer) - requested or grounding["unknown_models"]:
        return []
    if (toner and OTHER_TONER.search(question) and "드럼" in question
            and re.search(r"몇\s*개|개를\s*더", question)):
        return consumables_count_citations(question, answer, cited, context, grounding, requested)
    if margin:
        if len(media) != 1:
            return []
        medium = next(iter(media))

        def supports(text):
            return margin_supported(question, answer, medium, text)
    elif toner_code:
        regions = countries(question)
        codes = {code.upper().replace("-", "") for code in TONER_CODE.findall(answer)}
        if (len(regions) != 1 or len(codes) != 1 or STARTER.search(answer)
                or set(TONER_KIND.findall(answer)) - {code_kind[1]}):
            return []
        model = next(iter(requested))
        claimed_regions = regions | countries(answer)

        def supports(text):
            return all(toner_codes_for_region(text, model, code_kind[1], region) == codes
                       for region in claimed_regions)
    elif status_task:
        def supports(text):
            return toner_status_supported(status_task, answer, text, requested)
    elif number_store:
        limits = block_list_limits(number_store_limits(answer, default_store=number_store), number_store, answer)
        if len(limits) != 1 or next(iter(limits))[0] != number_store or NUMERIC_RANGE.search(answer):
            return []

        def supports(text):
            source = block_list_limits(number_store_limits(text), number_store, section_title(text))
            return limits == {(store, value) for store, value in source if store == number_store}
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
        if status_task and not requested <= set(grounding.get("toner_status_sources", {}).get(key, ())):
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
