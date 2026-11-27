# jb 브로슈어 2차 보완: WP 작업 카드

2026-11-27 작성. 새 색인(index_run_id 353791eaeb86, 배지·T935DW·LEGAL 청크 반영)으로 돌린 brochure-final·mix50-1/2/3·mix50-a 결과에서 남은 오답 중, 원인이 로그로 확인된 세 가지를 고칩니다. 앞 카드 문서는 `docs/jb-brochure-fix-tasks.md`입니다.

## 고칠 문제 (로그 근거)

| Step | 문제 | 근거 | 해당 문항 |
|---|---|---|---|
| 1 | 모델명 없는 브로슈어 질문이 검색에서 막힘 | JB-BRO-02 `abstain_reason: low_score`(rrf_top1 0.0226, LLM 호출 전 보류). JB-BRO-04는 BM25 1위였던 4쪽 T930DW 카드가 최종 17위. JB-BRO-07은 6쪽 "양면 인쇄" 행이 5위라 LLM에 안 들어감 ("뒤집어 인쇄"와 "양면"이 연결 안 됨) | JB-BRO-02·04·07, BRO-36 |
| 2 | 범위 밖 모델 안내 문구 | JB-BRO-25가 T935DW 값은 안 쓰지만 "확인되지 않습니다"라고 써서 판정이 정답/부분으로 흔들림 | JB-BRO-25 |
| 3 | 목록에 없는 기능을 "근거 없음"으로 보류 | BRO-38은 6쪽 "기능: 인쇄, 스캔, 복사"가 LLM 입력 3번째였는데 [NO_ANSWER]. BRO-37은 Scan To 청크 1위인데 보류 | BRO-38, BRO-37 |

이번 카드에서 다루지 않는 것: 설명서 검색 누락(R2-P15·E06·P07·P16·E07), R2-E05(지역 행), 답 누락·추가(JB-BRO-09, BRO-42·46·16), 근거 쪽 보고 방식, v8 켜기.

## WP에서 작업할 때 알아둘 점

- WP는 커밋·push·삭제·인터넷 접속을 하지 않습니다. 카드가 끝나면 사람이 diff를 확인하고 커밋합니다.
- WP 안에서는 API를 부를 수 없습니다. 질문 실행·채점은 사람이 합니다(Step 4).
- 허용 명령: 단위 테스트(`.\.venv\Scripts\python.exe -m unittest discover -s tests`), git diff/status/log 같은 읽기 명령.
- 세 카드 모두 `pipelines/jb/__init__.py`를 고치므로 Step 1 → 2 → 3 순서로 하나씩 진행하고, 앞 카드를 커밋한 뒤 다음 카드를 등록합니다.
- 제출 서버 동결: 현재 제출이 **FINALIZED된 뒤에만** 실행합니다. 세 카드 모두 답변 단계 변경이라 **색인을 다시 만들 필요는 없습니다.** 커밋 후 서버만 다시 시작하면 반영됩니다.
- 각 카드는 기본값으로 켜되 DEFAULTS 한 줄로 끌 수 있게 만듭니다(검증 후 되돌리기 쉽게).

## 카드 목록

