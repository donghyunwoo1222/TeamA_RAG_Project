# jb 파이프라인 3단계: 검색

2026-11-22 · 브랜치 `jb/pipeline-dev` · 선행 문서 `docs/jb-stage2-chunking-tasks.md`, `pipelines/jb/artifacts/stage2_summary.md`, `stage2_review.md`

3단계는 2단계에서 고정한 청크(`chunks.jsonl` = 청킹 D, 부모 `chunks_B.jsonl`)로 검색 구성 A(Vector) → B(Hybrid, BM25 + Vector, RRF) → C(Hybrid + Re-ranking)를 만들고 같은 질문셋으로 비교합니다. 그다음 jb 실행 경로(`build_index`·`answer`)를 페이지 TF-IDF에서 청크 검색으로 바꿉니다. 검색만으로 근거(evidence)와 `retrieved_chunk_ids`를 채우는 데까지가 범위입니다. LLM 답변 생성은 4단계에서 합니다. 청킹 전략(A/B/D)과 헷갈리지 않도록 이 문서에서는 검색 구성을 ‘검색 A/B/C’라고 부릅니다.

## 1. 출발점 (2단계에서 넘어온 것)

| 항목 | 상태 | 3단계에 주는 의미 |
| --- | --- | --- |
| 청크 | D 2,473청크(최대 400토큰), 부모 B 1,331청크(최대 799토큰). 결정성·태그·쪽 오류 0 | 검색은 D, 답변 근거는 부모 B. 두 파일은 같은 tiktoken 환경에서 만든 쌍이어야 함 |
| D 대 B | 확장셋 필터 on MRR: BM25 0.709 대 0.689(+0.020), TF-IDF 0.541 대 0.528(+0.013). 한 문항이 0.034를 움직임 | 판정이 근소함. **임베딩으로 다시 판정**하고, Vector에서 B가 0.02 넘게 앞서면 B로 되돌림 |
| D 표 분할 | 모델 조건·행 머리가 값과 갈린 곳 3곳(`INKJET#p397#04`, `#p61#02~03`, `#p61#06·08`). 첫 칸이 빈 행으로 시작하는 D 청크 167개 | 고친 D′를 만들어 D·B와 함께 비교 |
| BM25 | BM25Okapi 기본값, kiwipiepy NN*·VV*·VA*·SL·SN, 모델 코드 한 토큰, `embed_text` 색인. TF-IDF보다 MRR 0.17 높음 | Hybrid의 어휘 검색은 BM25. 구현은 `compare_chunks.py`의 `make_bm25_tokenizer` |
| 놓치는 질문 | N04(사양 항목명 불일치), N01(질의 확장 없음), E07·E04(사양표 맥락, s0314 표 밖 셀), Q08(답이 두 절에 걸침) | Vector·Hybrid로 풀리는지 볼 대표 질문 |
| 답 없음 | BM25 NoAns 1위 점수 11.4 대 답 있음 25.0(약 46%) | 거절 임계값을 3단계에서 정함 |
| 평가셋 | 32문항(답 있음 29). 사양·설정 41%(목표 25%), 복합 조건 12.5%(목표 20%) | 0.02 차이를 가리기에 작고 치우침. 50문항 안팎으로 보강 |
| jb 실행 경로 | `__init__.py`는 아직 페이지 TF-IDF(1,099쪽)와 저소음 모드 전용 추출 답변 | 청크 검색으로 교체 대상 |
| 미해결(사람) | `parse.py`·`README.md` 미커밋(중요), `requirements.txt`에 kiwipiepy·rank_bm25·tiktoken 없음 | 3단계 시작 전에 처리. 깨끗한 체크아웃에서 `chunks.jsonl`을 다시 만들 수 있어야 함 |
| 설치 상태 | `.venv`에 numpy·kiwipiepy·rank_bm25·tiktoken은 있음. openai·google-genai·sentence-transformers·torch·python-dotenv·chromadb·supabase는 **없음**. `.env`도 없음(2026-11-22 확인) | 임베딩·Re-ranker 패키지와 API 키는 사람이 준비 |

## 2. 범위

### 포함

1. 2단계 잔여 정리: D 표 분할 보완(D′), `compare_chunks.py`의 `--parents` 옵션
2. 평가셋 보강(50문항 안팎)과 판정 규칙을 실험 전에 문서로 고정
3. 검색 모듈 `pipelines/jb/retrieve.py`: 청크·부모 로더, 질문 모델 추출과 필터, BM25, 검색 결과 기록 형식
4. 임베딩과 검색 A(Vector): 임베딩 백엔드 3종(API 2: OpenAI·Gemini, 로컬 1: KURE-v1), 모델별 연결 확인(`--check`), 메모리 내 numpy 벡터 저장소, 임베딩 캐시
5. 검색 B(Hybrid): BM25 + Vector RRF, 후보 수·k 값 비교
6. jb 실행 경로 연결: `build_index`가 청크 색인을 만들고, `answer`가 부모 기준 evidence와 `retrieved_chunk_ids`를 돌려줌. 거절 임계값
7. 검색 C(Hybrid + Re-ranking): bge-reranker-v2-m3, 후보 수와 지연 측정
8. 검색 A/B/C 비교표, 단계별 지연 측정, 3단계 결론과 기본 구성 고정

