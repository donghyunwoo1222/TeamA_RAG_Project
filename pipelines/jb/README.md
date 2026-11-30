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

- 최신 기본색인은 `Dp_qsg_bro`입니다. 매뉴얼 D′ 청크에 검토된 QSG 단계 청크를 합친 `Dp_qsg`에 브로슈어 청크를 더한 것입니다(11/27, `DEFAULTS["chunking"]`). QSG supplement는 비활성화되어 있습니다. QSG 소스 PDF 해시를 검증한 뒤 기존 `text-embedding-3-small` 캐시를 재사용하고, 없으면 임베딩합니다. 기본 빌드 명령은 그대로 `python main.py --pipeline jb --build`입니다.
- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- API 키는 저장소 루트의 `.env`에 넣습니다(`embed.load_env()`가 읽음, Git 무시 대상). 키 이름은 아래 "3단계 > 필요한 것"을 보세요. 답변 옵션을 `.env`로 켜고 끄는 방법은 아래 ".env 스위치" 절을 보세요.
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

기본 구성은 `__init__.py`의 `DEFAULTS` 한곳에 있습니다. OpenAI 임베딩 기준 검색 구성 비교(grid54, 확장셋 필터 on MRR, 0.02 규칙)로 정한 공식 구성입니다: 청킹 D′(`chunks.jsonl`, 부모 `chunks_B.jsonl`, 최고 D와 0.0191 차이로 더 단순한 D′) · 임베딩 `text-embedding-3-small`(1,536차원, 공식 평가 허용 모델) · 검색 B Hybrid(`retriever: "hybrid"`, RRF k=60, 검색기별 후보 50, BM25:Vector = 1:1, 모델 필터 on, 다중 모델 union. OpenAI에서는 Hybrid 1:1 0.645가 BM25 0.617·Vector 0.598보다 높음) · Re-ranking 끔 · 거절은 Hybrid 1위 RRF 점수 < 0.0261(확장셋 + dev셋 기준, 부당 거절 0) · index_run_id `a2ceaa3932aa` · 답변은 상위 근거 5개(부모 text를 근거당 tiktoken 800토큰까지, 절 경로, document_id, PDF 쪽)와 질문으로 `generate.generate()`를 1회 호출합니다(`gpt-6-luna`, 프롬프트는 `__init__.py`의 `ANSWER_PROMPT`에 v2 규칙을 더한 것(`prompt_version: "v2"`), `GENERATION = False`면 3단계 안내문 답변). 인접 부모 보강이 켜져 있습니다(`neighbor: {"enabled": True, "max_added": 2}`): 상위 근거 부모가 쪽 맨 위에서 이어지는 표·문단이면 같은 블록의 앞 부모를 LLM에 함께 넘기고(질문당 최대 2개), 같은 쪽의 둘째 이후 부모가 2단계 이상의 절차 번호로 시작하면 같은 절의 앞 부모(절차 앞부분)도 함께 넘깁니다(`procedure_head`, 11/26 D4-09). 같은 쪽에서 모델 그룹별로 나뉜 절차 뒤의 공통 안내 문장이 마지막 그룹 부모에만 있으면 앞 그룹 부모에도 답변 단계에서 붙입니다(`shared_tail`, 11/26 D4-07, 현재 색인 2곳: 레이저 p.299, 잉크젯 p.416). 질문이 출처를 밝히면(빠른 설정 가이드·브로슈어) 그 문서 청크만 따로 BM25·벡터로 찾아(문서 이름 단어는 검색어에서 뺌) 아직 보내지 않은 상위 부모를 기존 k개 뒤에 덧붙입니다(`router`, 11/26, 전체 검색은 그대로 두는 보조 분기; 메뉴 경로 분기는 D4-04 근거를 밀어내 기본에서 뺌). 답에 '확인되지 않습니다'가 있고 질문에 없는 굵은 핵심어(예: **기지국 ID**)가 있으면 그 핵심어로 BM25를 한 번 더 돌려 새 근거 2개를 붙이고 답을 다시 만듭니다. 빠진 문장이 줄었을 때만 두 번째 답을 씁니다(`followup`, 11/26 D4-06, 두 호출 토큰 모두 합산), 응답 evidence에는 빈 칸이 있을 때만 들어갑니다. 쪽 넘김 표를 합친 청크(Dpm+Bm)는 확장셋 MRR 0.623으로 현재 0.645보다 0.02 넘게 낮아 채택하지 않았고, 청크와 색인은 그대로입니다(근거 `artifacts/page_split_summary.md`). LLM은 가격·출시일·보증 기간처럼 설명서가 다루지 않는 정보를 물을 때만 `[NO_ANSWER]`를 내고, 그러면 `abstained: true`, `evidence: []`가 됩니다. 호출이 실패하거나 30초를 넘기면 오류 문구 없이 안내문 답변으로 대체하고 로그에 `generation_error`를 남깁니다. 저소음 모드 질문은 LLM 없이 추출 답변을 씁니다(`QUIET_MODE_VIA_LLM`). 단 질문이 저소음 모드를 이미 껐다고 하거나 끄는 방법을 물으면(`QUIET_MODE_OFF`, 11/26 D4-19) LLM으로 답합니다. 모든 응답에 Team Agent API v2 `usage`(model·SDK 토큰·total = input + output·embedding_model, LLM을 부르지 않으면 토큰 0)가 들어갑니다. 로그(`data/.logs/jb/retrieval.jsonl`)에는 `abstain_reason`(low_score / out_of_scope / llm_no_answer), 생성 시간, 토큰, 프롬프트 길이가 남습니다(점검: `artifacts/preflight_step3_summary.md`, `artifacts/preflight_step2_llm.md`)(근거: `artifacts/preflight_step1_summary.md`). `retriever: "vector"`로 바꾸면 검색 A를 쓰며, 다시 빌드해야 합니다(검색기는 `index_run_id`에 들어감). BM25 토큰은 질문 임베딩 실패 시 대체 검색에도 쓰입니다. `build_index`는 검색기 값, `chunk.DEFAULT_STRATEGY`·`retrieve.STEP4_HYBRID`가 이 값과 다르면 멈춥니다.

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

