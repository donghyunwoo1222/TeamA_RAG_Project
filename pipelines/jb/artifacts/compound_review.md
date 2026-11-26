# jb 복합 질문 Step 7: 완료 검토

2026-11-26 · 브랜치 `jb/pipeline-dev` (HEAD `d8f9997`) · 작업 문서: [docs/jb-compound-question-tasks.md](../../../docs/jb-compound-question-tasks.md) Step 7

비공개 규칙에 따라 질문 문장은 쓰지 않고 id만 적습니다. 이번 검토에서 기존 산출물과 코드는 고치지 않았습니다. 재실행 결과와 검토 스크립트는 `artifacts/review_compound/`에 있습니다.

## 요약

| Step | 판정 | 한 줄 근거 |
| --- | --- | --- |
| 1 질문셋과 기준선 | **사람 작업 대기** | 산출물(`compound_eval.jsonl` 32, `portal31.jsonl` 31, `compound_baseline.md`)과 기준선 표는 모두 있음. NEW-01~13 gold의 사람 표본 확인이 남음 |
| 2 하위 질문 분해 | **부분 완료** | `decompose` 모드와 테스트는 기준대로 끝남. 다만 분해 정확도를 Step 1 질문셋이 생기기 전의 임시 질문셋으로 쟀고(커밋 순서 Step 2 → Step 1), 문서에 다시 재야 한다고 적혀 있음. 기대 항목 수 라벨도 사람 확인 전 |
| 3 하위 질문별 검색·근거 배분 | **완료** | 배분·제한·거절 규칙·시간 대체가 테스트로 고정됨. 재실행에서도 part별 최소 부모·쪽 위반 0 |
| 4 항목별 답변 프롬프트 | **완료** | `generate.py` 규칙과 테스트, `compound_retrieval.md` "Step 4" 절이 있음(커밋 위치 문제는 아래 "발견한 문제" 참고) |
| 5 (선택) 빠진 항목 재시도 | **완료** | 옵션(기본 off), 테스트, `compound_retry.md`, 비추천 결론이 있음 |
| 6 비교와 기본값 결정 | **완료** | 4구성 × 5질문셋 × 3회 비교, 채택(expand, compound None), README, preflight ALL PASS. 재실행 결과가 반복 편차 안에 있음 |

공통 확인 결과

| 항목 | 결과 |
| --- | --- |
| 공식 모델·usage 합계 | **통과**. 재실행 163행 모두 `usage.model` gpt-6-luna. 로그의 LLM 호출 토큰 합(리라이트 + 재정렬(compound는 part별) + 답변)이 163/163행에서 응답 `usage`와 같음 |
| 단일 질문 = expand | **같지 않음 (설계 그대로)**. decompose에서 parts 1개면 expand 검색어 없이 원 질문만으로 검색함. 32문항 중 retrieved_chunk_ids가 같은 문항 0, evidence가 같은 문항 10. compound를 기본값으로 채택하지 않았으므로 지금 기본값에는 영향 없음 |
| 근거 배분·제한 | **통과**. 최소 부모·쪽 위반 0/18, evidence 최대 5, retrieved 최대 20, 응답 최대 1,651 bytes, 형식 오류 0 |
| 시간 예산 대체 | **통과 (테스트)**. `test_budget_falls_back_to_whole_question`이 시간 초과를 흉내 내고 질문 전체 검색으로 돌아가는 것을 확인함. 재실행에서 예산 대체는 0건(최대 9.8초) |
| summary 수치 재현 | **편차 안**. compound_eval 96.7 (Step 6: 97.4, 실행 범위 96.7~97.8), portal31 95.5 (Step 6: 97.4, 범위 95.5~98.9). 둘 다 Step 6의 가장 낮은 실행과 같은 값 |
| 변경 범위 | **코드는 통과, 커밋은 섞임**. 복합 질문 코드 변경은 `pipelines/jb/`와 `tests/test_jb.py` 안에만 있음. 단, Step 커밋 4개에 범위 밖 파일이 함께 들어감 |
| 비공개 문장 | **통과**. `compound_*.md` 6개와 `README.md`에서 portal·1일차 질문 61개를 찾았고(공백 제거 뒤 20자 창) 걸린 곳 0. 질문이 든 `compound_eval.jsonl`·`portal31.jsonl`은 git이 추적하지 않음 |
| API 키 | **통과**. 79개 파일(compound 산출물, review_compound, `data/.eval/stage4/s6_*`)을 `.env` 키 값 2개와 `sk-` 패턴으로 검사함. 걸린 곳 0 |
| unittest | **통과**. `tests/` 220개 OK |

