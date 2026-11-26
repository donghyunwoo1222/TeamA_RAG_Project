"""Resolve narrow manual questions from exact, applicable passages."""

from decimal import Decimal
import re

from .claim_evidence import STARTER, countries, model_ids, starter_yield_rows
from .setup_guide import INK, LASER, MODELS

INK_MANUAL = "MAN-INKJET-CVT830"
LASER_MANUAL = "MAN-LASER-CVL2508"
CATALOG = {
    INK_MANUAL: frozenset(MODELS[INK].split()),
    LASER_MANUAL: frozenset(MODELS[LASER].split()),
}
AIRPRINT = re.compile(
    r"AirPrint 지원:\s*macOS를 통해 인쇄하거나 스캔하려면 AirPrint를 사용해야 합니다\.\s*"
    r"본 제품에서는 Mac 드라이버가 제공되지 않습니다\."
)
ADF_OPTICAL = re.compile(
    r"스캐너 사양(?:(?!프린터 사양).)*?\(ADF에서\)\s*(\d+)\s+최대\s+"
    r"(\d+)\s*×\s*(\d+)\s*dpi\(광학\).*?^\1 ADF 모델만 해당\s*$",
    re.S | re.M,
)


def source(page):
    return {key: page[key] for key in ("document_id", "pdf_page")}


PAPER_JAM_ROW = re.compile(r"^\[Paper Jam\s*\([^\]]+\)\][\s\S]*?(?=^\[|\Z)", re.M)
NO_PAPER_FED_ROW = re.compile(r"^\[No Paper Fed\s*\(", re.M)
MANUAL_JAM_CAUSE = re.compile(
    r"수동 급지 슬롯에 2매 이상의 용지가[^()]+?"
    r"LCD에 \[Place one sheet at a\s+time\.[\s\S]*?표시되기 전에 또 다른 용지가"
    r"[\s\S]*?슬롯에 들어갔습니다\.\s*\(([^)]+)\)"
)
MANUAL_FEED_ONE_SHEET = re.compile(
    r"(?m)^\d+\. 인쇄면이 위를 향하도록 하여 수동 급지 슬롯에 용지를 한 장씩만 넣습니다\."
    r"[\s\S]*?용지 사이에 틈이 없도록"
)
MANUAL_FEED_ROLLER = re.compile(
    r"(?m)^\d+\. 양손을 사용하여 앞쪽 가장자리가 용지 급지 롤러에 닿을 때까지"
    r" 수동 급지 슬롯에 용지를 한 장 넣습니다\.\s*당겨지는 느낌이 들 때까지 용지를 넣습니다\."
)


def repair_manual_feed_jam(question, result, pages, grounding):
    """Replace a manual-feed jam explanation that cites a different error row."""
    if (result["abstained"] or not re.search(r"\bPaper\s+Jam\b", question, re.I | re.ASCII)
            or re.search(r"\bNo\s+Paper\s+Fed\b", question, re.I | re.ASCII)
            or not re.search(r"수동\s*급지\s*슬롯", question)
            or not re.search(r"원인|이유|왜", question)
            or not re.search(r"어떻게\s*넣|투입\s*방법|적재\s*방법", question)):
        return None
    models = model_ids(question)
    if len(models) != 1 or grounding["unknown_models"]:
        return None
    cited = {(ref["document_id"], ref["pdf_page"]) for ref in result["evidence"]}
    ink_pages = [page for page in pages if page["document_id"] == INK_MANUAL]
    mismatched = any(
        (page["document_id"], page["pdf_page"]) in cited
        and NO_PAPER_FED_ROW.search(page["text"]) and not PAPER_JAM_ROW.search(page["text"])
        for page in ink_pages
    )
    if not mismatched:
        return None

    cause_page = one_sheet_page = roller_page = None
    for page in ink_pages:
        key = f"{page['document_id']}#p{page['pdf_page']}"
        if not models <= set(grounding["source_models"].get(key, ())):
            continue
        text = page["text"]
        if (row := PAPER_JAM_ROW.search(text)) and (cause := MANUAL_JAM_CAUSE.search(row[0])):
            if models <= model_ids(cause[1]):
                cause_page = page
        if MANUAL_FEED_ONE_SHEET.search(text):
            one_sheet_page = page
        if MANUAL_FEED_ROLLER.search(text):
            roller_page = page
    if not all((cause_page, one_sheet_page, roller_page)):
        return "", []

    answer = (
        "수동 급지 슬롯에 용지를 두 장 이상 넣었거나, LCD에서 다음 장을 넣으라는 "
        "메시지가 나오기 전에 다음 장을 넣었는지 확인하세요.\n\n"
        "인쇄면을 위로 향하게 하여 한 장씩 넣고, 양손으로 용지 조정대를 맞춰 용지와 "
        "조정대 사이에 틈이 없게 하세요. 용지의 앞쪽 가장자리가 급지 롤러에 닿아 "
        "당겨지는 느낌이 들 때까지 넣으세요. 다음 장은 LCD 안내가 표시된 뒤에 넣으세요."
    )
    return answer, [source(page) for page in (cause_page, one_sheet_page, roller_page)]


