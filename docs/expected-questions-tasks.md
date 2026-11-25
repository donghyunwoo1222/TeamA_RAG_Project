# 예상 질문 100문항 초안 작성 (WorkPlace 작업, 간소화판)

2026-11-25 · 브랜치 `jb/pipeline-dev` · 사용 한도가 적어 꼭 필요한 작업만 남긴 판입니다.

Day-3(STRUCTURE) 평가 목적(표의 행·열, 모델별 사양 구분, 숫자·단위·조건, 그림·캡션, 근거 페이지 일치, 유사 모델 혼동)과 그동안 틀리기 쉬웠던 구조에 비중을 둔 예상 질문 100문항을 만들고, 한 번 돌려 시스템별 약점을 봅니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

**진행 상황:** Step 1(`2ff2216`, `eval/expected/pool.jsonl`)은 Day-3 보강 이전 계획으로 완료. 아래 Step 1-B부터 진행합니다.

## 1. 분포와 형식

| 구조 (`structure`) | 수 | 작성 Step |
| --- | --- | --- |
| 복합 `compound` (두 항목 근거가 다른 쪽 9, 세 항목 2, 같은 표의 두 칸 3) | 14 | 2 |
| 두 모델 비교 `two_models` (모델마다 다름 7, 한 모델만 해당 3) | 10 | 2 |
| 유사 모델 혼동 `near_model` (이름이 비슷한 대상 밖 모델이 같은 행·목록에 섞임) | 8 | 2 |
| 표 교차 `table_cell` (행 머리 × 열 머리로 정해지는 칸) | 12 | 3 |
| 수치·단위·경계 `numeric` (단위, 미만·이상·최대·약, 조건 붙은 값) | 8 | 3 |
| 조건부 `conditional` 6 · 전제 오류 `false_premise` 4 · 확정 불가 `undeterminable` 4 | 14 | 3 |
| 그림·캡션 `figure` (번호 설명 6, LED·아이콘 4, QSG 그림 단계 4) | 14 | 4 |
| 거절 함정 `hard_answerable` 5 · 거절 `unanswerable` 8 · 단일 `single` 7 | 20 | 4 |

목표: 질문은 일상어 위주(70% 이상), 근거가 표·각주·쪽 경계·그림인 문항 60% 이상, 10개 모델이 각 8~14회, 설명서 75% · QSG 25%.

**한 문항 (JSONL 한 줄)**

```json
{"id": "EXP-A01", "question": "…", "structure": "near_model", "models": ["DCP-T730DW"],
 "distractor_models": ["DCP-T735DW"], "answerable": true,
 "gold": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 459}],
 "items": [{"ask": "…", "gold": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 459}], "hint": "…", "anchor": "…"}],
 "evidence_form": "table_cell", "answer_hint": "…"}
```

- `items`: 채점 단위(단일 질문도 1개). `anchor`: gold 쪽 PDF 텍스트에 실제로 있는 짧은 문자열(자동 검증용). 그림 안에만 있는 글자면 주변 설명의 문자열을 씁니다.
- 거절 문항: `answerable: false`, `gold: []`, `items: []`. 확정 불가: `answer_hint`에 "확정할 수 없음"과 이유.
- `evidence_form`: `table_cell` / `table_row` / `footnote` / `page_split` / `figure` / `body` / `multi_page`.

## 2. 공통 조건

- 결과는 `eval/expected/` 아래에만 씁니다. 파이프라인 코드와 `main.py`는 바꾸지 않습니다.
- 질문은 작업자가 직접 씁니다(다른 생성 모델 사용 금지). 근거 확인은 `pymupdf`, `python -m pipelines.jb.chunk_view`, `python eval/dhs_chunk_view.py`로 합니다.
- 설명서 문장을 그대로 옮기지 않고, 공개·비공개 질문(`eval/` 아래 dev·practice·answer-key·day1·dhs-portal 파일)과 같은 사실(같은 모델+같은 쪽+같은 값)을 묻지 않습니다. `hint`·`answer_hint`는 80자 이내 요지만 씁니다.
- API는 Step 6에서만 씁니다. 키 값은 출력하지 않습니다.

## 3. Step 목록

