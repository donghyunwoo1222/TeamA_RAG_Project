# jb 구조 보완 (근거 누락·보류·검색어): WP 작업 카드

2026-11-27 작성. 단어 조건으로 붙인 규칙(쪽 지정, 라우터 단어, 안내 문구)이 비켜 가는 오답을 구조적으로 줄입니다. 앞 카드 문서는 `docs/jb-brochure-fix-tasks.md`, `docs/jb-brochure-fix2-tasks.md`입니다.

## 고칠 문제 (로그·재현 근거)

| Step | 문제 | 근거 | 해당 문항 |
|---|---|---|---|
| 1 | 사양표 "기능" 행(46토큰짜리 "주요 사양" parent)이 상위 4개에 들어갈지가 순위 운 | BRO-38 실행 로그 `brochure_list_note: false`. BM25 재현 시 근거가 p6 copy·print·scan·p3이고 `#p6#main`이 빠짐 | BRO-38, BRO-37 |
| 2 | 정답 parent가 5위 밖이면 LLM이 보류 | R2-P16 정답 L466이 검색 14위, JB-BRO-04 정답 4쪽 카드가 17위, 둘 다 `llm_no_answer` | R2-P16, JB-BRO-04, (R2-E20) |
| 3 | 질문과 설명서의 낱말이 달라 검색이 놓침 / 브로슈어 단어 없는 브로슈어 질문 | R2-P15 "뜯은"↔"개봉한"(p.374), R2-E07 "끊긴"↔"끊어집니다"(p.495), R2-P16 "기다려"↔"두십시오"(p.466). JB-BRO-04는 "브로슈어"·쪽 번호 없이 "제품 사진 위 … 표시"라 라우터·쪽 지정이 안 걸림(`page_route: {"refs": []}`) | R2-P15·E07·P16, JB-BRO-04 |
| 4 | 실행마다 2~3문항이 흔들려 효과를 잘못 읽음 | R2-P26·E29, JB-BRO-02가 같은 답으로 정답↔부분 | 평가 방법 |

이번 카드에서 다루지 않는 것: R2-E05(지역 행 해석), R2-E06(지원 모델 목록에서 빠진 모델), 답 항목 누락·추가(R2-P07, BRO-46), v8 켜기.

## WP에서 작업할 때 알아둘 점

- WP는 커밋·push·삭제·인터넷 접속을 하지 않습니다. 카드가 끝나면 사람이 diff를 확인하고 커밋합니다.
- WP 안에서는 API를 부를 수 없습니다. 실행·채점은 사람이 합니다(Step 4).
- 허용 명령: 단위 테스트(`.\.venv\Scripts\python.exe -m unittest discover -s tests`), git diff/status/log 같은 읽기 명령, 실제 색인(`data/.indexes/jb`)을 읽는 BM25 확인(API 없음).
- 세 카드 모두 `pipelines/jb/__init__.py`를 고치므로 Step 1 → 2 → 3 순서로 하나씩 진행하고, 앞 카드를 커밋한 뒤 다음 카드를 등록합니다.
- 제출 서버 동결: 현재 제출이 **FINALIZED된 뒤에만** 실행합니다. 세 카드 모두 색인을 다시 만들 필요가 없습니다. 커밋 후 서버만 다시 시작합니다.
- 각 기능은 DEFAULTS 한 줄로 끌 수 있게 합니다: `spec_main_row`, `abstain_retry`, `query_synonyms`.

## 카드 목록

