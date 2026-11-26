# jb 복합 질문 Step 3: 하위 질문별 검색과 근거 자리 나누기

2026-11-25 · 브랜치 `jb/pipeline-dev` · 작업 목록: [docs/jb-compound-question-tasks.md](../../../docs/jb-compound-question-tasks.md) Step 3 · 기준선: [compound_baseline.md](compound_baseline.md)

비공개 규칙에 따라 이 문서에는 질문 문장을 쓰지 않고 id만 적습니다.

## 1. 만든 것

`DEFAULTS["compound"] = None`(기본 꺼짐) | `{"min_parents_per_part": 2, "min_pages_per_part": 1}`. `DEFAULTS["rewrite"] = {"mode": "decompose"}`와 함께 켜야 동작합니다.

| 위치 | 내용 |
| --- | --- |
| `run_search` | decompose의 parts가 2개 이상이면 `compound_search` 호출. 원 질문 전체 검색은 지금처럼 1회 함(로그 `stages.hybrid`, `compound.whole_top`, 점수 비교용). 원 질문 임베딩이 실패했거나(BM25 대체) 리라이트+임베딩이 `COMPOUND_START_LIMIT_S`(20초)를 넘기면 질문 전체 검색으로 돌아가고 `compound.skipped`에 이유를 남김 |
| `compound_search` | part마다 `part["query"]`를 임베딩(병렬, part당 1회, `embed_question`이므로 같은 질문 캐시 옵션도 그대로 적용)하고 BM25·벡터 모두 그 query로 Hybrid 검색. 모델 필터는 `part["models"]`(질문의 대상 모델과 겹치는 것), 없으면 원 질문의 모델. `rerank`가 켜져 있으면 part마다 `ask`로 gpt-6-luna 재정렬(병렬, part 점수가 임계값 미만이면 건너뜀). 이때 원 질문 전체의 재정렬은 하지 않음. 임베딩이 모두 실패하면 질문 전체 검색 결과를 그대로 씀 |
| `round_robin_pick` | 배분 규칙 하나로 세 곳에 씀. 1단계: part마다 상위 N개(깊이 순서: part1 1위, part2 1위, …, part1 2위 …). 다른 part가 이미 넣은 항목은 다시 넣지 않되 두 part 모두의 몫으로 셈. 2단계: 남은 자리를 part 순서대로 번갈아 채움(바닥난 part는 건너뜀) |
| LLM 입력 | 부모 단위로 `min_parents_per_part`개씩 먼저, 나머지는 번갈아 채움, `LLM_EVIDENCE_K`(측정 시 8)까지. 합친 순위를 `stages.compound`로 남기고, `attach_neighbors`는 지금처럼 그 뒤에 적용 |
| 응답 evidence | `compound_evidence`: part마다 `min_pages_per_part`쪽 먼저, 나머지는 번갈아(쪽 중복 제거, 5개). `cited_first`는 `compound_cited_evidence`를 씀: 인용 순서를 우선하되, 다른 part가 최소 쪽을 못 받게 되는 인용은 건너뛰고(`dropped_cited`) 그 part의 상위 쪽을 예약(`reserved`). 두 part의 부모가 같은 쪽에 있으면 그 쪽은 두 part 모두의 몫으로 셈 |
| `retrieved_chunk_ids` | part별 상위 작은 청크를 번갈아 채움(중복 없음, 20개) |
| 점수 거절 | 신호 = part별 `rrf_top1`의 최댓값(하나라도 임계값 이상이면 거절하지 않음). `signal.whole_rrf_top1`과 `compound.abstain_rule`(part별 값, whole 값, `parts_above`, `abstain`, `whole_would_abstain`)을 로그에 남김 |
| usage | part별 재정렬 토큰을 `compound.tokens`로 모아 응답 usage에 더함(분해 호출, 답변 호출과 함께) |
| 로그 `compound` | part별 ask·query·models·상위 chunk_id 5개와 점수·신호·재정렬 결과, `llm_parents`(부모, 넣은 part, 몫인 part들, 단계), `llm_parents_per_part`, `evidence`·`cited_evidence` 배분, 시간(`timings_ms.compound_embed / compound_rerank / compound`) |

