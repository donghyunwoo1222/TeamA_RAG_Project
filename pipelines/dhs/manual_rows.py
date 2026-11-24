"""Index verified row layouts from the pinned Brother manuals."""

import re
from collections import defaultdict

from .manual_tables import GROUP, MODEL, Table, appendix_tables
from .official import ABSTENTION


RELATED_MODELS = re.compile(
    r"^관련 모델:[ \t]*((?:DCP|MFC|HL)-[A-Z0-9]+(?:/[ \t]*\n?[ \t]*(?:DCP|MFC|HL)-[A-Z0-9]+)*)",
    re.M,
)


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

        def add(title, kind, label, item, model, value, marks=(), items=()):
            table = tables[title]
            sourced_notes = {mark: table.notes([mark]) for mark in marks}
            if any(not lines for lines in sourced_notes.values()):
                return
            models = set(MODEL.findall(" ".join(line for _, line in model))) if model else all_models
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
    eligible = [rows[i] for i in ranked if rows[i]["kind"] in kinds and requested.intersection(rows[i]["models"])]
    pages = {(page["document_id"], page["pdf_page"]): page for page in context}
    used = set()
    excerpts = defaultdict(list)
    row_sources = defaultdict(dict)
    for row in eligible:
        kind = row["kind"]
        covered = {(kind, model) for model in requested.intersection(row["models"])}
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
            summary = f"행 요약: {', '.join(sorted(requested.intersection(row['models'])))} → {row['display']}"
            excerpts[key].append(label + "\n" + summary + "\n" + "\n".join(lines))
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


def generation_grounding(question, pages, row_index):
    from .setup_guide import MODELS

    requested = set(MODEL.findall(question.upper()))
    catalog = {doc: set(models.split()) for doc, models in MODELS.items()}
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
    return {
        "requested_models": sorted(requested),
        "unknown_models": sorted(requested - known),
        "source_models": sources,
        "rows": rows,
    }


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