## Step별 상세

### Step 1. 질문셋과 기준선

- `portal31.jsonl` 31문항(답 없음 28~31), `compound_eval.jsonl` 32문항이 있습니다. 대상 portal 6개 + 정답 키 13개 + NEW 13개로 "새 복합 질문 10개 이상" 조건을 채웁니다.
- `compound_baseline.md`에 다음이 모두 있습니다. 질문셋 구성(2절), gold 확인과 주의할 칸(3절), 두 구성 × 세 질문셋 × 2회 기준선(4.1), 항목 적중률·답변률(4.2), 항목 적중률이 낮은 문항(4.3).
- 남은 것: NEW-01~13의 gold는 PDF와 대조했지만 사람 표본 확인 전입니다. 문서 3절의 "사람이 먼저 할 일"입니다.

### Step 2. 리라이트 하위 질문 분해

- `rewrite.py`의 `decompose`는 gpt-6-luna를 1회 부르고 5초 시간 제한이 있습니다. 실패하면 `parts=[]`를 돌려줍니다. 모델 코드 필터와 `dropped` 기록, 로그 `n_parts`·`parts`가 있습니다.
- 테스트도 있습니다. 파싱, parts 0개·4개 이상, 모르는 모델, 시간 초과(`test_decompose_timeout_returns_empty_parts`) 등입니다.
- 부족한 점
  - `compound_decompose.md`는 Step 1 질문셋이 생기기 전의 임시 질문셋으로 측정했습니다. NEW 13문항이 빠져 있습니다.
  - 문서 5절에도 "compound_eval.jsonl·portal31.jsonl이 생기면 다시 재는 것이 좋다"고 적혀 있고, 기대 항목 수 라벨은 사람 확인 전입니다.
  - Step 6 집계(compound 적용 비율: compound_eval 96/96)로 간접 확인은 되지만, Step 2 완료 기준인 분해 정확도 표는 최종 질문셋으로 다시 만들어지지 않았습니다.

### Step 3. 하위 질문별 검색과 근거 배분

- `DEFAULTS["compound"]`, `compound_search`, `compound_evidence`, `compound_retrieved`, `compound_cited_evidence`가 있습니다. 점수 거절 규칙(part 하나라도 임계값 이상이면 거절 안 함)과 테스트도 있습니다.
- 재실행 `r7_key_compound`(정답 키 50, s6_compound 구성, 1회) 결과
  - compound가 적용된 18행 모두 part마다 LLM 입력 부모 2개 이상, 응답 evidence 1쪽 이상이었습니다(여러 part가 함께 쓴 부모 포함).
  - 로그 `compound.tokens`는 18/18행에서 part별 재정렬 토큰의 합과 같았습니다.
- 단일 질문(parts 1개): `test_one_part_keeps_the_current_behaviour`가 보장하는 것은 "compound를 끈 decompose와 같다"입니다. "expand와 같다"는 아닙니다.
  - 재실행에서 단일 질문 32개를 expand와 비교했습니다. retrieved_chunk_ids가 같은 문항 0, evidence가 같은 문항 10이었습니다.
  - decompose 쪽은 32행 모두 리라이트 검색어를 쓰지 않았고, expand 쪽은 32행 모두 썼습니다.
  - 이 차이는 `compound_retrieval.md` 4.2절과 `compound_summary.md` 9절에 이미 원인과 함께 적혀 있습니다.
