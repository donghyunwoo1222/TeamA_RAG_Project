# jb 4단계 Step 1: 평가 하네스와 기준선

2026-11-24 · 브랜치 `jb/pipeline-dev` · 작업 문서: [docs/jb-stage4-generation-tasks.md](../../../docs/jb-stage4-generation-tasks.md) Step 1

## 1. 요약

| 구성 | 대회 점수 추정 (all) | Answer Acc | Evidence@5 | 부당 거절 (run1/run2) | P95 s | 입력 토큰/문항 | 판정 바뀐 문항 |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `baseline` (현재 기본, LLM 부모 8개) | **86.0** (86.8 / 85.3) | 0.901 | 0.765 | 4 / 3 | 3.35 | 3,973 | 3 |
| `k5` (`{"llm_evidence": {"k": 5}}`) | 81.1 (83.0 / 79.1) | 0.838 | 0.747 | 6 / 7 | 3.39 | 2,838 | 8 |

- LLM에 넘기는 부모를 8개에서 5개로 줄이면 세 질문셋 모두에서 점수가 내려갑니다(all −5.0, 반복 편차 ±0.8보다 큼). 입력 토큰은 문항당 약 1,100개(−29%) 줄지만 비용 차이는 문항당 $0.0001 수준입니다. 1740ace의 k=8 결정이 유지됩니다.
- 자동 채점(gpt-6-luna, 채점 프롬프트 j3)은 사람 판정과 **30/30** 일치했습니다(3절). 기준 27/30을 넘습니다.
- 기준선의 반복 실행 차이는 jb_eval 3문항(T06·T09·T14)뿐이고, 질문셋별 점수 편차는 jb_eval ±1.4, dev·day1 0입니다.

## 2. 측정 조건

| 항목 | 값 |
| --- | --- |
| 코드 | HEAD `6c89f0d` (jb 코드는 `59bb9e2`와 같음, `pipelines/jb/` 핵심 파일 수정 없음). 작업 문서의 "기본 구성(1740ace)"은 그 뒤 커밋(`784c58d` 모델 카탈로그, `59bb9e2` QSG 색인·문장 거절 판정·프롬프트 v3 기본)까지 들어간 현재 기본값으로 쟀습니다. LLM 부모 8개(1740ace)는 그대로 들어 있습니다 |
| 색인 | `data/.indexes/jb/` `index_run_id cd74e310d9c0` (Dp_qsg, 다시 만들지 않음) |
| DEFAULTS | hybrid 1:1, abstain rrf_top1 < 0.0261, neighbor on(max 2), prompt v3, llm_evidence k 8 |
| 호출 | 서버 없이 `pipelines.jb.answer()`를 한 문항씩 차례로(동시 호출 없음) |
| 실행 | 구성마다 2회 × 91문항 (dev 10, jb_eval 51, day1 30). `baseline` 2회를 끝낸 뒤 `k5` 2회 |
| 정답 키 | dev·jb_eval은 질문셋의 `answer_hint`·`answerable`·`gold`. day1 질문셋(`eval/2026-11-23-day1-baseline.jsonl`)에는 이 값이 비어 있어 `eval/2026-11-24-answer-key-review-jb.jsonl`(6c89f0d, `key_answer`·`answerable`·`gold`)로 채웠습니다. day1은 답 있음 27 / 답 없음 3(D1-03, D1-18, D1-24) |
| 채점 | 답 없음 문항: 거절이면 correct, 응답이면 wrong. 답 있음 문항: 거절이면 wrong, 아니면 gpt-6-luna(reasoning low, JSON 스키마)에 질문·answer_hint·답변만 넘겨 correct/partial/wrong. 근거 본문은 넘기지 않음 |
| 지표 | Answer Acc = 평균(correct 1, partial 0.5, wrong 0), 전 문항. Evidence@5 = 답 있음·gold 있음 문항 중 gold 쪽이 응답 evidence 앞 5개 안에 있는 비율(거절하면 evidence가 비어 미적중). 대회 점수 추정 = 100 × (0.7 × Answer + 0.3 × Evidence) |
| 시간 | `answer()` 호출 전후 벽시계 시간(색인은 첫 호출 전에 적재) |
| 비용 | `usage` 토큰 × gpt-6-luna 입력 $0.10 / 출력 $0.50 per 1M (preflight_step3.py와 같은 단가). 질문 임베딩 비용은 `usage`에 없어 빠짐(문항당 약 $0.000001) |

