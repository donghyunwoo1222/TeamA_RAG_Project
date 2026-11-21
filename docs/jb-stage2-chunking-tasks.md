# jb 파이프라인 2단계: 청킹

2026-11-21 · 브랜치 `jb/pipeline-dev` · 선행 문서 `docs/jb-stage1-parser-tasks.md`, `pipelines/jb/artifacts/stage1_summary.md`

2단계의 목표는 1단계의 `blocks.jsonl`(892블록)을 검색에 맞는 크기의 청크로 바꾸는 것입니다. 청킹 전략 A·B·D를 같은 검색기와 질문셋으로 비교해 하나를 고르고, 그 결과를 `chunks.jsonl`로 고정합니다. 검색 구성 A/B/C(Vector·Hybrid·Re-ranking)와 헷갈리지 않도록 이 문서의 전략은 ‘청킹 A/B/D’라고 부릅니다.

## 1. 출발점 (1단계에서 넘어온 것)

| 항목 | 상태 | 2단계에 주는 의미 |
| --- | --- | --- |
| 블록 검색 대 쪽 검색 | Hit@1 0.333 대 0.444, MRR 0.520 대 0.578 (필터 on, 답 있는 9문항) | 블록 단위가 쪽 단위보다 약함. 긴 블록에서 점수가 희석되는 것으로 추정. **1순위 과제** |
| 긴 블록 | 4,000자 초과 16개, 2,000자 초과 36개 (최대 11,035자) | 설정표·기능표·사양·오류 메시지 표. 표 행·소제목 단위로 나눠야 함 |
| 짧은 블록 | 70자 미만 26개 | 대부분 하위 절 목록만 있는 개요 쪽. 합치거나 색인에서 뺌 |
| 놓치는 질문 | Q03(MP 용지 걸림, 블록 4위), Q05(인쇄 속도, 3위), Q06(ADF 50매, 모든 변형 10위 밖) | 청킹 효과를 볼 대표 질문 |
| 표 | e2(`find_tables` → Markdown 표)로 118블록에 표가 들어감. 실행 약 537초. 잉크젯 사양 `s0314`의 셀 일부가 표 밖으로 빠짐 | 표 블록은 `blocks_e2.jsonl`의 텍스트를 가져와 행 단위로 자름(파서 재실행 불필요) |
| `headings` | 블록마다 소제목 목록이 있으나 잡음이 있음(모델 그룹 소제목이 두 줄로 나뉨, “중요·참고” 라벨, 그림 속 글자) | 분할 경계로 쓰기 전에 정리 필요 |
| 질문셋 | 공통 10문항(답 있음 9) + 사양·설정 임시 12문항 | 1문항이 Hit@1을 0.111씩 바꿈. 전략 차이를 가리기에는 작음 |
| 기타 | `import fitz` 2곳, 그림 번호 줄 80줄(23블록) 남음 | 2단계 시작 전에 정리 |

## 2. 범위

### 포함

1. 1단계 잔여 정리: `fitz` 제거, `headings` 잡음 정리, 남은 그림 번호 줄 제거
2. 미니 평가셋 확장: 공통 10문항 + 임시 12문항 + 신규 문항으로 30문항 안팎
3. 청크 스키마와 청킹 모듈(`pipelines/jb/chunk.py`): `blocks.jsonl` → `chunks_{전략}.jsonl`
4. 청킹 A(절 그대로), B(구조 분할), D(작은 청크 + 부모 확장) 구현
5. 청크 검증 스크립트와 비교 하네스. 검색기는 jb TF-IDF와 BM25(kiwipiepy) 두 가지로 고정
6. 비교 결과로 기본 전략 확정, `chunks.jsonl` 생성, `stage2_summary.md` 작성

### 제외 (3단계 이후)

