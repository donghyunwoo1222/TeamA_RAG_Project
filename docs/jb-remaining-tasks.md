# jb 남은 작업: WP 작업 카드

2026-11-28 작성. 5단계(WP1~6·8)와 11/27 브로셔·연쇄형·토큰 보완까지 커밋된 상태(`jb/pipeline-dev` 446d0eb)에서 남은 일을 정리했습니다. 아래 카드를 WP 화면에 하나씩 등록합니다.

## 지금 상태 (11/28 확인)

| 구분 | 상태 |
|---|---|
| 5단계 WP7 (Streamlit UI) | 산출물 없음 (`pipelines/jb/ui/app.py`, `stage5_ui.md` 없음) |
| 5단계 WP9 (완료 검토) | 산출물 없음 (`stage5_review.md` 없음) |
| 5단계 WP2 | `stage5_abstain.md`가 "일부만 완료". 후보 1(v7 규칙 10)은 이후 v10 규칙 14·v11 규칙 3에 들어감 → WP9에서 닫음 처리 |
| 단위 테스트 | `tests.test_jb` 307개 중 18개 실패(실패 17, 오류 1). 대부분 예전 기본값 기대치(프롬프트 v3/v4 문구, 근거 머리말 형식, 추론 수준, doc_hint, compound)와 `.env` 영향(`DH_LLM_LOG=full`로 "LLM 로그 기본 꺼짐" 실패). 작업 폴더에 커밋되지 않은 `tests/test_jb.py` 변경 있음 |
| README | `.env` 스위치(`ENV_SWITCHES`)와 11/27 이후 옵션(bm25_slot, chain_link, prereq_link, section_next, evidence_cap, compact_header, answer_effort multi) 설명 없음 |
| main 반영 | `jb/pipeline-dev`가 main보다 4커밋 앞섬(WP4·5·6·8). PR #53은 66cc541까지 |
| 검증 | 최신 구성(v11, compact_header, 추론 low, 상한 6, followup 끔)으로 포털 문항을 아직 돌리지 않음 |
| 제출 기록 | `docs/submissions.md`에 11/23 이후 기록 없음 |

## 검증은 포털 11/27 문항으로만

모든 질문 실행·채점은 `C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5\portal-20261127-qa.jsonl`(30문항, 정답 키 포함)로만 합니다. 다른 질문 세트(mix50, EXP, D4 등)는 돌리지 않습니다. 이 문항은 비공개 포털 문항이므로 **질문·답 원문을 커밋 대상 파일(md 포함)에 쓰지 않고**, 문항 ID(P1127-01~30)와 로컬 파일 경로로만 가리킵니다.

## WP에서 작업할 때 알아둘 점

- WP는 커밋·push·삭제·인터넷 접속을 하지 않습니다. 카드가 끝나면 사람이 diff를 확인하고 커밋합니다.
- WP 안에서는 API를 부를 수 없습니다. 질문 실행·채점은 사람이 합니다(Step 5).
- 허용 명령: 단위 테스트(Step 1만), git 읽기 명령, 로그·파일을 읽는 API 없는 확인.
- 제출 서버 동결: 오늘 제출이 FINALIZED된 뒤에만 실행합니다.
- 카드 순서: Step 1 → 2 → 3 → 4 → 5(사람) → 6 → 7(사람). Step 3(UI)은 다른 카드와 파일이 겹치지 않으므로 Step 1·2와 같이 돌려도 됩니다.

## 카드 목록

