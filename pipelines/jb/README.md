# jb 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개와 공용 질문 파일은 [팀 README](../../README.md)에 나온 위치에 둡니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/jb/requirements.txt
& $ragPython main.py --pipeline jb --build
& $ragPython main.py --pipeline jb --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline jb --eval data/questions.jsonl
```

- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- Q01은 키 없이 실행됩니다. API를 추가할 때는 `.env.example`을 같은 폴더의 `.env`로 복사하고 필요한 키만 입력하세요. 파이프라인에서 해당 파일을 읽는 코드를 추가하면 됩니다.
- 절 단위 파싱(1단계 최종 기본값): `& $ragPython -m pipelines.jb.parse` → `artifacts/blocks.jsonl` (모델 태그가 없어 제외된 절은 `blocks_excluded.jsonl`에 기록). 기본 조합은 `--extractor pymupdf_blocks --models c1 --clean d2 --tables e1`이고, 블록마다 `headings`(굵은·큰 글씨 소제목) 목록이 붙습니다. "/"로 끝난 소제목 줄은 다음 줄과 합치고, 알림 라벨(중요·참고·경고·주의)과 그림 속 글자·숫자는 목록에서 뺍니다(본문에는 남김). 정리 전 결과는 `artifacts/blocks_stage1.jsonl`입니다. 근거는 `artifacts/stage1_summary.md`에 있습니다.
- 이전 기준선 재현: `& $ragPython -m pipelines.jb.parse --extractor pymupdf --out pipelines/jb/artifacts/blocks_base.jsonl`. 추출·정제 변형은 `--extractor pypdf`(텍스트만 pypdf), `--clean d1`(줄 병합·그림 번호 제거 없음)입니다.
- 블록 점검: `& $ragPython pipelines/jb/artifacts/check_parse.py pipelines/jb/artifacts/blocks_stage1.jsonl pipelines/jb/artifacts/blocks.jsonl --out pipelines/jb/artifacts/check_stage1_vs_final.txt` (headings 정리 전 `blocks_stage1.jsonl`과 현재 `blocks.jsonl`을 나란히 비교. 파일 하나만 주면 단일 리포트, `--make-tag-review`로 `tag_review.csv` 생성, 정답이 있으면 태깅 정확도도 출력)
- 파서 비교: `& $ragPython pipelines/jb/artifacts/compare_parse.py --blocks pipelines/jb/artifacts/blocks.jsonl --questions pipelines/jb/artifacts/jb_questions.jsonl --model-filter on off` (jb TF-IDF 검색기를 고정하고 쪽 단위 기준선과 블록 변형을 비교, 결과는 `artifacts/compare_results.md`)
- 표 처리 변형: `& $ragPython -m pipelines.jb.parse --tables e2 --out pipelines/jb/artifacts/blocks_e2.jsonl` (pymupdf `find_tables()` → Markdown 표). `--tables e3`는 표가 없는 설정·기능·사양 쪽을 pdfplumber(괘선 기준)로 다시 시도하며, pdfplumber가 없으면 아무것도 쓰지 않고 종료합니다. 표 검출은 쪽당 0.5~1초라 `--table-workers`(기본 min(8, CPU 수)) 프로세스로 나눠 돌립니다(실행 5~10분). e1/e2 예시는 `& $ragPython pipelines/jb/artifacts/table_samples.py --variant pipelines/jb/artifacts/blocks_e2.jsonl`로 `artifacts/table_samples.md`에 씁니다(기준은 `blocks.jsonl`).
- 청킹(2단계 기본값): `& $ragPython -m pipelines.jb.chunk` → `artifacts/chunks.jsonl`(청킹 D, 제외 블록은 `chunks_excluded.jsonl`). D는 검색용 작은 청크(300토큰 안팎, 최대 400)이고, 답변에 넘길 부모 청크는 `parent_chunk_id`로 `artifacts/chunks_B.jsonl`에서 찾습니다. 그래서 `chunks.jsonl`을 쓰려면 `chunks_B.jsonl`도 같은 입력으로 만들어 두어야 합니다. 토큰은 tiktoken `cl100k_base`(없으면 `글자 수 × 0.71` 근사)로 셉니다. 근사로 세면 분할과 `chunk_id`가 달라지므로 두 파일은 같은 환경에서 만듭니다. 근거는 `artifacts/stage2_summary.md`에 있습니다.
  - 전략별 파일: `--strategy A`(절 그대로) / `B`(구조 분할) / `D`를 주면 `artifacts/chunks_{A,B,D}.jsonl`에 씁니다. 3단계에서 비교할 상위 2개는 `chunks_D.jsonl`(= `chunks.jsonl`)과 `chunks_B.jsonl`입니다.
  - `--strategy Dp`(D′): D와 같은 부모(B 청크)를 쓰되, 표 조각의 이어지는 행에 행 머리 칸을 다시 채우고, 조각 끝 모델 그룹 줄을 다음 조각으로 넘기고, 예산을 넘는 표 행은 "•" 항목 경계로 자릅니다(`artifacts/chunks_Dp.jsonl`). 기본값은 여전히 D입니다.
  - 청크 점검: `& $ragPython pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks.jsonl --out pipelines/jb/artifacts/check_chunks.txt` (스키마, 2,048토큰 초과, 부모 블록과 태그·쪽 일치 여부를 봅니다. 파일 2개를 주면 나란히 비교하고, `--determinism`을 주면 두 번 다시 만들어 비교합니다)
  - 청킹 비교: `& $ragPython pipelines/jb/artifacts/compare_chunks.py --baseline-pages --chunks pipelines/jb/artifacts/blocks.jsonl pipelines/jb/artifacts/chunks_A.jsonl pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks_D.jsonl --questions pipelines/jb/artifacts/jb_questions.jsonl pipelines/jb/artifacts/jb_eval.jsonl` (TF-IDF와 BM25(kiwipiepy)를 각각 필터 on/off로 돌리고, 결과를 `artifacts/compare_chunks.md`에 씁니다)
  - 머리말(E1) 효과와 상위 5개 몰림: `& $ragPython pipelines/jb/artifacts/compare_e1.py pipelines/jb/artifacts pipelines/jb/artifacts/compare_e1.md`
  - 모델 조건 분리 점검: `& $ragPython pipelines/jb/artifacts/check_condition_split.py pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks.jsonl` (조건만 있는 칸·줄이 청크 끝에 남은 경우와, 첫 칸이 빈 이어지는 행으로 시작해 행 머리의 모델 조건을 잃은 청크를 셉니다)
  - 분할 예시: `& $ragPython pipelines/jb/artifacts/chunk_samples.py` → `artifacts/chunk_samples.md`(긴 블록 3개의 A·B 분할을 나란히)
  - 근사 토큰(`글자 수 × 0.71`)으로 만든 이전 청크·비교·점검 파일은 `artifacts/stage2_approx/`에, 일회성 보조 스크립트는 `artifacts/stage2_scratch/`에 있습니다.
- 검색 인덱스는 `data/.indexes/jb/`에 저장됩니다. 로컬 실험 결과는 이 폴더의 `artifacts/`에 두세요.
