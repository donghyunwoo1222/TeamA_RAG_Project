import gzip
import hashlib
import json
import math
import os
import re
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from .official import ABSTENTION, EMBEDDING_MODEL, embed, generate, openai_client
from .setup_guide import INK, LASER, PAGE_COUNTS, guide_chunks, include_phone_scope, phone_scope_answer, referenced_step


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MANUALS = {
    "MAN-INKJET-CVT830": "8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287",
    "MAN-LASER-CVL2508": "b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280",
}
# Pins for the supplied PDFs. See README for the Portal dataset verification.
DOCUMENTS = {
    **MANUALS,
    INK: "9c48b9b77861f38384c260dc3156bbc616ab35d113d21de8aad74b7b90891c10",
    LASER: "46ae3f930e39901434c11ebaf7dd18d31102f2bff567b783cf2aa074eb1ee43b",
}
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
PROCEDURE_SCOPE = re.compile(r"처음부터|전체\s*절차|전\s*과정|단계별|순서")
MODEL_GROUP = re.compile(r"((?:DCP|MFC|HL)-[A-Z0-9]+(?:/\s*(?:DCP|MFC|HL)-[A-Z0-9]+)*)")
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)
MP_TRAY = re.compile(r"(?:다용도(?:\s*\(\s*MP\s*\))?|\bMP)\s*용지함", re.I)
PAPER_JAM = re.compile(r"용지\s*걸림|\bMP\s*걸림", re.I)
NETWORK_REPORT = re.compile(r"네트워크\s*구성\s*보고서")
ZERO_IP = re.compile(r"(?<![\d.])0\.0\.0\.0(?!\d|\.\d)")
DRUM_RESET = re.compile(r"드럼\s*카운터.*(?:재\s*설정|초기화)")
DIRECT_REFERENCE = re.compile(r"\buu(?![ \t]+관련[ \t]+정보)[ \t]+([^\n]+)")


def terms(text):
    models = [model.upper() for model in MODEL.findall(text)]
    counts = Counter(models)
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        counts[word] += 1
        if len(word) > 2 and "가" <= word[0] <= "힣":
            counts.update(word[i : i + 2] for i in range(len(word) - 1))
    return counts


def official_mode():
    mode = os.getenv("DH_MODE", "auto")
    if mode not in {"auto", "official", "offline"}:
        raise ValueError("DH_MODE must be auto, official, or offline")
    return mode == "official" or (mode == "auto" and bool(os.getenv("OPENAI_API_KEY")))


def qsg_mode():
    guide_mode = os.getenv("DH_QSG_MODE", "steps")
    if guide_mode not in {"steps", "pages", "hybrid"}:
        raise ValueError("DH_QSG_MODE must be steps, pages, or hybrid")
    return guide_mode


def index_path(data_dir, official=False, mode=None):
    mode = mode or qsg_mode()
    if mode == "hybrid":
        mode = "steps"
    name = f"brother-v2.{mode}{'.official' if official else ''}.json.gz"
    return Path(os.getenv("DH_DATA_DIR") or data_dir) / ".indexes" / "dhs" / name


def build_index(data_dir):
    official = official_mode()
    guide_mode = qsg_mode()
    data_dir = Path(os.getenv("DH_DATA_DIR") or data_dir)
    paths = {doc: data_dir / f"{doc}.pdf" for doc in DOCUMENTS}
    for doc, path in paths.items():
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != DOCUMENTS[doc]:
            raise ValueError(f"{path.name}: SHA-256 differs from the pinned Brother PDF")
    modes = ("steps", "pages") if guide_mode == "hybrid" else (guide_mode,)
    build_rows = manual_table_mode() == "rows"
    for mode in modes:
        chunks = build_mode_index(paths, mode, index_path(data_dir, official, mode), official)
        if build_rows:
            from .manual_rows import restore_rows

            rows = restore_rows(chunks, MANUALS)
            target = row_index_path(data_dir)
            write_index(target, lexical_index(rows))
            print(f"dhs: indexed {len(rows)} manual table rows in {target}")
            build_rows = False