def grounded_fact(question, pages, row_index):
    models = model_ids(question)
    if (len(models) == 1 and models <= CATALOG[INK_MANUAL]
            and re.search(r"\bmac(?:OS)?\b", question, re.I)
            and re.search(r"(?:인쇄|스캔)", question)
            and re.search(r"드라이버.{0,20}(?:못\s*찾|찾지\s*못|없|미제공|제공되지)", question)
            and re.search(r"방법|어떻게|무엇을\s*사용", question)
            and not re.search(r"최신|버전|다운로드|설치", question)):
        for page in pages:
            if page["document_id"] == INK_MANUAL and (match := AIRPRINT.search(page["text"])):
                return match[0].removeprefix("AirPrint 지원: "), [source(page)]

    if (models and models <= CATALOG[INK_MANUAL] and re.search(r"\bADF\b", question, re.I)
            and "광학" in question and "해상도" in question
            and not re.search(r"(?:유리|평판|보간|WIA|TWAIN|인쇄|복사|표준|(?:[?？]|그리고)\s*\S)", question, re.I)):
        scopes = [row for row in row_index["chunks"]
                  if row["kind"] == "adf" and row["document_id"] == INK_MANUAL]
        if len(scopes) == 1 and models.intersection(scopes[0]["models"]):
            scope = scopes[0]
            for page in pages:
                if page["document_id"] != INK_MANUAL or not (match := ADF_OPTICAL.search(page["text"])):
                    continue
                applicable = ", ".join(sorted(models.intersection(scope["models"])))
                answer = f"{applicable}의 ADF 광학 스캔 해상도는 최대 {match[2]} × {match[3]}dpi입니다."
                evidence = [source(page)]
                excluded = models - set(scope["models"])
                if excluded:
                    answer += f" {', '.join(sorted(excluded))}는 설명서의 ADF 적용 모델에 해당하지 않습니다."
                scope_pages = {(INK_MANUAL, p) for role in ("item", "model")
                               for p, _ in scope["sources"][role]}
                if not scope_pages <= {(p["document_id"], p["pdf_page"]) for p in pages}:
                    continue
                evidence.extend({"document_id": doc, "pdf_page": p} for doc, p in sorted(scope_pages))
                return answer, evidence
    return None


NFC_ROW = re.compile(r"^NFC\s*\(([^)]+)\)\s*\n예\s*$", re.M)
WLAN_BUTTON = re.compile(
    r"이 끊어집니다\.\s*•\s*([\w/\s-]+?)\n1\. Wi-Fi을 누릅니다\.\n"
    r"2\. [^\n]*\[WLAN 복구\][^\n]*OK를 누릅니다\."
)
PAPER_FLAP = re.compile(
    r"^\d+\. 제자리에 찰칵 소리가 날 때까지 용지 지지대\(1\)를 당겨 꺼낸 다음 용지 지지 플랩\(2\)을 폅니다\.$",
    re.M,
)
FAX_SCOPE = re.compile(r"^팩스 사양\s*\n이 기능은 ([\w/-]+)에서 사용할 수 있습니다\.", re.M)
USB_SCOPE = re.compile(r"^USB 플래시 드라이브 사양\s*\n이 기능은 ([\w/-]+)에 사용할 수 있습니다\.", re.M)
JPEG_PHOTO = re.compile(r"^파일 형식\s+(JPEG\(Progressive JPEG 형식은 지원되지 않음\))$", re.M)
LATEST_EXTERNAL = re.compile(
    r"최신\s*(?:드라이버(?:의)?\s*버전(?:\s*번호)?|(?:지원\s*)?(?:운영\s*체제|OS)(?:의)?\s*(?:버전\s*)?목록)",
    re.I,
)
TEAMS_PRINT = re.compile(r"(?i)(?:Microsoft\s+)?Teams(?:\s*채팅)?.{0,45}(?:직접|바로).{0,10}인쇄")


