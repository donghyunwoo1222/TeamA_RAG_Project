# jb 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개는 [팀 README](../../README.md)에 나온 위치에 둡니다. 팀 연습 질문은 저장소의 `eval/practice-questions.jsonl`을 사용합니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/jb/requirements.txt
& $ragPython main.py --pipeline jb --build
& $ragPython main.py --pipeline jb --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline jb --eval eval/practice-questions.jsonl
```

- 최신 기본색인은 매뉴얼 D′ 청크에 검토된 QSG 단계 청크를 합친 `Dp_qsg`이며, QSG supplement는 비활성화되어 있습니다. QSG 소스 PDF 해시를 검증한 뒤 기존 `text-embedding-3-small` 캐시를 재사용하고, 없으면 임베딩합니다. 기본 빌드 명령은 그대로 `python main.py --pipeline jb --build`입니다.
- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- API 키는 저장소 루트의 `.env`에 넣습니다(`embed.load_env()`가 읽음, Git 무시 대상). 키 이름은 아래 "3단계 > 필요한 것"을 보세요.
- 테스트: pytest가 없으므로 `& $ragPython -m unittest tests.test_jb`로 실행합니다.
- 절 단위 파싱(1단계 최종 기본값): `& $ragPython -m pipelines.jb.parse` → `artifacts/blocks.jsonl` (모델 태그가 없어 제외된 절은 `blocks_excluded.jsonl`에 기록). 기본 조합은 `--extractor pymupdf_blocks --models c1 --clean d2 --tables e1`이고, 블록마다 `headings`(굵은·큰 글씨 소제목) 목록이 붙습니다. "/"로 끝난 소제목 줄은 다음 줄과 합치고, 알림 라벨(중요·참고·경고·주의)과 그림 속 글자·숫자는 목록에서 뺍니다(본문에는 남김). 정리 전 결과는 `artifacts/blocks_stage1.jsonl`입니다. 근거는 `artifacts/stage1_summary.md`에 있습니다.
- 이전 기준선 재현: `& $ragPython -m pipelines.jb.parse --extractor pymupdf --out pipelines/jb/artifacts/blocks_base.jsonl`. 추출·정제 변형은 `--extractor pypdf`(텍스트만 pypdf), `--clean d1`(줄 병합·그림 번호 제거 없음)입니다.
- 블록 점검: `& $ragPython pipelines/jb/artifacts/check_parse.py pipelines/jb/artifacts/blocks_stage1.jsonl pipelines/jb/artifacts/blocks.jsonl --out pipelines/jb/artifacts/check_stage1_vs_final.txt` (headings 정리 전 `blocks_stage1.jsonl`과 현재 `blocks.jsonl`을 나란히 비교. 파일 하나만 주면 단일 리포트, `--make-tag-review`로 `tag_review.csv` 생성, 정답이 있으면 태깅 정확도도 출력)
- 파서 비교: `& $ragPython pipelines/jb/artifacts/compare_parse.py --blocks pipelines/jb/artifacts/blocks.jsonl --questions pipelines/jb/artifacts/jb_questions.jsonl --model-filter on off` (jb TF-IDF 검색기를 고정하고 쪽 단위 기준선과 블록 변형을 비교, 결과는 `artifacts/compare_results.md`)
- 표 처리 변형: `& $ragPython -m pipelines.jb.parse --tables e2 --out pipelines/jb/artifacts/blocks_e2.jsonl` (pymupdf `find_tables()` → Markdown 표). `--tables e3`는 표가 없는 설정·기능·사양 쪽을 pdfplumber(괘선 기준)로 다시 시도하며, pdfplumber가 없으면 아무것도 쓰지 않고 종료합니다. 표 검출은 쪽당 0.5~1초라 `--table-workers`(기본 min(8, CPU 수)) 프로세스로 나눠 돌립니다(실행 5~10분). e1/e2 예시는 `& $ragPython pipelines/jb/artifacts/table_samples.py --variant pipelines/jb/artifacts/blocks_e2.jsonl`로 `artifacts/table_samples.md`에 씁니다(기준은 `blocks.jsonl`).
- 청킹(현재 기본값 D′, 3단계에서 D에서 바뀜): `& $ragPython -m pipelines.jb.chunk` → `artifacts/chunks.jsonl`(청킹 D′, 제외 블록은 `chunks_excluded.jsonl`). D·D′는 검색용 작은 청크(300토큰 안팎, 최대 400)이고, 답변에 넘길 부모 청크는 `parent_chunk_id`로 `artifacts/chunks_B.jsonl`에서 찾습니다. 그래서 `chunks.jsonl`을 쓰려면 `chunks_B.jsonl`도 같은 입력으로 만들어 두어야 합니다. 토큰은 tiktoken `cl100k_base`(없으면 `글자 수 × 0.71` 근사)로 셉니다. 근사로 세면 분할과 `chunk_id`가 달라지므로 두 파일은 같은 환경에서 만듭니다. 근거는 `artifacts/stage2_summary.md`에 있습니다.
  - 전략별 파일: `--strategy A`(절 그대로) / `B`(구조 분할) / `D`를 주면 `artifacts/chunks_{A,B,D}.jsonl`에 씁니다. 2단계 기본값은 D였고, 3단계에서 D′로 바꿨습니다(근거 `artifacts/stage3_summary.md`).
  - `--strategy Dp`(D′): D와 같은 부모(B 청크)를 쓰되, 표 조각의 이어지는 행에 행 머리 칸을 다시 채우고, 조각 끝 모델 그룹 줄을 다음 조각으로 넘기고, 예산을 넘는 표 행은 "•" 항목 경계로 자릅니다(`artifacts/chunks_Dp.jsonl`). 현재 기본값이며 옵션 없이 실행한 `chunks.jsonl`과 같습니다.
  - 쪽을 넘는 표를 합친 입력(D′m·Bm): `--tables-blocks`(= `--tables-from`, 기본값 `artifacts/blocks_e2.jsonl`)에 `parse.py --tables e2 --merge-page-tables`로 만든 `artifacts/blocks_e2m.jsonl`을 줍니다. 블록은 표 text와 함께 `merged_tables`도 받습니다. 합친 표의 한 행(record)은 쪽을 넘어도 한 조각에 두고, 조각의 `pdf_page_start/end`는 행이 걸친 쪽까지 넓힙니다. 쪽 경계에서 잘린 칸을 다음 쪽 행과 이은 "이은 행"(예: `수동 급지 슬롯 (…DCP-T730DW/DCP-T735DW) | 최대 용지용량 | 최대 1매`)은 새 행이 아니라 위 행의 나머지로 봅니다. 그래서 B의 표 행 묶음·오류 행, D′의 작은 조각 모두 그 앞에서 자르지 않습니다(`chunk.mark_joined_rows`, 이은 행이 있는 블록에만 적용). 예산을 넘는 행은 지금 D′ 규칙(행 머리 칸 다시 채우기, "•" 항목 경계)으로 자르고, 쪽 경계는 자르는 이유가 되지 않습니다. `chunk_id` 규칙은 같습니다.

    ```powershell
    & $ragPython -m pipelines.jb.chunk --strategy Dp --tables-blocks pipelines/jb/artifacts/blocks_e2m.jsonl --out pipelines/jb/artifacts/chunks_Dpm.jsonl
    & $ragPython -m pipelines.jb.chunk --strategy B --tables-blocks pipelines/jb/artifacts/blocks_e2m.jsonl --out pipelines/jb/artifacts/chunks_Bm.jsonl
    & $ragPython pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_Bm.jsonl pipelines/jb/artifacts/chunks_Dpm.jsonl --tables-from pipelines/jb/artifacts/blocks_e2m.jsonl --determinism --out pipelines/jb/artifacts/check_chunks_Dpm.txt
    & $ragPython pipelines/jb/artifacts/check_e2m_chunks.py   # 기준 사례, 부모와 태그·쪽, SHA-256 결정성, chunks_Dp/B 대비 바뀐 청크 → artifacts/compare_chunks_Dpm.md
    ```
  - 청크 점검: `& $ragPython pipelines/jb/artifacts/check_chunks.py pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks.jsonl --out pipelines/jb/artifacts/check_chunks.txt` (스키마, 2,048토큰 초과, 부모 블록과 태그·쪽 일치 여부를 봅니다. 파일 2개를 주면 나란히 비교하고, `--determinism`을 주면 두 번 다시 만들어 비교합니다)
  - 청킹 비교: `& $ragPython pipelines/jb/artifacts/compare_chunks.py --baseline-pages --chunks pipelines/jb/artifacts/blocks.jsonl pipelines/jb/artifacts/chunks_A.jsonl pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks_D.jsonl --questions pipelines/jb/artifacts/jb_questions.jsonl pipelines/jb/artifacts/jb_eval.jsonl` (TF-IDF와 BM25(kiwipiepy)를 각각 필터 on/off로 돌리고, 결과를 `artifacts/compare_chunks.md`에 씁니다)
  - 머리말(E1) 효과와 상위 5개 몰림: `& $ragPython pipelines/jb/artifacts/compare_e1.py pipelines/jb/artifacts pipelines/jb/artifacts/compare_e1.md`
  - 모델 조건 분리 점검: `& $ragPython pipelines/jb/artifacts/check_condition_split.py pipelines/jb/artifacts/chunks_B.jsonl pipelines/jb/artifacts/chunks.jsonl` (조건만 있는 칸·줄이 청크 끝에 남은 경우와, 첫 칸이 빈 이어지는 행으로 시작해 행 머리의 모델 조건을 잃은 청크를 셉니다)
  - 분할 예시: `& $ragPython pipelines/jb/artifacts/chunk_samples.py` → `artifacts/chunk_samples.md`(긴 블록 3개의 A·B 분할을 나란히)
  - 근사 토큰(`글자 수 × 0.71`)으로 만든 이전 청크·비교·점검 파일은 `artifacts/stage2_approx/`에, 일회성 보조 스크립트는 `artifacts/stage2_scratch/`에 있습니다.
- 검색 인덱스는 `data/.indexes/jb/`에 저장됩니다. 로컬 실험 결과는 이 폴더의 `artifacts/`에 두세요.

## 3단계: 검색 (기본 구성 고정, 근거 `artifacts/grid54_summary.md` 7·8절, 이전 Gemini 기준 `artifacts/stage3_summary.md`)

기본 구성은 `__init__.py`의 `DEFAULTS` 한곳에 있습니다. OpenAI 임베딩 기준 검색 구성 비교(grid54, 확장셋 필터 on MRR, 0.02 규칙)로 정한 공식 구성입니다: 청킹 D′(`chunks.jsonl`, 부모 `chunks_B.jsonl`, 최고 D와 0.0191 차이로 더 단순한 D′) · 임베딩 `text-embedding-3-small`(1,536차원, 공식 평가 허용 모델) · 검색 B Hybrid(`retriever: "hybrid"`, RRF k=60, 검색기별 후보 50, BM25:Vector = 1:1, 모델 필터 on, 다중 모델 union. OpenAI에서는 Hybrid 1:1 0.645가 BM25 0.617·Vector 0.598보다 높음) · Re-ranking 끔 · 거절은 Hybrid 1위 RRF 점수 < 0.0261(확장셋 + dev셋 기준, 부당 거절 0) · index_run_id `a2ceaa3932aa` · 답변은 상위 근거 5개(부모 text를 근거당 tiktoken 800토큰까지, 절 경로, document_id, PDF 쪽)와 질문으로 `generate.generate()`를 1회 호출합니다(`gpt-6-luna`, 프롬프트는 `__init__.py`의 `ANSWER_PROMPT`에 v2 규칙을 더한 것(`prompt_version: "v2"`), `GENERATION = False`면 3단계 안내문 답변). 인접 부모 보강이 켜져 있습니다(`neighbor: {"enabled": True, "max_added": 2}`): 상위 근거 부모가 쪽 맨 위에서 이어지는 표·문단이면 같은 블록의 앞 부모를 LLM에 함께 넘기고(질문당 최대 2개), 응답 evidence에는 빈 칸이 있을 때만 들어갑니다. 쪽 넘김 표를 합친 청크(Dpm+Bm)는 확장셋 MRR 0.623으로 현재 0.645보다 0.02 넘게 낮아 채택하지 않았고, 청크와 색인은 그대로입니다(근거 `artifacts/page_split_summary.md`). LLM은 가격·출시일·보증 기간처럼 설명서가 다루지 않는 정보를 물을 때만 `[NO_ANSWER]`를 내고, 그러면 `abstained: true`, `evidence: []`가 됩니다. 호출이 실패하거나 30초를 넘기면 오류 문구 없이 안내문 답변으로 대체하고 로그에 `generation_error`를 남깁니다. 저소음 모드 질문은 LLM 없이 추출 답변을 씁니다(`QUIET_MODE_VIA_LLM`). 모든 응답에 Team Agent API v2 `usage`(model·SDK 토큰·total = input + output·embedding_model, LLM을 부르지 않으면 토큰 0)가 들어갑니다. 로그(`data/.logs/jb/retrieval.jsonl`)에는 `abstain_reason`(low_score / out_of_scope / llm_no_answer), 생성 시간, 토큰, 프롬프트 길이가 남습니다(점검: `artifacts/preflight_step3_summary.md`, `artifacts/preflight_step2_llm.md`)(근거: `artifacts/preflight_step1_summary.md`). `retriever: "vector"`로 바꾸면 검색 A를 쓰며, 다시 빌드해야 합니다(검색기는 `index_run_id`에 들어감). BM25 토큰은 질문 임베딩 실패 시 대체 검색에도 쓰입니다. `build_index`는 검색기 값, `chunk.DEFAULT_STRATEGY`·`retrieve.STEP4_HYBRID`가 이 값과 다르면 멈춥니다.

### 필요한 것

- 패키지: `requirements.txt`의 3단계 항목(numpy, tiktoken, kiwipiepy, rank_bm25, google-genai, python-dotenv, openai). torch·sentence-transformers는 KURE-v1 비교와 Re-ranking(검색 C) 실험에만 필요하고, 기본 실행(`--build`·`--question`·`--eval`·`--serve`)에는 필요 없습니다.
- 환경 변수(루트 `.env`, `embed.load_env()`가 읽음): `OPENAI_API_KEY`는 필수입니다(공식 임베딩 `text-embedding-3-small`). 색인을 만들 때 청크 임베딩, 질문마다 질문 임베딩에 씁니다. `GEMINI_API_KEY`는 비교 실험(`--embedder gemini`)에만 필요합니다. 공식 평가에서는 Gemini 임베딩을 쓸 수 없습니다(docs/official-submission.md 4절). 키가 없거나 질문 임베딩이 실패하면 answer는 BM25만으로 근거를 찾고 답 앞에 "검색 오류: …"를 붙입니다.

### 명령

```powershell
& $ragPython main.py --pipeline jb --build        # PDF SHA-256 확인 → (없으면) parse → chunk D′·B → BM25 토큰 + text-embedding-3-small 임베딩 → 색인
& $ragPython main.py --pipeline jb --eval data/questions.jsonl
& $ragPython main.py --pipeline jb --eval pipelines/jb/artifacts/jb_eval.jsonl   # 확장셋 51문항
# 검색 A/B/C × 청킹 × 임베딩 비교 (결과 md + 질문별 jsonl)
& $ragPython pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl --retriever bm25 vector hybrid --embedder gemini --weights 1:2 --multi-model union --out pipelines/jb/artifacts/compare_retrieval_stage3_final.md --log pipelines/jb/artifacts/compare_retrieval_stage3_final.jsonl
& $ragPython pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_Dp.jsonl --retriever vector hybrid rerank --embedder gemini --weights 1:2 --multi-model union --model-filter on --rerank-top-n 30 20 50 --rerank-input text parent --log pipelines/jb/artifacts/compare_retrieval.jsonl   # 검색 C (GPU 권장)
& $ragPython pipelines/jb/artifacts/stage3_step7_repro.py   # 빈 색인 폴더에서 다시 빌드해 index_run_id·--eval 응답이 같은지 확인 (data/.indexes/jb_step7_clean이 있으면 먼저 지움)
& $ragPython pipelines/jb/artifacts/stage3_step5_threshold.py --prefix stage3_step7           # 거절 신호 분포·임계값 규칙
& $ragPython pipelines/jb/artifacts/stage3_step5_threshold.py --check --prefix stage3_step7   # answer() 혼동표·evidence 적중·P95
```

`compare_retrieval.py`는 `--out`을 주지 않으면 `artifacts/compare_retrieval.md`를 덮어씁니다(그 파일의 손으로 쓴 Step 6 결론 절도 사라짐). `--embedder openai gemini kure`, `--model-filter on off`, `--k-rrf`, `--hybrid-candidates`, `--weights`, `--quiet` 등은 `--help`를 보세요.

### 산출물과 색인 위치

- 색인: `data/.indexes/jb/chunk_index.npz`(벡터 2,477×1,536 + gzip JSON: 메타·청크·부모 text·BM25 토큰), 사람용 메타 `chunk_index.json`(`index_run_id`는 청크·부모 SHA-256, 임베딩 모델, 구성으로 정해짐). 임베딩 캐시 `emb_{모델}_{청킹}.npy/.json`도 같은 폴더에 있습니다. `data/`는 Git에 올라가지 않습니다.
- 질문별 검색 로그: `data/.logs/jb/retrieval.jsonl`(단계별 후보·점수·ms, 거절 신호)
- 비교·요약: `artifacts/compare_retrieval*.md`(+ 같은 이름 `.jsonl`), `artifacts/stage3_step3~5_summary.md`, `artifacts/stage3_summary.md`, 재현 확인 `artifacts/stage3_step7_repro.txt`

## 공식 제출 실행

규칙은 [공식 제출·평가 규칙](../../docs/official-submission.md), 절차는 [사전 테스트·첫 공식 제출 준비](../../docs/jb-preflight-tasks.md) 4절, 기록은 [제출 기록](../../docs/submissions.md)에 둡니다. 서버 PC에서 저장소 루트 기준으로 실행합니다.

### 환경 변수

- 루트 `.env`에 `OPENAI_API_KEY`(필수)를 넣습니다. 임베딩 `text-embedding-3-small`과 생성 `gpt-6-luna`가 모두 이 키를 씁니다. 키 이름만 `pipelines/jb/.env.example`에 있고, `.env`는 Git 무시 대상입니다.
- `GEMINI_API_KEY`는 필요 없습니다(공식 평가에서 쓰지 않음).
- 키 값은 answer·evidence·usage·로그·제출 메모·스크린샷 어디에도 넣지 않습니다.

### 순서

1. 제출할 main 커밋을 받아 둡니다. 실행 중인 코드가 제출 SHA와 같아야 합니다. `git rev-parse HEAD`로 40자리 SHA를 확인합니다.
2. 색인 만들기와 `index_run_id` 확인:

   ```powershell
   & $ragPython main.py --pipeline jb --build
   Get-Content data/.indexes/jb/chunk_index.json -Encoding utf8 | Select-String index_run_id
   ```

   11/23 1차 기준값은 **`a2ceaa3932aa`**입니다(Hybrid 1:1, `text-embedding-3-small`, D′, 근거 `artifacts/preflight_step1_summary.md` 5절). 값이 다르면 청크·임베딩·구성 중 하나가 달라진 것이므로, 원인을 확인하기 전에는 제출하지 않습니다.
3. 로컬 Contract 검사(Portal Preflight 흉내): 서버를 띄우기 **전에** 실행합니다. `--spawn`이 8001번 포트로 서버를 잠시 띄웠다가 끕니다.

   ```powershell
   & $ragPython pipelines/jb/artifacts/preflight_check.py --spawn
   ```

   마지막 줄이 `ALL PASS`이고 종료 코드가 0이어야 합니다. 이미 서버가 떠 있으면 `--spawn` 대신 `--base-url http://127.0.0.1:8001`로 실행합니다.