## 3. 자동 채점과 사람 판정 일치

비교 대상은 저장된 day1 답변입니다. 답변을 새로 만들지 않고, 그 답변을 자동 채점해 사람 판정과 맞춥니다.

| 비교 대상 | 사람 판정 있는 문항 | j2 일치 | j3 일치 (채택) |
| --- | ---: | ---: | ---: |
| `eval/2026-11-24-answer-key-review-jb.jsonl` `verdict` (현재 색인 run, 30문항 모두 판정) | 30 | 28 | **30** |
| `eval/2026-11-23-day1-run2.jsonl` `jb_run2.verdict` | 8 (미확인 21, 보류 1 제외) | 8 | **8** |

- 작업 문서가 지정한 `jb_run2.verdict`는 30문항 중 8문항만 맞음/부분/틀림으로 판정되어 있어(미확인 21, D1-03 보류), 27/30 기준은 30문항이 모두 판정된 2026-11-24 채점 run으로 쟀습니다. 사람 판정 매핑: 맞음→correct, 부분→partial, 틀림→wrong.
- 첫 프롬프트 j2는 28/30이었습니다. 기준은 넘었지만 D1-15에서 채점 모델이 참조 답 앞머리의 쪽 표기("…630쪽 (인쇄 623쪽).")를 답의 수치로 읽어 wrong을 줬고, 정답 키 대부분이 같은 형식이라 프롬프트를 고쳤습니다(j3: 쪽 표기는 위치이지 값이 아님, "확정할 수 없음"을 밝히고 조건이 붙은 수치를 덧붙인 답은 단정이 아님). D1-10(j2 partial)도 함께 맞았습니다.
- 채점 캐시 키는 (질문 id, 답변 문장, answer_hint, 채점 프롬프트 버전)입니다. 프롬프트를 고치면 이전 판정을 재사용하지 않습니다.

`eval/2026-11-24-answer-key-review-jb.jsonl` (j3):

| id | 사람 | 자동 | 출처 | 일치 |
| --- | --- | --- | --- | --- |
| D1-01 | correct | correct | llm | O |
| D1-02 | correct | correct | llm | O |
| D1-03 | wrong | wrong | 규칙(답 없음·응답) | O |
| D1-04 | correct | correct | llm | O |
| D1-05 | partial | partial | llm | O |
| D1-06 | correct | correct | llm | O |
| D1-07 | wrong | wrong | llm | O |
| D1-08 | correct | correct | llm | O |
| D1-09 | correct | correct | llm | O |
| D1-10 | correct | correct | llm | O |
| D1-11 | correct | correct | llm | O |
| D1-12 | correct | correct | llm | O |
| D1-13 | correct | correct | llm | O |
| D1-14 | correct | correct | llm | O |
| D1-15 | correct | correct | llm | O |
| D1-16 | correct | correct | llm | O |
| D1-17 | correct | correct | llm | O |
| D1-18 | wrong | wrong | 규칙(답 없음·응답) | O |
| D1-19 | correct | correct | llm | O |
| D1-20 | correct | correct | llm | O |
| D1-21 | correct | correct | llm | O |
| D1-22 | correct | correct | llm | O |
| D1-23 | correct | correct | llm | O |
| D1-24 | correct | correct | 규칙(답 없음·거절) | O |
| D1-25 | correct | correct | llm | O |
| D1-26 | correct | correct | llm | O |
| D1-27 | correct | correct | llm | O |
| D1-28 | correct | correct | llm | O |
| D1-29 | correct | correct | llm | O |
| D1-30 | correct | correct | llm | O |