| Step | 제목 | 실행 한도 | 고치는 파일 |
|---|---|---|---|
| 1 | Step 1. 단위 테스트를 현재 기본값에 맞추고 .env 영향 막기 | 긴 작업 ($10 · 120분) | `tests/test_jb.py` |
| 2 | Step 2. README에 .env 스위치와 11/27 옵션 정리 | 짧은 작업 ($2 · 30분) | `pipelines/jb/README.md` |
| 3 | Step 3. 5단계 WP7: Streamlit 시연·디버깅 UI | 긴 작업 ($10 · 120분) | `pipelines/jb/ui/` (새 파일), README 3줄 |
| 4 | Step 4. (선택) 연쇄형 답변 순서 안내 문구 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py` |
| 5 | Step 5. (사람) 포털 11/27 문항으로 검증 | — | 실행만 |
| 6 | Step 6. 5단계 WP9: 완료 검토 | 긴 작업 ($10 · 120분) | `pipelines/jb/artifacts/stage5_review.md` (새 파일) |
| 7 | Step 7. (사람) main 반영, 서버 재시작, Preflight, 제출 기록 | — | 실행·기록 |

---

## Step 1

**제목:** Step 1. 단위 테스트를 현재 기본값에 맞추고 .env 영향 막기

**실행 한도:** 긴 작업

**지시 (그대로 붙여 넣기):**

```
tests/test_jb.py의 실패 18개(실패 17, 오류 1)를 고쳐 주세요. 기능 코드(pipelines/jb/*.py)는 바꾸지 않습니다. 테스트만 고칩니다.

0. 시작 전: 작업 폴더에 커밋되지 않은 tests/test_jb.py 변경이 있습니다. git diff tests/test_jb.py로 내용을 보고, 무엇이 들어 있는지 보고만 하세요(되돌리지 마세요). 그 위에서 작업합니다.

1. .env 영향 막기: pipelines/jb는 import할 때 프로젝트 .env의 JB_* / DH_LLM_LOG 값을 DEFAULTS에 적용합니다(apply_env_switches, ENV_APPLIED). 테스트가 개발자 .env에 따라 달라지지 않게 하세요.
   - 테스트 모듈 맨 앞(또는 공통 setUp)에서, 기본값을 기대하는 테스트는 patch.dict(jb.DEFAULTS, {...})로 필요한 값을 명시하세요.
   - DH_LLM_LOG / JB_LLM_LOG 환경 변수는 patch.dict(os.environ, ...)로 지우고 테스트하세요(LlmLogTest.test_off_by_default_writes_nothing).
   - 기능 코드를 바꿔 .env 읽기를 끄지 마세요.
2. 예전 기본값 기대치: 아래 테스트는 지금 기본값(prompt_version v11, compact_header True, answer_effort {"multi": "low", "single": "low"}, doc_hint {"brochure": true}, evidence_cap {"max": 6}, followup None, abstain_retry None, evidence_order "cited_span")과 다른 값을 기대해 실패합니다. 각 테스트가 무엇을 검증하려는지 보고, 그 검증에 필요한 설정을 patch.dict로 고정하거나(권장) 기대값을 현재 동작에 맞게 고치세요. 검증 내용 자체를 지우지는 마세요.
   NeighborTest(test_answer_effort_default, test_prompt_v4_table_cell_rule, test_prompt_versions, test_answer_with_neighbor_logs_and_feeds_llm), JbAnswerTest(test_cited_first_answer, test_llm_answer_reports_sdk_usage, test_prompt_v3_abstention_rules, test_prompt_v3_replaces_rule_three, test_retrieval_order_keeps_prompt_and_answer), CompoundAnswerPromptTest 3개, CompoundRetryTest.test_retry_fills_missing_item, CompoundTest 2개, DocHintTest.test_default_off, AbstainRetryTest.test_second_call_with_next_parents_is_kept, LlmLogTest.test_off_by_default_writes_nothing.
3. compact_header: 근거 블록 머리말이 "[n] <설명서 이름> p.<쪽> · <절 마지막 단계>\n적용 모델: <질문 모델과 겹치는 것>"으로 바뀌었습니다. 예전 "문서 … PDF n쪽 / 절: …" 문자열을 찾는 테스트는 compact_header를 False로 고정하거나 새 형식을 검사하세요. 새 형식 검사 테스트를 하나 추가하세요(질문 모델이 없을 때 적용 모델 전체 표시 포함).
4. 실행: .\.venv\Scripts\python.exe -m unittest tests.test_jb  (다른 테스트 모듈은 돌리지 않습니다)

끝나면 보고할 것: 0번의 미커밋 변경 요약, 고친 테스트와 방법(설정 고정 / 기대값 수정), 추가한 테스트, 실행 결과(통과 수 / 실패 수). 실패가 기능 버그로 보이면 고치지 말고 보고만 하세요.
```

---

## Step 2

**제목:** Step 2. README에 .env 스위치와 11/27 옵션 정리

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/README.md에 다음을 추가·갱신해 주세요. 코드는 바꾸지 않습니다. 포털 문항 원문은 쓰지 않습니다.

1. ".env 스위치" 절: pipelines/jb/__init__.py의 ENV_SWITCHES를 그대로 표로 옮깁니다(변수 이름, 바꾸는 DEFAULTS 키, 값 형식: on/off · 숫자 · 텍스트, 지금 기본값). 우선순위(환경 변수 > .env > DEFAULTS), import 때 한 번 읽으므로 서버 재시작이 필요하다는 점, 잘못된 값이면 ValueError로 시작하지 않는다는 점, 적용 값이 retrieval.jsonl의 env_switches에 남는다는 점을 적습니다.
2. DH_LLM_LOG=full: data/.logs/jb/llm-*.jsonl과 trace-*.jsonl을 쓰고, main.py --eval 결과의 usage.trace_id가 문항 ID가 된다는 점, eval/dhs_v2/llm_inputs.py에 --logs "data\.logs\jb\trace-*.jsonl"을 줘야 answers.md에 LLM 입출력이 들어간다는 점(명령 예 1줄).
3. 11/27 이후 옵션 설명(각 2~3줄, DEFAULTS 주석 요약): bm25_slot, chain_link(관련 정보 링크 + 조치 문구, 이미 한 조치 제외), prereq_link, section_next, evidence_cap, compact_header, answer_effort의 multi, followup의 light, query_synonyms의 SYMPTOM_SYNONYMS(인쇄 문제 질문만), spec_main_row의 #general, prompt v9·v10·v11 차이.
4. 기존 README에서 이 내용과 어긋나는 설명(예: 예전 기본값)이 있으면 고칩니다.

끝나면 보고할 것: 추가·수정한 절 제목 목록.
```

---

## Step 3

**제목:** Step 3. 5단계 WP7: Streamlit 시연·디버깅 UI

**실행 한도:** 긴 작업

**지시:**

```
docs/jb-stage5-improvement-tasks.md의 WP7 프롬프트대로 Streamlit UI를 만들어 주세요(pipelines/jb/ui/ 새 파일만, answer()와 DEFAULTS는 바꾸지 않음). WP7과 다른 점:

1. 디버그 패널에 11/27 이후 로그 키도 보여 주세요: record["bm25_slot"], ["chain_link"], ["prereq_link"], ["section_next"], ["evidence_cap"], ["spec_main_row"], ["env_switches"], record["assist"] 전체.
2. 구성 패널에 ENV_APPLIED(.env로 바뀐 값)를 따로 보여 주세요.
3. 질문셋 불러오기는 WP7대로 dev 10문항과 expected-100만 허용합니다. 포털 문항 파일은 불러올 수 없게 하세요.
4. 확인은 API를 부르지 않는 범위에서만 합니다(화면 구성, 로그 읽기). 실제 질문 확인은 사람이 합니다.

끝나면 보고할 것: 만든 파일, 실행 명령, 화면 구성 요약, streamlit 설치가 필요하면 그 명령.
```

---

## Step 4

**제목:** Step 4. (선택) 연쇄형 답변 순서 안내 문구

**실행 한도:** 짧은 작업

**지시:**

```
docs/jb-chain-link-tasks.md의 Step 4를 구현해 주세요(CHAIN_NOTE). 차이: chain_link 또는 prereq_link가 parent를 추가한 경우에만 붙입니다. DEFAULTS["chain_note"] = True, .env 스위치 JB_CHAIN_NOTE(ENV_SWITCHES에 추가, ENV_ON에 True). build_messages의 info에 "chain_note": bool. 테스트는 쓰지 않고 돌리지 않습니다(Step 1의 테스트 정리와 섞이지 않게).

끝나면 보고할 것: 바꾼 함수, 안내 문구 토큰 수(tiktoken o200k_base).
```

---

## Step 5 (사람이 실행): 포털 11/27 문항으로 검증

Step 1~4를 커밋하고 서버를 다시 시작한 뒤, cmd에서 실행합니다.

```cmd
cd /d "C:\dev\Brother RAG Agent"
set PY=C:\dev\Brother RAG Agent\.venv\Scripts\python.exe
set T=C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5
set S=portal-20261127
set R=%T%\%S%-final
mkdir "%R%"
"%PY%" main.py --pipeline jb --eval "%T%\%S%-qa.jsonl" > "%R%\results.jsonl"
"%PY%" eval\grade_results.py --questions "%T%\%S%-qa.jsonl" --results "%R%\results.jsonl" --out "%R%\graded.md"
"%PY%" "C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\llm_inputs.py" --questions "%T%\%S%-qa.jsonl" --results "%R%\results.jsonl" --graded "%R%\graded.jsonl" --logs "C:\dev\Brother RAG Agent\data\.logs\jb\trace-*.jsonl" --out "%R%\answers.md"
```

**설정 비교 (`.env` 한 줄씩 바꿔 서버 재시작 없이 `--eval`만 다시 실행):** 같은 명령을 폴더 이름(`R`)만 바꿔 돌립니다.

| 비교 | 바꿀 줄 | 볼 것 |
|---|---|---|
| A. 기준 | (지금 .env) | 정답 수, 질문당 토큰(목표 약 2,800), P95 |
| B. followup 켬 | `JB_FOLLOWUP=on` | P1127-07·11·17이 정답으로 돌아오는지, 토큰 증가(약 +300) |
| C. 추론 medium | `JB_ANSWER_EFFORT_MULTI=medium` | P1127-01·20 같은 긴 절차 문항, 토큰 증가(약 +170) |

**판정:** 부분 정답은 오답으로 봅니다. 함정 4문항(P1127-27~30)은 보류여야 정답입니다. 정답 수가 같으면 토큰이 적은 쪽을, 정답이 늘면 질문당 3,000 이하인 범위에서 많은 쪽을 고릅니다. 고른 구성을 `.env`에 남기고 Step 6에 결과 폴더 경로를 알려 줍니다.

---

## Step 6

**제목:** Step 6. 5단계 WP9: 완료 검토

**실행 한도:** 긴 작업

**지시:**

```
docs/jb-stage5-improvement-tasks.md의 WP9 프롬프트대로 pipelines/jb/artifacts/stage5_review.md를 써 주세요. WP9와 다른 점:

1. 재실행은 하지 않습니다. 점수·토큰·회귀 확인은 사람이 Step 5에서 돌린 포털 11/27 결과만 씁니다(결과 폴더: C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5\portal-20261127-final 와 비교 폴더들의 graded.md / results.jsonl). 문항 원문은 쓰지 말고 ID(P1127-xx)와 판정·토큰만 씁니다. WP9의 EXP 회귀 문항 항목(5번)은 "이번 검토에서는 포털 문항만 사용"으로 적습니다.
2. WP 판정표에 WP1~9와 함께 11/27 보완 작업도 넣습니다: 브로셔 청크 수정(docs/jb-brochure-fix-tasks.md), 브로셔 2차(docs/jb-brochure-fix2-tasks.md), 구조 보완(docs/jb-structural-fix-tasks.md), 연결 따라가기(docs/jb-chain-link-tasks.md), 남은 작업(이 문서 Step 1~4). 커밋 SHA로 근거를 답니다.
3. WP2: "후보 1(v7 규칙 10)은 v10 규칙 14·v11 규칙 3으로 반영, 후보 3(bge 임계값)은 리랭크를 쓰지 않아 해당 없음"으로 닫을 수 있는지 판단해 적습니다.
4. usage 확인(WP9 3번): Step 5 결과의 results.jsonl usage 합과 data/.logs/jb/llm-*.jsonl(같은 시간대, log_id로 연결)의 generate 호출 토큰 합이 같은지.
5. 비공개 문항 확인(WP9 6번)에 포털 11/27 문항도 포함합니다: git ls-files로 커밋된 파일에 P1127 질문 원문이 없는지 확인(질문 파일 data/.eval/portal-20261127/portal-20261127-q.jsonl의 문장으로 검색, 결과에는 문장을 쓰지 말고 파일명만).

끝나면 보고할 것: 판정표, 중요/보통 지적 목록, 제출 전 사람이 확인할 사항.
```

---

## Step 7 (사람이 할 일): main 반영, 서버 재시작, Preflight, 제출 기록

1. `jb/pipeline-dev` → main PR (지금 4커밋 + 이 카드들의 커밋). PR 설명에 Step 5 결과(정답 수, 토큰, P95)와 고른 `.env` 구성을 적습니다.
2. 제출 서버에서 main을 받고 서버를 다시 시작합니다. `.env`가 Step 5에서 고른 구성인지 확인합니다(`DH_LLM_LOG=full`이면 포털 요청의 프롬프트 전문이 로컬 로그에 남습니다. 디스크 여유를 확인하세요).
3. Preflight(`pipelines\jb\artifacts\preflight_check.py`)를 돌려 10/10 PASS와 P95를 확인합니다.
4. `docs/submissions.md`에 11/26·11/27 제출과 다음 제출 행을 채웁니다: Commit SHA(40자리), index_run_id(`353791eaeb86` 또는 재빌드 후 값), 검색 구성(DEFAULTS + .env 스위치), 상태, 포털 점수.
5. 커밋하지 않은 로컬 파일(mix50·brochure-30 질문 세트, 포털 보고서, 확인용 txt)은 그대로 로컬에 둡니다. 포털 문항이 들어 있는 파일은 커밋하지 않습니다.