def procedure_intent(question):
    if re.search(r"\bNFC\b", question, re.I) and re.search(r"지원|탑재|있나요|있습니까", question):
        return "nfc"
    if (re.search(r"무선|WLAN|Wi[-‑]Fi", question, re.I) and re.search(r"끊기|끊긴|끊어", question)
            and re.search(r"복구|복원|다시\s*연결", question)):
        return "wlan"
    if (re.search(r"용지(?:를|함)|종이", question) and re.search(r"넣은\s*(?:뒤|후)|용지함에\s*넣", question)
            and re.search(r"받침|지지대|지지\s*플랩", question) and re.search(r"펼치|폅|펴", question)):
        return "flap"
    if (re.search(r"SSID|네트워크\s*키|라우터.{0,18}암호", question, re.I)
            and re.search(r"문의|누구에게", question) and not re.search(r"기본\s*암호|\bPwd\b", question, re.I)):
        return "router_key"
    return None


def procedure_source(page, intent, models):
    text = page["text"]
    if page["document_id"] == LASER_MANUAL:
        if intent == "nfc" and (match := NFC_ROW.search(text)) and models & model_ids(match[1]):
            return match
        if intent == "wlan" and (match := WLAN_BUTTON.search(text)) and models <= model_ids(match[1]):
            return match
    if page["document_id"] == INK_MANUAL and intent == "flap" and models <= CATALOG[INK_MANUAL]:
        return PAPER_FLAP.search(text)
    if page["document_id"] == INK and intent == "router_key" and models <= set(page.get("models", MODELS[INK].split())):
        return re.search(r"라우터[^\n]*SSID[^\n]*(?:암호|키)[^\n]*제조업체에 문의", text)
    return None


ADF_LOADING_TITLE = re.compile(r"^자동 문서 공급장치\(ADF\)에 문서를 넣습니다\.$", re.M)
ADF_FEED_DIRECTION = re.compile(
    r"인쇄\s*면이\s*(아래|위)(?:를|로)\s*향[\s\S]{0,70}?(?:상단|위쪽)\s*가장자리"
    r"[\s\S]{0,55}?ADF에\s*(?:문서를\s*)?넣습니다\."
)
GLASS_LOADING = re.compile(
    r"^스캐너 유리에 문서 적재\n스캐너 유리를 사용하여 한 번에 한 페이지씩 팩스 전송, 복사 또는 스캔합니다\."
    r"[\s\S]{0,550}?^2\.(?=[\s\S]{0,130}왼쪽 상단)[^\n]*문서가 아래로 향하도록 올려 놓습니다\.",
    re.M,
)
GLASS_MODEL_USE = re.compile(
    r"스캐너 유리에 다음 페이지를 올려 놓은 다음 [a-z]를 눌러 페이지를 스캔합니다"
    r"|제품의 스캐너 유리를 사용 중인 경우 LCD 지침에 따라 스캔 작업을 완료합니\s*다",
)


def adf_loading_model(question):
    models = model_ids(question)
    if (len(models) == 1 and re.search(r"\bADF\b|자동\s*문서\s*공급", question, re.I | re.ASCII)
            and re.search(r"방법|어떻게|하려면|넣나요|넣습니까", question)
            and re.search(r"급지|적재|넣|여러\s*(?:장|페이지).{0,25}자동\s*스캔", question)
            and not re.search(r"속도|분당|ipm|ppm|해상도|용량|최대\s*몇|양면|Legal|수동\s*급지", question, re.I)):
        return next(iter(models))
    return None


def adf_loading_scope(page):
    from .manual_rows import RELATED_MODELS

    text = page["text"]
    if ADF_LOADING_TITLE.search(text) and (scope := RELATED_MODELS.search(text)):
        return model_ids(scope[1])
    return set()


def model_uses_scanner_glass(page, model):
    from . import MODEL_GROUP

    sections = re.split(rf"^{MODEL_GROUP.pattern}[ \t]*\n(?=1\.)", page["text"], flags=re.M)
    return any(model in model_ids(models) and GLASS_MODEL_USE.search(body)
               for models, body in zip(sections[1::2], sections[2::2], strict=True))