parts가 1개이거나 분해 호출이 실패하면 지금 동작(질문 전체 검색 + 원래 재정렬)과 같습니다.

**보조 스크립트** (`.gitignore` 예외 추가)
- `compound_retrieval.py`: 이 문서의 비교 집계
- `compound_smoke.py`: 실제 API로 문항 몇 개 실행
- `compound_peek.py`: 문항 하나의 배분 로그 보기

**기존 도구 수정**
- `stage4_eval.py`: `compound`를 호출 시점 키로 등록
- `compound_metrics.py`: 순위 출처로 `stages.compound`를 가장 먼저 읽고, `--out` 옵션 추가

**테스트** (`tests/test_jb.py` `CompoundTest` 16개)
- 설정 검사
- part 2개·3개 배분, 최소 개수가 k보다 클 때
- 부모 중복(두 part 몫으로 셈), part 결과가 비었을 때, part 임베딩 실패, 모든 part 실패
- parts 1개 / 다른 리라이트 모드에서 지금 동작과 같은지, 시간 예산 초과 시 되돌아가는지
- 점수 거절 규칙(한 part만 높음 → 응답, 모두 낮음 → `low_score`)
- part별 재정렬(ask 사용, 토큰 합, 낮은 점수 part 건너뜀, 전체 재정렬 없음)
- evidence 5개·retrieved 20개 번갈아 채우기, LLM 입력 8개 배분, usage 합
- cited_first에서 part 최소 쪽 지키기, 같은 쪽을 두 part가 공유할 때

## 2. 측정 조건

**실행 명령**
- 구성별: `stage4_eval.py --repeat 2 --item-judge --sets compound_eval.jsonl portal31.jsonl eval/brother10-public-v2-answer-key-review.jsonl`
- 집계: `compound_retrieval.py --expand s3_expand --compound s3_compound --off cmp_off`

**비교한 두 구성** (같은 날·같은 코드에서 연달아 실행. 코드 6d8bf51 + 이 작업의 변경, 색인 `c67385d13a0b`)
- `s3_expand` = `{"rewrite": {"mode": "expand"}}`
- `s3_compound` = `{"rewrite": {"mode": "decompose"}, "compound": {"min_parents_per_part": 2, "min_pages_per_part": 1}}`

**공통 기본값.** 두 구성 모두 `config.json`의 `effective_defaults`로 확인했습니다.
- rerank gpt-6-luna top_n 20 child, evidence_order cited_first, prompt v3, **llm_evidence k 8**

**실행 결과 위치**
- `data/.eval/stage4/s3_expand/`, `data/.eval/stage4/s3_compound/`
- 집계: `data/.eval/compound_retrieval/compare.{md,json}`

## 3. 비교표 (각 2회)

| 구성 | 질문셋 | 문항 | Answer Acc run1 / run2 (평균) | Evidence@5 (평균) | 대회 점수 추정 | 판정 바뀐 문항 | P95 s | 입력 토큰/문항 | 출력 토큰/문항 | USD/문항 |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| expand | compound_eval | 32 | 0.969 / 0.969 (0.969) | 1.000 | 97.8 | 0 | 7.91 | 10,005 | 244.8 | 0.00112 |
| expand | portal31 | 31 | 0.952 / 0.952 (0.952) | 1.000 | 96.6 | 0 | 7.23 | 9,496 | 245.2 | 0.00107 |
| expand | 정답 키 50 | 50 | 0.950 / 0.980 (0.965) | 0.756 | 90.2 | 2 | 6.52 | 9,864 | 183.8 | 0.00108 |
| decompose + compound | compound_eval | 32 | 0.984 / 0.984 (0.984) | 1.000 | **98.9** | 2 | 9.77 | 15,753 | 329.8 | 0.00174 |
| decompose + compound | portal31 | 31 | 0.903 / 0.887 (0.895) | 0.926 | **90.4** | 3 | 7.49 | 11,263 | 264.5 | 0.00126 |
| decompose + compound | 정답 키 50 | 50 | 0.960 / 0.990 (0.975) | 0.778 | **91.6** | 3 | 7.40 | 12,214 | 216.3 | 0.00133 |

