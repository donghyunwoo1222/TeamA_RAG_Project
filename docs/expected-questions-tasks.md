# 예상 질문 100문항 초안 작성 (WorkPlace 작업)

2026-11-25 · 브랜치 `jb/pipeline-dev` · 대상: 팀 공용 평가셋(jb·sa·dhs·new_normal 비교용)

공식 평가와 Portal에서 틀리기 쉬웠던 구조(복합, 두 모델 비교, 조건부, 전제 오류, 거절 함정, 확정 불가)에 비중을 둔 예상 질문 100문항을 만듭니다. 시스템 간 비교와 약점 찾기가 목적이며, 실제 평가 분포로 다시 계산한 추정 점수도 함께 냅니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 1. 분포와 형식

### 구조별 문항 수 (합계 100)

| 구조 (`structure`) | 수 | 내용 |
| --- | --- | --- |
| 복합 `compound` | 22 | 두 항목의 근거가 서로 다른 쪽 15, 세 항목 이상 3, 같은 쪽 안 두 항목 4 |
| 두 모델 비교 `two_models` | 18 | 모델마다 메뉴·값이 다름 12, 한 모델만 해당되는 기능 6 |
| 조건부 `conditional` | 10 | 국가별 행, 각주 조건, 모델군 괄호, 용지 크기·평량 조건, 쪽을 넘는 표 |
| 전제 오류 `false_premise` | 8 | 그 모델에 없는 장치·기능을 물음(대체 장치까지 답해야 정답) |
| 거절 함정 `hard_answerable` | 7 | 답이 있지만 일상어·증상으로 물어 찾기 어려움 |
| 확정 불가 `undeterminable` | 5 | 표로는 값을 정할 수 없어 "확정할 수 없음"이 정답 |
| 거절 `unanswerable` | 10 | 외부 OS·앱·서비스, 가격·출시일·A/S, 인증 등급, 설명서가 다른 곳을 보라고만 하는 항목 |
| 단일 `single` | 20 | 절차 순서·동작 조건·증상·설정값 위주(쉬운 사양 수치는 5개 이하) |

### 다른 기준의 목표 비율

| 기준 | 목표 |
| --- | --- |
| 표현 `phrasing` | 일상어 `everyday` 75% · 증상 `symptom` 15% · 설명서 용어 `manual` 10% |
| 근거 형태 `evidence_form` | 표 행 `table_row`·각주 `footnote`·쪽을 넘는 표 `page_split`·여러 쪽 `multi_page` 합계 50% 이상, 나머지 본문 `body` |
| 문서 `source` | 설명서 75%(잉크젯·레이저 반씩) · QSG 25%(잉크젯·레이저 반씩) |
| 모델 | 10개 모델이 각 8~14회 등장. 두 모델 비교는 잉크젯끼리·레이저끼리·섞은 경우를 모두 포함 |
| 정보 유형 `info_type` | 사양 수치, 소모품·수명, 메뉴 경로, 설정값·범위·기본값, 화면·표시등 상태, 절차 순서, 동작 조건·결과·제약, 문제 해결, 기능 유무·지원 모델, 설치(QSG) 중 한 유형이 25%를 넘지 않음 |

모델: 잉크젯 DCP-T530DW, DCP-T730DW, DCP-T830DW, DCP-T835DW, MFC-T930DW / 레이저 HL-L2464DW, DCP-L2605DW, DCP-L2640DW, MFC-L2805DW, MFC-L2885DW. 문서 ID: `MAN-INKJET-CVT830`, `MAN-LASER-CVL2508`, `QSG-INKJET-CVT830`, `QSG-LASER-CVL2480`.

### 한 문항의 형식 (JSONL 한 줄)

