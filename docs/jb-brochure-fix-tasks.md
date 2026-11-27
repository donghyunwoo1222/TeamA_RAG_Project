# jb 브로슈어 청크·답변 보완: WP 작업 카드

2026-11-27 작성. mix50-1·2·3(jb, `Dp_qsg_bro` 색인)에서 틀린 21문항(`C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5\mix50-a-*.jsonl`)을 원인별로 묶어, 브로슈어 청크 3곳과 답변 규칙 2줄을 고칩니다. 아래 카드를 WP 화면에 하나씩 등록합니다. 카드 하나가 작업 하나입니다.

## 검토로 확인한 원인

| 원인 | 확인 내용 | 해당 문항 |
|---|---|---|
| 4쪽 사진 배지 없음 | 대상 3종 카드 모두 사진 위에 ADF · Wireless · Duplex 배지(이미지, PDF 텍스트 없음). 청크에는 특징 목록만 있고 브로슈어 청크 전체에 "Duplex"가 0회 | JB-BRO-01·02·03·04·07·08 |
| 공용 열에 대상 밖 모델 | 7쪽 청크 10개 제목이 `[MFC-T930DW/MFC-T935DW …]`, applicable_models에 MFC-T935DW, 소모품 값에 "DCP-T830DW, MFC-T930DW, MFC-T935DW의 경우" | JB-BRO-25 (2회 부분) |
| 셀 안 조건이 모호 | 7쪽 팩스 "최대 팩스 크기: A4, LTR, LEGAL(ADF 사용 시)"를 A4·LTR까지 넓혀 읽음 | JB-BRO-15 (오답·부분) |
| 각주 조건이 답에서 빠짐 | 청크에는 각주가 값 옆에 붙어 있음. 답변에서 ISO 기준·모델별 수량 차이 등이 실행마다 빠짐 | JB-BRO-09, BRO-21·23 (채점은 정답) |

이상 없음으로 확인한 것: 잉크젯 2쪽(대상 밖 3종)은 특징 목록이 색인에서 빠져 있어 옆 카드로 Duplex가 붙을 청크가 없음. 잉크 #·xi, ADF +·iv 각주는 청크에 연결돼 있음. `evidence_clip`이 꺼져 있어 긴 표 끝 조건이 잘리지 않음.

이번 카드에서 다루지 않는 것: 설명서 문항(R2-E05·E06·E07·E29·P06·P07·P15·P16·P26)과 BRO-38·42·46. 보류 규칙(v7 규칙 10)은 별도로 판단합니다.

## WP에서 작업할 때 알아둘 점

- **WP는 커밋·push·삭제·인터넷 접속을 하지 않습니다.** 카드가 끝나면 사람이 diff를 확인하고 커밋합니다.
- **WP 안에서는 API를 부를 수 없습니다.** 색인 빌드(임베딩)와 질문 실행·채점은 사람이 합니다(Step 6).
- **허용 명령:** 단위 테스트(`.\.venv\Scripts\python.exe -m unittest discover -s tests`), `-m pipelines.jb.brochure`(PDF만 읽음, API 없음), git diff/status/log 같은 읽기 명령.
- **동시에 1개만 실행됩니다.** Step 1 → 2 → 3 → 4 → 5 순서로 진행하고, 앞 카드의 diff를 커밋한 뒤 다음 카드를 등록합니다.
- **제출 서버 동결:** 이 폴더는 공식 제출 서버입니다. 제출 결과가 **FINALIZED된 뒤에만** 카드를 실행합니다.
- 청크·색인 파일(`pipelines/jb/artifacts/`, `data/.indexes/`)은 git에 올리지 않습니다.

## 카드 목록

