# jb 4단계 Step 8: 완료 검토

2026-11-25 · 브랜치 `jb/pipeline-dev` · 검토 대상 HEAD `70ea618`(작업 트리의 `pipelines/jb/` 변경 없음) · 색인 `c67385d13a0b` · 과제: [docs/jb-stage4-generation-tasks.md](../../../docs/jb-stage4-generation-tasks.md) Step 1~7

이번 검토에서는 기존 산출물을 고치지 않았습니다. 재실행 결과와 검토용 스크립트는 `artifacts/review4/`에 있습니다(Git 무시 대상).

## 1. 요약

| Step | 판정 | 한 줄 근거 |
| --- | --- | --- |
| 1 평가 하네스 | **완료** | `stage4_eval.py`, `stage4_baseline.md`(지표표, 일치표, 반복 차이 문항). 자동 채점과 사람 판정 30/30 일치. 지정된 `jb_run2.verdict`는 8문항만 판정돼 있어 다른 판정 파일로 쟀고, 그 이유가 문서에 있음 |
| 2 거절 정책 | **완료** | 프롬프트 v3, `text_rule`, 테스트, `stage4_abstain.md`. 부당 거절이 늘어 사람 판단으로 넘겼고, Step 7의 3회 비교에서 정리됨(채택 구성 부당 거절 0.3/실행) |
| 3 인용 부모 evidence | **완료** (사람 확인 1건) | `cited_first`, 파싱 테스트, `stage4_cited_evidence.md`. T09 악화는 사람 확인으로 남음 |
| 4 같은 질문 캐시 | **완료** | `cache.py`, 무효화 테스트 3종, `stage4_cache.md`. 히트 usage는 공식 규격(토큰 0 + `cache_hit: true`)을 따름. 작업 문서 문구와 다름(4절 보통-2) |
| 5 쿼리 리라이트 | **완료** | `rewrite.py`, `stage4_rewrite.md`. 채택 조건 후보 "Hit@5 +0.02"는 못 넘어서 Step 7 판단으로 넘김(문서에 적혀 있음) |
| 6 LLM 리랭킹 | **완료** | `rerank.py`, `check_defaults()` 수정, `stage4_llm_rerank.md`(MRR +0.24) |
| 7 기본값·제출 준비 | **완료** (사람 작업 대기) | `stage4_summary.md`, DEFAULTS 변경과 근거 주석, README, preflight ALL PASS. 커밋·push·8001 재시작·제출 기록은 사람이 해야 함 |

전체 판정: **4단계 구현과 측정은 완료 기준을 충족합니다.** 재실행 점수 94.7은 Step 7 채택 구성의 실행 범위(92.8~95.1) 안에 있습니다. 다만 Step 4 커밋에 4단계 범위 밖 파일(`main.py` 등)이 섞여 있고(4절 중요-1), 제출 전에 사람이 확인할 사항이 남아 있습니다(5절).

## 2. 확인 항목별 결과

### 2.1 공식 모델 규칙

| 확인 | 결과 |
| --- | --- |
| 코드 검색(`pipelines/jb/*.py`) | 생성형 호출 3곳 모두 `gpt-6-luna`: 답변 `generate.GENERATION_MODEL`(`generate.py:34`, responses/chat 두 경로 모두 이 상수 사용), 리라이트 `rewrite.py`(같은 상수), 리랭킹 `rerank.MODEL`(`rerank.py:30`, `check_config`가 다른 모델 거부). 임베딩은 `embed.OPENAI_MODEL` = `text-embedding-3-small`. Gemini·로컬 임베더 코드는 남아 있지만 `DEFAULTS["embedder"] = "openai"`라 제출 경로에서 쓰이지 않음 |
| 채점 분리 | `answer()`·`main.py --serve`는 `stage4_eval.py`를 import하지 않음(`__init__.py`에는 주석 1줄만 있음). 채점 토큰은 응답 usage에 없음 |
| 로그(`data/.logs/jb/retrieval.jsonl` 전체) | `usage.model` 4,388줄 모두 `gpt-6-luna`, `usage.embedding_model`·`embedding.model` 모두 `text-embedding-3-small`, `rerank.model` 1,111줄 모두 `gpt-6-luna`. 다른 모델 값 0 |
| usage 합계 | 코드(`__init__.py:1403-1443`): 리라이트·리랭킹 토큰을 먼저 더하고, 답변 호출 토큰을 다시 더함. 거절 응답에도 리라이트·리랭킹 토큰이 들어감. 재실행 91행 + Step 7 `s6_t20_child` run1 91행에서 **usage = 로그의 rewrite + rerank + generation 토큰 합이 182/182 일치**, total = input + output 모두 성립 |