### 제외 (4단계 이후)

| 항목 | 넘기는 단계 | 이유 |
| --- | --- | --- |
| LLM 답변 생성·프롬프트·생성 모델 2종 비교 | 4단계 | 3단계 `answer`는 검색 근거만 돌려줌. 답변 문장은 저소음 모드 추출 답변을 유지하고, 나머지는 근거 쪽을 안내하는 고정 문장 |
| Supabase pgvector·Chroma 등 DB 연결 | 4단계 이후 | 청크 2,473개는 numpy 메모리 검색으로 충분하고 지연 하한선도 됨. DB 교체는 검색 품질이 아니라 운영·재현 문제라 구성이 고정된 뒤에 함 |
| 쿼리 리라이트·캐싱(필수 최적화) | 4단계 | 생성 모델이 정해져야 리라이트 비용·효과를 잴 수 있음. 3단계는 동의어 없이 측정한 기준선을 남김 |
| 나머지 임베딩 모델 비교 | 4단계(11/24~25) | 3단계는 OpenAI·Gemini·KURE-v1 3종으로 구성을 정함. text-embedding-3-large와 이전 Gemini 모델(gemini-embedding-001)은 같은 하네스로 나중에 추가 |
| `main.py`, FastAPI, Streamlit | 하지 않음 / 4단계 | `main.py`는 `build_index(data_dir)`·`answer(question)`만 부르므로 바꿀 필요 없음 |
| 파서·청킹 전략 재비교 | 하지 않음 | 2단계에서 확정. 청킹 수정은 Step 0의 D′와 Step 3의 B 복귀 판정만 |

### 3단계 완료 기준

- `python main.py --pipeline jb --build`가 청크 색인(BM25 + 임베딩)을 만들고, `--question`·`--eval`·`--serve`가 새 색인으로 동작합니다. 응답은 Team Agent API 규격(answer 빈 값 금지, evidence 최대 5개의 `document_id`·`pdf_page`, `retrieved_chunk_ids` 최대 20개, 64KB 이하)을 지킵니다.
- 검색 A/B/C를 같은 질문셋·적중 판정·필터 on으로 비교한 표가 있고, 후보·순위·점수·chunk_id를 질문별 JSONL로 남깁니다.
- 기본 구성(검색 B 또는 C)의 확장 질문셋 Hit@5가 2단계 D BM25(0.828) 이상이고, 공통 질문셋 Hit@5가 0.889 이상입니다.
- 답 없는 질문을 거절하면서 답 있는 질문의 부당 거절이 확장셋에서 1건 이하입니다.
- 공통 10문항 `--eval`의 P95가 10초 이하입니다(생성 시간을 남겨 두기 위한 검색 예산).
- `stage3_summary.md`에 비교표, 청킹 D/B 재판정, 기본 구성과 이유, 4단계로 넘길 사항이 있습니다.

## 3. 판정 규칙 (실험 전에 고정)

2단계 검토(보통 3)에서 지적된 대로, 결정 기준을 결과를 보기 전에 정합니다.

- **주 지표:** 확장 질문셋(Step 1 결과), 필터 on, 답 있는 질문의 MRR@10. 보조로 Hit@5와 Evidence 기준 적중(상위 5개 부모의 쪽에 gold가 있는지)을 봅니다.
- **동률:** 차이가 0.02 안이면 단순한 쪽을 고릅니다. 청킹은 B → D′ → D 순, 검색은 A → B → C 순으로 단순합니다.
- **청킹 재판정:** 주 기준 검색기는 Hybrid(검색 B)입니다. Hybrid에서 B가 D·D′보다 0.02 넘게 앞서면 기본값을 B로 되돌립니다.
- **비용·지연:** Re-ranking이 MRR을 0.02 넘게 올려도 질문당 검색 지연이 3초를 넘으면 후보 수를 줄여 다시 재고, 그래도 넘으면 채택하지 않습니다.
- **거절:** 임계값은 “확장셋 부당 거절 1건 이하” 안에서 답 없는 질문을 가장 많이 거절하는 값으로 정합니다. 비공개 평가는 답 있는 질문이 90%이므로 부당 거절을 더 무겁게 봅니다.

## 4. 검색 설계