| Step | 제목 | 실행 한도 | 고치는 파일 |
|---|---|---|---|
| 1 | Step 1. 잉크젯 4쪽 사진 배지를 모델 청크에 넣기 | 짧은 작업 ($2 · 30분) | `pipelines/jb/brochure.py`, `tests/test_jb.py` |
| 2 | Step 2. 사양표 공용 열에서 대상 밖 모델 이름 빼기 | 짧은 작업 ($2 · 30분) | `pipelines/jb/brochure.py`, `tests/test_jb.py` |
| 3 | Step 3. 셀 안 조건 "LEGAL(ADF 사용 시)" 적용 범위 밝히기 | 짧은 작업 ($2 · 30분) | `pipelines/jb/brochure.py`, `tests/test_jb.py` |
| 4 | Step 4. 브로슈어 청크 다시 쓰기와 변경 대조 | 짧은 작업 ($2 · 30분) | 실행만 (청크 파일 갱신) |
| 5 | Step 5. 답변 규칙 v8: 각주 조건 유지, 대상 밖 모델 값 금지 | 짧은 작업 ($2 · 30분) | `pipelines/jb/generate.py`, `tests/test_jb.py` |
| 6 | Step 6. (사람) 색인 빌드와 검증 | — | 실행만 |

---

## Step 1

**제목:** Step 1. 잉크젯 4쪽 사진 배지를 모델 청크에 넣기

**실행 한도:** 짧은 작업

**지시 (그대로 붙여 넣기):**

```
pipelines/jb/brochure.py에서 잉크젯 브로슈어(BRO-INKJET-T830) 4쪽 모델 특징 청크(chunk_id "BRO-INKJET-T830#p4#models#<모델>", build_promo_page의 lists 처리 부분)에 제품 사진 위 배지를 한 줄 추가해 주세요. 배지는 PDF에서 이미지라 텍스트로 추출되지 않으므로, 사람이 쪽 이미지로 확인한 값을 상수로 둡니다.

1. 모듈 상수를 추가하세요. 주석에 "2026-11-27 PDF 4쪽 렌더링으로 사람이 확인"을 적습니다.
   PHOTO_BADGES = {("BRO-INKJET-T830", 4): {"DCP-T730DW": ["ADF", "Wireless", "Duplex"],
                                             "DCP-T830DW": ["ADF", "Wireless", "Duplex"],
                                             "MFC-T930DW": ["ADF", "Wireless", "Duplex"]}}
   BADGE_GLOSS = {"ADF": "자동 문서 급지대", "Wireless": "무선", "Duplex": "양면 인쇄"}
2. 해당 쪽·모델의 특징 청크 text 끝에 다음 한 줄을 붙이세요(본문 줄은 그대로):
   "제품 사진 위 배지: ADF(자동 문서 급지대), Wireless(무선), Duplex(양면 인쇄)"
   embed_text 등 text에서 파생되는 필드도 같은 방식으로 갱신되게 하세요(chunk_record를 거치면 됨).
3. PHOTO_BADGES에 적힌 모델의 특징 목록을 그 쪽에서 찾지 못하면 BrochureError를 내세요(PDF가 바뀐 것을 놓치지 않게).
4. 대상이 아닌 모델(2쪽 DCP-T236·T436W·T536DW)에는 배지를 넣지 마세요. 2쪽 특징 목록은 지금처럼 excluded로 남습니다.
5. tests/test_jb.py에 테스트를 추가하세요: (a) 4쪽 세 모델 청크 text에 배지 줄이 있음, (b) 배지 줄이 다른 쪽·다른 모델 청크에 없음, (c) PHOTO_BADGES 모델이 쪽에 없으면 BrochureError. 실제 PDF가 필요한 테스트는 data/BRO-INKJET-T830.pdf가 없으면 skip하세요.
6. 전체 단위 테스트를 실행하세요: .\.venv\Scripts\python.exe -m unittest discover -s tests

끝나면 보고할 것: 바꾼 함수, 추가한 테스트 이름, 테스트 결과(통과 수), 바뀐 청크 3개의 text 전문.
```

