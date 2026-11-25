"""Identify independent questions without splitting model lists or conditions."""

import re


# A question ending can also introduce another request in the same sentence.
# Require an interrogative in that clause; punctuation and conjunctions alone
# also occur in ordinary comparisons, conditions and lists.
QUESTION_END = re.compile(
    r"[?？]|(?:이고|이며|는지|인지|(?<=얼마)고)(?=,?\s)|"
    r"(?:나요|니까|까요|인가요|인가)(?=[.!。\n]|\s)"
)
ASK = re.compile(
    r"몇\s*|얼마|어느|어떤|어떻게|무엇|어디|언제|누구|왜\s|"
    r"(?:나요|습니까|까요|가요|인가|되는지|있는지|하는지|할지|되는가|하는가)\s*$"
)
INTRO = re.compile(r"^(?:그리고|또한|아울러|그(?:리고)?\s*다음으로)\s+")
COMPARISON = re.compile(r"\b(?:vs\.?|versus)\b|비교|각각|차이|어느\s*(?:쪽|모델)|중\s*어느|서로", re.I)
SERIES = re.compile(r"(?:이|해당|같은)\s*(?:제품군|시리즈|계열)")


def identify_items(question, model_pattern):
    start = 0
    parts = []
    for ending in QUESTION_END.finditer(question):
        body = question[start:ending.start()].strip(" .。!?？,\n")
        marker = ending[0]
        if marker in {"?", "？"}:
            parts.append(body)
        elif marker in {"나요", "니까", "까요", "인가요", "인가"}:
            parts.append(body + marker)
        elif ASK.search(body):
            parts.append(body)
        else:
            continue
        start = ending.end()

    tail = INTRO.sub("", question[start:].strip(" .。!?？,\n"))
    if tail:
        if not ASK.search(tail):
            return ()
        parts.append(tail)
    if len(parts) != 2:
        return ()
    items = [INTRO.sub("", part.strip(" .。!?？,\n")) for part in parts]
    if not all(ASK.search(item) for item in items):
        return ()
    # A context-free alternative such as “아니면 DCP-T830DW인가요?” is part
    # of the first request and must keep the full comparison together.
    if re.match(r"^(?:아니면|혹은|또는)\s", items[1]):
        return ()
    for i, item in enumerate(items):
        own = model_pattern.findall(item)
        inherited = list(dict.fromkeys(model_pattern.findall(" ".join(items[:i]).upper())))
        if not own and inherited and not SERIES.search(item):
            if len(inherited) == 1 or COMPARISON.search(item):
                items[i] = f"{' / '.join(inherited)}: {item}"
    return tuple(items)
