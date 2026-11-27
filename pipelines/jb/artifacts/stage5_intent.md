# jb 5단계 WP4: 질문 의도 해석(B)과 일관된 부분 답(D)

2026-11-27 · HEAD `66cc541` (WP4 코드는 `f8ded13`에 포함) · 색인 `Dp_qsg_bro` · prompt v11 · 셋 `data/.eval/stage5/sets/` (key50·portal31·expected100·brochure20·compound_eval·d4, 262문항) · 구성마다 2회
결과(`data/.eval/stage5/`):
- `s5_intent_off`: 기준선, 지금 DEFAULTS, intent 끔
- `s5_intent_items2`: c1
- `s5_intent_all2`: c2

**WP1 `s5_base`와 직접 비교하지 않았습니다.** WP1 뒤에 들어온 커밋(prompt v9~v11, chain_link, evidence_cap 등)으로 DEFAULTS가 바뀌었기 때문입니다. 이 문서의 모든 비교는 같은 커밋 `66cc541`에서 실행한 세 구성끼리 한 것입니다.
`s5_intent_items` / `s5_intent_all`(접미사 2 없음)은 이전 코드 `50b3749`(prompt v6)에서 실행한 것이라 쓰지 않습니다.

## 1. 추가한 것 (`DEFAULTS["intent"]`, 기본 `None`)

- `question_intent(question)`: 규칙만으로 `trouble` > `principle` > `procedure` > `spec` 순서로 나눕니다. LLM 호출은 없습니다.
  - "하는 방법", "~하려는데/려면", "고르/선택", "누르는 방식"이 있으면 principle에서 뺍니다.
- `{"hint": true}`: principle·procedure·trouble 질문이면 답변 user 메시지에 `[질문 유형]` 한 줄을 넣습니다. spec은 넣지 않습니다.
- `{"items": true}`: 묻는 항목이 2개 이상이면(`count_asks`, 모델 수 포함) `ITEMS_NOTE`("항목마다 하나씩 빠짐없이")를 넣습니다.
- `{"rerank": true}`: principle 질문이면 리랭커 질의 뒤에 " 사양 방식 유형"을 붙입니다. 지금 DEFAULTS는 `rerank: None`이라 실제로는 효과가 없습니다.
- 로그: `generation["intent_notes"]`(넣은 줄 수)

## 2. D 문항 원문 대조 (WP1 D 9건)

| id | 원문에 있는 항목 / 정답 키 항목 | 빠진 항목의 gold 부모가 LLM 입력에 있었나 (c1 run1) | 처리 |
| --- | --- | --- | --- |
| D1-22 / cmp-D1-22 | 2 / 2 (p.61 다용도 용지함 80매 있음) | - | 지금 HEAD 기준선에서 이미 c/c |
| portal-26 / cmp-portal-26 | 2 / 2 (p.505 재설정 절) | 없음 (p.505가 retrieved에도 없음) | (b) 항목별 자리 배분 대상 |
| EXP-009 | 2 / 2 (p.204 `*51`·`#51` 금지 있음) | 있음 (retrieved 3번째, evidence 포함) | (a) 항목 규칙 대상. 그러나 `items`로도 p/p |
| cmp-NEW-05 | 2 / 2 (ADF 최대 20매 항목) | 없음 (p.458은 retrieved 14번째, 입력 밖) | (b) |
| cmp-NEW-10 | 3 / 3 (p.64 "4자리 암호") | 없음 (p.64가 retrieved에 없음) | (b) |
| NEW-QSG-04 | 확인 불가 / 2 | - | 정답 키가 평가 대상 밖 모델(MFC-T935DW)을 요구 → **보정안** `eval/expected/stage5-key-corrections.md` |
| D4-07 | gold 없음 | - | 대조 불가. 항목 누락이 아니라 조치 순서를 합쳐 씀 → 보정안 없음(확인 요청만) |