## 4단계: 답변 생성·거절·최적화 (기본 구성 고정, 근거 `artifacts/stage4_summary.md`)

3단계 검색 위에 답변 쪽 구성을 얹었습니다. 모든 값은 `__init__.py`의 `DEFAULTS`에 있고, 결정 근거는 `DEFAULTS` 위 주석("Stage 4 Step 7")에 적혀 있습니다. 세 질문셋(dev 10, jb_eval 51, day1 30) × 3회 비교에서 채택 규칙(대회 점수 추정이 기준선보다 높음, 부당 거절 증가 없음, P95 ≤ 30초, 형식 오류 0, 반복 편차보다 큰 차이)을 통과한 구성 중 점수가 가장 높은 것입니다.

| 단계 | 키 | 기본값 | 하는 일 | 근거 |
| --- | --- | --- | --- | --- |
| 쿼리 리라이트 | `rewrite` | `None` (11/26 저녁부터 끔, 질문당 토큰 약 2,000 예산. 켤 때 값 `{"mode": "expand"}`) | 켜면 `gpt-6-luna` 1회(5초 제한)로 설명서 용어 검색어 1개를 만들어 "원 질문 + 검색어"로 한 번 Hybrid 검색. 실패하면 원 질문으로 검색. 복합 질문 Step 6(5개 질문셋 × 3회)에서 정답 키 50 + portal31 대회 점수 추정 93.5(끔 88.3, decompose + compound 90.1) | `compound_summary.md`, `stage4_rewrite.md` |
| 복합 질문 | `compound` | `None` (꺼짐) | 아래 "복합 질문 처리" 참고. compound_eval에서는 가장 좋았지만(99.6 대 expand 97.4), 단일 질문이 expand 검색어를 쓰지 못해 전체 점수가 낮아 채택하지 않음 | `compound_summary.md` |
| 리랭킹 | `rerank` | `None` (11/26 밤 다시 끔. 옵션: 로컬 bge `{"model": "BAAI/bge-reranker-v2-m3", "top_n": 20, "input": "child"}`(LLM 토큰 0), LLM 리랭킹 `"model": "gpt-6-luna"`) | bge는 상위 부모 20개를 걸린 작은 청크 전체 텍스트로 점수 매겨 다시 정렬. gpt-6-luna는 상위 부모 20개를 걸린 작은 청크 앞 400자로 보여 주고 `gpt-6-luna` 1회(8초 제한)로 다시 정렬. 실패하면 Hybrid 순서 | `stage4_llm_rerank.md` |
| 답변 생성 | `prompt_version`, `llm_evidence`, `evidence_clip` | `"v11"` (5단계 WP8부터 코드 기본값. v6 → v8 → v9 → v10 → v11 차이는 아래 "11/27 이후 답변 옵션" 절. v6은 v5 규칙을 짧게 줄인 지시문 약 470토큰, v5는 v3 + 사용자가 이미 한 조치를 해결책으로 다시 안내하지 않는 규칙, D4-19), `{"k": 4, "per_ask": 2, "max": 6, "per_model": 2, "ask_slots": True}` (11/26부터 k 4. 모델이 1개이고 묻는 항목이 2개 이상이면 물음표로 나눈 항목마다 BM25 상위 3개 중 아직 보내지 않은 첫 부모를 기존 k개 뒤에 덧붙임(D4-05·02, 라우터와 합쳐 질문당 최대 2개). 질문 모델이 2개 이상이면 모델마다 근거 부모 2개를 먼저 채움(D4-09). 물음표 수 + "…며,"·"…이고,"·"…하고," 연결 또는 질문 모델 수로 센 질문 항목이 2개 이상이면 근거 부모를 2 × 항목 수(최대 6)로 늘림), `None` (11/26 21:43 실행에서 400토큰 자르기가 D4-07·20·21의 정답 문장을 잘라 끔. 옵션 `{"tokens": 400, "head": 60, "before": 40}`: 400토큰이 넘는 부모는 앞 60토큰 + 검색에 걸린 작은 청크 주변만 보냄) | 서로 다른 부모 3개를 `[1]`~`[3]`로 붙여 `gpt-6-luna` 1회. round2-pre에서 LLM 인용이 모두 1~3번째였고, k 8 대비 생성 입력이 질문당 약 1,890토큰 줄고 점수 유지 | `stage4_baseline.md` |
| 거절 | `abstain` | `threshold 0.0261`, `text_rule: True` | `[NO_ANSWER]` 표식, 거절 문장으로만 된 답, 점수 거절(안전망), 범위 밖 모델 → `abstained: true`, `evidence: []` | `stage4_abstain.md` |
| 근거 순서 | `evidence_order` | `"cited_span"` (5단계 WP8부터. 4단계 기본값은 `"cited_first"`) | 답 끝의 `근거: [2][7]` 줄(응답 answer에서는 지움)로 인용한 부모의 쪽을 evidence 앞에 둠. `cited_span`은 여기에 더해 인용한 여러 쪽 부모의 나머지 쪽을 검색 순서 채우기보다 먼저 넣음 | `stage4_cited_evidence.md`, `stage5_evidence.md` |
| 같은 질문 캐시 | `cache` | 둘 다 `False` | 공식 평가는 한 질문을 한 번만 물어 효과가 없으므로 끔. 데모·재시도에서만 켬 | `stage4_cache.md` |