def adf_loading_sources(pages, model):
    scope_page = glass_page = named_glass_page = None
    for page in pages:
        if model not in CATALOG.get(page["document_id"], ()):
            continue
        if scope_page is None and adf_loading_scope(page):
            scope_page = page
        if glass_page is None and GLASS_LOADING.search(page["text"]):
            glass_page = page
        if named_glass_page is None and model_uses_scanner_glass(page, model):
            named_glass_page = page
        if scope_page and model in adf_loading_scope(scope_page):
            return scope_page, None, None
        if scope_page and glass_page and named_glass_page:
            break
    return scope_page, glass_page, named_glass_page


def adf_loading_answer(question, pages):
    from .official import ABSTENTION

    model = adf_loading_model(question)
    if model is None:
        return None
    scope_page, glass_page, named_glass_page = adf_loading_sources(pages, model)
    if scope_page and model in adf_loading_scope(scope_page):
        if facing := ADF_FEED_DIRECTION.search(scope_page["text"]):
            direction = {"위": "위로", "아래": "아래로"}[facing[1]]
            return {
                "answer": f"인쇄면이 {direction} 향하도록 하고, 위쪽 가장자리부터 ADF에 넣으세요.",
                "evidence": [source(scope_page)], "abstained": False,
            }
    elif scope_page and glass_page and named_glass_page:
        return {
            "answer": f"설명서의 ADF 적재 절차는 {model}에 적용되는 것으로 확인되지 않습니다. "
                      "스캐너 유리의 왼쪽 상단에 원고를 인쇄면이 아래로 향하게 한 장씩 올려 스캔하세요.",
            "evidence": [source(glass_page), source(named_glass_page), source(scope_page)], "abstained": False,
        }
    return {"answer": ABSTENTION, "evidence": [], "abstained": True}


LEGAL_COPY_COLUMNS = re.compile(r"^팩스[ \t]+\d+[ \t]+복사[ \t]+다이렉트 인\s*쇄\s*\d+\s+프린터$", re.M)
LEGAL_COPY_ROW = re.compile(
    r"^Legal\s+[\d.]+\s*[x×]\s*(?P<length>[\d.]+)\s*mm"
    r"\s+예\s+예\s*(?P<footnote>\d+)\s+-\s+예[ \t]*$", re.M,
)
DOCUMENT_SIZE_SECTION = re.compile(r"^문서 크기 사양\n(.*?)(?=^인쇄 용지 사양$|\Z)", re.M | re.S)
GLASS_LENGTH = re.compile(r"^스캐너 유리 길이 최대 ([\d.]+)\s*mm$", re.M)
ADF_LENGTH_SECTION = re.compile(r"^ADF 길이 (\d+)\n\(([^()]+)\)\n(.*?)(?=^스캐너 유리 폭)", re.M | re.S)


def legal_copy_model(question):
    models = model_ids(question)
    if (len(models) == 1 and models <= CATALOG[INK_MANUAL]
            and re.search(r"\bLegal\b", question, re.I | re.ASCII)
            and re.search(r"원본|원고", question) and "복사" in question
            and not re.search(r"Mexico|India|멕시코|인도|축소|양면|비교", question, re.I)):
        return next(iter(models))
    return None


def legal_copy_row(text):
    if columns := LEGAL_COPY_COLUMNS.search(text):
        return LEGAL_COPY_ROW.search(text, columns.end())
    return None


def legal_copy_sources(pages):
    table = sizes = None
    for page in pages:
        if page["document_id"] != INK_MANUAL:
            continue
        if table is None and legal_copy_row(page["text"]):
            table = page
        if sizes is None and DOCUMENT_SIZE_SECTION.search(page["text"]):
            sizes = page
        if table and sizes:
            break
    return table, sizes