### 2.2 캐시

| 확인 | 결과 |
| --- | --- |
| 같은 질문에만 맞는지 | 키 = 정규화 질문(전각·반각과 공백만 정리) + index_run_id + 프롬프트 버전·해시 + 설정 해시. 파일에 키 전체를 저장하고 읽을 때 비교해 해시 충돌도 막음. 유사도 조회 없음. 테스트 `test_normalize_touches_only_width_and_whitespace`("용지 걸림"과 "용지가 걸림"은 다른 키) |
| 무효화 | `test_answer_cache_invalidated_by_index_prompt_and_config`(index_run_id, prompt_version, DEFAULTS 변경), `test_query_embedding_cache_key_and_invalidation`(index_run_id, 임베딩 모델). 생성 실패 응답은 저장하지 않음(`test_failed_generation_is_not_cached`) |
| 히트 응답 usage | `cache.HIT_USAGE = "zero"`: `cache_hit: true`, 토큰 0, model·embedding_model은 그대로. `docs/official-submission.md` 125·152행("캐시로 답했을 때만 true, 이때 토큰 0")과 맞음. 미스는 `cache_hit: false`, 캐시 off면 필드 없음. 원래 호출의 usage는 로그(`original_usage`)에 남김 |
| 저장 위치 | `data/.cache/jb/`(제출 색인 폴더 밖, `test_cache_dir_is_outside_the_submission_index`). 기본값 off |

### 2.3 stage4_summary.md와 재실행 비교

채택 구성(`DEFAULTS` 그대로: v3 + text_rule + cited_first + 리라이트 multi + 리랭킹 t20_child)을 세 질문셋 × 1회 다시 실행했습니다(2026-11-25, 커밋 `70ea618`, `dirty_jb: false`). 세션 시간 한도 때문에 질문셋별로 나눠 실행했고 채점 캐시는 새로 만들었습니다(전부 새로 채점).

| 지표 | Step 7 `s7_rerank` (3회) | 재실행 (1회) | 판정 |
| --- | --- | --- | --- |
| 대회 점수 추정 | 93.7 (93.2 / 95.1 / 92.8), sd 1.25 | **94.7** | 범위 안 |
| Answer Acc | 0.947 | 0.962 | 평균보다 높음 |
| Evidence@5 | 0.914 | 0.914 (74/81) | 같음 |
| 부당 거절 | 0 / 1 / 0 (E07) | 1 (N04, LLM `[NO_ANSWER]`) | 범위 안, 문항은 다름 |
| 답 없음·응답 | 2 / 0 / 2 (N08·T19·D1-03) | 0 | 범위 안 |
| 질문셋별 점수 | dev 92.8 / jb_eval 91.3 / day1 98.1 | dev 89.2 / jb_eval 94.0 / day1 97.7 | dev는 1문항 차(아래) |
| 입력 / 출력 토큰/문항 | 9,470 / 240 | 9,476 / 228 | 같음 |
| USD/문항 | 0.00107 | 0.00106 | 같음 |
| P95 s | 8.45 | 13.1 (dev 11.5 / jb_eval 13.2 / day1 8.2), 최대 19.3 | 더 느림, 한도 60초 안 |
| 형식 오류 | 0 | 0 | 같음 |