- 질문당 LLM 호출은 기본 1번(답변)이고 `gpt-6-luna`입니다(리라이트·리랭킹·`followup`·`abstain_retry`를 켜면 각각 1번씩 늘어날 수 있음). 11/26 저녁부터 질문당 약 2,000토큰 예산(리라이트·리랭킹 끔, k 4)입니다. `usage`의 토큰은 호출한 SDK 값을 합칩니다. 임베딩은 `text-embedding-3-small`만 씁니다. 답변 호출의 추론 강도(`answer_effort`)는 11/27부터 묻는 항목 수와 관계없이 `low`입니다(11/26에는 항목 2개 이상이면 `medium`). 나머지 호출도 `low`입니다.
- 3회 평균: 대회 점수 추정 93.7(기준선 85.8), 질문당 약 9.7k 토큰, 약 $0.0011, P95 약 8.5초(로컬 Preflight 10문항 P95 16.9초).
- 이전 동작으로 돌리려면 `rewrite`·`rerank`를 `None`, `evidence_order`를 `"retrieval"`로 바꿉니다. 색인은 다시 만들 필요가 없습니다(답변 쪽 설정이라 `index_run_id`가 바뀌지 않음).
- 11/26 기본값(리라이트 expand, k 3) 3회 평균: 질문당 입력 약 7.7k 토큰, 약 $0.00088, P95 약 8.6초(로컬 Preflight 10문항 P95 9.0초, ALL PASS).

### 복합 질문 처리 (옵션, 기본 꺼짐)

"A는 몇 건이고, B는 어떻게 되나요?"처럼 두 가지 이상을 묻거나 모델 2개를 함께 묻는 질문용입니다. 질문 전체로 한 번 검색하면 앞 항목 근거가 상위를 차지해 뒤 항목 근거가 LLM 입력 밖으로 밀리는 문제를 겨냥합니다. 작업 목록은 [docs/jb-compound-question-tasks.md](../../docs/jb-compound-question-tasks.md), 측정은 `artifacts/compound_baseline.md` → `compound_decompose.md` → `compound_retrieval.md` → `compound_retry.md` → `compound_summary.md` 순서입니다.

흐름 (`rewrite {"mode": "decompose"}`와 `compound`를 함께 켰을 때):

1. **분해** (`rewrite.py`, decompose): 리라이트와 같은 `gpt-6-luna` 1회(5초)로 `{"parts": [{"ask", "query", "models"}]}`를 받습니다. 최대 3개이고, 모델별로 답이 다르면 모델마다 나눕니다. 원 질문에 없는 모델 코드는 버립니다(`dropped`). 실패·시간 초과·형식 오류면 parts는 빈 목록입니다.
2. **하위 질문별 검색** (`compound_search`): parts가 2개 이상이면 part마다 `query`로 임베딩·BM25·벡터 Hybrid 검색을 따로 합니다. 모델 필터는 part의 모델(없으면 원 질문의 모델)입니다. 리랭킹은 part마다 `ask`로 합니다. 원 질문 전체 검색도 1회 해서 로그와 점수 비교에 씁니다. 점수 거절은 모든 part의 top-1이 임계값 아래일 때만 합니다.
3. **근거 배분** (`round_robin_pick`): LLM 입력은 part마다 상위 부모 `min_parents_per_part`개를 먼저 넣고, 남은 자리는 part 순서대로 번갈아 채웁니다. 응답 evidence(5쪽)는 part마다 `min_pages_per_part`쪽을 먼저 넣습니다(`cited_first`여도 지킴). `retrieved_chunk_ids`(20개)도 part별 상위를 번갈아 채웁니다.
4. **항목별 답변** (`answer_parts`): 사용자 메시지 앞에 `[답할 항목] (1) … (2) …`를 넣고, 근거에 `(항목 n)`을 표시합니다. 근거가 없는 항목만 "설명서에서 확인되지 않습니다"로 쓰고, 모든 항목이 없을 때만 `[NO_ANSWER]`를 내게 하는 규칙도 붙입니다. parts가 1개인 질문의 프롬프트는 바뀌지 않습니다.
5. (선택) **빠진 항목 재시도** (`retry_missing`): 일부 항목만 "확인되지 않습니다"면, 그 part 몫 부모를 다음 8개로 바꿔 답변을 1회 더 부릅니다. 남은 예산이 20초 미만이면 건너뜁니다.

parts가 1개이거나, 분해 호출이 실패하거나, 리라이트와 임베딩이 20초를 넘기면 질문 전체 검색(지금 동작)으로 돌아갑니다. 모든 호출의 토큰은 `usage`에 더하고, 로그는 `record["compound"]`(배분·part별 순위·재시도)에 남습니다.

| 키 | 값 | 뜻 |
| --- | --- | --- |
| `rewrite` | `{"mode": "decompose"}` | 분해 모드. compound를 켜려면 필요합니다. 이때 단일 질문은 리라이트를 끈 것과 같은 검색이 됩니다(expand 검색어 없음). |
| `compound.min_parents_per_part` | 정수 ≥ 1 (측정 2) | LLM 입력에서 part마다 먼저 넣는 부모 수 |
| `compound.min_pages_per_part` | 정수 ≥ 0 (측정 1) | 응답 evidence에서 part마다 먼저 넣는 쪽 수 |
| `compound.llm_k_per_part` | 없음 또는 1~8 (측정 2) | 복합 질문의 LLM 입력 부모 수 = parts × 이 값(상한 8). 없으면 전역 `llm_evidence.k` |
| `compound.answer_parts` | bool (측정 true) | 항목별 답변 프롬프트 |
| `compound.retry_missing` | bool (기본 false) | 빠진 항목 재시도 |

