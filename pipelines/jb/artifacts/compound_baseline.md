# jb 복합 질문 Step 1: 질문셋과 기준선

2026-11-25 · 브랜치 `jb/pipeline-dev` · 작업 목록: [docs/jb-compound-question-tasks.md](../../../docs/jb-compound-question-tasks.md) Step 1

비공개 규칙에 따라 이 문서에는 1일차·Portal 질문 문장을 쓰지 않고 id만 적습니다. 새로 만든 문항(NEW-xx)도 id만 적습니다.

## 1. 만든 것

| 파일 | 내용 |
| --- | --- |
| `artifacts/compound_sets.py` | 두 질문셋을 만드는 스크립트. 질문 문장은 원본(Portal 검토 표, 정답 키)에서 읽고, gold·answer_hint·items와 쪽마다 확인할 근거 문구(anchor)만 스크립트에 둡니다. `--check`로 gold 쪽을 PDF 원문과 대조합니다. |
| `artifacts/portal31.jsonl` | portal-01~31: `id, question, answerable(28~31 false), gold, answer_hint` (복합 문항에는 `type`도 있음) |
| `artifacts/compound_eval.jsonl` | 복합 질문 32개: 같은 필드에 `type, source, items[{ask, gold, hint}]`를 더함. id는 다른 셋과 겹치지 않게 `cmp-` 접두어를 붙임(예: `cmp-portal-16`, `cmp-D1-02`, `cmp-NEW-01`) |
| `artifacts/compound_metrics.py` | 항목 적중률·항목 답변률 계산(실행 결과와 retrieval 로그만 읽음) |
| `artifacts/compound_pdf_find.py` | PDF 쪽 원문 조회·검색 도구(읽기 전용) |
| `artifacts/stage4_eval.py` | `--item-judge` 옵션을 추가함(아래 3절). 옵션을 켜지 않으면 동작은 그대로입니다. |

두 jsonl에는 비공개 질문 문장이 들어 있어 Git에서 제외합니다. 필요하면 `compound_sets.py`로 다시 만듭니다. `.gitignore`에는 스크립트 4개와 이 md만 예외로 추가했습니다.

## 2. 질문셋 구성

| 출처 | 문항 | 두 항목 | 두 모델 | 세 항목 이상 | 하위 항목 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Portal (16, 17, 18, 20, 26, 27) | 6 | 3 (20, 26, 27) | 3 (16, 17, 18) | 0 | 12 |
| 정답 키 (D1-02·06·08·11·17·19·22·25·29·30, DEV-06·07·08) | 13 | 5 (D1-06·08·17·30, DEV-08) | 8 (D1-02·11·19·22·25·29, DEV-06·07) | 0 | 26 |
| 새 문항 (NEW-01~13) | 13 | 9 | 2 (NEW-08·09) | 2 (NEW-10·13) | 28 |
| **compound_eval 합계** | **32** | **17** | **13** | **2** | **66** |

- 새 문항 13개 가운데 11개는 두 항목의 근거가 서로 다른 쪽에 있습니다(설명서 쪽끼리, 또는 QSG 쪽과 설명서 쪽). NEW-08·09는 같은 쪽 안에서 모델별 행·절차가 갈리는 두 모델 문항입니다. QSG를 쓰는 문항은 NEW-11(QSG 잉크젯 p.2)과 NEW-12(QSG 잉크젯 p.1)입니다.
- 유형 분류: "두 모델"은 모델마다 같은 것을 묻는 문항(portal-16처럼 모델마다 다른 것을 묻는 경우 포함), "두 항목"은 한 모델에 서로 다른 것 두 가지를 묻는 문항입니다.
- portal31: 31문항 중 답할 수 있는 문항 27개, 답할 수 없는 문항 4개(28~31, gold 비움, 거절이 정답)입니다.

## 3. gold 확인 결과

