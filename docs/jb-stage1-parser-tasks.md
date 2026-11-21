# jb 파이프라인 1단계: 파서와 모델 태깅

2026-11-20 · 브랜치 `jb/pipeline-dev`

1단계의 목표는 PDF를 절 단위 블록으로 나누고, 블록마다 정확한 적용 모델과 PDF 쪽을 붙인 `blocks.jsonl`을 만드는 것입니다. 검색과 답변이 모두 이 결과 위에서 돌아가므로, 여러 방식을 시험해 보고 가장 나은 조합을 고릅니다.

## 1. 작업 방식

| 순서 | 작업 | 결과물 |
| --- | --- | --- |
| 1 | 텍스트 추출기 구현: 쪽마다 텍스트와 pdf_page 기록 | `pipelines/jb/parse.py` |
| 2 | 절 나누기: "Home >" 경로를 경계로 쪽을 절로 묶고, 제목·경로는 PDF 목차에서 가져옴 | section_path, title, 시작·끝 pdf_page |
| 3 | 정제: Home 경로 줄, 쪽번호 줄, "관련 정보" 목록을 본문에서 분리 | 본문 텍스트, related_sections |
| 4 | 모델 태깅: 문서 기본값 5개 → "관련 모델:" 줄 → 모델 그룹 소제목 순으로 좁힘. 범위 밖 모델은 raw_models에만 보관 | applicable_models, raw_models |
| 5 | 검증: 수치와 표본을 자동 점검 | `artifacts/check_parse.py` 리포트 |
| 6 | 변형 비교: 같은 검색기로 변형별 검색 품질 측정 | 변형별 점수표 |

블록 형태:

```json
{"block_id": "MAN-INKJET-CVT830#s0123", "document_id": "MAN-INKJET-CVT830",
 "section_path": ["일반 정보", "제품 설정", "저소음 모드"], "title": "인쇄 소음 감소",
 "pdf_page_start": 425, "pdf_page_end": 425, "printed_page_start": 419,
 "applicable_models": ["DCP-T530DW", "DCP-T730DW"], "raw_models": ["DCP-T530DW", "DCP-T535DW", "DCP-T730DW"],
 "model_source": "group_heading", "text": "...", "related_sections": ["..."]}
```

`model_source`(default / related_models / group_heading)에는 태그를 어디서 얻었는지 남깁니다. 모델을 잘못 태깅했을 때 원인을 바로 추적하기 위해서입니다.

## 2. 시도할 방식

축마다 기본안을 하나 정하고 대안 1~2개만 비교합니다. 굵게 표시한 것이 기본안입니다.

| 축 | 변형 | 내용 |
| --- | --- | --- |
| A. 텍스트 추출 | A1 pypdf | 팀 공통 기준선. 추가 설치 없음 |
|  | **A2 pymupdf** | 빠르고 한글 추출 정상, 줄 순서 안정 |
|  | A3 pymupdf 블록·글꼴 정보 | 글자 크기·굵기로 제목·소제목·그림 번호 구분 |
| B. 절 나누기 | **B1 "Home >" 경로 + 목차 제목** | 경로가 있는 쪽: 잉크젯 311, 레이저 437 |
|  | B2 목차만 | 경로 없는 쪽도 처리 |
|  | B3 쪽 단위 | 현재 방식, 대조군 |
| C. 모델 태깅 | **C1 기본값 → 관련 모델 줄 → 모델 그룹 소제목 분할** | 모델별 절차가 다른 절을 나눔 |
|  | C2 C1에서 그룹 소제목 분할 제외 | 분할 효과 확인용 |
|  | C3 C1 + 상위 절 상속 | 하위 절에 관련 모델 줄이 없으면 상위 절 태그 상속 |
| D. 정제 | D1 최소 정제 | 경로 줄·쪽번호 줄·관련 정보 분리만 |
|  | **D2 D1 + 줄 병합·그림 번호 제거** | 단어 중간 줄바꿈(예: "서/비스") 병합 |
| E. 표 처리 | **E1 일반 텍스트(1차 기본)** | 열이 한 줄씩 섞임 |
|  | E2 pymupdf find_tables → Markdown 표 | 행·열 유지 |
|  | E3 E2 + 실패 쪽만 pdfplumber 보완 | 사양·설정표 대상 |

