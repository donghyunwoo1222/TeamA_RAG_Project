# jb 4단계 Step 3: 인용 부모를 evidence로 올리기

2026-11-24 · 브랜치 `jb/pipeline-dev` · 작업 문서: [docs/jb-stage4-generation-tasks.md](../../../docs/jb-stage4-generation-tasks.md) Step 3 · 평가: `stage4_eval.py`, 분석: `stage4_cited_evidence.py`

## 1. 요약

| 구성 | Answer Acc | Evidence@5 | 대회 점수 추정 | 출력 토큰/LLM 호출 | 입력 토큰/LLM 호출 | 인용 줄 실패율 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `retrieval` (지금 동작) | 0.896 | 0.759 | 85.5 | 59.0 | 4,063 | - |
| **`cited_first`** | 0.898 | **0.821** | **87.5** | 78.7 (+19.7) | 4,133 (+70) | **1/151 (0.7%)** |

- Evidence@5가 +0.062(세 질문셋 전체) 오르고, **떨어진 문항은 없습니다**. 2회 모두 Evidence를 새로 맞힌 문항은 DEV-06, T17, D1-10, D1-22, D1-30입니다.
- **D1-30**: LLM이 2회 모두 `[7]`(= `MAN-LASER-CVL2508#p625#02`)을 인용했고, L625가 evidence 1위로 올라왔습니다(2회 모두 O).
- **D1-07**: 해결되지 않았습니다. 값(I458 ADF 최대 매수)이 담긴 부모가 LLM 입력 8개 안에 없습니다. 그래서 모델은 "확인되지 않습니다"라고 답하고 무관한 근거([1] I64)를 인용합니다. 이 문제는 인용이 아니라 검색에서 생깁니다(Step 2 4.1절과 같은 결론). run2에서 Evidence가 맞은 것은 답변이 거절로 분류되지 않아 검색 순위 evidence(I459 포함)가 남았기 때문입니다. 인용 덕분이 아닙니다. Step 5(리라이트)로 넘깁니다.
- Answer Accuracy는 사실상 같습니다(+0.003). 다만 T09는 `retrieval`에서 2/2 correct였는데 `cited_first`에서는 두 구성(`s3_cited`, `s3_cited2`) 4회 모두 wrong이었습니다(4.2절).
- 출력 토큰은 LLM 호출당 +19.7개(+33%)입니다. 인용 줄 자체는 5~8 토큰이라, 나머지는 추론 토큰이 늘어난 것으로 보입니다. 비용으로는 질문당 약 $0.00001이라 무시할 수 있습니다. 입력은 규칙 5 문장이 바뀌어 +70 토큰 늘었습니다.
- 기본값은 바꾸지 않았습니다(`DEFAULTS["evidence_order"] = "retrieval"`). 공통 조건에 따라 Step 7에서 정합니다. 이 결과로는 **`cited_first` 채택을 추천**하며, T09는 사람이 확인해야 합니다.

## 2. 구현