4. 서버 실행(`--host 0.0.0.0`이 꼭 필요합니다. 기본값 127.0.0.1이면 외부에서 접속할 수 없습니다):

   ```powershell
   & $ragPython main.py --pipeline jb --serve --host 0.0.0.0 --port 8001
   ```

5. 다른 PC나 휴대폰에서 `<외부 주소>/health`가 200인지 확인 → Portal [Agent 설정]의 Endpoint가 지금 주소와 같은지 확인 → Portal **사전 테스트** PASS(보고 모델이 `gpt-6-luna`·`text-embedding-3-small`이어야 함) → **공식 제출**(40자리 SHA, 메모 200자 이내) → `docs/submissions.md`에 기록.

### 서버를 끄면 안 되는 때

- Portal 사전 테스트를 실행하는 동안. PASS 뒤에는 Endpoint와 인증 방식을 바꾸지 않습니다(바꾸면 PASS가 만료됨).
- **공식 제출 접수부터 결과가 FINALIZED될 때까지**(SUBMITTED → QUEUED → RUNNING → AUTO_EVALUATED → MANUAL_REVIEW → FINALIZED). 서버 프로세스·터널·PC(절전 포함)를 유지하고, 코드·`.env`·`data/.indexes/jb/` 색인을 바꾸지 않습니다. `--build`도 다시 실행하지 않습니다.
- 그날 2차 제출을 할 예정이면 2차 결과가 FINALIZED될 때까지 계속 유지합니다.
- 11/24 09:00(KST) 이전 사전 테스트 PASS는 그 시각에 만료됩니다(usage 필수화). 11/24 제출 전에 다시 실행합니다.
