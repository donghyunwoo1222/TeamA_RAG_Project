# jb 라우터 로그와 정합성 채점: WP 작업 카드

2026-11-27 작성. 라우터(빠른 설정 가이드·브로슈어 보조 검색)와 보조 검색 단계(항목별 근거, 2단계 검색)가 질문마다 무엇을 판단했고 그 판단이 맞았는지를 로그와 채점으로 확인할 수 있게 합니다. 아래 카드를 WP 화면에 하나씩 등록합니다. 카드 하나가 작업 하나입니다.

## WP에서 작업할 때 알아둘 점

- **WP는 커밋·push·삭제·인터넷 접속을 하지 않습니다.** 카드가 끝나면 사람이 diff를 확인하고 커밋합니다. 그러므로 카드마다 "끝나면 보고할 것"을 받습니다.
- **WP 안에서는 API를 부를 수 없습니다**(인터넷 차단). 실제 질문 실행과 A/B 비교는 사람이 합니다(Step 5).
- **허용 명령:** 테스트(`.\.venv\Scripts\python.exe -m unittest discover -s tests`), git diff/status/log 같은 읽기 명령.
- **동시에 1개만 실행됩니다.** Step 1 → 2 → 3 → 4 순서로 진행하고, 앞 카드의 diff를 커밋한 뒤 다음 카드를 등록합니다.
- **제출 서버 동결:** 이 폴더는 공식 제출 서버입니다. 제출 결과가 **FINALIZED된 뒤에만** 카드를 실행합니다. 지금 남아 있는 미커밋 jb 변경을 먼저 커밋하거나 되돌린 상태에서 시작합니다.

## 카드 목록

| Step | 제목 | 실행 한도 | 고치는 파일 |
|---|---|---|---|
| 1 | Step 1. jb 라우터 판정 로그를 모든 질문에 남기기 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 2 | Step 2. jb 보조 검색 단계 로그 통일과 답 인용 연결 | 짧은 작업 ($2 · 30분) | `pipelines/jb/__init__.py`, `tests/test_jb.py` |
| 3 | Step 3. 로그 추가 후 동작 불변 확인 스크립트 | 짧은 작업 ($2 · 30분) | `eval/check_router_log.py` (새 파일) |
| 4 | Step 4. 채점기에 라우터·보조 단계 절 추가 | 긴 작업 ($10 · 120분) | `eval/grade_results.py`, `tests/` |
| 5 | Step 5. (사람) 라우터 켬/끔 A/B 실행 | — | 실행만 |
| 6 | Step 6. README 정리와 예전 route 필드 제거 | 짧은 작업 ($2 · 30분) | `pipelines/jb/README.md`, `pipelines/jb/__init__.py`, `eval/grade_results.py` |

---

## Step 1

**제목:** Step 1. jb 라우터 판정 로그를 모든 질문에 남기기

**실행 한도:** 짧은 작업

**지시 (그대로 붙여 넣기):**