| 항목 | 내용 |
| --- | --- |
| 옵션 | `DEFAULTS["evidence_order"]`: `"retrieval"`(기본, 지금 동작) \| `"cited_first"`. answer() 시점에 읽고, `check_defaults()`가 값을 검사 |
| 프롬프트 (`cited_first`일 때만) | `generate.answer_prompt(..., cite=True)`: 기본 프롬프트 규칙 5("근거 번호나 쪽 번호는 답에 적지 않아도 됩니다")를 `PROMPT_RULE5_CITE`로 바꿈. 본문에는 번호를 쓰지 않고, 마지막 줄에 `근거: [2][7]`을 중요한 근거부터 쓰며, `[NO_ANSWER]`일 때는 쓰지 않음. 근거 블록 머리는 `[근거 N]` 대신 `[N]`. `retrieval`일 때는 프롬프트·답변 처리가 바뀌지 않음(테스트로 고정) |
| 인용 파싱 `parse_cited(text, count)` | 답변의 **마지막 줄 끝**에서 `근거: [..]`을 찾음. 혼자 있는 줄이든 마지막 문장 뒤에 붙은 경우든 읽음. `[2][7]`, `[2], [7]`, `[2, 7]`, `**근거:**` 형식 허용. 중복 번호는 첫 번째만 남기고, 1..N 밖 번호는 버림(`dropped`). 상태: `ok` / `missing` / `malformed`(혼자 있는 `근거:` 줄인데 대괄호 번호가 없음) / `out_of_range`(유효 번호 없음) |
| answer에서 삭제 | 번호를 읽은 인용(`ok`, `out_of_range`)만 지움. `missing`·`malformed`는 답 원문을 그대로 둠(`근거: 무선 … 안내되어 있습니다`처럼 답 내용일 수 있음) |
| 로그 | `generation.cite`, `generation.cited` = {status, numbers, dropped, line, parents, removed_chars}, `evidence_order` = {mode, applied, retrieval_pages} |
| evidence 구성 `cited_evidence()` | 인용된 LLM 근거(인용 순서, 붙은 인접 부모 포함)를 먼저 두고, 남은 자리를 지금의 검색 순위 evidence로 채움. 쪽 중복 제거와 5개 제한은 `merge_evidence()` 그대로 |
| 그대로 두는 경우 | 인용 줄 없음/형식 오류/유효 번호 없음 → 검색 순위. LLM 거절(`[NO_ANSWER]`, 문장 규칙), 점수 거절, 모델 거절 → 지금처럼 evidence []. 저소음 모드 추출 답변, 생성 오류 → 검색 순위 |
| 거절 판정 순서 | 인용 줄을 먼저 떼어 낸 뒤 `[NO_ANSWER]`·문장 규칙을 봄(`[NO_ANSWER]\n근거: [3]`은 표식만 있는 답으로 처리) |

## 3. 측정 방법

| 항목 | 값 |
| --- | --- |
| 코드·색인 | HEAD `66f28bc` + 이번 변경, 색인 `c67385d13a0b`, 기본 구성(v3 + 문장 규칙 on + t 0.0261, llm_evidence k 8, neighbor on) |
| 실행 | `s3_retrieval` = `{"evidence_order": "retrieval"}`, `s3_cited2` = `{"evidence_order": "cited_first"}`, 세 질문셋(dev 10, jb_eval 51, day1 30) × 2회, 차례로 실행 |
| 첫 시도 `s3_cited` | 첫 파서는 "혼자 있는 마지막 줄"만 읽었습니다. 그래서 인용 줄 실패율이 14.1% / 18.4%였습니다(5절). 파서를 고친 뒤 `s3_cited2`로 다시 쟀고, 1절과 4절의 수치는 `s3_cited2` 기준입니다 |
| 채점 | Step 1의 j3 자동 채점(gpt-6-luna, 캐시) |
| 재현 | `.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cited_evidence.py --a s3_retrieval --b s3_cited2` → `data/.eval/stage4/cited_analysis.md/json` |

## 4. 비교표

값은 2회 평균, 괄호는 실행별 값입니다. 토큰은 답변 LLM을 부른 문항만 평균했습니다.

