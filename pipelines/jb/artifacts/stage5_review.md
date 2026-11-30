# jb 5단계 WP9: 완료 검토

2026-11-28 · HEAD `446d0eb`(작업 트리: `tests/test_jb.py` 미커밋 변경 +199/−11) · 색인 `353791eaeb86` · 기존 산출물은 고치지 않음
재실행 결과: `review5/r5_adopted/`(채택 구성 1회, 262문항), `review5/preflight.md`, `review5/check.json`(검사 스크립트 `review5/review5_check.py`, `review5/private_where.py`)

## 1. 요약 판정표

| WP | 판정 | 한 줄 근거 |
| --- | --- | --- |
| WP0 | 완료 | 5단계 커밋(WP4~8)이 쌓여 있음. 다만 지금 `tests/test_jb.py`가 미커밋 상태 |
| WP1 | 완료 | `stage5_baseline.md`: 셋별 지표, 유형별 실점, 해소 유형, 권고. 건너뛴 WP 없음. 새 WP 제안(WP10 유형 E, 브로슈어 H)은 만들어지지 않음 → 사람 판단 |
| WP2 | **미완료(일부)** | `stage5_abstain.md`에 "일부만 완료"라고 적혀 있음. 후보 1(v7)은 측정하지 않았고, 후보 3은 임계값을 정하지 못함. WP8도 "v7 미측정, v11로 대체"로 제외함 |
| WP3 | 완료 | `stage5_paths.md`: 원인 분류, 후보 점수·토큰, 회귀 문항, `Stage5PathsTest` 포함. 채택됨 |
| WP4 | 완료 | `stage5_intent.md`: D 대조표, 유형 분포, x2 측정 결과 → `intent` 끔 권고 |
| WP5 | 사람 확인 필요 | `stage5_evidence.md`, `cited_span` 테스트 있음. 정답 키 보정안(`stage5-key-proposals.jsonl`)은 아직 승인되지 않음 |
| WP6 | 완료 | `vectordb.py`, `stage5_vectordb.md`(동등성 240/240, numpy 유지), README 반영, `VectorDBTest` |
| WP7 | **미완료** | `pipelines/jb/ui/`와 `stage5_ui.md`가 없음. WP8 요약과 README도 "미구현"으로 적음 (필수 구현 6번 인터페이스) |
| WP8 | 사람 확인 필요 | 비교, 기본값 변경, preflight 모두 됨. 다만 unittest 18건이 실패하고, 제출 메모의 index_run_id가 틀림(지적 1·2) |

## 2. 확인 항목별 결과

### 2.1 WP별 판정
1절 표 참조. 유형 A~F 가운데 WP1에서 "해소"로 판정되어 건너뛴 WP는 없습니다. WP2·WP4는 측정은 했지만 권고 후보가 없어 WP8에서 빠졌고, 그 근거는 각 md에 있습니다.

### 2.2 공식 모델 규칙: 통과
- 코드: 생성 API 호출은 `generate.py:308`(`responses.create`)과 `:319`(`chat.completions.create`) 두 곳뿐이고, 둘 다 `GENERATION_MODEL = "gpt-6-luna"`를 씁니다. rewrite·rerank·judge도 `generate.call()`을 거칩니다.
- 임베딩: OpenAI 호출은 `embed.py:121`의 `OPENAI_MODEL = "text-embedding-3-small"`입니다. `DEFAULTS["embedder"]`는 `"openai"`입니다. Gemini·KURE 임베더 코드는 3단계 비교용으로 남아 있지만 기본 경로에서는 쓰지 않습니다. `generate.py:36`의 assert가 둘이 같은지 확인합니다.
- 새 코드(WP2~7): `vectordb.py`는 색인 벡터를 그대로 복사하고 API를 호출하지 않습니다. 다른 WP의 변경은 프롬프트, 근거 구성, 후처리입니다. 새 모델 호출은 없습니다. 로컬 bge 리랭커는 허용 범위입니다.
- 로그: 재실행 생성 호출 259회의 `model`은 모두 `gpt-6-luna`였습니다. preflight 10/10에서 `usage_model`과 `embedding_model`도 통과했습니다.