켜는 예: `{"rewrite": {"mode": "decompose"}, "compound": {"min_parents_per_part": 2, "min_pages_per_part": 1, "llm_k_per_part": 2, "answer_parts": true}}`. Step 6에서는 compound_eval 99.6(expand 97.4), 항목 답변률 0.995(0.965)였습니다. 하지만 정답 키 50 + portal31은 90.1(93.5)이고, 질문당 입력 토큰은 약 +41%입니다. 그래서 기본값으로 채택하지 않았습니다(`compound_summary.md`).

### 평가 하네스 `stage4_eval.py` (평가 전용)

```powershell
& $ragPython pipelines/jb/artifacts/stage4_eval.py --config NAME --repeat 3                       # 현재 DEFAULTS로 세 질문셋 × 3회 + 자동 채점
& $ragPython pipelines/jb/artifacts/stage4_eval.py --config NAME --repeat 3 --override '{"rerank": null}'   # DEFAULTS 일부를 바꿔 실행(끝나면 되돌림)
& $ragPython pipelines/jb/artifacts/stage4_eval.py --compare A B                                  # 문항별 판정 변화
& $ragPython pipelines/jb/artifacts/stage4_final.py --configs s7_base s7_cited_nr s7_multi s7_rerank  # Step 7 최종 비교·채택 규칙·형식 검사
```

- 서버 없이 `jb.answer()`를 직접 부르고, 결과는 `data/.eval/stage4/<구성>/run<N>.jsonl`, `summary.md`에 씁니다(Git 무시). 같은 구성 이름으로 다시 돌리면 run 번호를 이어 붙이며, 덮어쓴 옵션이 다르면 실행을 거부합니다.
- `--override`에는 기본값과 다른 부분만 넣으면 됩니다. 다만 비교 실행 중에 `__init__.py`의 `DEFAULTS`가 바뀌면 새로 시작하는 구성에 그 값이 섞입니다(Step 7의 `s7_cited`가 그랬음). 비교할 키는 override에 모두 적고, 실행 중에는 `DEFAULTS`를 고치지 않습니다.
- 자동 채점은 `gpt-6-luna`에 질문·참조 답(`answer_hint`)·답변만 주고 correct/partial/wrong을 받습니다(사람 판정 30/30 일치, `stage4_baseline.md`). 판정 캐시는 `data/.eval/stage4/judge_cache.jsonl`입니다.
- **자동 채점은 평가용입니다.** `answer()`와 `main.py --serve`(제출 경로)는 `stage4_eval.py`를 import하거나 부르지 않으며, 채점 토큰은 응답 `usage`에 들어가지 않습니다.
- 구성 비교와 반복 편차 측정에는 캐시를 끈 상태로 돌립니다(기본값). 캐시가 켜져 있으면 두 번째 실행이 같은 답을 돌려줘 편차가 0으로 나옵니다.
- 실행 중 PC가 절전에 들어가면 그 문항의 시간이 크게 찍히고 실행이 멈춥니다. 남은 `run<N>.jsonl.part`를 지우고 같은 명령을 다시 실행하면 다음 run부터 이어서 돕니다.

### 검색 로그의 `router`·`assist` 필드

`data/.logs/jb/retrieval.jsonl`의 한 줄(답변 1건)에 남는 라우터·보조 단계 기록입니다. 11/27부터 예전 `route` 필드는 쓰지 않습니다(평가 스크립트는 예전 로그의 `route`도 읽음).

| 필드 | 뜻 |
| --- | --- |
| `router.enabled` | `DEFAULTS["router"]`가 켜져 있었는지. 꺼져 있으면 `{"enabled": false}`만 남음 |
| `router.routes` | 질문 단어로 고른 경로(`qsg`·`brochure`, 설정 순서). 빈 목록이면 분기하지 않음 |
| `router.triggers` | 경로마다 질문에서 걸린 단어(`{"qsg": "빠른 설정 가이드"}`) |
| `router.qsg_trouble` | `question`: QSG 문제 해결 질문인지, `note_added`: 답변 지시문에 QSG 문제 해결 안내를 붙였는지 |
| `router.hits` | 경로별 검색 결과 `[{"chunk_id", "parent", "by": "bm25"/"vector"/"text", "rank"}]` |
| `router.covered` | 경로 부모가 이미 앞 k개 안에 있어 따로 추가하지 않은 부모 |
| `router.added` | 후보에 없어서 새로 근거에 넣은 경로 부모 |
| `router.error` | 경로 검색 오류 문구(없으면 `null`). 오류가 나도 답변은 계속함 |
| `assist.page_route` | 쪽 지정 질문으로 넣은 부모 `added`, 이미 보낸 `covered`, 답이 인용한 `cited` |
| `assist.router` | 라우터가 LLM 근거 자리를 준 부모 `added`(= route_slots parents), `covered`, `cited` |
| `assist.ask_slots` | 물음표 항목 `segments`, 바꾼 검색어 `synonyms`, 항목별로 넣은 부모 `added`, `cited` |
| `assist.followup` | 빠진 항목 재검색 `mode`(model/answer/terms), `model`, `added`, 두 번째 답을 썼는지 `kept`, `cited` |
| `assist.k_ranked` / `assist.k_sent` | 보조 단계 전 LLM 근거 수 k / 실제로 보낸 근거 부모 수 |

