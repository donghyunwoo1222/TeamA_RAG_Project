"""Index verified row layouts from the pinned Brother manuals."""

import re
from collections import defaultdict

from .manual_facts import INK_MANUAL
from .manual_tables import GROUP, MODEL, Table, appendix_tables
from .official import ABSTENTION


RELATED_MODELS = re.compile(
    r"^관련 모델:[ \t]*((?:DCP|MFC|HL)-[A-Z0-9]+(?:/[ \t]*\n?[ \t]*(?:DCP|MFC|HL)-[A-Z0-9]+)*)",
    re.M,
)


PRINT_TECHNOLOGY = re.compile(
    r"인쇄\s*(?:방식|기술|원리)|인쇄\s*방법(?:은|이)?\s*(?:무엇|뭐|어떤)"
    r"|프린터\s*(?:유형|종류)|어떤\s*방식의\s*프린터",
)
WIRED_LAN = re.compile(r"유선\s*(?:LAN|랜|네트워크)|이더넷|Ethernet", re.I)
FAX_CAPACITY = {
    "fax_address_book": "주소록",
    "fax_groups": "그룹",
    "fax_broadcast": "동보 전송",
}
FAX_GROUP_TABLE = re.compile(r"^적용 가능한 모델\s+최대 그룹 수\s+그룹 내 최대 개수[ \t]*\n", re.M)
FAX_GROUP_ROW = re.compile(
    rf"(?P<models>{MODEL.pattern}(?:/[ \t]*\n?[ \t]*{MODEL.pattern})*)"
    r"\s+(?P<groups>\d+)[ \t]+(?P<numbers>\d+)[ \t]*(?:\n|$)",
    re.I | re.ASCII,
)
INK_GROUP_NUMBER_LIMIT = re.compile(r"큰\s*그룹에\s*최대\s*(\d+)\s*개의\s*번호를\s*할당할\s*수\s*있습니다")
FAX_GROUP_MEMBERS = re.compile(r"그룹\s*(?:당|내|안|(?:한|1|하나의)\s*개(?:당|에|의)?|하나(?:당|에)?)")
FAX_GROUP_COUNT = re.compile(r"최대\s*그룹\s*수|그룹\s*수[^?\n]{0,20}(?:최대|한도|몇)")


def fax_capacity_kinds(question):
    # I-Fax relay configuration counts trusted domains, not fax destinations.
    if re.search(r"릴레이|도메인|\brelay\b|\bdomain\b", question, re.I | re.ASCII):
        return set()
    if not re.search(r"최대|몇|용량|한도", question) or re.search(
        r"어떻게|설정 방법|삭제|변경|절차|그룹\s*(?:당|내|안)", question,
    ):
        return set()
    kinds = {kind for kind, label in FAX_CAPACITY.items() if re.search(label.replace(" ", r"\s*"), question)}
    if not re.search(r"동보\s*전송(?!\s*그룹)", question):
        kinds.discard("fax_broadcast")
    return kinds


def specification_kind(question):
    if re.search(r"설정|드라이버|어떻게|연결하는\s*(?:법|방법)|절차|그리고|또한|[?？]\s*\S", question):
        return None
    if "케이블" in question:
        if WIRED_LAN.search(question) and not re.search(r"가이드|USB|무선", question, re.I):
            return "wired_cable"
        return None
    if (WIRED_LAN.search(question) and re.search(r"지원|가능|되는|되나요|있나요|있습니까", question)
            and not re.search(r"무선|Wi-Fi|USB", question, re.I)):
        return "wired_lan"
    if PRINT_TECHNOLOGY.search(question):
        return "print_technology"
    return None


# Each layout is anchored to its named table and item. Matched groups retain the
# original page even when the next page starts with a repeated parent cell.
INTENTS = {
    "weight": r"중량|무게|몇\s*kg",
    "laser_print_power": r"(?:인쇄|출력).*(?:전력|소비|와트)|(?:전력|소비|와트).*(?:인쇄|출력)",
    "laser_copy_power": r"복사.*(?:전력|소비|와트)|(?:전력|소비|와트).*복사",
    "off": r"전원\s*off|(?:끄|꺼).*(?:전력|소비|와트|자동으로)",
    "adf": r"(?:ADF|자동\s*문서\s*공급).*(?:최대|용량|몇\s*(?:매|장)|한꺼번에|한\s*번에)",
    "width": r"인쇄\s*(?:폭|너비|가능\s*폭)|여백\s*없이.*(?:폭|너비)|무테.*(?:폭|너비)",
    "usb": r"\bUSB\b.*(?:1\.1|타사|허브|소켓|케이블)|(?:타사|허브|소켓).*?\bUSB\b",
    "mp": r"(?:다용도|MP)\s*용지함.*(?:용량|최대|몇\s*(?:매|장)|한\s*번에)",
    "manual_feed": r"수동\s*급지.*(?:용량|최대|몇\s*(?:매|장)|한\s*번에)",
    "first_print": r"첫\s*(?:장\s*)?(?:인쇄|출력)\s*(?:까지\s*)?(?:시간|걸리)",
    "first_copy": r"첫\s*(?:복사본|복사)\s*(?:출력\s*)?(?:시간|걸리)",
    "ink_power": r"소비\s*전력|전력\s*소비|와트|W",
    "ink_noise": r"음압|소음\s*레벨|dB|데시벨",
    "glass_scan_area": r"스캔.*(?:범위|영역|폭|너비|길이)|(?:폭|너비|길이).*스캔",
    "glass_document": r"(?:원본|문서|원고).*크기",
    "manual_feed_dimensions": r"수동\s*급지.*(?:폭|너비|길이|크기)",
    "pc_fax_receive": r"PC[ -]*Fax.*수신",
}