### 2.3 usage 합계: 일치
- 262문항 중 LLM 호출은 259회(purpose `generate`)였고, 나머지 3문항은 LLM을 부르지 않는 답/보류였습니다.
- 응답 usage 합계 입력 640,525 / 출력 20,808 = `llm-*.jsonl` 합계 640,525 / 20,808. 불일치 0, 로그 없이 usage만 있는 문항 0.
- 한계: 채택 구성은 `followup: None`이라 재호출이 일어난 문항이 0입니다(2회 이상 호출한 문항 0). followup 재호출을 합산하는 경로는 이번 재실행으로 검증되지 않았습니다.

### 2.4 채택 구성 1회 재실행: 점수 추정은 WP8 범위보다 조금 위
| 지표 | 재실행 | WP8 `s5f_wp35` 3회 | 판정 |
| --- | --- | --- | --- |
| 점수 추정 | **81.1** | 80.2 (80.0~80.6) | 범위 밖, 위쪽 +0.5. base 반복 편차(1.4) 안 |
| Answer Acc | 0.818 | 0.807 | — |
| Evidence@5 | 0.793 | 0.790 (0.779~0.798) | 범위 안 |
| 부당 보류 / 답 없음인데 답함 | 19 / 3 | 17~19 / 3~4 | 범위 안 |
| P95 | 4.12 s | 3.62 s | 30초 한도 안 |
| 토큰/문항 | 2,445 + 79 | 2,445 + 84 | 같음 |

점수가 범위보다 높게 나온 것은 회차 사이 흔들림 수준입니다. 나빠진 방향이 아니므로 문제로 보지 않습니다. 셋별 값은 `review5/r5_adopted/summary.md`에 있습니다. d4 4문항은 hint가 없어 판정하지 않았습니다(WP8과 같음).

### 2.5 회귀 기준 문항: 정상
| id | 재실행 | WP8 wp35 |
| --- | --- | --- |
| EXP-001 | correct | pcp |
| EXP-002 | correct | ccc |
| EXP-013 | correct | ccc |
| EXP-014 | wrong (보류) | www, 기존 실패 |
| EXP-039~043 | correct ×5 | ccc ×5 |

WP8이 "남는 위험"으로 적은 EXP-001은 이번에 정답이었습니다. 흔들림이라는 판단과 맞습니다.

### 2.6 비공개 문항 문장
검사 방법: d4 30문항과 key50 중 D1- 30문항을 쓰고, 공백을 빼고 18자 창으로 대조했습니다. 대상은 추적 파일, 미추적 파일, 커밋 메시지(66cc541~HEAD)입니다.
- 5단계 산출물(`stage5_*.md`, 5단계 스크립트, README, 커밋 메시지): **검출 없음**.
- **미추적 새 파일**(커밋 후보): `eval/expected/mix50-{1,2,3}-{q,qa}.jsonl`, `brochure-30-{q,qa}.jsonl`에 D1-02·D1-11·D1-29·D4-01 문장이 들어 있습니다(지적 3).
  - D1-11은 `eval/practice-questions.jsonl`과 겹쳐 공개 문항일 수 있습니다.
- 이미 추적 중인 파일: `eval/2026-11-2x-*` 답안·채점 파일, `tests/test_jb.py`(D4-05·06·19, D1-22·29), `compound_sets.py`(D1-19·30)에 있습니다. 모두 HEAD에 이미 있던 것이고 md가 아니라서 이번 범위 밖으로 기록만 합니다.

### 2.7 README·테스트
- 기본 꺼짐 옵션(`rerank`, `intent`, `evidence_clip`, `followup`, `abstain_retry`, `rewrite`, `compound`) 가운데 README에 없는 것: **`abstain_retry`**.
- 66cc541 이후 새로 생긴 `pipelines/jb` 함수 중 테스트가 없는 것은 아래와 같습니다. 분석 스크립트 보조 함수는 제외했습니다.
  - 작업 트리에서도 테스트 없음: `vectordb.py`의 `chunk_metadata`, `collection_name`, `mask_filter`, `model_key`. 이들은 `VectorDBTest`가 간접적으로 거치는 내부 보조 함수입니다.
  - 테스트가 **미커밋 `tests/test_jb.py`에만 있음**: `load_collection`, `model_filter`, `span_pages`, `with_backend`. HEAD 기준으로는 테스트가 없습니다.
  - WP2·3 함수는 66cc541 이전 커밋이라 이 비교에 들어가지 않았습니다. 각 md에 따르면 `LeadRefusalTest`와 `Stage5PathsTest`가 있습니다.