**근거.** portal31의 gold·answer_hint는 검토 문서 표의 DHS 답변 가운데 "정답"으로 확인된 답변의 근거 쪽에서 가져왔습니다. DHS가 틀린 #3·#9·#20·#21·#26·#27은 오답 노트에 적힌 쪽(p.67, p.64, p.627, p.184, p.505, p.417)을 썼습니다. 정답 키 문항은 정답 키 답변에 적힌 PDF 쪽을 썼습니다.

**PDF 대조.** `compound_sets.py --check`는 gold 쪽마다 정해 둔 근거 문구(값이나 메뉴 이름)가 그 PDF 쪽 원문(pymupdf)에 있는지 확인합니다.
- 결과: gold 쪽 104개 중 102개에서 근거 문구를 찾았고, 문항·항목 87개는 모두 gold 쪽 가운데 적어도 한 쪽에서 찾았습니다.
- 문구가 없던 두 쪽(cmp-D1-06 항목 2의 p.622, cmp-D1-30 항목 1의 p.626)은 표가 두 쪽에 걸친 경우입니다. 같은 항목의 다른 gold 쪽(p.623, p.625)에 값이 있습니다.
- 원본 결과: `data/.eval/compound_baseline/gold_check.json`

**chunk_view 대조.** 검토 문서에 쪽이 없는 문항은 없었습니다. portal-20 항목 1(LINE 단자)만은 QSG 레이저 p.2의 "LINE" 표시가 그림에만 있습니다. 그래서 `python -m pipelines.jb.chunk_view --find LINE 전화선`으로 설명서 p.480(MFC 모델의 "LINE 콘센트")을 찾아 gold에 더했습니다.

**실행 후 고친 gold (리라이트 끔 1회차 결과를 보고 고침, 두 구성 모두 고친 기준으로 다시 채점함).**
- NEW-12 항목 2, NEW-13 항목 3(최대 인쇄 해상도): 처음 고른 잉크젯 p.460의 1200×2400 / 1200×1800dpi는 **복사** 사양이었습니다. 프린터 사양인 p.461 "최대 1200 × 6000dpi"로 바꿨습니다. 근거 문구 대조만으로는 이 차이를 잡지 못했습니다.
- NEW-12 항목 1(유선 LAN 케이블): 설명서 p.462 "이더넷 UTP 케이블 범주 5 이상"을 gold와 참조 답에 더했습니다. 처음에는 QSG p.1 문구만 있었습니다.
- NEW-07 항목 2: 질문은 인쇄면 방향만 묻는데, 참조 답이 "상단 가장자리부터"까지 요구하고 있었습니다. 이 부분을 부가 조건으로 낮췄습니다.

**확인하지 못한 칸 / 주의할 칸.** 빈 gold는 답이 없는 portal-28~31뿐입니다(의도한 것). 쪽은 확인했지만 사람이 해석을 확인해야 할 칸은 아래와 같습니다.

| id | 항목 | 내용 |
| --- | --- | --- |
| cmp-D1-22 | 1·2 | 정답 키에 "A4/Letter 경계 표현이 p.459–460 각주와 달라 확정 해석은 보류"라는 메모가 있습니다. 근거 문구 대조는 행 이름(수동 급지 슬롯·다용도 용지함)까지만 확인했고, 1매·80매 값은 정답 키 검토를 따랐습니다. |
| cmp-D1-17 | 2 | 첫 복사본 10초 미만은 p.626에서 확인했습니다. 정답 키에 함께 적힌 p.132(복사 절의 모델 머리)는 근거 문구가 약합니다("복사"만 확인). |
| cmp-DEV-06 | 2 | HL-L2464DW가 유선 LAN을 "지원하지 않음"은 p.627 LAN 행의 모델 목록에 그 모델이 없다는 점으로 확인했습니다(없다는 사실이라 근거 문구로는 확인할 수 없음). |
| cmp-portal-20 | 1 | 위 chunk_view 대조와 같습니다(QSG p.2의 LINE 표시는 그림에만 있음). |
| NEW-01~13 | 전부 | PDF 대조는 했지만 사람 표본 확인 전입니다(문서 3절 "사람이 먼저 할 일"). |

