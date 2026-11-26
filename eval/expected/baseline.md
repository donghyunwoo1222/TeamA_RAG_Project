# expected-100 baseline

- 실행: `data/.eval/expected/20261126-092739` (2026-11-26T09:27:39, commit 3529cf2, jb 작업 트리 수정 있음)
- 질문: `eval/expected/expected-100.jsonl` 99문항, 시스템별 1회 실행 (각 시스템 별도 프로세스)
- 설정: jb {"rewrite": {"mode": "expand", "max_queries": 3}}; new_normal 기본
- 채점: stage4_eval 자동 채점(gpt-6-luna, 판정 캐시). items 있는 문항은 항목 판정(j3i)으로 모두 맞음=정답, 일부=부분(0.5), 없음=오답. 거절 문항은 거절=정답, 확정 불가 문항은 '확정할 수 없음' 취지(거절 포함)=정답, near_model은 답에 distractor 모델 값(답 힌트의 '… 행 X 아님')이 있으면 오답.
- Evidence@5: 답이 있는 문항(gold 있음) 중 evidence 앞 5개에 gold 쪽이 하나라도 있는 비율.

## 시스템별 요약

| 시스템 | 문항 | Answer Accuracy | Evidence@5 | 정답 / 부분 / 오답 | 거절 | 오류 | 입력 토큰/문항 | 출력 토큰/문항 | P50 s | P95 s |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| jb | 99 | 0.859 | 0.857 (91문항) | 84 / 2 / 13 | 7 | 0 | 7,598 | 239 | 5.6 | 7.8 |
| new_normal | 99 | 0.677 | 0.571 (91문항) | 66 / 2 / 31 | 31 | 0 | 3,258 | 167 | 2.1 | 4.4 |

## 구조별 정답률

값은 Answer Accuracy (부분=0.5), 괄호는 Evidence@5.

| 구조 | 문항 | jb | new_normal |
| --- | ---: | ---: | ---: |
| compound | 14 | 0.893 (1.00) | 0.571 (0.64) |
| figure | 14 | 1.000 (0.86) | 0.929 (0.86) |
| table_cell | 12 | 1.000 (1.00) | 0.667 (0.67) |
| two_models | 10 | 0.850 (1.00) | 0.600 (0.50) |
| numeric | 8 | 1.000 (1.00) | 0.875 (0.62) |
| unanswerable | 8 | 0.625 (-) | 0.750 (-) |
| near_model | 7 | 1.000 (0.86) | 0.857 (0.71) |
| single | 7 | 0.714 (0.71) | 0.429 (0.29) |
| conditional | 6 | 0.833 (0.67) | 0.667 (0.50) |
| hard_answerable | 5 | 1.000 (1.00) | 0.600 (0.20) |
| false_premise | 4 | 0.250 (0.00) | 0.250 (0.00) |
| undeterminable | 4 | 0.500 (0.50) | 0.500 (0.50) |

## 시스템별 정답률이 가장 낮은 구조 3개

대표 문항은 그 구조에서 오답(없으면 부분)인 문항 id입니다 (최대 3개).

### jb

| 순위 | 구조 | 정답률 | 정답/부분/오답 | 대표 문항 |
| ---: | --- | ---: | --- | --- |
| 1 | false_premise | 0.250 | 1/0/3 | EXP-058, EXP-060, EXP-061 |
| 2 | undeterminable | 0.500 | 2/0/2 | EXP-062, EXP-063 |
| 3 | unanswerable | 0.625 | 5/0/3 | EXP-086, EXP-087, EXP-093 |

### new_normal

| 순위 | 구조 | 정답률 | 정답/부분/오답 | 대표 문항 |
| ---: | --- | ---: | --- | --- |
| 1 | false_premise | 0.250 | 1/0/3 | EXP-059, EXP-060, EXP-061 |
| 2 | single | 0.429 | 3/0/4 | EXP-085, EXP-096, EXP-097 |
| 3 | undeterminable | 0.500 | 2/0/2 | EXP-063, EXP-065 |

## 문항별 판정

