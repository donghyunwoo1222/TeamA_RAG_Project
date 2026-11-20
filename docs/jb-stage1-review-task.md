# jb 파이프라인 1단계 완료 검토

2026-11-20 · 브랜치 `jb/pipeline-dev` · 기준 문서 `docs/jb-stage1-parser-tasks.md`

1단계 작업 1~7이 지시서대로 끝났는지 확인하는 JB WorkPlace 작업입니다. 이 작업은 검토만 합니다. 산출물을 고치지 않고, 무엇이 끝났고 무엇이 남았는지 보고서로 남깁니다. 고칠 점은 보고서를 본 뒤 별도 작업으로 진행합니다.

## 실행 전 준비

- `tag_review.csv`의 `correct_models` 칸을 채워 두면 태깅 정확도까지 검토합니다. 비어 있으면 그 항목은 "사람 작업 대기"로 표시됩니다.
- 파서를 여러 번 다시 실행하므로 긴 작업으로 돌립니다.

| 제목 | 실행 한도 | 선행 작업 |
| --- | --- | --- |
| 1단계 완료 검토 | 긴 작업 | 작업 1~7 |

## 지시사항

```text
docs/jb-stage1-parser-tasks.md의 작업 1~7이 완료 기준대로 끝났는지 검토하고, 결과를 pipelines/jb/artifacts/stage1_review.md에 정리해 주세요.

[원칙]
- 검토만 합니다. parse.py, check_parse.py, compare_parse.py, jb_questions.jsonl, tag_review.csv 등 기존 산출물은 고치지 마세요. 문제가 있으면 보고서에 적습니다.
- 새로 만들 수 있는 파일은 보고서(stage1_review.md)와, 필요하면 검토용 임시 출력(pipelines/jb/artifacts/review/ 아래)뿐입니다. 재실행 결과는 기존 파일을 덮어쓰지 않도록 review/ 아래에 씁니다.
- main.py와 다른 파이프라인 폴더(pipelines/sa, pipelines/dh)는 읽기만 합니다.
- 실행은 .\.venv\Scripts\python.exe를 사용합니다.
- 결과 판정은 완료 / 부분 완료 / 미완료 / 사람 작업 대기 중 하나로 합니다. 판정마다 근거(실행한 명령, 수치, 파일 위치)를 붙입니다.

[0. 공통 환경]
- git branch로 현재 브랜치가 jb/pipeline-dev인지 확인합니다.
- git status와 git diff --stat main으로 바뀐 파일이 pipelines/jb/ 안에만 있는지 확인합니다. main.py, pipelines/__init__.py, 다른 파이프라인 폴더에 변경이 있으면 보고합니다.
- data/MAN-INKJET-CVT830.pdf, data/MAN-LASER-CVL2508.pdf의 SHA-256이 아래와 같은지 확인합니다.
  MAN-INKJET-CVT830: 8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287
  MAN-LASER-CVL2508: b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280
- python --version이 3.14인지, import pymupdf가 되는지, pipelines/jb/requirements.txt에 pymupdf가 있는지 확인합니다. 코드에 "import fitz"가 남아 있지 않은지 검색합니다.

[작업 1. 기본안 파서]
- python -m pipelines.jb.parse --help로 --extractor, --models, --clean, --tables, --out 옵션이 있는지 확인합니다.
- 기본 옵션으로 pipelines/jb/artifacts/review/blocks_base_rerun.jsonl을 다시 만들고, 기존 blocks_base.jsonl과 블록 수·block_id·text가 같은지 비교합니다(결과가 매번 같은지 확인). 실행 시간도 적습니다.
- 모든 블록에 필드 12개(block_id, document_id, section_path, title, pdf_page_start, pdf_page_end, printed_page_start, applicable_models, raw_models, model_source, text, related_sections)가 있는지, 형식이 맞는지 확인합니다.
- pdf_page_start ≤ pdf_page_end이고 범위가 문서 쪽수(잉크젯 466, 레이저 633) 안인지 확인합니다.
- printed_page_start가 잉크젯은 pdf_page_start − 6, 레이저는 pdf_page_start − 7인지 확인합니다.
- block_id가 중복되지 않는지 확인합니다.
- 문서별 블록 수, 제외된 절 수, model_source별 개수를 참고 수치(절 약 316·443, "Home >" 쪽 311·437, "관련 모델:" 쪽 126·226)와 비교합니다. 10% 넘게 다르면 이유를 추정해 적습니다.
- applicable_models에 대상 모델 10개 밖의 코드가 없는지, 잉크젯 블록에 레이저 모델이 섞이거나 그 반대인 경우가 없는지 확인합니다.
- 범위 밖 모델(DCP-T535DW, DCP-T536DW, DCP-T735DW, MFC-T935DW, HL-L2480DW, DCP-L2680DW, MFC-L2800DW, MFC-L2820DW, MFC-L2880DW, MFC-L2880DWXL, MFC-L2920DW)은 raw_models에만 있는지 확인합니다.
- text에 "Home >"로 시작하는 줄, 숫자만 있는 쪽번호 줄, "관련 정보" 이후 링크 목록이 남아 있는 블록 수를 셉니다.
- text가 NFC 정규화되어 있는지 확인합니다.
- 잉크젯 PDF 425쪽 부근 저소음 모드 절이 모델 그룹별 블록으로 나뉘었는지, 각 블록의 applicable_models가 PDF 원문과 맞는지 pymupdf로 해당 쪽을 읽어 대조합니다.
- 본문 괄호 조건(예: "(MFC-T930DW)")만 있는 절이 그 때문에 태그가 좁혀지지 않았는지 사례 2개를 확인합니다.

[작업 2. 검증 스크립트와 태깅 점검표]
- check_parse.py가 blocks_base.jsonl에 대해 오류 없이 실행되는지, 두 파일 비교 기능이 동작하는지 확인합니다.
- check_base.txt가 있고, 지시서의 자동 점검 항목(블록 수, 쪽 누락, 짧은 블록, 모델 이상, model_source별 개수, "관련 모델:" 쪽 수, 가장 긴 블록 10개)이 모두 들어 있는지 확인합니다.
- tag_review.csv가 25행 안팎인지, 열 7개(block_id, document_id, pdf_page_start, title, applicable_models, correct_models, note)가 있는지, 모델 그룹으로 나뉜 절 전부와 범위 밖 모델과 묶였던 절(예: MFC-L2800DW/MFC-L2805DW)이 포함됐는지 확인합니다.
- tag_review.csv의 block_id가 현재 blocks_base.jsonl에 모두 있는지 확인합니다.
- correct_models가 채워져 있으면 applicable_models와의 일치율을 계산합니다. 비어 있으면 "사람 작업 대기"로 표시합니다.

[작업 3. 개인 확인용 질문셋]
- jb_questions.jsonl이 18줄이고 각 줄이 JSON으로 읽히며 필드(id, question, type, models, gold, answer_hint, answerable)가 모두 있는지 확인합니다.
- 유형별 개수가 지시서 구성(사용법 4, 사양값 4, 유사 모델 구분 4, 비교 2, 오류·문제 해결 2, 답 없음 2)과 맞는지 확인합니다.
- models의 코드가 대상 모델 10개 안에 있는지, 답 없는 질문 2개는 gold가 []이고 answerable이 false인지 확인합니다.
- gold의 document_id와 pdf_page가 유효한지 확인하고, 각 gold 쪽을 pymupdf로 읽어 answer_hint의 핵심어가 그 쪽에 실제로 있는지 대조합니다. 맞지 않는 질문은 목록으로 적습니다.
- 질문 문장이 설명서 문장을 그대로 베꼈는지(긴 구절이 PDF에 그대로 있는지) 확인합니다.

[작업 4. 비교 하네스]
- compare_parse.py가 --blocks(여러 개), --questions, --model-filter on/off 옵션으로 실행되는지 확인합니다.
- 쪽 단위 기준선과 blocks_base.jsonl을 모델 필터 on/off로 다시 실행해 compare_results.md의 수치와 같은지 확인합니다. 재실행 결과는 review/ 아래에 씁니다.
- 지표(Hit@1, Hit@5, MRR, 상위 5개 모델 일치 비율, 답 없는 질문의 1위 점수)가 모두 나오는지 확인합니다.
- 적중 판정이 "gold 쪽이 블록의 pdf_page_start~pdf_page_end 범위에 들어가는지"로 구현됐는지 코드를 읽어 확인합니다.
- 검색기가 pipelines/jb/__init__.py의 TF-IDF 방식과 같은지, main.py와 pipelines/jb/__init__.py의 동작을 바꾸지 않았는지 확인합니다.

[작업 5. C축]
- --models c2, c3가 구현되어 있고 blocks_c2.jsonl, blocks_c3.jsonl이 있는지 확인합니다.
- c2에 model_source가 group_heading인 블록이 없는지, c3에서 상속된 블록 수가 몇 개인지 확인합니다.
- c1·c2·c3 비교 수치가 compare_results.md에 있고, 기본값 제안과 근거가 결과에 남아 있는지 확인합니다.

[작업 6. E축]
- --tables e2(필요하면 e3)가 구현되어 있고 blocks_e2.jsonl(·blocks_e3.jsonl)이 있는지 확인합니다. pdfplumber가 없어 e3를 건너뛰었다면 그 사실이 기록돼 있는지 확인합니다.
- e2 블록에 Markdown 표가 들어간 블록 수를 세고, 표 영역의 일반 텍스트가 중복으로 남아 있지 않은지 표본 3개로 확인합니다.
- table_samples.md에 사양·설정 절 3개의 e1·e2 비교 예시가 있는지 확인합니다. table_samples.py가 artifacts/ 안의 스크립트라면 Git에서 무시되는지(git check-ignore) 함께 적습니다.
- e1·e2·e3 비교 수치(특히 사양값 질문)가 compare_results.md에 있는지 확인합니다.

[작업 7. A·D축과 1단계 결론]
- --extractor pypdf, --extractor pymupdf_blocks, --clean d1이 구현되어 있고 변형별 blocks 파일과 비교 수치가 있는지 확인합니다.
- stage1_summary.md에 모든 변형의 지표표, 최종 기본 조합과 이유, 남은 문제, 2단계로 넘길 사항이 모두 있는지 확인합니다.
- parse.py의 기본 옵션이 summary의 최종 조합과 같은지 확인하고, 옵션 없이 실행한 결과가 blocks.jsonl과 같은지 비교합니다.
- summary의 수치가 compare_results.md와 일치하는지 확인합니다.

[저장소와 보안]
- git status --ignored로 blocks*.jsonl, compare_results.md, check_base.txt 등 PDF 내용이 담긴 산출물이 Git 추적 대상이 아닌지 확인합니다. 원문 텍스트가 들어간 파일이 추적 대상이면 "중요"로 보고합니다.
- artifacts/ 안의 스크립트(check_parse.py, compare_parse.py, table_samples.py 등) 중 Git에 올려야 할 것이 무시되고 있지 않은지 git check-ignore로 확인합니다. pipelines/jb/.gitignore의 예외 목록과 비교합니다.
- Data Source/ 경로의 파일을 코드가 읽거나 복사하지 않는지 확인합니다(참고 문서로 읽는 것은 허용, 내용을 산출물에 옮기는 것은 불가).
- 코드와 산출물에 API 키, 토큰, 비밀번호, 절대 경로(C:\Users\...)가 들어 있지 않은지 검색합니다.

[통합 확인]
- python main.py --pipeline jb --build와 python main.py --pipeline jb --question "DCP-T730DW 저소음 모드 설정 방법"이 이전처럼 동작하는지 확인합니다.
- tests/ 폴더의 테스트를 실행해 결과를 적습니다(jb 변경으로 다른 테스트가 깨지지 않았는지).

[보고서 형식: pipelines/jb/artifacts/stage1_review.md]
1. 요약: 1단계 완료 여부 한 줄, 작업별 판정 표(작업, 판정, 근거 한 줄)
2. 작업별 상세: 확인 항목마다 결과·수치·근거
3. 발견한 문제: 중요 / 보통 / 사소로 나누고, 각 문제에 파일·위치·재현 방법·고칠 방향을 적습니다.
4. 사람이 할 일: tag_review.csv 채우기, PDF 대조가 필요한 항목 등
5. 다음 작업 제안: 문제를 고치는 후속 작업의 제목과 범위(실행 한도 포함)

[완료 기준]
stage1_review.md가 있고, 작업 0~7과 저장소·통합 확인 항목 모두에 판정과 근거가 있으며, 결과 요약에 작업별 판정 표와 "중요" 문제 목록을 적어 주세요.
```

## 판정 기준

| 판정 | 뜻 |
| --- | --- |
| 완료 | 결과물이 있고, 완료 기준의 모든 항목을 다시 실행해 확인함 |
| 부분 완료 | 결과물은 있으나 일부 항목이 빠졌거나 수치가 참고값과 크게 다름 |
| 미완료 | 결과물이 없거나 실행이 실패함 |
| 사람 작업 대기 | 사람이 채워야 하는 입력(tag_review.csv 정답 등)이 없어 확인할 수 없음 |

문제의 중요도는 다음처럼 나눕니다.

- **중요:** 답변 정확도나 규칙에 바로 영향. 예: 모델 태그 오류, pdf_page 오류, 원문 텍스트가 Git에 올라갈 위험, main.py 변경
- **보통:** 비교 결과의 신뢰도에 영향. 예: 재실행 결과가 달라짐, 지표 계산 방식 오류, 질문 gold 쪽 오류
- **사소:** 문서·출력 형식, 코드 정리