```
pipelines/jb/__init__.py의 라우터(DEFAULTS["router"], route_names, route_search, route_slots, qsg_trouble_question, QSG_TROUBLE_NOTE)가 모든 질문에서 판정 결과를 data/.logs/jb/retrieval.jsonl 로그(record)에 남기도록 고쳐 주세요. 검색·근거·답변 동작과 응답 JSON은 바꾸지 마세요. 로그만 추가합니다.

1. route_names()가 경로별 판정 근거 단어(정규식이 맞춘 문자열)도 알 수 있게 하는 함수 route_triggers(question) -> {"qsg": "빠른 설정 가이드"}를 추가하세요. route_names()의 결과는 그대로 둡니다.
2. 답변 경로에서 record["router"]를 항상 기록하세요.
   - 라우터 꺼짐: {"enabled": false}
   - 분기 없음: {"enabled": true, "routes": [], "triggers": {}}
   - 분기 있음: {"enabled": true, "routes": [...], "triggers": {...}, "qsg_trouble": {"question": bool, "note_added": bool}, "hits": {경로: [{"chunk_id", "parent", "by": "bm25"|"vector", "rank"}]}, "covered": [...], "added": [...], "error": null}
   - hits의 by·rank를 남기려면 route_search가 (chunk index, 출처, 순위)를 함께 돌려주도록 바꾸되, route_slots가 쓰는 값은 지금과 같아야 합니다.
   - note_added는 build_messages()가 QSG_TROUBLE_NOTE를 붙였을 때 True입니다. build_messages의 info(generation 로그)에 "qsg_trouble_note": bool을 추가하고 그 값을 씁니다.
   - 예외가 나면 error에 error_text(...)를 넣고 답변은 계속합니다(지금처럼).
3. 기존 record["route"]는 호환을 위해 그대로 둡니다.
4. tests/test_jb.py에 테스트를 추가하세요: 분기 없음, qsg, brochure, qsg_trouble(안내 문구 붙음), 라우터 꺼짐(None) 다섯 경우의 record["router"] 형식. 기존 테스트의 FakeIndex·FakeLLM 패턴을 따르세요.
5. 전체 단위 테스트를 실행해 통과를 확인하세요: .\.venv\Scripts\python.exe -m unittest discover -s tests

끝나면 보고할 것: 바꾼 함수 목록, 추가한 테스트 이름, 테스트 결과(통과 수), record["router"] 예시 2개(분기 있음/없음).
```

---

## Step 2

**제목:** Step 2. jb 보조 검색 단계 로그 통일과 답 인용 연결

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/__init__.py에서 보조 검색 단계(라우터 route_slots, 항목별 근거 ask_slots, 2단계 검색 followup_retry)의 로그를 같은 형식으로 묶고, 각 단계가 넣은 근거를 최종 답이 실제로 인용했는지 연결해 주세요. 동작과 응답 JSON은 바꾸지 마세요.

1. record["assist"]를 추가하세요(답변 LLM을 부른 질문만).
   {
     "router":    {"added": [...], "covered": [...], "cited": [...]},
     "ask_slots": {"segments": [항목 문장...], "synonyms": [ask_query가 더한 용어...], "added": [...], "cited": [...]},
     "followup":  {"mode": "terms"|"answer"|"model", "model": 모델 또는 null, "added": [...], "kept": bool, "cited": [...]},
     "k_ranked": 순위로 고른 근거 수, "k_sent": 실제로 보낸 근거 수
   }
   - 실행되지 않은 단계는 넣지 않습니다.
   - cited = 최종 답(2단계 검색의 두 번째 답을 썼다면 그 답)의 generation.cited.parents 중 그 단계의 added에 있는 것.
   - ask_slots의 segments·synonyms를 남기려면 ask_slots가 info에 그 값을 넣도록 고치세요(선택 결과는 그대로).
   - followup의 mode: 굵은 핵심어로 찾음=terms, 답 문장으로 찾음=answer, 모델 범위로 좁힘=model.
2. 기존 record["llm_k"]["ask_slots"], record["followup"]은 그대로 둡니다.
3. tests/test_jb.py에 테스트를 추가하세요: cited 교집합 계산, 실행되지 않은 단계가 빠지는지, followup의 두 번째 답을 썼을 때 그 답의 인용을 쓰는지.
4. 전체 단위 테스트를 실행해 통과를 확인하세요.

끝나면 보고할 것: record["assist"] 예시, 추가한 테스트, 테스트 결과.
```

---

## Step 3

**제목:** Step 3. 로그 추가 후 동작 불변 확인 스크립트

**실행 한도:** 짧은 작업

**지시:**

```
eval/check_router_log.py를 새로 만들어 주세요. API를 부르지 않고, 지난 실행 로그(data/.logs/jb/retrieval.jsonl)로 Step 1·2의 로그 추가가 검색·근거 선택을 바꾸지 않았는지 확인하는 스크립트입니다.