공통 원칙: 사양표 안의 괄호 조건(예: "(MFC-T930DW)")은 태그로 만들지 않고 본문에 둡니다. 어느 값이 어느 모델 것인지는 답변 단계에서 LLM이 읽습니다.

## 3. 비교 방법

변형마다 `artifacts/blocks_{변형}.jsonl`을 만들고, 현재 jb의 TF-IDF 검색을 블록 단위로 붙여 같은 질문으로 비교합니다. 검색기를 고정해야 파서의 차이만 보입니다.

- **자동 점검:** 블록 수, pdf_page 누락, "관련 모델:" 줄 검출 수(잉크젯 126·레이저 226과 대조), 대상 모델이 없어 제외된 절 수
- **태깅 정확도:** 대표 절 25개 안팎을 사람이 PDF와 대조해 정답을 적고 비교
- **검색 품질:** 개인 확인용 질문 18개로 Hit@1·Hit@5·MRR, 상위 5개 중 질문 모델과 맞는 블록 비율

진행 순서: 기본안(A2·B1·C1·D2·E1)을 끝까지 만든 뒤 쪽 단위 기준선보다 나은지 확인합니다. 그다음 C축 → E축 → A·D축 순으로 하나씩 바꿔 봅니다.

## 4. JB WorkPlace 작업 목록

### 실행 전 준비

- `pymupdf`를 `.venv`에 미리 설치합니다. JB WorkPlace 작업 안에서는 인터넷이 막혀 있어 설치할 수 없습니다. 설치한 뒤 `pipelines/jb/requirements.txt`에 추가합니다.
- JB WorkPlace에서 [다시 스캔]으로 브랜치가 `jb/pipeline-dev`로 보이는지 확인합니다.
- 작업 1→2→4는 순서대로 실행합니다. 작업 3은 PDF만 있으면 되므로 작업 1과 동시에 돌려도 됩니다. 작업 5~7은 작업 4 이후 순서대로 실행합니다.
- `tag_review.csv`의 정답 칸은 사람이 채웁니다. 작업 2 이후, 작업 5 이전에 채우면 작업 5에서 태깅 정확도까지 계산됩니다.

| 작업 | 제목 | 실행 한도 | 선행 작업 |
| --- | --- | --- | --- |
| 1 | 기본안 파서 구현 | 긴 작업 | 없음 |
| 2 | 파서 검증 스크립트와 태깅 점검표 | 짧은 작업 | 1 |
| 3 | 개인 확인용 질문셋 | 짧은 작업 | 없음 |
| 4 | 파서 비교 하네스 | 짧은 작업 | 1, 3 |
| 5 | 모델 태깅 변형 비교 (C축) | 짧은 작업 | 2, 4 |
| 6 | 표 처리 변형 비교 (E축) | 긴 작업 | 5 |
| 7 | 추출 도구와 정제 수준 비교 (A·D축) + 1단계 결론 | 짧은 작업 | 6 |

### 작업 1. 기본안 파서 구현

실행 한도: 긴 작업