`eval/2026-11-23-day1-run2.jsonl` (사람 판정 있는 8문항, j3): D1-05 partial/partial, D1-06·D1-07·D1-08·D1-17·D1-22·D1-30 correct/correct, D1-10 wrong/wrong → 8/8.

한계: 2026-11-24 채점 run의 판정은 같은 정답 키 검토에서 나온 것이라, 정답 키 문장과 판정 기준이 잘 맞는 편입니다. 다른 표현의 답이 많아지는 Step 5(리라이트) 이후에는 판정이 바뀐 문항을 사람이 몇 개 표본으로 다시 확인하는 것이 좋습니다.

## 4. 지표표 (구성 × 질문셋)

값은 2회 평균, 괄호는 실행별 값입니다.

| 구성 | 질문셋 | 문항 | Answer Acc | Evidence@5 | 대회 점수 추정 | P50 s | P95 s | 입력 토큰/문항 | 출력 토큰/문항 | 비용 USD/문항 | 판정 바뀐 문항 |
| --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | dev | 10 | 1.000 (1.000 / 1.000) | 0.875 (0.875 / 0.875) | 96.2 (96.2 / 96.2) | 1.81 | 2.60 | 4,325 | 25.5 | 0.00045 | 0 |
| baseline | jb_eval | 51 | 0.853 (0.873 / 0.833) | 0.674 (0.674 / 0.674) | 79.9 (81.3 / 78.6) | 2.16 | 3.35 | 3,683 | 69.8 | 0.00040 | 3 |
| baseline | day1 | 30 | 0.950 (0.950 / 0.950) | 0.889 (0.889 / 0.889) | 93.2 (93.2 / 93.2) | 2.04 | 3.56 | 4,349 | 52.1 | 0.00046 | 0 |
| baseline | **all** | 91 | 0.901 (0.912 / 0.890) | 0.765 (0.765 / 0.765) | **86.0** (86.8 / 85.3) | 2.08 | 3.35 | 3,973 | 59.1 | 0.00043 | 3 |
| k5 | dev | 10 | 0.900 (0.900 / 0.900) | 0.875 (0.875 / 0.875) | 89.2 (89.2 / 89.2) | 1.65 | 3.53 | 3,087 | 24.9 | 0.00032 | 0 |
| k5 | jb_eval | 51 | 0.784 (0.804 / 0.765) | 0.641 (0.652 / 0.630) | 74.1 (75.8 / 72.4) | 2.11 | 3.39 | 2,614 | 68.7 | 0.00030 | 5 |
| k5 | day1 | 30 | 0.908 (0.950 / 0.867) | 0.889 (0.889 / 0.889) | 90.2 (93.2 / 87.3) | 1.89 | 3.25 | 3,137 | 44.0 | 0.00034 | 3 |
| k5 | **all** | 91 | 0.838 (0.863 / 0.813) | 0.747 (0.753 / 0.741) | 81.1 (83.0 / 79.1) | 1.99 | 3.39 | 2,838 | 55.7 | 0.00031 | 8 |

Evidence@5 분모: dev 8, jb_eval 46, day1 27 (답 있음·gold 있음).

### 거절 혼동표 (run1 / run2)

| 구성 | 질문셋 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답 |
| --- | --- | --- | --- | --- | --- |
| baseline | dev | 8 / 8 | 0 / 0 | 2 / 2 | 0 / 0 |
| baseline | jb_eval | 43 / 44 | 3 / 2 | 5 / 5 | 0 / 0 |
| baseline | day1 | 26 / 26 | 1 / 1 | 3 / 3 | 0 / 0 |
| baseline | all | 77 / 78 | 4 / 3 | 10 / 10 | 0 / 0 |
| k5 | dev | 8 / 8 | 0 / 0 | 2 / 2 | 0 / 0 |
| k5 | jb_eval | 41 / 40 | 5 / 6 | 5 / 4 | 0 / 1 |
| k5 | day1 | 26 / 26 | 1 / 1 | 3 / 2 | 0 / 1 |
| k5 | all | 75 / 74 | 6 / 7 | 10 / 8 | 0 / 2 |