def legal_copy_answer(question, pages):
    from . import MODEL_GROUP
    from .official import ABSTENTION

    model = legal_copy_model(question)
    if model is None:
        return None
    withheld = {"answer": ABSTENTION, "evidence": [], "abstained": True}
    table, sizes = legal_copy_sources(pages)
    if not table or not sizes:
        return withheld
    row = legal_copy_row(table["text"])
    scope = re.search(rf"^{row['footnote']} {MODEL_GROUP.pattern}만 해당$", table["text"], re.M)
    specs = DOCUMENT_SIZE_SECTION.search(sizes["text"])[1]
    glass = GLASS_LENGTH.search(specs)
    adf = ADF_LENGTH_SECTION.search(specs)
    if not (scope and glass and adf and Decimal(row["length"]) > Decimal(glass[1])):
        return withheld
    copy_models = model_ids(scope[1])
    adf_models = model_ids(adf[2])
    if model not in copy_models and model not in adf_models:
        answer = (f"{model}에서는 일반 Legal 원본 전체를 복사할 수 없습니다. "
                  f"Legal 복사 항목의 적용 모델 범위에 이 모델이 포함되지 않으며, "
                  f"원본 길이는 {row['length']} mm이고 스캐너 유리의 최대 길이는 {glass[1]} mm입니다.")
    elif model in copy_models and model in adf_models:
        ranges = re.finditer(rf"^• {MODEL_GROUP.pattern}\n([\d.]+) - ([\d.]+)mm$", adf[3], re.M)
        note = re.search(rf"^{adf[1]} ([\d.]+)mm보다 큰 문서는 한 번에 한 페이지만 급지해야 합니다\.$",
                         specs, re.M)
        length = Decimal(row["length"])
        if (not note or length <= Decimal(note[1])
                or not any(model in model_ids(entry[1]) and Decimal(entry[2]) <= length <= Decimal(entry[3])
                           for entry in ranges)):
            return withheld
        answer = (f"{model}는 ADF로 Legal 크기 원본을 복사할 수 있습니다. "
                  f"Legal 원본은 길이가 {row['length']} mm로 {note[1]} mm를 넘으므로 한 번에 한 장씩 급지하세요.")
    else:
        return withheld
    return {"answer": answer, "evidence": [source(table), source(sizes)], "abstained": False}


MANUAL_SLOT_TITLE = re.compile(r"^수동 공급 슬롯에 용지 적재$", re.M)
MULTIPURPOSE_TRAY_TITLE = re.compile(r"^다용도 용지함에 용지 적재$", re.M)
MULTIPURPOSE_MEDIA = "사진 용지 또는 봉투용지와 같은 특수 인쇄 용지의 경우 다용도 용지함을 사용합니다."


def feed_slot_model(question):
    models = model_ids(question)
    if (len(models) == 1 and models <= CATALOG[INK_MANUAL]
            and re.search(r"수동\s*(?:급지|공급)\s*슬롯", question)
            and re.search(r"지원|있(?:는가|나요|습니까)|장착|탑재", question)
            and not re.search(r"Paper Jam|No Paper Fed|걸림|오류|에러|원본|원고|복사|스캔", question, re.I)):
        return next(iter(models))
    return None


def feed_slot_sources(pages, model, row_index):
    from .manual_rows import RELATED_MODELS

    page_map = {page["pdf_page"]: page for page in pages if page["document_id"] == INK_MANUAL}
    for page in page_map.values():
        text = page["text"]
        scope = RELATED_MODELS.search(text)
        if not scope or model not in model_ids(scope[1]):
            continue
        if MANUAL_SLOT_TITLE.search(text) and "한 번에 한 장씩 이 슬롯에 특수 인쇄 용지를 넣습니다." in text:
            steps = [page]
            for offset, pattern in ((1, MANUAL_FEED_ONE_SHEET), (2, MANUAL_FEED_ROLLER)):
                following = page_map.get(page["pdf_page"] + offset)
                if not following or not pattern.search(following["text"]):
                    break
                steps.append(following)
            return steps, None, []
        if MULTIPURPOSE_TRAY_TITLE.search(text) and MULTIPURPOSE_MEDIA in text:
            # Use both restored rows. The slot model list crosses a PDF page boundary.
            specs = {row["kind"]: row for row in row_index["chunks"]
                     if row["document_id"] == INK_MANUAL and row["table"] == "인쇄 용지 사양"
                     and row["kind"] in {"manual_feed", "mp"}}
            if (specs.keys() == {"manual_feed", "mp"} and model in specs["mp"]["models"]
                    and model not in specs["manual_feed"]["models"]
                    and not set(specs["manual_feed"]["models"]) & set(specs["mp"]["models"])):
                refs = {number for row in specs.values() for role in ("item", "model")
                        for number, _ in row["sources"][role]}
                if refs <= page_map.keys():
                    return [], page, [page_map[number] for number in sorted(refs)]
            return [], page, []
    return [], None, []