| 항목 | 기본값 | 비교할 것 |
| --- | --- | --- |
| 색인 텍스트 | `embed_text` (절 경로 머리말 + 본문) | Vector에서 `text`만 쓴 경우(E1 재확인) |
| 모델 필터 | 질문 속 대상 모델 코드가 `applicable_models`에 하나라도 있는 청크만. 모델 코드가 없으면 필터 없음 | off는 참고 |
| 다중 모델 질문 | 모델별로 따로 검색해 RRF로 합침. 모델마다 상위 근거가 최소 1개 들어가게 함 | 합집합 필터 한 번 검색 |
| 임베딩 | 필수: `text-embedding-3-small`(OpenAI API, 1,536차원). Gemini: `gemini-embedding-2`(API, 1,536차원으로 줄여 받음). 로컬: `nlpai-lab/KURE-v1`(1,024차원) | 세 모델의 MRR·질문 임베딩 P95·비용 |
| Gemini 입력 형식 | `task_type` 대신 글 앞에 접두어를 붙임. 문서: `title: {절 경로} \| text: {본문}`, 질문: `task: search result \| query: {질문}`. 문서는 `embed_text`의 머리말 줄을 떼어 `title`에 넣음 | 접두어 없이 `embed_text`만 넣은 경우 |
| 벡터 저장소 | numpy 메모리 정확 검색(코사인). `data/.indexes/jb/` 아래에 `emb_{모델}_{청킹}.npy` + 메타 JSON으로 캐시 | — |
| BM25 | 2단계 설정 그대로 | — |
| Hybrid | RRF, k=60, 각 검색기 상위 50개 후보 | k 20·60, 후보 20·50·100, 가중 RRF(BM25:Vector 1:1, 1:2, 2:1) |
| Re-ranking | `BAAI/bge-reranker-v2-m3`로 Hybrid 상위 N개 재정렬. 입력은 작은 청크(D)의 `text` | N 20·30·50, 입력을 부모 텍스트로 바꾼 경우 |
| 근거 구성 | 상위 청크를 `parent_chunk_id`로 중복 제거해 상위 5개 부모 → evidence는 부모의 `document_id`·`pdf_page_start` | 작은 청크 쪽을 그대로 쓴 경우의 Evidence 적중 |
| `retrieved_chunk_ids` | 최종 순위의 작은 청크 ID 상위 20개 | — |
| 기록 | 질문마다 `request_id`, 단계(bm25/vector/hybrid/rerank)별 후보 ID·순위·점수, 단계별 소요 시간을 JSONL 한 줄로 | — |

## 5. Step별 작업 목록

### 실행 전 준비 (사람)

- 커밋하지 않은 `pipelines/jb/parse.py`·`README.md`를 커밋합니다(`stage2_review.md` 중요 1).
- `pipelines/jb/requirements.txt`에 `kiwipiepy==0.25.1`, `rank_bm25==0.2.2`, `tiktoken==0.14.0`을 추가합니다.
- 임베딩·Re-ranker 패키지를 `.venv`에 설치하고 requirements에 추가합니다: `openai`, `google-genai`, `sentence-transformers`(torch 포함), `python-dotenv`. WorkPlace 작업 안에서는 설치할 수 없습니다.
- 프로젝트 루트 `.env`에 `OPENAI_API_KEY`와 `GEMINI_API_KEY`(Google AI Studio에서 발급)를 넣습니다. `.env`는 루트 `.gitignore`에 이미 있습니다. 설명서 본문을 외부 API로 보내도 되는지 수업 정책을 확인합니다(안 되면 KURE-v1만으로 진행). 키 하나만 준비되면 그 모델만 진행합니다.
- KURE-v1(약 2.3GB)과 bge-reranker-v2-m3(약 2.3GB) 모델을 한 번 내려받아 Hugging Face 캐시에 둡니다. GPU 유무를 Step 3 결과에 적을 수 있게 알려 줍니다.
- Step 0과 Step 1은 동시에 돌려도 됩니다. Step 2 이후는 순서대로 실행합니다.

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 0 | 2단계 잔여 정리 (D′) | 짧은 작업 | 없음 | `chunk.py` 수정, `chunks_Dp.jsonl`, `compare_chunks.py --parents` |
| 1 | 평가셋 보강 | 짧은 작업 | 없음 | `artifacts/jb_eval.jsonl` 50문항 안팎 |
| 2 | 검색 모듈 뼈대와 BM25 | 짧은 작업 | 0 | `pipelines/jb/retrieve.py`, `artifacts/compare_retrieval.py` |
| 3 | 임베딩과 검색 A(Vector) | 긴 작업 | 1, 2, 준비 | `pipelines/jb/embed.py`, 임베딩 캐시, `compare_retrieval.md` |
| 4 | 검색 B(Hybrid RRF)와 청킹 재판정 | 짧은 작업 | 3 | RRF 구현, Hybrid 비교표, 기본 청킹 확정 |
| 5 | jb 실행 경로 연결과 거절 임계값 | 긴 작업 | 4 | `__init__.py` 교체, 검색 로그 JSONL |
| 6 | 검색 C(Re-ranking) | 짧은 작업 | 5 | Re-ranker 구현, A/B/C 비교표 |
| 7 | 3단계 결론과 기본 구성 고정 | 짧은 작업 | 6 | `stage3_summary.md`, README |
| 8 | 3단계 완료 검토 | 긴 작업 | 7 | `stage3_review.md` |