- wrong/partial: DEV-01 wrong, D1-10 wrong, N04 wrong(거절), E11 partial. Step 7과 비교해 **새로 나온 문항은 DEV-01 하나**입니다. 인쇄 "방식"을 물었는데 "설명서에 명시되지 않음"이라고 답했습니다. `stage4_summary.md` 5절 유형 B(DEV-02, 방법/방식 해석)와 같은 계열입니다. DEV-02는 이번에 correct였습니다.
- P95는 Step 7 기록보다 높습니다. Step 7 summary 5절도 11/25 오전 API 지연을 적었습니다(로컬 Preflight P95 16.9초). 같은 시간대에 측정한 Preflight는 P95 9.2초였습니다(2.4절). 한도에는 여유가 있지만, 리라이트(5초) + 리랭킹(8초) + 답변 시간 초과가 겹친 최악의 경우는 측정하지 않았습니다.
- 결과 파일: `review4/eval/r4_dev|r4_jb_eval|r4_day1/`(run1.jsonl, summary.md/json, config.json), 합산 `review4/combine.json`.

### 2.4 형식

| 확인 | 결과 |
| --- | --- |
| evidence ≤ 5 | 재실행 91행 최대 5 |
| answer 빈 값 | 0 |
| retrieved_chunk_ids ≤ 20 | 최대 20 |
| 64 KB | 최대 2,016 bytes |
| usage 필드 | model·embedding_model·정수 토큰·total 합 모두 정상(`review4/check.py`) |
| preflight_check | `--spawn --base-url http://127.0.0.1:8011`(8001 서버 건드리지 않음), HEAD `70ea618` 기본값으로 **10/10 ALL PASS**, P95 9.20 s, 최대 1,564 bytes, 입력 5.8k~11.2k 토큰. `review4/preflight_70ea618.md` |
| tests/ unittest | `python -m unittest discover -s tests` **121개 OK** |

### 2.5 변경 범위·비밀값·Git

| 확인 | 결과 |
| --- | --- |
| 작업 트리 | `git status`: `pipelines/jb/`와 `tests/test_jb.py` 변경 없음. 추적 안 하는 파일은 `docs/expected-questions-tasks.md`, `eval/2026-11-24-answer-key-review-4systems.*`, `eval/dhs-portal-jb-rewrite-*`(4단계와 관계없는 작업) |
| 4단계 커밋의 범위(`6561999..HEAD`) | **범위 밖 파일이 있음**: `09fe3d5`(Step 4)에 `main.py`(+75: `data/.logs/<pipeline>/invoke-*.jsonl` 호출 로그, `create_app` 분리)와 `tests/test_main_log.py`, `eval/dhs-portal-*`·`eval/qsg-rag-validation-20.jsonl`. `fa70e27`·`5338930`·`0d2ec4f`·`70ea618`에도 `eval/`·`docs/` 파일이 섞여 있음. 4절 중요-1 |
| `git diff --stat main` | 114개 파일. 대부분 `6561999` 병합으로 들어온 다른 파이프라인(dhs·sa·new_normal)과 docs·eval. 로컬 `main`이 원격보다 뒤일 수 있어 이 수치만으로는 판단하지 않고 위 커밋 범위로 확인함 |
| API 키 | `.env`의 실제 키 값과 `sk-…` 패턴을 `stage4_*.md`·`stage4_*.py`·README·`review4/` 35개 파일에서 검색: 0건 |
| 비공개 day1 문항 문장 | day1 30문항의 문장을 위 md 파일에서 검색: 0건(id만 있음) |
| Git 무시 | `git status --ignored`: `data/`(캐시 `data/.cache/jb/`, 평가 `data/.eval/stage4/`, 로그 `data/.logs/`) 무시됨, `review4/` 무시됨. `pipelines/jb/.gitignore`에 `stage4_eval.py`·`stage4_abstain.py`·`stage4_cited_evidence.py`·`stage4_cache.py`·`stage4_rewrite.py`·`stage4_llm_rerank.py`·`stage4_final.py`·`stage4_*.md` 예외가 있음 |

## 3. Step별 상세

### Step 1 평가 하네스