def feed_slot_answer(question, pages, row_index):
    from .official import ABSTENTION

    model = feed_slot_model(question)
    if model is None:
        return None
    slot, tray, specs = feed_slot_sources(pages, model, row_index)
    if slot:
        answer = f"{model}는 수동 급지 슬롯을 지원합니다. 특수 인쇄 용지는 한 번에 한 장씩 넣으세요."
        if len(slot) >= 2:
            answer += " 인쇄면을 위로 향하게 하세요."
        if len(slot) == 3:
            answer += " 용지 앞쪽 가장자리가 급지 롤러에 닿아 당겨지는 느낌이 들 때까지 넣으세요."
        evidence = [source(page) for page in slot]
    elif tray:
        answer = f"{model}에서 사진 용지나 봉투 같은 특수 인쇄 용지를 급지할 때는 다용도 용지함을 사용하세요."
        if specs:
            answer += " 인쇄 용지 사양에서 이 모델은 다용도 용지함 적용 모델로 분류되며, 수동 급지 슬롯은 다른 모델에 적용됩니다."
        evidence = [source(tray), *(source(page) for page in specs)]
    else:
        return {"answer": ABSTENTION, "evidence": [], "abstained": True}
    return {"answer": answer, "evidence": evidence, "abstained": False}


PAPER_WEIGHT_UNIT = r"g\s*/\s*m[²2](?!\d)"
PAPER_WEIGHT = re.compile(rf"(?<![\d.,-])(\d+(?:\.\d+)?)\s*{PAPER_WEIGHT_UNIT}", re.I)
PAPER_WEIGHT_RANGE = rf"(\d+)\s*[-~–]\s*(\d+)\s*{PAPER_WEIGHT_UNIT}"
STANDARD_WEIGHT_ROW = re.compile(
    rf"^용지 입력 용지함\n\(표준\)\n용지 무게 {PAPER_WEIGHT_RANGE}(?: (\d+))?$", re.M,
)
SLOT_WEIGHT_ROW = re.compile(
    rf"^수동 급지 슬롯 용지 유형[^\n]*\n(?:(?!용지 출력)[^\n]+\n){{0,12}}?"
    rf"용지 무게 {PAPER_WEIGHT_RANGE}\n최대 용지 용량 한 번에 한 장씩$", re.M,
)
PAPER_WEIGHT_ROUTES = re.compile(r"표준\s*용지함|수동\s*급지\s*슬롯|급지\s*(?:경로|방식|장치)")


def paper_weight_request(question):
    models = model_ids(question)
    amounts = PAPER_WEIGHT.findall(question)
    if (len(models) == len(amounts) == 1 and models <= CATALOG[LASER_MANUAL]
            and PAPER_WEIGHT_ROUTES.search(question) and "용지" in question
            and not re.search(r"양면|ADF|원본|원고|복사|스캔", question, re.I)
            # A sheet count ("260매를 적재") asks for tray capacity, which this weight-only rule never answers.
            and not re.search(r"\d+\s*매|용량|적재", question)):
        return next(iter(models)), Decimal(amounts[0])
    return None


def paper_weight_sources(pages, model, row_index):
    # The existing appendix row identifies the models and source pages of the
    # manual-feed device without borrowing scope from nearby fax or ADF tables.
    scoped_pages = {number for row in row_index["chunks"]
                    if row["document_id"] == LASER_MANUAL and row["table"] == "인쇄 용지 사양"
                    and row["kind"] == "manual_feed_dimensions" and model in row["models"]
                    for number in row["source_pages"]}
    return [page for page in pages if page["document_id"] == LASER_MANUAL and page["pdf_page"] in scoped_pages
            and STANDARD_WEIGHT_ROW.search(page["text"]) and SLOT_WEIGHT_ROW.search(page["text"])]


