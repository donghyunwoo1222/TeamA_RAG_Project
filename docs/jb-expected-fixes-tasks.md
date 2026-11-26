# jb 보완: 예상 질문 결과 반영 (WorkPlace 작업, 간소화판)

2026-11-25 · 브랜치 `jb/pipeline-dev` · 근거: [jb 예상 질문 결과](../eval/expected/jb-expected-results-20261125.md), [dhs 오답 목록](../eval/expected/dhs-wrong-answers-20261125.md)

예상 질문 49문항에서 jb는 추정 91.3점이었습니다. 남은 약점(거절 표시, 근거 쪽 경계, 리라이트 방향, 표 칸 읽기)을 고치고, 질문셋을 바로잡아 전체로 다시 잽니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 공통 조건

- 코드 수정은 `pipelines/jb/`와 `tests/test_jb.py`, 질문셋 수정은 `eval/expected/` 안에서만 합니다. `main.py`와 다른 파이프라인은 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`. 커밋·push는 사람이 합니다.
- 새 동작은 `DEFAULTS` 옵션으로 넣고 기본값은 바꾸지 않습니다(Step 6에서 결정).
- `data/.indexes/jb/`를 다시 만들지 않습니다.
- 결과 요약은 짧게: 점수 표와 틀린 문항 id 목록만 씁니다(문항별 장문 분석은 쓰지 않음).

## Step 목록

| Step | 제목 | 선행 | API 사용 |
| --- | --- | --- | --- |
| 1 | 질문셋 바로잡기 | 없음 | 없음 |
| 2 | jb 기준선 측정 | 1 | 있음 (1회) |
| 3 | 거절 표시 보완 | 없음 | 없음 |
| 4 | 근거 쪽 선택 보완 | 없음 | 없음 |
| 5 | 리라이트·표 읽기 프롬프트 보완 | 없음 | 없음 |
| 6 | 비교 측정과 기본값 결정 | 2, 3, 4, 5 | 있음 (1~2회) |

Step 1·3·4·5는 서로 다른 곳을 고치므로 동시에 할 수 있습니다. 단 3·4·5는 모두 `pipelines/jb/`를 고치므로 같은 작업 공간에서는 차례로 합니다.

### Step 1. 질문셋 바로잡기

```text
eval/expected/의 예상 질문셋을 바로잡고 expected-100.jsonl을 다시 만들어 주세요. 수정은 eval/expected/ 안에서만 합니다.

1. check_expected.py의 evidence_form 허용 값에 multi_page를 추가합니다(docs/expected-questions-tasks.md 1절의 값 목록에도 추가).
2. check-errors.md의 anchor 오류 5건은 gold 쪽 PDF 텍스트에 실제로 있는 문자열로 anchor를 고칩니다(없으면 gold 쪽을 바로잡음).
3. 정답 키 수정(draft 파일에서 고침):
   - EXP-016(원래 draft id 확인): gold에 MAN-LASER-CVL2508 p.21 추가
   - EXP-031: gold에 MAN-INKJET-CVT830 p.373 추가
   - EXP-045: 잉크젯 p.462~463의 "컴퓨터 요구 사항 사양" 지원 OS 표를 답으로 인정해 answerable=true, gold 추가, answer_hint를 표의 OS 요지로 바꿈
   - EXP-046: 질문을 "탱크에 끼워져 있는 캡"으로 고쳐 QSG 잉크젯 p.3 단계만 가리키게 함
   (EXP-0xx는 현재 expected-100.jsonl id. draft_id로 원래 문항을 찾습니다.)
4. check_expected.py를 다시 실행해 expected-100.jsonl을 만듭니다.

결과 요약: 합쳐진 문항 수, 구조별 개수, 남은 오류 목록.
```

### Step 2. jb 기준선 측정

```text
Step 1의 eval/expected/expected-100.jsonl로 jb 현재 기본값을 1회 측정해 주세요. 코드는 바꾸지 않습니다.

- 실행·채점: pipelines/jb/artifacts/stage4_eval.py --sets eval/expected/expected-100.jsonl --config exp_base --repeat 1
  (items가 있으면 각 항목의 hint를 answer_hint 뒤에 "| 항목: ask → hint / …"로 붙여 채점하도록, 필요하면 stage4_eval.py의 질문 읽기 부분만 최소로 고칩니다.)
- 결과를 eval/expected/jb-baseline-v2.md에 짧게 적습니다: Answer Accuracy, Evidence@5, 추정 점수, P95, 질문당 토큰, 구조별 정답률 표, 틀리거나 부분 정답인 문항 id 목록(한 줄 사유).
```

### Step 3. 거절 표시 보완

```text
jb의 문장 거절 판정을 보완해 주세요. 수정은 pipelines/jb/__init__.py와 tests/test_jb.py만 합니다.

배경: "설명서에는 X가 명시되어 있지 않습니다. 다만 Y(다른 기능) 절차는 안내되어 있습니다…"처럼 대안을 붙인 답은 지금 is_refusal에 걸리지 않아 abstained=false가 됩니다(예상 질문 EXP-039).

