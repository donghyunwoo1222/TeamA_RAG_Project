"""Lexical rankings and model-aware page ordering for the SA pipeline."""

import math
import re
from collections import Counter, defaultdict


MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)
BREADCRUMB = re.compile(r"^Home\s*>\s*(.+)$", re.I)
SPEC_QUERY = re.compile(
    r"사양|유형|방식|인쇄\s*방법|전력|소비\s*전기|무게|중량|크기|치수|온도|습도|"
    r"길이|너비|해상도|메모리|용량|속도|유선|이더넷|인터페이스|(?a:\b(?:LAN|USB)\b)|지원",
    re.I,
)
PROCEDURE_QUERY = re.compile(r"어디에서\s*설정|어떻게\s*(?:설정|켜|꺼|재설정|연결)|단계|순서|오류")
SPEC_BOOST = 1.75


def page_sections(chunks):
    """Carry the last top-of-page breadcrumb within each PDF."""
    sections = {}
    paths = []
    for chunk in chunks:
        document = chunk["document_id"]
        first_line = chunk["text"].split("\n", 1)[0].strip()
        match = BREADCRUMB.match(first_line)
        if match:
            sections[document] = tuple(part.strip() for part in match[1].split(">"))
        paths.append(sections.get(document, ()))
    return paths


def terms(text):
    models = [model.upper() for model in MODEL.findall(text)]
    counts = Counter(models)
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", text.lower()):
        counts[word] += 1
        if len(word) > 2 and "가" <= word[0] <= "힣":
            counts.update(word[i : i + 2] for i in range(len(word) - 1))
    return counts


def models_in(text):
    return {match.upper() for match in MODEL.findall(text)}


def search_query(question):
    if QUIET_MODE.search(question):
        return question + " 인쇄 소음 감소 정숙 모드 저소음 모드 인쇄 속도 설정"
    return question


def tfidf_ranking(index, query_terms):
    # Match the production scorer and its tie ordering, then retain the full ranking.
    scores = Counter()
    for term, count in query_terms.items():
        if term in index["idf"]:
            weight = (1 + math.log(count)) * index["idf"][term]
            for page, document_weight in index["postings"][term]:
                scores[page] += weight * document_weight
    return [page for page, _ in scores.most_common()]


def bm25_weights(chunks):
    counts = [terms(chunk["text"]) for chunk in chunks]
    lengths = [sum(vector.values()) for vector in counts]
    average_length = sum(lengths) / len(lengths)
    frequencies = Counter(term for vector in counts for term in vector)
    postings = defaultdict(list)
    k1, b = 1.2, 0.75
    for page, (vector, length) in enumerate(zip(counts, lengths)):
        length_factor = k1 * (1 - b + b * length / average_length)
        for term, count in vector.items():
            df = frequencies[term]
            idf = math.log1p((len(chunks) - df + 0.5) / (df + 0.5))
            weight = idf * (count * (k1 + 1)) / (count + length_factor)
            postings[term].append((page, weight))
    return postings


def bm25_ranking(postings, query_terms, *, spec_pages=()):
    scores = Counter()
    for term in query_terms:
        for page, weight in postings.get(term, ()):
            scores[page] += weight
    for page in spec_pages:
        if page in scores:
            scores[page] *= SPEC_BOOST
    return [page for page, _ in scores.most_common()]


def model_priority(ranking, query_models, page_models):
    return sorted(ranking, key=lambda page: not query_models.intersection(page_models[page]))
