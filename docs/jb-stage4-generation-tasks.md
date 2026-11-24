# jb 파이프라인: 4단계 답변 생성·거절·최적화·생성 모델 비교 (WorkPlace 작업)

2026-11-24 · 브랜치 `jb/pipeline-dev` · 선행 문서: [jb 3단계](jb-stage3-retrieval-tasks.md), [jb 사전 테스트·첫 제출](jb-preflight-tasks.md), [jb 쪽 넘김 보완](jb-page-continuation-tasks.md)

4단계는 검색 근거로 `gpt-6-luna` 답변을 만들고, 거절·근거 구성·속도를 다듬어 정답 점수(70%)와 근거 점수(30%)를 올리는 단계입니다. 프로젝트 필수 구현 중 "최적화 1개 이상"(4번)과 "생성 모델 2개 이상 비교"(5번)도 이 단계에서 끝냅니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 1. 현재 상태와 범위

### 이미 끝난 것

| 항목 | 커밋·산출물 |
| --- | --- |
| 최소 생성: 상위 근거로 `gpt-6-luna` 1회 호출, `usage` 필드 | Preflight Step 2·3 (`generate.py`, `preflight_step3_summary.md`) |
| `[NO_ANSWER]` 표식으로 LLM 거절, 점수 거절(`rrf_top1 < 0.0261`) | Preflight Step 3 |
| 프롬프트 v2, 쪽 경계 인접 부모 붙이기 | `fbb2857` |
| LLM에 서로 다른 부모 8개를 넘기고, 응답 evidence는 5쪽으로 유지 | `1740ace` |
| 1일차 30문항 1·2차 결과와 판정 | `eval/2026-11-23-day1-run2.jsonl`·`.csv` (`b460481`) |

### 1일차 결과에서 확인한 남은 문제

| 문항 | 문제 | 다룰 Step |
| --- | --- | --- |
| D1-03 | 설명서에 없는 사양(인쇄 속도)을 물었는데 "확인되지 않습니다"라고 문장으로만 답하고 `abstained=false`. 프롬프트 규칙 3이 `[NO_ANSWER]`를 출시일·가격 같은 질문 유형으로만 제한함 | Step 2 |
| D1-07, D1-30 | 답은 맞게 바뀌었지만, 답의 근거 쪽(I458, L625)이 응답 evidence 5개에 없음. 그 부모가 LLM 입력에서는 7~8위였기 때문 | Step 3 |
| D1-05, D1-10 | 같은 설정으로 다시 실행해도 답이 바뀜(LLM 비결정성) | Step 1(반복 실행 측정) |
| grid54 E07·Q08·T11·T14 | 사양 수치·모델 구분 질문을 상위 5개에서 놓침 | Step 5, Step 7 |

### 할 것

1. 평가 하네스: 답변 자동 채점과 반복 실행
2. 거절 정책: LLM 거절과 점수 거절을 합친 혼동표, 임계값 재조정
3. LLM이 인용한 부모를 응답 evidence 앞으로 올리기
4. 최적화 ①: 같은 질문 캐시(답변·질문 임베딩), 적용 전후 측정
5. 최적화 ②: 쿼리 리라이트(`gpt-6-luna`), 적용 전후 측정
6. 생성 모델 2개 비교(오프라인 전용)
7. (선택) LLM 리랭킹(`gpt-6-luna`)
8. 비교와 기본값 결정, 제출 준비
9. 완료 검토

### 하지 않음

| 항목 | 이유 |
| --- | --- |
| 다른 임베딩 모델 비교(text-embedding-3-large 등) | 공식 평가에서 `text-embedding-3-small` 외 임베딩은 금지. 3단계에서 OpenAI·Gemini·KURE-v1 3종 비교를 이미 남김 |
| 파서·청킹 재비교 | 2단계와 쪽 넘김 작업에서 확정 |
| Supabase pgvector 등 DB 이전 | 11/26~27 일정(목적에 맞는 비교 DB 1종)에서 따로 함 |
| Streamlit UI | 11/26~27 일정 |

