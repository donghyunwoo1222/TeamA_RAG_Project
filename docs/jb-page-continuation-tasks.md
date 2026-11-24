# jb 파이프라인: 쪽 넘김으로 끊긴 표·문단 보완 (WorkPlace 작업)

2026-11-23 · 브랜치 `jb/pipeline-dev` · 선행 문서 [jb 사전 테스트·첫 제출](jb-preflight-tasks.md), [jb 1단계](jb-stage1-parser-tasks.md), [jb 2단계](jb-stage2-chunking-tasks.md), [jb 3단계](jb-stage3-retrieval-tasks.md)

표의 한 행이 쪽 경계에서 끊기면, 행 머리(장치 이름·모델 조건)와 값이 서로 다른 청크로 나뉩니다. 그러면 검색과 답변이 반쪽만 보고 틀린 답을 냅니다. 이 문서는 그 원인을 1단계(파싱)에서 고치고, 2단계(청킹)·3단계(근거 구성)·4단계(답변)에 안전장치를 더하는 WorkPlace 작업 목록입니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 1. 확인된 사례

잉크젯 설명서 사양 절(`MAN-INKJET-CVT830#s0314`) "인쇄 용지 사양" 표의 "수동 급지 슬롯" 행입니다. PDF 459쪽에서 460쪽으로 넘어갑니다.

| 쪽 | 들어 있는 내용 |
| --- | --- |
| PDF 459 끝 (인쇄 453) | `수동 급지 슬롯 (DCP-T530DW/DCP-T535DW/DCP-T536DW/` + 용지 유형·크기 |
| PDF 460 처음 (인쇄 454) | 표 머리 `용지 입력` 반복 → `DCP-T730DW/DCP-T735DW)` → `최대 용지 용량 최대 1매` |

단계별로 어디서 끊겼는지 확인한 결과입니다.

| 단계 | 상태 |
| --- | --- |
| 1단계 블록 e1(일반 텍스트) | 두 쪽이 이어짐. 다만 중간에 반복 표 머리 "용지 입력"이 끼어듦 |
| 1단계 표 e2(색인에 쓰는 것) | 끊김. `find_tables()`를 쪽마다 따로 실행해서, p460의 이어지는 행이 새 표의 머리행이 됨: `\| 용지 입력 \| DCP-T730DW/ DCP-T735DW) \| 최대 용지용량 \| 최대 1매 \|` |
| 2단계 작은 청크 D′ | 끊김. `p459#07`에는 "수동 급지 슬롯"만, `p460#01`에는 "최대 1매"만 있음 |
| 2단계 부모 청크 B | 끊김. `p459#02`와 `p460#01`로 나뉨 |
| 3단계 검색 | 1위가 `p460#01`. `p459#07`은 상위 10개에 없음 |
| 4단계 답변 | LLM이 p460의 "최대 1매"와 같은 쪽 각주("1매만 다용도 용지함에 넣을 수 있습니다")를 엮어 "다용도 용지함 최대 1매"라고 오답. 정답: DCP-T730DW에는 다용도 용지함이 없고 수동 급지 슬롯에 1매 |

청크의 모델 태그(`applicable_models`)는 이 절의 문서 기본값 5개입니다. 행 안의 모델 조건은 원래 설계대로 본문에만 있으므로, 행 머리와 값이 같은 청크에 있어야 LLM이 바르게 읽습니다.

## 2. 공통 조건 (모든 Step)

