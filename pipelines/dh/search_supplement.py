"""Optional local page selection within the official hybrid's context budget."""

import re
from collections import defaultdict

from . import MODEL


WORD = re.compile(r"[가-힣]+|[a-zA-Z]+|\d+(?:\.\d+)?")
SUFFIX = re.compile(
    r"(?<=[가-힣]{2})(?:인가요|하나요|하세요|합니다|했나요|에서|에게|으로|처럼|까지|보다|만큼|할|한|하는|해야|[을를은는의이가와과로])$"
)
STOP = set("""
각 같은 각각 알려 주세요 알려주세요 얼마나 어떻게 어느 어떤 무엇 몇 있나요 없나요 설명서 제품 해당 경우 때 이후
사용할 사용할수 사용할지 사용할까요 수 할 해야 됩니다 되나요 가능한 후 뒤 먼저 나중 모델 질문 그리고 또한 모두
중 차이 알려주세요 확인할 필요한 사용하는 제품설명서 나오나요 달라지나요
""".split())
RECEIVED_FAX = re.compile(r"(?:수신(?:한|된)?|받은)\s*팩스")
TIME_PRINT = re.compile(r"(?:날짜|시각|시간|일시)(?:을|를)?\s*(?:찍|인쇄)")
FAX_STAMP_TERMS = ("팩스 수신 스탬프 설정", "수신 날짜 및 시간을 인쇄하도록")


def tokens(text):
    words = (SUFFIX.sub("", word.lower()) for word in WORD.findall(MODEL.sub(" ", text)))
    return tuple(word for word in words if word not in STOP and (len(word) > 1 or word.isascii()))


def grams(words):
    return {words[i:i + size] for size in (2, 3) for i in range(len(words) - size + 1)}


def manual_aliases(question):
    for clause in re.split(r"[.!?\n,;]", question):
        if RECEIVED_FAX.search(clause) and TIME_PRINT.search(clause):
            return FAX_STAMP_TERMS
    return ()


def supplement_pages(index, question, original, lexical):
    pool = list(dict.fromkeys([*original, *lexical]))
    if len(pool) == len(original):
        return original

    words = tokens(question)
    terms = set(words)
    phrases = grams(words)
    for alias in manual_aliases(question):
        alias_words = tokens(alias)
        terms.update(alias_words)
        phrases.update(grams(alias_words))
    weights = {word: max(.7, min(1.6, index["idf"].get(word, 1) / 3.5)) for word in terms}

    def topic_match(text):
        words = tokens(text)
        return (
            sum(weights[word] for word in terms & set(words))
            + sum(len(phrase) - 1 for phrase in phrases & grams(words)) * 1.35
        )

    models = list(dict.fromkeys(MODEL.findall(question.upper())))
    chunks = index["chunks"]
    models_by_doc = defaultdict(set)
    if models:
        for chunk in chunks:
            mentioned = set(MODEL.findall(chunk["text"].upper()))
            models_by_doc[chunk["document_id"]].update(mentioned.intersection(models))

    scores = {}
    applies_to = {}
    for position, page in enumerate(pool):
        chunk = chunks[page]
        lines = [line.strip() for line in chunk["text"].splitlines() if line.strip()]
        headings = []
        for line in lines:
            if line.startswith("Home >"):
                headings.append(line.rsplit(">", 1)[-1])
            elif len(line) <= 55 and not line.endswith((".", "?", "!", "습니다", "세요")):
                headings.append(line)
        title_match = max((topic_match(line) for line in headings), default=0)
        regions = []
        for start in range(len(lines)):
            block = " ".join(lines[start:start + 4])
            regions.append((topic_match(block), set(MODEL.findall(block.upper()))))
        best_topic = max((direct for direct, _ in regions), default=0)
        compatible = {}
        for model in models:
            if model not in models_by_doc[chunk["document_id"]]:
                continue
            direct = max((
                match + (1.0 if model in mentioned else 0)
                for match, mentioned in regions
                if match > 0 and (not mentioned or model in mentioned)
            ), default=0)
            if direct >= 2:
                compatible[model] = direct
        applies_to[page] = compatible.keys()
        base = 2.0 / (1 + .12 * position)
        if compatible:
            scores[page] = max(compatible.values()) + .35 * title_match + base
        else:
            scores[page] = best_topic + .35 * title_match + base - (3 if models else 0)

    ranked = sorted(pool, key=scores.__getitem__, reverse=True)
    if len(models) == 2 and all(any(model in matches for matches in applies_to.values()) for model in models):
        covered = dict.fromkeys(models, 0)
        prioritized = []
        # Reserve up to two slots per model, including evidence shared by both models.
        for page in ranked:
            if any(covered[model] < 2 for model in applies_to[page]):
                prioritized.append(page)
                for model in applies_to[page]:
                    covered[model] += 1
            if all(count >= 2 for count in covered.values()):
                break
        ranked = prioritized + [page for page in ranked if page not in prioritized]

    budget = len(original)
    existing = set(original)
    added = [page for page in ranked[:budget] if page not in existing][:2]
    if not added:
        return original
    selected = existing.union(added)
    return [page for page in ranked if page in selected][:budget]