- 완료 기준: 사용법(README 91~97행), 지표표, 일치표, 반복 차이 문항(T06·T09·T14)이 `stage4_baseline.md`에 모두 있습니다.
- 일치표: 사람이 판정한 `eval/2026-11-24-answer-key-review-jb.jsonl` 30문항 기준 j2 28/30 → j3 **30/30**(채택). 작업 문서가 지정한 `eval/2026-11-23-day1-run2.jsonl` `jb_run2.verdict`는 8문항만 판정돼 있고(미확인 21, 보류 1) 8/8 일치합니다. 27/30 기준을 다른 파일로 잰 점은 문서에 적혀 있습니다.
- 참고: 기준선은 옛 색인 `cd74e310d9c0`로 쟀고 Step 2부터는 `c67385d13a0b`입니다. Step 2 이후 문서는 이 점을 적고 모든 구성을 새로 실행했으며, Step 7은 기준선(`s7_base`)도 새 색인에서 다시 쟀습니다. 결론에는 영향이 없습니다.

### Step 2 거절 정책

- v3 프롬프트(v2 유지), `text_rule` 옵션과 패턴 테스트, 현황 분류표, 구성별 혼동표, 임계값별 부당 거절 수가 있습니다.
- v3는 v2보다 부당 거절이 늘어 채택 기준을 통과하지 못했고, 규칙대로 id(E07·N04 등)와 원인을 적어 사람 판단으로 넘겼습니다. Step 7 최종 구성에서는 부당 거절이 3.7 → 0.3/실행으로 줄어 이 문제가 정리됐습니다.
- 현재 색인에서 임계값 0.0261은 아무 문항도 거절하지 않습니다(Step 7 `low_score` 0건). 안전망으로만 남아 있습니다.

### Step 3 인용 부모 evidence

- 번호 줄 파싱, answer에서 줄 삭제, `cited_first`, 거절 시 무시를 테스트로 고정했습니다. Step 7 채택 구성의 인용 줄 성공률은 240/243입니다.
- D1-07·D1-30: 재실행에서 day1 Evidence@5가 27/27이라 두 문항 모두 evidence에 들어 있습니다.
- T09 확인(`stage4_cited_evidence.md` 4.2절의 악화 사례). 정답 키: 없음(NFC 카드 인증은 MFC-L2885DW·MFC-L2920DW에만 있음), gold `MAN-LASER-CVL2508` p21. 답변은 `review4/show_q.py T09 ...`로 볼 수 있습니다.

  | 구성 | 판정 | 답변 요지 | p21 evidence |
  | --- | --- | --- | --- |
  | `s3_retrieval` ×2 | correct ×2 | "아니요", 설정 잠금 암호 안내 | 없음 |
  | `s3_cited`·`s3_cited2` ×4 | wrong ×4 | "확인되지 않습니다"만 쓰고 없다고 결론 내지 않음 ×2, 거절 ×2 | 없음 |
  | `s7_rerank` ×3 | partial, correct ×2 | 2회는 "아니요, NFC는 L2885DW/L2920DW에 해당". 1회는 "L2805DW는 확인되지 않음" | 3/3 1위 |
  | 재실행 `r4` ×1 | correct | "아니요, NFC는 L2885DW에 해당, L2805DW는 설명되어 있지 않음" | 1위 |

  cited 단독에서는 p21(NFC 지원 모델 목록)이 검색에 없었습니다. 그래서 LLM이 "없다"고 단정할 근거가 없어 확인 불가로 답하거나 거절했습니다. 리라이트와 리랭킹이 p21을 1위로 올린 뒤에는 대부분 맞습니다. 남은 위험은 "목록에 없음 = 기능 없음"으로 결론 내지 않는 경우(s7 run1의 partial)입니다. 5단계 유형 C(모델 목록 표 읽기)에 포함됩니다.

### Step 4 캐시

- 2.2절 참고. 측정(61문항 off / 미스 / 히트)과 "공식 평가에는 효과가 거의 없음" 설명이 `stage4_cache.md`에 있습니다. 제출 기본값은 off입니다.

### Step 5 리라이트

- expand / multi, 5초 시간 초과와 실패 시 원 질문 사용, 토큰을 usage에 합산, 로그 `rewrite.queries/seconds/tokens`가 있습니다.
- E07·Q08·T11·T14 확인: Step 7 기준 T11·T14는 답변이 맞아졌지만 Q08은 여전히 Evidence@5 미적중이고, E07은 1회 부당 거절이 있습니다(summary 5절 유형 E·F).
- 채택 조건 후보 "Hit@5 +0.02"는 multi가 충족하지 못했습니다(검색 지표는 조금 내려감). Step 7은 답변 점수 기준으로 채택했고, 이 차이는 summary 4절에 적혀 있습니다.