### Stage 3 - Step 0. 2단계 잔여 정리 (D′)

실행 한도: 짧은 작업

```text
청킹 D의 표 분할 문제를 고친 D′를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py와 pipelines/jb/__init__.py는 바꾸지 않습니다. 실행은 .venv/Scripts/python.exe를 사용합니다. 참고: pipelines/jb/artifacts/stage2_review.md 3.2절 보통 2, stage2_summary.md 6절.

[할 일]
1. chunk.py에 --strategy Dp를 추가합니다. D와 같되 split_parent_d·cascade·split_long_line에서:
   - 표 조각의 첫 행이 첫 칸이 빈 이어지는 행이면, 첫 칸이 비어 있지 않은 가장 가까운 앞 행의 행 머리 칸(모델 조건 포함)을 다시 채웁니다.
   - 조각 끝에 남은 모델 그룹 소제목 줄은 다음 조각의 첫 줄로 넘깁니다.
   - 예산을 넘는 긴 표 행은 글자 단위가 아니라 "•" 항목 경계로 자르고, 조각마다 행 머리를 붙입니다.
   D의 기존 동작과 기본값(--strategy D)은 바꾸지 않습니다.
2. artifacts/check_condition_split.py에 "조각 끝 모델 그룹 줄"과 "글자 단위 절단" 검사를 추가합니다.
3. artifacts/compare_chunks.py에 --parents 옵션을 추가해 부모 파일을 명시합니다. 지정하지 않으면 지금처럼 동작합니다.

[실행]
- chunks_Dp.jsonl을 만들고 check_chunks.py(chunks_D.jsonl과 비교, --determinism)와 check_condition_split.py로 점검합니다.
- INKJET p61·p397 사례를 D와 D′에서 나란히 보여 줍니다.
- compare_chunks.py로 B·D·D′를 bm25/tfidf, 필터 on, 두 질문셋에서 비교합니다.

[완료 기준] D′의 청크 수·토큰 분포, 조건 분리 검사 건수(D 대 D′), 지표표를 결과 요약에 적어 주세요. 부모가 같은 B 청크인지(parent_chunk_id 누락 0)도 확인합니다.
```

### Stage 3 - Step 1. 평가셋 보강

실행 한도: 짧은 작업

```text
pipelines/jb/artifacts/jb_eval.jsonl을 50문항 안팎으로 늘려 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 기존 32문항은 id와 내용을 그대로 두고, 늘리기 전 파일은 artifacts/jb_eval_stage2.jsonl로 복사해 둡니다. PDF는 data/ 아래 두 파일을 pymupdf로 읽습니다.

[구성] 목표 비율(사양 25 / 사용법·오류 25 / 유사 모델 20 / 복합 조건 20 / 답 없음 10)에 맞춥니다. 지금은 사양·설정 13, 사용법·오류 7, 유사 모델 5, 복합 조건 4, 답 없음 3입니다. 사양 문항은 더하지 않고, 대략 사용법·오류 +6, 유사 모델 +5, 복합 조건 +6, 답 없음 +2를 새로 만듭니다.
- 유사 모델: DCP-T830DW 대 DCP-T835DW, MFC-L2805DW 대 MFC-L2885DW처럼 같은 PDF 안에서 기능 유무나 절차가 다른 경우. "차이 없음"이 답인 문항 1개 포함
- 복합 조건: 질문에 모델이 2개 이상이거나, 조건(유선/무선, 용지 종류, 화면 종류)에 따라 답이 갈리는 문항. 두 절에 걸친 답 2개 포함
- 답 없음: 설명서에 없는 정보, 범위 밖 모델(예: MFC-L2920DW) 질문 1개 포함
- 2단계 놓친 질문(N04·E07)과 비슷한 "사양표 항목명과 다른 말로 묻는" 문항은 사양이 아니라 사용법 쪽으로 2개만

[형식] 기존과 같습니다. gold는 답이 실제로 있는 쪽만 적고, 보조 쪽은 넣지 않습니다.
[주의] 설명서 문장을 베끼지 않고 실제 사용자 말투로 씁니다(18자 이상 같은 구절 0건을 스크립트로 확인).
[완료 기준] 유형별 개수표와 목표 비율 대비, 신규 문항마다 gold 쪽에서 찾은 핵심어를 결과 요약에 적어 주세요.
```