def display_value(value):
    """Value cell text without footnote marker digits, e.g. '전원 Off 4 5: 약 0.1W' -> '전원 Off: 약 0.1W'."""
    text = " ".join(line for _, line in value)
    return re.sub(r"\s\d(?:\s\d)*(?=:)", "", text)


def restore_rows(chunks, manual_ids):
    rows = []
    for document in manual_ids:
        tables = {title: Table(lines) for title, lines in appendix_tables(chunks, document).items()}
        if "일반 사양" not in tables:
            continue
        all_models = set(MODEL.findall(tables["일반 사양"].text))

        def add(title, kind, label, item, model, value, marks=(), items=(), applicability=None):
            table = tables[title]
            sourced_notes = {mark: table.notes([mark]) for mark in marks}
            if any(not lines for lines in sourced_notes.values()):
                return
            models = applicability if applicability is not None else (
                set(MODEL.findall(" ".join(line for _, line in model))) if model else all_models
            )
            if not models or not models <= all_models:
                return
            key = f"{kind}-{sum(row['document_id'] == document and row['kind'] == kind for row in rows) + 1}"
            sources = {"item": item, "model": model, "value": value, "footnotes": sourced_notes}
            evidence = [*item, *model, *value, *(line for lines in sourced_notes.values() for line in lines)]
            pages = sorted({page for page, _ in evidence})
            rows.append({
                "row_id": f"{document}/{key}", "document_id": document, "table": title, "kind": kind,
                "label": label, "models": sorted(models), "source_pages": pages, "sources": sources,
                "items": list(items), "display": display_value(value),
                "text": "\n".join([title, label, *(line for _, line in dict.fromkeys(evidence))]),
            })

        general = tables["일반 사양"]
        grouped = [
            ("weight", "중량(비품 포함)", r"중량\(비품 포함\)", r"\d+(?:\.\d+)? kg", ()),
            ("laser_print_power", "평균 소비 전력 · 인쇄", "인쇄 2", r"25 °C에서 약 \d+ W", ("2",)),
            ("laser_copy_power", "평균 소비 전력 · 복사", "복사 2", r"25 °C에서 약 \d+ W", ("2",)),
        ]
        for kind, label, anchor, value, marks in grouped:
            item = general.match(rf"^{anchor}(?= •)")
            if not item:
                continue
            pattern = re.compile(
                rf"(?P<scope>{GROUP})\n(?:소비 전력\n\(평균\)\n)?(?P<value>{value})(?=\n|$)"
            )
            cursor = item.end() + 1
            while match := pattern.match(general.text, cursor):
                add("일반 사양", kind, label, general.extract(item), general.extract(match, "scope"),
                    general.extract(match, "value"), marks)
                cursor = match.end() + 1

        def match_row(title, kind, label, pattern, fixed_marks=(), value_groups=("value",), items=()):
            if title not in tables:
                return
            table = tables[title]
            for match in re.finditer(pattern, table.text, re.M):
                groups = match.groupdict()
                marks = (*fixed_marks, *groups.get("marks", "").split())
                scope = [line for key in ("scope", "continued_scope") if key in groups
                         for line in table.extract(match, key)]
                add(title, kind, label, table.extract(match, "item") if "item" in groups else [],
                    scope, [line for key in value_groups for line in table.extract(match, key)], marks, items)

        match_row(
            "일반 사양", "off", "소비 전력 · 전원 Off",
            rf"^(?:소비 전력 2 )?(?P<scope>{GROUP})\n복사 3:[^\n]+\n대기 4:[^\n]+\n절전 4:[^\n]+\n"
            r"(?P<value>전원 Off (?P<marks>4 5): 약 \d+\.\d+W)$",
            ("2",),
        )
        # Inkjet power block lists exactly these four items per model group; "items" records that scope.
        match_row(
            "일반 사양", "ink_power", "소비 전력 · 복사/대기/절전/전원 Off",
            rf"^(?:소비 전력 2 )?(?P<scope>{GROUP})\n"
            r"(?P<value>복사 3: [^\n]+\n대기 4: [^\n]+\n절전 4: [^\n]+\n전원 Off 4 5: 약 \d+\.\d+W)$",
            ("2", "3", "4", "5"), items=("복사", "대기", "절전", "전원 Off"),
        )
        match_row(
            "일반 사양", "ink_noise", "소음 레벨 · 음압(인쇄/복사)",
            rf"^(?:소음 레벨 음압 6 인쇄 )?(?P<scope>{GROUP})\n"
            r"(?P<value>- 인쇄\n[\d.]+dB\(A\)\(대략\)\n- 복사\(스캐너 유리 사용\)\n[\d.]+dB\(A\)\(대략\))$",
            ("6",), items=("인쇄", "복사(스캐너 유리 사용)"),
        )
        match_row(
            "일반 사양", "adf", "자동 문서 공급장치(ADF) 용량",
            r"^(?P<item>자동 문서 공급장치\(ADF\)) (?P<value>최대 \d+매)\n"
            r"(?P<scope>\([\w/\n-]+\))\n(?P<condition>용지: \d+gsm)$",
            value_groups=("value", "condition"),
        )
        match_row(
            "인쇄 용지 사양", "manual_feed", "수동 급지 슬롯 · 최대 용지 용량",
            r"^(?P<item>수동 급지 슬롯)\n(?P<scope>\([\w/\n-]+/)\n"
            r"(?:(?!^용지 입\n력\n).+\n){1,12}용지 입\n력\n"
            r"(?P<continued_scope>[A-Z0-9-]+/\n[A-Z0-9-]+\))\n(?P<value>최대 용지\n용량\n최대 \d+매)$",
        )
        match_row(
            "인쇄 용지 사양", "mp", "다용도 용지함 · 최대 용지 용량",
            r"^(?P<item>다용도 용지함 2)\n(?P<scope>\([\w/\n-]+\))\n"
            r"(?:(?!^수동 급지 슬롯).+\n){1,12}?"
            r"(?P<value>최대 용지\n용량 (?P<marks>3)\n최대 \d+매[^\n]*)$",
            ("2",),
        )
        match_row(
            "스캐너 사양", "glass_scan_area", "스캐너 유리 단면 스캔 가능 영역",
            r"^(?P<item>스캔 너비 및 길이\n\(단면 문서\)\n\(스캐너 유리\))\n"
            r"(?P<value>폭: 최대 [\d.]+mm\n길이: 최대 [\d.]+mm)$",
        )
        match_row(
            "문서 크기 사양", "glass_document", "스캐너 유리 원본 문서 크기",
            r"^(?P<value>스캐너 유리 폭 최대 [\d.]+mm\n스캐너 유리 길이 최대 [\d.]+mm)$",
        )
        match_row(
            "인쇄 용지 사양", "manual_feed_dimensions", "수동 급지 슬롯 · 폭, 길이, 용량",
            r"^(?P<item>수동 급지 슬롯) 용지 유형 [^\n]+\n[^\n]+\n"
            r"(?P<value>용지 크기 • 너비:\n[\d.]+~[\d.]+ mm\n• 길이:\n[\d.]+~[\d.]+ mm)\n"
            r"• 봉투:\n[^\n]+\n용지 무게 [^\n]+\n(?P<capacity>최대 용지 용량 한 번에 한 장씩)$",
            value_groups=("value", "capacity"),
        )
        match_row(
            "네트워크 사양", "pc_fax_receive", "PC-Fax 수신 · Windows만 해당",
            r"^• (?P<scope>\([A-Z0-9/-]+\))\n"
            r"(?P<value>네트워크 인쇄, 네트워크 스캔, PC-Fax 송신 및 PC-Fax 수신\(Windows만 해당\)"
            r"을 위해 제품을 네트워\n크에 연결할 수 있습니다\.)$",
        )
        match_row(
            "프린터 사양", "width", "인쇄 폭 · 여백 없이 인쇄",
            r"^(?P<value>인쇄 폭 1 \d+mm\n여백 없이 인쇄 2: \d+mm)$",
            ("1", "2"),
        )
        if fax := tables.get("팩스 사양"):
            scope = fax.match(r"^이 기능은 (?P<models>[A-Z0-9/-]+|MFC 모델)에서 사용할 수 있습니다\.$")
            if scope:
                fax_models = set(MODEL.findall(scope["models"]))
                fax_models = fax_models or {model for model in all_models if model.startswith("MFC-")}
                for kind, label in FAX_CAPACITY.items():
                    if match := fax.match(rf"^(?P<item>{label}) (?P<value>\d+개 번호|최대 \d+|\d+\([^\n]+\))$"):
                        add("팩스 사양", kind, label, fax.extract(match, "item"), fax.extract(scope),
                            fax.extract(match, "value"), applicability=fax_models)

            match_row(
                "팩스 사양", "fax_address_book", "주소록",
                r"^(?P<item>주소록) (?P<scope>\([A-Z0-9/\n-]+\))\n(?P<value>\d+ 위치)$",
            )
            broadcast = fax.match(r"^동보 전송(?= •)")
            if broadcast:
                cursor = broadcast.end() + 1
                pattern = re.compile(rf"(?P<scope>{GROUP})\n(?P<value>\d+ 위치)(?=\n|$)")
                while match := pattern.match(fax.text, cursor):
                    add("팩스 사양", "fax_broadcast", "동보 전송", fax.extract(broadcast), fax.extract(match, "scope"),
                        fax.extract(match, "value"))
                    cursor = match.end() + 1

        match_row(
            "인터페이스 사양", "wired_cable", "유선 LAN 케이블",
            r"^(?P<item>LAN)\n(?P<scope>\([A-Z0-9/\n-]+\))\n"
            r"(?P<value>이더넷 UTP 케이블 [^\n]+)$",
        )
        match_row(
            "일반 사양", "print_technology", "인쇄 방식",
            r"^(?:인쇄 방법 전자사진 레이저 프린터|프린터 유형 잉크젯)$",
            value_groups=(0,),
        )
        match_row(
            "인터페이스 사양", "wired_lan", "유선 LAN(이더넷) 적용 모델 및 규격",
            r"^(?P<item>LAN) (?P<scope>\([A-Z0-9/\n-]+\))\n"
            r"(?P<value>10Base-T/100Base-TX)(?: (?P<marks>[1-9]))?$",
        )
        if interface := tables.get("인터페이스 사양"):
            match = interface.match(
                r"^(?P<item>LAN) (?P<scope>\([A-Z0-9/\n-]+\))\n10Base-T/100Base-TX (?P<note>[1-9])$",
            )
            if match and (notes := interface.notes([match["note"]])) and "케이블" in notes[0][1]:
                value = [(notes[0][0], re.sub(r"^\d ", "", notes[0][1])), *notes[1:]]
                add("인터페이스 사양", "wired_cable", "유선 LAN 케이블", interface.extract(match, "item"),
                    interface.extract(match, "scope"), value, (match["note"],))
        match_row(
            "인터페이스 사양", "usb", "USB 인터페이스",
            r"^(?P<value>USB 유형: [^\n]+\n버전: USB 2\.0 고속 (?P<marks>1 2)\n길이가 [^\n]+)$",
        )
        match_row(
            "인터페이스 사양", "usb", "USB 인터페이스",
            r"^(?P<value>USB (?P<marks>1 2) 2m 이하의 USB 2\.0 인터페이스 케이블[^\n]+)$",
        )
        match_row(
            "프린터 사양", "first_print", "첫 장 인쇄 시간",
            r"^(?P<value>첫장 인쇄 시간 (?P<marks>4) [^\n]+)$",
        )
        match_row(
            "복사 사양", "first_copy", "첫 복사본 출력 시간",
            r"^(?P<value>첫 복사본 출력 시간 (?P<marks>1) [^\n]+)$",
        )
    return rows