1. DEFAULTS["abstain"]에 "alternative_rule"(기본 False)을 추가합니다. 켜면: 첫 문장이 REFUSAL_PHRASE에 맞고, 나머지 문장이 "다만/대신/대안으로/참고로"로 시작해 질문 대상과 다른 기능·방법을 소개하는 경우 거절로 봅니다.
2. 오탐 방지 테스트: 항목 일부만 확인되지 않는 답("A는 확인되지 않습니다. B는 30페이지입니다."), 기능이 없다는 답("다용도 용지함이 없습니다. 수동 급지 슬롯에 1매 넣을 수 있습니다.")은 거절이 아니어야 합니다. 거절로 볼 예문 3개 이상, 아닌 예문 3개 이상.
3. tests/ 전체 통과.

결과 요약: 바꾼 규칙과 테스트 예문.
```

### Step 4. 근거 쪽 선택 보완

```text
LLM이 인용한 부모 청크가 여러 쪽에 걸칠 때, 답의 값이 실제로 있는 쪽을 근거로 내도록 옵션을 추가해 주세요. 수정은 pipelines/jb/__init__.py와 tests/test_jb.py만 합니다.

배경: 쪽을 넘는 표·절에서 답은 맞지만 근거가 부모의 시작 쪽으로 나갑니다(예상 질문 EXP-012: 값은 레이저 p.623, 근거 p.622 / EXP-022: 값은 잉크젯 p.33, 근거 p.32).

1. DEFAULTS["evidence_page"] = "start"(지금 동작) | "answer_match"(새 동작, 기본 off)를 추가합니다.
2. answer_match: 인용된 부모의 pdf_page_start~end가 2쪽 이상이면, 그 부모에 속한 작은 청크들 중 답 문장의 수치(단위 포함)·핵심어가 가장 많이 겹치는 청크의 쪽을 근거로 씁니다. 겹침이 없으면 지금처럼 시작 쪽. 쪽 중복 제거·5개 제한은 그대로입니다.
3. 테스트: 두 쪽짜리 부모에서 값이 둘째 쪽에 있을 때 둘째 쪽이 나오는지, 겹침이 없으면 시작 쪽인지, 한 쪽짜리 부모는 그대로인지, 거절 시 근거 없음.
4. tests/ 전체 통과.

결과 요약: 바꾼 규칙과 테스트.
```

### Step 5. 리라이트·표 읽기 프롬프트 보완

```text
jb의 리라이트 프롬프트와 답변 프롬프트를 보완해 주세요. 수정은 pipelines/jb/rewrite.py, pipelines/jb/generate.py, tests/test_jb.py만 합니다.

1. rewrite.py PROMPT 규칙 1 뒤에 한 줄 추가: "질문에 없는 대상·기관·담당자(고객 지원, 서비스 센터, 대리점 등)를 질의에 넣지 마세요." (예상 질문 EXP-048: 리라이트가 "Brother 고객 지원"을 덧붙여 검색이 빗나감.) DECOMPOSE_PROMPT에도 같은 규칙을 넣습니다.
2. generate.py: 프롬프트 버전 "v4"를 추가합니다(v3 + 규칙 1개). 규칙: "표의 값은 행 머리(예: '스캐너 유리에서', 'ADF에서', 모델 목록)와 열 머리를 모두 확인한 칸의 값만 쓰세요. 바로 위아래 행의 값과 혼동하지 마세요." (예상 질문 EXP-008: ADF 값 대신 바로 위 스캐너 유리 값을 답함.) 기본값은 v3 그대로.
3. 테스트: 리라이트 프롬프트에 새 규칙이 들어갔는지, v4 프롬프트 구성(v3 규칙 + 새 규칙), 기본값이 v3인지.
4. tests/ 전체 통과.
```

### Step 6. 비교 측정과 기본값 결정

```text
Step 3·4·5의 옵션을 켠 구성을 Step 2 기준선과 비교하고 jb 기본값을 정해 주세요.

1. 측정(각 1회, stage4_eval.py, 질문셋 eval/expected/expected-100.jsonl):
   - exp_new: --override '{"abstain": {"signal": "rrf_top1", "threshold": 0.0261, "text_rule": true, "alternative_rule": true}, "evidence_page": "answer_match", "prompt_version": "v4"}'
   - (선택, 시간이 남으면) exp_new_expand: 위 + "rewrite": {"mode": "expand", "max_queries": 3}
2. 채택 규칙: 추정 점수가 기준선보다 높고, 답할 수 있는 문항의 거절이 늘지 않은 옵션만 켭니다. 차이가 1점 미만이면 그 옵션은 켜지 않습니다. expand가 multi와 점수가 비슷하면(1점 이내) P95가 짧은 쪽을 고릅니다.
3. 채택한 옵션만 DEFAULTS 기본값으로 바꾸고 check_defaults()와 tests/ 전체 통과를 확인합니다.
4. eval/expected/jb-compare-v2.md에 짧게 적습니다: 구성별 Answer·Evidence@5·추정 점수·P95·토큰 표, 바뀐 문항 id(나아짐/나빠짐), 채택한 옵션.
```

## 사람이 할 일

- [ ] Step 1·6 뒤 결과 확인, 커밋·push
- [ ] jb로 제출한다면 main에 합치고 서버 재시작 후 Preflight