정리: WP1 메모("D는 gold 부모가 입력에 있음")와 달리, 남은 실패 4건(portal-26 계열은 1건으로 셈) 중 3건은 **빠진 항목의 gold 부모가 LLM 입력에 없었습니다**. 프롬프트 규칙으로는 풀 수 없고, 항목별 자리 배분이 필요합니다(이번 WP에서는 구현하지 않음).
※ 대조 기준: gold 목록의 쪽 번호를 부모 id `#p<쪽>#` 접두로 찾았습니다. 쪽 범위가 긴 부모에 들어 있으면 놓쳤을 수 있습니다.

## 3. 질문 유형 분포 (262문항)

| 셋 | spec | procedure | trouble | principle |
| --- | ---: | ---: | ---: | ---: |
| key50 | 34 | 14 | 0 | 2 |
| portal31 | 11 | 17 | 2 | 1 |
| expected100 | 55 | 33 | 11 | 0 |
| brochure20 | 17 | 3 | 0 | 0 |
| compound_eval | 18 | 14 | 0 | 0 |
| d4 | 7 | 16 | 7 | 0 |
| 전체 | 142 | 97 | 20 | 3 (DEV-01, DEV-02, portal-01) |

오분류 사례:
- 첫 규칙에서 잘못 나뉘었다가 고친 문항
  - principle로 잘못 나뉨: NEW-QSG-10(누르는 방식), EXP-032(암호화 방식 선택), EXP-070(전송 방식 선택), EXP-098(사용 방법)
  - trouble로 잘못 나뉨: EXP-009("쓰면 안 되는 번호"), NEW-QSG-07("쓰지 않으려")
- 남은 경계 사례
  - EXP-002, D4-06, D4-07: 문제 상황과 절차를 함께 묻는 질문이라 trouble로 나뉨
- principle은 3건뿐이고 규칙이 "방식"이라는 낱말에 기대므로, 새 문장에서는 놓치거나 잘못 나눌 수 있습니다.

## 4. 후보별 점수 (2회 평균, 실행별)

| 구성 | 전체 점수 | Answer Acc | Evidence@5 | key50 | portal31 | expected100 | brochure20 | compound | d4 Acc | 부당 보류 | 답 없음인데 답함 | 출력 토큰 | 판정 바뀐 문항(실행 간) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| 기준선 `s5_intent_off` | 80.3 (80.4 / 80.2) | 0.813 | 0.779 | 82.3 | 68.5 | 78.7 | 93.9 | 77.8 | 0.933 | 18/17 | 3/2 | 84.6 | 17 |
| c1 `items` | 81.0 (81.0 / 80.9) | 0.826 | 0.772 | 83.0 | 70.8 | 79.4 | 96.5 | 77.9 | 0.904 | 20/17 | 2/3 | 83.7 | 11 |
| c2 `hint`+`items`+`rerank` | 80.8 (81.3 / 80.2) | 0.820 | 0.779 | 81.6 | 70.2 | 79.6 | 95.6 | 78.4 | 0.913 | 15/18 | 3/3 | 94.3 | 12 |

- 차이는 +0.5~0.7점입니다. 기준선의 두 실행 사이에서도 17문항의 판정이 바뀌었으므로 잡음 범위 안입니다.
- 입력 토큰은 질문당 +31(c1) / +44(c2)입니다.
- 정상 보류는 세 구성 모두 16~17건으로 같습니다.

## 5. 회귀 기준 문항 (run1/run2)

| id | 기준선 | c1 | c2 |
| --- | --- | --- | --- |
| EXP-001 | p/p | c/c | c/c |
| EXP-002 | c/c | c/c | c/c |
| D4-04 | p/c | p/c | c/c |
| compound_eval 32건 | - | cmp-NEW-01 나빠짐 (실행 간에도 w/p로 흔들림) | 나빠진 문항 없음 |

## 6. 바뀐 문항 (기준선 대비, 2회 합 기준)

