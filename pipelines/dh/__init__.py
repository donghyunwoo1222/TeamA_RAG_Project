import gzip
import hashlib
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[2] / "data"
MANUALS = {
    "MAN-INKJET-CVT830": "8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287",
    "MAN-LASER-CVL2508": "b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280",
}
MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
MODEL_GROUP = re.compile(r"((?:DCP|MFC|HL)-[A-Z0-9]+(?:/\s*(?:DCP|MFC|HL)-[A-Z0-9]+)*)")
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)


def terms(text):
    models = [model.upper() for model in MODEL.findall(text)]
    counts = Counter(models)
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        counts[word] += 1
        if len(word) > 2 and "가" <= word[0] <= "힣":
            counts.update(word[i : i + 2] for i in range(len(word) - 1))
    return counts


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
            body = (page.extract_text() or "").strip()
            if body:
                chunks.append({"document_id": doc, "pdf_page": page_number, "text": body})

    counts = [terms(chunk["text"]) for chunk in chunks]
    frequency = Counter(term for vector in counts for term in vector)
    idf = {term: math.log((len(chunks) + 1) / (df + 1)) + 1 for term, df in frequency.items()}
    norms = [math.sqrt(sum(((1 + math.log(count)) * idf[t]) ** 2 for t, count in v.items())) for v in counts]
    postings = defaultdict(list)
    for i, vector in enumerate(counts):
        for term, count in vector.items():
            weight = (1 + math.log(count)) * idf[term] / norms[i]
            postings[term].append([i, round(weight, 7)])

    path = data_dir / ".indexes" / "dh" / "pages.json.gz"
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
    print(f"dh: indexed {len(chunks)} PDF pages in {path}")


@lru_cache(maxsize=1)
def load_index(path, _modified_ns):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def search(question):
    path = DATA_DIR / ".indexes" / "dh" / "pages.json.gz"
    if not path.is_file():
        raise FileNotFoundError(f"{path} missing. Run python main.py --pipeline dh --build first.")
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


def answer(question):
    results = search(question)
    chunk_ids = [f"{item['document_id']}#p{item['pdf_page']}" for item in results]
    models = {model.upper() for model in MODEL.findall(question)}
    if len(models) == 1 and QUIET_MODE.search(question):
        model = next(iter(models))
        for item in results:
            response = quiet_mode_answer(item["text"], model)
            if response:
                return {
                    "answer": response,
                    "evidence": [{"document_id": item["document_id"], "pdf_page": item["pdf_page"]}],
                    "abstained": False,
                    "retrieved_chunk_ids": chunk_ids,
                }
    return {
        "answer": "검색된 설명서에서 이 질문에 답할 근거를 확인하지 못했습니다.",
        "evidence": [],
        "abstained": True,
        "retrieved_chunk_ids": chunk_ids,
    }