## 4. 기준선

**공통 조건**
- 실행: `stage4_eval.py --repeat 2 --item-judge --sets compound_eval.jsonl portal31.jsonl eval/brother10-public-v2-answer-key-review.jsonl`
- 색인 `c67385d13a0b`, 코드 `e86a7be`(jb 핵심 파일 변경 없음)
- rewrite 외 DEFAULTS는 현재 기본값입니다: rerank gpt-6-luna top_n 20 child, evidence_order cited_first, prompt v3, llm_evidence k 8
- 구성: `cmp_off` = `{"rewrite": null}`, `cmp_expand` = `{"rewrite": {"mode": "expand"}}`
- 정답 키 50문항은 정답 키 파일을 그대로 쓰고, answerable·gold·참조 답은 `eval/2026-11-24-answer-key-review-jb.jsonl`에서 가져옵니다(stage4_eval 기본 `--key`).
- 실행 결과: `data/.eval/stage4/cmp_off/`, `data/.eval/stage4/cmp_expand/`

### 4.1 Answer Accuracy / Evidence@5 (두 구성 × 세 질문셋 × 2회)

| 구성 | 질문셋 | 문항 | Answer Acc run1 / run2 (평균) | Evidence@5 run1 / run2 (평균) | 대회 점수 추정 평균 | 판정 바뀐 문항 | P95 s | 입력 토큰/문항 |
| --- | --- | ---: | --- | --- | ---: | --- | ---: | ---: |
| 리라이트 끔 | compound_eval | 32 | 0.922 / 0.922 (0.922) | 0.969 / 0.969 (0.969) | 93.6 | 없음 | 6.57 | 9,338 |
| 리라이트 끔 | portal31 | 31 | 0.839 / 0.871 (0.855) | 0.889 / 0.889 (0.889) | 86.5 | portal-15 | 7.54 | 8,994 |
| 리라이트 끔 | 정답 키 50 | 50 | 0.960 / 0.950 (0.955) | 0.778 / 0.778 (0.778) | 90.2 | NEW-QSG-07 | 6.59 | 9,318 |
| 리라이트 expand | compound_eval | 32 | 0.969 / 0.969 (0.969) | 1.000 / 1.000 (1.000) | 97.8 | 없음 | 11.27 | 9,903 |
| 리라이트 expand | portal31 | 31 | 0.935 / 0.984 (0.960) | 1.000 / 1.000 (1.000) | 97.2 | portal-15, portal-19 | 9.29 | 9,415 |
| 리라이트 expand | 정답 키 50 | 50 | 0.980 / 0.970 (0.975) | 0.778 / 0.756 (0.767) | 91.2 | D1-05, D1-10, NEW-QSG-04, NEW-QSG-07 | 9.79 | 9,870 |

- Evidence@5는 compound_eval에서 항목 gold의 합집합 중 한 쪽만 맞아도 적중으로 셉니다. 그래서 항목별 근거는 아래 항목 적중률로 봅니다.
- 거절 혼동표: 답할 수 없는 문항 9개(portal 4 + 정답 키 5)는 두 구성 모두 매 실행 거절했습니다. 부당 거절은 다음과 같습니다.
  - 리라이트 끔: portal31에서 2 / 1건(portal-03·09)
  - 리라이트 expand: 정답 키에서 0 / 1건(D1-10)
- 오답·부분 정답인 문항(실행 중 한 번이라도)은 다음과 같습니다.
  - 리라이트 끔: portal-03, 09, 15, 17, 26, 27, cmp-portal-17·26·27, cmp-NEW-10, D1-05, D1-10, NEW-QSG-07
  - 리라이트 expand: portal-15, 19, 26, cmp-portal-26, cmp-NEW-10, D1-05, D1-10, NEW-QSG-04·07