def build_mode_index(paths, guide_mode, target, official):
    from pypdf import PdfReader

    chunks = []
    for doc, path in paths.items():
        pages = PdfReader(path).pages
        if doc in PAGE_COUNTS:
            if len(pages) != PAGE_COUNTS[doc]:
                raise ValueError(f"{path.name}: unexpected PDF page count")
            if guide_mode == "steps":
                chunks.extend(guide_chunks(doc))
                continue
        for page_number, page in enumerate(pages, 1):
            body = (page.extract_text() or "").strip()
            if body:
                chunks.append({"document_id": doc, "pdf_page": page_number, "text": body})

    index = lexical_index(chunks)
    if official:
        index.update(embedding_model=EMBEDDING_MODEL, vectors=build_vectors(chunks, target))
    write_index(target, index)
    print(f"dhs: indexed {len(chunks)} chunks from {len(paths)} PDFs in {target}")
    return chunks


def lexical_index(chunks):
    counts = [terms(chunk["text"]) for chunk in chunks]
    frequency = Counter(term for vector in counts for term in vector)
    idf = {term: math.log((len(chunks) + 1) / (df + 1)) + 1 for term, df in frequency.items()}
    norms = [math.sqrt(sum(((1 + math.log(count)) * idf[t]) ** 2 for t, count in v.items())) for v in counts]
    postings = defaultdict(list)
    for i, vector in enumerate(counts):
        for term, count in vector.items():
            weight = (1 + math.log(count)) * idf[term] / norms[i]
            postings[term].append([i, round(weight, 7)])

    return {"chunks": chunks, "idf": idf, "postings": postings}


def write_index(target, index):
    target.parent.mkdir(parents=True, exist_ok=True)
    # A failed build leaves the previous index available to readers.
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        pending = Path(stream.name)
    try:
        with gzip.open(pending, "wt", encoding="utf-8") as stream:
            json.dump(index, stream, ensure_ascii=False, separators=(",", ":"))
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    load_index.cache_clear()


def build_vectors(chunks, target):
    vectors = {}
    for name in ("pages.official.json.gz", "brother-v2.pages.official.json.gz",
                 "brother-v2.steps.official.json.gz"):
        path = target.with_name(name)
        if path.is_file():
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                saved = json.load(stream)
            if saved.get("embedding_model") == EMBEDDING_MODEL and len(saved["chunks"]) == len(saved.get("vectors", [])):
                vectors.update(zip(
                    (chunk["text"] for chunk in saved["chunks"]), saved["vectors"], strict=True,
                ))

    texts = [chunk["text"] for chunk in chunks]
    missing = list(dict.fromkeys(content for content in texts if content not in vectors))
    if missing:
        client = openai_client()
        for start in range(0, len(missing), 64):
            batch = missing[start : start + 64]
            _, embeddings = embed(client, batch, timeout=60)
            vectors.update(zip(batch, embeddings, strict=True))
    return [vectors[content] for content in texts]


@lru_cache(maxsize=4)
def load_index(path, _modified_ns):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def read_index(official=False, mode=None):
    path = index_path(DATA_DIR, official, mode)
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Run python main.py --pipeline dh --build first.")
    return load_index(path, path.stat().st_mtime_ns)


def row_index_path(data_dir=DATA_DIR):
    return index_path(data_dir, mode="steps").with_name("brother-v2.manual-rows.v4.json.gz")


def read_row_index():
    path = row_index_path()
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Rebuild with DH_MANUAL_TABLES=rows.")
    return load_index(path, path.stat().st_mtime_ns)


def manual_table_mode():
    mode = os.getenv("DH_MANUAL_TABLES", "off")
    if mode not in {"off", "on", "rows"}:
        raise ValueError("DH_MANUAL_TABLES must be off, on, or rows")
    return mode


