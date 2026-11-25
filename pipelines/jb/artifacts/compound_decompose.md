# jb 복합 질문 Step 2: 리라이트 하위 질문 분해 (decompose)

2026-11-25 · 브랜치 `jb/pipeline-dev` · 작업 목록: [docs/jb-compound-question-tasks.md](../../../docs/jb-compound-question-tasks.md) Step 2

## 1. 바뀐 것

- `rewrite.py`: `MODES`에 `"decompose"` 추가. 기존 리라이트와 같은 `gpt-6-luna` 1회 호출(reasoning low, 5초 제한, JSON 스키마 `sub_questions`, 출력 상한 900토큰)로 `{"parts": [{"ask", "query", "models"}]}`를 받습니다. 프롬프트에 일상어 → 설명서 용어 대응 예(`TERM_EXAMPLES`: 켜기/끄기 → 설정/해제·활성화, 저절로 꺼짐 → 자동 전원 끄기, 예약 전송 → 지연 팩스 등 14줄)를 넣었습니다.
- 정리 규칙(`sanitize_parts`): parts 최대 3개(넘치면 `over_limit`), 빈 query 버림(`empty_query`), 같은 query·models 중복 버림(`duplicate`), models는 원 질문에 쓰인 모델만 정식 코드로 남기고 나머지는 빼서 `new_model_code`로 기록, query에 질문에 없는 모델 코드가 있으면 그 part를 버림, part의 모델(없으면 질문의 모델)이 query에 없으면 앞에 붙임. ask가 비면 query로 채웁니다.
- 반환값에 `parts`가 추가됐습니다(expand·multi는 항상 `[]`). 실패·시간 초과·형식 오류·쓸 수 있는 part 0개면 `ok=False`, `parts=[]`이고, 쓴 토큰은 그대로 `tokens`에 남아 usage에 더해집니다.
- decompose는 `queries=[]`를 돌려주므로 **검색은 지금처럼 질문 전체로 합니다**(하위 질문별 검색은 Step 3).
- 로그(`rewrite` 항목): decompose일 때 `n_parts`, `parts`(각 ask·query·models), `dropped`를 기록합니다. expand·multi 로그 형식은 그대로입니다.
- `DEFAULTS["rewrite"]` 기본값(multi)은 바꾸지 않았습니다.

## 2. 측정 방법

- 질문셋: Step 1 산출물(`compound_eval.jsonl`, `portal31.jsonl`)이 아직 없어서, Step 1이 지정한 원본으로 같은 범위를 구성했습니다(`compound_decompose.py`).
  - portal31: `eval/dhs-portal-queries-2026-11-24.md` 3~33행 → portal-01~31(1·2행은 오프라인 중복).
  - compound_eval(19): Step 1 목록의 portal 16·17·18·20·26·27 + 정답 키 D1-02·06·08·11·17·19·22·25·29·30, DEV-06·07·08. Step 1의 새 복합 질문 10개는 아직 없어 포함하지 않았습니다.
  - 기대 하위 항목 수는 사람이 붙인 임시 라벨입니다. portal 19·25는 Step 1 목록에는 없지만 두 가지를 묻는 질문이라 2로 붙였고, 나머지 portal은 1입니다.
- 호출만 측정했습니다(검색·답변 없음). 각 문항 2회, 4개 동시 실행, 모두 88회 호출.
- 상세 표(질문·ask·query 원문 포함)는 비공개 문항 규칙에 따라 `data/.eval/compound_decompose/detail.md`(Git 제외)에 있습니다.

## 3. 분해 정확도

| 질문셋 | 기대 수와 같게 나눔 | 단일인데 나눔 | 복합인데 1개만 | 호출 실패 |
| --- | --- | --- | --- | --- |
| compound_eval (19문항 × 2회) | 36/38 (94.7%) | — | 0/38 | 0/38 |
| portal31 복합 (8문항 × 2회) | 13/16 (81.2%) | — | 0/16 | 1/16 |
| portal31 단일 (23문항 × 2회) | 46/46 (100%) | **0/46 (0%)** | — | 0/46 |

- 복합 질문을 1개로 뭉친 경우는 없었고, 단일 질문을 잘못 나눈 경우도 없었습니다.
- 모델 2개를 묻는 문항(portal-16·17·18·19, D1-02·11·19·22·25·29, DEV-06·07)은 모두 모델별 part로 나뉘었고, part마다 models에 해당 모델 하나만 들어갔습니다.
- 한 모델에 두 항목을 묻는 문항(portal-25·26·27, D1-06·08·17·30, DEV-08)은 항목별 2 part로 나뉘었습니다.
- `dropped`는 88회 모두 비었습니다(새 모델 코드·빈 query·4개 이상 출력 없음).
- 실행마다 parts 수가 바뀐 문항은 portal-19 하나이고, 원인은 시간 초과 1회입니다(분해 결과가 달라진 문항은 없음).

### 기대 수와 다르게 나뉜 사례 (id만)

| id | 기대 | 결과 | 내용 |
| --- | ---: | --- | --- |
| portal-20 | 2 | 3 (2회 모두) | LINE 단자 항목을 모델별(HL-L2464DW / MFC-L2885DW)로 나누고 유선 LAN 규격 항목을 따로 둠. 질문 의도에 어긋나지 않으며, 근거 쪽이 2곳이라 Step 3에서 자리가 하나 더 쓰이는 정도입니다. |
| portal-19 | 2 | 0 (r1) / 2 (r2) | r1은 API 시간 초과(5.01초)로 `parts=[]` → 질문 전체 검색으로 돌아감(의도한 동작). |

## 4. 시간·토큰 (88회)

| 항목 | 값 |
| --- | --- |
| 호출 시간 평균 / 중앙값 | 1.96초 / 1.69초 |
| P95 / 최대 | 3.95초 / 5.01초(시간 초과 1회, 1.1%) |
| 입력 토큰 평균 | 879 (프롬프트에 용어 대응 예가 들어가 expand·multi보다 큼) |
| 출력 토큰 평균 / 최대 | 120 / 395 (상한 900 안) |

- 리라이트 호출은 질문 임베딩과 함께 돌기 때문에(`run_search`), 문항 시간에 더해지는 몫은 대개 호출 시간보다 작습니다. 5초 제한과 문항 예산 55초 안에 있습니다.
- 4개 동시 실행 조건이라 서버의 단일 요청 처리 시간과는 조금 다를 수 있습니다.

## 5. 남은 일·주의

- Step 1의 `compound_eval.jsonl`·`portal31.jsonl`이 생기면 `compound_decompose.py`의 질문셋을 그 파일로 바꿔 다시 재는 것이 좋습니다(새 복합 질문 10개 포함). 기대 항목 수 라벨은 사람 확인 전입니다.
- 시간 초과가 1/88회 있었습니다. Step 3에서 `parts=[]`이면 질문 전체 검색으로 돌아가는 경로를 테스트로 고정해야 합니다.
- 실행: `.venv/Scripts/python.exe pipelines/jb/artifacts/compound_decompose.py --repeat 2` (`--report-only`로 표만 다시 출력).