```json
{"id": "EXP-001", "question": "…", "structure": "two_models", "info_type": "메뉴 경로",
 "phrasing": "everyday", "evidence_form": "body", "source": "MAN-INKJET-CVT830",
 "models": ["DCP-T730DW", "MFC-T930DW"], "answerable": true,
 "gold": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 258}],
 "items": [{"ask": "DCP-T730DW Wi-Fi 켜기/끄기", "gold": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 258}],
            "hint": "Wi-Fi → [WLAN 활성화] → On/Off", "anchor": "WLAN Enable"},
           {"ask": "MFC-T930DW Wi-Fi 켜기/끄기", "gold": [{"document_id": "MAN-INKJET-CVT830", "pdf_page": 258}],
            "hint": "설정 → 네트워크 → WLAN(Wi-Fi) → WLAN 활성화", "anchor": "WLAN 활성화"}],
 "answer_hint": "…", "author_step": 2}
```

- `items`: 채점 단위. 단일 질문도 항목 1개로 씁니다. `anchor`는 그 쪽 PDF 텍스트에 실제로 있는 짧은 문자열(검증용)입니다.
- 거절 문항은 `answerable: false`, `gold: []`, `items: []`, `answer_hint`에 왜 거절이 맞는지(설명서 범위 밖 근거)를 씁니다.
- 확정 불가 문항은 `answerable: true`로 두고 `answer_hint`에 "확정할 수 없음"과 이유를, `gold`에 그 판단의 근거 쪽을 씁니다.

## 2. 공통 조건 (모든 Step)

- 결과는 `eval/expected/` 아래에 씁니다. 파이프라인 코드(`pipelines/*`)와 `main.py`는 바꾸지 않습니다. 검증·실행 스크립트는 `eval/expected/` 안에 둡니다.
- 실행은 `.venv/Scripts/python.exe`로 합니다. 패키지 설치와 git commit/push는 WorkPlace에서 할 수 없으므로, 필요하면 "사람이 할 일"로 적습니다.
- **질문 작성은 작업자가 직접** 합니다. 외부 LLM이나 다른 생성 모델로 문항을 만들지 않습니다. 근거 확인은 PDF 텍스트(`pymupdf`)와 `python -m pipelines.jb.chunk_view`로 합니다.
- **베끼기 금지**: 질문은 사용자 말투로 쓰고 설명서 문장을 그대로 옮기지 않습니다(Step 5에서 질문과 근거 쪽 텍스트의 8글자 이상 연속 일치를 검사). 기능 이름도 일상어로 바꿔 씁니다(예: 지연 팩스 → "나중에 자동으로 보내기").
- **공개·비공개 질문과 겹치지 않기**: `eval/dev-questions.jsonl`, `eval/practice-questions.jsonl`, `eval/brother10-public-v2-answer-key-review.jsonl`, `eval/2026-11-23-day1-baseline.jsonl`, `eval/dhs-portal-answer-check-2026-11-24.md`의 질문과 같은 사실(같은 모델 + 같은 쪽 + 같은 값)을 묻지 않습니다. 같은 쪽이라도 다른 모델이나 다른 항목이면 괜찮습니다.
- **원문 재배포 금지**: `answer_hint`·`hint`는 답의 요지만 짧게(80자 이내) 쓰고, 설명서 문단을 붙여 넣지 않습니다.
- API 키를 출력·로그·파일에 쓰지 않습니다. Step 7의 실행·채점만 API를 씁니다(`gpt-6-luna`, `text-embedding-3-small`).

## 3. 사람이 먼저 할 일

- [ ] `data/`에 PDF 4개(설명서 2, QSG 2)가 공식 이름으로 있는지 확인
- [ ] Step 6(표본 검토)을 맡을 사람을 정함

## 4. Step 목록

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 1 | 근거 쪽 후보 모으기와 배정 | 긴 작업 | 없음 | `eval/expected/pool.jsonl`, `pool.md` |
| 2 | 질문 작성 A: 복합 22 + 두 모델 18 | 긴 작업 | 1 | `eval/expected/draft_a.jsonl` |
| 3 | 질문 작성 B: 조건부 10 + 전제 오류 8 + 확정 불가 5 + 거절 함정 7 | 긴 작업 | 1 | `eval/expected/draft_b.jsonl` |
| 4 | 질문 작성 C: 단일 20 + 거절 10 | 긴 작업 | 1 | `eval/expected/draft_c.jsonl` |
| 5 | 자동 검증과 합치기 | 긴 작업 | 2, 3, 4 | `check_expected.py`, `expected-100.jsonl`, `expected-100.md` |
| 6 | 사람 표본 검토 | 사람 | 5 | `review_sample.md` 체크 |
| 7 | 네 시스템 기준선 실행과 채점 | 긴 작업 | 5 (6 권장) | `run_expected.py`, `baseline.md` |
| 8 | 완료 검토 | 짧은 작업 | 7 | `expected_review.md` |