| Step | 제목 | 선행 | 결과물 |
| --- | --- | --- | --- |
| 1-B | Day-3 후보 추가와 할당 | 1 | `pool_day3.jsonl`, `pool_day3.md` |
| 2 | 작성 A (32문항) | 1-B | `draft_a.jsonl` |
| 3 | 작성 B (34문항) | 1-B | `draft_b.jsonl` |
| 4 | 작성 C (34문항) | 1-B | `draft_c.jsonl` |
| 5 | 검증과 합치기 | 2, 3, 4 | `check_expected.py`, `expected-100.jsonl` |
| 6 | 한 번 돌려 보기 | 5 | `run_expected.py`, `baseline.md` |

Step 2·3·4는 서로 다른 파일에 쓰므로 동시에 진행할 수 있습니다.

### Step 1-B. Day-3 후보 추가와 할당

```text
eval/expected/pool.jsonl(Step 1, Day-3 이전 계획)에 Day-3 구조 후보를 더하고 docs/expected-questions-tasks.md 1절의 새 할당으로 다시 나눠 주세요. 기존 파일은 바꾸지 않고 eval/expected/pool_day3.jsonl, pool_day3.md만 씁니다.

1. eval/expected/pool_scan.py를 최소한으로 보강해 쪽마다 다음 신호를 더 뽑습니다.
   - 표: 열 머리가 2개 이상인 표(행×열 교차 후보), 머리글 단위
   - 수치: 단위가 붙은 수와 미만·이상·최대·약
   - 유사 모델: 대상 10개 모델과 이름이 비슷한 대상 밖 모델(DCP-T535DW, DCP-T735DW, MFC-T935DW, HL-L2480DW, DCP-L2680DW, MFC-L2800DW, MFC-L2880DW 등)이 같은 행·괄호 목록에 함께 있는 곳
   - 그림: 이미지가 있는 쪽과 그 근처 번호 설명·캡션 줄(page.get_images, get_text). 렌더링은 하지 않습니다.
2. pool_day3.jsonl: 구조마다 1절 수량의 1.2배 후보를 고릅니다. 기존 pool.jsonl 후보는 표·각주·쪽 경계 신호가 있는 것을 우선 옮기고(source_pool에 기존 id), 새 구조(table_cell, numeric, near_model, figure)는 새 후보를 만듭니다. 각 후보에 structure, step(2·3·4), document_id, pages, models, note(무엇을 물을지 한 줄)를 넣고, 같은 쪽이 두 Step에 가지 않게 합니다.
3. pool_day3.md: 구조별 후보 수와 Step별 배정 수 표만 적습니다.
```

### Step 2. 작성 A: 복합 14 + 두 모델 비교 10 + 유사 모델 혼동 8

```text
eval/expected/pool_day3.jsonl의 step=2 후보로 복합 14, 두 모델 비교 10, 유사 모델 혼동 8문항을 써서 eval/expected/draft_a.jsonl(id EXP-A01~)에 저장해 주세요. 형식과 조건은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

- 근거 쪽을 먼저 읽고 각 항목의 정답과 anchor를 정한 뒤 일상어로 질문을 씁니다.
- 복합: 뒤 항목이 덜 눈에 띄는 정보(재설정 영향, 최대·최소값, 예외)가 되게 합니다. items는 항목별로.
- 두 모델 비교: items를 모델별로. 한 모델만 해당되는 기능은 나머지 모델의 정답을 "목록에 없음"으로.
- 유사 모델: distractor_models를 채우고 answer_hint에 어느 행·목록의 값인지 적습니다. 잉크젯 4, 레이저 4.
- 마지막에 구조별 개수만 결과 요약에 적습니다.
```

### Step 3. 작성 B: 표 교차 12 + 수치·단위 8 + 조건부 6 + 전제 오류 4 + 확정 불가 4

```text
eval/expected/pool_day3.jsonl의 step=3 후보로 표 교차 12, 수치·단위·경계 8, 조건부 6, 전제 오류 4, 확정 불가 4문항을 써서 eval/expected/draft_b.jsonl(id EXP-B01~)에 저장해 주세요. 형식과 조건은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

- 표 교차: 행 머리와 열 머리가 모두 있어야 값이 정해지는 칸. answer_hint에 "어느 행 × 어느 열"을 적습니다.
- 수치: answer_hint에 단위와 경계 표현(미만·이상·최대·약)을 그대로 적습니다.
- 조건부: 조건(국가, 각주, 모델군, 용지 크기)을 질문에 넣어야 답이 하나로 정해지게 씁니다.
- 전제 오류: 그 모델에 없는 장치를 묻고, answer_hint에 "없음 + 대체 장치"를 적습니다.
- 확정 불가: 표 조건이 서로 맞지 않아 값을 정할 수 없는 경우. answer_hint에 "확정할 수 없음"과 이유.
- 마지막에 구조별 개수만 결과 요약에 적습니다.
```