def lexical_ranking(index, question, limit, distinct_steps=True):
    query = question
    if QUIET_MODE.search(question):
        query += " 인쇄 소음 감소 정숙 모드 저소음 모드 인쇄 속도 설정"
    scores = Counter()
    for term, count in terms(query).items():
        if term in index["idf"]:
            weight = (1 + math.log(count)) * index["idf"][term]
            for page, document_weight in index["postings"][term]:
                scores[page] += weight * document_weight
    # Query magnitude is constant for every document in the cosine ranking.
    return ranked_chunks(
        index["chunks"], question, (page for page, _ in scores.most_common()), limit, distinct_steps,
    )


def applicable_chunk(chunk, models):
    return not models or "models" not in chunk or bool(models.intersection(chunk["models"]))


def ranked_chunks(chunks, question, ranked, limit, distinct_steps=True):
    models = {model.upper() for model in MODEL.findall(question)}
    selected = []
    seen = set()
    for position in ranked:
        chunk = chunks[position]
        if not applicable_chunk(chunk, models):
            continue
        if distinct_steps and "step" in chunk:
            key = chunk["document_id"], chunk["step"]
            if key in seen:
                continue
            seen.add(key)
        selected.append(position)
        if len(selected) == limit:
            break
    return selected


def citation_pages(chunks, question, selected, extra_fragment=None):
    """Expand matching steps, then combine excerpts from the same original page."""
    models = {model.upper() for model in MODEL.findall(question)}
    steps = defaultdict(list)
    for chunk in chunks:
        if "step" in chunk and applicable_chunk(chunk, models):
            steps[chunk["document_id"], chunk["step"]].append(chunk)

    pages = {}
    fragment_only = extra_fragment is not None and not PROCEDURE_SCOPE.search(question)
    positions = selected if extra_fragment is None else [*selected, extra_fragment]
    linked = False
    for position in positions:
        selected_chunk = chunks[position]
        key = selected_chunk["document_id"], selected_chunk.get("step")
        if fragment_only and position == extra_fragment:
            fragments = (selected_chunk,)
        else:
            fragments = steps.get(key, (selected_chunk,))
        if not linked and (destination := referenced_step(question, selected_chunk, steps)):
            fragments = [*fragments, *destination]
            linked = True
        for chunk in fragments:
            source = chunk["document_id"], chunk["pdf_page"]
            excerpts = pages.setdefault(source, {})
            excerpts[chunk["text"]] = None
    return [
        {"document_id": doc, "pdf_page": page, "text": "\n\n".join(excerpts)}
        for (doc, page), excerpts in pages.items()
    ]


def page_backed_fragment(step_index, page_index, question, selected):
    """Recover one relevant QSG fragment that the selected steps missed."""
    step_chunks = step_index["chunks"]
    covered_steps = {(step_chunks[i]["document_id"], step_chunks[i].get("step")) for i in selected}
    models = {model.upper() for model in MODEL.findall(question)}
    covered_pages = {
        (chunk["document_id"], chunk["pdf_page"])
        for chunk in step_chunks
        if "step" in chunk and (chunk["document_id"], chunk["step"]) in covered_steps
        and applicable_chunk(chunk, models)
    }
    page_keys = set()
    for position in lexical_ranking(page_index, question, 5):
        chunk = page_index["chunks"][position]
        if chunk["document_id"] in PAGE_COUNTS:
            page_keys.add((chunk["document_id"], chunk["pdf_page"]))
    page_keys -= covered_pages
    if not page_keys:
        return None

    # Independent matches in the original page and the excerpt corroborate the
    # rescue. Model eligibility is still decided on the individual excerpt.
    for position in lexical_ranking(step_index, question, 10, distinct_steps=False):
        chunk = step_chunks[position]
        source = chunk["document_id"], chunk["pdf_page"]
        if source in page_keys:
            return position
    return None