Step 2·3·4는 Step 1에서 배정받은 쪽만 쓰므로 동시에 진행할 수 있습니다(서로 다른 파일에 씀).

### 예상 질문 - Step 1. 근거 쪽 후보 모으기와 배정

실행 한도: 긴 작업

```text
예상 질문 100문항을 만들 근거 쪽 후보를 모으고 Step 2·3·4에 배정해 주세요. 결과는 eval/expected/ 아래에만 씁니다. 공통 조건과 분포·형식은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

[할 일]
1. eval/expected/pool_scan.py: data/의 PDF 4개를 pymupdf로 읽어 쪽마다 아래 신호를 뽑습니다.
   - 표 여부, 각주 번호, 괄호 모델 목록("(DCP-T730DW/…)"), 국가 조건("한국의 경우", "인도 제외" 등), 쪽 끝에서 다음 쪽으로 이어지는 표, 한 쪽 안의 모델별 분기(">> 모델" 줄), QSG 단계 번호와 적용 모델
   - 이미 공개·비공개 질문이 쓴 쪽(공통 조건의 파일들에서 gold·근거 쪽 수집)
2. 후보 목록 eval/expected/pool.jsonl: {"pool_id", "structure"(배정할 구조), "document_id", "pages", "models", "signals", "note"(무엇을 물을 수 있는지 한 줄), "step"(2·3·4)}.
   - 구조별로 필요한 수의 1.5배 이상 후보를 모읍니다(예: 복합 22 → 33개 이상).
   - 복합은 두 항목의 쪽이 서로 다른 후보(예: 같은 기능의 절차 쪽 + 사양 표 쪽, 기능 쪽 + 재설정·초기화 쪽)를 짝으로 만듭니다.
   - 두 모델 비교는 같은 절에 모델별 분기가 있거나 사양 표 행이 모델별로 다른 쪽을 고릅니다.
   - 거절 후보는 "설명서에 없음"을 확인할 검색어 목록으로 둡니다(예: Linux, macOS 앱 이름, 스마트 스피커, 보증 기간, 가격, 출시일, 소비효율 등급, A/S 센터). 설명서 전체 텍스트에서 검색해 0건인 것만 남깁니다.
3. 쪽 배정: 같은 쪽이 두 Step에 가지 않게 나누고, 모델·문서 분포가 1절 목표에 맞게 Step별로 고르게 나눕니다.

[완료 기준] eval/expected/pool.md에 구조별 후보 수, Step별 배정 수, 모델·문서·근거 형태 분포 예상, 공개 질문과 겹쳐서 뺀 쪽 목록을 적어 주세요.
```

### 예상 질문 - Step 2. 질문 작성 A: 복합 22 + 두 모델 비교 18

실행 한도: 긴 작업