---

## Step 2

**제목:** Step 2. 사양표 공용 열에서 대상 밖 모델 이름 빼기

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/brochure.py의 사양표 청크(build_spec_chunks)에서, 대상 모델과 대상 밖 모델이 한 열을 공유할 때(DOCS["BRO-INKJET-T830"]["pages"][7] ["MFC-T930DW", "MFC-T935DW"]) 청크에 대상 밖 모델 이름이 남지 않게 해 주세요. 값(숫자·문구)은 바꾸지 않습니다.

1. 열 이름: 청크 제목 "[MFC-T930DW/MFC-T935DW 제품 브로슈어 사양표]"를 "[MFC-T930DW 제품 브로슈어 사양표]"로, chunk_id 끝도 "#MFC-T930DW"로 하세요. 대상 모델만 남기는 함수(예: target_models(doc_id, col))를 두고 children·parent 표 머리·applicable_models(models) 모두에 쓰세요. MFC-T935DW는 applicable_models에서 빠집니다.
2. 값 안의 모델 나열: "(DCP-T830DW, MFC-T930DW, MFC-T935DW의 경우 블랙 1병 추가 제공)"처럼 대상 모델과 함께 나열된 대상 밖 모델 이름을 빼세요 → "(DCP-T830DW, MFC-T930DW의 경우 블랙 1병 추가 제공)". 빼는 대상은 그 문서의 DOCS[...]["pages"] 열에 나오지만 TARGETS에 없는 모델 이름으로만 한정하고(일반 정규식으로 모든 모델명을 지우지 마세요), 구분자(", " 또는 "/")도 함께 정리하세요. 원래 값은 레코드의 raw 필드(또는 새 필드 raw_value)에 그대로 남기세요.
3. 바뀐 내용은 excluded(brochure_excluded.jsonl)에 kind "shared_column_model"로 남기세요: document_id, pdf_page, column_models(원래), kept(대상 모델), dropped(["MFC-T935DW"]).
4. DCP-T830DW 열, 6쪽 DCP-T730DW 열, 레이저 MFC-L2805DW 열의 청크 text는 바뀌지 않아야 합니다.
5. tests/test_jb.py에 테스트를 추가하세요: (a) 모든 브로슈어 청크 text·applicable_models에 "MFC-T935DW"가 없음, (b) MFC-T930DW 7쪽 청크 값이 이름만 빼고 원래와 같음(예: "그룹 다이얼: 최대 6개 그룹", "9.7kg"), (c) 다른 열 청크 불변. PDF가 없으면 skip.
6. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 바뀐 chunk_id 목록(전/후), 소모품 청크 text 전후.
```

---

## Step 3

**제목:** Step 3. 셀 안 조건 "LEGAL(ADF 사용 시)" 적용 범위 밝히기

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/brochure.py에서 사양표 칸 하나의 값만 정확히 바꾸는 표(CELL_NOTES)를 추가해, 괄호 조건이 어느 항목에 붙는지 청크에 밝혀 주세요. 일반 규칙(정규식)으로 다른 칸을 바꾸지 마세요.

1. 상수:
   CELL_NOTES = {("BRO-INKJET-T830", 7, "최대 팩스 크기", "A4, LTR, LEGAL(ADF 사용 시)"):
                 "A4, LTR, LEGAL(ADF 사용 시) [ADF 사용 시 조건은 LEGAL에만 표기됨]"}
   키는 (document_id, pdf_page, 행 이름, 원래 값) 전체 일치입니다. 원래 문구는 남기고 뒤에 설명만 붙입니다.
2. 사양표 레코드를 청크로 만들기 전에 적용하고, 원래 값은 raw(또는 raw_value)에 남기세요.
3. CELL_NOTES의 키가 하나라도 적용되지 않으면(값이 PDF에서 바뀜) BrochureError를 내세요.
4. 적용 대상 청크는 MFC-T930DW 7쪽 팩스 청크 하나입니다. DCP-T830DW 팩스 청크("최대 팩스 크기: 미지원")는 그대로입니다.
5. tests/test_jb.py에 테스트: (a) 설명이 붙은 text, (b) 키 불일치 시 BrochureError, (c) 다른 칸 불변. PDF가 없으면 skip.
6. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 바꾼 함수, 테스트 결과, 바뀐 청크 text 전후.
```