def add_row_evidence(context, question, index, ranked):
    """Keep page retrieval intact and add matching row fragments by source page."""
    requested = set(MODEL.findall(question.upper()))
    kinds = {kind for kind, pattern in INTENTS.items() if re.search(pattern, question, re.I)}
    kinds.update(fax_capacity_kinds(question))
    if re.search(r"\bADF\b", question, re.I) and "광학" in question and "해상도" in question:
        # The scanner specification points back to the separate ADF model list.
        kinds.add("adf")
    if spec_kind := specification_kind(question):
        kinds.add(spec_kind)
    if re.search(r"저소음|정숙|피크", question):
        kinds -= {"laser_print_power", "laser_copy_power"}
    if re.search(r"용지|종이|트레이", question):
        kinds.discard("weight")
    if re.search(r"문서\s*(?:길이|너비|크기)|\d+\s*mm", question, re.I):
        kinds.discard("adf")
    if not re.search(r"스캐너\s*유리|평판", question):
        kinds -= {"glass_scan_area", "glass_document"}
    if "glass_scan_area" in kinds and not re.search(r"(?:허용|넣|올려).*문서\s*크기|원본\s*문서\s*크기", question):
        kinds.discard("glass_document")
    # A named but unsupported model must never fall back to a similar model.
    if not requested:
        return context

    rows = index["chunks"]
    catalog = defaultdict(set)
    if "wired_lan" in kinds:
        for row in rows:
            catalog[row["document_id"]].update(row["models"])
        # A verified feature row can establish which models its list covers even when none match.
        ranked = [*ranked, *(i for i, row in enumerate(rows) if row["kind"] == "wired_lan"
                             and i not in ranked and requested <= catalog[row["document_id"]])]
    eligible = [
        rows[i] for i in ranked if rows[i]["kind"] in kinds
        and (requested.intersection(rows[i]["models"])
             or rows[i]["kind"] == "wired_lan" and requested <= catalog[rows[i]["document_id"]])
    ]
    pages = {(page["document_id"], page["pdf_page"]): page for page in context}
    used = set()
    excerpts = defaultdict(list)
    row_sources = defaultdict(dict)
    for row in eligible:
        kind = row["kind"]
        covered_models = catalog[row["document_id"]] if kind == "wired_lan" else row["models"]
        covered = {(kind, model) for model in requested.intersection(covered_models)}
        if covered <= used:
            continue
        used |= covered
        by_page = defaultdict(dict)
        source = row["sources"]
        for records in (source["item"], source["model"], source["value"], *source["footnotes"].values()):
            for page, line in records:
                by_page[page][line] = None
        label = f"복원 표 행 · {row['table']} · {row['label']} [{row['row_id']}]"
        provenance = {
            "label": row["label"], "kind": row["kind"], "items": row["items"], "display": row["display"],
            "models": sorted(requested.intersection(row["models"])),
            "core": sorted({page for role in ("item", "model", "value") for page, _ in source[role]}),
            "scope": sorted({page for page, _ in source["model"]}),
            "notes": {mark: sorted({page for page, _ in records}) for mark, records in source["footnotes"].items()},
        }
        for page, lines in by_page.items():
            key = row["document_id"], page
            applicable = ", ".join(provenance["models"])
            summary = f"행 요약: {applicable} → {row['display']}\n" if applicable else ""
            excerpts[key].append(label + "\n" + summary + "\n".join(lines))
            row_sources[key][row["row_id"]] = provenance
    for (document, page), fragments in excerpts.items():
        original = pages.get((document, page))
        if original:
            fragments.append(original["text"])
        pages[document, page] = {
            "document_id": document, "pdf_page": page, "text": "\n\n".join(fragments),
            "row_sources": row_sources[document, page],
        }
    return list(pages.values())