- c1 좋아짐 16: D1-03, NEW-QSG-04, NEW-QSG-08, portal-15, portal-19, portal-27, EXP-001, EXP-073, EXP-078, EXP-087, EXP-094, BRO-15, BRO-16, cmp-portal-18, cmp-NEW-04, D4-11
- c1 나빠짐 10: D1-18, EXP-020, EXP-036, EXP-059, EXP-079, EXP-086, cmp-NEW-01, D4-06, D4-07, D4-09
- c2 좋아짐 14: NEW-QSG-04, NEW-QSG-08, portal-15, portal-27, EXP-001, EXP-036, EXP-061, EXP-073, EXP-078, EXP-087, EXP-094, BRO-16, cmp-portal-18, D4-04
- c2 나빠짐 9: D1-03, D1-18, EXP-005, EXP-009, EXP-019, EXP-048, EXP-074, D4-06, D4-20
- 정답(c/c) → 오답·부분·보류로 바뀐 문항:
  - c1: D4-07 (→ p/c), D4-06·D4-09 일부
  - c2: D4-20 (보류 1회), EXP-074 (보류 1회), EXP-005
  - 두 후보 모두에서 나빠진 문항은 D1-18, D4-06입니다.
- 정상 보류가 답변으로 바뀐 문항: 셋 단위 "답 없음인데 답함"은 2~3건으로 기준선과 같습니다.
- 유효 근거가 빠진 문항: Evidence@5는 c1 0.772(compound -0.016), c2 0.779로 기준선(0.779)과 같거나 조금 낮습니다.

## 7. 남은 실패 (B·D 대상)

- portal-26, cmp-portal-26, cmp-NEW-05, cmp-NEW-10: 세 구성 모두 p/p. 빠진 항목의 부모가 입력 밖 → 자리 배분 필요
- EXP-009: 부모가 입력에 있는데도 `*51`·`#51` 금지 항목을 빠뜨림. c2에서 p/w로 더 나빠짐
- NEW-QSG-04: 두 후보에서 c/c로 좋아졌지만 정답 키 보정 대기
- B(DEV-02): 지금 HEAD 기준선에서 이미 c/c입니다(chain/prompt 변경 효과). principle 규칙의 효과는 측정되지 않았습니다.

## 8. 권고

1. **`intent`는 기본값 꺼짐을 유지합니다.**
   - c1(`items`)이 +0.7점으로 가장 높지만 잡음 범위 안입니다.
   - 대상 D 문항(portal-26·NEW-05·NEW-10·EXP-009)은 하나도 풀리지 않았습니다.
   - 바뀐 문항이 좋아짐 16 / 나빠짐 10으로 섞여 있습니다.
   - WP8에서 켜려면 3회 이상 다시 재서 d4(0.933 → 0.904) 하락이 잡음인지 먼저 확인해야 합니다.
2. c2의 `hint`는 c1보다 낫지 않고 출력 토큰만 +10/문항 늘립니다. 채택하지 않습니다.
3. 남은 D는 검색·자리 배분 문제입니다. 후속 작업으로 넘깁니다.
   - 방식: 항목별로 따로 검색해 각 항목의 상위 부모 1개를 입력에 넣습니다(`ask_slots`를 compound 질문과 portal-26 유형으로 넓힘).
   - 회귀 기준: EXP-001·002, compound_eval
4. NEW-QSG-04 정답 키 보정안은 사람이 승인합니다(`eval/expected/stage5-key-corrections.md`).

## 9. unittest

- `QuestionIntentTest` 3개: 통과
- `tests.test_jb` 전체 301개: 실패 22, 오류 3
  - 원인은 WP4가 아니라 이후 커밋(`2e8909c`~`66cc541`)입니다. 이 커밋들이 DEFAULTS를 바꿨는데(prompt_version v11, followup None, answer_effort multi low, evidence_cap 등) 기존 테스트의 기대값이 그대로 남아 있습니다.
  - 예: `test_stage4_step7_defaults`, `test_prompt_versions`, `test_followup_query`, `NeighborTest` 일부
  - 어느 쪽 기본값이 맞는지는 그 커밋 작성자의 결정이므로 WP4에서는 고치지 않았습니다(사람이 할 일).