- 시간: `COMPOUND_START_LIMIT_S`(20초)를 넘기면 `compound.skipped="budget"`으로 질문 전체 검색을 씁니다. 테스트가 이 값을 −1로 바꿔 시간 초과를 흉내 내고 대체 동작을 확인합니다.

### Step 4. 항목별 답변 프롬프트

- `generate.py`는 parts가 2개 이상이고 `answer_parts`가 켜져 있을 때만 다음을 붙입니다: `[답할 항목]` 목록, 추가 규칙, 근거 블록의 "(항목 n)" 표시.
- 테스트 `test_one_part_prompt_unchanged`가 있고, 결과는 `compound_retrieval.md` 7~10절에 있습니다.
- 커밋 문제: Step 4 커밋 `396f339`에는 `artifacts/compound_k_sim.py`만 들어 있습니다. 실제 `generate.py` 변경과 `compound_answer.py`는 관계없는 메시지의 커밋 `d0cd44f`(draft_c 검증 스크립트)에 들어갔습니다. 코드에는 문제가 없고 이력 추적만 어렵습니다.

### Step 5. 빠진 항목 재시도

- `retry_missing`(기본 False)이 있습니다. 남은 예산이 `RETRY_MIN_LEFT_S` 20초 미만이면 재시도하지 않고(테스트 있음), 두 호출의 토큰을 usage에 더합니다.
- `compound_retry.md`와 Step 6 모두 점수가 떨어진다는 결론이라 비추천입니다.
- 기본값이 off라서 이번 재실행에서는 재시도 경로의 토큰 대조를 하지 못했습니다. 해당 경로는 단위 테스트로만 확인했습니다.

### Step 6. 비교와 기본값 결정

- `compound_summary.md`에 다음이 있습니다: 4구성 × 5질문셋 × 3회 비교표, 채택 규칙 표, 항목 답변률, 거절 혼동표, 남은 오답 유형, preflight 결과.
- 현재 코드의 기본값은 `DEFAULTS["rewrite"]={"mode":"expand"}`, `DEFAULTS["compound"]=None`입니다. `__init__.py` 맨 위 주석에 근거 파일이 있고, `README.md`에 "복합 질문 처리" 절이 있습니다.
- 채택 구성 재실행(`r7_expand`, compound_eval + portal31, 1회, j3/j3i 채점)

| 질문셋 | 재실행 | Step 6 평균 (run1 / run2 / run3) | 판단 |
| --- | --- | --- | --- |
| compound_eval | 96.7 (Acc 0.953, Ev@5 1.000) | 97.4 (97.8 / 97.8 / 96.7) | 범위 안 (최저값과 같음) |
| portal31 | 95.5 (Acc 0.935, Ev@5 1.000) | 97.4 (95.5 / 98.9 / 97.7) | 범위 안 (최저값과 같음) |
| P95 | 9.30 s / 7.35 s | 9.00 s / 7.83 s | 비슷함 |
| 입력 토큰/문항 | 7,878 / 7,531 | 7,857 / 7,569 | 비슷함 |

- 재실행 portal31 혼동표에 "답 없음·응답" 1건(portal-29)이 나왔습니다. Step 6 expand는 portal31에서 3회 모두 0건이었습니다.
  - 답변은 "설명서에 그런 방법이 없다"고 말한 뒤 다른 인쇄 방법을 안내한 것이라 거절로 집계되지 않았습니다.
  - Step 6 6절 6번("답할 수 없는 문항에 응답", 실행마다 다른 문항)과 같은 유형입니다.

## 발견한 문제

**중요**
- 없음. 지금 기본값(expand, compound None)의 형식·usage·제한·시간은 모두 통과했습니다.