| Step | 제목 | 실행 한도 | 고치는 파일 |
|---|---|---|---|
| 1 | Step 1. 질문에 적힌 브로슈어 쪽을 근거에 넣기 | 긴 작업 ($10 · 120분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 2 | Step 2. 범위 밖 모델 고정 안내 문장 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 3 | Step 3. 브로슈어 기능 목록에 없는 기능 안내 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 4 | Step 4. (사람) 검증 실행 | — | 실행만 |

---

## Step 1

**제목:** Step 1. 질문에 적힌 브로슈어 쪽을 근거에 넣기

**실행 한도:** 긴 작업

**지시 (그대로 붙여 넣기):**

```
pipelines/jb/__init__.py에 "쪽 지정" 경로를 추가해 주세요. 질문이 브로슈어의 특정 쪽을 가리키면(예: "잉크젯 브로슈어 4쪽", "6쪽 표") 그 쪽의 parent를 LLM 근거에 넣고, 그런 질문은 low_score로 보류하지 않습니다. 쪽 지정이 없는 질문의 검색·근거·답변은 지금과 완전히 같아야 합니다.

1. DEFAULTS에 "page_route": {"max_added": 2} 를 추가하세요(None이면 꺼짐). 주석에 2026-11-27, JB-BRO-02(low_score)·04(BM25 1위→최종 17위)·07(6쪽 양면 행 5위)를 적습니다.
2. page_refs(question, targets) -> [(document_id, pdf_page), ...] 함수:
   - BROCHURE_ROUTE가 질문에 있을 때만 동작합니다.
   - 쪽 표기: "(\d+)\s*(?:쪽|페이지|p\.?)" 와 "p\.?\s*(\d+)". 1~8 범위만 인정.
   - 문서: "잉크젯" → BRO-INKJET-T830, "레이저" → BRO-LASER-L2805. 둘 다 없으면 targets 모델이 속한 브로슈어(브로슈어 청크의 applicable_models로 판단). 그래도 정할 수 없으면 두 문서 모두.
   - 한 질문에 쪽이 여럿이면 모두 돌려줍니다(예: "4쪽 … 6쪽 표" → [(INKJET,4),(INKJET,6)]).
3. page_slots(question, refs, index, targets, query_vector, candidates, k):
   - 각 (문서, 쪽)의 parent 후보 = 그 문서·쪽의 브로슈어 청크(그리고 targets가 있으면 그 모델 청크)의 parent.
   - 한 쪽에 parent가 하나면(홍보 쪽, 예: BRO-INKJET-T830#p4) 그것을, 여럿이면(사양표 쪽의 분류별 parent) 그 쪽 청크만 대상으로 BM25 + 벡터 검색해(route_search와 같은 방식, ROUTE_WORDS["brochure"]와 쪽 표기를 지운 질문으로) 1위 청크의 parent를 고릅니다.
   - 이미 앞 k개 안에 있으면 covered로 기록하고 추가하지 않습니다. 없으면 route_slots처럼 앞 k개 바로 뒤에 붙입니다. 앞 k개의 순서는 바꾸지 마세요.
   - 추가 개수는 max_added, 그리고 기존 MAX_EXTRA_SLOTS(라우터·ask_slots와 합친 한도) 안에서만. 쪽 지정 parent를 라우터 추가분보다 먼저 배정하세요.
4. 검색 질의 동의어: 쪽 지정 검색과 ask_slots 검색에 쓰는 ASK_SYNONYMS에 {"뒤집어 인쇄": "양면 인쇄", "뒤집어서 인쇄": "양면 인쇄", "인치": "\""} 를 추가하세요. "인치"는 숫자 바로 뒤(예: "1.8인치")일 때만 '1.8"'로 바꾸도록 별도 정규식으로 처리하고, 원래 질문 문자열(답변 프롬프트에 들어가는 것)은 바꾸지 마세요.
5. low_score 예외: abstain_reason()에서 low_score를 판단할 때, page_refs가 비어 있지 않고 그 쪽 parent가 근거에 하나라도 들어갔으면 low_score를 내지 마세요(LLM이 [NO_ANSWER]를 내면 지금처럼 llm_no_answer로 보류). out_of_scope / unknown_model 조기 보류는 그대로 먼저 적용됩니다.
6. 로그: record["page_route"] = {"refs": [[doc, page], ...], "added": [...], "covered": [...], "low_score_skipped": bool, "error": null}. 쪽 지정이 없으면 {"refs": []}. 예외가 나면 error에 error_text(...)를 넣고 답변은 계속합니다. record["assist"]에도 "page_route" 키로 added/covered/cited를 넣으세요(router와 같은 형식).
7. tests/test_jb.py에 테스트(FakeIndex·FakeLLM 패턴):
   (a) page_refs: "잉크젯 브로슈어 4쪽" → [(BRO-INKJET-T830,4)], "4쪽 … 6쪽 표" → 두 쪽, 브로슈어 단어 없는 "4쪽" → [], "9쪽" → [].
   (b) 쪽 parent가 k 밖이면 k 뒤에 추가, k 안이면 covered, 앞 k 순서 불변.
   (c) 모델명 없는 쪽 지정 질문은 low_score 신호여도 LLM을 부름. 쪽 지정 없는 같은 신호 질문은 지금처럼 low_score 보류.
   (d) "1.8인치"가 검색 질의에서 '1.8"'로 바뀌고 답변 프롬프트의 [질문]은 원문 그대로.
   (e) page_route None이면 record와 근거가 지금과 같음.
8. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 추가·변경한 함수, 테스트 결과(통과 수), 아래 질문 4개에 대해 FakeIndex가 아닌 실제 색인(data/.indexes/jb)으로 API 없이 확인할 수 있는 범위의 page_refs 결과와 쪽 parent 후보(검색은 BM25만):
 - "잉크젯 브로슈어 4쪽에서 80매 다목적 용지함이 표시된 두 모델의 이름을 적고, 각 제품 사진 위에 Wireless 배지가 있는지 확인해 주세요."
 - "제품 사진 위에 Wireless 표시가 있고, 아래 특징 목록에는 팩스와 1.8인치 컬러 LCD가 함께 적힌 잉크젯 모델은 무엇인가요?"
 - "잉크젯 브로슈어 4쪽의 DCP-T730DW 사진에서 용지를 뒤집어 인쇄하는 기능을 나타내는 영문 배지는 무엇인가요? 6쪽 표에서 그 기능이 수동인지 자동인지, 용지 규격은 어떻게 적혀 있는지도 확인해 주세요."
 - "브로슈어 기준 DCP-T730DW에도 80매 다목적 용지함이 있나요?"
 (두 번째 질문은 쪽 표기가 없으므로 refs가 비어야 정상입니다. 이 문항은 동의어 효과만 봅니다.)
```

---

## Step 2

**제목:** Step 2. 범위 밖 모델 고정 안내 문장

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/__init__.py에서, 질문에 대상 모델(result["targets"])과 범위 밖 모델(result["others"], 카탈로그가 대상 밖으로 표시한 모델)이 함께 있고 LLM이 답을 낸 경우, 답 끝에 고정 안내 문장을 붙여 주세요. 범위 밖 모델만 있는 질문(지금의 out_of_scope 조기 보류)은 바꾸지 않습니다.

1. DEFAULTS에 "out_of_scope_note": True 를 추가하세요(False면 꺼짐). 주석에 2026-11-27 JB-BRO-25("확인되지 않습니다"로 판정이 흔들림)를 적습니다.
2. 안내 문장: f"{', '.join(sorted(others))}는 이번 답변 대상 모델이 아니어서 그 모델의 사양은 답하지 않습니다."
3. 붙이기 전에 LLM 답에서 범위 밖 모델 이름이 들어 있고 대상 모델 이름은 없는 문장만 지우세요(예: "MFC-T935DW의 한도는 브로슈어에서 확인되지 않습니다."). 대상 모델과 함께 나온 문장(예: "MFC-T930DW/MFC-T935DW에서 사용할 수 있습니다")은 지우지 마세요. 문장 구분은 기존 코드의 문장 분리 함수가 있으면 그것을 쓰세요.
4. 답이 [NO_ANSWER]·보류이거나, 문장을 지운 뒤 남은 답이 비면 안내를 붙이지 말고 지금 동작을 유지하세요.
5. 근거(evidence)·인용(cited)·usage는 바꾸지 않습니다.
6. 로그: record["out_of_scope_note"] = {"models": [...], "removed_sentences": n, "added": bool}. 해당 없으면 기록하지 않거나 {"added": false}.
7. tests/test_jb.py에 테스트: (a) 대상+범위 밖 → 문장 제거와 안내 추가, (b) 대상 모델과 함께 나온 문장은 남음, (c) 범위 밖만 → 기존 out_of_scope 문구 그대로, (d) 범위 밖 없음 → 답 불변, (e) 설정 False → 답 불변.
8. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, retrieve.question_models()가 아래 질문에서 others로 돌려주는 모델 목록(이 질문들의 답에도 안내가 붙으므로 사람이 회귀를 확인합니다):
 - R2-E08 "DCP-T830DW와 비슷한 DCP-T835DW를 혼동하지 않도록 확인합니다. DCP-T830DW의 USB 포트는 제품 바깥인가요, 안쪽인가요?"
 - R2-E14 "DCP-T530DW와 이름이 비슷한 DCP-T535DW도 같은 용지 급지 그룹에 표시됩니다. ..."
 - R2-E26 "DCP-T730DW와 비슷한 DCP-T735DW도 같은 제어판 그룹에 나오는데, ..."
 - R2-E27 "한국에서 MFC-L2805DW와 이름이 가까운 MFC-L2800DW의 보급형 토너 수명이 다를 수 있습니다. ..."
 - JB-BRO-25 "... MFC-T930DW의 그룹 다이얼 한도는 얼마인가요? 원본 표의 공용 열 제목에 MFC-T935DW도 보이는데, ..."
```

---

## Step 3

**제목:** Step 3. 브로슈어 기능 목록에 없는 기능 안내

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/__init__.py의 build_messages()에, QSG_TROUBLE_NOTE와 같은 방식으로 브로슈어 기능 목록 안내(BROCHURE_LIST_NOTE)를 조건부로 붙여 주세요. 시스템 프롬프트(v6)는 바꾸지 않습니다.

1. DEFAULTS에 "brochure_list_note": True 를 추가하세요(False면 꺼짐). 주석에 2026-11-27 BRO-38(6쪽 "기능: 인쇄, 스캔, 복사"가 입력 3번째인데 [NO_ANSWER]), BRO-37(Scan To 청크 1위인데 보류)을 적습니다.
2. 붙이는 조건(모두 만족):
   - 질문에 지원 여부를 묻는 말이 있음: SUPPORT_ASK = re.compile(r"할\s*수\s*있|가능한가|가능하|지원하|지원되|있나요|되나요|보낼\s*수|쓸\s*수")
   - 근거로 보내는 parent 중에 브로슈어 사양표 청크(document_id가 "BRO-"로 시작하고 split_method가 brochure_spec_column/brochure_spec_table)가 있고, 그 text에 "기능:" 또는 "Scan To 기능:" 행이 있으며, 그 청크의 applicable_models가 질문 모델(targets)과 겹침.
   - targets가 비어 있지 않음.
3. 안내 문구:
   BROCHURE_LIST_NOTE = ("[참고] 브로슈어 사양표의 '기능'·'Scan To 기능' 행은 그 모델의 해당 항목을 모두 나열한 목록입니다. "
                         "질문한 기능이 질문 모델의 그 목록에 없으면 [NO_ANSWER] 대신 그 목록을 그대로 인용해 "
                         "'브로슈어 사양표의 ○○ 목록에 없습니다'라고 답하세요. 목록에 있으면 그대로 답하세요.")
4. build_messages의 info에 "brochure_list_note": bool 을 추가하고, record["generation"]에 남게 하세요.
5. tests/test_jb.py에 테스트: (a) 조건 충족 시 user 메시지 끝에 안내, (b) 지원 질문이 아니면(예: "가격은 얼마인가요?") 안 붙음, (c) 브로슈어 사양표 근거가 없으면 안 붙음, (d) 사양표 근거가 다른 모델 것이면 안 붙음, (e) 설정 False면 안 붙음, (f) QSG_TROUBLE_NOTE와 함께 붙을 때 순서가 고정(QSG 안내 다음).
6. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 안내 문구 토큰 수(tiktoken o200k_base, 없으면 글자 수).
```

---

## Step 4 (사람이 실행)

Step 1~3을 커밋하고 서버를 다시 시작한 뒤 진행합니다. 색인은 다시 만들지 않습니다. cmd 기준입니다.

```cmd
cd /d "C:\dev\Brother RAG Agent"
set PY=C:\dev\Brother RAG Agent\.venv\Scripts\python.exe
set T=C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5
```

**1) 오답 21문항과 브로슈어 78문항**

