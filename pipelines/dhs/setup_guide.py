"""Page-local sections verified against the Korean Brother setup guides."""

import re


INK = "QSG-INKJET-CVT830"
LASER = "QSG-LASER-CVL2480"
INK_A = "DCP-T530DW DCP-T535DW DCP-T536DW DCP-T730DW DCP-T735DW"
INK_B = "DCP-T830DW DCP-T835DW"
INK_MFC = "MFC-T930DW MFC-T935DW"
INK_DCP = f"{INK_A} {INK_B}"
LASER_MODELS = (
    "HL-L2464DW DCP-L2605DW DCP-L2600D DCP-L2625DW DCP-L2640DW DCP-L2680DW HL-L2480DW "
    "MFC-L2800DW MFC-L2805DW MFC-L2806DW MFC-L2820DW MFC-L2861DW MFC-L2885DW "
    "MFC-L2886DW MFC-L2880DW MFC-L2880DWXL MFC-L2920DW"
)
LASER_MFC = " ".join(model for model in LASER_MODELS.split() if model.startswith("MFC-"))

# One entry per source page and branch. Entries with the same step are
# retrieved together when applicable, preserving their independent page citations.
SECTIONS = {
    INK: [
        ("1", 1, "", "제품 포장 풀기 및 구성품 점검. 제품 안전 가이드를 먼저 읽고 보호 테이프와 필름을 제거합니다. 그림은 MFC-T930DW 예시이며 단계는 각 모델에서 동일합니다. 구성품은 국가에 따라 다르며 운반을 위해 포장재를 보관합니다. 국가에 따라 팩스용 전화선이 미포함입니다. 2m 이하 USB 2.0 유형 A/B 케이블을 권장합니다. 동봉 가이드에서 수동 설정을 선택했다면 6단계로 이동합니다."),
        ("1", 1, f"{INK_B} {INK_MFC}", "유선 LAN 케이블: 10BASE-T 또는 100BASE-TX용 직선형 범주 5 이상의 이중 나선 케이블을 사용합니다(미포함)."),
        ("2-A", 1, INK_A, "용지함에 일반 A4 용지 넣기 2-A. 모델명은 제품 전면에서 확인합니다. 그림 순서: 용지함을 빼고 용지 조정대를 맞춘 다음 A4를 넣고 용지함을 다시 끼웁니다. 전면 용지 받침대를 당겨 펼칩니다."),
        ("2-B", 2, f"{INK_B} {INK_MFC}", "용지함에 일반 A4 용지 넣기 2-B. 그림 순서: 용지함을 빼고 용지함 커버를 연 뒤 용지 조정대를 맞춥니다. A4를 넣고 커버를 닫아 용지함을 다시 끼웁니다. 전면 용지 받침대를 당겨 펼칩니다."),
        ("3", 2, INK_MFC, "전화선 코드 연결. 팩스로 사용하는 경우에만 제품의 LINE 표시 소켓에 전화선을 꽂습니다. 팩스 기능은 온라인 사용자 설명서를 참조합니다."),
        ("4", 2, "", "전원 코드 연결. 제품이 자동으로 켜집니다. 일부 모델에 국가 또는 언어 선택 메시지가 표시되면 LCD 지침을 따릅니다."),
        ("5", 3, "", "설정 방법 선택. 간편 설정은 setup.brother.com에서 앱 또는 소프트웨어를 다운로드합니다(macOS에서 간편 설정 불가). 수동 설정은 6단계로 이동합니다. 여러 장치를 사용하려면 각 장치에 소프트웨어를 다운로드합니다."),
        ("6", 3, INK_DCP, "제품 제어판에서 설정. [Set up? (설정할까요?)] 화면에서 ▼를 누릅니다. ▲ 또는 ▼로 [Set up using LCD (LCD를 사용해 설정)]을 선택하고 OK를 누릅니다. LCD에 메시지가 나타나면 ▲를 누릅니다."),
        ("6", 3, INK_MFC, "제품 제어판에서 설정. QR 코드 화면에서 ◀를 누릅니다. [제품에서 설정] 화면이 나타나면 ▶를 누릅니다."),
        ("7", 3, "", "기본 제공 잉크로 잉크 탱크 채우기. 잉크 탱크 커버를 엽니다. 그림의 탱크 캡(1)을 빼 커버(2) 뒷면 안쪽에 놓습니다. 그림의 모델이 달라도 단계는 동일합니다."),
        ("7", 4, "", "기본 제공 잉크로 잉크 탱크 채우기(계속). 잉크병 캡을 분리합니다. 그림 (1)처럼 탱크 핀을 병의 구멍에 맞추고 (2)의 각도로, 병 캡이 탱크 표면과 수평이 될 때까지 밀어 넣습니다. 처음 삽입 시 딸깍 소리가 나며 올바르게 삽입하면 잉크가 자동으로 채워집니다. 채워지지 않거나 너무 느리면 병을 조심스럽게 분리해 다시 삽입합니다. 채우면 잉크가 쏟아지지 않도록 노즐을 천천히 당겨 병을 제거합니다. 커버 안쪽에 둔 캡으로 탱크를 밀봉하고 모두 채운 뒤 커버를 닫습니다. 잉크 준비 메시지가 나오면 LCD에 따라 초기 잉크 시스템 청소를 합니다. 몇 분이 걸릴 수 있으며 그동안 다음 단계를 수행할 수 있습니다."),
        ("8", 4, INK_DCP, "날짜 및 시간 설정. OK를 누르고 ▲ 또는 ▼로 숫자를 선택한 뒤 OK로 설정합니다."),
        ("8", 5, INK_MFC, "날짜 및 시간 설정. LCD 지침에 따라 날짜 및 시간을 설정합니다."),
        ("9", 5, INK_MFC, "펌웨어 업데이트 알림 설정. 펌웨어 업데이트 정보 화면이 나타나면 펌웨어 설정을 구성합니다."),
        ("10", 5, "", "인쇄 품질 확인. 초기 잉크 시스템 청소가 끝나면 인쇄 품질 확인 시트를 인쇄합니다. LCD에서 각 색상별 이미지와 가장 일치하는 패턴(1 없음, 2 조금, 3 약 절반, 4 많음)을 선택합니다. 필요하면 청소를 다시 시작합니다."),
        ("10", 5, INK_DCP, "인쇄 품질 확인 시트를 인쇄하려면 시작을 누릅니다."),
        ("10", 5, INK_MFC, "인쇄 품질 확인 시트를 인쇄하려면 ▶를 누릅니다."),
        ("11", 5, "", "인쇄 정렬 조정(권장). 제품을 사용하기 전에 조정 시트를 인쇄합니다. 그림에서 시트 왼쪽 상단 모서리에 검은색 동그라미가 있습니다."),
        ("11", 5, INK_DCP, "정렬 확인 메시지가 나오면 ▲를 누르고 LCD 지침을 따릅니다."),
        ("11", 5, INK_MFC, "용지 조정 메시지가 나오면 ▶를 누르고 LCD 지침을 따릅니다."),
        ("11", 6, "", "인쇄 정렬 조정(계속). 검은색 동그라미를 스캐너 유리 왼쪽 상단 모서리에 맞추고 조정 시트가 아래를 향하도록 올려놓습니다. LCD 따라 정렬을 완료하고 스캐너 유리에서 시트를 제거합니다."),
        ("12", 6, "", "제품에 컴퓨터 또는 모바일 장치 연결(필요 시). setup.brother.com에서 앱이나 소프트웨어를 다운로드합니다. 설정 후 인쇄나 스캔이 가능합니다. 관리용 기본 암호는 제품 뒷면 Pwd 표시 위치에 있으며 즉시 변경을 권장합니다."),
        ("12", 6, INK_A, "USB로 연결할 때 그림과 같이 제품 측면의 USB 포트를 찾습니다."),
        ("12", 6, f"{INK_B} {INK_MFC}", "유선 네트워크나 USB는 그림과 같이 제품 안쪽에서 케이블에 맞는 포트를 찾습니다."),
        ("13", 6, "", "수동 무선 설정. 자동 무선 연결이 되지 않으면 라우터/액세스 포인트의 SSID와 네트워크 키(암호)를 확인합니다. 찾을 수 없으면 네트워크 관리자 또는 라우터 제조업체에 문의합니다."),
        ("13", 6, INK_DCP, "수동 무선 설정: 제품의 Wi-Fi 버튼을 누릅니다."),
        ("13", 7, INK_DCP, "수동 무선 설정(계속). OK로 [Find Network (네트워크 찾기)]를 선택합니다. [WLAN Enable? (WLAN 활성화?)] 메시지가 나오면 ▲를 눌러 [On (설정)]을 선택합니다. SSID를 선택하고 네트워크 키를 입력합니다. ▲/▼를 길게 또는 반복해서 눌러 문자를 선택합니다."),
        ("13", 7, INK_MFC, "수동 무선 설정. 패널의 Wi-Fi 버튼을 누르고 OK로 [Wi-Fi 네트워크 찾기]를 선택합니다. [WLAN을 활성화하시겠습니까?]가 나오면 ▶를 눌러 예를 선택합니다. SSID를 선택하고 키를 입력합니다."),
        ("13", 7, "", "수동 무선 설정에 성공하면 LCD에 [Connected (연결됨)]이 표시됩니다. 12단계로 돌아가 앱이나 소프트웨어를 다운로드합니다. 연결되지 않으면 support.brother.com의 FAQ 및 문제 해결을 확인합니다."),
    ],
    LASER: [
        ("포장", 1, "", "제품 포장 풀기 및 구성품 점검. 안전 가이드를 먼저 확인하고 제품과 소모품의 보호 테이프와 필름을 제거합니다. 구성품, 지원 모델과 연결 인터페이스는 국가 및 모델에 따라 다릅니다. 토너 카트리지 및 드럼 유니트 어셈블리, AC 전원 코드, 빠른 설정 및 제품 안전 가이드가 그림에 표시됩니다. 포장재를 보관합니다. 그림은 MFC-L2885DW입니다. 2m 이하 USB 2.0 유형 A/B 권장, 유선 지원 모델은 직선형 카테고리 5 이상의 이중 나선 케이블을 사용합니다."),
        ("1", 1, "", "포장재 제거 및 토너 카트리지와 드럼 유니트 어셈블리 설치. 그림 순서: 앞 커버를 열고 어셈블리 포장을 벗깁니다. 주황색 부품을 화살표 방향으로 분리한 뒤 어셈블리를 제품 안으로 밀어 넣고 단단히 누릅니다. 앞 커버를 닫습니다."),
        ("2", 1, "", "용지함에 용지 넣기. 그림 순서: 앞쪽 용지함을 빼고 용지 조정대를 맞춘 뒤 용지를 넣습니다. 용지 높이는 최대 적재 표시선을 넘지 않게 하고 용지함을 다시 밀어 넣습니다."),
        ("3", 1, "", "전원 코드 연결 및 켜기. 그림에서 기기 뒷면에 전원 코드를 연결하고 앞면 제어판의 전원 버튼을 누릅니다."),
        ("4", 1, "", "초기 설정 국가/언어 선택. 모델에 따라 전원을 켠 후 국가나 언어 선택을 요구할 수 있습니다. 화면 지침을 따릅니다."),
        ("5", 2, "", "언어 선택(필요 시). 물리 버튼 LCD 모델은 메뉴 → [초기 설정] → [사용 언어] 순으로 ▲/▼와 OK를 사용하고, 언어를 선택해 OK 후 중지/나가기를 누릅니다. 터치스크린 모델은 [설정] → [모든 설정] → [초기 설정] → [사용 언어]에서 언어를 선택한 뒤 홈을 누릅니다."),
        ("6", 2, LASER_MFC, "전화선 연결(MFC 모델, 팩스 사용 시). 그림에서 전화선을 LINE 포트에 연결합니다. 팩스를 사용하지 않으면 7단계로 이동합니다."),
        ("7", 2, "", "컴퓨터 또는 모바일 장치 연결. setup.brother.com에서 소프트웨어를 설치하고 화면 지침을 따릅니다. 설정 완료 후 인쇄 및 스캔을 사용할 수 있습니다. 관리용 기본 암호는 제품 뒷면 Pwd 표시 위치에 있으며 즉시 변경을 권장합니다. 연결 문제는 무선의 경우 라우터/액세스 포인트를 재시작하고 유선 또는 USB는 케이블을 뺍니다. 제품과 컴퓨터를 재시작 후 7단계를 다시 시도합니다. 여전히 무선 연결이 안 되면 8단계로, 유선/USB 연결이 안 되면 Brother 지원 사이트 FAQ 및 문제 해결로 이동합니다."),
        ("8", 2, "", "수동 무선 설정(무선 모델). SSID와 네트워크 키를 라우터 또는 액세스 포인트에서 확인합니다. 물리 버튼 LCD 모델은 메뉴 → [네트워크] → [WLAN(Wi-Fi)] → [네트워크 찾기], 터치스크린 모델은 화면의 Wi-Fi 아이콘 → [Wi-Fi 네트워크 찾기]를 선택합니다. SSID를 선택하고 키를 입력합니다. LCD DCP 모델은 ▲/▼를 길게 또는 반복해 문자를 선택합니다. 연결되면 LCD에 [연결됨]이 표시되고 7단계로 이동합니다. 실패하면 제품과 무선 액세스 포인트/라우터를 재시작해 8단계를 다시 시도합니다."),
    ],
}