- 같은 질문이 portal31과 compound_eval에 함께 들어 있어도 판정은 따로 받습니다. compound_eval 쪽은 채점 프롬프트 j3i(항목 포함)로, portal31 쪽은 j3으로 채점합니다.

### 4.2 복합 질문 전용 지표 (compound_eval 32문항, 하위 항목 66개)

| 구성 | run | 항목 적중률 | 모든 항목 적중 문항 | 항목 답변률 | 항목 틀림 | 항목 빠짐 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 리라이트 끔 | run1 | 0.909 (60/66) | 27/32 | 0.924 (61/66) | 3 | 2 |
| 리라이트 끔 | run2 | 0.909 (60/66) | 27/32 | 0.924 (61/66) | 3 | 2 |
| 리라이트 expand | run1 | 0.970 (64/66) | 30/32 | 0.970 (64/66) | 0 | 2 |
| 리라이트 expand | run2 | 0.970 (64/66) | 30/32 | 0.970 (64/66) | 0 | 2 |

유형별 항목 적중률(두 실행이 같음):

| 구성 | 두 항목 | 두 모델 | 세 항목 이상 |
| --- | ---: | ---: | ---: |
| 리라이트 끔 | 0.912 | 0.923 | 0.833 |
| 리라이트 expand | 0.971 | 1.000 | 0.833 |

**지표 정의**
- **항목 적중률**: 하위 항목의 gold 쪽이 LLM 입력 부모 8개 가운데 하나의 쪽 범위 안에 있으면 적중입니다.
  - 부모 8개는 retrieval 로그(`data/.logs/jb/retrieval.jsonl`, request_id로 연결)의 최종 순위에서 뽑습니다. 순위는 `stages.rerank` > `hybrid` 순으로 쓰고, 작은 청크를 부모로 바꾼 뒤 중복을 뺀 앞 8개를 씁니다.
  - 응답의 `retrieved_chunk_ids`(20개)만으로는 부모 8개를 다 채우지 못할 수 있어 로그의 50개 순위를 썼습니다. 로그가 없으면 `retrieved_chunk_ids`를 씁니다(이번에는 0건).
  - 인접 부모 붙이기로 더해진 부모는 세지 않습니다. 점수 거절(LLM 호출 없음)은 이번에 0건입니다.
- **항목 답변률**: 채점 LLM이 항목별로 answered / wrong / missing을 판정하고, 그중 answered의 비율입니다.
  - `stage4_eval.py --item-judge`는 items가 있는 문항에만 채점 프롬프트 j3i를 씁니다. j3i는 j3에 [항목] 목록과 항목 판정 규칙을 더한 것입니다.
  - 전체 판정과 항목 판정을 한 번의 호출로 받습니다. 거절한 답변은 모든 항목을 missing으로 처리합니다.
  - 결과는 run 파일의 `item_verdicts`에 들어갑니다. 채점 캐시 키는 j3과 따로 둡니다.
- 문항별 표: `data/.eval/compound_baseline/item_metrics.md` / `.json`

### 4.3 항목 적중률이 낮은 문항 (빠진 항목)

두 실행 모두 같은 항목이 빠졌습니다(항목 적중은 실행마다 바뀌지 않았습니다).

| id | 유형 | 빠진 항목 (gold) | 리라이트 끔 | 리라이트 expand | 항목 판정 (끔 / expand) |
| --- | --- | --- | --- | --- | --- |
| cmp-portal-17 | 두 모델 | 항목 1 DCP-T730DW Wi-Fi 켜기/끄기 메뉴, 항목 2 MFC-T930DW Wi-Fi 켜기/끄기 메뉴 (잉크젯 p.258) | **둘 다 빠짐** | 적중 | wrong, wrong / answered, answered |
| cmp-portal-26 | 두 항목 | 항목 2 재설정 시 예약(지연) 팩스 (레이저 p.505) | 빠짐 | **빠짐** | missing / missing |
| cmp-portal-27 | 두 항목 | 항목 2 자동 전원 끄기 최대 시간 (잉크젯 p.417) | 빠짐 | 적중 | wrong / answered |
| cmp-portal-20 | 두 항목 | 항목 2 유선 LAN 규격 (레이저 p.627) | 빠짐 | 적중 | answered / answered |
| cmp-NEW-10 | 세 항목 | 항목 3 보안 인쇄 암호 자리 수 (레이저 p.64) | 빠짐 | **빠짐** | missing / missing |

