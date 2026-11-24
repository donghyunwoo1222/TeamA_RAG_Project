# Stage 4 Step 4 — 같은 질문 캐시 (최적화: 캐싱, 전후 측정)

프로젝트 필수 구현 "최적화 1개 이상(캐싱 또는 쿼리 리라이트, 전후 측정)"에 해당합니다.
코드: `pipelines/jb/cache.py`, `pipelines/jb/__init__.py`(`embed_question`, `answer`, `cached_answer`, `store_answer`),
측정: `pipelines/jb/artifacts/stage4_cache.py`, 테스트: `tests/test_jb.py` `CacheTest`(11개).
기본값은 `DEFAULTS["cache"] = {"answer": False, "query_embedding": False}`(공통 조건: 새 기능은 옵션, 기본 off).

## 1. 전후 비교 (dev 10 + jb_eval 51 = 61문항, 2026-11-24)

- off: 캐시 끔 1회 / on1: 둘 다 켬, 빈 캐시(전부 미스, 저장) / on2: 둘 다 켬 재실행(히트)
- 시간은 `jb.answer()` 호출 1회의 벽시계 시간(색인 로드는 측정 전에 끝냄). 비용 단가는 `stage4_eval.py`의
  gpt-6-luna 입력 $0.10 / 출력 $0.50 per 1M.
- "보고 토큰"은 응답 `usage`에 적힌 값, "실제 과금 토큰"은 그 실행에서 실제로 API에 쓴 토큰입니다. 히트는
  공식 규칙대로 토큰 0 + `usage.cache_hit: true`를 보내므로 둘이 같습니다(3절).
- 1차 측정(히트 때 원래 usage를 보고하던 구현)과 같은 경향이었고, 아래는 최종 구현으로 다시 잰 값입니다.

| 실행 | 문항 | P50 s | P95 s | 평균 s | 답변 캐시 히트 | 보고 토큰/문항 (입력+출력) | 실제 과금 토큰/문항 | 실제 비용 USD/문항 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| off (전체) | 61 | 2.26 | 3.87 | 2.44 | 0 | 3791+65 | 3791+65 | 0.000412 |
| on1 (전체) | 61 | 2.05 | 3.24 | 2.10 | 0 | 3791+60 | 3791+60 | 0.000409 |
| on2 (전체) | 61 | 0.00 | 0.01 | 0.00 | 61 | 0+0 | 0+0 | 0.000000 |
| off (dev) | 10 | 1.79 | 4.77 | 2.28 | 0 | 4324+23 | 4324+23 | 0.000444 |
| on1 (dev) | 10 | 1.57 | 2.43 | 1.77 | 0 | 4324+21 | 4324+21 | 0.000443 |
| on2 (dev) | 10 | 0.01 | 0.01 | 0.01 | 10 | 0+0 | 0+0 | 0.000000 |
| off (jb_eval) | 51 | 2.32 | 3.86 | 2.47 | 0 | 3686+73 | 3686+73 | 0.000405 |
| on1 (jb_eval) | 51 | 2.12 | 3.28 | 2.16 | 0 | 3686+68 | 3686+68 | 0.000403 |
| on2 (jb_eval) | 51 | 0.00 | 0.01 | 0.00 | 51 | 0+0 | 0+0 | 0.000000 |

답변 동일 여부:

- on1 vs on2: 답변 61/61, evidence 61/61, abstained 61/61 동일 → 히트는 저장된 answer / evidence / abstained /
  retrieved_chunk_ids를 그대로 돌려줍니다. usage 토큰은 2/61만 같습니다: 히트는 0을 보내고, 원래도 0이던 2문항
  (Q01 저소음 모드 추출 답변, T18 범위 밖 모델)만 일치합니다.
- off vs on1: 답변 23/61, evidence 60/61, abstained 60/61, usage 25/61 동일. 둘 다 LLM을 새로 호출한 실행이라
  차이는 gpt-6-luna 비결정성(같은 근거로 문장·기권 판단이 달라짐)이고 캐시 때문이 아닙니다. evidence 1건 차이도
  미스 경로라 캐시와 무관합니다.

읽는 법:

- 미스(on1)는 off와 같은 일을 하고 캐시 읽기·쓰기(JSON 파일 1~2개)만 더합니다. on1이 off보다 조금 빠르게 나온
  것은 실행 순서상 off가 먼저 돌며 겪은 API 응답 시간 차이(off의 DEV-01 6.6 s, T01 9.0 s 등)이며, 캐시가 미스를
  빠르게 만든 것이 아닙니다(1회 측정, 노이즈 범위).
