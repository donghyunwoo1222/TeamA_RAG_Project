import gzip
import hashlib
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from .generation import generate


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MANUALS = {
    "MAN-INKJET-CVT830": "8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287",
    "MAN-LASER-CVL2508": "b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280",
}
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)
LEGACY_BUTTON_TEXT = re.compile(r"(?<![\w-])[abc](?=\s*(?:[을를]|또는))")
BUTTON_CMAP_RANGE = re.compile(rb"1\s+beginbfrange\s*<61>\s*<64>\s*<0061>\s*endbfrange")
BUTTON_CMAP_FIX = b"4 beginbfchar\n<61><25B2>\n<62><25BC>\n<63><25B6>\n<64><0064>\nendbfchar"


def terms(text):
    models = [model.upper() for model in MODEL.findall(text)]
    counts = Counter(models)
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        counts[word] += 1
        if len(word) > 2 and "가" <= word[0] <= "힣":
            counts.update(word[i : i + 2] for i in range(len(word) - 1))
    return counts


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
    print(f"sa: indexed {len(chunks)} PDF pages in {path}")


@lru_cache(maxsize=1)
def load_index(path, _modified_ns):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def search(question):
    path = DATA_DIR / ".indexes" / "sa" / "pages.json.gz"
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Run python main.py --pipeline sa --build first.")
    index = load_index(path, path.stat().st_mtime_ns)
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
    return [index["chunks"][page] for page, _ in scores.most_common(5)]


def generation_context(results):
    from pypdf import PdfReader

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
                readers[document_id] = PdfReader(DATA_DIR / f"{document_id}.pdf")
            body = extract_page_text(readers[document_id].pages[pdf_page - 1]) or body
        context[chunk_id] = {"document_id": document_id, "pdf_page": pdf_page, "text": body}
    return context


def answer(question, *, model_override=None, on_usage=None):
    return answer_from_results(question, search(question), model_override=model_override, on_usage=on_usage)


def answer_from_results(question, results, *, model_override=None, on_usage=None):
    context = generation_context(results)
    abstention = {
        "answer": "검색된 설명서에서 이 질문에 답할 근거를 확인하지 못했습니다.",
        "evidence": [],
        "abstained": True,
        "retrieved_chunk_ids": list(context),
    }
    if not context:
        return abstention

    response = generate(question, context, model_override=model_override, on_usage=on_usage)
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
    }