| 항목 | 넘기는 단계 | 이유 |
| --- | --- | --- |
| 임베딩·Vector DB(Supabase pgvector, Chroma) | 3단계 검색 | WorkPlace 작업 안에서는 외부 API와 설치가 막혀 있을 수 있음. 청킹 비교는 로컬 검색기로 충분하고, 상위 2개 전략만 3단계 첫 작업에서 임베딩으로 다시 확인 |
| Hybrid(RRF)·Re-ranking | 3단계 | 검색 구성 A/B/C 비교는 청크가 고정된 뒤에 함 |
| `main.py`, `pipelines/jb/__init__.py`의 `build_index`·`answer` 변경 | 3단계 | 2단계는 산출물(`chunks.jsonl`)까지만 만듦. jb 실행 경로에 연결하는 일은 검색기와 함께 바꿈 |
| LLM 답변 생성·프롬프트, API | 4단계 | — |
| 파서 축(A~E) 재비교 | 하지 않음 | 1단계에서 확정. 파서 수정은 Step 0의 잔여 정리만 |

### 2단계 완료 기준

- `pipelines/jb/artifacts/chunks.jsonl`이 있고, 모든 청크가 3절의 스키마를 따르며 2,048토큰을 넘지 않습니다.
- 청크의 `applicable_models`·쪽 범위가 부모 블록과 어긋난 건이 0입니다(모델 그룹 분할로 좁혀진 경우만 예외).
- 필터 on, 공통 질문셋에서 **Hit@1이 쪽 기준선(0.444) 이상**이고, 확장 질문셋에서도 쪽 기준선보다 낫습니다.
- A·B·D 비교표와 기본 전략 선택 근거가 `stage2_summary.md`에 있습니다.
- 상위 2개 전략의 청크 파일이 남아 있어 3단계에서 바로 바꿔 끼울 수 있습니다.

## 3. 청크 스키마

```json
{"chunk_id": "MAN-LASER-CVL2508#p622#01", "strategy": "B",
 "document_id": "MAN-LASER-CVL2508", "document_type": "manual",
 "source_url": "https://support.brother.com/...", "version": "KOR 버전 0", "dataset_version": "BROTHER10-PUBLIC-v1",
 "block_id": "MAN-LASER-CVL2508#s0441", "parent_chunk_id": null,
 "section_path": ["부록", "사양", "일반 사양"], "title": "일반 사양",
 "pdf_page_start": 622, "pdf_page_end": 622, "printed_page_start": 615,
 "applicable_models": ["HL-L2464DW", "..."], "raw_models": ["..."], "model_source": "related_models",
 "split_method": "table_row", "part_index": 1, "part_count": 6,
 "text": "LLM에 넘길 본문", "embed_text": "[MAN-LASER-CVL2508 > 부록 > 사양 > 일반 사양]\n본문",
 "tokens": 412, "related_sections": ["..."]}
```

- `chunk_id`: `{document_id}#p{pdf_page_start}#{nn}`. nn은 같은 시작 쪽 안에서 문서 순서대로 01부터 붙입니다. 같은 입력이면 다시 만들어도 같은 ID가 나와야 합니다.
- `split_method`: `whole`(절 그대로) / `merged`(짧은 블록을 합침) / `heading` / `step` / `table_row` / `error_row` / `paragraph` / `small`(청킹 D).
- `embed_text`: 절 경로 머리말(E1) + 본문. 임베딩·BM25에는 이것을, LLM에는 `text`를 씁니다. 모델 코드는 머리말에 넣지 않습니다.
- `tokens`: tiktoken `cl100k_base`로 잽니다. 설치돼 있지 않으면 `글자 수 × 0.71`로 근사하고 그 사실을 출력에 적습니다.
- `source_url`·`version`·`collected_at`은 문서 단위 상수입니다. `data/sources.csv`가 있으면 거기서 읽고, 없으면 `chunk.py` 상단 상수로 둡니다.
- 청킹 D의 작은 청크는 `parent_chunk_id`에 부모(청킹 B의 청크) ID를 담습니다.

