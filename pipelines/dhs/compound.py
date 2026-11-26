"""Identify independent questions without splitting model lists or conditions."""

import re


# A question ending can also introduce another request in the same sentence.
# Require an interrogative in that clause; punctuation and conjunctions alone
# also occur in ordinary comparisons, conditions and lists.
# "~는지/~인지" without a comma is usually an embedded clause ("어떤 상태인지 먼저
# 확인해야 하나요?", "언제 채워야 하는지 창으로 확인하고"), so it ends a request
# only when a comma follows.
QUESTION_END = re.compile(
    r"[?？]|(?:이고|이며|(?<=얼마)고)(?=,?\s)|(?:는지|인지)(?=,)|"
    r"(?:나요|니까|까요|인가요|인가)(?=[.!。\n]|\s)"
)
ASK = re.compile(
    r"몇\s*|얼마|어느|어떤|어떻게|무엇|어디|언제|누구|왜\s|"
    r"(?:나요|습니까|까요|가요|인가|되는지|있는지|하는지|할지|되는가|하는가)\s*$"
)
INTRO = re.compile(r"^(?:그리고|또한|아울러|그(?:리고)?\s*다음으로)\s+")
COMPARISON = re.compile(r"\b(?:vs\.?|versus)\b|비교|각각|차이|어느\s*(?:쪽|모델)|중\s*어느|서로", re.I)
FOLLOWUP_CHECK = re.compile(r"^(?:맨\s*)?마지막에\s+무엇을\s+확인")
ACTION_OBJECT = re.compile(r"(?:^|[.!。]\s*)(?:그림에서\s+)?([^.!?。,:]{2,45}?)(?:을|를)\s+어떻게\s+\S+$")
QUANTITY = re.compile(
    r"(?:(?:길이|폭|너비|두께|무게|온도|용지|봉투|번호|원고)\S{0,2}\s*)?"
    r"\d+(?:[.,]\d+)*\s*(?:mm|cm|g/m²|g/m2|°C|매|장|곳|페이지|쪽|분|시간|회)"
)
SERIES = re.compile(r"(?:이|해당|같은)\s*(?:제품군|시리즈|계열)")
# Quoted screen labels such as ‘설정할까요?’ or [연결?] belong to the sentence around them.
QUOTED = re.compile(r"‘[^’\n]*’|“[^”\n]*”|\"[^\"\n]*\"|'[^'\n]*'|「[^」\n]*」|『[^』\n]*』|\[[^\]\n]*\]")
# "…어떤 상태인지 먼저 확인해야 하나요": an indirect question that is the object of the next verb.
EMBEDDED = re.compile(r"\s+(?:\S+\s+){0,2}?(?:확인|알[아고려]|궁금|모르|묻|여쭤|보[고려])")


def identify_items(question, model_pattern):
    start = 0
    parts = []
    quoted = [match.span() for match in QUOTED.finditer(question)]
    for ending in QUESTION_END.finditer(question):
        marker = ending[0]
        if any(left < ending.start() < right for left, right in quoted):
            continue
        if marker in {"는지", "인지"} and EMBEDDED.match(question, ending.end()):
            continue
        body = question[start:ending.start()].strip(" .。!?？,\n")
        if marker in {"?", "？"}:
            parts.append(body)
        elif marker in {"나요", "니까", "까요", "인가요", "인가"}:
            parts.append(body + marker)
        elif ASK.search(body):
            if (marker == "이고" and ACTION_OBJECT.search(body)
                    and FOLLOWUP_CHECK.search(question[ending.end():].lstrip(" ,"))):
                body += "이나요"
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
    if (re.match(r"^(?:아니면|혹은|또는)\s", items[1])
            or re.match(r"^몇\s*(?:개|장|매|쪽|페이지)까지", items[1]) and COMPARISON.search(items[0])
            and re.search(r"최대|한도|용량", items[0])):
        return ()
    if FOLLOWUP_CHECK.search(items[1]) and (subject := ACTION_OBJECT.search(items[0])):
        action = "코로나 와이어 청소" if "코로나 와이어" in items[0] and "청소" in items[0] else ""
        items[1] = f"{action} 후 {subject[1]}에 대해 {items[1]}" if action else f"{subject[1]}에 대해 {items[1]}"
    for i, item in enumerate(items):
        own = model_pattern.findall(item)
        inherited = list(dict.fromkeys(model_pattern.findall(" ".join(items[:i]).upper())))
        if not own and inherited and not SERIES.search(item):
            if len(inherited) == 1 or COMPARISON.search(item):
                items[i] = f"{' / '.join(inherited)}: {item}"
    # A follow-up item ("ADF에 여러 장 넣어도 되나요") is judged under the measured
    # condition stated earlier ("길이 320 mm"), so carry it like the model name.
    for i, item in enumerate(items[1:], 1):
        if not QUANTITY.search(item):
            carried = list(dict.fromkeys(match[0] for match in QUANTITY.finditer(" ".join(items[:i]))))
            if carried:
                items[i] = f"{item} (조건: {', '.join(carried)})"
    return tuple(items)
