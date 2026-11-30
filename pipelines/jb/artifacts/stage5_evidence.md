# jb 5단계: 유형 F (답은 맞지만 Evidence@5 미적중)

2026-11-27 · 커밋 `28aaad6` + 이번 수정 · 색인 `c67385d13a0b` · `.env` 스위치 포함 현재 기본값
비교 대상: 수정 전 = `s5_intent_off`(WP4, 현재 기본값), 수정 후 = `s5_span`(`--override {"evidence_order": "cited_span"}`), 각 2회, WP1과 같은 6개 셋. 결과: `data/.eval/stage5/s5_span/`

## 1. 원인 분류 (id만)

| 원인 | 문항 |
| --- | --- |
| (a) 인용했는데 evidence에서 밀려남 | 없음 (s5_base·s5_intent_off 각 2회 스캔 0건, router·ask_slots·followup 인용 부모 포함) |
| (a′) 인용한 여러 쪽 부모의 다른 쪽이 gold (시작 쪽만 보고) | EXP-030, EXP-067, EXP-077(run1) (+ F 밖: EXP-048) |
| (b) 같은 내용이 다른 쪽에도 있음 | EXP-023, EXP-050, EXP-066, EXP-077, EXP-095 |
| (c) gold 쪽 범위가 좁음 | EXP-056 |
| (d) gold 부모가 LLM 입력에 없음 | EXP-056(두 구성), EXP-023·EXP-066(WP1 기준선만) |

## 2. (a′) 수정: `evidence_order: "cited_span"` (기본값 off)

Evidence@5 = gold가 있는 176문항에서 단순 재계산(`stage5_evidence_keys.py`), 보정 전 키 기준.

| 구성 | run1 | run2 | F 8문항 적중 |
| --- | --- | --- | --- |
| 수정 전 `s5_intent_off` | 0.830 | 0.801 | 3 / 3 |
| 수정 후 `s5_span` | 0.847 | 0.835 | 6 / 5 |

- 수정 후 새로 적중: EXP-030, EXP-067, EXP-077(run1). 남은 F: EXP-056, EXP-095(+ EXP-077 run2)
- 대회 점수·Answer Acc는 `data/.eval/stage5/s5_span/summary.md` 참고(evidence 순서만 바뀌고 답 생성은 같음).
- 아직 안 한 것: 인용한 쪽 뒤에 같은 부모의 다른 쪽을 넣으면서 밀려난 검색 순위 쪽 때문에 "유효 근거가 빠진 문항"이 생겼는지 id별로 확인하지 않았습니다(run1 수치상 순감소는 없음).

## 3. 정답 키 보정안 (사람 승인 전, 참고값)

`eval/expected/stage5-key-proposals.jsonl` 6건 (b 5 · c 1). 원문 문자열은 색인 텍스트(PDF 추출본)로 확인. EXP-056(457쪽 '주기적으로 켜짐' 미확인), EXP-095(373/374쪽)는 원본 PDF 확인 필요.

| 구성 | 보정 전 키 | 보정안 적용 (참고) |
| --- | --- | --- |
| s5_intent_off | 0.830 / 0.801 | 0.841 / 0.818 |
| s5_span | 0.847 / 0.835 | 0.852 / 0.852 |

## 4. (d) 목록 (WP8 판단, 검색 변경 없음)

EXP-056 (gold 457쪽 부모가 rerank 목록·LLM 입력에 모두 없음)

## 5. 테스트

새 테스트 `test_cited_span_adds_other_pages_of_cited_multipage_parent` 통과. `run_unittests_noenv.py`로 전체 실행(302건)하면 20건이 실패하는데, 테스트 기대값(prompt v6 등)이 현재 코드 기본값과 달라서이며 이번 변경과는 관계없습니다.
