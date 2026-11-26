# jb Step 3·4·5 옵션 비교 — expected-100 (2026-11-25)

- 기준선: `exp_base/run2` (jb-baseline-v2.md, DEFAULTS 그대로: rewrite multi, prompt v3, evidence_page start, alternative_rule off)
- exp_new: `--config exp_new --repeat 1 --override '{"abstain": {..., "alternative_rule": true}, "evidence_page": "answer_match", "prompt_version": "v4"}'`
- exp_new_expand: 측정하지 않았습니다. exp_new가 채택 조건을 통과하지 못해, 그 위에 rewrite expand를 더한 비교로는 기본값을 정할 수 없습니다.
- 표와 문항 비교는 `eval/expected/jb_compare_v2.py exp_base:2 exp_new:1`로 만들었습니다. 채점 모델 gpt-6-luna, 프롬프트 j3.

| 구성 | Answer | Evidence@5 | 추정 점수 | P50 | P95 | 입력 토큰/문항 | 출력 토큰/문항 | 답 있음·거절 | 답 없음·응답 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| exp_base (run2) | 0.895 | 0.871 | 88.8 | 6.7 s | 10.3 s | 9,488 | 256 | 1 | 2 |
| exp_new | 0.885 | 0.828 | 86.8 | 6.5 s | 10.1 s | 9,614 | 284 | 4 | 2 |

참고: 같은 기준선 구성의 run1은 86.4점이라 1회 측정의 변동폭은 약 ±1.5점입니다.

## 바뀐 문항 (exp_base run2 → exp_new)

나아짐
- EXP-001, EXP-022, EXP-032: partial → correct. 셋 다 기준선 run1에서도 correct였던 문항이라 변동폭 안에 있습니다.
- EXP-079: wrong → correct. 기준선 run1에서도 correct였습니다.

나빠짐
- EXP-065, EXP-066 (undeterminable): correct → wrong. 답할 수 있는 문항인데 거절했습니다(llm_no_answer). 기준선은 "확정할 수 없다"는 조건을 붙여 답했습니다. 065는 마커 거절이고 066은 자연어 거절(natural_abstention)이라 prompt v4나 alternative_rule 쪽 영향으로 보이지만, 묶음 측정이라 둘을 나눌 수는 없습니다.
- EXP-064 (undeterminable): correct → wrong. 한국 인박스 토너를 약 3,000페이지로 단정했습니다. 기준선 run1에서도 wrong이었습니다.
- EXP-060: correct → partial.
- Evidence@5: EXP-051 (p194), EXP-052 (p216)이 적중에서 빠졌습니다. 정답 쪽이 기준선에서도 5위였고, 이번에 다른 쪽에 밀렸습니다. 1위 인용 쪽은 같아서 answer_match보다는 검색 순위 변동으로 보입니다.

## 채택

**채택한 옵션은 없습니다.** exp_new는 기준선보다 2.0점 낮고 답할 수 있는 문항의 거절이 1건에서 4건으로 늘어 두 조건을 모두 통과하지 못했습니다. 따라서 DEFAULTS(alternative_rule False, evidence_page "start", prompt_version "v3", rewrite multi)는 그대로 둡니다.
`check_defaults()`는 문제 없음(None)으로 확인했고, tests/ 172건이 모두 통과했습니다.
옵션별 효과를 보려면 하나씩 켠 구성(특히 prompt v4 단독)을 따로 측정해야 합니다.