### Stage 3 - Step 2. 검색 모듈 뼈대와 BM25

실행 한도: 짧은 작업

```text
pipelines/jb/retrieve.py를 새로 만들어 청크 검색의 공통 부분을 넣고, 검색 비교 하네스를 만들어 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py와 pipelines/jb/__init__.py는 아직 바꾸지 않습니다. 설계는 docs/jb-stage3-retrieval-tasks.md 4절을 따릅니다.

[retrieve.py]
- load_chunks(chunks_path, parents_path): 작은 청크와 부모 맵을 읽고, 모든 parent_chunk_id가 부모에 있는지 검사합니다(B를 검색 단위로 쓸 때는 parents 없이 자기 자신이 부모).
- question_models(question): __init__.py의 MODEL 정규식으로 대상 모델 10개만 뽑습니다(범위 밖 코드는 따로 돌려줌).
- model_mask(chunks, models): 필터 on/off.
- BM25Retriever: artifacts/compare_chunks.py의 make_bm25_tokenizer와 같은 토큰화로 embed_text를 색인하고 search(query, mask, k)가 (chunk_index, score) 목록을 돌려줍니다. compare_chunks.py는 이 클래스를 가져다 쓰도록 바꾸고, 바꾼 뒤 compare_chunks.md의 BM25 수치가 그대로인지 확인합니다.
- to_evidence(ranked, chunks, parents, k=5): 부모 기준 중복 제거 → evidence 목록과 retrieved_chunk_ids(최대 20).
- 검색 결과 기록용 dict 형식(단계별 후보 ID·순위·점수·소요 시간).

[artifacts/compare_retrieval.py]
- 옵션: --chunks, --parents, --questions(여러 개), --retriever(bm25부터, 이후 Step에서 vector·hybrid·rerank 추가), --model-filter on off, --out, --log(질문별 JSONL)
- 적중 판정과 지표는 compare_chunks.py와 같게 하고, 여기에 Evidence@5(부모 쪽 범위에 gold가 있는지)와 질문당 검색 시간 중앙값·P95를 더합니다.

[완료 기준] compare_retrieval.py bm25 결과가 compare_chunks.py의 D·B bm25 수치와 같은지 표로 보여 주고, 새 질문셋(Step 1)의 bm25 기준선을 결과 요약에 적어 주세요.
```

### Stage 3 - Step 3. 임베딩과 검색 A(Vector)

실행 한도: 긴 작업

```text
임베딩 백엔드와 Vector 검색을 만들고 청킹 D·D′·B에서 비교해 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py와 __init__.py는 아직 바꾸지 않습니다. API 키는 프로젝트 루트 .env에서 읽고, 키 값을 출력하거나 파일에 쓰지 않습니다.

[pipelines/jb/embed.py]
- Embedder 인터페이스: name, dim, embed_documents(texts), embed_query(text)
- OpenAIEmbedder: text-embedding-3-small. 배치 처리, 네트워크·5xx 오류만 재시도, 사용 토큰 수를 돌려줌
- GeminiEmbedder: google-genai(from google import genai)로 gemini-embedding-2. output_dimensionality=1536. task_type은 쓰지 않고 접두어를 붙입니다. 문서는 embed_text의 머리말 줄을 떼어 "title: {절 경로} | text: {본문}", 질문은 "task: search result | query: {질문}" 형식입니다. 줄인 차원의 정규화 여부와 관계없이 우리 쪽에서 한 번 더 정규화합니다. 배치 처리, 429·5xx·네트워크 오류만 재시도, 응답에 토큰 수가 있으면 기록합니다.
- LocalEmbedder: sentence-transformers로 nlpai-lab/KURE-v1. 장치(cpu/cuda)를 출력
- 패키지나 키가 없으면 그 백엔드는 건너뛰고 이유를 출력합니다.
- 연결 확인: python -m pipelines.jb.embed --check [--embedder openai gemini kure]. 모델마다 ① 패키지 버전 ② 짧은 문장 임베딩 성공(인증·로딩, 오류면 401/429/네트워크를 구분해 출력) ③ 차원(1,536 / 1,536 / 1,024) ④ 길이 1 확인 ⑤ "종이가 끼었어요"와 "용지 걸림 해결"의 유사도가 "무선 LAN 설정"보다 높은지 ⑥ 같은 문장 두 번의 코사인(0.999 이상) ⑦ 호출 시간을 표로 출력합니다. 키 값은 출력하지 않습니다.
- 캐시: data/.indexes/jb/emb_{모델}_{청킹}.npy와 같은 이름의 .json(chunk_id 순서, 모델, 차원, 청크 파일 SHA-256, 만든 시각). 청크 파일 해시가 같으면 다시 임베딩하지 않습니다.

[retrieve.py] VectorRetriever: 정규화한 벡터의 내적(코사인)으로 정확 검색, 모델 마스크 적용.

[compare_retrieval.py] --retriever vector, --embedder openai gemini kure 추가.

[실행]
0. embed --check로 세 모델의 연결 상태를 먼저 확인하고 표를 결과 요약에 붙입니다. 실패한 모델은 이유를 적고 나머지로 진행합니다.
1. D·D′·B를 연결된 임베딩으로 모두 색인하고, 걸린 시간과 API 토큰·예상 비용을 기록합니다(단가는 실행 시점 공식 가격표 기준으로 적고 출처를 남김).
1-1. Gemini는 기본 청킹 하나에서 접두어를 붙인 경우와 embed_text만 넣은 경우를 비교합니다.
2. 두 질문셋, 필터 on/off로 vector를 bm25와 비교합니다.
3. E1 재확인: 기본 청킹 하나에서 embed_text 대신 text를 임베딩한 경우를 비교합니다.
4. N04·N01·E07·E04·Q08의 bm25 대 vector 순위를 따로 표로 냅니다.

[완료 기준] 임베딩 모델 × 청킹 × 필터 지표표, 질문 임베딩 P95, 색인 비용을 compare_retrieval.md와 결과 요약에 적어 주세요. 임베딩 캐시(.npy)는 data/.indexes 아래에만 두고 Git에 올라가지 않는지 확인합니다.
```