MODELS = {INK: f"{INK_DCP} {INK_MFC}", LASER: LASER_MODELS}
PAGE_COUNTS = {INK: 7, LASER: 2}


INK_PHONE_SCOPE = (
    "이 단계는 MFC-T930DW / MFC-T935DW 모델과 이 제품을 팩스 기기로 사용하는 경우에만 수행하십시오."
)


def ink_phone_model(question):
    models = set(re.findall(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", question.upper(), re.ASCII))
    if (len(models) == 1 and models <= set(MODELS[INK].split())
            and re.search(r"전화선.*(?:연결|단계)|(?:연결|단계).*전화선", question)
            and re.search(r"해야|필요|대상|건너뛰|해야만|해야됩", question)
            and not re.search(r"그리고|또한|드라이버|전원|어떻게|[?？]\s*\S", question)
            # Which jack or how many rings is a different question from whether the step applies.
            and not re.search(r"단자|포트|꽂|어디에|벨|울리", question)):
        return next(iter(models))
    return None


def asks_phone_step(question):
    """Context only (not the rule answer): any inkjet model plus the phone-line setup step,
    including two-model and compound questions that ink_phone_model leaves out."""
    models = set(re.findall(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", question.upper(), re.ASCII))
    return bool(models and models <= set(MODELS[INK].split())
                and re.search(r"전화선.{0,20}(?:연결|단계|포트)|(?:설치|단계).{0,20}전화선", question)
                and "어떻게" not in question)  # a how-to question wants the procedure, not the scope line


def include_phone_scope(context, question):
    if not asks_phone_step(question):
        return context
    excerpt = f"빠른 설정 가이드 3단계 · 전화선 코드 연결\n{INK_PHONE_SCOPE}"
    for i, page in enumerate(context):
        if (page["document_id"], page["pdf_page"]) == (INK, 2):
            return [*context[:i], {**page, "text": excerpt + "\n\n" + page["text"]}, *context[i+1:]]
    return [*context, {"document_id": INK, "pdf_page": 2, "text": excerpt}]


def phone_scope_answer(question, pages):
    model = ink_phone_model(question)
    if not model or not any(p["document_id"] == INK and p["pdf_page"] == 2
                            and INK_PHONE_SCOPE in p["text"] for p in pages):
        return None
    if model in INK_MFC.split():
        answer = f"{model}의 전화선 연결은 팩스 기기로 사용할 때만 수행합니다."
        if re.search(r"팩스[^?.]{0,15}(?:사용하지|쓰지|사용할 계획이 없)", question):
            answer += " 팩스 기능을 사용하지 않는 경우에는 이 단계를 건너뜁니다."
    else:
        answer = f"{model}은 전화선 코드 연결 단계를 수행할 필요가 없습니다. " \
                 "이 단계는 MFC-T930DW 또는 MFC-T935DW를 팩스 기기로 사용할 때만 수행합니다."
    return {"answer": answer, "abstained": False, "evidence": [{"document_id": INK, "pdf_page": 2}]}


TANK_CAP = re.compile(r"탱크(?:의)?\s*(?:캡|커버[^?.]{0,35}캡)")
BOTTLE_CAP = re.compile(r"(?:잉크\s*병|병)(?:의\s*|\s*)(?:캡|뚜껑)")
BEFORE_FILL = re.compile(
    r"(?:잉크\s*병(?:을)?\s*(?:처음\s*)?(?:끼우기|꽂기|삽입하기|넣기)"
    r"|잉크(?:를)?\s*(?:채우기|넣기|주입(?:하기)?|충전(?:하기)?))\s*전"
)
AFTER_FILL = re.compile(
    r"(?:잉크(?:를)?\s*(?:채운|충전(?:한)?|주입(?:한)?)"
    r"|(?:잉크\s*)?병(?:을)?\s*(?:제거(?:한)?|뺀|빼낸|분리(?:한)?))\s*(?:후|뒤|다음)"
)
TANK_CAP_STEPS = {
    "before": (
        re.compile(r"캡(?:\(1\))?을\s*(?:빼(?:서)?|제거하고)\s*"
                   r"커버(?:\(2\))?\s*뒷면\s*안쪽에\s*놓습니다"),
        "잉크 탱크 캡을 빼서 잉크 탱크 커버 뒷면 안쪽에 놓으세요.",
    ),
    "after": (
        re.compile(r"병을\s*제거합니다\.\s*커버 안쪽에 둔 캡으로 탱크를 밀봉"),
        "잉크를 채우고 병을 제거한 뒤, 커버 안쪽에 둔 탱크 캡을 다시 씌워 밀봉하세요.",
    ),
}


def ink_tank_cap_answer(question, pages):
    models = set(MODEL_NAME.findall(question.upper()))
    if (len(models) != 1 or not models <= set(MODELS[INK].split())
            or "잉크" not in question or not TANK_CAP.search(question) or BOTTLE_CAP.search(question)
            or not re.search(r"어떻게|어디|무엇|뭘", question)):
        return None
    before, after = bool(BEFORE_FILL.search(question)), bool(AFTER_FILL.search(question))
    if not (before or after):
        return None
    if before != after:
        step, answer = TANK_CAP_STEPS["before" if before else "after"]
        for page in pages:
            if page["document_id"] == INK and step.search(page["text"]):
                return {"answer": answer, "evidence": [{"document_id": INK, "pdf_page": page["pdf_page"]}],
                        "abstained": False}
    from .official import ABSTENTION

    return {"answer": ABSTENTION, "evidence": [], "abstained": True}


NEXT_STEP_DETAIL = re.compile(
    r"(?:다음|그다음|그 단계|넘어간 단계|이동한 단계)[^?？]{0,35}"
    r"(?:무엇|뭘|뭐|어떤|해야|작업|내용|어떻게|하나요)"
)
STEP_DESTINATION = re.compile(r"\b(\d+)\s*단계(?:로|으로)\s*(?:이동|넘어)")


def referenced_step(question, seed, steps):
    """Return a direct transition's destination when the question asks what to do there."""
    if "step" not in seed or not NEXT_STEP_DETAIL.search(question):
        return ()
    mentioned = set(re.findall(r"\b(\d+)\s*단계", question))
    if mentioned and seed["step"] not in mentioned:
        return ()
    destinations = set(STEP_DESTINATION.findall(seed["text"])) - {seed["step"]}
    if len(destinations) != 1:
        return ()
    return steps.get((seed["document_id"], destinations.pop()), ())


MODEL_NAME = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.I | re.ASCII)
STEP_APPLICABILITY = re.compile(r"적용|대상|따라|해야|필요|수행")
STEP_OVERSCOPE = re.compile(
    r"미지원|지원(?:되|하)지\s*않|(?:기능|제품|기기|프린터)(?:\s*자체)?(?:는|도|를|을|이|가)?"
    r"[^.,;]{0,24}(?:불가|사용할 수 없)"
)
COMPACT_LIMIT = re.compile(r"\((?P<source>(?P<environment>[A-Za-z][A-Za-z0-9 .-]*)에서 "
                           r"(?P<action>[가-힣 ]+) 불가)\)")
PRODUCT_OVERSCOPE = re.compile(
    r"(?:제품|프린터|기기|본체)(?:\s*자체|도|는|을|를|이|가|까지)+\s*"
    r"(?:설정하거나\s*)?(?:사용|설치|연결|작동|지원)(?:하|되|할|될)?[^.,;]{0,8}(?:없|않|불가)"
    r"|수동\s*설정(?:도|은|을|이|까지|는)?\s*(?:사용|진행|선택)?(?:할\s*수\s*)?(?:없|불가|안\s*되)"
    r"|(?:macOS\s*자체|사용\s*자체)[^.,;]{0,18}(?:불가|없|미지원)"
    r"|(?:제품|프린터|기기|본체)\s*(?:자체\s*)?사용(?:은|이|도)?\s*(?:불가|미지원)"
    r"|(?:제품|프린터|기기|본체|수동\s*설정)[^.,;]{0,14}(?:미지원|지원(?:되|하)지\s*않)",
    re.I,
)


def qsg_limited_answer(question, answer, proof, cited_pages):
    """Return a source-scoped answer, an empty string to reject, or None to defer."""
    requested = {model.upper() for model in MODEL_NAME.findall(question)}
    if not requested:
        return None
    query = " ".join(question.split())
    quote = proof["quote"] if proof else ""
    normalized_answer = re.sub(r"[*_]", "", answer)

    for page in cited_pages:
        document = page["document_id"]
        if document not in SECTIONS or not requested <= set(MODELS[document].split()):
            continue
        for section, chunk in zip(SECTIONS[document], guide_chunks(document), strict=True):
            step, page_number, scope, body = section
            if page_number != page["pdf_page"] or chunk["text"] not in page["text"]:
                continue
            same_step = [candidate[2] for candidate in SECTIONS[document] if candidate[0] == step]
            # The list is closed only for a whole step, not a model-specific branch of a shared step.
            if scope and step.isdecimal() and all(other == scope for other in same_step):
                title = re.split(r"[.(]", body, maxsplit=1)[0].strip()
                if (title in query and STEP_APPLICABILITY.search(query) and not NEXT_STEP_DETAIL.search(query)
                    and not re.search(
                    r"어떻게|순서|버튼|기능.{0,10}지원", query,
                    )):
                    if STEP_OVERSCOPE.search(normalized_answer):
                        return ""
                    applies = requested & set(scope.split())
                    outside = requested - applies
                    parts = [f"빠른 설정 가이드의 {step}단계({title}) 적용 모델은 {', '.join(scope.split())}입니다."]
                    if applies:
                        parts.append(f"{', '.join(sorted(applies))}에는 이 단계가 적용됩니다.")
                    if outside:
                        parts.append(f"{', '.join(sorted(outside))}에는 이 단계가 적용되지 않습니다.")
                    if "팩스" in query and "팩스를 사용하지 않으면" in body:
                        condition = re.search(r"팩스를 사용하지 않으면 (\d+)단계로 이동합니다\.", body)
                        if condition:
                            parts.append(f"팩스를 사용하지 않으면 전화선 연결을 건너뛰고 {condition[1]}단계로 이동합니다.")
                    return " ".join(parts)

            limit = COMPACT_LIMIT.search(body)
            if not limit:
                continue
            environment, action = limit["environment"], limit["action"].strip()
            if environment.casefold() not in query.casefold() or action not in query:
                if limit["source"] in quote:
                    return ""
                continue
            if PRODUCT_OVERSCOPE.search(normalized_answer):
                return ""
            if re.search(r"수동\s*설정[^?]{0,18}(?:어떻게|무슨 작업|무엇을 하)", query):
                return None
            result = f"{environment}에서는 {action}을 사용할 수 없습니다."
            if "수동 설정" in query:
                destination = re.search(r"수동 설정은 (\d+)단계로 이동합니다\.", body)
                if destination:
                    result += f" 수동 설정은 {destination[1]}단계로 이동합니다."
            return result
    return None


def guide_chunks(document):
    for step, page, scope, text in SECTIONS[document]:
        models = (scope or MODELS[document]).split()
        applicability = f"적용 모델: {scope}\n" if scope else ""
        yield {
            "document_id": document,
            "pdf_page": page,
            "step": step,
            "models": models,
            "text": f"빠른 설정 가이드 {step}단계\n{applicability}{text}",
        }