## 4. 청킹 전략

| 전략 | 방식 | 확인할 점 |
| --- | --- | --- |
| A. 절 그대로 | 블록 1개 = 청크 1개. 2,048토큰을 넘는 블록만 문단 경계로 자름. 짧은 블록 처리는 B와 같게 | 가장 단순한 대조군. 쪽 기준선과의 차이 |
| B. 구조 분할 | 800토큰 이하 블록은 그대로. 넘으면 ① 소제목(`headings`) → ② 번호 단계 묶음 → ③ 표 행 묶음 → ④ 문단 순으로 자름. 조각마다 절 제목·표 머리행을 다시 붙임. 자를 때만 10~15% 겹침 | 긴 블록 16개의 점수 희석이 풀리는지, Q03·Q05·Q06 순위 |
| D. 작은 청크 + 부모 확장 | B의 청크를 다시 300토큰 안팎으로 잘게 나눠 검색하고, 답변용으로는 부모(B 청크)를 넘김 | 사양값·설정 항목처럼 좁은 질문의 Hit@1. 근거 입력 토큰 증가 폭 |

공통 규칙:
- 짧은 블록(70자 미만): 하위 절 목록만 있는 개요 쪽은 색인에서 빼고 `chunks_excluded.jsonl`에 기록합니다. 내용이 있으면 같은 `applicable_models`를 가진 바로 다음 블록에 합칩니다(`merged`). 모델 태그가 다른 블록끼리는 합치지 않습니다.
- 표 블록: 설정·기능표와 사양은 `blocks_e2.jsonl`의 Markdown 표를 씁니다. 설정표는 “메뉴 > [ ]” 최상위 메뉴마다, 사양표는 행 묶음마다 자르고 머리행을 반복합니다. 오류 메시지 표는 “오류 메시지 / 원인 / 조치” 한 행을 한 청크(`error_row`)로 만듭니다.
- 본문 속 괄호 모델 조건(예: “(MFC-T930DW)”)과 범위 밖 모델 코드는 지우지 않습니다. 값과 조건은 같은 조각에 둡니다.
- 모델 그룹 소제목으로 이미 나뉜 블록(`-g1`, `-g2`)은 그 태그를 그대로 물려줍니다.

## 5. 비교 방법

- **검색기 고정:** jb TF-IDF(1단계와 같음)와 BM25(rank_bm25 + kiwipiepy 명사·어간·영문·숫자 토큰, 모델 코드는 한 토큰으로 보존) 두 가지. 둘 다 `embed_text`를 색인합니다.
- **모델 필터:** on을 기본으로 하고, off는 참고로만 냅니다.
- **기준선:** 쪽 단위(`pages.json.gz`)와 1단계 `blocks.jsonl`.
- **적중 판정:** gold의 document_id가 같고 gold pdf_page가 청크의 쪽 범위 안이면 적중. 청킹 D는 작은 청크 기준으로 판정합니다.
- **지표:** Hit@1, Hit@5, MRR@10, Model@5, 청크 수, 토큰 중앙값·p90·최대, 상위 5개 근거 입력 토큰(D는 부모 기준), Q03·Q05·Q06 순위, 답 없는 질문의 1위 점수.
- **결정 기준:** 확장 질문셋 필터 on의 MRR을 먼저 보고, 차이가 0.02 안이면 단순한 쪽(A → B → D 순)을 고릅니다. 근거 입력 토큰이 2배 넘게 늘면 감점 요인으로 봅니다.

## 6. Step별 작업 목록

### 실행 전 준비 (사람)