---

## Step 4

**제목:** Step 4. 브로슈어 청크 다시 쓰기와 변경 대조

**실행 한도:** 짧은 작업

**지시:**

```
Step 1~3의 코드로 브로슈어 청크 파일을 다시 쓰고, 바뀐 청크만 대조표로 보고해 주세요. 코드는 고치지 않습니다. 임베딩·색인 빌드는 하지 않습니다(사람이 합니다).

1. 실행 전 현재 파일을 같은 폴더에 복사해 두세요(삭제·이동 금지, 복사만):
   pipelines/jb/artifacts/brochure/chunks_bro.jsonl      -> chunks_bro.before-fix.jsonl
   pipelines/jb/artifacts/brochure/chunks_bro_B.jsonl    -> chunks_bro_B.before-fix.jsonl
   pipelines/jb/artifacts/brochure/chunks_Dp_qsg_bro.jsonl -> chunks_Dp_qsg_bro.before-fix.jsonl
   pipelines/jb/artifacts/brochure/chunks_B_qsg_bro.jsonl  -> chunks_B_qsg_bro.before-fix.jsonl
2. 실행: .\.venv\Scripts\python.exe -m pipelines.jb.brochure --merge
3. before-fix와 새 파일을 chunk_id 기준으로 비교하세요(임시 스크립트는 저장소 밖이나 출력만 사용).
   - 바뀐 청크: chunk_id, 바뀐 필드(text / applicable_models / chunk_id 변경), text 전후
   - 새로 생기거나 사라진 chunk_id
   - 브로슈어가 아닌 부분(설명서·QSG 청크)이 바이트 단위로 같은지: chunks_Dp_qsg_bro.jsonl 앞부분이 qsg/chunks_Dp_qsg.jsonl과 같은지 SHA-256으로 확인
4. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 청크 수(전/후), 바뀐 chunk_id 목록과 text 전후, 브로슈어 밖 부분 SHA-256 일치 여부, 테스트 결과. 예상 변경: 4쪽 모델 청크 3개(배지 줄), 7쪽 MFC-T930DW 청크 10개(이름·id), 소모품 2개(모델 나열), 팩스 1개(조건 설명) 외에는 없어야 합니다. 그 밖의 변경이 있으면 보고만 하고 고치지 마세요.
```

---

## Step 5

**제목:** Step 5. 답변 규칙 v8: 각주 조건 유지, 대상 밖 모델 값 금지

**실행 한도:** 짧은 작업

**지시:**

