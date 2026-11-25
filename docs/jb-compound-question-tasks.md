# jb 파이프라인: 복합 질문(이중 질문)을 모두 답하기 (WorkPlace 작업)

2026-11-24 · 브랜치 `jb/pipeline-dev` · 선행 문서: [jb 4단계](jb-stage4-generation-tasks.md) · 측정 기록: [jb 리라이트 정답 키 채점](../eval/2026-11-24-answer-key-review-jb-rewrite.md), [DHS Portal 31문항 jb 리라이트 채점](../eval/dhs-portal-jb-rewrite-check-2026-11-24.md)

"A는 몇 건이고, B는 어떻게 되나요?"처럼 두 가지를 함께 묻는 질문에서 jb는 한쪽만 답하는 경우가 많습니다. 질문 전체로 한 번 검색하기 때문에 앞 항목의 근거가 상위를 차지하고, 뒤 항목의 근거는 LLM이 받는 부모 8개 밖으로 밀립니다. 이 문서는 질문을 하위 질문으로 나눠 따로 검색하고, 근거 자리를 하위 질문마다 나눠 주고, 항목별로 답하게 하는 WorkPlace 작업 목록입니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 1. 확인된 사례

LLM에 넘어가는 부모 순위(8위 안이어야 LLM이 봄)입니다. 리라이트를 끈 jb, 색인 `c67385d13a0b` 기준입니다.