### Stage 3 - Step 4. 검색 B(Hybrid RRF)와 청킹 재판정

실행 한도: 짧은 작업

```text
BM25와 Vector를 RRF로 합친 Hybrid 검색을 만들고, 청킹 기본값을 다시 판정해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 판정 규칙은 docs/jb-stage3-retrieval-tasks.md 3절을 그대로 따릅니다.

[retrieve.py]
- HybridRetriever(bm25, vector, k_rrf=60, candidates=50, weights=(1, 1)): 각 검색기 상위 candidates개를 RRF로 합칩니다. 결과에 단계별 순위·점수를 함께 남깁니다.
- 다중 모델 질문: 모델별로 따로 검색해 RRF로 합치고, 모델마다 상위 5개 부모 안에 근거가 1개 이상 들어가게 합니다.

[실행]
1. Step 3에서 더 나은 임베딩 모델 하나로, D·D′·B × hybrid를 두 질문셋·필터 on에서 비교합니다.
2. 기본 청킹에서 k_rrf(20, 60), candidates(20, 50, 100), weights(1:1, 1:2, 2:1)를 바꿔 봅니다. 확장셋에 맞춰 너무 세밀하게 고르지 말고, 0.02 안의 차이는 기본값을 유지합니다.
3. 다중 모델 질문만 따로 모아 "모델별 검색 후 합침" 대 "합집합 필터 한 번 검색"을 비교합니다.

[결정] 3절 규칙으로 기본 청킹(D·D′·B)과 Hybrid 설정을 정하고, chunk.py 기본값을 바꿔야 하면 바꾼 뒤 chunks.jsonl을 다시 만듭니다(바꾸지 않으면 그대로).
[완료 기준] Hybrid 지표표, 파라미터 표, 청킹 판정 결과와 근거를 결과 요약에 적어 주세요.
```

### Stage 3 - Step 5. jb 실행 경로 연결과 거절 임계값

실행 한도: 긴 작업