### Step 6 LLM 리랭킹

- `rerank.py`, 8초 시간 초과, 실패하면 Hybrid 순서 사용, 토큰 합산, `check_defaults()` 수정이 있습니다. 비교는 top_n 10/20 × parent_head/child입니다. 채택 기준 MRR +0.02를 넘었습니다(+0.24).
- 순서를 못 받은 호출은 Step 7에서 13/270입니다(빈 목록이면 Hybrid 순서를 씀).

### Step 7 기본값·제출 준비

- 후보 4개 × 3회, 채택 규칙 적용표, DEFAULTS 변경과 주석, `check_defaults()` 통과, 필수 구현 대응표, 남은 오답 유형, preflight 결과가 있습니다. 실행 중 사고 두 건(다른 작업이 커밋하지 않은 `rewrite: expand`를 섞은 `s7_cited`는 무효 처리 후 다시 측정, `s7_multi`는 절전으로 중단돼 다시 실행)도 summary 2절에 적혀 있습니다.
- 재실행이 summary 수치와 맞습니다(2.3절).

## 4. 발견한 문제

### 중요

1. **4단계 커밋에 범위 밖 파일이 섞여 있습니다.** `09fe3d5`(Step 4 캐시)에 `main.py` 공용 호출 로그 변경과 `tests/test_main_log.py`가 들어 있습니다. 공통 조건("`main.py`와 다른 파이프라인 폴더는 바꾸지 않음")을 어깁니다. 같은 커밋과 `fa70e27`·`5338930`·`0d2ec4f`·`70ea618`에도 `eval/dhs-portal-*`, `eval/2026-11-24-answer-key-review-*`, `docs/jb-compound-question-tasks.md` 등 다른 작업 파일이 들어 있습니다. 같은 작업 공간에서 다른 작업이 동시에 돌았기 때문으로 보입니다. `main.py` 변경은 모든 파이프라인의 serve 경로에 영향을 주고, `data/.logs/<pipeline>/invoke-*.jsonl`에 질문 원문을 남깁니다(Git 무시 대상이지만 비공개 문항이 로컬에 쌓임). PR 전에 팀이 이 변경을 받아들일지, 커밋을 나눌지 정해야 합니다.

### 보통

1. **비용과 지연이 늘었습니다.** 질문당 LLM 호출이 1회에서 3회로 늘어 비용은 약 2.5배($0.00107/문항)입니다. 재실행 P95는 13.1초, 최대 19.3초였습니다. 리라이트 5초 + 리랭킹 8초 시간 초과가 모두 걸리고 답변이 느린 최악의 경우는 측정하지 않았지만, 계산상 60초 한도 안입니다. 차선책은 `s7_multi`(`rerank: None`, 91.7점)입니다.
2. **Step 4 작업 문서와 구현이 다릅니다.** 작업 문서는 "캐시 히트 시 원래 usage를 그대로"라고 쓰지만, 구현은 공식 규격(`official-submission.md` 5절: 히트면 토큰 0 + `cache_hit: true`)을 따릅니다. 구현이 맞습니다. 11/25에 작업 문서 문구를 공식 규격에 맞게 고쳤습니다.
3. **채택 구성의 답 없음 처리가 흔들립니다.** Step 7에서 답 없음 문항에 답한 경우가 2/0/2건(N08·T19·D1-03)이었고, 재실행에서는 0건이지만 대신 답 있음 N04를 LLM이 거절했습니다. 방법/방식 해석 오답(DEV-01 새로 발생, DEV-02)도 반복됩니다. 공식 평가는 1회 실행이라 ±1~2점 편차를 예상해야 합니다. 5단계로 넘길 사항은 summary 5절과 같습니다.

### 사소