- 수정은 `pipelines/jb/`와 `tests/test_jb.py` 안에서만 합니다. `main.py`와 다른 파이프라인 폴더는 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`로 합니다. 패키지 설치와 git commit/push는 WorkPlace에서 할 수 없으므로, 필요하면 "사람이 할 일"로 적습니다.
- API 키는 루트 `.env`에서 읽고, 키 값을 출력·로그·파일에 쓰지 않습니다.
- **제출용 색인을 덮어쓰지 않습니다.** Step 1~4의 산출물은 새 파일 이름으로 만들고, `data/.indexes/jb/`의 기존 색인은 Step 5에서 사람이 허락한 뒤에만 다시 만듭니다. 8001 제출 서버가 기존 색인을 쓰고 있습니다.
- 기존 동작은 옵션으로 남겨 비교할 수 있게 합니다(새 동작을 기본값으로 바꾸는 것은 Step 5에서 비교 결과를 보고 정합니다).
- 비공개일 수 있는 평가 문항(`eval/2026-11-23-day1-baseline.jsonl`)의 문장은 산출물 md에 그대로 옮기지 않고 `id`로만 적습니다.

## 3. 사람이 먼저 할 일

- [ ] 그날 공식 제출과 평가가 끝났는지 확인합니다. Step 5의 재빌드는 제출 서버의 색인을 바꾸므로, 평가가 진행 중이면 기다립니다.
- [ ] Step 1 결과를 보고 수정 범위(표만 / 표와 일반 문단)를 정합니다.

## 4. Step 목록

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 1 | 쪽 넘김 현황 조사 | 짧은 작업 | 없음 | `artifacts/page_split_survey.py`, `page_split_survey.md` |
| 2 | 1단계: 쪽을 넘는 표 합치기 | 긴 작업 | 1 | `parse.py` `--merge-page-tables`, `blocks_e2m.jsonl` |
| 3 | 2단계: 합친 행을 한 청크에 두기 | 긴 작업 | 2 | `chunk.py` 수정, `chunks_Dpm.jsonl`·`chunks_Bm.jsonl` |
| 4 | 3·4단계: 인접 청크 보강과 프롬프트 보완 | 짧은 작업 | 없음 (1~3과 동시 가능) | `__init__.py`·`generate.py` 옵션, 테스트 |
| 5 | 비교와 기본값 결정, 재빌드 | 긴 작업 | 2, 3, 4, 사람 허락 | `page_split_summary.md`, 새 색인 |
| 6 | 완료 검토 | 짧은 작업 | 5 | `page_split_review.md` |

### 쪽 넘김 - Step 1. 현황 조사

실행 한도: 짧은 작업

```text
쪽 경계에서 끊긴 표 행과 문단이 jb 산출물에 얼마나 있는지 조사해 주세요. 수정은 pipelines/jb/ 안에서만 하고, 기존 코드와 산출물은 바꾸지 않습니다. 실행은 .venv/Scripts/python.exe를 씁니다.

[배경]
docs/jb-page-continuation-tasks.md 1절의 사례(잉크젯 PDF 459→460쪽 "수동 급지 슬롯" 행)를 기준 사례로 씁니다.

[만들 것] pipelines/jb/artifacts/page_split_survey.py → page_split_survey.md
1. 표: blocks_e2.jsonl의 Markdown 표에서, 한 블록 안에서 쪽이 바뀌는 지점마다 아래를 셉니다.
   - 다음 쪽 첫 표의 첫 행이 앞 쪽 표의 머리행이나 첫 칸 값(예: "용지 입력")을 반복하는 경우
   - 앞 쪽 마지막 행의 셀이 "/"로 끝나거나 괄호가 닫히지 않았고, 다음 쪽 첫 행 셀이 닫는 괄호로 끝나는 모델 목록인 경우
   - 앞 쪽 마지막 표와 다음 쪽 첫 표의 열 수가 같고, 다음 쪽 첫 행의 첫 칸이 비었거나 반복 머리인 경우
   pymupdf로 해당 쪽의 표 위치(bbox)를 다시 읽어, 앞 표가 쪽 아래 20% 안에서 끝나고 다음 표가 쪽 위 20% 안에서 시작하는지도 함께 기록합니다.
2. 문단: blocks.jsonl(e1)과 chunks.jsonl·chunks_B.jsonl에서, 청크가 쪽 첫머리에서 시작하는데 앞 청크가 문장 중간(마침표·콜론·목록 기호 없이)으로 끝나는 경우를 셉니다.
3. 청크 영향: 위 지점마다 D′ 작은 청크와 B 부모 청크가 경계에서 나뉘었는지, 나뉜 두 청크의 chunk_id를 적습니다.
4. 영향받는 평가 문항: eval/dev-questions.jsonl, pipelines/jb/artifacts/jb_eval.jsonl의 gold 쪽이 위 지점의 앞뒤 쪽에 걸리는 문항 id를 적습니다.

[완료 기준]
page_split_survey.md에 문서별 건수 표(표 이어짐 / 문단 이어짐 / 청크가 실제로 나뉜 건수), 사례 목록(쪽, 절 제목, 앞뒤 chunk_id, 끊긴 행 앞부분 40자), 영향받는 평가 문항 id를 적어 주세요. 기준 사례(p459→p460)가 반드시 잡혀야 하고, 잡히지 않으면 판정 규칙을 고쳐 다시 실행합니다. 결과 요약에 "표만 고치면 되는지, 문단도 고쳐야 하는지" 판단 근거를 적어 주세요.
```

### 쪽 넘김 - Step 2. 1단계: 쪽을 넘는 표 합치기

실행 한도: 긴 작업

```text
pipelines/jb/parse.py의 표 처리(e2)에 쪽을 넘어 이어지는 표를 합치는 옵션을 추가해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 기존 출력(blocks.jsonl, blocks_e2.jsonl)은 덮어쓰지 않습니다.