def search_context(index, question, selected, official=False):
    extra = None
    if qsg_mode() == "hybrid":
        page_index = read_index(official=official, mode="pages")
        extra = page_backed_fragment(index, page_index, question, selected)
    context = citation_pages(index["chunks"], question, selected, extra_fragment=extra)
    context = include_phone_scope(context, question)
    table_mode = manual_table_mode()
    if table_mode == "on":
        from .manual_tables import supplement_tables

        return supplement_tables(context, index["chunks"], question, MANUALS)
    if table_mode == "rows":
        from .manual_rows import add_row_evidence

        rows = read_row_index()
        return add_row_evidence(context, question, rows, lexical_ranking(rows, question, len(rows["chunks"])))
    return context


def search(question):
    index = read_index()
    return search_context(index, question, lexical_ranking(index, question, 5))


def referenced_pages(chunks, pages):
    references = dict.fromkeys(
        (chunks[page]["document_id"], " ".join(title.split()))
        for page in pages
        for title in DIRECT_REFERENCE.findall(chunks[page]["text"])
    )
    if not references:
        return []

    documents = {document for document, _ in references}
    matches = defaultdict(list)
    for index, chunk in enumerate(chunks):
        document = chunk["document_id"]
        if document in documents:
            headings = {" ".join(line.split()) for line in chunk["text"].splitlines()}
            for heading in headings:
                key = (document, heading)
                if key in references:
                    matches[key].append(index)

    # Direct PDF references identify sections by title. Skip ambiguous titles.
    return list(dict.fromkeys(
        matches[key][0] for key in references if len(matches[key]) == 1 and matches[key][0] not in pages
    ))[:3]


CAPABILITY = re.compile(r"수\s*있나요|가능한가요|가능합니까|되나요|써도|사용해도|지원하나요|지원되나요|수\s*있습니까")
UNSUPPORTED_CUES = "지원되지 않습니다 지원하지 않습니다 사용할 수 없습니다"
# Korean transliterations that the manuals print in Latin letters.
ALIASES = {"프로그레시브": "Progressive", "와이파이": "Wi-Fi"}


def extra_queries(question):
    """Extra lexical queries: aliases, 'is it unsupported?' cues, and one query per asked item."""
    models = " ".join(dict.fromkeys(MODEL.findall(question.upper())))
    base = question
    for korean, latin in ALIASES.items():
        if korean in base:
            base += " " + latin
    queries = [base] if base != question else []
    if CAPABILITY.search(question):
        queries.append(f"{base} {UNSUPPORTED_CUES}")
    clauses = [c.strip() for c in re.split(r"[?？]|,\s*|\s그리고\s", question) if len(c.strip()) > 6]
    if len(clauses) > 1:
        queries.extend(f"{models} {c}" for c in clauses)
    return queries


SPEC_CUE = re.compile(r"몇|얼마|최대|범위|용량|속도|해상도|크기|무게|중량|전력|dB|mm|kg|지원|가능|수\s*있나요|써도")


def spec_chunk_positions(index):
    """Positions of the pages inside each manual's 부록 > 사양 section."""
    cached = index.get("_spec_positions")
    if cached is None:
        from .manual_tables import appendix_tables

        wanted = {(doc, page) for doc in MANUALS for table in appendix_tables(index["chunks"], doc).values() for page, _ in table}
        cached = index["_spec_positions"] = {
            i for i, chunk in enumerate(index["chunks"]) if (chunk["document_id"], chunk["pdf_page"]) in wanted
        }
    return cached


def spec_ranking(index, query, limit):
    """Lexical ranking limited to specification pages, so small table rows are not drowned by other pages."""
    allowed = spec_chunk_positions(index)
    scores = Counter()
    for term, count in terms(query).items():
        if term in index["idf"]:
            weight = (1 + math.log(count)) * index["idf"][term]
            for page, document_weight in index["postings"][term]:
                if page in allowed:
                    scores[page] += weight * document_weight
    models = {model.upper() for model in MODEL.findall(query)}
    return [page for page, _ in scores.most_common() if applicable_chunk(index["chunks"][page], models)][:limit]