1. Step 1 일치표는 작업 문서가 지정한 파일 대신 30문항이 모두 판정된 다른 파일로 쟀습니다(지정 파일은 8/8 일치). 문서에 이유가 적혀 있습니다.
2. 기준선(`stage4_baseline.md`)은 옛 색인 `cd74e310d9c0` 수치라서 Step 7 표와 직접 비교할 수 없습니다. Step 7은 기준선을 다시 쟀습니다.
3. `stage4_summary.md` 1절과 6절은 "tests 121개 OK, Preflight ALL PASS"라고 적었습니다. 이번 검토에서 다시 확인해 같은 결과였습니다.
4. `stage4_eval.py`는 중단된 실행을 이어서 하지 않습니다(`.part`를 버리고 처음부터 다시). 긴 실행은 세션이나 절전으로 끊기기 쉬우니, 이 검토처럼 질문셋별로 나누는 것이 안전합니다.

## 5. 사람이 할 일

- [x] 4절 중요-1: 범위 밖 커밋은 **그대로 둠**(11/25 사람 결정). `main.py` 호출 로그가 질문 원문을 `data/.logs/`에 남기는 점은 계속 유의
- [x] `stage4_summary.md` 1절의 위험 판단: **채택 구성 `s7_rerank`(리랭킹 포함) 유지**(11/25 사람 결정)
- [x] Step 3의 T09 확인(아래 표). 사람이 질문과 답변을 확인함
- [ ] 커밋·push, main PR(`70ea618`까지와 이 검토 문서). 진행하기로 결정(11/25)
- [ ] 8001 제출 서버를 재시작하고 Portal 사전 테스트 다시 실행. QSG `document_id`(`QSG-INKJET-CVT830`, `QSG-LASER-CVL2480`)가 PASS되는지 확인(로컬 `preflight_check.py`의 `DOC_IDS`에 추가한 상태)
- [ ] `docs/submissions.md`에 SHA, 구성 `s7_rerank`, 점수(93.7, 기준선 85.8) 기록
- [x] 작업 문서 Step 4의 캐시 usage 문구를 공식 규격(토큰 0 + `cache_hit: true`)에 맞게 고침(`docs/jb-stage4-generation-tasks.md`, 11/25)
- [ ] 캐시를 켜서 제출한다면 그 전에 `data/.cache/jb/`를 비울지 결정(기본값은 off)

## 6. 재현

```
.venv/Scripts/python.exe -m unittest discover -s tests
.venv/Scripts/python.exe pipelines/jb/artifacts/preflight_check.py --spawn --base-url http://127.0.0.1:8011 --summary pipelines/jb/artifacts/review4/preflight_70ea618.md
.venv/Scripts/python.exe pipelines/jb/artifacts/review4/rerun.py --config r4_dev --repeat 1 --sets eval/dev-questions.jsonl --override "<채택 구성 JSON>"
.venv/Scripts/python.exe pipelines/jb/artifacts/review4/rerun.py --config r4_jb_eval --repeat 1 --no-judge --sets pipelines/jb/artifacts/jb_eval.jsonl --override "<같음>"   # 이어서 --report-only
.venv/Scripts/python.exe pipelines/jb/artifacts/review4/rerun.py --config r4_day1 --repeat 1 --no-judge --sets eval/2026-11-23-day1-baseline.jsonl --override "<같음>"   # 이어서 --report-only
.venv/Scripts/python.exe pipelines/jb/artifacts/review4/combine.py
.venv/Scripts/python.exe pipelines/jb/artifacts/review4/check.py pipelines/jb/artifacts/review4/eval/r4_dev/run1.jsonl pipelines/jb/artifacts/review4/eval/r4_jb_eval/run1.jsonl pipelines/jb/artifacts/review4/eval/r4_day1/run1.jsonl
```

채택 구성 JSON: `{"evidence_order": "cited_first", "rewrite": {"mode": "multi", "max_queries": 3}, "rerank": {"model": "gpt-6-luna", "top_n": 20, "input": "child"}}` (현재 `DEFAULTS`와 같음). `rerun.py`는 `stage4_eval.py`의 출력 폴더만 `review4/eval/`로 바꿉니다. 비용은 답변 약 $0.10, 채점 약 $0.01, Preflight 약 $0.01입니다.