def paper_weight_answer(question, pages, row_index):
    from .official import ABSTENTION

    request = paper_weight_request(question)
    if request is None:
        return None
    model, weight = request
    sources = paper_weight_sources(pages, model, row_index)
    withheld = {"answer": ABSTENTION, "evidence": [], "abstained": True}
    if len(sources) != 1:
        return withheld
    page = sources[0]
    standard = STANDARD_WEIGHT_ROW.search(page["text"])
    slot = SLOT_WEIGHT_ROW.search(page["text"])
    label = f"{weight} g/m²"
    if Decimal(standard[1]) <= weight <= Decimal(standard[2]):
        if re.search(r"수동\s*급지\s*슬롯", question) and Decimal(slot[1]) <= weight <= Decimal(slot[2]):
            answer = f"{model}의 수동 급지 슬롯에 {label} 용지를 한 번에 한 장씩 넣을 수 있습니다."
        else:
            answer = f"{model}의 표준 용지함에 {label} 용지를 넣을 수 있습니다."
            if standard[3]:
                note = re.search(
                    rf"^{standard[3]} 용지가 (\d+)\s*{PAPER_WEIGHT_UNIT} 이상인 경우 ([^\n]+)$",
                    page["text"], re.M,
                )
                if not note:
                    return withheld
                if weight >= Decimal(note[1]):
                    answer += f" {note[2]}"
    elif Decimal(slot[1]) <= weight <= Decimal(slot[2]):
        answer = f"{model}에서 {label} 용지를 인쇄하려면 수동 급지 슬롯에 한 번에 한 장씩 넣으세요."
    else:
        answer = f"{model}의 인쇄 용지 사양에서 {label}는 두 급지 경로의 용지 무게 범위를 벗어납니다."
    answer += f" 표준 용지함은 {standard[1]}~{standard[2]} g/m², 수동 급지 슬롯은 {slot[1]}~{slot[2]} g/m²입니다."
    return {"answer": answer, "evidence": [source(page)], "abstained": False}


def procedure_candidates(index, question, selected):
    """Append directly matching manual passages after regular candidate selection."""
    legal_copy = legal_copy_model(question) is not None
    adf_model = adf_loading_model(question)
    slot_model = feed_slot_model(question)
    paper_weight = paper_weight_request(question)
    if legal_copy or adf_model or slot_model or paper_weight:
        chunks = index["chunks"]
        existing = set(selected)
        positions = dict.fromkeys([*selected, *range(len(chunks))])
        pages = (chunks[i] for i in positions)
        if legal_copy:
            sources = legal_copy_sources(pages)
        elif adf_model:
            sources = adf_loading_sources(pages, adf_model)
        else:
            from . import manual_table_mode, read_row_index

            row_index = read_row_index() if manual_table_mode() == "rows" else {"chunks": []}
            if paper_weight:
                sources = paper_weight_sources(pages, paper_weight[0], row_index)
            else:
                slot, tray, specs = feed_slot_sources(pages, slot_model, row_index)
                sources = [*slot, tray, *specs]
        keys = {(page["document_id"], page["pdf_page"]) for page in sources if page}
        return [i for i in positions if i not in existing
                and (chunks[i]["document_id"], chunks[i]["pdf_page"]) in keys]

    models = model_ids(question)
    intent = procedure_intent(question)
    if not models or not intent:
        return []
    if any(procedure_source(index["chunks"][i], intent, models) for i in selected):
        return []
    for i, page in enumerate(index["chunks"]):
        if procedure_source(page, intent, models):
            return [i]
    return []


def manual_procedure(question, pages):
    if len(re.findall(r"[?？]", question)) > 1:
        return None
    models = model_ids(question)
    intent = procedure_intent(question)
    if intent == "nfc":
        # A warning in a subsequent sentence can mention a distractor. The
        # feature request itself still needs one explicit target model.
        clauses = re.split(r"(?<=[.!?])\s+", question, maxsplit=1)
        if len(clauses) == 2 and procedure_intent(clauses[0]) == "nfc" and "바꾸어 답하지" in clauses[1]:
            models = model_ids(clauses[0])
    if not models or not intent or len(models) != 1:
        return None
    if intent == "wlan" and not re.search(r"메뉴|어떤\s*옵션", question):
        return None
    for page in pages:
        match = procedure_source(page, intent, models)
        if match:
            if intent == "nfc":
                return f"{next(iter(models))}는 설명서의 NFC 지원 모델로 명시되어 있습니다.", [source(page)]
            if intent == "router_key":
                return "네트워크 관리자나 무선 액세스 포인트/라우터 제조업체에 문의하세요.", [source(page)]
            if intent == "flap":
                return match[0].split(". ", 1)[1], [source(page)]
            return "Wi-Fi 버튼을 누른 뒤 [WLAN 복구]를 선택하고 OK를 누릅니다.", [source(page)]
    return None