- `.venv`에 `kiwipiepy`, `rank_bm25`, `tiktoken`을 미리 설치하고 `pipelines/jb/requirements.txt`에 추가합니다. WorkPlace 작업 안에서는 설치할 수 없습니다.
- 1단계 커밋하지 않은 변경(`parse.py`, `table_samples.py`, `README.md`)을 먼저 커밋합니다.
- Step 0과 Step 1은 동시에 돌려도 됩니다. Step 2 이후는 순서대로 실행합니다.

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 0 | 1단계 잔여 정리 | 짧은 작업 | 없음 | `parse.py`·`check_parse.py` 수정, 새 `blocks.jsonl` |
| 1 | 미니 평가셋 확장 | 짧은 작업 | 없음 | `artifacts/jb_eval.jsonl` (30문항 안팎) |
| 2 | 청크 스키마·청킹 A·청크 검증 | 짧은 작업 | 0 | `chunk.py`, `chunks_A.jsonl`, `check_chunks.py` |
| 3 | 청크 비교 하네스 (TF-IDF + BM25) | 짧은 작업 | 1, 2 | `compare_chunks.py`, `compare_chunks.md` |
| 4 | 청킹 B 구조 분할 | 긴 작업 | 3 | `chunks_B.jsonl`, `chunk_samples.md` |
| 5 | 청킹 D 작은 청크 + 부모 확장 | 짧은 작업 | 4 | `chunks_D.jsonl` |
| 6 | 2단계 결론과 기본값 고정 | 짧은 작업 | 5 | `chunks.jsonl`, `stage2_summary.md` |
| 7 | 2단계 완료 검토 | 긴 작업 | 6 | `stage2_review.md` |

### Step 0. 1단계 잔여 정리

실행 한도: 짧은 작업

```text
1단계에서 남은 파서 문제를 정리하고 blocks.jsonl을 다시 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py와 pipelines/jb/__init__.py는 바꾸지 않습니다. 실행은 .\.venv\Scripts\python.exe를 사용합니다. 참고: pipelines/jb/artifacts/stage1_summary.md 3절, stage1_review.md 3절.

[할 일]
1. import fitz 제거: pipelines/jb/parse.py(pypdf 추출기 안)와 pipelines/jb/artifacts/check_parse.py의 fitz를 import pymupdf / pymupdf.open으로 바꿉니다. 바꾼 뒤 --extractor pypdf 결과가 기존 blocks_a1.jsonl과 같은지 비교합니다.
2. headings 정리(pymupdf_blocks 추출기):
   - 끝이 "/"로 끝난 모델 그룹 소제목 줄은 다음 줄과 이어 붙여 하나로 만듭니다.
   - "중요", "참고", "경고", "주의" 같은 알림 라벨만 있는 줄은 headings에서 뺍니다(본문에는 둡니다).
   - 한글이 없고 3글자 이하이거나 숫자·공백만 있는 그림 속 글자("a", "2 1", "0 1 2 3 4", "ABCDEFGH")는 headings에서 뺍니다.
3. 남은 그림 번호 줄: 숫자 하나만 있는 줄이 바로 앞 줄의 "(1)" 같은 그림 번호 참조와 짝을 이루면 지웁니다. 사양표 각주 번호("첫 복사본 출력 시간 1")는 지우지 않도록 사양 절(s0314, s0441)은 결과를 직접 확인합니다.
4. README의 check_final.txt 예시를 실제로 만드는 파일명과 맞춥니다.

[실행]
- 기본 옵션으로 blocks.jsonl을 다시 만들고, 이전 파일은 artifacts/blocks_stage1.jsonl로 남깁니다.
- check_parse.py로 두 파일을 비교하고, compare_parse.py로 jb_questions.jsonl 필터 on 지표가 이전(0.333 / 0.778 / 0.520)보다 나빠지지 않았는지 확인합니다.

[완료 기준] 블록 수·block_id·applicable_models가 이전과 같고(텍스트와 headings만 바뀜), 바뀐 블록 수와 headings 정리 전후 개수, 남은 숫자 줄 수를 결과 요약에 적어 주세요.
```

### Step 1. 미니 평가셋 확장