def generation_grounding(question, pages, row_index, *, include_manual_catalog=False, original_question=None):
    from .setup_guide import INK, LASER, MODELS

    requested = set(MODEL.findall(question.upper()))
    catalog = {doc: set(models.split()) for doc, models in MODELS.items()}
    if include_manual_catalog:
        catalog["MAN-INKJET-CVT830"] = catalog[INK].copy()
        catalog["MAN-LASER-CVL2508"] = catalog[LASER].copy()
    for row in row_index["chunks"]:
        catalog.setdefault(row["document_id"], set()).update(row["models"])
    known = set().union(*catalog.values())
    sources = {}
    rows = {}
    for page in pages:
        document = page["document_id"]
        key = f"{document}#p{page['pdf_page']}"
        applicable = catalog.get(document, set())
        scoped = {model for match in RELATED_MODELS.findall(page["text"]) for model in MODEL.findall(match)}
        if scoped:
            applicable = applicable & scoped
        sources[key] = sorted(requested & applicable)
        for row_id, row in page.get("row_sources", {}).items():
            rows[row_id] = {
                "label": row["label"], "kind": row["kind"], "items": row["items"], "display": row["display"],
                "models": row["models"],
                "core": [f"{document}#p{p}" for p in row["core"]],
                "scope": [f"{document}#p{p}" for p in row["scope"]],
                "notes": {mark: [f"{document}#p{p}" for p in ps] for mark, ps in row["notes"].items()},
            }
    grounding = {
        "requested_models": sorted(requested),
        "unknown_models": sorted(requested - known),
        "source_models": sources,
        "rows": rows,
    }
    from .claim_evidence import toner_message_model_scopes, toner_status_task

    if toner_status_task(question, original_question):
        from . import official_mode, read_index

        scopes = toner_message_model_scopes(read_index(official=official_mode())["chunks"])
        grounding["toner_status_sources"] = {
            key: sorted(requested & scopes[key]) for key in sources if key in scopes
        }
    return grounding