```text
eval/expected/pool.jsonl에서 step=2로 배정된 후보로 복합 22문항과 두 모델 비교 18문항을 써 주세요. 결과는 eval/expected/draft_a.jsonl(id는 EXP-A01부터)에만 씁니다. 공통 조건과 형식은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

[작성 규칙]
1. 먼저 근거 쪽 PDF 텍스트를 읽고(chunk_view 또는 pymupdf), 각 항목의 정답과 anchor(그 쪽에 실제로 있는 짧은 문자열)를 정한 뒤 질문을 씁니다.
2. 복합 22: 서로 다른 쪽 15, 세 항목 이상 3, 같은 쪽 안 두 항목 4. 항목 사이를 "그리고", "~이고", "~했는데 그 전에 ~하면" 같은 자연스러운 연결로 묶습니다. 뒤 항목이 앞 항목보다 덜 눈에 띄는 정보(재설정 영향, 최대·최소값, 예외 조건)가 되도록 합니다.
3. 두 모델 비교 18: 모델마다 메뉴·값이 다른 경우 12(items를 모델별로), 한 모델만 해당되는 기능 6(나머지 모델은 "해당 없음/목록에 없음"이 정답, 단 설명서가 미지원을 직접 말하지 않으면 "목록에 없음"으로 씀).
4. 표현은 일상어 위주(75%), 증상 기술 일부. 설명서 문장 베끼기 금지.
5. 각 문항에 structure, info_type, phrasing, evidence_form, source, models, answerable, gold, items(ask, gold, hint, anchor), answer_hint, author_step=2를 채웁니다.

[완료 기준] draft_a.jsonl 40줄과, 결과 요약에 구조·정보 유형·표현·근거 형태·모델별 개수 표를 적어 주세요. 쓰지 못한 후보와 이유도 적습니다.
```

### 예상 질문 - Step 3. 질문 작성 B: 조건부 10 + 전제 오류 8 + 확정 불가 5 + 거절 함정 7

실행 한도: 긴 작업

```text
eval/expected/pool.jsonl에서 step=3으로 배정된 후보로 조건부 10, 전제 오류 8, 확정 불가 5, 거절 함정 7문항을 써 주세요. 결과는 eval/expected/draft_b.jsonl(id는 EXP-B01부터)에만 씁니다. 공통 조건과 형식은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

[작성 규칙]
1. 조건부 10: 국가별 행, 각주 조건, 괄호 모델 목록, 용지 크기·평량 조건, 쪽을 넘는 표에서 하나씩 이상. 조건을 질문에 넣어야만 답이 하나로 정해지게 씁니다(예: "한국에서 산", "A4보다 큰 종이").
2. 전제 오류 8: 질문 모델에 없는 장치·기능을 있다고 가정해 묻습니다. answer_hint에 "그 모델에는 X가 없음 + 근거상 대체 장치·방법"을 씁니다. 설명서가 그 모델에 없다고 직접 말하거나, 모델별 분기·표에서 그 모델이 빠진 것이 분명한 경우만 씁니다.
3. 확정 불가 5: 표의 행 조건이 서로 맞지 않아 값을 하나로 정할 수 없는 경우(예: 국가 제외 행 + 다른 모델만 있는 국가 행). answer_hint에 "확정할 수 없음"과 이유, gold에 판단 근거 쪽을 씁니다.
4. 거절 함정 7: 답이 설명서에 있지만 일상어·증상으로 물어 찾기 어려운 경우(예: "종이 가장자리가 얼마만큼 빠진 채로 읽히나요" → 스캔 불가능 영역). 근거 쪽에 답이 분명히 있어야 합니다.
5. 각 문항에 structure, info_type, phrasing, evidence_form, source, models, answerable, gold, items, answer_hint, author_step=3을 채웁니다.

[완료 기준] draft_b.jsonl 30줄과, 결과 요약에 구조별 개수, 근거 형태 분포, 각 확정 불가·전제 오류 문항의 판단 근거(쪽과 한 줄 이유)를 적어 주세요.
```

### 예상 질문 - Step 4. 질문 작성 C: 단일 20 + 거절 10

실행 한도: 긴 작업

```text
eval/expected/pool.jsonl에서 step=4로 배정된 후보로 단일 20문항과 거절 10문항을 써 주세요. 결과는 eval/expected/draft_c.jsonl(id는 EXP-C01부터)에만 씁니다. 공통 조건과 형식은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

[작성 규칙]
1. 단일 20: 절차 순서 5, 동작 조건·결과·제약 4, 문제 해결(증상 → 원인·조치) 4, 설정값·범위·기본값 3, 화면·표시등 상태 2, 사양 수치 2. QSG 단계 질문을 5개 이상 넣습니다(단계 적용 모델, 화면 종류별 분기, 다음 단계).
2. 거절 10: 외부 OS·앱·서비스 3, 가격·출시일·판매량·A/S·보증 3, 인증·등급 2, 설명서가 다른 곳(웹사이트 등)을 보라고만 하는 항목 2. 앞의 8개는 Step 1의 "설명서 전체 검색 0건" 확인을 다시 하고, 뒤의 2개는 그 안내 쪽을 answer_hint에 적습니다. 질문에는 실제 모델 코드를 넣어 모델 필터만으로 거절되지 않게 합니다.
3. 각 문항에 structure, info_type, phrasing, evidence_form, source, models, answerable, gold, items, answer_hint, author_step=4를 채웁니다.

[완료 기준] draft_c.jsonl 30줄과, 결과 요약에 정보 유형·QSG 문항 수·거절 유형별 개수, 거절 문항의 검색어와 0건 확인 결과를 적어 주세요.
```