def extra_candidates(index, question, pages, cap=8):
    """Add lexical hits from alias/cue/per-item queries and from the specification pages."""
    extra = []

    def take(positions):
        for position in positions:
            if position not in pages and position not in extra:
                extra.append(position)

    queries = extra_queries(question)
    for query in queries:
        take(lexical_ranking(index, query, 8 if UNSUPPORTED_CUES in query else 3))
    if SPEC_CUE.search(question):
        take(spec_ranking(index, question, 2))
        for query in queries:
            take(spec_ranking(index, query, 1))
    return extra[:cap]


def hybrid_search(question, client):
    supplement_mode = os.getenv("DH_SEARCH_SUPPLEMENT", "off")
    if supplement_mode not in {"off", "on"}:
        raise ValueError("DH_SEARCH_SUPPLEMENT must be off or on")
    index = read_index(official=True)
    vectors = index["vectors"]
    if index["embedding_model"] != EMBEDDING_MODEL or len(vectors) != len(index["chunks"]):
        raise ValueError("Invalid official embedding index. Rebuild with DH_MODE=official.")
    model, (query,) = embed(client, [question], timeout=10)
    # The API vectors are unit-normalized, so the dot product ranks by cosine similarity.
    dense = sorted(
        range(len(vectors)),
        key=lambda i: math.fsum(a * b for a, b in zip(query, vectors[i], strict=True)),
        reverse=True,
    )
    lexical = lexical_ranking(index, question, 20 if supplement_mode == "on" else 5)
    # Keep the original lexical candidates and add semantic matches for paraphrases.
    semantic = ranked_chunks(index["chunks"], question, dense, 8)
    pages = list(dict.fromkeys([*lexical[:5], *semantic]))
    pages.extend(referenced_pages(index["chunks"], pages))
    pages.extend(extra_candidates(index, question, pages))
    if supplement_mode == "on":
        from .search_supplement import supplement_pages

        pages = supplement_pages(index, question, pages, lexical)
    return search_context(index, question, pages, official=True), model


def quiet_mode_answer(text, model):
    # shortcut: extract this procedure from retrieved text; add support for other intents after Q01 validation.
    if not re.search(r"^인쇄 소음 감소\s*$", text, re.M):
        return None
    effect = re.search(r"(?:정숙|저소음) 모드를 켜면 인쇄 속도가[^.\n]+\.", text)
    if not effect:
        return None

    for group in re.finditer(rf"^{MODEL_GROUP.pattern}[ \t]*\n((?:^\d+\..*\n|^[a-z]\..*\n)+)", text + "\n", re.M):
        models, steps = group.groups()
        if model not in MODEL.findall(models):
            continue
        first_button = re.search(r"^1\. (\S+?)(?:을|를) 누릅니다", steps, re.M)
        labels = re.findall(r"^[a-z]\. \[([^\]]+)\].*선택합니다", steps, re.M)
        if first_button and labels:
            labels = [label.split("(", 1)[-1].strip(" )") for label in labels]
            route = " → ".join([first_button[1], *labels])
            return f"{model}의 제어판에서 {route} 순서로 선택하세요. 각 항목에서 OK를 누릅니다. {effect[0]}"
    return None


def mp_tray_jam_answer(text, model):
    section = re.search(
        rf"^용지가 다용도 용지함[^\n]*걸림[^\n]*\n관련 모델:[ \t]*{MODEL_GROUP.pattern}",
        text,
        re.M,
    )
    if not section or model not in MODEL.findall(section[1]):
        return None

    # shortcut: this procedure labels inter-step notices separately; handle other layouts when adding more procedures.
    steps = re.findall(
        r"^[ \t]*(\d+)\.[ \t]+(.+?)(?=^[ \t]*(?:\d+\.|(?:중요|참고|\d+)[ \t]*$)|\Z)",
        text[section.end():],
        re.M | re.S,
    )
    if [number for number, _ in steps[:2]] != ["1", "2"]:
        return None
    return "\n".join(f"{number}. {' '.join(body.split())}" for number, body in steps[:2])