| 질문셋 | 지표 | retrieval | cited_first | 차이 |
| --- | --- | --- | --- | ---: |
| dev | Answer Acc | 1.000 (1.000 / 1.000) | 1.000 (1.000 / 1.000) | +0.000 |
| dev | Evidence@5 | 0.875 (0.875 / 0.875) | 1.000 (1.000 / 1.000) | +0.125 |
| dev | 대회 점수 추정 | 96.2 | 100.0 | +3.8 |
| dev | 출력 토큰/LLM 호출 | 25.3 | 30.6 | +5.3 |
| jb_eval | Answer Acc | 0.868 (0.882 / 0.853) | 0.848 (0.853 / 0.843) | -0.020 |
| jb_eval | Evidence@5 | 0.674 (0.674 / 0.674) | 0.696 (0.696 / 0.696) | +0.022 |
| jb_eval | 대회 점수 추정 | 81.0 | 80.2 | -0.7 |
| jb_eval | 출력 토큰/LLM 호출 | 76.3 | 90.4 | +14.1 |
| day1 | Answer Acc | 0.908 (0.883 / 0.933) | 0.950 (0.950 / 0.950) | +0.042 |
| day1 | Evidence@5 | 0.870 (0.852 / 0.889) | 0.981 (0.963 / 1.000) | +0.111 |
| day1 | 대회 점수 추정 | 89.7 | 95.9 | +6.2 |
| day1 | 출력 토큰/LLM 호출 | 42.0 | 75.7 | +33.7 |
| **all** | **Answer Acc** | 0.896 (0.896 / 0.896) | 0.898 (0.901 / 0.896) | +0.003 |
| **all** | **Evidence@5** | 0.759 (0.753 / 0.765) | 0.821 (0.815 / 0.827) | **+0.062** |
| **all** | **대회 점수 추정** | 85.5 (85.3 / 85.7) | 87.5 (87.5 / 87.5) | **+2.0** |
| all | 출력 토큰/LLM 호출 | 59.0 | 78.7 | +19.7 |
| all | 입력 토큰/LLM 호출 | 4,063 | 4,133 | +70 |

### 4.1 바뀐 문항 (id만)

| id | 질문셋 | Evidence@5 retrieval | Evidence@5 cited_first | 판정 retrieval | 판정 cited_first |
| --- | --- | --- | --- | --- | --- |
| DEV-06 | dev | x/x | O/O | correct/correct | correct/correct |
| E12 | jb_eval | O/O | O/O | correct/correct | partial/correct |
| N04 | jb_eval | x/x | x/x | partial/partial | wrong/wrong |
| N05 | jb_eval | O/O | O/O | partial/partial | correct/correct |
| N09 | jb_eval | O/O | O/O | correct/partial | correct/correct |
| T05 | jb_eval | x/x | x/x | partial/wrong | partial/partial |
| T06 | jb_eval | O/O | O/O | correct/correct | correct/partial |
| T07 | jb_eval | x/x | x/x | partial/wrong | wrong/wrong |
| T09 | jb_eval | x/x | x/x | correct/correct | wrong/wrong |
| T14 | jb_eval | x/x | x/x | partial/partial | correct/correct |
| T17 | jb_eval | x/x | O/O | correct/correct | correct/partial |
| D1-03 | day1 | - | - | wrong/correct | correct/correct |
| D1-07 | day1 | x/x | x/O | wrong/wrong | wrong/wrong |
| D1-10 | day1 | x/O | O/O | wrong/correct | correct/correct |
| D1-22 | day1 | x/x | O/O | correct/partial | correct/correct |
| D1-30 | day1 | x/x | O/O | correct/correct | correct/correct |

- Evidence@5가 바뀐 문항: DEV-06, T17, D1-07, D1-10, D1-22, D1-30. 모두 x → O 방향이고, O → x는 0건입니다.
- 판정이 바뀐 문항: E12, N04, N05, N09, T05, T06, T07, T09, T14, T17, D1-03, D1-10, D1-22. 이 중 좋아진 문항은 N05, N09, T05, T14, D1-03, D1-10, D1-22이고, 나빠진 문항은 E12(1회), N04, T06(1회), T07, T09, T17(1회)입니다.

### 4.2 나빠진 문항 원인