**보통**
1. 범위 밖 파일이 섞인 커밋. 지금 작업 트리의 코드 변경 범위에는 문제가 없지만, 커밋 단위 리뷰나 되돌리기가 어렵습니다.
   - `0f86905`(Step 1): `eval/expected/jb-round2-*` 3개
   - `91c1e35`(Step 3), `60bf12a`(Step 5): `eval/expected/dhs-round2-*` 3개
   - `d8f9997`(Step 6): `docs/jb-brochure-chunking-tasks.md`
   - Step 4의 `generate.py`가 `d0cd44f`에 들어감
   - `git diff --stat main`의 나머지 범위 밖 파일(`main.py`, `pipelines/dhs/` 등)은 복합 질문 커밋이 아닌 다른 작업에서 왔습니다.
2. Step 2 분해 정확도를 최종 질문셋(compound_eval 32, NEW 포함)으로 다시 재지 않았습니다.
3. decompose에서 parts가 1개면 expand 검색어를 잃습니다. compound를 다시 켤 때 단일 질문 손해(portal-03·09, E04, DEV-02)의 원인이 됩니다. `compound_summary.md` 9절에 제안이 이미 있습니다.
4. 답할 수 없는 문항에 응답하는 경우가 재현됐습니다(portal-29, 이번 1회). expand를 채택하면서 받아들인 교환(48/48 → 46/48)이 Portal 쪽에서도 나옵니다.

**사소**
1. 로그의 `rewrite`·`generation` 항목에는 모델명 필드가 없어 로그만으로는 모델을 대조할 수 없습니다. 이번에는 `usage.model`, `rerank.model`, 코드 상수(`gen.GENERATION_MODEL`)로 확인했습니다.
2. 시간 대체는 compound 시작 전(20초) 한 번만 확인합니다. part별 임베딩·재정렬 중에는 각 호출의 제한 시간과 답변 쪽 `generation_budget`에 기댑니다. 실제 최대 시간은 9.8초라 여유가 큽니다.
3. Step 6에서 생긴 `data/.eval/stage4/judge_cache.jsonl.bak`가 남아 있습니다(`compound_summary.md` 10절).

## 사람이 할 일

- [ ] NEW-01~13 gold 표본을 PDF로 확인합니다. Step 1 판정을 "완료"로 바꾸는 조건입니다.
- [ ] Step 2 분해 정확도를 compound_eval·portal31로 다시 잴지 정합니다. compound를 다시 시도할 때만 필요합니다.
- [ ] 이 검토 결과(`compound_review.md`)를 확인한 뒤 커밋·push하고 main PR을 만듭니다. PR 설명에 범위 밖 파일이 섞인 커밋(위 "보통" 1)을 적어 두면 리뷰가 쉽습니다.
- [ ] jb로 제출한다면 서버를 재시작하고 Preflight를 다시 실행합니다(코드 SHA가 바뀜, 색인은 그대로). `docs/submissions.md`에도 기록합니다.
- [ ] `judge_cache.jsonl.bak`를 지워도 되는지 확인합니다.

## 재실행·검토 파일 (`artifacts/review_compound/`)

- `run_review.py`: `stage4_eval.py`의 출력 경로를 이 폴더로 바꿔 실행합니다. 판정 캐시는 원본의 복사본을 씁니다.
  - `r7_expand`: 채택 구성, compound_eval + portal31, 1회, `--item-judge`
  - `r7_key_expand`, `r7_key_compound`: 정답 키 50, 각 1회
- `analyze.py` → `analysis.json`: usage와 로그 토큰 대조, 모델, 형식 검사(`preflight_check.check_response`), 최소 부모·쪽, 단일 질문 비교
- `check_text.py`: 비공개 질문 문장과 API 키 검사
- 실행 결과: `stage4/<구성>/run1.jsonl`, `summary.md`