1. 옵션: --log (기본 data/.logs/jb/retrieval.jsonl), --since (ISO 시각 접두어, 예: 2026-11-26T23:5), --limit.
2. 각 로그 줄에 대해 jb.current_index()와 기록된 stages(rerank가 있으면 rerank, 없으면 hybrid)로 후보 부모 목록을 다시 만들고, 현재 코드의 route_search(question, index, models, None)·route_slots·ask_slots로 덧붙는 부모를 다시 계산합니다(BM25만, 벡터는 질문 벡터가 없으므로 제외).
3. 로그에 기록된 값(route.added 또는 router.added, llm_k.ask_slots.parents)과 다시 계산한 값을 비교해, 일치/불일치 개수와 불일치 질문 목록(질문 앞 40자, 기록값, 재계산값)을 출력합니다. 벡터에서만 나온 추가 근거 때문에 생기는 차이는 "vector-only"로 따로 셉니다.
4. 로그 줄에 예상 필드가 없으면(예전 로그) 건너뛰고 건너뛴 수를 출력합니다.
5. 출력은 한글 표 형식(마크다운)으로 표준 출력에 씁니다. 파일은 쓰지 않습니다.
6. 실행해 보고, 결과를 보고해 주세요: .\.venv\Scripts\python.exe eval\check_router_log.py --since 2026-11-26T23:5

끝나면 보고할 것: 스크립트 사용법, 실행 결과 요약(일치/불일치/건너뜀 수), 불일치가 있으면 원인 추정.
```

---

## Step 4

**제목:** Step 4. 채점기에 라우터·보조 단계 절 추가

**실행 한도:** 긴 작업

**지시:**

```
eval/grade_results.py에 "라우터·보조 단계" 채점 절을 추가해 주세요. 결과 파일(--results)과 jb 로그(data/.logs/jb/retrieval.jsonl)를 질문 문장으로 연결해 계산합니다. 기존 채점 결과와 LLM 판정 호출 방식은 바꾸지 마세요. 새 절은 로그 옵션이 있을 때만 계산하고, 판정기 LLM은 새로 부르지 않습니다(기존 판정 결과를 재사용).

1. 옵션 추가: --log (jb retrieval.jsonl 경로), --since (ISO 시각 접두어; 같은 질문이 여러 번이면 마지막 줄 사용).
2. 정답 경로 라벨:
   - 질문 항목에 "route" 필드(문자열 또는 목록)가 있으면 그것을 씁니다.
   - 없으면 정답 근거 문서 ID로 만듭니다: QSG- → qsg, BRO- → brochure, MAN-만 → none. 여러 종류면 해당 경로 모두.
   - 정답 근거가 없거나 보류가 정답인 질문은 경로 채점에서 뺍니다. 정답 근거 필드 이름은 현재 grade_results.py가 Evidence@5에 쓰는 필드를 그대로 씁니다.
3. 예측 경로는 로그의 router.routes(없으면 route.routes, 그것도 없으면 [])입니다.
4. 지표를 계산해 출력 마크다운(--out)에 "## 라우터·보조 단계" 절로 붙이세요.
   - 경로별 정밀도, 재현율 (qsg, brochure)
   - 혼동표: 예측(qsg/brochure/none) × 정답(qsg/brochure/none)
   - 근거 적중: router added 부모의 (document_id, pdf_page)가 정답 근거와 일치한 비율. 부모의 쪽 번호는 jb.current_index().parents에서 읽고, 인덱스를 못 읽으면 이 지표만 "계산 불가"로 표시합니다.
   - 답 반영: assist.router.cited / added
   - 정답률 비교: 분기한 질문과 분기하지 않은 질문 각각의 정답 비율(부분은 정답이 아님)
   - 보조 단계 기여: ask_slots, followup 각각 동작 횟수, added 근거 적중, 답 반영(cited), 해당 질문의 정답 비율