- **T09** (correct 2/2 → wrong 2/2. 첫 시도 `s3_cited`까지 합치면 4/4 wrong): `retrieval`은 "아니요. … 기능이 설명되어 있지 않습니다"처럼 없다고 결론을 냈습니다. `cited_first`는 "확인되지 않습니다"에서 멈추거나(wrong) 거절했습니다(1회). 이때 출력 토큰도 183~236개로 평소보다 많았습니다. 프롬프트가 바뀐 영향으로 보이고, LLM 변동만으로 설명하기는 어렵습니다. 검색에서도 gold 쪽이 빠진 문항이라(Evidence x/x), 답의 근거가 원래 약했습니다.
- **N04** (partial → wrong): 두 구성 모두 "확인되지 않습니다"라고 답했습니다. 채점이 부가 문장("무선 설정만 안내")을 partial로 볼지에 따라 판정이 갈렸습니다. Step 2에서도 run마다 바뀌던 문항이고, 원인은 검색 실패(L627 없음)입니다.
- T07은 retrieval에서도 partial/wrong으로 흔들리던 문항입니다. E12, T06, T17은 1회씩만 바뀌었습니다.

### 4.3 확인 문항 D1-07, D1-30

| id | run | gold | retrieval evidence | cited_first evidence | 인용 → 부모 | 판정 retrieval / cited_first |
| --- | --- | --- | --- | --- | --- | --- |
| D1-07 | 1 | I458, I459 | (거절) | (거절) | 거절이라 인용 없음 | wrong / wrong |
| D1-07 | 2 | I458, I459 | (거절) | I64, **I459**, I298, I316, I460 | [1] `MAN-INKJET-CVT830#p64#01` | wrong / wrong |
| D1-30 | 1 | L625, L626 | L224, L157, L554, L254, L214 | **L625**, L224, L157, L554, L254 | [7] `MAN-LASER-CVL2508#p625#02` | correct / correct |
| D1-30 | 2 | L625, L626 | L224, L157, L554, L254, L214 | **L625**, L224, L157, L554, L254 | [7] `MAN-LASER-CVL2508#p625#02` | correct / correct |

- D1-30은 의도대로 동작했습니다. 8개 중 7위였던 근거 부모가 인용을 거쳐 evidence 1위가 됐습니다.
- D1-07은 LLM 입력에 값이 없으므로, 모델이 인용할 올바른 부모도 없습니다. 검색 실패이며 Step 5·6에서 다룹니다.

## 5. 인용 줄 상태와 실패 사례

LLM이 답한 문항(거절 제외) 중 인용 줄을 읽지 못한 비율입니다.

| 구성 (파서) | run | LLM 답변 | ok | missing | malformed | out_of_range | 실패율 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `s3_cited` (혼자 있는 줄만) | run1 | 78 | 67 | 11 | 0 | 0 | 14.1% |
| `s3_cited` | run2 | 76 | 62 | 14 | 0 | 0 | 18.4% |
| `s3_cited2` (문장 뒤도 허용) | run1 | 76 | 76 | 0 | 0 | 0 | 0.0% |
| `s3_cited2` | run2 | 75 | 74 | 1 | 0 | 0 | 1.3% |

실패 사례:

| 구성 | id | 모양 | 처리 |
| --- | --- | --- | --- |
| `s3_cited` | DEV-03, DEV-05(×2), DEV-07, E03(×2), E06(×2), E11, N06, T02, T03, T07, D1-04, D1-05, D1-13, D1-15, D1-16, D1-17, D1-21, D1-28, D1-30(×2) | 줄을 바꾸지 않고 마지막 문장 뒤에 붙임: `… 270 W입니다. 근거: [1]` (23건) | 파서 수정: 마지막 줄 끝의 `근거: [..]`도 읽음. 이 23건의 저장된 답에는 그때 `근거: [n]` 꼬리가 그대로 남아 있었음 |
| `s3_cited` | N04 run2 | `… 확인되지 않습니다. 근거: 무선 네트워크 설정 방법만 안내되어 있습니다.` | 번호가 아니라 답 내용이므로 `missing`으로 두고 원문 유지(테스트로 고정) |
| `s3_cited` | D1-07 run2 | `… 안내되어 있습니다. [1]` (라벨 없이 번호만) | `missing`으로 둠. 라벨 없는 대괄호 번호는 메뉴 이름(`[OK]` 등)과 구분하기 어려워 읽지 않음 |
| `s3_cited2` | E06 run2 | `약 0.7 W입니다.근거: [1]` (마침표 뒤 공백 없음) | 실행 뒤 파서 수정: 마침표·물음표 바로 뒤도 허용(테스트 추가). 저장된 답에 적용하면 `ok [1]`. 지금 표의 수치는 수정 전 결과(이 1건은 검색 순위 evidence. E06은 두 구성의 Evidence 적중이 같음) |