실행 한도: 짧은 작업

```text
청킹 비교에 쓸 미니 평가셋 pipelines/jb/artifacts/jb_eval.jsonl을 만들어 주세요. 수정은 pipelines/jb/ 안에서만 합니다. PDF는 data/MAN-INKJET-CVT830.pdf, data/MAN-LASER-CVL2508.pdf를 pymupdf로 읽습니다.

[구성] 30문항 안팎
- jb_questions.jsonl 10문항을 그대로 포함합니다(id 유지).
- e_axis_spec_questions.jsonl 12문항을 포함하되, gold 쪽에 answer_hint 핵심어가 실제로 있는지 다시 확인합니다. E04의 두 번째 gold(39쪽)처럼 맞지 않으면 고치고, 메뉴 경로형 E10~E12도 쪽 원문으로 확인합니다.
- 신규 8~10문항: 오류·문제 해결 3(오류 메시지 표에서), 유사 모델 구분 3(같은 기능이 일부 모델에만 있는 경우), 답 없음 2(가격·출시일 등 설명서에 없는 것), 긴 절 중간에 답이 있는 사용법 2.
- 최종 비율이 비공개 평가 구성(사양 25 / 사용법·오류 25 / 유사 모델 20 / 복합 조건 20 / 답 없음 10)에서 크게 벗어나지 않게 맞춥니다.

[형식] jb_questions.jsonl과 같습니다.
{"id":"N01","question":"...","type":"troubleshooting","models":["MFC-L2885DW"],"gold":[{"document_id":"MAN-LASER-CVL2508","pdf_page":0}],"answer_hint":"정답 요지 한 줄","answerable":true}

[주의] 질문은 실제 사용자가 쓰는 자연스러운 한국어로 쓰고 설명서 문장을 베끼지 않습니다. 이 파일은 artifacts/* 규칙으로 Git에서 무시됩니다.
[완료 기준] 유형별 개수표, 문항마다 gold 쪽을 다시 확인한 결과(쪽 원문에서 찾은 핵심어)를 결과 요약에 적어 주세요.
```

### Step 2. 청크 스키마·청킹 A·청크 검증

실행 한도: 짧은 작업

```text
pipelines/jb/chunk.py를 새로 만들어 blocks.jsonl을 청크로 바꾸고, 청크 검증 스크립트를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 스키마·전략·공통 규칙은 docs/jb-stage2-chunking-tasks.md 3·4절을 따릅니다.

[chunk.py]
- CLI: --blocks (기본 artifacts/blocks.jsonl), --tables-from (기본 artifacts/blocks_e2.jsonl, 표가 든 블록의 text를 여기서 가져옴), --strategy (A만 이번에 구현, B·D는 자리만), --max-tokens 2048, --target-tokens 800, --out
- 예: python -m pipelines.jb.chunk --strategy A --out pipelines/jb/artifacts/chunks_A.jsonl
- 청킹 A: 블록 1개 = 청크 1개(split_method whole). 2,048토큰을 넘으면 문단 경계로 자르고 각 조각 앞에 절 제목을 붙입니다(paragraph).
- 짧은 블록 처리(merged / 제외), 절 경로 머리말(embed_text), chunk_id 규칙, 토큰 계산을 공통 함수로 만들어 B·D가 재사용하게 합니다.
- 제외한 블록은 chunks_A_excluded.jsonl에 사유와 함께 씁니다.

[pipelines/jb/artifacts/check_chunks.py]
- 문서별 청크 수, split_method별 개수, 토큰 중앙값·p90·최대, 2,048토큰 초과 수, 50토큰 미만 수
- chunk_id 중복, 필드 누락, 쪽 범위가 부모 블록 밖인 청크, applicable_models가 부모 블록과 다른 청크(모델 그룹 분할 외), 빈 태그·대상 모델 10개 밖 코드
- 부모 블록 중 어떤 청크에도 들어가지 않은 블록(제외 목록 외) 수, 블록 text 대비 청크 text 글자 수 보존율
- 파일 2개를 주면 나란히 비교
- 두 번 실행해 chunk_id와 text가 같은지(결정성) 확인하는 --determinism 옵션

[완료 기준] chunks_A.jsonl과 check 리포트(artifacts/check_chunks_A.txt)를 만들고, 오류 항목이 0인지와 제외·병합한 블록 목록을 결과 요약에 적어 주세요.
```