**거절 혼동표** (run1 / run2)
- expand
  - 답할 수 없는 9문항은 매 실행 거절
  - 부당 거절: 정답 키 1 / 0건(D1-10)
- decompose + compound
  - portal31 부당 거절: 2 / 2건
  - 답할 수 없는 portal-28: run2에서 응답(오답). 이 문항은 parts 1개로 분해돼 지금 동작으로 처리됐으므로, compound 배분과는 관계없는 답변 쪽 흔들림입니다(아래 4.2).

**판정이 바뀐 문항** (두 실행 사이)
- expand: D1-05, DEV-02
- decompose + compound: D1-05, D1-20, NEW-QSG-02, cmp-portal-18, cmp-portal-20, portal-15, portal-19, portal-28

**decompose 분해 결과** (실행마다 거의 같음, 호출 실패 0)

| 질문셋 | parts 1 | parts 2 | parts 3 | compound 적용 |
| --- | ---: | ---: | ---: | ---: |
| compound_eval | 0 | 29 | 3 | 32 |
| portal31 | 23 | 7~8 | 0~1 | 8 |
| 정답 키 50 | 32 | 17 | 1 | 18 |

시간 예산 때문에 건너뛴 경우는 0건, part 임베딩 실패도 0건입니다.

## 4. 결과 읽기

### 4.1 복합 질문 (compound_eval 32문항, 하위 항목 66개)

| 구성 | run | 항목 적중률 | 모든 항목 적중 문항 | 항목 답변률 | 항목 틀림 | 항목 빠짐 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| expand | run1 | 0.970 (64/66) | 30/32 | 0.970 | 0 | 2 |
| expand | run2 | 0.970 (64/66) | 30/32 | 0.970 | 0 | 2 |
| decompose + compound | run1 | **0.985 (65/66)** | 31/32 | 0.970 | 2 | 0 |
| decompose + compound | run2 | **0.985 (65/66)** | 31/32 | 0.985 | 1 | 0 |

**항목 적중률이 오른 문항**
- `cmp-portal-26`: 항목 2(레이저 p.505)가 두 실행 모두 LLM 입력 2위에 들어갔습니다. 항목 판정은 missing에서 answered로 바뀌었습니다.
- `cmp-NEW-10`: 항목 3(레이저 p.64)이 part 3의 2위로 들어갔습니다. 항목 판정은 missing에서 answered로 바뀌었습니다.
- Step 1에서 expand로도 남았던 빈 항목 2건이 둘 다 풀렸고, "항목 빠짐"은 0이 됐습니다.

**항목 적중률이 내려간 문항**
- `cmp-NEW-11`: 항목 2의 gold 쪽(잉크젯 p.460, 사양 표)이 8개 밖으로 밀렸습니다.
  - part 2의 query는 p.166·p.195 절을 찾았습니다. 답은 p.166 근거로 두 실행 모두 answered(정답)였습니다.
  - 지표상의 하락이며, 같은 값이 다른 쪽에도 있는 경우입니다.