`malformed`(혼자 있는 `근거:` 줄인데 번호가 없음)와 `out_of_range`(범위 밖 번호만 있음)는 실제 실행에서 나오지 않았습니다. 이 두 경우는 테스트로만 확인했습니다.

## 6. 테스트 (tests/test_jb.py)

- `test_parse_cited_line`: 정상(혼자 있는 줄, 빈 줄 뒤, `**근거:**`, `[3, 1]`, 문장 뒤, 마침표 바로 뒤, 절차 목록 마지막 줄 뒤), 중복(`[2][2][7][2]` → `[2, 7]`), 범위 밖(`[2][9][0]` → `[2]`과 버린 번호 `[9, 0]`, `[9]`만 있으면 `out_of_range`), 형식 오류(`근거: 2번, 7번`, `근거: 없음` → 원문 유지), 없음(라벨 없는 `[1]`, `근거: 문장`, 맨 앞 줄). answer에서 인용이 지워지는지도 확인합니다.
- `test_cited_evidence_order_and_limit`: 인용 순서가 맨 앞에 오는지, 붙은 인접 부모 쪽도 올라오는지, `_record`가 제거되는지, 5개 제한, 범위 밖 번호를 무시하는지, 같은 쪽 중복을 제거하는지 확인합니다.
- `test_cited_first_answer`: 프롬프트(규칙 5 교체, `[1]`~`[8]` 블록), 응답 answer에서 줄 삭제, evidence `[80, 20, 10, 30, 40]`, 로그 `generation.cited`(번호·부모)를 확인합니다. 줄이 없거나 형식이 틀리면 검색 순위와 원문을 유지하는지도 봅니다.
- `test_retrieval_order_keeps_prompt_and_answer`: 기본값이 `retrieval`인지, 그때 프롬프트·블록 머리·answer·evidence가 지금과 같은지 확인합니다.
- `test_cited_first_ignored_on_abstention`: `[NO_ANSWER]\n근거: [3]`, 거절 문장+인용 줄, 점수 거절 모두 evidence []와 거절 문장이 나오고 재정렬하지 않는지 확인합니다.
- `test_evidence_order_is_checked`: 잘못된 값이면 `check_defaults()`가 오류를 내는지 확인합니다.
- `.venv/Scripts/python.exe -m unittest discover -s tests`: 79개 OK.

## 7. Step 7에 넘길 것

- 추천: `evidence_order: "cited_first"`. 근거는 Evidence@5 +0.062(떨어진 문항 0), 대회 점수 추정 +2.0(run 간 편차 ±0.2보다 큼), 인용 줄 실패 0.7%입니다.
- 위험: T09가 4/4 wrong으로 나빠졌습니다(4.2절). 채택하기 전에 사람이 T09 답변을 확인하고, 필요하면 규칙 5 문구를 줄이는 변형(예: "중요한 근거부터" 삭제)을 2회 더 재 보는 것을 권합니다.
- Step 2 4.1절의 부당 거절 5건(E04, E07, N04, T11, D1-07)은 이번 변경으로 풀리지 않았습니다. 모두 값이 LLM 입력에 없는 검색 실패라 Step 5(리라이트)에서 다시 봅니다.