- 거절 사유: baseline LLM 거절(`llm_no_answer`) 13 / 12, 모델 규칙 거절(`unknown_model`) 1 / 1. 점수 거절(`low_score`)은 두 구성 모두 0건입니다.
- baseline 부당 거절: E07, N04, D1-07 (두 번 모두), T11 (run1만). 모두 LLM 거절입니다. → Step 2(거절 정책) 대상.
- k5 부당 거절: 위에 더해 T07, T08 (두 번 모두), E12 (run2), D1-10 (run2). 근거 부모가 6~8위에 있던 문항이 LLM 입력에서 빠져 거절로 바뀐 것으로 보입니다.

### 기준선의 남은 오답 (id)

| 판정 | run1 | run2 |
| --- | --- | --- |
| wrong | E04, E07, N04, T05, T07, T11, D1-07 | E04, E07, N04, T05, T07, T09, T11, D1-07 |
| partial | E11, D1-05 | E11, T06, T14, D1-05 |

Evidence@5 미적중(두 실행 같음, 19문항): DEV-06, Q08, E02, E03, E04, E06, E07, E11, N04, T05, T07, T09, T10, T11, T14, T17, D1-07, D1-22, D1-30. 이 중 E07·N04·D1-07(·T11 run1)은 거절해서 evidence가 비어 미적중입니다.

## 5. 반복 실행 사이에 판정이 바뀐 문항

| 구성 | 판정이 바뀐 문항 (run1/run2) | 거절 여부가 바뀐 문항 |
| --- | --- | --- |
| baseline | T06 (correct/partial), T09 (correct/wrong), T14 (correct/partial) | T11 |
| k5 | D1-03 (correct/wrong), D1-05 (correct/partial), D1-10 (correct/wrong), N08 (correct/wrong), T05 (partial/wrong), T06 (correct/partial), T09 (correct/partial), T13 (partial/correct) | D1-03, D1-07, D1-10, E12, N08 |

- baseline의 T11은 run1에서 거절(wrong), run2에서 답했지만 wrong이라 판정은 같습니다.
- 1일차 결과에서 비결정성 문항으로 적었던 D1-05·D1-10은 baseline 2회에서는 판정이 같았고(D1-05 partial 둘 다, D1-10 correct 둘 다), k5에서는 다시 흔들렸습니다.
- 같은 답변 문장은 채점 캐시를 쓰므로, 판정 차이는 답변 문장이 바뀐 경우에만 생깁니다(채점 쪽 비결정성은 제외됨).

## 6. baseline → k5 문항별 판정 변화

| id | 질문셋 | baseline | k5 | 점수 변화 | Evidence@5 baseline | Evidence@5 k5 |
| --- | --- | --- | --- | ---: | --- | --- |
| D1-03 | day1 | correct/correct | correct/wrong | −0.50 | - | - |
| D1-05 | day1 | partial/partial | correct/partial | +0.25 | O/O | O/O |
| D1-10 | day1 | correct/correct | correct/wrong | −0.50 | O/O | O/x |
| D1-30 | day1 | correct/correct | partial/partial | −0.50 | x/x | x/x |
| DEV-06 | dev | correct/correct | wrong/wrong | −1.00 | x/x | x/x |
| E12 | jb_eval | correct/correct | wrong/wrong | −1.00 | O/O | O/x |
| N08 | jb_eval | correct/correct | correct/wrong | −0.50 | - | - |
| T05 | jb_eval | wrong/wrong | partial/wrong | +0.25 | x/x | x/x |
| T08 | jb_eval | correct/correct | wrong/wrong | −1.00 | O/O | x/x |
| T09 | jb_eval | correct/wrong | correct/partial | +0.25 | x/x | x/x |
| T13 | jb_eval | correct/correct | partial/correct | −0.25 | O/O | O/O |
| T14 | jb_eval | correct/partial | partial/partial | −0.25 | x/x | x/x |
| T16 | jb_eval | correct/correct | partial/partial | −0.50 | O/O | O/O |
| T17 | jb_eval | correct/correct | partial/partial | −0.50 | x/x | x/x |