```text
pipelines/jb/parse.py를 새로 만들어 PDF 2개를 절 단위 블록으로 나누고 pipelines/jb/artifacts/blocks_base.jsonl로 저장해 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py와 다른 파이프라인 폴더는 건드리지 마세요. 실행은 .\.venv\Scripts\python.exe를 사용하고, PDF 읽기는 pymupdf를 씁니다(`import pymupdf`. `fitz` 이름은 사용 중단 예정이므로 쓰지 않습니다).

[입력]
- data/MAN-INKJET-CVT830.pdf (466쪽, 인쇄 쪽번호 = PDF 쪽 − 6)
  대상 모델: DCP-T530DW, DCP-T730DW, DCP-T830DW, DCP-T835DW, MFC-T930DW
  범위 밖: DCP-T535DW, DCP-T536DW, DCP-T735DW, MFC-T935DW
- data/MAN-LASER-CVL2508.pdf (633쪽, 인쇄 쪽번호 = PDF 쪽 − 7)
  대상 모델: HL-L2464DW, DCP-L2605DW, DCP-L2640DW, MFC-L2805DW, MFC-L2885DW
  범위 밖: HL-L2480DW, DCP-L2680DW, MFC-L2800DW, MFC-L2820DW, MFC-L2880DW, MFC-L2880DWXL, MFC-L2920DW
- 참고: docs/rag-indexing-design.md의 0·4·5번 섹션, Data Source/reference/large_sections.md 앞부분의 "관리 방법"

[처리 규칙]
1. 쪽마다 텍스트와 pdf_page(1부터)를 기록합니다.
2. 줄이 "Home >"로 시작하면 새 절입니다. 경로는 여러 줄로 감길 수 있으므로 제목과 section_path는 PDF 목차(get_toc)에서 가져옵니다.
3. 본문에서 Home 경로 줄과 끝의 쪽번호 줄을 제거합니다. "관련 정보" 이후의 링크 목록은 related_sections로 분리합니다.
4. 모델 태깅
   - 기본값은 그 문서의 대상 모델 5개입니다.
   - "관련 모델:" 줄이 있으면 그 목록으로 바꿉니다. 줄 끝이 "/"이면 다음 줄과 이어서 읽습니다.
   - ">>"로 시작하고 모델 코드가 들어 있는 소제목(모델 그룹)이 있으면 그 지점에서 절을 나누고 모델을 좁힙니다. 모델 코드가 없는 ">>" 줄은 주제 소제목이므로 나누지 않습니다.
   - 범위 밖 모델은 applicable_models에서 빼고 raw_models에만 남깁니다. 대상 모델이 하나도 남지 않은 절은 블록으로 내지 않고 제외 목록에 기록합니다.
   - 본문 속 괄호 모델 조건(예: "(MFC-T930DW)")은 태그로 만들지 않고 본문에 둡니다.
5. 정제: 단어 중간에서 끊긴 줄을 합치고, 숫자만 있는 그림 번호 줄을 제거합니다. NFC 정규화를 적용합니다.
6. 표는 일반 텍스트 그대로 둡니다.

[출력 블록 필드]
block_id(예: MAN-INKJET-CVT830#s0123), document_id, section_path(배열), title, pdf_page_start, pdf_page_end, printed_page_start, applicable_models, raw_models, model_source(default / related_models / group_heading), text, related_sections

[나중 비교를 위한 옵션]
이후 작업에서 변형을 추가할 수 있게 CLI 옵션을 미리 만들어 두세요. 이번에는 괄호 안의 기본값만 구현합니다.
--extractor (pymupdf), --models (c1), --clean (d2), --tables (e1), --out
예: python -m pipelines.jb.parse --out pipelines/jb/artifacts/blocks_base.jsonl

[완료 기준]
- 실행 후 문서별 블록 수, 제외된 절 수, model_source별 개수를 출력합니다.
- 참고 수치와 비교합니다. "Home >" 경로가 있는 쪽은 잉크젯 311·레이저 437, "관련 모델:" 줄이 있는 쪽은 126·226, 절은 대략 316·443개입니다.
- 잉크젯 PDF 425쪽 부근의 저소음 모드 절이 모델 그룹별로 나뉘었는지 확인해 결과에 적어 주세요.
```

### 작업 2. 파서 검증 스크립트와 태깅 점검표

실행 한도: 짧은 작업

```text
pipelines/jb/artifacts/check_parse.py를 만들어 blocks_*.jsonl 파일의 품질을 자동 점검해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 실행은 .\.venv\Scripts\python.exe를 사용합니다.

[자동 점검 항목]
- 문서별 블록 수, pdf_page_start가 비어 있는 블록 수, 텍스트가 50토큰(대략 70자) 미만인 블록 수
- applicable_models가 비어 있거나 대상 모델 10개 밖의 코드가 들어간 블록 수
- model_source별 개수, "관련 모델:" 줄 검출 쪽 수(참고값: 잉크젯 126, 레이저 226)
- 가장 긴 블록 10개(제목·글자 수)
- 인자로 받은 파일 2개를 나란히 비교하는 기능(예: blocks_base.jsonl과 blocks_c2.jsonl)

[태깅 점검표]
pipelines/jb/artifacts/tag_review.csv를 만들어 주세요. 사람이 PDF와 대조해 정답을 적는 표입니다. 아래 절을 포함해 25개 안팎을 뽑습니다.
- 모델 그룹 소제목으로 나뉜 절 전부
- 범위 밖 모델과 같은 그룹으로 묶였던 절(예: MFC-L2800DW/MFC-L2805DW)
- 나머지는 문서별로 고르게 무작위
열: block_id, document_id, pdf_page_start, title, applicable_models(파서 결과), correct_models(빈칸), note(빈칸)

[완료 기준]
blocks_base.jsonl에 대해 실행한 리포트를 pipelines/jb/artifacts/check_base.txt로 저장하고, 이상해 보이는 항목을 결과 요약에 적어 주세요.
```