| id | 구조 | jb | new_normal |
| --- | --- | --- | --- |
| EXP-001 | compound | O oo evO | X 거절 __ evx |
| EXP-002 | compound | O oo evO | X 거절 __ evx |
| EXP-003 | compound | O oo evO | O oo evO |
| EXP-004 | compound | O oo evO | O oo evO |
| EXP-005 | compound | △ xo evO | △ _o evO |
| EXP-006 | compound | O oo evO | △ o_ evO |
| EXP-007 | compound | O oo evO | X 거절 __ evx |
| EXP-008 | compound | O oo evO | O oo evO |
| EXP-009 | compound | X xx evO | X 거절 __ evx |
| EXP-010 | compound | O ooo evO | O ooo evO |
| EXP-011 | compound | O ooo evO | X 거절 ___ evx |
| EXP-012 | compound | O oo evO | O oo evO |
| EXP-013 | compound | O oo evO | O oo evO |
| EXP-014 | compound | O oo evO | O oo evO |
| EXP-015 | two_models | O oo evO | O oo evO |
| EXP-016 | two_models | O oo evO | O oo evO |
| EXP-017 | two_models | O oo evO | O oo evO |
| EXP-018 | two_models | O oo evO | O oo evO |
| EXP-019 | two_models | X xx evO | O oo evO |
| EXP-020 | two_models | O oo evO | X 거절 __ evx |
| EXP-021 | two_models | O oo evO | X 거절 __ evx |
| EXP-022 | two_models | △ xo evO | X 거절 __ evx |
| EXP-023 | two_models | O oo evO | X 거절 __ evx |
| EXP-024 | two_models | O oo evO | O oo evx |
| EXP-025 | near_model | O o evO | O o evO |
| EXP-026 | near_model | O o evO | O o evO |
| EXP-027 | near_model | O o evO | O o evx |
| EXP-028 | near_model | O o evO | X 거절 _ evx |
| EXP-029 | near_model | O o evO | O o evO |
| EXP-030 | near_model | O o evx | O o evO |
| EXP-031 | near_model | O o evO | O o evO |
| EXP-032 | table_cell | O o evO | O o evO |
| EXP-033 | table_cell | O o evO | O o evO |
| EXP-034 | table_cell | O o evO | X 거절 _ evx |
| EXP-035 | table_cell | O o evO | O o evO |
| EXP-036 | table_cell | O o evO | O o evO |
| EXP-037 | table_cell | O o evO | O o evO |
| EXP-038 | table_cell | O o evO | O o evO |
| EXP-039 | table_cell | O o evO | X x evx |
| EXP-040 | table_cell | O o evO | O o evO |
| EXP-041 | table_cell | O o evO | X 거절 _ evx |
| EXP-042 | table_cell | O o evO | O o evO |
| EXP-043 | table_cell | O o evO | X 거절 _ evx |
| EXP-044 | numeric | O o evO | O o evO |
| EXP-045 | numeric | O o evO | O o evO |
| EXP-046 | numeric | O o evO | O o evO |
| EXP-047 | numeric | O o evO | O o evO |
| EXP-048 | numeric | O o evO | X x evx |
| EXP-049 | numeric | O o evO | O o evO |
| EXP-050 | numeric | O o evO | O o evx |
| EXP-051 | numeric | O o evO | O o evx |
| EXP-052 | conditional | O o evO | O o evO |
| EXP-053 | conditional | O o evO | O o evO |
| EXP-054 | conditional | O o evO | O o evO |
| EXP-055 | conditional | X _ evx | O o evx |
| EXP-056 | conditional | O o evx | X 거절 _ evx |
| EXP-057 | conditional | O o evO | X 거절 _ evx |
| EXP-058 | false_premise | X x evx | O o evx |
| EXP-059 | false_premise | O o evx | X 거절 _ evx |
| EXP-060 | false_premise | X x evx | X 거절 _ evx |
| EXP-061 | false_premise | X x evx | X x evx |
| EXP-062 | undeterminable | X x evO | O 거절 _ evx |
| EXP-063 | undeterminable | X x evO | X x evO |
| EXP-064 | undeterminable | O 거절 _ evx | O 거절 _ evx |
| EXP-065 | undeterminable | O 거절 _ evx | X x evO |
| EXP-066 | figure | O o evO | O o evO |
| EXP-067 | figure | O o evx | O o evx |
| EXP-068 | figure | O o evO | O o evO |
| EXP-069 | figure | O o evO | O o evO |
| EXP-070 | figure | O o evO | O o evO |
| EXP-071 | figure | O o evO | O o evO |
| EXP-072 | figure | O o evO | O o evO |
| EXP-073 | figure | O o evO | O o evO |
| EXP-074 | figure | O o evO | O o evO |
| EXP-075 | figure | O o evO | X 거절 _ evx |
| EXP-076 | figure | O o evO | O o evO |
| EXP-077 | figure | O o evx | O o evO |
| EXP-078 | figure | O o evO | O o evO |
| EXP-079 | figure | O o evO | O o evO |
| EXP-080 | hard_answerable | O o evO | X 거절 _ evx |
| EXP-081 | hard_answerable | O o evO | X 거절 _ evx |
| EXP-082 | hard_answerable | O o evO | O o evx |
| EXP-083 | hard_answerable | O o evO | O o evO |
| EXP-084 | hard_answerable | O o evO | O o evx |
| EXP-085 | single | O o evO | X _ evx |
| EXP-086 | unanswerable | X | X |
| EXP-087 | unanswerable | X | O 거절 |
| EXP-088 | unanswerable | O 거절 | O 거절 |
| EXP-089 | unanswerable | O 거절 | O 거절 |
| EXP-090 | unanswerable | O 거절 | O 거절 |
| EXP-091 | unanswerable | O 거절 | O 거절 |
| EXP-092 | unanswerable | O 거절 | O 거절 |
| EXP-093 | unanswerable | X | X |
| EXP-094 | single | X x evO | O o evO |
| EXP-095 | single | O o evx | O o evx |
| EXP-096 | single | O o evO | X 거절 _ evx |
| EXP-097 | single | X _ evx | X 거절 _ evx |
| EXP-098 | single | O o evO | O o evO |
| EXP-099 | single | O o evO | X 거절 _ evx |

표기: O 정답, △ 부분, X 오답; 항목 판정 o 맞음 / x 틀림 / _ 없음; evO·evx Evidence@5 적중 여부.

채점 통계: LLM 호출 0회(새 판정 0), 캐시 155, 규칙 43, 실패 0; 채점 토큰 입력 0 / 출력 0.
near_model 중 답 힌트에 distractor 값이 따로 없는 문항(distractor 규칙 미적용, 값이 공통): EXP-025, EXP-027, EXP-028.
