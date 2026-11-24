# sa 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개는 [팀 README](../../README.md)에 나온 위치에 둡니다. 팀 연습 질문은 저장소의 `eval/practice-questions.jsonl`을 사용합니다.

답변을 생성하려면 수업에서 허용한 OpenAI API 키를 환경 변수 `OPENAI_API_KEY`에 설정하거나, 이 폴더의 `.env.example`을 `.env`로 복사해 값을 넣습니다. 생성 모델은 `gpt-6-luna`로 고정합니다. `SA_OPENAI_MODEL` 또는 `OPENAI_MODEL`에 다른 모델을 설정하면 실행을 중단합니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/sa/requirements.txt
& $ragPython main.py --pipeline sa --build
& $ragPython main.py --pipeline sa --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline sa --eval eval/practice-questions.jsonl
& $ragPython main.py --pipeline sa --serve --host 127.0.0.1 --port 8001
```

- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- 기본 검색은 PDF 페이지 단위 BM25입니다. 질문의 모델명이 본문에 적힌 페이지를 우선합니다. 기존 TF-IDF는 `SA_RETRIEVER=tfidf`, BM25와 `text-embedding-3-small` 벡터 순위를 RRF(k=60)로 합치는 Hybrid는 `SA_RETRIEVER=hybrid`로 선택합니다. Hybrid를 쓰기 전 `python -m pipelines.sa.retrieval_compare`를 한 번 실행해 현재 페이지 인덱스와 일치하는 임베딩 캐시를 준비해야 합니다. `python -m pipelines.sa.structured --build`는 제목·모델 구역·단계 경계를 사용한 부모/자식 인덱스를 만들며 `SA_RETRIEVER=structured`로 선택합니다. 환경 변수가 `.env` 설정에 우선합니다.
- BM25에서 `SA_SPEC_BOOST=1`은 사양 구역 가산점(A)을, `SA_LLM_RERANK=1`은 Luna 재순위(B)를 켭니다. 두 옵션 모두 기본값은 `0`입니다. A는 PDF의 상단 경로를 같은 문서 안의 다음 쪽에 이어 붙여 사양 구역을 표시합니다. 기존 인덱스에서는 저장된 페이지 텍스트에서 이 정보를 계산합니다.
- 답변 생성은 질문과 상위 5개 청크를 전송합니다. B를 켜면 먼저 질문과 후보 최대 20개를 Luna에 보내 5개를 선택합니다. 선택에 실패하면 기존 후보 순위 상위 5개로 답변하고, API에서 반환한 재순위 사용량을 포함합니다. 외부 모델에 설명서 일부를 보낼 수 있는 수업 정책과 자료 이용 조건을 확인하세요. `artifacts/answer_key.md`는 로컬 평가용입니다.
- 생성 모델이 선택한 청크 ID를 실제 검색 결과와 대조해 문서 ID와 PDF 기준 페이지를 반환합니다. 근거가 부족하거나 인용 ID를 확인할 수 없으면 `abstained: true`와 빈 `evidence`를 반환합니다. 키 누락이나 API 오류는 실행 오류로 표시됩니다.
- 서버는 요청을 받기 전에 기존 페이지 인덱스와 BM25 데이터를 메모리에 올립니다.
- Agent API v2의 `usage`에는 실제 생성 모델과 API가 돌려준 입력·출력 토큰 수를 기록합니다. 검색 결과가 없어 모델을 호출하지 않은 거부는 0토큰입니다. `embedding_model`에는 공지의 모델 ID인 `text-embedding-3-small`을 반환하며, 기본 BM25 검색은 임베딩 호출을 사용하지 않습니다.
- 생성 한도는 1,600토큰입니다. 응답이 잘려서 구조화된 답변을 읽을 수 없으면 사용량과 함께 답변 보류를 반환합니다. 429·5xx·타임아웃은 같은 요청 시간 안에서 한 번만 재시도합니다. 검색·재순위·생성에 49초의 공통 마감 시간을 사용하며, 재순위는 최대 15초를 사용합니다.
- PDF의 버튼 전용 글꼴에서 ▲·▼·▶를 복원합니다. 기존 인덱스는 검색 결과에 깨진 글자가 의심되는 경우 해당 PDF 페이지를 다시 읽습니다. 인덱스를 새로 빌드하면 이 보정이 색인 텍스트에 반영됩니다.
- 검색 인덱스는 `data/.indexes/sa/`에 저장됩니다. 로컬 실험 결과는 `pipelines/sa/artifacts/`에 두세요.
- 기준 실행을 완료한 뒤 `python -m pipelines.sa.baseline --retriever bm25`로 BM25 답변을 평가합니다. 이미 저장한 실행을 다시 채점할 때는 `--score-only`를 추가하세요.
- `python -m pipelines.sa.spec_experiment --output pipelines/sa/artifacts/spec_experiment_run`으로 기존·A·B·A+B의 검색을 비교하고 Hit@5가 가장 높은 조합으로만 20개 답변을 생성합니다. 검색만 보려면 `--search-only`, 같은 출력 폴더의 검색 결과에 이어 답변만 실행하려면 `--answers-only`를 사용하세요.

## Day-2 공개 자료 v2 (2026-11-24)

공식 빠른 설정 가이드 `data/QSG-INKJET-CVT830.pdf`(7쪽), `data/QSG-LASER-CVL2480.pdf`(2쪽)를 추가 지원합니다. 공지의 SHA-256과 쪽 수를 검사합니다. 기존 설명서 2개와 기존 인덱스는 보존하며, v2는 `data/.indexes/sa/pages_v2.json.gz`에 별도로 빌드합니다. 기본 설정은 v1입니다. 아래 환경 변수는 같은 터미널에서 빌드·검색·서버에 동일하게 적용하세요.

```powershell
$ragPython = '.\pipelines\sa\.venv\Scripts\python.exe'
$env:SA_DATASET_VERSION = 'v2'
$env:SA_RETRIEVER = 'bm25'
& $ragPython main.py --pipeline sa --build
& $ragPython -m pipelines.sa.day2_check
& $ragPython main.py --pipeline sa --question 'MFC-T930DW 빠른 설정에서 전화선은 어느 표시의 콘센트에 꽂나요?'
```

- v2는 4개 문서, 총 1,108쪽입니다. pdf_page는 각 PDF에서 1부터 다시 세며 문서 ID는 파일 이름에서 `.pdf`를 뺀 값입니다. PDF·추출물·인덱스는 Git에서 제외됩니다.
- 현재 v2는 페이지 BM25/TF-IDF를 지원합니다. v1용 Hybrid 캐시나 구조화 인덱스를 잘못 쓰지 않도록 v2에서 해당 검색기를 선택하면 오류를 반환합니다. 생성은 기존 gpt-6-luna 및 usage 계약을 유지합니다. BM25는 임베딩 API를 호출하지 않습니다. 실제 Day-2 모델 사용 해석과 Preflight 통과는 별도 확인해야 합니다.
- 가이드의 적용 모델 목록은 검색 후보 정렬에만 사용합니다. 개별 절차의 모델·LCD·터치스크린·연결 조건이나 기능 지원을 보증하지 않습니다.
- QSG 5질문으로 기대 페이지 검색을 확인했습니다. 첫 실행은 4/5였고, 본문에 모델명이 없는 가이드 후속 페이지도 검색 후보로 유지하도록 보완한 뒤 같은 질문에서 5/5였습니다. 수정에 사용한 진단 질문이며 블라인드 성능·답변 정답률이 아닙니다. `artifacts/day2_check.json`에 결과를 기록합니다.
- 빠른 설정 가이드의 그림 속 버튼과 단계 이동 번호 일부는 텍스트로 빠집니다. 특히 잉크젯 3~7쪽과 레이저 2쪽의 모델별 분기·그림을 포함한 절차는 아직 추출 및 답변 정확성 검증이 필요합니다. 원본 화면의 무선 설정 안내를 대조했지만 이미지 기호 복원은 미완료입니다.
- 공용 `eval/compare_pipelines.py`는 아직 기존 문서 ID 2개만 허용합니다. sa 폴더에 둔 v2 실행 래퍼를 사용하면 QSG 인용을 잘못된 문서로 채점하지 않습니다. 공용 파일을 수정하지 않습니다.

```powershell
& $ragPython -m pipelines.sa.day2_compare --pipelines sa --questions eval/dev-questions.jsonl
```

실제 생성 답변·각 주장별 출처·토큰·P95는 아직 v2 전체 경로에서 검증하지 못했습니다. 모델 API 연결이 가능한 환경에서 재실행하고 11/24 이후 Portal Preflight도 다시 실행해야 합니다. 기존 5문항 회귀와 새 가이드 질문을 함께 확인한 뒤 제출 후보 설정을 결정합니다.