ADDRESS_BOOK_LENGTH = re.compile(r"길이|자릿수|몇\s*(?:글자|자리|자)(?!리)|문자\s*수")
ADDRESS_BOOK_LENGTH_FIELDS = {
    "이름": r"이름",
    "번호": r"(?:팩스\s*또는\s*전화|팩스|전화)\s*번호",
}
ADDRESS_BOOK_PROCEDURE = re.compile(r"^Home > [^\n]+ > 주소록 (?:번호 저장|이름이나 번호 변경 또는 삭제)$", re.M)


def address_book_length_field(question):
    if "주소록" not in question or not ADDRESS_BOOK_LENGTH.search(question):
        return None
    if "이름" in question:
        return "이름"
    if "번호" in question:
        return "번호"
    return None


def address_book_length_answer(question, pages, grounding):
    field = address_book_length_field(question)
    if not field:
        return None
    requested = grounding["requested_models"]
    matches = {}
    if len(requested) == 1 and not grounding["unknown_models"]:
        field_pattern = ADDRESS_BOOK_LENGTH_FIELDS[field]
        prefix = r"새\s+" if re.search(r"새\s+(?:이름|팩스|전화|번호)", question) else ""
        limit = re.compile(rf"{prefix}{field_pattern}\s*\(최대\s*(\d+)\s*자\)\s*(?:을|를)?\s*(?:다시\s*)?입력")
        for page in pages:
            key = f"{page['document_id']}#p{page['pdf_page']}"
            text = page["text"]
            if grounding["source_models"].get(key) != requested or not ADDRESS_BOOK_PROCEDURE.search(text):
                continue
            scope = RELATED_MODELS.search(text)
            if not scope or requested[0] not in MODEL.findall(scope[1]):
                continue
            for value in limit.findall(text):
                matches.setdefault(int(value), key)
    if len(matches) != 1:
        return {"answer": ABSTENTION, "evidence": [], "abstained": True}
    value, key = next(iter(matches.items()))
    label = "이름" if field == "이름" else "팩스·전화 번호"
    return {"answer": f"{requested[0]} 주소록의 {label} 최대 길이는 {value}자입니다.",
            "evidence": [page_reference(key)], "abstained": False}