5. 문항별 표에 열을 추가합니다: 경로(예측/정답), 라우터 추가, 답 반영. --log가 없으면 이 열을 만들지 않습니다.
6. 테스트: tests/에 작은 가짜 질문 3~4개, 가짜 결과, 가짜 로그로 지표 계산 함수를 검증하는 테스트를 추가하세요. 판정기 LLM은 부르지 않도록 지표 계산을 별도 함수로 분리해 그 함수만 테스트합니다.
7. 전체 단위 테스트를 실행해 통과를 확인하세요.

끝나면 보고할 것: 추가한 옵션과 함수, 지표 정의 요약, 테스트 결과, --out에 붙는 절의 예시(가짜 데이터로 만든 것).
```

---

## Step 5 (사람이 실행)

**목표:** 라우터가 정답을 늘렸는지 줄였는지 문항별로 확인합니다. API 비용이 들어서 WP가 아니라 사람이 실행합니다. 켬(A)과 끔(B)을 **같은 도구(stage4_eval.py)·같은 질문 세트·같은 판정기**로 돌려야 비교가 공정합니다.

1. 기록: `git log -1 --format=%h`로 지금 코드 SHA를 적어 둡니다(두 실행이 같은 코드여야 합니다).
2. 질문 세트 고르기: 라우터는 질문에 "빠른 설정 가이드", "브로슈어" 같은 말이 있을 때만 동작하므로, 그런 질문이 들어 있는 세트를 고릅니다.

```powershell
Select-String -Path <질문.jsonl> -Pattern "빠른 설정 가이드|퀵 가이드|브로슈어|브로셔|카탈로그" | Measure-Object
```

3. A(라우터 켬) 실행:

```powershell
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --sets <질문.jsonl> --config router_on --repeat 2
```

4. B(라우터 끔) 실행:

```powershell
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --sets <질문.jsonl> --config router_off --repeat 2 --override '{\"router\": null}'
```

5. 문항별 비교:

```powershell
.\.venv\Scripts\python.exe pipelines\jb\artifacts\stage4_eval.py --compare router_on router_off
```

6. 판단: 라우터가 걸린 문항의 변화만 라우터 효과입니다. 라우터가 걸리지 않은 문항이 바뀌었다면 LLM·판정기 흔들림이므로, 그 개수를 흔들림 기준으로 봅니다.

## Step 6

**제목:** Step 6. README 정리와 예전 route 필드 제거

**실행 한도:** 짧은 작업

**지시:**

```
Step 1~4가 커밋된 뒤의 정리 작업입니다.

1. pipelines/jb/__init__.py에서 호환용 record["route"] 기록을 지우고 record["router"]만 남기세요. eval/grade_results.py와 eval/check_router_log.py가 route 대신 router만 읽어도 동작하는지 확인하고, 필요하면 고치세요(예전 로그 호환을 위해 읽을 때는 route도 계속 받아 줍니다).
2. pipelines/jb/README.md에 다음을 추가하세요.
   - retrieval.jsonl의 router, assist 필드 설명(필드별 한 줄)
   - grade_results.py의 --log, --since 사용 예와 라우터 절 지표 설명
   - check_router_log.py 사용 예
3. 전체 단위 테스트를 실행해 통과를 확인하세요.

끝나면 보고할 것: 지운 코드 위치, README에 추가한 절 제목, 테스트 결과.
```

## 사람이 할 일 요약

| 시점 | 할 일 |
|---|---|
| 시작 전 | 제출 결과 FINALIZED 확인, 제출 서버 폴더의 미커밋 jb 변경 정리 |
| 카드마다 | WP 결과 보고 확인 → diff 확인 → 테스트 통과 확인 → 커밋 → 다음 카드 등록 |
| Step 4 뒤 | 정답 경로 라벨이 맞는지 표본 확인(A안: 정답 근거 문서 ID 기준) |
| Step 5 | 라우터 켬/끔 실행과 비교(API 비용 발생) |
| 끝 | 다음 제출 전에 커밋 SHA와 서버 실행 코드가 같은지 확인 |