| 질문 (Portal 번호) | 필요한 근거 | 질문 전체로 검색 | 하위 질문으로 나눠 검색 |
| --- | --- | --- | --- |
| MFC-L2805DW 예약 팩스 최대 건수 / 재설정 시 예약 팩스 (#26) | L161 / **L505** | 4위 / **50위 밖** | 1위 / **5위** |
| HL-L2464DW·MFC-L2885DW LINE 단자 / 유선 LAN 규격 (#20) | **L627** | **27위** | **1위** |
| MFC-T930DW 저널 출력 전 자동 꺼짐 / 자동 꺼짐 최대 시간 (#27) | I212 / **I417** | 1위 / **24위** | 1위 / **1위** |
| DCP-T730DW·MFC-T930DW Wi-Fi 켜기/끄기 (#17, 모델 2개) | I258 (모델별 청크 2개) | 50위 밖 (리라이트 켜면 #01만 들어옴) | (측정 전) |
| MFC-L2805DW 재설정 시 추가 초기화 / MFC-L2885DW에서 남는 것 (#16) | L505 / L506 | (측정 전) | (측정 전) |

쿼리 리라이트(expand)를 켜면 Portal 31문항이 22 → 27개로 좋아졌지만, 남은 오답 4건 중 3건(#16, #17, #26)이 이 유형입니다.

## 2. 공통 조건 (모든 Step)

- 수정은 `pipelines/jb/`와 `tests/test_jb.py` 안에서만 합니다. `main.py`와 다른 파이프라인 폴더는 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`로 합니다. 패키지 설치와 git commit/push는 WorkPlace에서 할 수 없으므로, 필요하면 "사람이 할 일"로 적습니다.
- API 키는 루트 `.env`에서 읽고, 키 값을 출력·로그·파일에 쓰지 않습니다.
- **공식 모델 규칙**: 질문 처리 중 LLM 호출은 모두 `gpt-6-luna`, 임베딩은 `text-embedding-3-small`만 씁니다. 응답 `usage`에는 리라이트·분해·답변·재검색 등 질문 하나에 쓴 모든 LLM 호출의 토큰을 더합니다.
- **시간 제한**: 문항당 60초(서버 쪽 예산 `QUESTION_BUDGET_S` 55초). 새 단계도 이 예산 안에서 돌고, 예산이 모자라면 지금 동작(질문 전체 검색)으로 돌아갑니다.
- **새 기능은 옵션으로**: 새 동작은 `DEFAULTS`의 옵션으로 추가하고 기본값은 켜지 않습니다. 기본값은 Step 6에서 비교 결과를 보고 정합니다.
- **제출 서버 보호**: `data/.indexes/jb/`를 덮어쓰지 않습니다. 이 작업은 색인을 다시 만들 필요가 없습니다.
- **비결정성**: LLM이 들어간 비교는 구성마다 최소 2회 실행하고, 평균과 실행마다 판정이 바뀐 문항 수를 함께 적습니다.
- **비공개 문항**: 1일차·Portal 질문 문장은 산출물 md에 옮기지 않고 id나 번호만 적습니다.
- **Git 예외**: 올려야 할 새 스크립트·요약 md는 `pipelines/jb/.gitignore`에 예외 줄을 추가합니다. 실행 결과 JSONL은 `data/.eval/` 아래에 둡니다.
- **평가 도구**: `pipelines/jb/artifacts/stage4_eval.py`(자동 채점, `--override`, `--repeat`, `--compare`)를 씁니다.

## 3. 사람이 먼저 할 일

- [ ] 쿼리 리라이트(`DEFAULTS["rewrite"]`) 관련 작업 중인 변경이 있으면 커밋해 두고 시작합니다. 이 작업은 `rewrite.py`를 확장합니다.
- [ ] Step 1에서 만드는 복합 질문셋의 정답 쪽을 PDF로 확인해 줍니다(표본 확인).

## 4. Step 목록

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 1 | 복합 질문셋과 기준선 | 긴 작업 | 없음 | `artifacts/compound_eval.jsonl`, `artifacts/portal31.jsonl`, `compound_baseline.md` |
| 2 | 리라이트에서 하위 질문 분해 | 긴 작업 | 1 | `rewrite.py` `decompose` 모드, 테스트 |
| 3 | 하위 질문별 검색과 근거 자리 나누기 | 긴 작업 | 2 | `__init__.py` `DEFAULTS["compound"]`, 테스트, `compound_retrieval.md` |
| 4 | 항목별 답변 프롬프트 | 짧은 작업 | 3 | `generate.py` 항목 목록 규칙, 테스트 |
| 5 | (선택) 빠진 항목만 다시 찾기 | 긴 작업 | 4 | `__init__.py` 옵션, `compound_retry.md` |
| 6 | 비교와 기본값 결정 | 긴 작업 | 3, 4 (5는 했으면) | `compound_summary.md`, README |
| 7 | 완료 검토 | 짧은 작업 | 6 | `compound_review.md` |

Step 2·3·4·5는 같은 경로(`rewrite.py` → `run_search` → `_answer` → `generate.py`)를 차례로 바꾸므로 순서대로 합니다.

### 복합 질문 - Step 1. 복합 질문셋과 기준선

실행 한도: 긴 작업

```text
jb의 복합 질문(한 질문에 두 가지 이상을 묻거나, 모델 2개를 함께 묻는 질문) 처리를 측정할 질문셋과 기준선을 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 기존 코드의 동작은 바꾸지 않습니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[만들 것]
1. pipelines/jb/artifacts/portal31.jsonl: eval/dhs-portal-answer-check-2026-11-24.md 표의 31개 질문을 id(portal-01~31), question, answerable(28~31번은 false), gold(문서·PDF 쪽), answer_hint 필드로 옮깁니다. gold와 answer_hint는 그 문서의 DHS 확인 답변·오답 노트(PDF 쪽 포함)를 근거로 채우고, 문서에 쪽이 없는 문항은 chunk_view로 찾아 PDF와 대조합니다(python -m pipelines.jb.chunk_view --find ...). 확인하지 못한 칸은 비워 두고 목록으로 적습니다.
2. pipelines/jb/artifacts/compound_eval.jsonl: 복합 질문만 모은 질문셋. 같은 필드에 items(하위 항목별 {"ask": 짧은 설명, "gold": [...], "hint": ...})를 더합니다. 대상:
   - portal31의 16, 17, 18, 20, 26, 27번, 정답 키(eval/brother10-public-v2-answer-key-review.jsonl)의 D1-02, D1-06, D1-08, D1-11, D1-17, D1-19, D1-22, D1-25, D1-29, D1-30, DEV-06, DEV-07, DEV-08
   - 새로 만든 복합 질문 10개 이상(설명서·QSG에서 두 항목이 서로 다른 쪽에 있는 경우 위주). 새 문항의 gold는 PDF로 확인합니다.
3. 기준선(각 2회, stage4_eval.py): 리라이트 끔 / 리라이트 expand. 질문셋은 compound_eval, portal31, 정답 키 50문항.
   - 지표: Answer Accuracy, Evidence@5, 그리고 복합 질문 전용으로 "항목 적중률"(하위 항목별로 정답 쪽 부모가 LLM 입력 8개 안에 든 비율)과 "항목 답변률"(하위 항목별로 답이 들어 있는 비율).
   - 항목 적중률은 retrieval 로그의 retrieved_chunk_ids와 부모 매핑으로 계산하고, 항목 답변률은 자동 채점에서 항목별 판정을 받도록 채점 프롬프트에 items를 넘깁니다.

[완료 기준] pipelines/jb/artifacts/compound_baseline.md에 질문셋 구성(문항 수, 유형: 두 항목 / 두 모델 / 세 항목 이상), gold 확인 결과와 미확인 목록, 기준선 표(두 구성 × 세 질문셋 × 2회), 항목 적중률이 낮은 문항 목록(id와 빠진 항목)을 적어 주세요. 1일차·Portal 질문 문장은 md에 쓰지 않습니다.
```

### 복합 질문 - Step 2. 리라이트에서 하위 질문 분해

실행 한도: 긴 작업

```text
jb의 쿼리 리라이트(pipelines/jb/rewrite.py)에 하위 질문 분해 모드를 추가해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[배경] rewrite.py에는 expand(검색어 1개 덧붙임)와 multi(검색어 여러 개를 RRF로 합침)가 있습니다. multi도 결과를 하나로 합치기 때문에 뒤 항목의 근거가 다시 밀립니다. 분해 결과는 하위 질문마다 따로 써야 합니다.

[할 일]
1. MODES에 "decompose"를 추가합니다. 같은 gpt-6-luna 1회 호출로 아래 JSON을 받습니다(추가 호출 없음).
   {"parts": [{"ask": "하위 질문(원 질문 표현)", "query": "설명서 용어로 바꾼 검색어", "models": ["모델 코드", ...]}]}
   - 질문이 한 가지만 물으면 parts는 1개입니다.
   - 모델 2개를 묻고 모델마다 답이 다를 수 있으면 모델별로 나눕니다(예: Wi-Fi 켜기/끄기 → DCP-T730DW / MFC-T930DW).
   - parts는 최대 3개. 모델 코드는 원 질문에 있는 것만 허용하고 새 모델 코드를 만들지 않습니다(없는 코드는 버리고 dropped에 기록).
   - query는 설명서 용어 쪽으로(예: "켜기/끄기" → "실행/해제 활성화", "저절로 꺼짐" → "자동 전원 끄기", "예약 전송" → "지연 팩스"). 프롬프트에 이런 대응 예시 목록을 넣습니다.
2. 반환값에 parts를 더하고, 실패·시간 초과(5초)·형식 오류면 parts=[]로 돌려줍니다(호출 쪽은 지금처럼 질문 전체로 검색). 토큰은 지금처럼 usage에 더해집니다.
3. 로그(rewrite 항목)에 parts 수, 각 ask·query·models, dropped를 남깁니다.
4. 테스트: JSON 파싱(정상, parts 0개, 4개 이상, 모르는 모델 코드, 빈 query), 시간 초과 시 빈 parts, expand·multi 동작이 그대로인지.
5. 측정(호출만, 검색 변경 전): compound_eval과 portal31에서 분해 결과를 사람이 읽기 쉬운 표로 남기고, 실제 하위 항목 수와 맞게 나눈 비율, 단일 질문을 잘못 나눈 비율, 호출 시간·토큰을 적습니다.

[완료 기준] pipelines/jb/artifacts/compound_decompose.md에 분해 정확도 표와 잘못 나눈 사례(id만), 시간·토큰을 적어 주세요. tests/ unittest가 모두 통과해야 합니다. DEFAULTS 기본값은 바꾸지 않습니다.
```

### 복합 질문 - Step 3. 하위 질문별 검색과 근거 자리 나누기

실행 한도: 긴 작업

```text
Step 2의 parts로 하위 질문마다 따로 검색하고, LLM 입력과 응답 evidence의 자리를 하위 질문마다 나눠 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[만들 것] DEFAULTS["compound"] = None | {"min_parents_per_part": 2, "min_pages_per_part": 1}
1. run_search: rewrite 모드가 decompose이고 parts가 2개 이상이면, part마다 Hybrid 검색을 따로 합니다.
   - 검색어: part["query"](BM25와 벡터 모두). 모델 필터: part["models"]가 있으면 그 모델들, 없으면 원 질문의 모델.
   - 질문 임베딩은 part마다 1회(같은 질문 캐시 옵션이 켜져 있으면 함께 씀).
   - 원 질문 전체 검색도 1회 해 둡니다(점수 거절 신호 rrf_top1과 비교 로그용).
2. LLM 입력 부모 배분(LLM_EVIDENCE_K=8): part마다 상위 부모를 min_parents_per_part개씩 먼저 넣고(부모 중복 제거), 남은 자리는 part별 순위를 번갈아 채웁니다. 인접 부모 붙이기(attach_neighbors)는 지금처럼 그 뒤에 적용합니다.
3. 응답 evidence 배분(EVIDENCE_K=5): part마다 최소 min_pages_per_part쪽을 먼저 넣고 나머지는 번갈아 채웁니다. evidence_order="cited_first"가 켜져 있으면 인용 순서를 우선하되 part별 최소 쪽은 지킵니다.
4. 점수 거절: part 검색 중 하나라도 rrf_top1이 임계값 이상이면 거절하지 않습니다(한 항목만 근거가 약해도 다른 항목은 답해야 하므로). 이 결정을 로그에 남깁니다.
5. 로그: part별 상위 chunk_id·점수, 배분 결과(어느 부모가 어느 part 몫인지), 시간.
6. retrieved_chunk_ids(최대 20개)는 part별 상위를 번갈아 채웁니다.
7. 테스트: part 2개·3개 배분, 부모 중복, part 하나의 결과가 비었을 때, parts가 1개면 지금 동작과 같은지, evidence 5개·retrieved 20개 제한, 점수 거절 규칙.

[측정] compound_eval·portal31·정답 키 50문항에서 (리라이트 expand) vs (decompose + compound)를 2회씩. Step 1의 항목 적중률, Answer Accuracy, Evidence@5, P95, 질문당 토큰. 단일 질문(parts 1개)에서 결과가 바뀌지 않는지 따로 확인합니다.

[완료 기준] pipelines/jb/artifacts/compound_retrieval.md에 비교표, 항목 적중률이 오른 문항·내려간 문항(id만), 시간·토큰 증가를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 복합 질문 - Step 4. 항목별 답변 프롬프트

실행 한도: 짧은 작업

```text
parts가 2개 이상일 때 답변 LLM이 항목마다 답하도록 프롬프트를 보완해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[할 일]
1. generate.py: parts가 2개 이상이면 사용자 메시지 앞에 "[답할 항목] (1) … (2) …"를 넣고, 시스템 프롬프트에 규칙 하나를 더합니다(프롬프트 버전 v3를 바꾸지 않고 compound일 때만 붙는 규칙):
   "[답할 항목]의 각 항목에 순서대로 답하세요. 어떤 항목의 근거가 없으면 그 항목만 '설명서에서 확인되지 않습니다'라고 쓰고 다른 항목은 답하세요. 모든 항목의 근거가 없을 때만 [NO_ANSWER]를 출력하세요."
2. 근거 블록에 어느 항목 몫인지 표시합니다(예: "[근거 3] (항목 2) 문서 …").
3. 거절 판정(is_refusal)은 그대로 둡니다. 한 항목만 "확인되지 않습니다"인 답은 다른 문장이 있으므로 거절로 바뀌지 않는지 테스트로 확인합니다.
4. 테스트: 항목 목록과 규칙이 compound일 때만 들어가는지, 근거 표시, parts 1개일 때 프롬프트가 지금과 같은지.

[측정] Step 3 구성 + 이 Step을 compound_eval·portal31에서 2회. 항목 답변률과 Answer Accuracy를 Step 3 결과와 비교합니다.

[완료 기준] 결과를 pipelines/jb/artifacts/compound_retrieval.md에 "Step 4" 절로 덧붙여 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 복합 질문 - Step 5. (선택) 빠진 항목만 다시 찾기

실행 한도: 긴 작업

```text
Step 4 뒤에도 한 항목만 "설명서에서 확인되지 않습니다"로 남는 경우, 그 항목만 다시 검색해 한 번 더 답하게 하는 옵션을 만들어 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[만들 것] DEFAULTS["compound"]["retry_missing"] = False (기본 off)
1. 답변에서 항목별로 "확인되지 않습니다"인 항목을 찾습니다(항목 번호 또는 문장 순서 기준, 규칙은 테스트로 고정).
2. 빠진 항목의 query로 상위 부모를 더 깊게(예: 다음 8개) 가져와, 그 항목 몫 근거를 바꿔 넣고 답변 LLM을 1회 더 부릅니다. 두 번째 답에서도 빠지면 첫 답을 씁니다.
3. 남은 시간 예산이 20초 미만이면 재시도하지 않습니다. 두 호출의 토큰을 모두 usage에 더합니다.
4. 로그: 재시도 여부, 빠진 항목, 추가 부모, 결과(채움/그대로).

[측정] compound_eval·portal31 2회: 재시도 비율, 채워진 항목 수, Answer Accuracy, P95, 질문당 토큰 증가.

[완료 기준] pipelines/jb/artifacts/compound_retry.md에 비교표와 추천 여부를 적어 주세요. tests/ unittest가 모두 통과해야 합니다.
```

### 복합 질문 - Step 6. 비교와 기본값 결정

실행 한도: 긴 작업

```text
복합 질문 작업(Step 2~5)의 결과로 jb 기본 구성을 정해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 공통 조건은 docs/jb-compound-question-tasks.md 2절을 따릅니다.

[할 일]
1. 후보 구성(4개 이하): 리라이트 끔 / 리라이트 expand / decompose + compound(+ 항목별 프롬프트) / + retry_missing.
2. 질문셋: compound_eval, portal31, 정답 키 50문항, jb_eval(51), dev(10)을 각 3회. 대회 점수 추정(100×(0.7×Answer+0.3×Evidence@5)), 항목 답변률, 거절 혼동표(답할 수 없는 문항의 거절 유지), P95, 질문당 토큰·비용.
3. 채택 규칙: 정답 키 50문항과 portal31의 대회 점수 추정 평균이 리라이트 expand보다 높고, 답할 수 없는 문항의 거절이 줄지 않고, P95가 30초 이하이며 형식 오류 0. 차이가 실행 편차보다 작으면 단순한 구성을 고릅니다.
4. 채택 구성으로 DEFAULTS("rewrite", "compound")를 바꾸고 __init__.py 맨 위 주석에 근거 파일을 적습니다. check_defaults()와 artifacts/preflight_check.py(형식·usage 검사)가 통과해야 합니다.
5. pipelines/jb/README.md에 복합 질문 처리 흐름(분해 → 하위 질문별 검색 → 근거 배분 → 항목별 답변)과 옵션을 적습니다.

[완료 기준] pipelines/jb/artifacts/compound_summary.md에 최종 비교표, 채택 구성과 이유, 남은 오답 유형, preflight_check 결과를 적어 주세요.
```

### 복합 질문 - Step 7. 완료 검토

실행 한도: 짧은 작업

```text
복합 질문 작업(docs/jb-compound-question-tasks.md Step 1~6)이 완료 기준대로 끝났는지 검토하고, 결과를 pipelines/jb/artifacts/compound_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다. 재실행 결과는 pipelines/jb/artifacts/review_compound/ 아래에 씁니다.

[확인]
- 공식 모델 규칙: 분해·검색·답변·재시도의 LLM 호출이 모두 gpt-6-luna이고, usage 토큰 합계에 모두 들어가는지(로그와 응답 대조)
- 단일 질문(parts 1개)에서 결과가 리라이트 expand와 같은지(정답 키 50문항 중 단일 질문 재실행)
- 근거 배분: part별 최소 부모·쪽이 지켜지는지, evidence 5개·retrieved_chunk_ids 20개·64KB 제한
- 시간: 문항당 예산 초과 시 질문 전체 검색으로 돌아가는지(시간 초과를 흉내 낸 테스트)
- compound_summary.md 수치와 채택 구성 재실행(compound_eval·portal31 1회)이 반복 편차 안에서 일치하는지
- 변경 파일이 pipelines/jb/와 tests/test_jb.py 안에만 있는지(git status, git diff --stat main), 1일차·Portal 질문 문장이 md에 없는지, API 키가 산출물에 없는지

[보고서 형식] 요약(Step별 판정: 완료 / 부분 완료 / 미완료 / 사람 작업 대기), Step별 상세, 발견한 문제(중요/보통/사소), 사람이 할 일
```

## 5. 일정

| 시점 | Step | 비고 |
| --- | --- | --- |
| 1일차 | Step 1, Step 2 | 질문셋 gold 확인은 사람이 표본 검토 |
| 2일차 | Step 3, Step 4 | 가장 효과가 큰 단계 |
| 3일차 | (Step 5), Step 6, Step 7 | Step 5는 시간이 남으면 |

## 6. 사람이 할 일 (Step 6 이후)

- [ ] 결과를 확인하고 커밋·push, main PR
- [ ] jb로 제출한다면 서버 재시작 후 Preflight 다시 실행 (코드 SHA가 바뀜. 색인은 그대로)
- [ ] `docs/submissions.md`에 SHA, 구성, 비교 점수 기록