- 히트(on2)는 P50 2.1~2.3 s → 0.00 s(약 5 ms), P95 3.2~3.9 s → 0.01 s, 실제 비용 문항당 약 $0.00041 → $0.
- on2의 "임베딩 캐시 히트"는 0입니다. 답변 캐시가 먼저 맞아 검색 자체를 건너뛰기 때문입니다. 질문 임베딩 캐시는
  답변 캐시가 무효가 됐을 때(프롬프트·DEFAULTS 변경 후 재평가)만 쓰이며, 아끼는 것은 질문당 임베딩 호출 1회
  (수십 토큰, 약 0.2~0.5 s)입니다. 이 경우를 따로 잰 수치는 이번 표에 없습니다.

### 대회 점수에 미치는 영향과 쓸모

- 공식 평가는 한 질문을 한 번씩만 묻습니다. 그래서 제출 서버에서 캐시는 모두 미스이고, **대회 점수(정확도·시간·
  비용)에는 거의 영향이 없습니다.** 답변 내용도 바뀌지 않습니다(미스 경로는 캐시 off와 같은 코드).
- 효과가 있는 경우: (1) 같은 질문 재시도(타임아웃 뒤 재요청, 공식 Preflight 재실행) — 두 번째부터 0 s·과금 0,
  (2) 데모에서 같은 질문 반복 — 즉시 응답, 매번 같은 답, (3) 반복 평가 — 채점 스크립트·리포트만 고칠 때 같은
  답으로 다시 돌릴 수 있어 61문항 1회 약 3분·$0.025가 수 초·$0으로 줄고, LLM 비결정성 없이 같은 답을 재사용합니다.
  단, Step 7처럼 **구성 비교·비결정성 측정에는 캐시를 끄거나** 설정이 바뀌어 키가 달라진 상태여야 합니다
  (같은 설정 2회 실행이 캐시로 같은 답이 되면 "실행마다 판정이 바뀐 문항 수"가 0으로 잘못 나옵니다).

## 2. 캐시 키 설계와 무효화 규칙

정규화 `cache.normalize(q)`: 전각·반각 형태(U+3000, U+FF01–U+FFEF)에만 NFKC 적용 → 공백류 연속을 공백 1개로 →
앞뒤 공백 제거. 대소문자, 조사, 문장부호, 어순은 그대로라 "용지 걸림"과 "용지가 걸림"은 다른 키입니다.
유사도 검색·부분 일치는 없습니다.

| 캐시 | 키 | 값 | 저장 위치 |
| --- | --- | --- | --- |
| 질문 임베딩 | (정규화 질문, 임베딩 모델, index_run_id) | float32 벡터 | `data/.cache/jb/query_embedding/` |
| 답변 | (정규화 질문, index_run_id, 프롬프트 ID, 설정 해시) | 응답 전체(answer, evidence, abstained, retrieved_chunk_ids, usage) | `data/.cache/jb/answer/` |

- 프롬프트 ID = `DEFAULTS["prompt_version"]` + 실제 system 프롬프트(`answer_prompt(...)`, cite 규칙 포함)의 SHA-256
  앞 12자. 버전 이름을 그대로 두고 문장만 고쳐도 키가 바뀝니다.
- 설정 해시 = `DEFAULTS`(단, `"cache"` 스위치 자체는 제외) + DEFAULTS 밖의 답변 쪽 상수(GENERATION,
  QUIET_MODE_VIA_LLM, PROMPT_VERSION, LLM_EVIDENCE_K, EVIDENCE_K, SEARCH_K, ABSTAIN_*, NEIGHBOR, EVIDENCE_TOKEN_CAP,
  생성 모델, max_output_tokens, reasoning_effort 등, `answer_constants()`)의 SHA-256 앞 16자.
- 파일 이름은 키 전체의 SHA-256이고, 파일 안에 키 필드를 함께 저장해 읽을 때 전부 비교합니다. 해시 충돌이나
  다른 질문 파일을 복사해 넣어도 다른 질문의 값은 나오지 않습니다(테스트 `test_entry_under_other_key_fields_is_ignored`).
- 무효화는 키로 합니다: 색인 재생성(index_run_id 변경), 임베딩 모델 변경, 프롬프트 변경, DEFAULTS·상수 변경이면
  새 키가 되어 옛 항목은 다시 읽히지 않습니다. 공간 정리는 `data/.cache/jb/` 삭제.
- 저장하지 않는 응답: 생성 오류(`generation_error`, 안내 문장 대체), 질문 임베딩 실패로 BM25만 쓴 응답, 내부 오류.
  다음 호출에서 정상 답이 나올 수 있기 때문입니다. 저장 대상은 answer_kind가 llm / llm_abstain / quiet_mode /
  abstain / guide이고 오류가 없는 응답뿐입니다.
- 쓰기는 임시 파일 → `os.replace`, 읽기·쓰기 오류는 미스로 처리합니다(답변 실패로 이어지지 않음).
- 제출 색인 폴더 `data/.indexes/jb/`에는 쓰지 않습니다(테스트 `test_cache_dir_is_outside_the_submission_index`).