### 작업 3. 개인 확인용 질문셋

실행 한도: 짧은 작업

```text
jb 파서를 비교하는 데 쓸 확인용 질문 18개를 만들어 pipelines/jb/artifacts/jb_questions.jsonl로 저장해 주세요. PDF 내용을 직접 읽어 정답 위치를 확인한 질문만 만듭니다. 수정은 pipelines/jb/ 안에서만 합니다.

[입력] data/MAN-INKJET-CVT830.pdf, data/MAN-LASER-CVL2508.pdf (pymupdf로 읽기)
[대상 모델] 잉크젯 DCP-T530DW, DCP-T730DW, DCP-T830DW, DCP-T835DW, MFC-T930DW / 레이저 HL-L2464DW, DCP-L2605DW, DCP-L2640DW, MFC-L2805DW, MFC-L2885DW

[구성]
- 모델마다 절차가 다른 사용법 질문 4개(예: 저소음 모드, 무선 설정)
- 사양표 값 질문 4개(소비 전력, 용지함 용량 등)
- 비슷한 모델을 구분해야 하는 질문 4개(같은 기능이 일부 모델에만 있는 경우 등)
- 모델 2개가 함께 나오는 비교 질문 2개
- 오류·문제 해결 질문 2개
- 설명서에 답이 없는 질문 2개(예: 가격, 출시일)

[한 줄 형식]
{"id":"JB01","question":"...","type":"model_procedure","models":["DCP-T530DW"],"gold":[{"document_id":"MAN-INKJET-CVT830","pdf_page":425}],"answer_hint":"정답 요지 한 줄","answerable":true}
답이 없는 질문은 gold를 []로, answerable을 false로 둡니다.

[주의] 질문은 실제 사용자가 묻는 자연스러운 한국어로 쓰고, 설명서 문장을 그대로 베끼지 마세요. 정답 쪽은 PDF 1부터 세는 번호입니다.
[완료 기준] 18줄 파일과 함께, 각 질문의 근거 쪽을 다시 확인한 결과를 요약에 적어 주세요.
```

### 작업 4. 파서 비교 하네스

실행 한도: 짧은 작업

```text
파서 변형별 검색 품질을 같은 조건에서 재는 pipelines/jb/artifacts/compare_parse.py를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 합니다. main.py와 pipelines/jb/__init__.py의 동작은 바꾸지 않습니다.

[방식]
- 검색기는 고정합니다. pipelines/jb/__init__.py에 있는 TF-IDF 검색 방식(terms 함수 등)을 재사용하거나 같은 방식으로 구현하되, 쪽 대신 블록 단위로 색인합니다.
- 질문에서 대상 모델 코드를 뽑는 옵션을 둡니다. 켜면 그 모델이 applicable_models에 있는 블록만 검색합니다.
- 기준선: 현재 jb 방식처럼 쪽 단위로 색인한 결과도 함께 냅니다.

[입력] --blocks blocks_*.jsonl(여러 개), --questions pipelines/jb/artifacts/jb_questions.jsonl, --model-filter on/off
[지표] 질문별·전체 Hit@1, Hit@5(gold의 document_id와 pdf_page가 검색 블록의 쪽 범위에 들어가면 적중), MRR, 상위 5개 중 질문 모델과 맞는 블록 비율, 답이 없는 질문의 1위 점수
[출력] 변형별 요약표를 표준 출력과 pipelines/jb/artifacts/compare_results.md에 씁니다.

[완료 기준] 쪽 단위 기준선과 blocks_base.jsonl을 모델 필터 on/off로 비교한 표를 결과 요약에 넣어 주세요.
```

### 작업 5. 모델 태깅 변형 비교 (C축)

실행 한도: 짧은 작업