[옵션]
--merge-page-tables (기본 꺼짐). 켜면 e2에서만 동작합니다.
예: python -m pipelines.jb.parse --tables e2 --merge-page-tables --out pipelines/jb/artifacts/blocks_e2m.jsonl

[합치는 규칙] (Step 1 page_split_survey.md의 판정 규칙과 결과를 참고)
1. 같은 블록 안에서, 앞 쪽의 마지막 표와 다음 쪽의 첫 표가 아래를 모두 만족하면 한 표로 봅니다.
   - 앞 표가 쪽 아래쪽에서 끝나고(쪽 번호 줄 제외), 다음 표가 쪽 위쪽에서 시작함(Home 경로 줄 제외)
   - 열 수가 같음
   - 다음 쪽 첫 행이 앞 표의 머리행 또는 첫 칸 값을 반복함
2. 다음 쪽의 반복 머리 행은 버립니다.
3. 앞 쪽 마지막 행의 셀이 "/"로 끝나거나 괄호가 닫히지 않았으면, 다음 쪽 첫 데이터 행을 그 행의 이어짐으로 보고 같은 열끼리 이어 붙입니다. 빈 셀은 앞 행 값을 씁니다.
   기준 사례 결과 예: | | 수동 급지 슬롯 (DCP-T530DW/DCP-T535DW/DCP-T536DW/DCP-T730DW/DCP-T735DW) | 최대 용지 용량 | 최대 1매 |
4. 합친 표는 앞 쪽 위치에 두고, 그 표가 차지하는 쪽 범위를 기록합니다(블록의 쪽 범위는 바뀌지 않음). 표 앞뒤의 각주와 일반 텍스트 순서는 유지합니다.
5. 규칙에 맞지 않으면 합치지 않고 지금처럼 둡니다. 애매한 경우는 합치지 않는 쪽을 택합니다.

[검증]
- 기준 사례(잉크젯 PDF 459→460)가 위 예시처럼 한 행으로 합쳐졌는지 해당 블록 text를 출력해 확인합니다.
- blocks_e2.jsonl과 blocks_e2m.jsonl을 블록 단위로 비교해, 바뀐 블록 목록과 바뀐 이유(합친 표 수)를 적습니다. 바뀌지 않아야 할 블록(쪽을 넘지 않는 블록)은 text가 바이트 단위로 같아야 합니다.
- 같은 명령을 두 번 실행해 결과가 같은지(SHA-256) 확인합니다.
- check_parse.py로 blocks_e2m.jsonl을 점검합니다(블록 수, 태그, 쪽 범위 오류 0).
- tests/test_jb.py에 합치기 규칙 단위 테스트를 추가하고 unittest로 실행합니다(합치는 경우 1, 합치지 않는 경우 2 이상).

[완료 기준] 결과 요약에 합친 표 수(문서별), 기준 사례 출력, 바뀐 블록 목록, 결정성 확인 결과를 적어 주세요.
```

### 쪽 넘김 - Step 3. 2단계: 합친 행을 한 청크에 두기

실행 한도: 긴 작업

```text
pipelines/jb/chunk.py가 Step 2의 합친 표를 쪽 경계에서 다시 자르지 않도록 고쳐 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 기존 chunks.jsonl, chunks_Dp.jsonl, chunks_B.jsonl은 덮어쓰지 않습니다.

[입력] 표 원본으로 blocks_e2m.jsonl을 받을 수 있게 합니다(지금 blocks_e2.jsonl을 받는 자리에 --tables-blocks 같은 옵션). 기본값은 지금 그대로 blocks_e2.jsonl입니다.