| Step | 제목 | 실행 한도 | 고치는 파일 |
|---|---|---|---|
| 1 | Step 1. 브로슈어 사양표 근거에 그 모델의 "주요 사양(기능)" 행 붙이기 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 2 | Step 2. 보류 직전 다음 순위 근거로 한 번 더 묻기 | 긴 작업 ($10 · 120분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 3 | Step 3. 검색어 동의어와 브로슈어 사진 표현 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 4 | Step 4. (사람) 3회 반복 검증 | — | 실행만 |

---

## Step 1

**제목:** Step 1. 브로슈어 사양표 근거에 그 모델의 "주요 사양(기능)" 행 붙이기

**실행 한도:** 짧은 작업

**지시 (그대로 붙여 넣기):**

```
pipelines/jb/__init__.py에서, LLM에 보내는 근거에 브로슈어 사양표 parent(split_method가 brochure_spec_table, chunk_id가 "BRO-…#p<N>#<분류>")가 하나라도 있으면, 같은 문서·같은 쪽의 "주요 사양" parent(chunk_id 끝이 "#main", "기능: 인쇄, 스캔, 복사"처럼 모델의 기능 목록 한 행)를 근거에 함께 넣어 주세요. 이 parent는 약 50토큰입니다.

1. DEFAULTS에 "spec_main_row": True 를 추가하세요(False면 꺼짐). 주석에 2026-11-27 BRO-38(기능 행이 순위 밖이라 [NO_ANSWER], brochure_list_note도 안 붙음)을 적습니다.
2. 조건:
   - 근거 중 브로슈어 사양표 parent의 applicable_models가 질문 모델(targets)과 겹침. targets가 비면 하지 않습니다.
   - 같은 문서·쪽의 "#main" parent가 있고 그 applicable_models도 targets와 겹침.
   - 그 "#main" parent가 아직 근거에 없음.
   잉크젯 7쪽처럼 질문 모델이 둘이면 각 쪽의 "#main" 하나(그 쪽 표의 모든 대상 모델 열을 담음)만 넣습니다.
3. 위치: 근거 목록의 맨 끝. 앞 근거의 순서·내용은 바꾸지 마세요. MAX_EXTRA_SLOTS 한도에 세지 않습니다(이 행은 짧아서 별도). 한 질문에 최대 2개.
4. 이 추가는 build_messages()가 brochure_list_note를 판단하기 전에 일어나야 합니다(추가된 "#main"으로 안내 문구 조건이 맞을 수 있게).
5. 인용(cited)과 최종 evidence는 기존 규칙 그대로입니다(LLM이 그 근거를 인용하면 evidence에 들어감).
6. 로그: record["spec_main_row"] = {"added": [parent ids]}; record["assist"]에도 "spec_main_row" 키로 added/cited를 넣으세요(ASSIST_KEYS에 추가).
7. tests/test_jb.py: (a) 사양표 근거가 있으면 "#main"이 끝에 추가, (b) 이미 있으면 추가 안 함, (c) 다른 모델 사양표면 추가 안 함, (d) 브로슈어 근거가 없으면 불변, (e) False면 불변, (f) 추가된 "#main" 덕분에 brochure_list_note가 True가 되는 경우.
8. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 실제 색인에서 "#main" parent 목록(chunk_id, applicable_models, 토큰 수).
```

---

## Step 2

**제목:** Step 2. 보류 직전 다음 순위 근거로 한 번 더 묻기

**실행 한도:** 긴 작업

**지시:**

```
pipelines/jb/__init__.py의 answer() 경로에서, 첫 답변 호출이 [NO_ANSWER](generated["abstained"])로 끝나면 검색 순위상 그다음 parent들로 답변 호출을 한 번만 더 하게 해 주세요. 위치는 followup 처리 뒤, record["assist"] = assist_log(...) 앞입니다(지금 followup 블록 바로 아래).

1. DEFAULTS에 "abstain_retry": {"next": 4, "depth": 20} 을 추가하세요(None이면 꺼짐). 주석에 2026-11-27 R2-P16(정답 parent 검색 14위), JB-BRO-04(17위) 모두 llm_no_answer였음을 적습니다.
2. 조건: compound가 아님, 첫 호출이 실제로 이루어졌고 abstained, 남은 시간 QUESTION_BUDGET_S 안에서 generate 한 번이 가능(followup_retry의 시간 검사 방식을 따르세요). out_of_scope / unknown_model / low_score / no_candidates 보류는 LLM 호출이 없으므로 대상이 아닙니다.
3. 두 번째 근거: 검색 순위 목록(ranked, 상위 depth개 청크)의 parent를 순서대로 보고, 첫 호출 근거에 없던 parent를 next개 고릅니다. 모델 필터(targets)와 기존 근거 구성 규칙(shared_tail, restore_icons, spec_main_row 등)은 build_messages가 그대로 적용합니다. 새 parent가 하나도 없으면 호출하지 않습니다.
4. 두 번째 호출은 첫 호출과 같은 프롬프트·같은 effort로 합니다. 두 호출의 토큰은 모두 usage에 더합니다(followup과 같은 방식).
5. 두 번째 답이 [NO_ANSWER]가 아니고 비어 있지 않으면 그 답과 두 번째 근거를 최종으로 씁니다. 아니면 첫 결과(보류)를 그대로 둡니다. 두 번째 답에도 lead_refusal·out_of_scope_note 등 뒤 처리는 지금처럼 적용되어야 합니다.
6. 로그: record["abstain_retry"] = {"ran": bool, "sent": [parent ids], "kept": bool, "seconds": float, "input_tokens": n, "output_tokens": n, "error": null}. record["assist"]에도 "abstain_retry" 키(ASSIST_KEYS 추가)로 added/kept/cited.
7. tests/test_jb.py (FakeIndex·FakeLLM): (a) 첫 호출 [NO_ANSWER] → 두 번째 호출이 다음 순위 parent로 이루어지고 답을 쓰면 kept, (b) 두 번째도 [NO_ANSWER]면 보류 유지·토큰 합산, (c) 새 parent가 없으면 호출 없음, (d) 첫 호출이 답이면 호출 없음, (e) low_score·out_of_scope 보류면 호출 없음, (f) compound면 호출 없음, (g) 시간 부족이면 호출 없음, (h) None이면 불변.
8. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 보류 문항 1건당 예상 추가 토큰(두 번째 프롬프트의 tiktoken 추정, 근거 4개 기준).
```

---

## Step 3

**제목:** Step 3. 검색어 동의어와 브로슈어 사진 표현

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/__init__.py(와 필요하면 pipelines/jb/retrieve.py)에서 두 가지를 고쳐 주세요. 답변 프롬프트에 들어가는 [질문] 원문은 바꾸지 않습니다. 벡터 검색 질의(임베딩 입력)도 바꾸지 않습니다. BM25 질의에만 낱말을 덧붙입니다.

A. 본 검색 BM25 질의 동의어
1. DEFAULTS에 "query_synonyms": True 를 추가하세요(False면 꺼짐).
2. QUERY_SYNONYMS (질문에 왼쪽 표현이 있으면 오른쪽 낱말을 BM25 질의 끝에 덧붙임):
   {"뜯은": "개봉", "뜯고": "개봉", "뜯으면": "개봉", "개봉한": "개봉",
    "끊긴": "끊어집니다 복구", "끊겼": "끊어집니다 복구", "끊어진": "끊어집니다 복구",
    "기다려": "두십시오 식을 때까지", "기다리": "두십시오 식을 때까지"}
   기존 ASK_SYNONYMS(쪽 지정·ask_slots용)는 그대로 두고, 본 검색(hybrid의 BM25 단계)에도 ASK_SYNONYMS의 덧붙이는 항목과 QUERY_SYNONYMS를 함께 적용하세요("인치" 치환 포함).
3. 질의에 덧붙인 낱말은 record["query_synonyms"] = {"added": [...]}로 남기세요.

B. 브로슈어 사진 표현을 브로슈어 경로로
4. BROCHURE_ROUTE에 사진 배지 표현을 추가하세요: "사진\s*위|배지|특징\s*목록". "아이콘"은 설명서에도 많이 나오므로 넣지 마세요.
5. 이 표현으로 브로슈어 경로가 걸리면 route_search가 지우는 낱말(ROUTE_WORDS["brochure"].sub)에 이 표현도 포함되는지 확인하고, 사진 표현은 지우지 마세요(배지 줄 "제품 사진 위 배지: …"와 맞아야 함). 필요하면 경로 판정용 정규식과 질의에서 지울 정규식을 나누세요.

6. tests/test_jb.py: (a) "잉크병을 한 번 뜯은 뒤" → BM25 질의에 "개봉" 포함, [질문] 원문 불변, (b) 벡터 질의 문자열 불변, (c) 동의어가 없는 질문은 BM25 질의 불변, (d) "제품 사진 위에 Wireless 표시가 있고 … 잉크젯 모델" → route_names에 "brochure", (e) "제어판의 아이콘" 질문은 brochure 아님, (f) False면 불변.
7. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 실제 색인에서 BM25만으로 본 아래 질문의 정답 청크 순위 전/후(API 없이):
 - R2-P15 "DCP-T530DW 잉크병을 한 번 뜯은 뒤에는 얼마 안에 다 써야 하나요?" (정답 MAN-INKJET-CVT830#p374#03)
 - R2-P16 "HL-L2464DW 뒤쪽에 종이가 걸렸을 때, 뒷면 커버를 열기 전에 먼저 얼마나 기다려야 하나요?" (정답 MAN-LASER-CVL2508#p466#01)
 - R2-E07 "HL-L2464DW에서 무선 연결이 끊긴 그림 속 상황을 복구하려면 제어판의 Wi-Fi 버튼 다음에 어떤 메뉴를 실행하나요?" (정답 MAN-LASER-CVL2508#p495#01)
 - JB-BRO-04 "제품 사진 위에 Wireless 표시가 있고, 아래 특징 목록에는 팩스와 1.8인치 컬러 LCD가 함께 적힌 잉크젯 모델은 무엇인가요? 같은 사진 위의 나머지 배지도 알려 주세요." (정답 BRO-INKJET-T830#p4#models#MFC-T930DW, 브로슈어 경로 판정도 보고)
```

---

## Step 4 (사람이 실행): 3회 반복 검증

Step 1~3을 커밋하고 서버를 다시 시작한 뒤 진행합니다. 색인은 다시 만들지 않습니다. 한 번 실행으로는 2~3문항이 흔들리므로, 같은 세트를 3번 돌려 문항마다 다수결(3번 중 2번 이상)로 판정합니다. stage4_eval이 반복 실행과 비교를 지원합니다(PowerShell).

`--key`는 정답 파일 하나만 받으므로 세트별로 따로 실행합니다.

```powershell
$T = "C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5"
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --config struct_on_a --sets "$T\mix50-a-q.jsonl" --key "$T\mix50-a-a.jsonl" --repeat 3
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --config struct_on_bro --sets "$T\brochure-final-q.jsonl" --key "$T\brochure-final-a.jsonl" --repeat 3
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --config struct_off_a --sets "$T\mix50-a-q.jsonl" --key "$T\mix50-a-a.jsonl" --repeat 3 --override '{\"spec_main_row\": false, \"abstain_retry\": null, \"query_synonyms\": false}'
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --compare struct_off_a struct_on_a --sets "$T\mix50-a-q.jsonl" --key "$T\mix50-a-a.jsonl"
```

mix50-1·2·3도 같은 방식으로(세트마다 `--sets`/`--key` 짝을 맞춰) on/off 각 3회 돌려 회귀를 봅니다. stage4_eval과 grade_results를 동시에 돌리지 마세요(채점 캐시 손상).

**꼭 볼 것**

| 카드 | 확인 |
|---|---|
| Step 1 | BRO-38·37 정답, 브로슈어 문항 질문당 토큰 증가(약 +50) |
| Step 2 | **답 없는 문항에 답함 0건 유지**: BRO-47~50, JB-BRO-26~30, R2-P11~13, R2-E10~12, EXP-039~043. R2-P16·JB-BRO-04 정답. 보류 문항의 토큰(약 +2,000)과 P95 |
| Step 3 | R2-P15·E07·P16 정답, 동의어가 들어간 다른 문항(“기다려”, “끊긴” 등) 회귀 없음 |

**판정 기준:** 3회 다수결로 정답 → 부분·오답·보류로 바뀐 정상 문항이 없고, 답 없는 문항에 답한 경우가 0건이면 채택합니다. Step 2가 답 없는 문항에 답을 만들어 내면 `abstain_retry: None`으로 끄고 나머지만 채택합니다.