### Step 3. 청크 비교 하네스 (TF-IDF + BM25)

실행 한도: 짧은 작업

```text
청크 파일을 같은 조건에서 비교하는 pipelines/jb/artifacts/compare_chunks.py를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py·pipelines/jb/__init__.py의 동작은 바꾸지 않습니다. 1단계 compare_parse.py의 TF-IDF 구현과 지표 코드를 재사용합니다.

[옵션]
--chunks chunks_*.jsonl(여러 개, blocks.jsonl도 받음), --questions (기본 artifacts/jb_eval.jsonl, jb_questions.jsonl도 지원), --retriever tfidf bm25, --model-filter on off, --baseline-pages (쪽 기준선 포함), --out

[검색기]
- tfidf: 1단계와 같은 terms·가중치·저소음 질의 확장
- bm25: rank_bm25 BM25Okapi + kiwipiepy. 명사(NN*)·동사/형용사 어간·영문·숫자(SL, SN)만 씁니다. 모델 코드는 정규식으로 먼저 뽑아 한 토큰으로 넣습니다. kiwipiepy가 없으면 bm25는 건너뛰고 그 사실을 출력합니다.
- 둘 다 청크의 embed_text를 색인합니다. 모델 필터 on이면 질문 모델이 applicable_models에 있는 청크만 씁니다.

[지표] docs/jb-stage2-chunking-tasks.md 5절의 지표 전부. 청크에 parent_chunk_id가 있으면 근거 입력 토큰은 상위 5개의 부모를 중복 없이 더해 계산합니다.
[출력] 요약표, 유형별 표, Q03·Q05·Q06 순위표, 질문별 1위 청크 표를 표준 출력과 artifacts/compare_chunks.md에 씁니다.

[완료 기준] 쪽 기준선·blocks.jsonl·chunks_A.jsonl을 tfidf/bm25 × 필터 on/off로, jb_questions.jsonl과 jb_eval.jsonl 두 질문셋에서 비교한 표를 결과 요약에 넣어 주세요. 쪽 기준선 TF-IDF 수치가 1단계(0.444 / 0.778 / 0.578)와 같은지 확인합니다.
```

### Step 4. 청킹 B 구조 분할

실행 한도: 긴 작업