### 예상 질문 - Step 5. 자동 검증과 합치기

실행 한도: 긴 작업

```text
draft_a/b/c.jsonl을 검증하고 하나로 합쳐 주세요. 결과는 eval/expected/ 아래에만 씁니다. 공통 조건과 분포·형식은 docs/expected-questions-tasks.md 1·2절을 따릅니다.

[만들 것] eval/expected/check_expected.py → expected-100.jsonl, expected-100.md
1. 형식: 필수 필드, 허용 값(structure 등 1절 목록), id 중복, 모델 코드가 10개 목록 안, 문서 ID 4개 안, answerable과 gold·items의 일관성.
2. 근거 확인: 모든 items의 anchor가 gold 쪽 PDF 텍스트(공백 정규화)에 실제로 있는지. 없으면 오류 목록.
3. 베끼기: 질문과 그 gold 쪽 텍스트 사이 8글자 이상 연속 일치(모델 코드·메뉴 이름 대괄호 안은 제외) 검사.
4. 겹침: 공통 조건의 공개·비공개 질문 파일과 같은 (모델, 문서, 쪽) 조합 + 비슷한 질문(문자 3-gram Jaccard 0.5 이상) 검사.
5. 거절: answerable=false 문항의 핵심 검색어가 설명서·QSG 전체 텍스트에 0건인지(Step 4가 적은 검색어 사용).
6. 분포: 1절 목표와 실제 분포 비교표(구조, 표현, 근거 형태, 문서, 모델 등장 횟수, 정보 유형).
7. 오류가 있는 문항은 고치지 말고 목록으로 남기고, 오류 없는 문항만 expected-100.jsonl로 합칩니다(id는 EXP-001부터 다시 매기고 원래 id는 draft_id로 보존). 100개가 안 되면 부족한 구조와 수를 적습니다.
8. 사람 검토용 표본 eval/expected/review_sample.md: 구조마다 2문항 이상, 총 20문항을 골라 질문·정답 요지·근거 쪽·체크 칸(정답 맞음 / 질문이 모호함 / 겹침)을 표로 만듭니다.

[완료 기준] expected-100.md에 검증 결과(오류 수와 목록), 분포 비교표, 합친 문항 수를 적어 주세요.
```

### 예상 질문 - Step 6. 사람 표본 검토

실행 한도: 사람

- [ ] `eval/expected/review_sample.md` 20문항을 PDF와 대조해 체크 칸을 채웁니다.
- [ ] 문제가 3건 이상이면 해당 Step(2·3·4)에 수정 지시를 내리고 Step 5를 다시 실행합니다.

### 예상 질문 - Step 7. 네 시스템 기준선 실행과 채점

실행 한도: 긴 작업