```
pipelines/jb/generate.py에 답변 프롬프트 v8을 추가해 주세요. 기본값(pipelines/jb/__init__.py DEFAULTS["prompt_version"] = "v6")은 바꾸지 마세요. 사람이 비교 실행 후 정합니다.

1. ANSWER_PROMPT_V8 = ANSWER_PROMPT_V6 + 아래 두 규칙(번호 10, 11). v7(규칙 10, 보류 판단)은 포함하지 않습니다.
   "10. 사양 값에 기준·조건(예: ISO/IEC 기준, '일부 모델만 해당', 'ADF 사용 시', 측정 조건)이 붙어 있으면 값과 함께 그 조건도 근거 그대로 쓰세요. 각주가 여러 내용을 담으면 질문이 묻는 내용을 빠짐없이 쓰세요."
   "11. 질문에 [질문 모델]이 아닌 모델(평가 대상이 아닌 모델)이 함께 나오면 그 모델의 값은 쓰지 말고, 그 모델은 답할 수 없다고만 쓰세요. 표 열이나 문구에 함께 적혀 있어도 마찬가지입니다."
2. PROMPT_VERSIONS에 "v8"을 추가하고 answer_prompt()가 v8을 고를 수 있게 하세요. cite 규칙 5 교체(PROMPT_RULE5_CITE_V6)와 compound 규칙 번호 매기기(compound_prompt)가 v8에서도 맞게 동작해야 합니다(compound 규칙은 12번이 됨).
3. 위 문장의 따옴표·마침표를 그대로 쓰고, 프롬프트 토큰 증가량을 보고하세요(tiktoken이 있으면 o200k_base, 없으면 글자 수).
4. tests/test_jb.py에 테스트: v8 프롬프트에 규칙 10·11 포함, v6 프롬프트 불변(기존 문자열과 같음), v8 + cite + compound 번호 순서.
5. 전체 단위 테스트를 실행하세요.

끝나면 보고할 것: 추가한 상수·함수, 테스트 결과, v6 대비 토큰 증가량.
```

---

## Step 6 (사람이 실행)

현재 제출이 FINALIZED된 뒤, Step 1~5를 커밋한 상태에서 진행합니다. cmd 기준입니다.

**1) 현재 색인 백업 후 다시 빌드 (임베딩 API 사용)**

```cmd
cd /d "C:\dev\Brother RAG Agent"
set PY=C:\dev\Brother RAG Agent\.venv\Scripts\python.exe
xcopy /E /I /Y "data\.indexes\jb" "data\.indexes\jb_backup_before_brofix"
"%PY%" main.py --pipeline jb --build
```

**2) 오답 21문항 (청크 수정 효과)**

```cmd
set T=C:\dev\Brother RAG Agent-dhs\eval\dhs_v2\runs\test-day5
mkdir "%T%\mix50-a-jb"
"%PY%" main.py --pipeline jb --eval "%T%\mix50-a-qa.jsonl" > "%T%\mix50-a-jb\results.jsonl"
"%PY%" eval\grade_results.py --questions "%T%\mix50-a-qa.jsonl" --results "%T%\mix50-a-jb\results.jsonl" --out "%T%\mix50-a-jb\graded.md"
```

**3) 같은 경로의 정상 문항 (회귀 확인)**

- 청크 수정: mix50-1·2·3 전체를 다시 돌려 BRO-25·26·31·36·37·41, JB-BRO-14·16·21·24가 정답으로 남는지 확인합니다(같은 7쪽·4쪽 청크 사용).
- 범위 밖 모델 보류: JB-BRO-26~30, BRO-47·48이 보류로 남는지 확인합니다.

**4) v8 비교 (Step 5)** — `DEFAULTS["prompt_version"]`을 `"v8"`로 바꾼 상태와 `"v6"` 상태로 mix50-a와 mix50-1·2·3을 각각 돌려 비교합니다. AGENTS.md 기준으로 EXP-013·014(유사 모델), EXP-022(표 조건), EXP-039~043(보류)도 함께 확인합니다. 문항별로 정답 → 부분·오답·보류로 바뀐 것이 있는지, 토큰이 늘었는지를 봅니다.

**판정 기준:** 4쪽 배지 문항(JB-BRO-01~04·07·08)과 JB-BRO-15·25가 정답으로 바뀌고, 위 정상 문항에 새 오답·부분·보류가 없으면 채택합니다. 부분 정답은 오답으로 봅니다.

## 사람이 할 일 요약

1. FINALIZED 확인 후 Step 1 등록 → diff 확인·커밋 → Step 2 … Step 5까지 같은 방식.
2. Step 4 보고에서 예상 밖 변경이 있으면 Step 6 전에 원인을 확인합니다.
3. Step 6 실행 후 v8 채택 여부와 2차 제출 포함 여부를 결정합니다.