`assist`에는 실제로 돈 단계만 들어가고, `cited`는 최종 답의 `generation.cited.parents` 중 그 단계가 넣은 부모입니다(인용 순서).

### 라우터 평가: `grade_results.py --log`, `check_router_log.py`

```powershell
# 채점 결과에 "## 라우터·보조 단계" 절 추가 (채점 호출 추가 없음, 로그 질문 문장으로 연결, 같은 질문은 마지막 줄)
& $ragPython eval/grade_results.py --questions eval/expected/mix50-1-qa.jsonl --results eval/router_on.jsonl --log data/.logs/jb/retrieval.jsonl --since 2026-11-27T10 --out eval/router_on-graded.md
# 로그의 router·ask_slots 선택을 현재 코드로 재현 (API 호출 없음, 표준 출력에 표)
& $ragPython eval/check_router_log.py --since 2026-11-27T10
& $ragPython eval/check_router_log.py --log data/.logs/jb/retrieval.jsonl --limit 200
```

- `--log`: jb 검색 로그 경로. `--since`: 이 ISO 시각 접두어 이상인 `ts`만 씀(예: `2026-11-27T10`). 같은 질문을 여러 번 돌렸으면 실행 시작 시각을 주어 이번 실행 줄만 고릅니다.
- 라우터 절 지표:
  - **경로별 정밀도·재현율**(`qsg`·`brochure`): 예측 = `router.routes`(없으면 예전 `route.routes`), 정답 = 질문의 `route` 필드, 없으면 gold 문서 접두어(QSG- → qsg, BRO- → brochure, MAN-만 → none). 답 없는 질문·gold 없는 질문은 빼고 셈.
  - **혼동표**: 행 = 예측, 열 = 정답(qsg / brochure / none). 경로가 여럿인 질문은 해당 칸마다 1.
  - **라우터 근거 적중**: `assist.router.added` 부모 중 문서가 같고 정답 쪽이 부모 쪽 범위 안에 있는 비율(부모 쪽 범위는 `jb.current_index()`에서 읽음, 색인이 없으면 "계산 불가").
  - **답 반영(cited / added)**: 넣은 부모 중 최종 답이 인용한 비율.
  - **정답률: 분기한 질문 / 분기하지 않은 질문**: 경로가 하나라도 예측된 질문과 아닌 질문의 정답(부분 제외) 비율.
  - **단계 표**: router·ask_slots·followup마다 동작 수, 추가 있음, 근거 적중, 답 반영, 해당 질문 정답률. 문항별 표에는 경로(예측/정답)·라우터 추가·답 반영 열이 붙음.
- `check_router_log.py`: 로그의 최종 순위(`stages.rerank`, 없으면 `hybrid`)로 route_search(BM25만) → route_slots → ask_slots를 다시 계산해 기록값(`router.added`, `assist.router.added`, `llm_k.ask_slots.parents`; 예전 로그는 `route.added`·`route.parents`)과 비교합니다. 벡터에서만 나온 경로 근거 차이는 "vector-only"로 따로 셉니다. `--limit`은 `--since` 뒤 최대 줄 수(0 = 전체). 파일은 쓰지 않습니다.

### 캐시 위치와 지우는 방법

| 무엇 | 위치 | 지우기 |
| --- | --- | --- |
| 같은 질문 캐시(답변·질문 임베딩, `DEFAULTS["cache"]`를 켰을 때만 씀) | `data/.cache/jb/answer/`, `data/.cache/jb/query_embedding/` | `Remove-Item -Recurse -Force data/.cache/jb` |
| 캐시 측정용(`stage4_cache.py`) | `data/.cache/jb/stage4_measure/` | 위와 같음 |
| 자동 채점 판정 | `data/.eval/stage4/judge_cache.jsonl` | 파일 삭제(다음 실행에서 다시 채점, 비용 발생) |

- 캐시 키에는 `index_run_id`, 프롬프트 해시, `DEFAULTS` 해시가 들어 있어 색인·프롬프트·설정이 바뀌면 옛 항목은 저절로 쓰이지 않습니다. 지우는 것은 공간 정리용입니다.
- 제출 전에 캐시를 켰다면 `data/.cache/jb/`를 비울지 정합니다(같은 문항이 이전 답 그대로 나감). 기본값은 꺼져 있습니다.
- 캐시는 제출 색인 폴더 `data/.indexes/jb/`에 쓰지 않으므로, 캐시를 지워도 색인은 그대로입니다.

### 비교 벡터 DB: Chroma (옵션, 기본 꺼짐, 근거 `artifacts/stage5_vectordb.md`)

`DEFAULTS["vector_backend"]`가 `"numpy"`(기본)이면 지금과 같고, `"chroma"`이면 Hybrid의 Vector 단계만 `vectordb.py`(Chroma, 코사인, `data/.vectordb/jb/`)로 바뀝니다. BM25·RRF는 그대로입니다. 색인의 임베딩을 그대로 복사하므로 임베딩 API를 다시 호출하지 않습니다. `chromadb` 패키지가 필요합니다.

```powershell
.venv/Scripts/python.exe -m pip install chromadb                          # 1회 (사람)
.venv/Scripts/python.exe -m unittest tests.test_jb.VectorDBTest           # 가짜 색인으로 numpy와 상위 결과 일치 확인
.venv/Scripts/python.exe -W ignore -m pipelines.jb.artifacts.stage5_vectordb --ef 200   # 동등성·속도·크기 -> data/.eval/stage5/vectordb/
```