```text
pipelines/jb/__init__.py의 build_index·search·answer를 청크 Hybrid 검색으로 바꿔 주세요. main.py는 바꾸지 않습니다. 응답 형식은 docs/project-plan.md의 Team Agent API 규격을 지킵니다.

[build_index(data_dir)]
- PDF SHA-256 검사는 유지합니다.
- pipelines/jb/artifacts/chunks.jsonl과 부모 파일이 없으면 parse → chunk를 차례로 실행해 만들고, 있으면 그대로 씁니다(청크 파일의 SHA-256을 출력).
- BM25 색인과 임베딩(Step 4에서 정한 모델)을 만들어 data/.indexes/jb/ 아래에 저장합니다. 이전처럼 임시 파일에 쓴 뒤 바꿔 끼워, 실패해도 이전 색인이 남게 합니다. index_run_id(청크 해시 + 임베딩 모델 + 설정의 짧은 해시)를 메타에 기록합니다.

[search / answer]
- search(question)는 Hybrid 결과(작은 청크 순위)를 돌려줍니다.
- answer(question):
  - evidence: 부모 기준 중복 제거한 상위 5개의 document_id·pdf_page_start
  - retrieved_chunk_ids: 작은 청크 상위 20개
  - answer: 저소음 모드 추출 답변은 그대로 두고, 그 밖에는 "설명서 {title} ({printed_page}쪽, PDF {pdf_page}쪽)을 확인하세요"처럼 상위 근거를 안내하는 문장(LLM은 4단계). 빈 문자열 금지
  - 거절: 질문의 모델이 모두 범위 밖이거나, 1위 점수가 임계값보다 낮으면 abstained true, evidence []
  - 오류 구분: 색인 없음(FileNotFoundError), 임베딩 API 실패(검색 오류 문구, BM25만으로 대체할지 여부 기록)
- 질문마다 검색 로그를 data/.logs/jb/retrieval.jsonl에 한 줄씩 씁니다(질문 원문, request_id가 있으면 포함, 단계별 후보·점수·시간). data/.logs는 Git에 올라가지 않는지 확인합니다.

[거절 임계값] 확장셋에서 1위 점수(RRF 점수와 Vector 코사인 둘 다)를 답 있음/없음으로 나눠 분포를 보고, 3절 규칙으로 정합니다. 사용한 신호와 값을 상수로 두고 근거를 주석 한 줄로 남깁니다.

[실행]
- main.py --pipeline jb --build, --question "DCP-T730DW 저소음 모드 설정 방법"(1단계와 같은 답·425쪽), --eval eval/practice-questions.jsonl(형식·P95), 확장셋으로 거절 정확도
- --serve를 띄워 /health와 /agent/invoke를 한 번씩 호출하고 응답 크기를 확인합니다.
- tests/ 실행

[완료 기준] 공통 10문항의 evidence 적중, 확장셋 거절 혼동표(답 있음/없음 × 거절/응답), P95, 응답 예시 1개를 결과 요약에 적어 주세요.
```

### Stage 3 - Step 6. 검색 C(Re-ranking)

실행 한도: 짧은 작업

```text
Hybrid 결과를 bge-reranker-v2-m3로 다시 정렬하는 검색 C를 만들고 A/B/C를 비교해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. sentence-transformers가 없으면 구현만 하고 실행할 수 없다는 사실을 결과에 적습니다.

[retrieve.py] Reranker(model="BAAI/bge-reranker-v2-m3", top_n=30): CrossEncoder로 (질문, 작은 청크 text) 점수를 매겨 상위 top_n을 재정렬합니다. 모델은 프로세스에서 한 번만 불러옵니다. 장치와 배치 크기를 출력합니다.

[실행]
1. compare_retrieval.py --retriever rerank로 top_n 20·30·50, 입력 텍스트(작은 청크 text / 부모 text)를 비교합니다.
2. 두 질문셋·필터 on에서 검색 A(Vector)·B(Hybrid)·C(Hybrid + Re-ranking) 최종 비교표를 만듭니다. 질문당 검색 시간 중앙값·P95를 단계별(BM25, 질문 임베딩, Vector, RRF, Re-rank)로 나눕니다.
3. Re-ranking으로 순위가 크게 바뀐 질문(좋아진 것·나빠진 것 각 3개)을 적습니다.
4. 3절 규칙으로 C를 기본 구성으로 쓸지 정합니다. 채택하면 __init__.py의 answer 경로에 설정 하나로 켜고 끌 수 있게 연결합니다. Re-ranker 점수를 거절 신호로 쓰면 임계값을 다시 정합니다.

[완료 기준] A/B/C 비교표, 단계별 지연표, 채택 여부와 근거를 compare_retrieval.md와 결과 요약에 적어 주세요.
```

### Stage 3 - Step 7. 3단계 결론과 기본 구성 고정

실행 한도: 짧은 작업

```text
3단계 결과로 기본 검색 구성을 고정하고 결론을 정리해 주세요. 수정은 pipelines/jb/ 안에서만 합니다.

[할 일]
1. __init__.py의 기본 설정(청킹, 임베딩 모델, Hybrid 파라미터, Re-ranking 사용 여부, 거절 임계값)을 한곳의 상수로 모으고 Step 4·6 결정과 맞는지 확인합니다.
2. 깨끗한 상태 재현: data/.indexes/jb/를 다른 이름으로 옮긴 뒤 main.py --pipeline jb --build를 다시 실행해 같은 index_run_id와 같은 --eval 결과가 나오는지 확인하고, 원래 폴더를 되돌립니다.
3. pipelines/jb/README.md에 3단계 명령, 필요한 패키지·환경 변수, 산출물, 색인 위치를 추가합니다. requirements.txt에 3단계 패키지가 버전과 함께 있는지 확인합니다(없으면 "사람이 할 일"에 적음).
4. pipelines/jb/artifacts/stage3_summary.md를 씁니다.
   - 검색 A/B/C × 청킹 × 임베딩 지표표(두 질문셋, 필터 on/off), 단계별 지연, 색인 비용
   - 청킹 D/D′/B 재판정 결과, 기본 구성과 이유, 3단계 완료 기준(문서 2절) 충족 여부
   - 거절 임계값과 혼동표, 남은 놓치는 질문과 원인
   - 4단계로 넘길 사항: LLM에 넘길 근거 형식(부모 text·절 경로·쪽), 근거 토큰@5, 쿼리 리라이트·캐싱 후보, 추가 임베딩 모델 비교 방법, DB(pgvector) 이전 시 필요한 필드

[완료 기준] stage3_summary.md, README 갱신, 재현 확인 결과를 결과 요약에 적어 주세요.
```

