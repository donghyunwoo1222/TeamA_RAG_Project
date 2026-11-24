# v2 Hybrid 검색 (opt-in) 실행 안내

2026-11-24 · Claude 구현 · 기본값은 그대로 `SA_RETRIEVER=bm25`입니다.

## 무엇이 바뀌었나

- `SA_DATASET_VERSION=v2`에서 `SA_RETRIEVER=hybrid`를 쓸 수 있게 했습니다. 전에는 v2에서 hybrid를 막아 두었습니다.
- Hybrid는 v2 페이지 BM25 순위와 `text-embedding-3-small` 벡터 순위를 RRF(k=60)로 합친 뒤, 기존 모델 필터를 그대로 적용합니다.
- 검증 청크(`SA_VALIDATED_CONTEXT=1`)의 병합 규칙은 바꾸지 않았습니다. 검색 결과 상위 5쪽을 넘기는 방식도 같습니다.
- v2 벡터는 새 파일 `data/.indexes/sa/embeddings_v2.sqlite3`(범위 `pages_v2`)에만 저장합니다. v1 캐시 `retrieval_embeddings.sqlite3`는 v2에서 읽지 않습니다.
- 벡터 파일이 현재 `pages_v2.json.gz` 텍스트와 한 글자라도 다르면, API를 호출하기 전에 오류로 멈춥니다.
- hybrid 요청마다 질문 임베딩 API를 1회 호출합니다. 호출이 실패하면 BM25로 몰래 바꾸지 않고 오류를 냅니다.
- `v2 structured`는 그대로 막혀 있습니다.

새 파일: `embed_v2.py`, `hybrid_v2_compare.py`, `test_hybrid_v2.py`, 이 안내서
수정 파일: `__init__.py`(v2 hybrid 허용, 캐시 위치 분리, 비교용 `query_vector` 인자), `hybrid.py`(범위별 캐시 읽기, 여러 문장 임베딩 함수)

## 실행 순서 (저장소 최상위 PowerShell)

```powershell
$env:SA_DATASET_VERSION = 'v2'
$py = '.\pipelines\sa\.venv\Scripts\python.exe'

# 0) 오프라인 테스트 (API 호출 없음)
& $py -m pytest -q pipelines/sa/test_hybrid_v2.py pipelines/sa/test_hybrid.py pipelines/sa/test_api_v2.py pipelines/sa/test_validated.py

# 1) v2 1,108쪽 임베딩 만들기 (실제 API 호출, 1회만 필요)
& $py -m pipelines.sa.embed_v2 build
& $py -m pipelines.sa.embed_v2 check

# 2) 검색만 비교 (생성 호출 없음, 질문 임베딩만 호출)
& $py -m pipelines.sa.hybrid_v2_compare

# 3) 답변까지 비교 (gpt-6-luna를 질문 수 × 2번 호출)
& $py -m pipelines.sa.hybrid_v2_compare --generate
```

- 1)의 결과는 `pipelines/sa/artifacts/embeddings_v2_build.json`에 남습니다. API 호출 수, 이번 실행 토큰, 예상 비용이 들어 있고 키는 기록하지 않습니다.
- 2)·3)의 결과는 `pipelines/sa/artifacts/hybrid_v2/compare_search.md`, `compare_generate.md`와 같은 이름의 `.jsonl`입니다.
- 처음 보는 문제만 보려면 `--only NEW30`을 붙입니다.
- HOLD20은 이전 구현에 사용한 튜닝 세트라서 보고서에서 '기존(튜닝에 사용)'으로 따로 표시합니다.

## 서버로 hybrid 후보를 띄울 때

```powershell
$env:SA_DATASET_VERSION = 'v2'
$env:SA_RETRIEVER = 'hybrid'
$env:SA_VALIDATED_CONTEXT = '1'
& $py main.py --pipeline sa --serve --host 127.0.0.1 --port 8011
```

`embeddings_v2.sqlite3`가 없거나 인덱스와 맞지 않으면 서버가 시작 전에 멈춥니다. 응답의 `usage` 형식은 바꾸지 않았습니다. 질문 임베딩 토큰은 비교 스크립트의 `measured_usage`에 기록됩니다.

## 아직 확인하지 않은 것

- 실제 API로 1,108쪽 임베딩을 만든 결과와 비용
- 실제 데이터에서 BM25 대비 정답·출처·각주·보류 판단의 차이
- Preflight에서의 응답 시간(질문 임베딩 1회가 추가됨)

위 세 가지는 이 PC에서 1)~3)을 실행한 뒤 결과 파일로 판단합니다.