- unittest(`python -m unittest tests.test_jb`, 작업 트리 기준): 307개 중 **실패 17, 오류 1**. WP8은 19개 실패로 적었습니다. 실패 목록:
  - Compound*: 6건
  - JbAnswerTest: 5건
  - NeighborTest: 4건(오류 1건 포함)
  - AbstainRetry·DocHint·LlmLog: 각 1건

### 2.8 제출 준비
- preflight(`--spawn`, 8013): **10/10 ALL PASS**, P95 4.70 s, usage_model·usage_tokens 10/10(`review5/preflight.md`).
  - Q01은 답했는데 토큰이 0/0/0입니다. LLM을 거치지 않은 답이라 형식 검사는 통과합니다(지적 6).
- `docs/submissions.md`: 5단계 행 없음(마지막 행은 11/23 "미제출"). → **대기**(사람 작업).

## 3. 지적 목록

### 중요
1. **제출 메모의 index_run_id가 틀립니다.**
   - `stage5_summary.md` 1행과 8절에는 `c67385d13a0b`라고 적혀 있습니다. 그런데 지금 색인(`chunk_index.json`, 11/27 13:45 빌드)과 WP8 실행 `config.json`, 이번 재실행은 모두 `353791eaeb86`입니다.
   - `c67385d13a0b`는 4단계·복합 질문 때 색인입니다. submissions.md에는 `353791eaeb86`을 적어야 합니다.
2. **unittest 18건이 실패하고, `tests/test_jb.py`가 미커밋입니다.**
   - 문서 3절의 제출 조건(테스트 통과, 작업 트리 깨끗함)을 지금은 만족하지 않습니다.
   - 실패 원인은 예전 기본값과 프롬프트 문구를 기대하는 테스트로 보입니다(WP8 설명).
   - 미커밋 테스트에는 WP6·WP5 함수 테스트가 들어 있으니 커밋 대상인지 확인해야 합니다.
3. **미추적 `eval/expected/mix50-*`, `brochure-30-*`에 비공개 문항 문장이 있습니다.** 커밋하기 전에 제외하거나 id만 남기도록 정리할지 정해야 합니다.
4. **WP7 UI가 미구현입니다.** 필수 구현 6번(인터페이스)이 비어 있습니다. 11/28~29 일정에 넣을지 정해야 합니다.

### 보통
5. WP2 후보 1(v7)은 측정하지 않았고, 후보 3은 임계값이 없습니다. 부당 보류 19건 대부분이 `llm_no_answer`이고 프롬프트 쪽 후보만 이를 바꿀 수 있어서, 이 부분이 남은 개선 여지입니다.
6. preflight Q01은 LLM 없이 답해 usage 토큰이 0입니다. 공식 Preflight가 토큰 0을 허용하는지 확인이 필요합니다(로컬 검사는 통과).
7. README에 `abstain_retry` 설명이 없습니다.
8. `vectordb.py` 보조 함수 4개는 직접 테스트가 없습니다(간접 테스트만 있음).
9. WP1이 제안한 새 WP(WP10 유형 E, 브로슈어 H)를 진행할지 결정되지 않았습니다.
10. followup 재호출이 있을 때의 usage 합산은 기본 꺼짐이라 검증하지 못했습니다(2.3).
11. 재실행 P95가 4.12 s로 WP8(3.62 s)보다 높습니다. 한도 안이고 d4 셋(6.70 s) 영향입니다.

## 4. 제출 전 사람이 확인할 사항

1. submissions.md 행에 index_run_id를 **`353791eaeb86`**으로 적기(지적 1).
2. `tests/test_jb.py` 미커밋 변경을 커밋할지 정하고, 실패 18건을 정리하거나 "기대값 오래됨"으로 받아들일지 결정(지적 2).
3. `eval/expected/mix50-*`, `brochure-30-*`의 비공개 문장 처리(지적 3).
4. 미추적 루트 파일(`check_duplex.txt`, `check_legal.txt`, `chunk_find.txt`, `eval/router_*-graded.*`)을 정리해서 작업 트리를 깨끗하게 만들기.
5. 정답 키 보정안(`eval/expected/stage5-key-proposals.jsonl`, NEW-QSG-04) 승인 여부.
6. WP7 UI와 WP2 v7 측정을 11/28~29에 할지 결정.
7. 커밋을 main에 반영하고 push한 뒤, 8001을 그 SHA로 다시 띄우고, preflight(8001)를 한 번 더 돌린 다음 Portal 제출. FINALIZED 뒤 submissions.md 기록(지금 상태: **대기**).