### Stage 3 - Step 8. 3단계 완료 검토

실행 한도: 긴 작업

```text
docs/jb-stage3-retrieval-tasks.md의 Stage 3 - Step 0~7이 완료 기준대로 끝났는지 검토하고 결과를 pipelines/jb/artifacts/stage3_review.md에 정리해 주세요. 검토만 하고 기존 산출물은 고치지 않습니다. 재실행 결과와 검토용 스크립트는 pipelines/jb/artifacts/review3/ 아래에 씁니다. 형식과 판정 기준(완료 / 부분 완료 / 미완료 / 사람 작업 대기, 문제는 중요 / 보통 / 사소)은 docs/jb-stage1-review-task.md와 같습니다.

[확인 항목]
- 공통: 바뀐 파일이 pipelines/jb/ 안에만 있는지, main.py 변경 없음, requirements.txt에 2·3단계 패키지, 깨끗한 체크아웃에서 parse → chunk → build가 되는지
- Step 0: D′ 결정성, 조건 분리 검사 건수, D 기본 동작 불변
- Step 1: 문항 수·유형 비율, 신규 문항 gold 쪽 PDF 대조(표본 10개 이상), 베끼기 0
- Step 2~4: compare_retrieval의 bm25가 compare_chunks와 같은지, embed --check 재실행 결과(모델별 차원·정규화·유사도), Gemini 문서·질문 접두어가 지시대로인지, 임베딩 캐시 무효화(청크 해시) 동작, RRF 구현을 손으로 계산한 예 1개와 대조, 청킹 판정이 3절 규칙대로인지
- Step 5: API 규격(빈 answer 0, evidence 5개 이하·정수 pdf_page, retrieved_chunk_ids 20개 이하, 64KB), 거절 혼동표 재계산, 범위 밖 모델 질문 처리, 색인 실패 시 이전 색인 유지, 로그 형식
- Step 6: A/B/C 수치 재실행 일치, 지연표
- Step 7: summary 수치 = compare_retrieval.md, 재현 확인
- 저장소와 보안: 임베딩 캐시·로그·청크·평가셋이 Git 무시 대상인지, .env와 API 키가 코드·로그·md에 없는지, 올려야 할 스크립트가 추적되는지(pipelines/jb/.gitignore 예외)
- 통합: main.py --pipeline jb --build/--question/--eval/--serve, tests/ 실행

[완료 기준] stage3_review.md에 Step별 판정 표, "중요" 문제 목록, 4단계로 넘길 사항이 있어야 합니다.
```

## 6. 일정

| 시점 | Step | 비고 |
| --- | --- | --- |
| 11/22(일) 저녁 | 준비(커밋·설치·키), Step 0·1(동시), Step 2 | 패키지 설치와 parse.py 커밋이 먼저 |
| 11/23(월) 오전 | Step 3·4 | 임베딩 색인이 가장 오래 걸림(KURE-v1 CPU면 수십 분 추정) |
| 11/23(월) 오후 | Step 5 | 첫 공식 제출은 Step 5가 끝난 검색 B 구성으로 가능. 답변 문장이 근거 안내뿐이라 정답 점수는 낮고 Evidence 점수 위주(LLM 연결은 4단계) |
| 11/24(화) | Step 6·7·8, 4단계(LLM 답변) 시작 | 프로젝트 계획의 11/24~25 A/B/C 비교와 겹침 |

- `pipelines/jb/` 바로 아래의 새 모듈(`retrieve.py`, `embed.py`)은 `.gitignore` 예외가 필요 없습니다. `artifacts/compare_retrieval.py`는 `pipelines/jb/.gitignore`에 예외 줄을 추가해야 Git에 올라갑니다.
- 11/23 첫 제출을 LLM 없이 할지, 4단계의 최소 생성(근거 요약 한 번 호출)을 Step 5에 앞당겨 붙일지는 Step 4가 끝난 뒤 정합니다. 프로젝트 계획은 첫 제출을 "B. Hybrid + 생성"으로 잡았습니다.