def capacity_answer(question, grounding):
    if address_book_length_field(question):
        return None
    kinds = fax_capacity_kinds(question)
    if not kinds or (len(kinds) > 1 and not (
        "각각" in question or len(re.findall(r"최대\s*몇|최대|몇|용량|한도", question)) >= len(kinds)
    )):
        return None
    requested = grounding["requested_models"]
    if len(requested) != 1 or grounding["unknown_models"]:
        return None
    rows = [row for row in grounding["rows"].values() if row["kind"] in kinds and row["models"] == requested]
    if {row["kind"] for row in rows} != kinds or len(rows) != len(kinds):
        return None
    lines = [f"{FAX_CAPACITY[kind]}: {next(row['display'] for row in rows if row['kind'] == kind)}"
             for kind in FAX_CAPACITY if kind in kinds]
    pages = dict.fromkeys(key for row in rows for key in row["core"])
    return {"answer": f"{requested[0]}의 팩스 사양은 다음과 같습니다. " + " · ".join(lines) + ".",
            "evidence": [page_reference(key) for key in pages], "abstained": False}


def fax_group_table_values(text):
    header = FAX_GROUP_TABLE.search(text)
    if not header:
        return {}
    values = {}
    position = header.end()
    while row := FAX_GROUP_ROW.match(text, position):
        pair = (int(row["groups"]), int(row["numbers"]))
        for model in MODEL.findall(row["models"].upper()):
            if model in values:
                return {}
            values[model] = pair
        position = row.end()
    return values


def fax_group_table_answer(question, pages, grounding):
    """Resolve the group limit from a model-specific table or inkjet procedure."""
    if not re.search(r"최대|몇|용량|한도|얼마", question) or re.search(r"릴레이|도메인", question):
        return None
    numbers = bool(FAX_GROUP_MEMBERS.search(question) and re.search(r"번호|연락처", question))
    groups = bool(FAX_GROUP_COUNT.search(question))
    if numbers == groups:
        return None
    requested = list(dict.fromkeys(MODEL.findall(question.upper())))
    if not requested:
        return None
    for page in pages:
        key = f"{page['document_id']}#p{page['pdf_page']}"
        if grounding["unknown_models"] or not set(requested) <= set(grounding["source_models"].get(key, ())):
            continue
        text = page["text"]
        if (numbers and len(requested) == 1 and page["document_id"] == INK_MANUAL
                and re.search(r"^동보 전송 그룹 설정$", text, re.M)
                and (scope := RELATED_MODELS.search(text)) and requested[0] in MODEL.findall(scope[1])
                and (limit := INK_GROUP_NUMBER_LIMIT.search(text, scope.end()))):
            return {"answer": f"{requested[0]}에서는 큰 그룹 하나에 번호를 최대 {limit[1]}개 할당할 수 있습니다.",
                    "evidence": [page_reference(key)], "abstained": False}
        values = fax_group_table_values(text)
        if not set(requested) <= values.keys():
            continue
        column = int(numbers)
        limits = [values[model][column] for model in requested]
        prefix = ""
        if len(requested) > 1 and numbers:
            prefix = "그룹당 번호 한도는 같습니다. " if len(set(limits)) == 1 else "그룹당 번호 한도가 다릅니다. "
        label = "그룹당 번호" if numbers else "그룹 수"
        details = ", ".join(f"{model}는 {label} 최대 {limit}개"
                            for model, limit in zip(requested, limits, strict=True))
        return {"answer": f"{prefix}{details}입니다.", "evidence": [page_reference(key)], "abstained": False}
    return {"answer": ABSTENTION, "evidence": [], "abstained": True}