로그(`data/.logs/jb/retrieval.jsonl`): 캐시가 켜져 있으면 모든 줄에 `cache_hit`(true/false). 히트 줄에는
`cache.billed_tokens = 0`, `original_usage`, 원래 호출의 `original_request_id` / `original_log_id`, `stored_at`이
남습니다. 미스 줄에는 `cache.cacheable` / `cache.stored`, 임베딩 캐시는 `embedding.cache_hit`.

## 3. 규칙 준수 근거

- **같은 질문만**: 키의 질문 부분은 정규화한 질문 문장 하나뿐이고, 정규화는 폭·공백만 바꿉니다. 다른 질문의
  검색 결과·답변·임베딩을 섞거나 재사용하는 경로가 없습니다(`test_other_question_never_reuses_an_answer`,
  `test_normalize_touches_only_width_and_whitespace`, 임베딩 테스트의 "드럼은" 별도 키).
- **문항 사이 상태 공유 없음**: 미스 경로는 캐시 off와 같은 코드입니다. 캐시는 같은 질문의 출력을 돌려줄 뿐 다른
  문항의 처리에 영향을 주지 않습니다.
- **토큰 필드와 cache_hit**: 히트도 `usage`의 모든 토큰 필드를 정수·0 이상·합계 일치로 채웁니다(누락·음수 없음).
  값은 아래 결정대로 공식 규칙을 따릅니다. 히트는 LLM·임베딩을 전혀 호출하지 않으므로 토큰 0 + `cache_hit: true`,
  미스는 실제 SDK 토큰 + `cache_hit: false`(답변 캐시가 켜져 있을 때만; 끄면 `cache_hit` 필드 없이 지금과 같음).
  원래 호출의 usage는 히트 로그의 `original_usage`에 남깁니다.
- **공식 모델**: 캐시는 모델 호출을 추가하지 않습니다(gpt-6-luna / text-embedding-3-small 그대로).
- **무효화 테스트**: `test_answer_cache_invalidated_by_index_prompt_and_config`(index_run_id, prompt_version,
  프롬프트 문장, `llm_evidence.k`, `abstain.text_rule`, `QUIET_MODE_VIA_LLM` 각각 → 미스, 그대로면 히트),
  `test_query_embedding_cache_key_and_invalidation`(index_run_id, 임베딩 모델, 질문 → 미스, 공백 차이 → 히트).

### 결정: 히트 때 usage는 공식 규칙(토큰 0 + cache_hit true)

작업 지시는 "히트 때 원래 호출의 usage를 그대로"였지만, `docs/official-submission.md` 5절은 `usage.cache_hit`을
"LLM을 전혀 호출하지 않고 캐시로 답했을 때만 true, 이때 토큰 0"으로, 6절 체크리스트도 "캐시를 쓴다면
`cache_hit`을 Boolean으로 보내고, 캐시로 답할 때만 토큰 0"으로 정합니다. 원래 usage를 돌려주면 형식 오류는
아니지만 이번 요청에서 쓰지 않은 토큰을 비용으로 보고하게 됩니다. 제출 규격이 우선이므로 공식 방식을 기본값
(`cache.HIT_USAGE = "zero"`)으로 정했습니다(11/24, 사용자 위임 결정). 지시가 걱정한 "토큰 필드 누락·음수"는 두 방식
모두 생기지 않습니다. 원래 usage 방식은 `HIT_USAGE = "original"`로 남겨 두었습니다(이때도 `cache_hit: true`).
테스트: `test_answer_hit_returns_same_response_with_zero_tokens`, `test_hit_usage_original_mode`,
`test_cache_off_response_has_no_cache_hit_field`. 공식 평가는 같은 질문을 다시 묻지 않으므로 어느 쪽이든 점수에는
영향이 없습니다.

### 측정 범위

day1 질문셋(`eval/2026-11-23-day1-baseline.jsonl`, 30문항)은 넣지 않았습니다. 이번 측정은 답변 품질 비교가 아니라
캐시의 시간·비용 효과와 "히트 = 저장된 응답과 동일"을 보는 것이고, 히트 경로는 질문 내용과 무관하게 같은 코드라
61문항으로 충분합니다. 히트가 답변 품질을 바꾸지 않는다는 점은 on1 vs on2 동일 61/61로 확인했습니다.

## 4. 재현

```
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cache.py           # off / on1 / on2 실행 + 표
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_cache.py --report  # 저장된 결과로 표만
.venv/Scripts/python.exe -m unittest discover -s tests
```

측정용 캐시는 `data/.cache/jb/stage4_measure/`(on1 전에 비움), 결과 행은 `data/.eval/stage4/cache/{off,on1,on2}.jsonl`
(Git 무시)입니다.