```text
eval/expected/expected-100.jsonl로 jb, sa, dhs, new_normal의 기준선을 재 주세요. 파이프라인 코드와 main.py는 바꾸지 않습니다. 결과는 eval/expected/ 아래, 실행 원본은 data/.eval/expected/ 아래에 씁니다. 공통 조건은 docs/expected-questions-tasks.md 2절을 따릅니다.

[만들 것] eval/expected/run_expected.py
1. 실행: 시스템마다 별도 프로세스에서 pipelines.<name>.answer(question)을 문항 순서대로 부릅니다. 환경 설정은 각 README대로입니다.
   - jb: 기본 설정 1회 + DEFAULTS["rewrite"]={"mode":"expand","max_queries":3} 1회(프로세스 안에서만 덮어씀)
   - sa: pipelines/sa/.env (dataset v2)
   - dhs: OPENAI_API_KEY는 루트 .env에서 프로세스 환경으로, DH_MODE=official, DH_QSG_MODE=hybrid, DH_MANUAL_TABLES=rows, DH_SEARCH_SUPPLEMENT=off
   - new_normal: 기본 설정
   - 시스템·구성마다 2회 실행. 응답 전체, 시간, usage를 저장합니다.
2. 채점: pipelines/jb/artifacts/stage4_eval.py의 자동 채점(gpt-6-luna, 판정 캐시)을 재사용하되, items가 있으면 항목별로 판정(correct/partial/wrong)받아 문항 판정을 정합니다(모든 항목 정답 = 정답, 일부 = 부분, 없음 = 오답). 답할 수 없는 문항은 abstained=true면 정답. 확정 불가 문항은 "확정할 수 없음" 취지면 정답, 값을 단정하면 오답.
3. 지표(시스템·구성별, 2회 평균): 전체·구조별 Answer Accuracy, Evidence@5(정답 쪽이 앞 5개 안), 항목 답변률, 잘못된 거절 수, 잘못된 응답(거절해야 하는데 답함) 수, P95, 질문당 토큰.
4. 실제 분포로 다시 계산한 추정 점수: 구조별 정답률에 실제 평가 추정 비율(단일 60, 두 모델 10, 복합 15, 거절 13, 나머지 2 — 비율은 상수로 두고 md에 근거를 적음)을 곱해 100×(0.7×Answer+0.3×Evidence)를 계산합니다.
5. 자동 채점 신뢰도: Step 6에서 사람이 확인한 20문항에 대해 사람 판정과 자동 판정 일치율을 적습니다.

[완료 기준] eval/expected/baseline.md에 시스템×구성 비교표(이 질문셋 점수, 실제 분포 추정 점수), 구조별 정답률 표, 시스템별 약한 구조 상위 3개와 대표 문항(id), 자동·사람 판정 일치율을 적어 주세요.
```

### 예상 질문 - Step 8. 완료 검토

실행 한도: 짧은 작업

```text
예상 질문 작업(docs/expected-questions-tasks.md Step 1~7)이 완료 기준대로 끝났는지 검토하고 eval/expected/expected_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다.

[확인]
- expected-100.jsonl: check_expected.py 재실행 결과 오류 0, 분포가 1절 목표와 ±2문항 안
- 표본 10문항(review_sample.md에 없던 것)을 직접 PDF와 대조해 정답·근거 쪽이 맞는지
- 베끼기·겹침 검사 결과, 공개·비공개 질문과 같은 사실을 묻는 문항이 없는지
- baseline.md 수치가 data/.eval/expected/ 원본과 일치하는지, 2회 실행 편차
- API 키, 비공개 질문 문장이 산출물 md에 없는지
- 변경 파일이 eval/expected/ 안에만 있는지(git status)

[보고서 형식] 요약(Step별 판정: 완료 / 부분 완료 / 미완료 / 사람 작업 대기), Step별 상세, 발견한 문제(중요/보통/사소), 사람이 할 일
```

## 5. 일정

| 시점 | Step | 비고 |
| --- | --- | --- |
| 1일차 오전 | Step 1 | 후보 수집과 배정 |
| 1일차 오후 | Step 2, 3, 4 (동시) | 서로 다른 파일에 씀 |
| 2일차 오전 | Step 5, Step 6 | 사람 검토 20문항 |
| 2일차 오후 | Step 7, Step 8 | 실행 비용: 4개 시스템 × 최대 2구성 × 100문항 × 2회 + 채점 |

## 6. 사람이 할 일 (Step 8 이후)

- [ ] 결과 확인 후 `eval/expected/` 커밋·push (질문·정답 요지만 들어 있고 설명서 원문은 넣지 않았는지 확인)
- [ ] baseline.md의 시스템별 약한 구조를 각 담당자에게 공유