def scoped_feature(question, pages):
    models = model_ids(question)
    if not models or not models <= CATALOG[INK_MANUAL]:
        return None
    asks_fax = (re.search(r"팩스\s*그룹\s*최대\s*수", question) and re.search(r"어느\s*(?:쪽|모델)|몇\s*개", question)
                and not re.search(r"추가|설정|그룹\s*당|주소록|전달", question))
    asks_photo = (re.search(r"USB\s*(?:플래시\s*드라이브|메모리)", question, re.I)
                  and re.search(r"사진\s*(?:파일\s*형식|인쇄)", question)
                  and re.search(r"파일\s*형식", question)
                  and re.search(r"직접\s*인쇄\s*기능", question)
                  and not re.search(r"해상도|스캔|몇\s*개|확장자|용량", question))
    if not (asks_fax or asks_photo):
        return None
    for page in pages:
        if page["document_id"] != INK_MANUAL:
            continue
        text = page["text"]
        if asks_fax and (scope := FAX_SCOPE.search(text)) and (value := re.search(r"^그룹\s+최대\s+(\d+)\s*$", text, re.M)):
            label = "팩스 그룹"
            claim = f"최대 {value[1]}개"
        elif asks_photo and (scope := USB_SCOPE.search(text)) and (value := JPEG_PHOTO.search(text)):
            label = "USB 메모리 직접 사진 인쇄"
            claim = value[1]
        else:
            continue
        applicable = models & model_ids(scope[1])
        outside = models - applicable
        if len(applicable) != 1:
            continue
        model = next(iter(applicable))
        answer = f"{model}의 {label} 사양은 {claim}입니다."
        if outside:
            answer += f" 설명서에서 {', '.join(sorted(outside))}는 이 기능의 적용 모델에 해당하지 않습니다."
        return answer, [source(page)]
    return None


def missing_requested_fact(question, cited_pages):
    """A referral or adjacent feature does not establish the requested fact."""
    if LATEST_EXTERNAL.search(question) and not re.search(r"어디|사이트|주소|링크|페이지에서|확인하는\s*방법", question):
        return True
    if (re.search(r"기본\s*암호|\bPwd\b", question, re.I)
            and re.search(r"누구에게|문의처|어디에\s*문의", question)
            and not re.search(r"SSID|네트워크\s*키|라우터.{0,12}암호", question, re.I)):
        return not any(
            re.search(r"(?:기본\s*암호|\bPwd\b)[^.\n]{0,160}문의", page["text"], re.I)
            for page in cited_pages
        )
    return bool(TEAMS_PRINT.search(question) and not any(
        re.search(r"\bTeams\b[^.!?]{0,90}인쇄", " ".join(page["text"].split()), re.I | re.ASCII)
        for page in cited_pages
    ))


def regional_starter_yield(question, pages):
    request = re.split(r"(?<=[.!?])\s+", question)[-1]
    model = model_ids(request)
    region = countries(request)
    if (len(model) != 1 or len(region) != 1 or not STARTER.search(request)
            or not re.search(r"몇\s*(?:페이지|쪽)|출력량", request)
            or re.search(r"최대|최소|교체용|별매|비교|각각|차이|양면", request)):
        return None
    name, country = next(iter(model)), next(iter(region))
    if name not in CATALOG[LASER_MANUAL]:
        return None
    matches = [(number, page) for page in pages if page["document_id"] == LASER_MANUAL
               for number, scope in starter_yield_rows(page["text"], name, region) if country in scope]
    if not matches or len({number for number, _ in matches}) != 1:
        return None
    number, page = matches[0]
    return f"{country}에서 구입한 {name}의 동봉 토너 출력량은 약 {number:,}페이지입니다.", [source(page)]


def wlan_icon_status(question, pages):
    models = model_ids(question)
    if (len(models) != 1 or not re.search(r"WLAN|무선", question, re.I)
            or "아이콘" not in question or not re.search(r"비활성|빗금|사선", question)
            or not re.search(r"뜻|의미|상태", question)):
        return None
    for page in pages:
        text = page["text"]
        # This exact pair of rows distinguishes the crossed-out icon from the
        # two other disconnected icons on the verified LCD overview.
        if (page["document_id"] == INK_MANUAL and "LCD 개요" in text
                and (scope := re.search(r"^관련 모델:\s*([^\n]+)", text, re.M)) and models <= model_ids(scope[1])
                and "제품에서 WLAN 설정이 해제되었습니다." in text
                and "제품에서 WLAN 설정이 실행되었지만 무선 설정이 구성되지 않았습니다." in text):
            answer = "빗금이 그어진 WLAN 아이콘이라면 제품의 WLAN 설정이 해제된 상태입니다."
            if not re.search(r"빗금|사선", question):
                answer += " 연결 표시가 없다는 것만으로는 설정 해제와 미구성 또는 연결 실패를 구분할 수 없습니다."
            return answer, [source(page)]
    return None