FAX_GROUP_SETUP_STEPS = re.compile(
    r"^1\.\s*\(팩스\)를 누릅니다\.\s*"
    r"2\.\s*a를 세 번 누릅니다\.\s*"
    r"3\.\s*a 또는 b를 눌러 \[그룹 설정\] 옵션을 표시한 다음 OK를 누릅니다\.",
)
FAX_GROUP_MENU_COUNT = re.compile(
    r"그룹(?:은|을|이)?\s*(?:최대\s*)?몇\s*개|최대\s*몇\s*개의?\s*그룹",
)


def fax_group_menu_and_count_answer(question, pages, grounding):
    """Keep the setup steps and group count grounded independently."""
    if not (re.search(r"동보\s*전송\s*그룹", question)
            and re.search(r"메뉴|어떻게|설정\s*방법", question)
            and (FAX_GROUP_MENU_COUNT.search(question) or FAX_GROUP_COUNT.search(question))):
        return None
    if re.search(r"릴레이|도메인", question) or FAX_GROUP_MEMBERS.search(question):
        return None

    from . import FAX_MODEL_SECTION

    requested = grounding["requested_models"]
    if len(requested) != 1 or grounding["unknown_models"]:
        return None
    model = requested[0]
    procedure = None
    count = None
    for page in pages:
        key = f"{page['document_id']}#p{page['pdf_page']}"
        text = page["text"]
        if (grounding["source_models"].get(key) != requested
                or not re.search(r"^동보 전송 그룹 설정$", text, re.M)):
            continue
        if model in (values := fax_group_table_values(text)) and count is None:
            count = (f"그룹은 최대 {values[model][0]}개까지 만들 수 있습니다.", [page_reference(key)])
        sections = list(FAX_MODEL_SECTION.finditer(text))
        for section, following in zip(sections, [*sections[1:], None]):
            body = text[section.end():following.start() if following else len(text)].lstrip()
            if model in MODEL.findall(section[0]) and FAX_GROUP_SETUP_STEPS.match(body):
                procedure = ("[팩스]를 누른 뒤 a를 세 번 누르고, a 또는 b로 [그룹 설정]을 선택한 다음 OK를 누릅니다.",
                             [page_reference(key)])
                break
    if count is None and fax_capacity_kinds(question) == {"fax_groups"}:
        if capacity := capacity_answer(question, grounding):
            count = capacity["answer"], capacity["evidence"]
    if not (procedure or count):
        return {"answer": ABSTENTION, "evidence": [], "abstained": True}
    menu, menu_refs = procedure or ("그룹 설정 메뉴 경로는 설명서에서 확인하지 못했습니다.", [])
    limit, limit_refs = count or ("최대 그룹 수는 설명서에서 확인하지 못했습니다.", [])
    evidence = {(ref["document_id"], ref["pdf_page"]): ref for ref in [*menu_refs, *limit_refs]}
    return {"answer": f"{menu} {limit}", "evidence": list(evidence.values()), "abstained": False}


def page_reference(key):
    document, page = key.split("#p")
    return {"document_id": document, "pdf_page": int(page)}


def specification_answer(question, grounding):
    kind = specification_kind(question)
    rows = [row for row in grounding["rows"].values() if row["kind"] == kind]
    requested = grounding["requested_models"]
    if len(rows) != 1 or not requested or grounding["unknown_models"]:
        return None
    row = rows[0]
    if kind == "wired_cable":
        if set(requested) != set(row["models"]):
            return None
        return {"answer": row["display"], "evidence": [page_reference(key) for key in row["core"]], "abstained": False}
    if len(row["core"]) != 1:
        return None
    key = row["core"][0]
    if not set(requested) <= set(grounding["source_models"][key]):
        return None
    supported = row["models"]
    if not supported:
        return {"answer": ABSTENTION, "evidence": [], "abstained": True}
    if kind == "print_technology":
        if set(requested) != set(supported):
            return None
        value = re.sub(r"^(?:인쇄 방법|프린터 유형) ", "", row["display"])
        answer = f"{', '.join(supported)}의 인쇄 방식은 {value}입니다."
    else:
        answer = f"{', '.join(supported)}는 유선 LAN({row['display']})을 지원합니다."
        outside = set(requested) - set(supported)
        if outside:
            answer += f" {', '.join(sorted(outside))}는 설명서의 해당 유선 LAN 적용 모델 목록에 없습니다."
    return {"answer": answer, "evidence": [page_reference(key)], "abstained": False}


UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|W|dB|mm|매)")


def row_numbers(text):
    return {(float(number), unit) for number, unit in UNIT.findall(text)}


def missing_item(question, row_index):
    """Return the inkjet row whose verified item list lacks the asked item, else None."""
    requested = set(MODEL.findall(question.upper()))
    if not requested:
        return None
    ask_print = (re.search(r"인쇄[^.?]{0,12}?(?:소비\s*전력|전력)|(?:소비\s*전력|전력)[^.?]{0,12}?인쇄", question)
                 and not re.search(r"복사|대기|절전|전원\s*off", question, re.I))
    ask_quiet = (re.search(r"음압|dB|데시벨|소음\s*레벨", question)
                 and re.search(r"저소음|정숙|대기|무음|들리지", question))
    for row in row_index["chunks"]:
        if not requested & set(row["models"]):
            continue
        if row["kind"] == "ink_power" and ask_print and "인쇄" not in row["items"]:
            return row
        if row["kind"] == "ink_noise" and ask_quiet and not any(w in " ".join(row["items"]) for w in ("저소음", "정숙", "대기")):
            return row
    return None


def verify_values(result, question, grounding, row_index):
    """Check every number+unit in the answer against the verified rows of the asked models.

    A value that belongs to a row of the same kind for another model (not to the asked models)
    is replaced by the asked model's row text; if that row cannot be fixed (several candidate
    rows for one model), the answer is withheld. Numbers found in no indexed row stay untouched.
    """
    if result["abstained"]:
        return result
    dimensions = [row for row in grounding["rows"].values()
                  if row["kind"] in {"glass_scan_area", "glass_document"}]
    if (len(dimensions) == 1 and len(grounding["requested_models"]) == 1
            and re.search(r"폭|너비", question) and "길이" in question
            and not re.search(r"ADF|해상도|비교|차이", question, re.I)):
        row = dimensions[0]
        sizes = re.findall(r"([\d.]+)\s*mm", row["display"])
        answer_sizes = re.findall(r"([\d.]+)\s*(?=mm|×|x)", result["answer"], re.I)
        if len(sizes) == 2 and (answer_sizes != sizes or any(
                f"{c['document_id']}#p{c['pdf_page']}" not in row["core"] for c in result["evidence"])):
            document, pdf_page = row["core"][0].split("#p")
            return {**result, "answer": f"{row['label']}은 폭 최대 {sizes[0]} mm, 길이 최대 {sizes[1]} mm입니다.",
                    "evidence": [{"document_id": document, "pdf_page": int(pdf_page)}],
                    "verification": "rebuilt_from_row"}
    requested = [m for m in dict.fromkeys(MODEL.findall(question.upper())) if m in grounding["requested_models"]]
    rows = {rid: r for rid, r in grounding["rows"].items() if r.get("display") and set(r["models"]) & set(requested)}
    allowed = defaultdict(set)
    for row in rows.values():
        for number, unit in row_numbers(row["display"]):
            allowed[unit].add(number)
    kinds = {r["kind"] for r in rows.values()}
    others = {pair for row in row_index["chunks"] if row["kind"] in kinds and not set(row["models"]) & set(requested)
              for pair in row_numbers(row["display"])}
    bad_units = {unit for number, unit in row_numbers(result["answer"])
                 if unit in allowed and number not in allowed[unit] and (number, unit) in others}
    if not bad_units:
        return result
    lines, pages = [], []
    for model in requested:
        mine = {rid: r for rid, r in rows.items() if model in r["models"]
                and {u for _, u in row_numbers(r["display"])} & bad_units}
        if len(mine) != 1:
            return {**result, "answer": ABSTENTION, "evidence": [], "abstained": True, "verification": "withheld"}
        row = next(iter(mine.values()))
        lines.append(f"{model}의 {row['label']}: {row['display']}")
        pages += row["core"]
    evidence = [{"document_id": k.split("#p")[0], "pdf_page": int(k.split("#p")[1])} for k in dict.fromkeys(pages)]
    return {**result, "answer": "\n".join(lines), "evidence": evidence[:5], "verification": "rebuilt_from_row"}