## 5단계: 실패 유형 개선과 기본값 (근거 `artifacts/stage5_summary.md`)

- 코드 기본값을 실제로 쓰던 구성에 맞췄습니다. `.env`에서만 켜고 끄던 `prompt_version` `"v11"`과 `followup` `None`(끔)을 `DEFAULTS`에 적었습니다. 확인: `.venv/Scripts/python.exe pipelines/jb/artifacts/stage5_env_diff.py`(코드 기본값과 `.env`가 다른 키를 출력하며, 다른 키가 없어야 합니다).
- 기본값으로 채택한 구성은 `s5f_wp35`입니다. WP3 `sibling_parents` `{"max_added": 2}`와 `table_labels` `True`에 WP5 `evidence_order` `"cited_span"`을 더한 것입니다. 3회 측정에서 점수 추정은 79.9에서 80.2로, Evidence@5는 0.772에서 0.790으로 올랐고, 재현되는 회귀는 없었습니다.
- WP2(`abstain.lead_refusal`)와 WP4(`intent`)는 옵션으로만 남기고 기본은 꺼 둡니다.
- 비교 벡터 DB(WP6)는 위 "비교 벡터 DB: Chroma" 절을 봅니다. 기본은 `"numpy"`입니다.
- 시연·디버깅 UI(WP7, `pipelines/jb/ui/app.py`)는 11/27 현재 없습니다. 만들면 이 절에 실행법(`.venv/Scripts/python.exe -m streamlit run pipelines/jb/ui/app.py`)을 적습니다.
- 비교 재현(구성마다 3회, WP1과 같은 6개 셋):

```powershell
$sets = "data/.eval/stage5/sets/key50.jsonl data/.eval/stage5/sets/portal31.jsonl data/.eval/stage5/sets/expected100.jsonl data/.eval/stage5/sets/brochure20.jsonl data/.eval/stage5/sets/compound_eval.jsonl data/.eval/stage5/sets/d4.jsonl"
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config ../stage5/s5f_base --repeat 3 --sets $sets --override '{"sibling_parents": null, "table_labels": false}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config ../stage5/s5f_wp3 --repeat 3 --sets $sets
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config ../stage5/s5f_wp35 --repeat 3 --sets $sets --override '{"evidence_order": "cited_span"}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --compare ../stage5/s5f_base ../stage5/s5f_wp3
```

## .env 스위치

`DEFAULTS`를 고치지 않고 저장소 루트 `.env`(또는 환경 변수)로 주요 답변 옵션을 바꿉니다. 목록은 `__init__.py`의 `ENV_SWITCHES`이고, 아래 표는 그것을 그대로 옮긴 것입니다.

- **우선순위**: 환경 변수 > `.env` > `DEFAULTS`. `.env`는 이미 설정된 환경 변수를 덮어쓰지 않습니다(`load_dotenv(override=False)`). 변수가 없거나 값이 비어 있으면 `DEFAULTS` 값을 씁니다.
- **import 때 한 번만 읽습니다.** `DEFAULTS`에서 파생되는 상수보다 먼저 적용되므로, `.env`를 바꾼 뒤에는 서버(`main.py --serve`)를 다시 시작해야 합니다.
- **값이 잘못되면 시작하지 않습니다.** 변수 이름이 들어간 `ValueError`가 나서 import가 실패합니다. 오타로 옵션이 조용히 바뀌는 일을 막기 위해서입니다.
- **적용한 값은 로그에 남습니다.** `data/.logs/jb/retrieval.jsonl` 한 줄마다 `env_switches`(`{변수 이름: 적용 값}`, 설정한 변수만)가 들어갑니다. 코드 기본값과 `.env`가 다른 키 확인: `.venv/Scripts/python.exe pipelines/jb/artifacts/stage5_env_diff.py`.

값 형식:

- **on/off**: `on|1|true|yes` / `off|0|false|no|none`(대소문자 무관). `on`이면 `DEFAULTS` 값을 그대로 쓰고, `DEFAULTS`가 꺼져 있으면(`None`·`False`) `ENV_ON`의 값을 씁니다. `off`이면 `None`을 쓰고, 참/거짓 옵션은 `False`를 씁니다.
- **숫자**: `0`이면 끔(`None`), `n`이면 표의 키에 `n`을 넣습니다.
- **텍스트**: 값을 그대로 넣습니다.