def network_report_answer(text, model):
    if not re.search(r"^네트워크 구성 보고서 인쇄[ \t]*$", text, re.M):
        return None
    wait = re.search(
        r"IP 주소가\s+0\.0\.0\.0인 경우\s+(\d+\s*분(?:\s+정도)?)\s+기다렸다가\s+다시 인쇄",
        text,
    )
    if not wait:
        return None

    # shortcut: handles the numbered control-panel layout on this page; add other layouts with their own button checks.
    procedure = (
        rf"^{MODEL_GROUP.pattern}[ \t]*\n"
        r"1\. (설정)을 누릅니다\.[ \t]*\n"
        r"2\. [a▲] 또는 [b▼]를 눌러 선택합니다\.[ \t]*\n"
        r"a\. \[(보고서 인쇄)\][을를] 선택합니다\. OK[을를] 누릅니다\.[ \t]*\n"
        r"b\. \[(네트워크 구성)\][을를] 선택합니다\. OK[을를] 누릅니다\.[ \t]*\n"
        r"3\. (c|▶)[을를] 누릅니다\.[ \t]*$"
    )
    for group in re.finditer(procedure, text, re.M):
        models, settings, reports, config, print_button = group.groups()
        if model in MODEL.findall(models):
            # The right-arrow glyph is extracted as c in this button instruction.
            print_button = "▶" if print_button == "c" else print_button
            return (
                f"IP 주소가 0.0.0.0이면 {wait[1]} 기다리세요. "
                f"{model}의 제어판에서 {settings} → [{reports}] → [{config}] 순서로 이동하세요. "
                f"▲/▼로 각 항목을 선택하고 각각 OK를 누른 뒤, {print_button} 버튼을 눌러 다시 인쇄하세요."
            )
    return None


def drum_reset_answer(text, model):
    conditions = (
        r"^드럼 카운터 재설정\s*\n"
        r"드럼 유니트를 새것으로 교체하면[^\n]*드럼 카운터를 재설정해야 합니다\.\s*\n"
        r"중요\s*\n드럼 유니트를 교체하지 않을 경우 드럼 카운터를 재설정하지 마십시오\."
    )
    if not re.search(conditions, text, re.M):
        return None

    # shortcut: handles the physical-button procedure; add touchscreen layouts when supporting those models.
    # In steps 3 and 5 the up-arrow button can be extracted as a.
    procedure = (
        rf"^{MODEL_GROUP.pattern}[ \t]*\n"
        r"1\. 제품이 켜져 있는지 확인하십시오\.[ \t]*\n"
        r"2\. 제품의 커버가 닫혔는지 확인합니다\.[ \t]*\n"
        r"3\. OK 및 [a▲][을를] 동시에 누릅니다\.[ \t]*\n"
        r"4\. OK[을를] 눌러 \[(드럼)\][을를] 선택합니다\.[ \t]*\n"
        r"5\. [a▲][을를] 눌러 드럼 카운터를 재설정합니다\.[ \t]*$"
    )
    for group in re.finditer(procedure, text, re.M):
        models, label = group.groups()
        if model in MODEL.findall(models):
            return (
                "토너만 교체했다면 드럼 카운터를 재설정하지 마세요. "
                f"새 드럼을 장착했다면 {model}의 전원이 켜져 있고 커버가 닫혀 있는지 확인하세요. "
                f"OK와 ▲를 동시에 누르기 → OK로 [{label}] 선택 → ▲로 재설정 순서로 진행하세요."
            )
    return None


