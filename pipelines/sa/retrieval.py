"""Lexical rankings and model-aware page ordering for the SA pipeline."""

import math
import re
from collections import Counter, defaultdict


MODEL = re.compile(r"\b(?:DCP|MFC|HL)-[A-Z0-9]+\b", re.ASCII | re.I)
QUIET_MODE = re.compile(r"인쇄\s*소음|(?:정숙|저소음)\s*모드|quiet\s*mode", re.I)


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


def bm25_ranking(postings, query_terms):
    scores = Counter()
    for term in query_terms:
        for page, weight in postings.get(term, ()):
            scores[page] += weight
    return [page for page, _ in scores.most_common()]


def model_priority(ranking, query_models, page_models):
    return sorted(ranking, key=lambda page: not query_models.intersection(page_models[page]))