**항목이 틀린 문항** (검색은 맞음)
- `cmp-portal-18` run1: 두 항목의 gold 부모(p.55#01, p.55#02)가 LLM 입력 1·2위에 있었고, 답변도 그 둘을 인용했습니다. 그런데도 두 항목 모두 wrong입니다. run2는 정답이었습니다.
- `cmp-portal-20` run2: 한 항목이 wrong입니다.
- 둘 다 답변 생성 쪽 흔들림이라 Step 4(항목별 답변 프롬프트)의 대상입니다.

### 4.2 단일 질문 (parts 1개, 110행)

- **검색은 바뀌지 않았습니다.** compound가 적용되지 않은 110행 모두, 질문 전체 Hybrid 순위(재정렬 전 50개)가 리라이트 끔(`cmp_off`, Step 1)과 같았습니다. 단위 테스트로도 고정했습니다.
- 리라이트 끔과 판정을 비교하면 문항 55개 중 51개가 같았습니다.
  - 좋아진 문항: D1-05, D1-10
  - 나빠진 문항: D1-20, portal-28
  - 검색이 같으므로 재정렬·답변 LLM의 흔들림입니다.
- **expand와 비교하면 단일 질문이 손해를 봅니다.** decompose는 query를 parts 2개 이상일 때만 쓰므로, 단일 질문은 리라이트를 끈 것과 같은 검색이 됩니다.
  - portal-03·09는 expand에서 두 실행 모두 정답이었지만, 이번에는 두 실행 모두 오답이었습니다. Step 1의 리라이트 끔에서도 두 문항은 부당 거절이었습니다.
  - portal31 대회 점수 추정이 96.6에서 90.4로 떨어진 것은 주로 이 때문입니다.
  - 복합 질문 처리 자체가 일으킨 손해는 아닙니다.

### 4.3 점수 거절 규칙

- compound가 적용된 116행에서 part 중 하나라도 임계값 아래였던 행은 1건입니다.
- 원 질문 전체의 신호였다면 거절했을 행(`whole_would_abstain`)은 0건입니다.
- 이번 질문셋에서는 규칙이 결과를 바꾸지 않았고, 동작은 단위 테스트로 확인했습니다.

## 5. 시간·토큰 증가

compound가 적용된 문항(58문항 × 2회 = 116행)과 나머지를, 같은 문항끼리 비교했습니다.

| 구성 | 대상 | 행 | 평균 s | P95 s | 입력 토큰/문항 | 출력 토큰/문항 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| expand | compound 적용 문항 | 116 | 5.40 | 7.85 | 9,993 | 245.9 |
| decompose + compound | compound 적용 문항 | 116 | 6.36 (+0.96) | 8.90 (+1.05) | 15,720 (+5,727, +57%) | 344.1 (+98) |
| expand | 나머지 | 110 | 5.06 | 6.48 | 9,602 | 188.4 |
| decompose + compound | 나머지 | 110 | 4.80 | 6.53 | 10,040 (+438) | 174.7 |

- **토큰 증가의 원인**: 대부분 part별 재정렬입니다. 호출 1회에 입력 약 4.5~5.3k 토큰이 들고, parts 수만큼 호출합니다. 원 질문 전체의 재정렬 1회는 하지 않습니다.
  - 나머지 문항의 +438 토큰은 decompose 프롬프트가 expand보다 길어서 생깁니다(용어 대응 예시 포함).
- **compound 적용 행의 단계별 시간** (평균 / P95 s)

  | 단계 | 평균 | P95 |
  | --- | ---: | ---: |
  | 분해 호출 | 2.15 | 3.09 |
  | part 임베딩 | 0.25 | 0.45 |
  | part 재정렬(병렬) | 2.04 | 3.44 |
  | compound 전체 | 2.30 | 3.81 |
  | 답변 생성 | 1.90 | 2.97 |
  | 문항 전체 | 6.36 | 8.90 |

  P95는 전 질문셋에서 10초 미만이었고, 60초 제한에 여유가 큽니다.
- **비용**: compound_eval 문항당 $0.00112에서 $0.00174로 늘었습니다(+55%). portal31·정답 키는 +18~23%입니다.

## 6. 정리와 Step 6에 넘길 점

- **복합 질문**: decompose + compound는 compound_eval에서 대회 점수 추정을 97.8에서 98.9로 올렸습니다.
  - 항목 적중률 0.970 → 0.985, 항목 빠짐 2 → 0
  - 겨냥한 빈틈(다른 절에 있는 2·3번째 항목: cmp-portal-26, cmp-NEW-10)이 풀렸습니다.
  - 정답 키 50에서도 90.2 → 91.6이었지만, 실행 편차(expand 88.5~91.9) 안의 차이입니다.
- **단일 질문**: expand의 검색어 덧붙임 효과를 잃습니다(portal31 96.6 → 90.4, portal-03·09).
  - Step 6에서 이 구성을 expand와 비교하려면 parts 1개일 때 `rewrite.expand_text(question, [part["query"]])`로 검색하는 선택지를 검토해야 합니다. 추가 LLM 호출은 없습니다.
  - 이 작업 지시("parts가 1개면 지금 동작과 같게")에 따라 이번에는 만들지 않았습니다.
- **비용**: compound 적용 문항은 입력 토큰이 약 57% 늘었습니다. part별 재정렬을 끄거나 top_n을 줄이는 선택지는 측정하지 않았습니다.
- **k 3 주의**: 이 측정이 끝난 뒤, 작업 트리의 `DEFAULTS["llm_evidence"]`가 다른 작업에서 k 3으로 바뀌어 있습니다(이 작업이 바꾼 것이 아님).
  - k 3에서는 parts 2개 × `min_parents_per_part` 2 = 4가 자리 수를 넘습니다. 그래서 1단계가 잘려 part1 2개 + part2 1개가 됩니다.
  - parts 3개면 part마다 1개씩입니다.
  - k 3에서 compound를 쓰려면 다시 측정하고, `min_parents_per_part` 1을 검토해야 합니다.

---

# Step 4: 항목별 답변 프롬프트

## 7. 만든 것

**옵션** `DEFAULTS["compound"]["answer_parts"]` (bool, 없으면 False; `check_compound`가 bool인지 검사). compound 검색이 실제로 돈 질문(decompose parts 2개 이상)에서만 답변 호출이 바뀝니다.

- `generate.py`
  - `PARTS_LABEL`, `parts_header(asks)`: ask가 2개 이상이면 `"[답할 항목] (1) … (2) …"`, 아니면 빈 문자열
  - `PROMPT_RULE_COMPOUND`, `compound_prompt(system)`: 시스템 프롬프트 맨 끝에 다음 번호 규칙으로 붙임. `PROMPT_VERSION`(v3)은 그대로이고, 로그의 `prompt_version`도 v3입니다.
- `__init__.py`
  - `build_messages(..., asks, owners)`: 사용자 메시지 맨 앞에 항목 목록, 근거 머리에 `[근거 3] (항목 2) 문서 …`(cite 모드는 `[3] (항목 2) 문서 …`). 두 part가 공유한 부모는 `(항목 2, 1)`, 소유 정보가 없는 부모(이웃 첨부 등)는 표시 없음.
  - `llm_answer` / `_answer`: `compound["owners"]`와 `rewrite.parts[].ask`를 넘김. 로그 `generation.answer_parts`에 항목 수(아니면 0).
  - 거절 판정(`is_refusal`)은 바꾸지 않았습니다.
- 집계 스크립트 `artifacts/compound_answer.py` (`.gitignore` 예외 추가)

**테스트** (`CompoundAnswerPromptTest`, 5개)
- parts 0·1개(공백 ask 포함)이면 시스템·사용자 메시지가 기존과 글자까지 같고, 항목 목록·규칙·`(항목` 표시가 없음
- parts 2개면 항목 목록이 사용자 메시지 맨 앞, 규칙이 마지막 번호 규칙, 근거 표시(단독·공유·없음), cite 라벨에서도 표시
- `answer_parts` 설정 검사
- 한 항목만 "설명서에서 확인되지 않습니다"인 답은 `alternative_rule` 켜고 끔 모두 거절이 아님

## 8. 측정 조건

- 구성 `s4_answer_parts` = Step 3의 `s3_compound` + `"answer_parts": true`. Step 3과 맞추려고 `"llm_evidence": {"k": 8}`을 명시했습니다(작업 트리 기본값은 k 3).
- `stage4_eval.py --config s4_answer_parts --repeat 2 --item-judge --sets compound_eval.jsonl portal31.jsonl`
- 비교: `stage4_eval.py --compare s3_compound s4_answer_parts`, `compound_answer.py --a s3_compound --b s4_answer_parts`
- 색인 `c67385d13a0b`, 결과 `data/.eval/stage4/s4_answer_parts/`

## 9. 결과 (각 2회)

| 구성 | 질문셋 | Answer Acc run1 / run2 (평균) | Evidence@5 (평균) | 대회 점수 추정 | 판정 바뀐 문항 | P95 s | 입력 토큰/문항 | 출력 토큰/문항 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Step 3 | compound_eval | 0.984 / 0.984 (0.984) | 1.000 | 98.9 | 2 | 9.77 | 15,753 | 329.8 |
| Step 4 | compound_eval | 0.969 / 1.000 (0.984) | 0.984 | 98.4 | 1 | 8.91 | 15,873 | 312.5 |
| Step 3 | portal31 | 0.903 / 0.887 (0.895) | 0.926 | 90.4 | 3 | 7.49 | 11,263 | 264.5 |
| Step 4 | portal31 | 0.903 / 0.887 (0.895) | 0.926 | 90.4 | 1 | 6.61 | 11,391 | 237.0 |

**항목 단위 (compound_eval 32문항, 하위 항목 66개)**

| 구성 | run | 항목 답변률 | 항목 틀림 | 항목 빠짐 | 한 항목만 "확인되지 않습니다" | 거절 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Step 3 | run1 | 0.970 (64/66) | 2 | 0 | 1 | 0 |
| Step 3 | run2 | 0.985 (65/66) | 1 | 0 | 1 | 0 |
| Step 4 | run1 | 0.970 (64/66) | 2 | 0 | 2 | 0 |
| Step 4 | run2 | **1.000 (66/66)** | 0 | 0 | 1 | 0 |

항목 목록을 받은 행: compound_eval 31 / 32, portal31 8 / 8 (나머지는 parts 1개로 분해돼 프롬프트가 그대로).

**항목 판정이 바뀐 문항**
- `cmp-portal-18`: Step 3 run1에서 두 항목 모두 wrong(검색은 맞음) → Step 4 두 실행 모두 두 항목 answered. Step 3이 Step 4에 넘긴 대상이 풀렸습니다.
- `cmp-portal-20`: Step 3 run2의 wrong 1항목 → Step 4 두 실행 모두 answered.
- `cmp-portal-17` run1: 두 항목 wrong. 이 실행은 응답 evidence에 gold 쪽(잉크젯 p.258)이 없었고(Evidence@5 x), 답이 다른 절의 절차를 썼습니다. 검색 코드는 Step 3과 같으므로 part별 재정렬의 흔들림으로 보입니다. run2는 정답이었습니다. compound_eval Evidence@5 1.000 → 0.984도 이 한 행 때문입니다.

**portal31**
- 항목 목록을 받은 8문항(portal-16~20, 25~27)은 판정이 Step 3과 같습니다(run2의 portal-19 partial도 Step 3 run2와 같음).
- 판정이 바뀐 portal-15(Step 3 wrong/correct → wrong/wrong)와 portal-28(correct/wrong → correct/correct)은 parts 1개라 프롬프트가 Step 3과 같은 문항입니다. 답변·재정렬 쪽 흔들림입니다.
- 한 항목만 "확인되지 않습니다"로 쓴 답(portal-20 run1 등)은 모두 응답으로 남았고 정답 판정이었습니다. compound 적용 행의 거절은 두 구성 모두 0건입니다.

**토큰·시간**: 입력 토큰은 문항당 +120~128(항목 목록·규칙·근거 표시). P95는 오히려 낮았지만 실행 편차 안입니다.

## 10. 정리

- 겨냥한 "검색은 맞는데 항목 답이 틀리는" 2건(cmp-portal-18, cmp-portal-20)이 두 실행 모두 풀렸고, 항목 틀림은 Step 3의 2·1건에서 2·0건이 됐습니다. 남은 2건은 검색 흔들림(cmp-portal-17 run1) 한 문항입니다.
- Answer Acc 평균은 compound_eval·portal31 모두 Step 3과 같습니다(0.984, 0.895). 2회 측정이라 개선을 수치로 단정하기는 이르고, Step 6 비교에서 함께 보면 됩니다.
- 부작용: parts 1개 질문의 프롬프트는 바뀌지 않고(테스트로 고정), 일부 항목 "확인되지 않습니다"가 거절로 바뀐 경우는 0건입니다.
- 기본값은 켜지 않았습니다(`answer_parts` 기본 False).

---

# Step 3 보충: LLM 입력 k = part 수 × 2 (11/26)

토큰을 줄이려고 기본값이 `llm_evidence` k 3으로 바뀌었습니다. 그래서 복합 질문의 LLM 입력 부모 수를 part 수에 맞추는 옵션을 더했습니다. 단일 질문(parts 1개)은 지금과 같게 둡니다(사용자 결정).

## 11. 만든 것

- `DEFAULTS["compound"]["llm_k_per_part"]`: None(없음) | 1..8
  - 없으면 전역 `LLM_EVIDENCE_K`를 씁니다.
  - 값이 있으면 compound 검색이 돈 질문의 LLM 입력 부모 수 = part 수 × 이 값입니다(상한 `MAX_COMPOUND_LLM_K` 8). 2를 주면 parts 2개는 k 4, 3개는 k 6입니다.
  - 로그는 `compound.llm_k`, `compound.llm_parents`(k개)입니다. 응답 evidence 5개와 retrieved 20개는 그대로입니다.
- `compound_llm_k(config, n_parts)`, `check_compound` 검사
- 테스트 3개(`CompoundTest`)
  - 설정 검사와 k 계산(2개 → 4, 3개 → 6, 상한, 미설정 → 전역 k)
  - parts 2개 → 부모 4개(part당 2), 3개 → 6개(part당 2), parts 1개는 적용하지 않음
  - 답변 호출에 근거 블록이 k개만 들어가는지
- `artifacts/compound_k_sim.py`: API 없이, 로그에 남은 part별 순위로 다른 (k, part당 최소 부모 수) 조합의 항목 적중을 다시 계산합니다. `compound_rank_diff.py`는 두 구성의 질문 전체 순위를 비교합니다.

**오프라인 시뮬레이션** (s3_compound 로그, compound_eval 2회 합)

| 배분 | 항목 적중 | 빠진 항목 |
| --- | ---: | --- |
| k 8, part당 최소 2 (측정) | 130/132 | cmp-NEW-11#2 |
| **k = part 수 × 2, 최소 2** | **130/132** | cmp-NEW-11#2 |
| 모든 복합 질문 k 4 | 124/132 | + cmp-NEW-10#3, cmp-NEW-13#2, cmp-portal-20#1 (모두 parts 3개) |
| k 3, 최소 1 | 124/132 | 위와 같음 |

## 12. 측정 (각 2회, 작업 트리 기본값 k 3)

**구성**
- `s3_k2pp` = `{"rewrite": {"mode": "decompose"}, "compound": {"min_parents_per_part": 2, "min_pages_per_part": 1, "llm_k_per_part": 2}}`
- `s3_expand_k3` = `{"rewrite": {"mode": "expand"}}`

**조건**
- 두 구성 모두 `effective_defaults`의 `llm_evidence` k 3, 색인 `c67385d13a0b`
- `answer_parts`(Step 4)는 켜지 않았습니다.
- 결과: `data/.eval/stage4/s3_k2pp/`, `s3_expand_k3/`

| 구성 | 질문셋 | Answer Acc run1 / run2 (평균) | Evidence@5 | 대회 점수 추정 (run별) | P95 s | 입력 토큰/문항 | USD/문항 |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: |
| expand k3 | compound_eval | 0.969 / 0.969 | 1.000 | 97.8 (97.8 / 97.8) | 7.71 | 7,865 | 0.00091 |
| k = part×2 | compound_eval | 0.969 / 0.969 | 1.000 | 97.8 (97.8 / 97.8) | 8.04 | 14,148 | 0.00158 |
| expand k3 | portal31 | 0.903 / 0.919 | 1.000 | 93.8 (93.2 / 94.4) | 7.44 | 7,557 | 0.00087 |
| k = part×2 | portal31 | 0.935 / 0.952 | 0.926 | 93.8 (93.3 / 94.4) | 8.16 | 9,513 | 0.00108 |
| expand k3 | 정답 키 50 | 0.970 / 0.980 | 0.767 | 91.2 (90.6 / 91.9) | 7.18 | 7,860 | 0.00088 |
| k = part×2 | 정답 키 50 | 0.940 / 0.960 | 0.756 | 89.2 (88.5 / 89.9) | 7.31 | 10,408 | 0.00114 |

**거절**
- 답할 수 없는 9문항은 두 구성 모두 매 실행 거절했습니다.
- 부당 거절은 k = part×2에서 portal31 2 / 1건(portal-03·09 쪽)이고, expand k3는 0건입니다.

**복합 질문 항목 지표** (compound_eval)

| 구성 | run | 항목 적중률 | 항목 답변률 | 항목 틀림 | 항목 빠짐 |
| --- | --- | ---: | ---: | ---: | ---: |
| expand k3 | run1 / run2 | 0.970 / 0.970 | 0.970 / 0.970 | 0 / 0 | 2 / 2 |
| k = part×2 | run1 / run2 | **0.985 / 0.985** | 0.970 / 0.970 | 2 / 2 | 0 / 0 |

- **항목 적중이 오른 문항**: cmp-portal-26, cmp-NEW-10. k 8과 같은 결과로, 시뮬레이션과 일치합니다.
- **내려간 문항**: cmp-NEW-11. 다른 쪽 근거로 두 실행 모두 answered입니다.
- **항목 틀림**: cmp-portal-17·cmp-DEV-06 run1, cmp-portal-18 run2(두 항목).
  - 모두 gold 부모가 LLM 입력 안에 있었으므로 검색 문제가 아닙니다.
  - Step 4(`answer_parts`)가 겨냥한 "검색은 맞는데 항목 답이 틀리는" 유형입니다. Step 4 측정(k 8)에서는 cmp-portal-18이 두 실행 모두 풀렸습니다.

**시간·토큰** (compound 적용 문항 118행 / 나머지 108행)

| 구성 | 대상 | 평균 s | P95 s | 입력 토큰/문항 | 출력 토큰/문항 |
| --- | --- | ---: | ---: | ---: | ---: |
| expand k3 | compound 적용 | 5.63 | 8.08 | 7,833 | 245.9 |
| k = part×2 | compound 적용 | 6.15 | 8.42 | 14,040 (+6,207, +79%) | 332.0 |
| expand k3 | 나머지 | 5.20 | 7.06 | 7,718 | 165.8 |
| k = part×2 | 나머지 | 4.59 | 5.91 | 8,142 (+424) | 162.4 |

- k 8로 잰 Step 3 측정(15,720)과 비교하면, 복합 질문당 입력이 약 1.7k(11%) 줄었습니다.
- 늘어난 토큰의 대부분은 여전히 part별 재정렬 호출입니다(part당 약 4.5~5k).

**단일 질문 검색 확인**
- compound가 적용되지 않은 109행의 질문 전체 Hybrid 50개는 모두 리라이트 끔(`cmp_off`, 11/25)과 같은 집합이었습니다.
- 다만 49행은 15위 근처부터 순서가 달랐습니다(예: portal-02는 상위 14개 같음).
- 같은 날 두 실행끼리는 순서까지 같고, 단일 질문 경로의 코드는 바뀌지 않았습니다. 그래서 날짜가 다른 임베딩 응답의 미세한 차이(또는 동점 정렬)로 봅니다(`compound_rank_diff.py`).

## 13. 정리

- **검색**: k = part 수 × 2는 k 8의 항목 적중(0.985)을 그대로 지켰습니다. 겨냥한 cmp-portal-26·cmp-NEW-10도 계속 풀립니다. part 2개에 k 4를 쓰는 것은 손실이 없었습니다.
- **점수**: 기본값 k 3에서 expand와 비교하면 다음과 같습니다.
  - compound_eval·portal31은 같습니다(97.8, 93.8).
  - 정답 키 50은 2.0 낮습니다(두 실행 모두 expand의 낮은 실행보다 낮음).
  - 이유는 두 가지입니다.
    - 항목 틀림(생성 쪽) 2건이 생겼습니다.
    - 단일 질문이 expand의 검색어 덧붙임을 쓰지 않습니다(portal-03 등, 사용자 결정으로 유지).
- **토큰**: 복합 질문당 +6.2k(+79%), 전체 평균은 7,778 → 11,221입니다. 토큰을 더 줄이려면 다음 후보는 part별 재정렬(`top_n` 20)입니다.
- **Step 6에 넘길 점**: 비교 후보는 "decompose + compound(llm_k_per_part 2) + answer_parts"로 묶어 k 3 기본값 위에서 재야 합니다. 이번 측정에는 answer_parts가 빠져 있습니다.