- 리라이트 expand로도 남는 것은 cmp-portal-26(항목 2), cmp-NEW-10(항목 3)입니다. 둘 다 근거 쪽이 다른 항목(팩스 사양·지연 팩스)과 전혀 다른 절(제품 재설정, 보안 인쇄)에 있는 경우입니다.
  - 답변은 "설명서에서 확인되지 않습니다"로 그 항목만 비웠습니다.
  - Step 3(하위 질문별 검색)이 겨냥하는 유형입니다.
- cmp-portal-20 항목 2(리라이트 끔)는 gold 부모가 8개 안에 없었는데도 "10BASE-T/100BASE-TX"라고 답해 answered로 판정됐습니다. 근거 없이 맞힌 답일 수 있습니다(인용 쪽은 p.36·622·623, QSG 레이저 p.1·2).
- 틀린 항목(wrong):
  - 리라이트 끔: 3건(cmp-portal-17 항목 1·2, cmp-portal-27 항목 2). cmp-portal-17은 Wi-Fi Direct·WPS 절차로 답했고, cmp-portal-27은 절전 시간과 혼동했습니다. 세 건 모두 gold 부모가 8개 밖이었으므로 생성보다 검색 문제입니다.
  - 리라이트 expand: 0건
- 리라이트 끔 구성에서 gold 부모가 8개 안에 들었는데 틀린 항목은 없었습니다.

## 5. 읽는 법·남은 일

- 이 질문셋에서는 리라이트 expand만으로도 항목 적중률이 0.909 → 0.970, 항목 답변률이 0.924 → 0.970으로 올랐습니다.
  - 남은 빈틈은 "다른 절에 있는 두 번째·세 번째 항목" 2건(cmp-portal-26, cmp-NEW-10)입니다.
  - Step 3의 비교 기준선은 `cmp_expand`입니다. Step 3의 측정도 `--item-judge`와 `compound_metrics.py`를 같은 방식으로 씁니다.
- 대가는 시간입니다. 리라이트 expand는 P95가 6.6~7.5초에서 9.3~11.3초로 늘었습니다(rerank 포함, 60초 제한 안).
- 정답 키 50에서 Evidence@5는 두 구성 모두 0.77 안팎입니다. 이 셋에서는 리라이트가 근거 쪽 점수를 올리지 않았습니다.
- 질문셋 크기의 한계:
  - 새 문항 13개 중 12개(NEW-10 제외)는 리라이트를 꺼도 모든 항목이 적중했습니다. 질문 문장에 설명서 용어가 그대로 들어 있어 쉬운 편입니다.
  - Step 3 효과를 보려면 일상어로 쓴 복합 질문을 더 넣는 것이 좋습니다. 사람 확인 뒤 추가를 권합니다.
- 다시 실행하는 방법:
  ```
  .venv/Scripts/python.exe pipelines/jb/artifacts/compound_sets.py --check
  .venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config <이름> --override '<JSON>' --repeat 2 --item-judge --sets pipelines/jb/artifacts/compound_eval.jsonl pipelines/jb/artifacts/portal31.jsonl eval/brother10-public-v2-answer-key-review.jsonl
  .venv/Scripts/python.exe pipelines/jb/artifacts/compound_metrics.py --configs cmp_off cmp_expand <이름>
  ```
- 사람이 할 일:
  - NEW-01~13 gold 표본 확인
  - 3절 "주의할 칸" 확인
  - Step 2의 `compound_decompose.py` 질문셋을 이 파일들로 바꿔 다시 측정(선택)