| 변수 | 바꾸는 `DEFAULTS` 키 | 값 형식 | 지금 기본값(`DEFAULTS`) | `on`일 때 값(`ENV_ON`) |
| --- | --- | --- | --- | --- |
| `JB_PROMPT_VERSION` | `prompt_version` | 텍스트 (`v6`, `v8` … `v11`처럼 `v`+숫자) | `"v11"` | - |
| `JB_EVIDENCE_PAGE` | `evidence_page` | 텍스트 (`start` / `answer_match`) | `"answer_match"` | - |
| `JB_DOC_HINT` | `doc_hint` | on/off | `{"brochure": True}` | `{"brochure": True}` |
| `JB_SIBLING_PARENTS` | `sibling_parents` | on/off | `{"max_added": 2}` | `{"max_added": 2}` |
| `JB_TABLE_LABELS` | `table_labels` | on/off | `True` | `True` |
| `JB_BM25_SLOT` | `bm25_slot` | 숫자 (0 = 끔, n = `{"top": n}`, BM25 상위 n개 부모) | `{"top": 1}` | - |
| `JB_CHAIN_LINK` | `chain_link` | on/off | `{"max_added": 1}` | `{"max_added": 1}` |
| `JB_SECTION_NEXT` | `section_next` | on/off | `{"max_added": 1}` | `{"max_added": 1}` |
| `JB_PREREQ_LINK` | `prereq_link` | on/off | `{"max_added": 1}` | `{"max_added": 1}` |
| `JB_EVIDENCE_CAP` | `evidence_cap` | 숫자 (0 = 끔, n = `{"max": n}`, LLM 근거 부모 최대 수) | `{"max": 6}` | - |
| `JB_COMPACT_HEADER` | `compact_header` | on/off | `True` | `True` |
| `JB_ANSWER_EFFORT_MULTI` | `answer_effort`의 `multi` | 텍스트 (`minimal` / `low` / `medium` / `high`, `single`은 그대로) | `{"multi": "low", "single": "low"}` | - |
| `JB_SPEC_MAIN_ROW` | `spec_main_row` | on/off | `True` | `True` |
| `JB_QUERY_SYNONYMS` | `query_synonyms` | on/off | `True` | `True` |
| `JB_PAGE_ROUTE` | `page_route` | on/off | `{"max_added": 2}` | `{"max_added": 2}` |
| `JB_ROUTER` | `router` | on/off | `{"routes": ["qsg", "brochure"], "per_route": 1}` | 같음 |
| `JB_FOLLOWUP` | `followup` | on/off | `None` (끔) | `{"add": 2}` |
| `JB_ABSTAIN_RETRY` | `abstain_retry` | on/off | `None` (끔) | `{"next": 4, "depth": 20}` |
| `JB_OUT_OF_SCOPE_NOTE` | `out_of_scope_note` | on/off | `True` | `True` |
| `JB_BROCHURE_LIST_NOTE` | `brochure_list_note` | on/off | `True` | `True` |

이 밖에 `JB_LLM_LOG=on`은 `DEFAULTS["llm_log"]`과 같이 LLM 호출 로그만 켜고, `DH_LLM_LOG=full`은 아래 절처럼 문항별 trace까지 씁니다.

### `DH_LLM_LOG=full`: 문항별 LLM 입출력 기록

- `.env`나 환경 변수에 `DH_LLM_LOG=full`을 넣으면 `DEFAULTS["llm_log"]`가 `True`가 되고(`env_switches`에 `"DH_LLM_LOG": "full"`), 두 파일을 씁니다(KST 날짜, Git 무시).
  - `data/.logs/jb/llm-YYYYMMDD.jsonl`: `gpt-6-luna` 호출 1번에 1줄(메시지, 응답 원문, SDK usage). `retrieval.jsonl`과 `log_id`로 이어집니다.
  - `data/.logs/jb/trace-YYYYMMDD.jsonl`: 질문 1개에 1줄(`trace_id`, `log_id`, `calls`[`kind`, `request`, `response`, `usage`, `seconds`], `events`). dhs 형식입니다.
- `main.py --eval`로 돌리면 각 결과의 `usage.trace_id`가 문항 ID(질문 파일의 `id`)가 되고, trace 줄의 `trace_id`도 같은 문항 ID입니다. 서버(`--serve`) 응답에는 `trace_id`를 넣지 않습니다.
- dhs 작업 폴더의 `eval/dhs_v2/llm_inputs.py`는 `--logs`로 jb trace 파일을 줘야 `answers.md`에 LLM 입출력을 넣습니다(이 저장소에는 없는 스크립트입니다).

```powershell
& $ragPython "..\Brother RAG Agent-dhs\eval\dhs_v2\llm_inputs.py" --questions <셋>-qa.jsonl --results <실행>\results.jsonl --graded <실행>\graded.jsonl --logs "data\.logs\jb\trace-*.jsonl" --out <실행>\answers.md
```

## 11/27 이후 답변 옵션

`DEFAULTS` 주석을 줄인 것입니다. 모두 답변 쪽 설정이라 색인을 다시 만들 필요가 없습니다(`index_run_id` 그대로). 별도 표시가 없으면 추가 LLM 호출이 없습니다. 근거 끝에 붙이는 부모(bm25_slot·chain_link·prereq_link·section_next·spec_main_row)는 앞 k개의 순서를 바꾸지 않고, `MAX_EXTRA_SLOTS`에도 세지 않습니다.