```cmd
mkdir "%T%\mix50-a-jb2"
"%PY%" main.py --pipeline jb --eval "%T%\mix50-a-qa.jsonl" > "%T%\mix50-a-jb2\results.jsonl"
"%PY%" eval\grade_results.py --questions "%T%\mix50-a-qa.jsonl" --results "%T%\mix50-a-jb2\results.jsonl" --out "%T%\mix50-a-jb2\graded.md"
mkdir "%T%\brochure-final-jb2"
"%PY%" main.py --pipeline jb --eval "%T%\brochure-final-qa.jsonl" > "%T%\brochure-final-jb2\results.jsonl"
"%PY%" eval\grade_results.py --questions "%T%\brochure-final-qa.jsonl" --results "%T%\brochure-final-jb2\results.jsonl" --out "%T%\brochure-final-jb2\graded.md"
```

**2) 회귀 확인 (mix50-1·2·3 전체, 같은 방식으로 `-jb2` 폴더에)**

| 카드 | 바뀌면 안 되는 정상 문항 |
|---|---|
| Step 1 | 쪽 지정이 있는 정답 문항 JB-BRO-01·03·05·06·08·09·11·12·13·17·19·20, 쪽 지정이 없는 브로슈어 문항 전체, low_score 정상 보류(R2-P11·P12·P13, BRO-49·50) |
| Step 2 | 유사 모델 문항 R2-E08·E14·E26·E27, AGENTS.md의 EXP-013·014 |
| Step 3 | 보류가 정답인 BRO-49·50, R2-E10·E11·E12, AGENTS.md의 EXP-039~043 |

EXP 문항은 `eval\expected\expected-100.jsonl`로 같은 방식으로 실행합니다.

**판정 기준:** JB-BRO-02·04·07·25, BRO-36·37·38이 정답으로 바뀌고, 위 정상 문항에 새 오답·부분·보류가 없으며, 답이 없는 문항에 답한 경우가 0건이면 채택합니다. 부분 정답은 오답으로 봅니다. 질문당 토큰이 크게 늘었는지(현재 약 2,500)도 함께 봅니다. 문제가 생긴 카드는 DEFAULTS 한 줄(`page_route: None`, `out_of_scope_note: False`, `brochure_list_note: False`)로 끄고 다시 비교합니다.
