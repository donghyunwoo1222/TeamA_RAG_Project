# dh 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개는 [팀 README](../../README.md)에 나온 위치에 둡니다. 팀 연습 질문은 저장소의 `eval/practice-questions.jsonl`을 사용합니다.

`OPENAI_API_KEY`를 두 모델에 접근할 수 있는 키로 현재 PowerShell 세션이나 배포 환경에 설정합니다. `.env.example`은 변수 이름을 공유하는 예시입니다.

```powershell
python -m venv pipelines/dh/.venv
$ragPython = '.\pipelines\dh\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/dh/requirements.txt
$env:DH_MODE = 'official'
& $ragPython main.py --pipeline dh --build
& $ragPython main.py --pipeline dh --eval eval/practice-questions.jsonl
& $ragPython main.py --pipeline dh --serve --host 127.0.0.1 --port 8001
```

- `DH_MODE=official`은 `text-embedding-3-small`로 페이지와 질문을 임베딩합니다. TF-IDF 후보와 의미 검색 후보를 `gpt-6-luna`에 전달해 답변과 인용을 생성합니다. `usage`의 모델 ID와 생성 토큰 수는 API 응답에서 읽습니다.
- `DH_MODE=offline`은 기존 TF-IDF와 추출 답변을 실행하며 `usage` 값은 모두 `null`입니다. 기본값 `auto`는 `OPENAI_API_KEY`가 있으면 공식 경로를, 없으면 오프라인 경로를 사용합니다. 제출 후보 서버는 `official`을 명시합니다.
- `DH_DATA_DIR`로 PDF와 인덱스의 상위 폴더를 지정할 수 있습니다. 기본 경로는 저장소의 `data/`입니다. 공식 인덱스는 `.indexes/dh/pages.official.json.gz`, 오프라인 인덱스는 `.indexes/dh/pages.json.gz`입니다. 빌드, 평가, 서버 실행에 같은 데이터 경로를 사용합니다.
- 공식 검색에서 `DH_SEARCH_SUPPLEMENT`의 기본값은 `off`입니다. 실험하려면 실행 셸에서 `$env:DH_SEARCH_SUPPLEMENT = 'on'`을 설정하세요. ON은 TF-IDF 상위 20쪽까지 후보를 넓히고 설명서 표현과 모델 적용 범위로 다시 정렬합니다. 동일한 페이지 수를 유지하며 최대 두 쪽을 교체합니다. 원질문, 인덱스, 모델 호출 횟수는 유지합니다.

다른 터미널에서 `GET http://127.0.0.1:8001/health`와 `POST http://127.0.0.1:8001/agent/invoke`를 확인합니다. POST는 `Content-Type: application/json`과 `question`, `request_id`가 있는 UTF-8 JSON을 보냅니다.

Portal Preflight에서는 Runner가 접근하는 기본 URL로 두 경로의 HTTP 200과 응답 형식을 확인합니다. `/health`는 10초 이내, `/agent/invoke`는 60초 이내와 64 KB 이하가 기준입니다. 공식 모델의 실제 ID와 생성 토큰, 공식 임베딩 ID, 인용의 문서 ID와 1부터 세는 PDF 페이지를 확인합니다. 제출용 커밋은 Portal에 연결된 저장소의 `main`에 반영된 40자리 SHA이며 배포 코드와 일치해야 합니다.