- **`bm25_slot`** (기본 `{"top": 1}`): 본 검색 BM25 상위 `top`개 청크의 부모가 아직 보내지 않은 것이면 LLM 근거 끝에 붙입니다. Hybrid에서 벡터 쪽이 놓쳐 10위 아래로 밀린 BM25 1위 부모를 살리기 위한 것입니다(P1127-05). 복합 검색에는 쓰지 않습니다. 로그: `bm25_slot`, `assist.bm25_slot`.
- **`chain_link`** (기본 `{"max_added": 1}`): 묻는 항목이 2개 이상이거나 연쇄 질문이면, 근거에 든 설명서 문제 해결 표에서 질문과 가장 맞는 증상 묶음의 "관련 정보: <절 제목>" 링크를 따라가 같은 문서의 그 제목 부모를 근거 끝에 붙입니다. 링크 다음에는 묶음의 조치 문구("<대상> <동사>")가 부모 제목과 같으면 그 부모도 따라갑니다(Step 2, P1127-02). 질문에서 이미 했다고 한 조치의 링크는 맨 뒤로 보내므로, 기본값 `max_added` 1에서는 이미 한 조치가 들어가지 않습니다. 붙이면 `chain_note`가 사용자 메시지 끝에 안내를 더하고, 같은 질문의 `followup`은 건너뜁니다. 로그: `chain_link`, `assist.chain_link`.
- **`prereq_link`** (기본 `{"max_added": 1}`): 보낸 상위 3개 설명서 절차 쪽에 "…하기 전에 …을 설정해야 합니다" 같은 선행 조건이 있고 질문이 먼저 할 일이나 경로를 물으면, 그 조치를 "<대상> <동사>" 제목의 같은 문서 부모(예: "기지국 ID 설정")로 찾아 붙입니다(P1127-04). 로그: `prereq_link`, `assist.prereq_link`.
- **`section_next`** (기본 `{"max_added": 1}`): 보낸 설명서 부모의 절차가 다음 부모로 이어지면(문서·제목이 같음, 같은 쪽이나 다음 쪽에서 시작, 본문이 2단계 이상부터 시작, 질문 모델과 겹침) 파일 순서상 다음 부모를 붙입니다. 절차 앞부분만 보내 "다음 단계 확인되지 않음"으로 끝나던 문제(P1127-01) 대응입니다. 로그: `section_next`, `assist.section_next`.
- **`evidence_cap`** (기본 `{"max": 6}`): 보조 단계를 모두 거친 뒤 근거 부모가 `max`를 넘으면 끝에서부터 뺍니다. 앞 k개와 chain_link·prereq_link·section_next가 넣은 부모(질문의 절차)는 빼지 않고, 짧은 브로슈어 사양 행(spec_main_row)은 상한 뒤에 붙입니다. 질문당 평균 5.9개(최대 9개)이던 부모 수를 줄이려는 토큰 절감 설정입니다. 로그: `evidence_cap.dropped`.
- **`compact_header`** (기본 `True`): 근거 머리를 "[n] 잉크젯 설명서 p.397 · 인쇄 품질 확인"과 그 부모에 해당하는 질문 모델만으로 줄입니다(질문당 약 250토큰 절감). `False`이면 예전 "문서 … PDF n쪽 / 절: 전체 경로 / 적용 모델: 전체" 형식입니다.
- **`answer_effort`의 `multi`** (기본 `"low"`): 묻는 항목이 2개 이상인 질문의 답변 호출 추론 강도입니다. 11/26에는 `medium`이었고, 11/27 토큰 절감으로 `low`가 됐습니다(`single`도 `low`). `JB_ANSWER_EFFORT_MULTI=medium`이면 예전 동작으로 돌아갑니다.
- **`followup`의 `light`** (`followup`은 기본 `None`, 켜면 `{"add": 2}`이고 `light`는 생략하면 켜짐): 빠진 항목 재검색 뒤 두 번째 답변 호출(LLM 1회 추가)에, 첫 호출 근거를 모두 다시 보내지 않고 첫 답이 인용한 부모(인용이 없으면 앞 2개)와 새 부모만 보냅니다. 호출당 약 4,100토큰이던 재전송을 줄입니다. `{"light": False}`이면 전부 다시 보냅니다. 로그: `followup.light.kept`.
- **`query_synonyms`의 `SYMPTOM_SYNONYMS`** (`query_synonyms` 기본 `True`): BM25 검색어에만 설명서 단어를 덧붙입니다(벡터·리랭킹·답변 프롬프트의 질문은 원문 그대로). `QUERY_SYNONYMS`(뜯은 → 개봉 등)는 항상, `SYMPTOM_SYNONYMS`(까맣 → 검게 검은, 통째로 → 완전, 흐리 → 흐림 연하게 품질 저하, 번지 → 번짐 얼룩, 구겨 → 구겨짐 주름)는 질문이 출력물·인쇄 품질 같은 인쇄 문제를 말할 때(`SYMPTOM_CONTEXT`)만 붙입니다. 로그: `query_synonyms.added`.
- **`spec_main_row`의 `#general`** (`spec_main_row` 기본 `True`): 근거에 질문 모델의 브로슈어 사양표 부모(`BRO-…#p<N>#<분류>`)가 있으면 같은 쪽의 `#main`(주요 사양, "기능: 인쇄, 스캔, 복사" 행)과 `#general`(일반 사양: 디스플레이·메모리) 부모를 근거 끝에 붙입니다. 질문당 최대 `SPEC_MAIN_MAX` = 4개, 하나에 약 50~180토큰입니다. `#general`은 상위 20위 안에 있었지만 보내지 않아 디스플레이 종류를 답하지 못한 사례(P1127-10)로 추가했습니다. 로그: `spec_main_row`, `assist.spec_main_row`.
- **지시문 v9·v10·v11** (`prompt_version`, 기본 `"v11"`):
  - v9 = v8 + 두 문장. 규칙 2: 절차 단계 앞에 모델 목록이 붙어 있으면 질문 모델이 그 목록에 있을 때만 씁니다. 규칙 3: 물은 항목에 모두 답했으면 "확인되지 않습니다" 꼬리를 붙이지 않습니다(부분 정답 판정과 불필요한 followup을 막음).
  - v10 = v9 + 규칙 12~14. 12: 절차의 경우 나눔, 끝의 후속 안내, 같은 일을 하는 여러 방법을 모두 씁니다. 13: 질문 조건(용지 크기·매수·모델)이 근거의 제한 문장에 해당하면 그 제한을 적용합니다. 14: 질문 전체가 묻는 값이 근거에 없으면 관련 정보를 덧붙이지 않고 `[NO_ANSWER]`만 냅니다.
  - v11 = v10의 규칙 14개를 같은 내용 그대로 9개로 합친 것입니다(669토큰, v10은 인용 규칙 포함 1,134토큰). 규칙 5는 인용 규칙으로 바꿔 끼우는 줄로 남습니다.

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