```text
pipelines/jb/parse.py의 --models 옵션에 변형 두 개를 추가하고 비교해 주세요. 수정은 pipelines/jb/ 안에서만 합니다.

- c2: c1에서 모델 그룹 소제목(">>" + 모델 코드) 분할을 뺍니다. "관련 모델:" 줄 태그만 씁니다.
- c3: c1에 상위 절 상속을 더합니다. "관련 모델:" 줄이 없는 하위 절은 기본값 5개 대신 같은 목차 경로상 가장 가까운 상위 절의 태그를 이어받습니다.

[실행]
1. blocks_c2.jsonl, blocks_c3.jsonl을 생성합니다.
2. check_parse.py로 blocks_base.jsonl(c1)과 각각 비교합니다.
3. compare_parse.py로 c1·c2·c3를 모델 필터 on에서 비교합니다.
4. tag_review.csv의 correct_models가 채워져 있으면 변형별 태깅 정확도도 계산합니다.

[완료 기준] 세 변형의 지표표와 태그가 달라진 대표 절 5개를 결과 요약에 적고, 기본값으로 어떤 변형이 나은지 근거와 함께 제안해 주세요.
```

### 작업 6. 표 처리 변형 비교 (E축)

실행 한도: 긴 작업

```text
pipelines/jb/parse.py의 --tables 옵션에 변형 두 개를 추가하고 비교해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 모델 태깅은 작업 5에서 더 나았던 변형을 쓰고, 정해지지 않았으면 c1을 씁니다.

- e2: pymupdf의 page.find_tables()로 표를 검출해 행과 열을 살린 Markdown 표로 바꾸고, 그 영역의 일반 텍스트는 본문에서 뺍니다. 머리행이 있으면 유지합니다.
- e3: e2와 같되, 표가 검출되지 않았는데 표처럼 보이는 쪽(설정 테이블·기능 테이블·사양 절)은 pdfplumber로 다시 시도합니다. pdfplumber가 설치되어 있지 않으면 e3는 건너뛰고 그 사실을 적어 주세요.

참고: 표가 많은 큰 절의 목록과 특징은 Data Source/reference/large_sections.md에 있습니다(L01~L26, L23·L25는 대상 모델이 없어 제외).

[실행]
1. blocks_e2.jsonl(·blocks_e3.jsonl)을 생성합니다.
2. 사양·설정 절 3개를 골라 e1과 e2의 텍스트를 나란히 비교한 예시를 pipelines/jb/artifacts/table_samples.md에 씁니다.
3. compare_parse.py로 e1·e2·e3를 비교합니다(특히 사양표 값 질문).

[완료 기준] 지표표, 표 검출 성공·실패 사례, 기본값 제안을 결과 요약에 적어 주세요.
```

### 작업 7. 추출 도구와 정제 수준 비교 (A·D축) + 1단계 결론

실행 한도: 짧은 작업

```text
pipelines/jb/parse.py에 추출·정제 변형을 추가하고 비교한 뒤 1단계 결론을 정리해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 모델 태깅과 표 처리는 앞선 비교에서 나았던 값을 씁니다(compare_results.md 참고).

- --extractor pypdf: 텍스트 추출만 pypdf로 바꿉니다(이미 설치됨). 목차는 pymupdf를 그대로 씁니다.
- --extractor pymupdf_blocks: pymupdf의 get_text("dict")에서 글자 크기와 굵기를 읽어 제목·소제목·그림 번호를 구분하고, 그 정보로 소제목 검출과 그림 번호 제거를 보강합니다.
- --clean d1: 정제를 최소화합니다(경로 줄·쪽번호 줄·관련 정보 분리만, 줄 병합·그림 번호 제거 없음).

[실행]
1. 변형별 blocks 파일을 생성하고 check_parse.py와 compare_parse.py로 비교합니다.
2. pipelines/jb/artifacts/stage1_summary.md에 아래를 정리합니다.
   - 모든 변형의 지표표
   - 최종 기본 조합과 그 이유
   - 남은 문제(잘못 태깅된 절, 표 추출 실패 등)
   - 2단계(청킹)로 넘길 사항
3. 최종 조합을 parse.py의 기본 옵션으로 바꾸고, 그 결과를 pipelines/jb/artifacts/blocks.jsonl로 저장합니다.
```