## 2. 공통 조건 (모든 Step)

- 수정은 `pipelines/jb/`와 `tests/test_jb.py` 안에서만 합니다. `main.py`와 다른 파이프라인 폴더는 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`로 합니다. 패키지 설치와 git commit/push는 WorkPlace에서 할 수 없으므로, 필요하면 "사람이 할 일"로 적습니다.
- API 키는 루트 `.env`(`OPENAI_API_KEY`, `GEMINI_API_KEY`)에서 읽고, 키 값을 출력·로그·파일에 쓰지 않습니다.
- **공식 모델 규칙** ([official-submission.md](official-submission.md) 5절): 질문 처리 중 모든 생성형 LLM 호출(쿼리 리라이트, 답변 생성, LLM 리랭킹, 검증)은 `gpt-6-luna`, 임베딩은 `text-embedding-3-small`만 씁니다. 다른 생성 모델은 Step 6의 오프라인 비교 스크립트에서만 부르고, `answer()`·`--serve` 경로에서는 import하지도 않습니다.
- **상태 공유 금지**: 문항 사이에 상태를 공유하지 않습니다. 허용되는 것은 같은 질문의 캐시뿐입니다(Step 4).
- **새 기능은 옵션으로**: 새 동작은 `DEFAULTS`의 옵션으로 추가하고 기본값은 켜지 않습니다. 기본값을 바꾸는 것은 Step 8에서 비교 결과를 보고 정합니다.
- **Git 예외**: 루트 `.gitignore`가 `pipelines/*/artifacts/*`를 무시합니다. 올려야 할 새 스크립트·요약 md(`stage4_eval.py`, `compare_generation.py`, `stage4_*.md`)는 `pipelines/jb/.gitignore`에 예외 줄을 추가합니다. 실행 결과 JSONL과 캐시는 `data/` 아래에 두어 무시되게 합니다.
- **제출 서버 보호**: 8001 제출 서버가 쓰는 `data/.indexes/jb/`를 덮어쓰지 않습니다. 이번 단계는 색인을 다시 만들 필요가 없습니다.
- **비결정성**: LLM이 들어간 비교는 구성마다 최소 2회 실행하고, 평균과 "실행마다 판정이 바뀐 문항 수"를 함께 적습니다. 한 번 실행한 차이로 채택하지 않습니다.
- **비공개 문항**: `eval/2026-11-23-day1-baseline.jsonl` 문항의 문장은 산출물 md에 옮기지 않고 `id`로만 적습니다.
- **질문셋 3종**: 답변 비교는 세 질문셋을 모두 씁니다. 세 질문셋 모두 `answer_hint`와 `answerable`이 있습니다.

  | 질문셋 | 문항 수 |
  | --- | --- |
  | `eval/dev-questions.jsonl` | 10 |
  | `pipelines/jb/artifacts/jb_eval.jsonl` | 51 (답 있음 46) |
  | `eval/2026-11-23-day1-baseline.jsonl` | 30 |

## 3. 사람이 먼저 할 일

- [ ] `1740ace`까지 main에 합치고, 8001 서버를 재시작한 뒤 Preflight를 다시 실행합니다. 이렇게 해야 4단계 비교의 기준선이 제출 서버와 같아집니다.
- [ ] Step 6에서 비교할 두 번째 생성 모델을 정합니다. `.env`에 키가 있는 Gemini 생성 모델 1종이 후보이고, 모델 ID를 Step 6 프롬프트에 적어 넣습니다. 비교 비용은 질문셋 91문항 × 2회 정도입니다.
- [ ] Step 2의 D1-03 처리 방향을 정합니다. "설명서에 그 값이 없음"을 거절(`abstained=true`)로 볼지, 안내 문장으로 둘지 정해야 합니다. 1일차 정답 기준을 다시 보고 결정합니다.

## 4. Step 목록

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 1 | 평가 하네스: 자동 채점과 반복 실행 | 긴 작업 | 없음 | `artifacts/stage4_eval.py`, `stage4_baseline.md` |
| 2 | 거절 정책과 임계값 | 긴 작업 | 1, 사람 결정 | `generate.py` 프롬프트 v3, `stage4_abstain.md` |
| 3 | 인용 부모를 evidence로 올리기 | 긴 작업 | 2 | `__init__.py` 옵션, 테스트, `stage4_cited_evidence.md` |
| 4 | 최적화 ①: 같은 질문 캐시 | 짧은 작업 | 1 (2·3과 동시 가능) | `cache.py`, `stage4_cache.md` |
| 5 | 최적화 ②: 쿼리 리라이트 | 긴 작업 | 3 | `rewrite.py`, `stage4_rewrite.md` |
| 6 | 생성 모델 2개 비교 (오프라인) | 긴 작업 | 3, 사람 결정 | `artifacts/compare_generation.py`, `stage4_generation_models.md` |
| 7 | (선택) LLM 리랭킹 | 긴 작업 | 5 | `__init__.py` 옵션, `stage4_llm_rerank.md` |
| 8 | 비교와 기본값 결정, 제출 준비 | 긴 작업 | 2~6 (7은 했으면) | `stage4_summary.md`, README |
| 9 | 완료 검토 | 짧은 작업 | 8 | `stage4_review.md` |

Step 2·3·5·7은 모두 `__init__.py`와 `generate.py`의 같은 경로를 바꾸므로 차례대로 합니다. Step 4는 다른 파일(`cache.py`)을 쓰고 `answer()` 앞뒤에만 붙기 때문에 2·3과 같은 시간에 해도 됩니다. 단, `__init__.py`를 함께 고치므로 같은 작업 공간에서 동시에 돌리지는 않습니다.

### 4단계 - Step 1. 평가 하네스: 자동 채점과 반복 실행

실행 한도: 긴 작업

```text
4단계 비교에 쓸 평가 하네스를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 기존 코드의 동작은 바꾸지 않습니다. 실행은 .venv/Scripts/python.exe를 씁니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절을 따릅니다.

[만들 것] pipelines/jb/artifacts/stage4_eval.py
1. 입력: 질문셋 경로 여러 개, 구성 이름, 반복 횟수(--repeat, 기본 2), DEFAULTS를 덮어쓸 옵션(JSON 문자열, 예: '{"llm_evidence": {"k": 5}}'). 서버를 띄우지 않고 jb.answer()를 직접 부릅니다. 덮어쓴 옵션은 실행 뒤 원래대로 되돌립니다.
2. 질문마다 저장(JSONL, data/.eval/stage4/<구성>/<run>.jsonl): id, answer, abstained, evidence, retrieved_chunk_ids, usage, seconds, 그리고 data/.logs/jb/retrieval.jsonl에서 같은 request_id 줄의 abstain_reason·generation 항목.
3. 자동 채점(gpt-6-luna, 오프라인 평가용):
   - 답 없음 문항(answerable=false): abstained=true면 correct.
   - 답 있음 문항: abstained=true면 wrong. 아니면 gpt-6-luna에 질문·answer_hint·답변만 주고 correct / partial / wrong과 한 줄 이유를 JSON으로 받습니다. 근거 본문은 주지 않습니다.
   - 같은 (질문 id, 답변 문장)의 판정은 data/.eval/stage4/judge_cache.jsonl에 저장해 다시 쓰고, 채점 토큰은 따로 셉니다.
   - 채점 신뢰도 확인: eval/2026-11-23-day1-run2.jsonl의 jb_run2.verdict(사람 판정)와 자동 판정이 몇 문항 일치하는지 표로 남깁니다. 일치율이 27/30 미만이면 채점 프롬프트를 고친 뒤 다시 잽니다.
4. 지표(구성 × 질문셋): Answer Accuracy(partial=0.5), Evidence@5(gold 쪽이 evidence 5개 안), 대회 점수 추정 100×(0.7×Answer+0.3×Evidence), 거절 혼동표(답 있음/없음 × 거절/응답), P50·P95 시간, 질문당 입력·출력 토큰, 예상 비용. 반복 실행 사이에 판정이 바뀐 문항 id도 적습니다.
5. 두 구성 비교 모드(--compare A B): 문항별로 판정이 바뀐 것만 표로 보여 줍니다.

[기준선 측정]
현재 기본 구성(1740ace)을 세 질문셋 × 2회 실행해 pipelines/jb/artifacts/stage4_baseline.md에 적습니다. 비교용으로 llm_evidence k=5 구성도 2회 실행합니다.

[완료 기준] stage4_eval.py의 사용법(README용 명령 3줄), stage4_baseline.md의 지표표, 자동·사람 판정 일치표, 반복 실행 차이 문항 목록을 결과 요약에 적어 주세요. 비공개 day1 문항의 문장은 md에 쓰지 않습니다.
```

### 4단계 - Step 2. 거절 정책과 임계값

실행 한도: 긴 작업

```text
LLM 거절([NO_ANSWER])과 점수 거절(rrf_top1 임계값)을 함께 보고 jb의 거절 정책을 다시 정해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절, 평가는 Step 1의 pipelines/jb/artifacts/stage4_eval.py를 씁니다.

[배경]
- 지금 프롬프트(generate.py PROMPT_RULES_V2, __init__.py ANSWER_PROMPT)는 [NO_ANSWER]를 "설명서 범위 밖 질문 유형(출시일, 가격 등)"으로 제한합니다. 그래서 설명서에 그 값이 없는 사양 질문(D1-03)에는 "확인되지 않습니다"라는 문장만 쓰고 abstained=false가 됩니다.
- 사람 결정: <여기에 D1-03 처리 방향을 적음: 거절로 처리 / 안내 문장 유지>
- 답할 수 있는 질문을 거절하면 오답입니다. 거절을 넓힐수록 이 위험이 커지므로 혼동표로 판단합니다.

[할 일]
1. 현황: Step 1 기준선 실행 로그에서, 답 있음/없음 문항별로 점수 거절·모델 거절·LLM 거절·"확인되지 않습니다"류 문장 답변(거절 아님)을 분류한 표를 만듭니다.
2. 프롬프트 v3를 PROMPT_VERSIONS에 추가합니다(v2는 그대로 둠). 사람 결정에 맞게 [NO_ANSWER] 조건을 고칩니다. 예: "근거 어디에도 질문한 값·절차가 없고, 근거에 다른 곳을 보라는 안내만 있으면 [NO_ANSWER]". 근거에 값이 일부라도 있으면 답하도록 하는 문장을 함께 둡니다.
3. 선택 옵션: 답변 문장이 "확인되지 않습니다/찾을 수 없습니다"류로만 이루어졌을 때 abstained=true로 바꾸는 후처리(DEFAULTS["abstain"]["text_rule"], 기본 off). 문장 패턴은 테스트로 고정합니다.
4. 비교(세 질문셋 × 2회): v2 / v3 / v3+후처리. 각 구성에서 rrf_top1 임계값을 0(끔), 0.0261, 그리고 혼동표가 가장 좋은 값으로 바꿔 봅니다. 임계값 탐색은 retrieval 로그의 rrf_top1을 재사용하고 LLM을 다시 부르지 않아도 됩니다.
5. 채택 기준: 답 있음 문항의 부당 거절이 늘지 않으면서 답 없음 문항의 거절이 늘어나는 구성. 부당 거절이 1건이라도 늘면 그 문항 id와 원인을 적고 사람 판단으로 넘깁니다.
6. 테스트: v3 프롬프트에 새 규칙이 들어가는지, 후처리 패턴(거절/거절 아님 예문 각 3개 이상).

[완료 기준] pipelines/jb/artifacts/stage4_abstain.md에 현황 분류표, 구성별 혼동표와 Answer Accuracy, 임계값별 부당 거절 수, 추천 구성과 이유를 적어 주세요. DEFAULTS 기본값은 바꾸지 않습니다(Step 8에서 정함).
```

### 4단계 - Step 3. 인용 부모를 evidence로 올리기

실행 한도: 긴 작업

```text
LLM이 답에 실제로 쓴 근거 쪽이 응답 evidence 5개 안에 들어가도록 바꿔 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절, 평가는 stage4_eval.py를 씁니다. Step 2의 프롬프트 v3 위에서 작업합니다.

[배경]
1740ace부터 LLM은 서로 다른 부모 8개(llm_parents)를 받지만, 응답 evidence는 검색 순위 상위 5쪽(evidence_pages)입니다. D1-07(I458)과 D1-30(L625)은 답이 맞았지만 그 근거 부모가 7~8위라 evidence에 없어 Evidence 점수를 잃었습니다. evidence는 앞 5개만 채점합니다.

[할 일]
1. 프롬프트에서 근거마다 번호([1]~[8])를 붙여 넘기고, LLM이 답변 끝에 쓴 근거 번호를 한 줄로 출력하게 합니다(예: "근거: [2][7]"). 이 줄은 응답 answer에서 지우고 로그(generation.cited)에만 남깁니다. 번호 줄이 없거나 형식이 틀리면 지금 동작으로 돌아갑니다.
2. evidence 구성 옵션 DEFAULTS["evidence_order"] = "retrieval"(지금) | "cited_first"(기본 off): 인용된 부모의 쪽을 인용 순서로 앞에 두고, 남은 자리를 검색 순위로 채웁니다. 쪽 중복 제거와 5개 제한은 그대로입니다. 인접 부모(attach_neighbors)로 붙은 쪽을 인용했으면 그 쪽도 올립니다.
3. LLM 거절이나 점수 거절이면 지금 동작 그대로입니다.
4. 비교(세 질문셋 × 2회): retrieval / cited_first. Evidence@5, Answer Accuracy, 출력 토큰 증가량, 인용 줄을 못 읽은 비율. D1-07·D1-30이 evidence에 들어오는지 따로 확인합니다.
5. 테스트: 번호 줄 파싱(정상, 없음, 범위 밖 번호, 중복), answer에서 줄 삭제, cited_first 순서와 5개 제한, 거절 시 무시.

[완료 기준] pipelines/jb/artifacts/stage4_cited_evidence.md에 비교표, 바뀐 문항 목록(id만), 인용 줄 실패 사례를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 4단계 - Step 4. 최적화 ①: 같은 질문 캐시

실행 한도: 짧은 작업

```text
jb에 같은 질문 캐시를 추가하고 적용 전후 효과를 재 주세요. 프로젝트 필수 구현 "최적화 1개 이상(캐싱 또는 쿼리 리라이트, 전후 측정)"에 해당합니다. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절을 따릅니다.

[규칙] 공식 평가는 문항 사이 상태 공유를 금지하고 "같은 질문 캐시"만 허용합니다. 캐시 키는 정규화한 질문 문장 하나뿐이어야 하고, 다른 질문의 결과를 재사용하거나 섞으면 안 됩니다.

[만들 것] pipelines/jb/cache.py, DEFAULTS["cache"] = {"answer": False, "query_embedding": False}
1. 질문 임베딩 캐시: 키 = (정규화 질문, 임베딩 모델, index_run_id). data/.cache/jb/에 저장합니다(제출 색인 폴더 data/.indexes/jb/에는 쓰지 않음).
2. 답변 캐시: 키 = (정규화 질문, index_run_id, 프롬프트 버전, DEFAULTS 해시). 값은 응답 전체입니다. 캐시를 쓰면 usage 토큰은 0으로 넣지 않고, 원래 호출의 usage를 그대로 돌려줍니다(공식 규격: 토큰 필드 누락·음수 금지). 로그에는 cache_hit=true를 남깁니다.
3. 정규화: 앞뒤 공백, 연속 공백, 전각·반각만 맞춥니다. 의미가 비슷한 질문을 같은 키로 묶지 않습니다.
4. index_run_id나 설정이 바뀌면 자동으로 무효가 되는지 테스트합니다.

[측정] dev 10문항 + jb_eval 51문항을 캐시 off 1회, on 2회(첫 실행은 미스, 두 번째는 히트) 실행해 P50·P95 시간, 질문당 토큰·비용, 답변 동일 여부를 비교합니다. 공식 평가는 한 질문을 한 번씩만 묻기 때문에 대회 점수에는 영향이 거의 없다는 점과, 재시도·데모·반복 평가에서의 효과를 함께 적습니다.

[완료 기준] pipelines/jb/artifacts/stage4_cache.md에 전후 비교표, 캐시 키 설계와 무효화 규칙, 규칙 준수 근거를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 4단계 - Step 5. 최적화 ②: 쿼리 리라이트

실행 한도: 긴 작업

```text
gpt-6-luna 쿼리 리라이트를 옵션으로 추가하고 검색·답변 효과를 재 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절, 평가는 stage4_eval.py와 artifacts/compare_retrieval.py를 씁니다.

[배경] grid54_summary.md에서 E07·Q08·T11·T14(사양 수치·모델 구분 질문)는 모든 구성에서 상위 5개 밖이었습니다. 질문 문장과 설명서 표현(예: "사양", "용지 용량", 절 제목)이 달라서입니다.

[만들 것] pipelines/jb/rewrite.py, DEFAULTS["rewrite"] = None | {"mode": "expand" | "multi", "max_queries": 3}
1. 질문 1개를 gpt-6-luna 1회 호출(낮은 reasoning, 짧은 출력)로 검색용 질의로 바꿉니다. 모델 코드는 원문 그대로 지키고, 새 모델 코드를 만들지 않습니다(모델 필터는 원 질문 기준 그대로).
   - expand: 원 질문 + 설명서 용어로 바꾼 질의 1개를 이어 붙여 한 번 검색
   - multi: 원 질문과 질의 최대 2개를 따로 검색해 RRF로 합침
2. 리라이트 호출의 토큰을 usage에 더합니다(공식 규격: 질문 처리 중 모든 LLM 호출 합계). 실패·시간 초과(5초)면 원 질문으로 검색합니다.
3. 답변 LLM에는 원 질문을 그대로 넘깁니다.
4. 로그에 rewrite.queries, rewrite.seconds, rewrite.tokens를 남깁니다.

[측정]
- 검색: jb_eval·dev에서 Hit@5, MRR, Evidence@5를 off / expand / multi로 비교하고, E07·Q08·T11·T14가 들어오는지 따로 봅니다.
- 답변: 세 질문셋 × 2회로 Answer Accuracy, 거절 혼동표(점수 거절 임계값이 리라이트 뒤에도 맞는지), P95, 질문당 토큰·비용.
- 채택 조건 후보: 확장셋 Hit@5 +0.02 이상, 부당 거절 증가 없음, P95 증가 3초 이하.

[완료 기준] pipelines/jb/artifacts/stage4_rewrite.md에 전후 비교표, 문항별로 좋아진 것·나빠진 것(id만), 비용·지연 증가, 추천 여부와 이유를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 4단계 - Step 6. 생성 모델 2개 비교 (오프라인)

실행 한도: 긴 작업

```text
같은 검색 결과와 같은 프롬프트로 생성 모델 2개의 정확도·시간·비용을 비교해 주세요. 프로젝트 필수 구현 "생성 모델 2개 이상 비교"에 해당합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절을 따릅니다.

[중요: 공식 규칙]
공식 평가에서는 gpt-6-luna만 쓸 수 있고 여러 생성 모델을 섞어 쓰는 것도 금지입니다. 그래서 이 비교는 오프라인 보고서용입니다.
- 두 번째 모델 호출 코드는 pipelines/jb/artifacts/compare_generation.py 안에만 둡니다.
- pipelines/jb/__init__.py, generate.py, main.py에서 이 파일을 import하지 않습니다. 테스트로 확인합니다.
- 제출 구성은 gpt-6-luna 그대로입니다.

[비교 모델] gpt-6-luna(reasoning low), gpt-6-luna(reasoning medium), <사람이 정한 두 번째 생성 모델 ID>

[할 일]
1. 검색 고정: 세 질문셋을 현재 기본 구성으로 한 번 검색해, 질문마다 LLM에 넘기는 메시지(시스템 프롬프트 + 근거 8개 + 질문)를 data/.eval/stage4/generation_inputs.jsonl에 저장합니다. 모든 모델이 이 파일을 그대로 입력으로 씁니다.
2. 모델마다 2회 생성합니다. [NO_ANSWER] 처리, 근거 번호 줄(Step 3) 처리는 jb와 같은 함수로 합니다.
3. 채점은 Step 1의 자동 채점(gpt-6-luna 판정)을 쓰고, 모델 이름은 채점기에 넘기지 않습니다.
4. 지표: Answer Accuracy, 거절 혼동표, 지시 위반 수(근거에 없는 값, 형식 위반, 번호 줄 누락), P50·P95 생성 시간, 질문당 입력·출력 토큰, 공개 단가 기준 예상 비용(단가와 확인 날짜 명시), 반복 실행 간 판정 변화 수.
5. 오답 유형을 모델별로 5개씩 골라 비교합니다(id와 한 줄 설명만).

[완료 기준] pipelines/jb/artifacts/stage4_generation_models.md에 비교표, 오답 유형, "제출은 gpt-6-luna로 고정" 이유와 reasoning low/medium 중 추천을 적어 주세요.
```

### 4단계 - Step 7. (선택) LLM 리랭킹

실행 한도: 긴 작업

```text
gpt-6-luna로 Hybrid 후보를 다시 정렬하는 검색 C′를 옵션으로 추가하고 비교해 주세요. 3단계 검색 C(bge-reranker-v2-m3)는 로컬 모델이라 공식 평가에서 쓸 수 없어 채택하지 않았습니다. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절을 따릅니다.

[만들 것] DEFAULTS["rerank"] = {"model": "gpt-6-luna", "top_n": 20, "input": "parent_head"} (기본 None)
1. Hybrid 상위 top_n 후보(부모 기준 중복 제거)를 번호와 함께 앞부분 400자씩 넘기고, 질문에 답하는 데 필요한 순서대로 번호 목록을 JSON으로 받습니다. 받은 목록에 없는 후보는 원래 순서대로 뒤에 붙입니다.
2. 실패·시간 초과(8초)면 Hybrid 순서를 씁니다. 리랭킹 토큰을 usage에 더합니다.
3. check_defaults()의 "RERANK is set but answer() has no re-ranking step" 검사를 새 구현에 맞게 바꿉니다.

[측정] top_n 10/20, input parent_head/child로 Hit@5, MRR, Evidence@5, Answer Accuracy(2회), P95, 토큰을 Step 5 채택 구성 위에서 비교합니다. 3단계 채택 기준(MRR +0.02)을 그대로 씁니다.

[완료 기준] pipelines/jb/artifacts/stage4_llm_rerank.md에 비교표와 추천 여부를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 4단계 - Step 8. 비교와 기본값 결정, 제출 준비

실행 한도: 긴 작업

```text
4단계 Step 2~7 결과로 jb 기본 구성을 정하고 제출 준비를 해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-stage4-generation-tasks.md 2절을 따릅니다.

[할 일]
1. 후보 구성을 4개 이하로 추립니다(예: 기준선 / 거절 v3 / + cited_first / + 리라이트). 세 질문셋 × 3회로 다시 실행해 대회 점수 추정, Answer Accuracy, Evidence@5, 거절 혼동표, P95, 질문당 토큰·비용을 비교합니다.
2. 채택 규칙: 대회 점수 추정 평균이 기준선보다 높고, 부당 거절이 늘지 않고, P95가 30초 이하이며, 형식 오류가 0인 구성 중 점수가 가장 높은 것. 차이가 반복 실행 편차보다 작으면 단순한 구성을 고릅니다.
3. 채택 구성으로 DEFAULTS 기본값을 바꾸고, __init__.py 맨 위 DEFAULTS 주석에 결정 근거(산출물 파일 이름)를 적습니다. check_defaults()가 통과해야 합니다.
4. pipelines/jb/artifacts/preflight_check.py로 공통 10문항 형식 검사(usage 포함)를 통과하는지 확인합니다.
5. pipelines/jb/README.md에 4단계 구성, stage4_eval.py 사용법, 캐시 위치와 지우는 방법, 오프라인 비교 스크립트는 제출 경로에 쓰지 않는다는 설명을 추가합니다.

[완료 기준] pipelines/jb/artifacts/stage4_summary.md에 다음을 적어 주세요.
- 최종 비교표와 채택 구성, 이유
- 필수 구현 대응표: 최적화(캐싱·리라이트 전후), 생성 모델 비교, 근거 기반 답변·거절 구분
- 남은 오답 유형과 5단계(11/26~27 실패 유형 개선)로 넘길 사항
- preflight_check 결과
```

### 4단계 - Step 9. 완료 검토

실행 한도: 짧은 작업

```text
4단계 작업(docs/jb-stage4-generation-tasks.md Step 1~8)이 완료 기준대로 끝났는지 검토하고, 결과를 pipelines/jb/artifacts/stage4_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다. 재실행 결과는 pipelines/jb/artifacts/review4/ 아래에 씁니다.

[확인]
- 공식 모델 규칙: answer()·--serve 경로의 LLM 호출이 모두 gpt-6-luna인지(코드 검색과 로그), compare_generation.py가 제출 경로에서 import되지 않는지, usage 토큰 합계가 리라이트·리랭킹·답변 호출을 모두 포함하는지
- 캐시: 키가 같은 질문에만 맞는지, index_run_id·설정 변경 시 무효화되는지, 캐시 히트 응답의 usage 형식
- stage4_summary.md 수치와 채택 구성으로 재실행한 결과(세 질문셋 1회)가 반복 편차 안에서 일치하는지
- 자동 채점과 사람 판정 일치표(Step 1)
- 형식: evidence 5개 이하, answer 빈 값 0, retrieved_chunk_ids 20개 이하, 64KB, preflight_check 통과, tests/ unittest 통과
- 변경 파일이 pipelines/jb/와 tests/test_jb.py 안에만 있는지(git status, git diff --stat main), API 키·비공개 문항 문장이 산출물에 없는지, 캐시·평가 로그가 Git 무시 대상인지

[보고서 형식] 요약(Step별 판정: 완료 / 부분 완료 / 미완료 / 사람 작업 대기), Step별 상세, 발견한 문제(중요/보통/사소), 사람이 할 일
```

## 5. 일정

| 시점 | Step | 비고 |
| --- | --- | --- |
| 11/24(화) 오후 | 사람 준비, Step 1 | 평가 하네스가 모든 비교의 기준 |
| 11/24(화) 저녁 | Step 2, Step 4 (동시 가능) | Step 2 결과가 좋으면 11/25 첫 제출에 반영 검토 |
| 11/25(수) 오전 | Step 3 | 거절 v3 + cited_first로 그날 제출 후보 |
| 11/25(수) 오후 | Step 5, Step 6 | Step 6은 오프라인이라 제출과 무관 |
| 11/25(수) 저녁 | (Step 7), Step 8, Step 9 | 다음 날 제출 구성 확정 |

정규 제출은 하루 2회입니다. 각 Step의 결과가 기준선보다 확실히 좋을 때만(Step 8 채택 규칙과 같은 기준) 중간 제출합니다.

## 6. 사람이 할 일 (Step 8 이후)

- [ ] 결과를 확인하고 커밋·push, main PR
- [ ] 8001 제출 서버를 재시작하고 Preflight를 다시 실행 (코드 SHA가 바뀜. 색인은 그대로)
- [ ] `docs/submissions.md`에 SHA, 구성, 비교 점수 기록
- [ ] 캐시를 켰다면 제출 전에 `data/.cache/jb/`를 비울지 결정 (평가 문항이 이전 실행과 같으면 이전 답이 그대로 나감)
