"""retrieve.question_models() on the questions whose answers get the out-of-scope note (11/27)."""
from pipelines.jb import retrieve as rt

QUESTIONS = {
    "R2-E08": "DCP-T830DW와 비슷한 DCP-T835DW를 혼동하지 않도록 확인합니다. DCP-T830DW의 USB 포트는 제품 바깥인가요, 안쪽인가요?",
    "R2-E14": "DCP-T530DW와 이름이 비슷한 DCP-T535DW도 같은 용지 급지 그룹에 표시됩니다. ...",
    "R2-E26": "DCP-T730DW와 비슷한 DCP-T735DW도 같은 제어판 그룹에 나오는데, ...",
    "R2-E27": "한국에서 MFC-L2805DW와 이름이 가까운 MFC-L2800DW의 보급형 토너 수명이 다를 수 있습니다. ...",
    "JB-BRO-25": "... MFC-T930DW의 그룹 다이얼 한도는 얼마인가요? 원본 표의 공용 열 제목에 MFC-T935DW도 보이는데, ...",
}

for qid, q in QUESTIONS.items():
    targets, others = rt.question_models(q)
    print(qid, "targets=", sorted(targets), "others=", sorted(others), "unknown=", sorted(rt.question_unknown_models(q)))