### Step 4. 작성 C: 그림·캡션 14 + 거절 함정 5 + 거절 8 + 단일 7

```text
eval/expected/pool_day3.jsonl의 step=4 후보로 그림·캡션 14, 거절 함정 5, 거절 8, 단일 7문항을 써서 eval/expected/draft_c.jsonl(id EXP-C01~)에 저장해 주세요. 형식과 조건은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

- 그림: 고른 쪽만 PNG로 렌더링해 확인합니다(eval/expected/pages/, Git에 올리지 않음). 번호 설명 6, LED·아이콘 4, QSG 그림 단계 4. 그림과 설명을 함께 봐야 답이 나오게 씁니다.
- 거절 함정: 답이 설명서에 있지만 일상어·증상으로 물어 찾기 어려운 경우.
- 거절: 외부 OS·앱·서비스 3, 가격·A/S·보증 2, 인증 등급 1, 설명서가 다른 곳을 보라고만 하는 항목 2. 앞의 6개는 핵심 검색어가 설명서·QSG 전체 텍스트에 0건인지 확인합니다. 질문에 실제 모델 코드를 넣습니다.
- 단일: 절차 순서 3, 동작 조건 2, 증상 → 조치 2.
- 마지막에 구조별 개수만 결과 요약에 적습니다.
```

### Step 5. 검증과 합치기

```text
eval/expected/check_expected.py를 만들어 draft_a/b/c.jsonl을 검사하고 eval/expected/expected-100.jsonl로 합쳐 주세요. 형식은 docs/expected-questions-tasks.md 1절을 따릅니다.

1. 검사: 필수 필드, structure 값, 모델 코드(대상 10개), 문서 ID 4개, id 중복, 모든 anchor가 gold 쪽 PDF 텍스트(공백 정규화)에 있는지.
2. 오류가 있는 문항은 목록으로 출력하고 빼고 합칩니다. id는 EXP-001부터 다시 매기고 원래 id는 draft_id로 둡니다.
3. 구조별·모델별 개수를 출력합니다. 결과 요약에 오류 목록과 개수만 적습니다.
```

- [ ] (사람) 구조마다 1문항씩, 10문항 정도를 PDF와 대조해 봅니다. 문제가 많으면 해당 Step에 수정을 지시합니다.

### Step 6. 한 번 돌려 보기

```text
eval/expected/run_expected.py를 만들어 eval/expected/expected-100.jsonl을 아래 시스템으로 한 번씩 실행하고 채점해 주세요. 파이프라인 코드는 바꾸지 않습니다. 실행 원본은 data/.eval/expected/, 요약은 eval/expected/baseline.md에 씁니다.

1. 시스템(각 1회, 별도 프로세스에서 pipelines.<name>.answer 호출):
   - jb: DEFAULTS["rewrite"]={"mode":"expand","max_queries":3}을 프로세스 안에서만 켬
   - new_normal: 기본 설정
   (sa·dhs는 사람이 요청할 때만 추가)
2. 채점: pipelines/jb/artifacts/stage4_eval.py의 자동 채점(gpt-6-luna, 판정 캐시)을 재사용합니다. items가 있으면 항목별로 판정해 모두 맞으면 정답, 일부면 부분, 없으면 오답. 거절 문항은 abstained=true면 정답, 확정 불가는 "확정할 수 없음" 취지면 정답. near_model은 distractor 모델의 값이 들어가면 오답.
3. baseline.md: 시스템별 Answer Accuracy, Evidence@5(정답 쪽이 앞 5개 안), 구조별 정답률 표, 질문당 토큰, 시스템별 정답률이 가장 낮은 구조 3개와 대표 문항 id.
```

## 4. 사람이 할 일

- [ ] `eval/expected/pages/`를 `.gitignore`에 추가
- [ ] Step 5 뒤 표본 10문항 확인, Step 6 뒤 결과 확인 후 `eval/expected/` 커밋·push