좋아진 문항 3개(+0.25씩), 나빠진 문항 11개. D1-30(근거 부모가 8위)과 DEV-06·T17처럼 evidence 5쪽 밖의 부모로 답하던 문항, T16처럼 6~8위 부모의 보충 내용이 필요했던 문항이 k5에서 나빠졌습니다. Evidence@5 차이는 k 자체가 아니라 거절(evidence 빈 목록)이 늘어서 생긴 것입니다(D1-10, E12, T08).

## 7. 비용

| 항목 | 토큰 | 비용 |
| --- | --- | ---: |
| baseline 답변 2회 × 91 | 입력 약 723k / 출력 약 10.8k | 약 $0.078 |
| k5 답변 2회 × 91 | 입력 약 517k / 출력 약 10.1k | 약 $0.057 |
| 채점 (baseline 130회 + k5 101회 호출) | 입력 176k / 출력 14.4k | 약 $0.025 |
| 일치 확인 (j2·j3 각 49회 호출) | 입력 68k / 출력 5.2k | 약 $0.009 |

채점 토큰은 답변 `usage`와 따로 셉니다(summary의 "채점" 줄). 채점은 평가용이며 `answer()`·`--serve` 경로에서 부르지 않습니다.

## 8. 하네스 사용법

```
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config baseline --repeat 2
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config k5 --repeat 2 --override '{"llm_evidence": {"k": 5}}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --compare baseline k5
```

- 그 밖의 모드: `--agreement`(자동·사람 판정 일치), `--config NAME --report-only`(실행 없이 다시 채점·집계), `--no-judge`(실행만), `--sets`(질문셋 경로, 기본 3종), `--key`(정답 키).
- 출력: `data/.eval/stage4/<구성>/run<N>.jsonl`(문항별 id·answer·abstained·evidence·retrieved_chunk_ids·usage·seconds·abstain_reason·generation·answer_kind·rrf_top1·verdict; 질문 문장은 저장하지 않음), `config.json`(덮어쓴 옵션, 적용된 DEFAULTS, 커밋, index_run_id), `summary.md/json`, `data/.eval/stage4/judge_cache.jsonl`, `agreement.md`, `compare_A_vs_B.md`. 모두 Git 무시 대상입니다.
- 같은 구성 이름으로 다시 실행하면 run 번호를 이어 붙입니다. 덮어쓴 옵션이나 질문셋이 다르면 실행을 거부합니다(다른 구성 이름을 쓰세요).
- `--override`는 `jb.DEFAULTS`와 import 때 거기서 복사된 모듈 상수(`LLM_EVIDENCE_K`, `ABSTAIN_*`, `PROMPT_VERSION`, `NEIGHBOR`, `RERANK`)를 함께 바꾸고, 실행 뒤 둘 다 원래 객체로 되돌립니다(복원 확인 assert 포함). `retriever`·`chunking`·`embedder`·`hybrid`는 answer()가 색인 메타에서 읽으므로 덮어쓰기를 거부합니다. 새 Step이 DEFAULTS에 추가하는 키는 DEFAULTS에만 들어가므로, 그 Step의 코드가 호출 시점에 DEFAULTS를 읽어야 효과가 있습니다(아니면 `DERIVED` 표에 상수를 추가).
