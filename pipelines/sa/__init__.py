import gzip
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from time import monotonic

from .generation import (
    DEFAULT_MODEL, LENGTH_MESSAGE, REQUEST_BUDGET, generate, local_settings,
    require_official_models, response_usage,
)
from .rerank import CANDIDATE_LIMIT, EVIDENCE_LIMIT, select_pages
from .retrieval import (
    PROCEDURE_QUERY, SPEC_QUERY, bm25_ranking, bm25_weights, model_priority,
    models_in, page_sections, search_query, terms, tfidf_ranking,
)


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MANUALS = {
    "MAN-INKJET-CVT830": "8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287",
    "MAN-LASER-CVL2508": "b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280",
}
LEGACY_BUTTON_TEXT = re.compile(r"(?<![\w-])[abc](?=\s*(?:[을를]|또는))")
BUTTON_CMAP_RANGE = re.compile(rb"1\s+beginbfrange\s*<61>\s*<64>\s*<0061>\s*endbfrange")
BUTTON_CMAP_FIX = b"4 beginbfchar\n<61><25B2>\n<62><25BC>\n<63><25B6>\n<64><0064>\nendbfchar"


def extract_page_text(page):
    from pypdf.generic import DecodedStreamObject, NameObject

    resources = page.get("/Resources")
    fonts = resources.get_object().get("/Font") if resources is not None else None
    if fonts is not None:
        for reference in fonts.get_object().values():
            font = reference.get_object()
            cmap = font.get("/ToUnicode")
            if not font.get("/BaseFont", "").endswith("+BSymbolFont") or cmap is None:
                continue
            # In both official PDFs this font renders a, b, c as ▲, ▼, ▶.
            # Repair only the verified mapping. Ordinary letters keep their meaning.
            original = cmap.get_object().get_data()
            corrected, count = BUTTON_CMAP_RANGE.subn(BUTTON_CMAP_FIX, original)
            if count:
                stream = DecodedStreamObject()
                stream.set_data(corrected)
                font[NameObject("/ToUnicode")] = stream

    return (page.extract_text() or "").strip()


def build_index(data_dir):
    from pypdf import PdfReader

    paths = {doc: data_dir / f"{doc}.pdf" for doc in MANUALS}
    for doc, path in paths.items():
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != MANUALS[doc]:
            raise ValueError(f"{path.name}: SHA-256 differs from BROTHER10-PUBLIC-v1")

    chunks = []
    # shortcut: a page is the initial chunk; split procedures and preserve cross-page table notes when expanding beyond Q01.
    for doc, path in paths.items():
        for page_number, page in enumerate(PdfReader(path).pages, 1):
            body = extract_page_text(page)
            if body:
                chunks.append({
                    "document_id": doc,
                    "pdf_page": page_number,
                    "text": body,
                    "button_glyphs_fixed": True,
                })

    for chunk, section in zip(chunks, page_sections(chunks)):
        chunk["section_path"] = section

    counts = [terms(chunk["text"]) for chunk in chunks]
    frequency = Counter(term for vector in counts for term in vector)
    idf = {term: math.log((len(chunks) + 1) / (df + 1)) + 1 for term, df in frequency.items()}
    norms = [math.sqrt(sum(((1 + math.log(count)) * idf[t]) ** 2 for t, count in v.items())) for v in counts]
    postings = defaultdict(list)
    for i, vector in enumerate(counts):
        for term, count in vector.items():
            weight = (1 + math.log(count)) * idf[term] / norms[i]
            postings[term].append([i, round(weight, 7)])

    path = data_dir / ".indexes" / "sa" / "pages.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    # A failed build leaves the previous index available to readers.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
    try:
        with gzip.open(pending, "wt", encoding="utf-8") as stream:
            json.dump({"chunks": chunks, "idf": idf, "postings": postings}, stream, ensure_ascii=False, separators=(",", ":"))
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    load_index.cache_clear()
    load_bm25.cache_clear()
    load_spec_pages.cache_clear()
    print(f"sa: indexed {len(chunks)} PDF pages in {path}")


@lru_cache(maxsize=1)
def load_index(path, _modified_ns):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


@lru_cache(maxsize=1)
def load_bm25(path, modified_ns):
    chunks = load_index(path, modified_ns)["chunks"]
    return bm25_weights(chunks), [models_in(chunk["text"]) for chunk in chunks]


@lru_cache(maxsize=1)
def load_spec_pages(path, modified_ns):
    chunks = load_index(path, modified_ns)["chunks"]
    paths = [chunk["section_path"] for chunk in chunks] if "section_path" in chunks[0] else page_sections(chunks)
    return tuple(page for page, section in enumerate(paths) if "사양" in section)


def index_location():
    path = DATA_DIR / ".indexes" / "sa" / "pages.json.gz"
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Run python main.py --pipeline sa --build first.")
    return path, path.stat().st_mtime_ns


def prepare_server():
    settings = local_settings()
    require_official_models(settings)
    load_bm25(*index_location())
    if search_flag(settings, "SA_SPEC_BOOST"):
        load_spec_pages(*index_location())
    search_flag(settings, "SA_LLM_RERANK")


def search_flag(settings, name):
    value = os.environ.get(name, settings.get(name, "0")).strip()
    if value not in {"0", "1"}:
        raise ValueError(f"{name} must be 0 or 1")
    return value == "1"


