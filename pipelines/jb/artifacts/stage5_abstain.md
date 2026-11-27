# jb 5단계 WP2: 유형 A (답 없음인데 답함 · 보류 오판)

2026-11-27 · 기준 `e8da8e6` + 미커밋 변경(rerank 끔, followup·ask_query, answer_effort 분기; WP2 전부터 있던 변경) · 기준선 `data/.eval/stage5/s5_base` (`124dfbc`, bge 켜짐)

**상태: 일부만 완료.** 후보 2는 WP1 답에 다시 적용해 쟀습니다. 후보 1(v7)은 코드와 단위 테스트만 넣었고 `stage4_eval.py` 실행은 하지 않았습니다(작업 예산 소진). 후보 3은 WP1 로그에 bge 점수가 없어 임계값을 정하지 못했습니다(점수 기록 코드만 추가). 남은 측정은 6절에 있습니다.

## 1. 대상과 회귀 기준 문항 (고치기 전에 정함)

| 구분 | id | WP1 (run1/run2) |
| --- | --- | --- |
| 대상: 답 없음인데 답함 | EXP-087 | wrong/wrong ("확인되지 않습니다. 다만 AirPrint …") |
| 대상: gold가 입력에 있는데 보류 | D1-10, EXP-062, EXP-063 | 보류/보류 (`llm_no_answer`) |
| 회귀: 보류 판단 정상 사례 | EXP-039, 040, 041, 042, 043 | correct/correct |
| 회귀: 거절 문장이 섞였지만 질문 값은 답한 정답 | portal-20, EXP-023 | correct/correct |
| 회귀: 정상 보류 18건 | DEV-09, DEV-10, D1-03, D1-18, D1-24, portal-28~31, EXP-086, 088~093, BRO-19·20 등 | 보류 유지 필요 |

## 2. 후보와 구현 (모두 기본 꺼짐)

| 후보 | 옵션 | 내용 |
| --- | --- | --- |
| 1 | `prompt_version: "v7"` | `generate.ANSWER_PROMPT_V7` = v6 + 규칙 10. 묻는 값이 없으면 관련 정보를 덧붙이지 말고 `[NO_ANSWER]`만 출력. 질문 모델의 미지원이 근거에 있으면 보류하지 말고 미지원이라고 답함. v6은 그대로 |
| 2 | `abstain.lead_refusal: true` | `jb.lead_refusal()`: 첫 문장이 거절이고, 이어지는 거절 문장 뒤 나머지에 (a) 거절 문장이 다루지 않은 질문 핵심어(모델 코드 제외) (b) 질문 수치(모델 코드 안 숫자 제외) 가 없으면 보류. followup 재검색 뒤 최종 답에만 적용 |
| 3 | `abstain.lead_refusal: {"rerank_max": x}` | 2와 같되 bge 상위 점수(`record["rerank"]["top_score"]`, 새로 기록)가 x 미만일 때만. 점수가 없으면(리랭커 끔) 적용 안 함. 일치했지만 적용하지 않은 경우도 `record["abstain"]["lead_refusal"]`에 남음 |

단위 테스트: `tests/test_jb.py` `LeadRefusalTest` 8개 (EXP-087 → 보류, EXP-023·portal-20 모양 → 답 유지, 다른 항목 답·질문 수치 포함 → 답 유지, 점수 게이트, 기본값 꺼짐, v7 = v6 + 규칙 10). 전체 276개 통과.

## 3. 후보 2 측정 (WP1 `s5_base` run1·2의 최종 답에 재적용, `data/.eval/stage5/wp2_replay.py`)

후처리 규칙이므로 같은 답에 적용하면 LLM 편차 없이 규칙 효과만 나옵니다. 새로 보류된 문항은 채점에서 0점이므로 다시 채점하지 않았습니다.

| | 정상 보류 | 부당 보류 | 답 없음인데 답함 |
| --- | --- | --- | --- |
| 기준 (WP1, 전체 258) | 18 / 18 | 20 / 22 | 1 / 1 |
| 후보 2 | 19 / 18 | 22 / 24 | 0 / 1 |

- 바뀐 문항: run1 EXP-087 (답함 → 정상 보류), EXP-059 (partial → 부당 보류), cmp-portal-17 (wrong → 부당 보류) / run2 EXP-059 (partial → 부당 보류), portal-17 (wrong → 부당 보류). run2의 EXP-087은 답 문장이 달라 걸리지 않음.
- 대회 점수 추정: EXP-087 +0.7 (run1만), EXP-059 partial 점수 상실(2회). 전체 258문항 기준 순변화는 0 이하로 추정(1.0점 ≈ 0.39점).
- 회귀 문항: EXP-039~043, portal-20, EXP-023, 정상 보류 18건 모두 그대로.
- EXP-059는 첫 문장이 거절이지만 뒤에 수동 이송 슬롯 절차라는 유효한 대안이 붙은 답입니다. 이 경우와 EXP-087("다만 AirPrint 지원")을 질문 단어만으로는 가를 수 없습니다.

## 4. 후보 1·3

- 후보 1: 미측정. D1-10·EXP-062·EXP-063은 LLM 자체 보류(`llm_no_answer`)라 후처리 후보 2·3으로는 바뀌지 않으며, 프롬프트 후보만 이 3건을 바꿀 수 있습니다.
- 후보 3: WP1 로그에 bge 점수가 없습니다(`rerank.listed`만 있음). 후보 2의 부작용 문항(EXP-059, portal-17, cmp-portal-17)과 EXP-087의 점수를 6절 실행에서 얻은 뒤 임계값을 정해야 합니다. 이 4문항을 점수로 가를 수 없으면 후보 3도 부당 보류 0 조건을 만족하지 못합니다.

## 5. 권고

**지금은 어느 후보도 기본값 후보로 권고하지 않습니다.** 후보 2는 부당 보류를 늘리므로(+2/+2) 완료 기준상 제외합니다. 후보 1을 측정하기 전까지는 판단을 보류합니다. 후보 1이 부당 보류를 늘리지 않으면서 EXP-087을 보류하면 후보 1을 권고합니다(규칙 효과가 LLM 쪽에 있어 EXP-059 같은 대안 답을 함께 판단할 수 있기 때문).

## 6. 남은 측정 (사람 또는 다음 작업)

미커밋 변경 때문에 `s5_base`와 바로 비교하면 효과가 섞입니다. 같은 작업 트리에서 대조군 v6과 v7을 같은 override로 잽니다. bge를 켜면 후보 3용 점수도 기록되고, `rerank_max: -1e9`는 적용 없이 일치 여부만 남깁니다.

```powershell
.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --config ../stage5/s5_wp2_v6 --repeat 2 --sets data/.eval/stage5/sets/key50.jsonl data/.eval/stage5/sets/portal31.jsonl data/.eval/stage5/sets/expected100.jsonl data/.eval/stage5/sets/brochure20.jsonl data/.eval/stage5/sets/compound_eval.jsonl data/.eval/stage5/sets/d4.jsonl --override '{"rerank": {"model": "BAAI/bge-reranker-v2-m3", "top_n": 20, "input": "child"}, "prompt_version": "v6", "abstain": {"signal": "rrf_top1", "threshold": 0.0261, "text_rule": true, "alternative_rule": false, "lead_refusal": {"rerank_max": -1e9}}}'
# 같은 명령에서 s5_wp2_v6 → s5_wp2_v7, "v6" → "v7"
.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --compare ../stage5/s5_wp2_v6 ../stage5/s5_wp2_v7
```