def a4_simplex_speed_answer(text, models):
    table = re.search(
        r"^인쇄 속도[ \t]+(\d+)[ \t]+(\d+)[ \t]+단면 인쇄[ \t]+(\d+)[ \t]+"
        r"(.+?)(?=^양면 인쇄)",
        text,
        re.M | re.S,
    )
    if not table:
        return None

    speeds = defaultdict(set)
    # shortcut: the table keeps the A4 and Letter values inside each model's bullet group.
    for row in re.finditer(
        rf"^[ \t]*•[ \t]*\({MODEL_GROUP.pattern}\)[ \t]*\n(.*?)(?=^[ \t]*•|\Z)",
        table[4],
        re.M | re.S,
    ):
        for speed in re.findall(r"^[ \t]*분당 최대\s+(\d+)\s*페이지\s*\(A4 크기\)", row[2], re.M):
            for model in MODEL.findall(row[1]):
                speeds[model].add(speed)
    if any(len(speeds[model]) != 1 for model in models):
        return None

    footnotes = dict(re.findall(r"^(\d+)[ \t]+([^\n]+)", text[table.end():], re.M))
    document_note = footnotes.get(table[1], "")
    wireless_note = footnotes.get(table[2], "")
    standard_note = footnotes.get(table[3], "")
    if "문서 종류" not in document_note or "무선 LAN" not in wireless_note or "ISO/IEC 24734" not in standard_note:
        return None

    values = ", ".join(f"{model} 최대 {next(iter(speeds[model]))}페이지/분" for model in models)
    return f"A4 단면 인쇄 기준으로 {values}입니다. {standard_note} {document_note} {wireless_note}"


def extracted_answer(question, results):
    chunk_ids = [f"{item['document_id']}#p{item['pdf_page']}" for item in results]
    models = tuple(dict.fromkeys(model.upper() for model in MODEL.findall(question)))
    extract_answer = None
    if len(models) == 1:
        if QUIET_MODE.search(question):
            extract_answer = quiet_mode_answer
        elif MP_TRAY.search(question) and PAPER_JAM.search(question):
            extract_answer = mp_tray_jam_answer
        elif NETWORK_REPORT.search(question) and ZERO_IP.search(question):
            extract_answer = network_report_answer
        elif DRUM_RESET.search(question):
            extract_answer = drum_reset_answer
        subject = models[0]
    elif (
        len(models) == 2
        and re.search(r"\bA4\b", question, re.ASCII | re.I)
        and "단면" in question
        and "속도" in question
        and re.search(r"인쇄|출력", question)
    ):
        extract_answer = a4_simplex_speed_answer
        subject = models

    if extract_answer:
        for item in results:
            response = extract_answer(item["text"], subject)
            if response:
                return {
                    "answer": response,
                    "evidence": [{"document_id": item["document_id"], "pdf_page": item["pdf_page"]}],
                    "abstained": False,
                    "retrieved_chunk_ids": chunk_ids,
                }
    return {
        "answer": ABSTENTION,
        "evidence": [],
        "abstained": True,
        "retrieved_chunk_ids": chunk_ids,
    }


def answer(question):
    if official_mode():
        client = openai_client()
        results, embedding_model = hybrid_search(question, client)
        draft = extracted_answer(question, results)
        if manual_table_mode() == "rows":
            from .manual_rows import generation_grounding

            from .manual_rows import capacity_answer, missing_item, specification_answer, verify_values

            grounding = generation_grounding(question, results, read_row_index())
            result = generate(client, question, results, draft, embedding_model, grounding=grounding)
            if phone := phone_scope_answer(question, results):
                return {**result, **phone}
            if spec := capacity_answer(question, grounding) or specification_answer(question, grounding):
                return {**result, **spec}
            if missing_item(question, read_row_index()):
                return {**result, "answer": ABSTENTION, "evidence": [], "abstained": True, "verification": "item_absent"}
            return verify_values(result, question, grounding, read_row_index())
        return generate(client, question, results, draft, embedding_model)

    pages = search(question)
    result = extracted_answer(question, pages)
    if phone := phone_scope_answer(question, pages):
        result.update(phone)
    if manual_table_mode() == "rows" and not result["abstained"]:
        from .manual_rows import generation_grounding

        grounding = generation_grounding(question, pages, read_row_index())
        sources = grounding["source_models"]
        supported = {model for citation in result["evidence"]
                     for model in sources[f"{citation['document_id']}#p{citation['pdf_page']}"]}
        if set(grounding["requested_models"]) - supported:
            result.update(answer=ABSTENTION, evidence=[], abstained=True)
    result["usage"] = {
        "model": None,
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "embedding_model": None,
        "cache_hit": False,
    }
    return result