def search(question, *, retriever=None, spec_boost=False, limit=EVIDENCE_LIMIT):
    if retriever is None:
        retriever = os.environ.get("SA_RETRIEVER") or local_settings().get("SA_RETRIEVER") or "bm25"
    retriever = retriever.strip().lower()
    if retriever not in {"tfidf", "bm25"}:
        raise ValueError("SA_RETRIEVER must be tfidf or bm25")
    if retriever == "tfidf" and spec_boost:
        raise ValueError("SA_SPEC_BOOST requires BM25")

    path, modified_ns = index_location()
    index = load_index(path, modified_ns)
    query_terms = terms(search_query(question))
    if retriever == "tfidf":
        ranking = tfidf_ranking(index, query_terms)
    else:
        postings, page_models = load_bm25(path, modified_ns)
        spec_pages = ()
        if spec_boost and SPEC_QUERY.search(question) and not PROCEDURE_QUERY.search(question):
            spec_pages = load_spec_pages(path, modified_ns)
        ranking = model_priority(
            bm25_ranking(postings, query_terms, spec_pages=spec_pages), models_in(question), page_models,
        )
    return [index["chunks"][page] for page in ranking[:limit]]


def generation_context(results):
    readers = {}
    context = {}
    for item in results:
        document_id = item["document_id"]
        pdf_page = item["pdf_page"]
        chunk_id = f"{document_id}#p{pdf_page}"
        body = item["text"]
        if not item.get("button_glyphs_fixed") and LEGACY_BUTTON_TEXT.search(body):
            # Older page indexes still work. Re-read only selected pages with
            # possible button corruption, without changing their search ranks.
            if document_id not in readers:
                from pypdf import PdfReader

                readers[document_id] = PdfReader(DATA_DIR / f"{document_id}.pdf")
            body = extract_page_text(readers[document_id].pages[pdf_page - 1]) or body
        context[chunk_id] = {"document_id": document_id, "pdf_page": pdf_page, "text": body}
    return context


def answer(question, *, model_override=None, on_usage=None, retriever=None, spec_boost=None, llm_rerank=None):
    deadline = monotonic() + REQUEST_BUDGET
    settings = local_settings()
    require_official_models(settings, model_override)
    if spec_boost is None:
        spec_boost = search_flag(settings, "SA_SPEC_BOOST")
    if llm_rerank is None:
        llm_rerank = search_flag(settings, "SA_LLM_RERANK")
    retriever = retriever or os.environ.get("SA_RETRIEVER") or settings.get("SA_RETRIEVER") or "bm25"
    if llm_rerank and retriever.strip().lower() != "bm25":
        raise ValueError("SA_LLM_RERANK requires BM25")
    results = search(
        question, retriever=retriever, spec_boost=spec_boost,
        limit=CANDIDATE_LIMIT if llm_rerank else EVIDENCE_LIMIT,
    )
    rerank_input = 0
    rerank_output = 0

    def record_rerank_usage(usage, model):
        nonlocal rerank_input, rerank_output
        rerank_input += usage["prompt_tokens"]
        rerank_output += usage["completion_tokens"]
        if on_usage is not None:
            on_usage(usage, model)

    if llm_rerank:
        results, _ = select_pages(question, results, deadline=deadline, on_usage=record_rerank_usage)
    result = answer_from_results(
        question, results, model_override=model_override, on_usage=on_usage, deadline=deadline,
    )
    usage = result["usage"]
    result["usage"] = response_usage(
        usage["model"], usage["input_tokens"] + rerank_input, usage["output_tokens"] + rerank_output,
    )
    return result


def answer_from_results(question, results, *, model_override=None, on_usage=None, deadline=None):
    if deadline is None:
        deadline = monotonic() + REQUEST_BUDGET
    context = generation_context(results)
    abstention = {
        "answer": "검색된 설명서에서 이 질문에 답할 근거를 확인하지 못했습니다.",
        "evidence": [],
        "abstained": True,
        "retrieved_chunk_ids": list(context),
        "usage": response_usage(DEFAULT_MODEL, 0, 0),
    }
    if not context:
        require_official_models(local_settings(), model_override)
        return abstention

    response = generate(question, context, model_override=model_override, on_usage=on_usage, deadline=deadline)
    abstention["usage"] = response["usage"]
    if response["answer"] == LENGTH_MESSAGE:
        abstention["answer"] = LENGTH_MESSAGE
    citations = list(dict.fromkeys(response["citation_ids"]))
    if response["abstained"] or not citations or any(citation not in context for citation in citations):
        return abstention

    return {
        "answer": response["answer"].strip(),
        "evidence": [
            {"document_id": context[citation]["document_id"], "pdf_page": context[citation]["pdf_page"]}
            for citation in citations
        ],
        "abstained": False,
        "retrieved_chunk_ids": list(context),
        "usage": response["usage"],
    }


# The shared launcher imports the selected pipeline immediately before starting
# Uvicorn. Warm retrieval on that path, while keeping the build command usable.
if "--serve" in sys.argv[1:] and Path(sys.argv[0]).resolve() == DATA_DIR.parent / "main.py":
    try:
        prepare_server()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