```text
pipelines/jb/chunk.py에 --strategy B를 구현하고 비교해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 규칙은 docs/jb-stage2-chunking-tasks.md 4절을 따릅니다.

[분할 규칙] 800토큰 이하 블록은 그대로 두고, 넘는 블록만 아래 순서로 자릅니다. 한 단계로 800토큰 아래가 되면 거기서 멈춥니다.
1. heading: 블록의 headings 목록을 경계로 자릅니다. 조각마다 "절 제목 > 소제목"을 첫 줄로 붙입니다.
2. step: 번호 단계("1.", "2." / "a.", "b.")가 이어지는 구간은 단계 중간에서 자르지 않고 묶음 단위로 자릅니다. 단계 앞 모델 조건("(DCP-T830DW/…)")은 그 단계와 함께 둡니다.
3. table_row / error_row: Markdown 표는 행 묶음으로 자르고 머리행을 조각마다 반복합니다. 설정·기능표는 최상위 메뉴 단위로, 오류 메시지 표는 한 행 = 한 청크로 자릅니다.
4. paragraph: 그래도 크면 문단 경계로 자르고 10~15% 겹칩니다.
- 사양표 값과 앞뒤 괄호 모델 조건은 같은 조각에 둡니다.
- 대상: 특히 stage1_summary.md 4절의 4,000자 초과 16블록(레이저 s0429·s0430·s0431·s0433·s0441·s0348-g1/g2, 잉크젯 s0230-g1/g2·s0314·s0304·s0306·s0257 등).
- 선택: 잉크젯 s0314에서 표 밖으로 빠진 셀 줄("전원 Off …", "크기" 값)을 가장 가까운 행에 붙이는 규칙을 시도하고, 효과가 없거나 위험하면 그대로 둡니다.

[실행]
1. chunks_B.jsonl을 만들고 check_chunks.py로 점검합니다(chunks_A.jsonl과 비교 포함).
2. 긴 블록 3개(사양 1, 설정표 1, 오류 메시지 1)의 분할 결과를 artifacts/chunk_samples.md에 나란히 적습니다.
3. compare_chunks.py로 쪽 기준선·blocks·A·B를 비교합니다(두 질문셋, tfidf/bm25, 필터 on 중심).

[완료 기준] 지표표, Q03·Q05·Q06 순위 변화, split_method별 개수, 2,048토큰 초과 0을 결과 요약에 적고, A 대비 B의 이득이 어디서 나왔는지 질문 단위로 설명해 주세요.
```

### Step 5. 청킹 D 작은 청크 + 부모 확장

실행 한도: 짧은 작업

```text
pipelines/jb/chunk.py에 --strategy D를 구현하고 비교해 주세요. 수정은 pipelines/jb/ 안에서만 합니다.

[규칙]
- 부모는 청킹 B의 청크입니다. 부모가 400토큰 이하이면 그대로 작은 청크 1개가 됩니다.
- 넘으면 300토큰 안팎으로 자릅니다. 경계는 B와 같은 우선순위(단계 묶음 → 표 행 → 문장)를 쓰고, 표 조각에는 머리행을 반복합니다.
- 작은 청크의 split_method는 small, parent_chunk_id는 부모 B 청크의 chunk_id입니다. 메타데이터(모델·쪽·절 경로)는 부모에서 물려받되 쪽 범위는 작은 청크가 실제로 걸친 쪽으로 좁힙니다.
- 출력 chunks_D.jsonl에는 작은 청크만 넣고, 부모는 chunks_B.jsonl에서 찾습니다.

[실행] check_chunks.py 점검, compare_chunks.py로 A·B·D 비교(두 질문셋, tfidf/bm25, 필터 on). 근거 입력 토큰은 부모 기준으로 계산합니다.
[완료 기준] A·B·D 지표표, 사양·설정 질문에서의 차이, 근거 입력 토큰 비교를 결과 요약에 적어 주세요.
```

### Step 6. 2단계 결론과 기본값 고정

실행 한도: 짧은 작업

```text
청킹 비교 결과로 기본 전략을 정하고 2단계 결론을 정리해 주세요. 수정은 pipelines/jb/ 안에서만 합니다.

[할 일]
1. compare_chunks.md의 결과로 기본 전략을 고릅니다. 결정 기준은 docs/jb-stage2-chunking-tasks.md 5절입니다.
2. chunk.py의 기본 --strategy를 그 전략으로 바꾸고, 결과를 artifacts/chunks.jsonl로 씁니다. 상위 2개 전략의 chunks_*.jsonl은 지우지 않습니다.
3. 머리말(E1) 효과를 한 번 확인합니다: 기본 전략에서 embed_text 대신 text만 색인했을 때와 비교하고, 검색 결과가 한 절에 몰리는지 봅니다.
4. pipelines/jb/README.md에 청킹 명령과 산출물을 추가합니다.
5. pipelines/jb/artifacts/stage2_summary.md를 씁니다.
   - 전략별 지표표(두 질문셋, tfidf/bm25, 필터 on/off)와 구조 지표(청크 수, 토큰 분포)
   - 기본 전략과 이유, 2단계 완료 기준(문서 2절) 충족 여부
   - 남은 문제(놓치는 질문, 표 분할 실패, 너무 짧거나 긴 청크)
   - 3단계(검색)로 넘길 사항: 임베딩으로 다시 확인할 상위 2개 전략, BM25 토큰화 설정, 청크를 jb build_index에 연결할 때 필요한 필드

[완료 기준] chunks.jsonl, stage2_summary.md, README 갱신. 옵션 없이 chunk.py를 실행한 결과가 chunks.jsonl과 같은지 확인해 결과 요약에 적어 주세요.
```