[처리]
1. 합친 표의 한 행(record)은 쪽을 넘어도 한 청크에 둡니다. 그 청크의 pdf_page_start/pdf_page_end는 행이 걸친 쪽 범위로 기록합니다.
2. 행이 토큰 예산을 넘어 나눠야 하면 지금의 D′ 규칙(이어지는 조각에 행 머리 칸 다시 채우기, "•" 항목 경계로 자르기)을 그대로 씁니다. 쪽 경계는 자르는 이유가 되지 않습니다.
3. 부모 B 청크(table_row)도 같은 규칙으로, 쪽을 넘는 행을 한 부모에 둡니다.
4. chunk_id 규칙(문서#p시작쪽#순번)은 유지합니다.

[출력]
- python -m pipelines.jb.chunk --strategy Dp --tables-blocks pipelines/jb/artifacts/blocks_e2m.jsonl --out pipelines/jb/artifacts/chunks_Dpm.jsonl
- 같은 입력으로 부모 B: chunks_Bm.jsonl
(옵션 이름은 구현에 맞게 정하되 README에 적어 주세요.)

[검증]
- 기준 사례: "수동 급지 슬롯 … DCP-T730DW/DCP-T735DW … 최대 1매"가 작은 청크 하나와 부모 하나에 함께 들어 있는지 출력합니다.
- check_chunks.py chunks_Bm.jsonl chunks_Dpm.jsonl: 스키마, 토큰 한도, 부모와 태그·쪽 일치 오류 0
- check_condition_split.py: D′ 대비 lost·group tail·char cut이 늘지 않았는지
- 결정성: 두 번 실행 SHA-256 같음
- 기존 chunks_Dp.jsonl과 비교해 바뀐 청크 수와 목록을 적습니다. 쪽을 넘는 표가 없는 블록의 청크는 같아야 합니다.

[완료 기준] 결과 요약에 위 검증 결과, 청크 수 변화(D′ → D′m, B → Bm), 기준 사례 출력을 적어 주세요.
```

### 쪽 넘김 - Step 4. 3·4단계: 인접 청크 보강과 프롬프트 보완

실행 한도: 짧은 작업

```text
1·2단계 수정과 별개로, 쪽 경계에서 끊긴 근거를 답변 단계에서 보완하는 안전장치를 넣어 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. 색인은 다시 만들지 않습니다.

[3단계: 인접 청크 보강] pipelines/jb/__init__.py
- 설정 DEFAULTS에 "neighbor": {"enabled": false, "max_added": 2}를 추가합니다(기본 꺼짐).
- 켜면, LLM에 넘길 상위 부모 5개 중 "쪽 첫머리에서 시작하는 이어짐 청크"가 있을 때 같은 블록의 바로 앞 부모(앞 쪽의 마지막 부모)를 그 부모 바로 앞에 붙여 LLM 근거로 넘깁니다.
  이어짐 판단: 첫 표 행의 첫 칸이 비었거나 표 머리를 반복함, 첫 셀이 닫는 괄호로 끝나는 모델 목록, 또는 앞 부모가 문장 중간으로 끝남(Step 1의 문단 규칙과 같게).
- 붙인 부모는 evidence 목록에도 넣되, evidence는 최대 5개를 지키고 원래 순위의 부모를 밀어내지 않도록 순서를 정합니다(원래 상위 부모 → 붙인 앞 부모 순서로 넣고 5개에서 자름). 어떻게 정했는지 주석에 적습니다.
- 검색 로그(retrieval.jsonl)에 붙인 부모 id와 이유를 기록합니다.

[4단계: 프롬프트 보완] pipelines/jb/generate.py
- 지시문에 다음을 추가합니다.
  ① 질문이 묻는 장치·기능이 근거상 그 모델에 없으면, 없다고 답하고 그 모델에 있는 대체 장치를 근거대로 안내한다.
  ② 표의 각주·주석이 어느 항목에 붙은 것인지 확인하고, 다른 항목의 각주를 질문 항목에 옮겨 쓰지 않는다.
  ③ 표 행의 괄호 안 모델 목록이 질문 모델을 포함하는지 확인한 뒤 그 행의 값을 쓴다.
- 지시문 변경은 옵션(예: DEFAULTS["prompt_version"])으로 전후를 고를 수 있게 합니다.

[검증]
- tests/test_jb.py에 이어짐 판단과 evidence 5개 제한 단위 테스트를 추가하고 unittest로 실행합니다.
- 기준 사례 질문 1개(eval/2026-11-23-day1-baseline.jsonl의 D1-05)를 neighbor on/off × prompt 전/후 4조합으로 main.py --question 대신 answer()를 직접 불러 확인합니다(외부 API 호출 4회). 질문 문장은 산출물에 옮기지 않고 id로만 적습니다.
- 공통 질문 eval/practice-questions.jsonl 10문항을 neighbor on + 새 프롬프트로 실행해, 형식 오류 0과 P95를 확인합니다.

[완료 기준] 결과 요약에 4조합의 답·근거 쪽, 붙인 부모가 생긴 문항 수(공통 10문항 중), P95, 테스트 결과를 적어 주세요.
```

### 쪽 넘김 - Step 5. 비교와 기본값 결정, 재빌드

실행 한도: 긴 작업

```text
Step 2~4의 변경을 같은 조건에서 비교하고 기본 구성을 정해 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 합니다. data/.indexes/jb/의 기존 색인을 다시 만드는 것은 사람이 허락한 경우에만 합니다(허락이 없으면 비교까지만 하고 멈춤).

[비교] pipelines/jb/artifacts/compare_retrieval.py와 answer() 직접 호출로, 질문셋 eval/dev-questions.jsonl, pipelines/jb/artifacts/jb_questions.jsonl, pipelines/jb/artifacts/jb_eval.jsonl에 대해:
| 구성 | 청크 | 인접 보강 | 프롬프트 |
| 현재 | chunks_Dp + chunks_B | off | 전 |
| A | chunks_Dpm + chunks_Bm | off | 전 |
| B | chunks_Dp + chunks_B | on | 후 |
| C | chunks_Dpm + chunks_Bm | on | 후 |
- 검색 지표(필터 on): Hit@1, Hit@5, MRR, Evidence@5. 검색 지표는 임베딩만 쓰므로 비용이 작습니다.
- 답변 지표: 확장셋과 DEV셋은 answer()로 실행해 거절 혼동표(답 있음/없음 × 거절/응답)와 P95를 냅니다. 생성 호출 비용이 드니 구성 C와 현재만 먼저 돌리고, 차이가 애매하면 A·B를 추가합니다.
- Step 1에서 찾은 "영향받는 평가 문항"은 문항별 첫 적중 순위와 근거 쪽을 따로 표로 적습니다.
- 청크가 바뀌면 거절 임계값(rrf_top1 0.0261)을 stage3_step5_threshold.py로 다시 확인합니다.

[판정 규칙] (jb-stage3-retrieval-tasks.md 3절과 같음)
주 지표는 확장셋 필터 on MRR@10. 0.02 안의 차이는 단순한 쪽(현재 구성)을 택하되, 기준 사례처럼 쪽 넘김 문항이 고쳐졌고 다른 문항이 나빠지지 않았으면 새 구성을 택할 수 있습니다. 부당 거절이 늘면 채택하지 않습니다.

[채택 시 (사람 허락 후)]
- parse.py·chunk.py·__init__.py의 기본값을 채택 구성으로 바꾸고, chunks.jsonl·chunks_B.jsonl을 새로 만듭니다.
- python main.py --pipeline jb --build로 색인을 다시 만들고 새 index_run_id를 적습니다.
- pipelines/jb/artifacts/preflight_check.py로 공통 10문항 형식 검사를 통과하는지 확인합니다.
- README의 기본 구성 설명을 갱신합니다.

[완료 기준] pipelines/jb/artifacts/page_split_summary.md에 4구성 비교표(검색·답변), 쪽 넘김 문항표, 임계값 재확인 결과, 채택 구성과 이유, (재빌드했다면) 새 index_run_id와 preflight 결과를 적어 주세요.
```

### 쪽 넘김 - Step 6. 완료 검토

실행 한도: 짧은 작업

```text
쪽 넘김 보완 작업(docs/jb-page-continuation-tasks.md Step 1~5)이 완료 기준대로 끝났는지 검토하고, 결과를 pipelines/jb/artifacts/page_split_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다. 재실행 결과는 pipelines/jb/artifacts/review_page_split/ 아래에 씁니다.

[확인]
- 기준 사례(잉크젯 PDF 459→460)가 블록·작은 청크·부모 청크에서 한 행으로 이어지는지, D1-05에 대한 답이 "다용도 용지함 없음, 수동 급지 슬롯 1매" 취지인지
- parse·chunk 결정성(두 번 실행 SHA-256), 쪽을 넘지 않는 블록·청크가 바뀌지 않았는지
- check_parse.py, check_chunks.py, check_condition_split.py 오류 0
- page_split_summary.md의 수치가 재실행 결과와 일치하는지
- evidence 5개 제한, 형식 오류 0, tests/ unittest 통과
- 변경 파일이 pipelines/jb/와 tests/test_jb.py 안에만 있는지(git status, git diff --stat main), 비공개 문항 문장이 산출물 md에 옮겨지지 않았는지
- (재빌드했다면) 새 index_run_id와 README 기본 구성 설명이 일치하는지

[보고서 형식] 요약(Step별 판정: 완료 / 부분 완료 / 미완료 / 사람 작업 대기), Step별 상세, 발견한 문제(중요/보통/사소), 사람이 할 일(커밋, 제출 서버 재시작과 Preflight 재실행 등)
```

## 5. 사람이 할 일 (Step 5 이후)

- [ ] 결과를 확인하고 커밋·push, main PR
- [ ] 색인을 다시 만들었다면 8001 제출 서버를 재시작하고 Preflight를 다시 실행 (index_run_id가 바뀜)
- [ ] `docs/submissions.md`에 바뀐 구성과 index_run_id 기록