### Step 7. 2단계 완료 검토

실행 한도: 긴 작업

```text
docs/jb-stage2-chunking-tasks.md의 Step 0~6이 완료 기준대로 끝났는지 검토하고 결과를 pipelines/jb/artifacts/stage2_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다. 재실행 결과와 검토용 스크립트는 pipelines/jb/artifacts/review2/ 아래에 씁니다. 형식과 판정 기준(완료 / 부분 완료 / 미완료 / 사람 작업 대기, 문제는 중요 / 보통 / 사소)은 docs/jb-stage1-review-task.md와 같습니다.

[확인 항목]
- 공통: 바뀐 파일이 pipelines/jb/ 안에만 있는지, main.py·__init__.py 변경 없음, fitz 잔존 0, requirements.txt에 kiwipiepy·rank_bm25·tiktoken
- Step 0: 블록 수·block_id·태그가 1단계와 같고 compare_parse 지표가 나빠지지 않았는지
- Step 1: jb_eval.jsonl 문항 수·유형 비율, gold 쪽 원문 대조(표본 10개 이상)
- Step 2~5: chunk.py 결정성(두 번 실행 비교), check_chunks.py 오류 0, 2,048토큰 초과 0, 태그·쪽이 부모와 맞는지, 분할 표본 5개를 PDF와 대조(모델 조건과 값이 같은 조각에 있는지)
- Step 3: 쪽 기준선 TF-IDF 수치가 1단계와 같은지, 적중 판정 코드
- Step 6: 기본 옵션 결과 = chunks.jsonl, summary 수치 = compare_chunks.md, 2단계 완료 기준 충족 여부
- 저장소와 보안: 청크·평가셋 등 PDF 내용이 든 산출물이 Git 무시 대상인지, 올려야 할 스크립트(chunk.py, check_chunks.py, compare_chunks.py)가 추적되는지 pipelines/jb/.gitignore 예외와 비교, 비밀값·절대 경로 0
- 통합: main.py --pipeline jb --build와 --question이 1단계처럼 동작하는지, tests/ 실행

[완료 기준] stage2_review.md에 Step별 판정 표, "중요" 문제 목록, 3단계로 넘길 사항이 있어야 합니다.
```

## 7. 일정

| 시점 | Step | 비고 |
| --- | --- | --- |
| 11/21(토) 저녁 | 준비, Step 0·1(동시), Step 2 | 패키지 설치와 1단계 커밋 먼저 |
| 11/22(일) 오전 | Step 3·4 | Step 4가 가장 오래 걸림 |
| 11/22(일) 오후 | Step 5·6 | 기본 전략 확정 |
| 11/22(일) 저녁 | Step 7, 3단계(검색·jb 연결) 시작 | 11/23 첫 제출에는 3단계의 Hybrid 연결이 필요 |

`artifacts/` 아래 새 스크립트(`check_chunks.py`, `compare_chunks.py`)는 `pipelines/jb/.gitignore`에 예외 줄을 추가해야 Git에 올라갑니다. `stage1_review.md`처럼 `stage2_review.md`도 올릴지는 Step 7 뒤에 정합니다. `chunk.py`는 `pipelines/jb/` 바로 아래라 예외가 필요 없습니다.
