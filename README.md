# TeamA RAG Project

Brother 제품 설명서를 검색해 사용자 질문에 한국어로 답변하고, 근거가 된 문서와 PDF 페이지를 반환하는 RAG 공모전 프로젝트입니다.

## 프로젝트 구조

팀 저장소 하나에서 파이프라인을 각각 개발합니다. `main.py`는 `--pipeline`으로 선택한 구현을 실행합니다.

```text
main.py                      공용 실행기와 Team Agent API
pipelines/dh/__init__.py     dh의 PDF 읽기, 검색, 답변
pipelines/sa/__init__.py     sa의 PDF 읽기, 검색, 답변
pipelines/jb/__init__.py     jb의 PDF 읽기, 검색, 답변
data/MAN-INKJET-CVT830.pdf   공식 잉크젯 설명서 (로컬)
data/MAN-LASER-CVL2508.pdf   공식 레이저 설명서 (로컬)
eval/practice-questions.jsonl 팀 연습 질문 10개
data/.indexes/<이름>/        파이프라인별 검색 인덱스 (로컬)
```

## 로컬 실행

Python 3.11 이상을 사용합니다. 아래 명령은 Windows PowerShell 기준입니다. Brother 공식 사이트에서 공지의 `BROTHER10-PUBLIC-v1` PDF 두 개를 받아 위 파일명으로 `data/`에 둡니다. 각 파이프라인의 빌드 단계가 두 PDF의 SHA-256을 공지 값과 대조한 뒤 자기 인덱스를 생성합니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r requirements.txt
& $ragPython main.py --pipeline dh --build
& $ragPython main.py --pipeline dh --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline dh --eval eval/practice-questions.jsonl
& $ragPython main.py --pipeline dh --serve --port 8001
```

팀에서 만든 [연습 질문 10개](eval/practice-questions.jsonl)는 줄마다 `{"id":"Q01","question":"질문 문장"}` 형식입니다. `--eval`은 문항별 JSON과 지연 시간을 표준 출력으로 내고, P95는 표준 오류로 표시합니다. 팀원 모두 동일한 파일을 사용하고, 기준 답과 근거 페이지는 실행 후 대조합니다. 비교 우선순위는 정답률, 근거 정확도, P95입니다. 문항당 60초를 넘기면 오답 처리합니다.

`sa`, `dh`, `jb`는 같은 Q01 구현에서 시작합니다. 위 명령에서 `--pipeline dh`를 `--pipeline sa` 또는 `--pipeline jb`로 바꾸면 각 파이프라인을 실행할 수 있습니다. 첫 버전은 PDF 페이지를 TF-IDF 벡터로 검색하고, 저소음 모드 질문에 검색된 모델별 절차를 추출해 답합니다. Q02부터의 절차·표·각주 처리와 생성 모델 연동은 추가 개발이 필요합니다.

## 파이프라인 개발과 PR

- 저장소를 클론한 뒤 각자 브랜치에서 `pipelines/<이름>/`을 수정합니다. `build_index(data_dir)`와 `answer(question)`을 유지하고, `answer`는 아래 API 응답과 같은 딕셔너리를 반환합니다.
- 각 폴더의 `README.md`에 설치와 실행 명령이 있습니다. 파이프라인별 패키지는 해당 폴더의 `requirements.txt`에, API 키 이름은 `.env.example`에 추가합니다.
- 인덱스와 중간 결과는 `data/.indexes/<이름>/` 또는 `pipelines/<이름>/artifacts/`에 저장합니다. DB를 공유한다면 테이블이나 컬렉션 이름에 파이프라인 이름을 붙입니다.
- `dh/q01-bootstrap`처럼 이름으로 시작하는 짧은 브랜치와 PR을 씁니다. 본인 폴더만 바꾼 PR은 본인이 합칠 수 있고, 공용 `main.py`의 변경은 팀원 1명이 리뷰한 뒤 `main`에 합칩니다.
- 제출 담당은 같은 질문으로 비교한 챔피언을 `--pipeline`으로 골라 실행합니다. 제출 커밋 SHA, 파이프라인 이름, 비교 점수를 `docs/`에 기록하고 평가가 끝날 때까지 서버 코드와 인덱스를 유지합니다.

## 저장소와 데이터 관리

- 저장소는 **Private**으로 유지하고 기본 브랜치는 **`main`**으로 설정합니다. 평가 대상 코드는 공식 제출 전에 `main`에 반영합니다.
- 팀 연습 질문은 `eval/`에 공유합니다. 원본 PDF, 기준 답, 추출 텍스트, 청크, 임베딩, 벡터 인덱스는 로컬에 둡니다. `data/`와 각 파이프라인의 `artifacts/`는 Git에서 제외됩니다.
- API 키, 비밀번호, 토큰, 비공개 키는 로컬 환경 변수로 관리합니다. 키가 필요한 구현을 추가할 때는 변수 이름만 `.env.example`로 공유합니다.

## Team Agent API v1

| 메서드와 경로 | 요구사항 |
| --- | --- |
| `GET /health` | 10초 안에 HTTP 200과 `{"status":"ok"}` 반환. LLM 호출 없이 응답합니다. |
| `POST /agent/invoke` | 질문당 한 번 호출됩니다. 60초 안에 HTTP 200과 UTF-8 JSON 응답을 반환하며, 응답 크기는 64KB 이하입니다. |

두 경로 모두 인증이나 리다이렉트 없이 제공해야 합니다. 공식 평가 중에는 각 질문을 독립적으로 처리하며 외부 웹 검색을 사용하지 않습니다.

요청에는 질문 원문과 추적용 ID가 들어옵니다. 제품 모델명은 `question`에서 읽습니다.

```json
{"question":"MFC-L2805DW의 토너를 어떻게 교체하나요?","request_id":"r-example"}
```

응답의 `answer`는 비어 있지 않은 문자열이며 `evidence`는 배열입니다. 근거마다 `document_id`를 넣습니다. 허용 문서 ID는 `MAN-INKJET-CVT830`과 `MAN-LASER-CVL2508`입니다. `pdf_page`를 제공할 때는 PDF 파일의 첫 페이지부터 1로 센 정수 또는 `null`을 사용합니다. 근거는 앞에서 5개까지 채점에 사용됩니다. 선택 필드 `retrieved_chunk_ids`는 검색 순서대로 최대 20개까지 반환할 수 있습니다.

근거가 부족할 때의 응답 예시입니다.

```json
{"answer":"제공된 설명서에서 해당 정보를 찾을 수 없습니다.","evidence":[],"abstained":true}
```

## Portal 연결과 제출

1. Portal의 **저장소 → GitHub App 설치하기**에서 `rag-league-ax2`를 엽니다. `donghyunwoo1222` 계정에서 **Only select repositories → TeamA_RAG_Project** 하나를 선택하고, `Metadata`와 `Contents` 읽기 권한을 확인합니다.
2. Portal에 설치 번호와 저장소 주소를 확인한 뒤 **소유권 확인 시작**을 누릅니다. Portal이 발급한 두 줄을 `.rag-league/ownership-proof.txt`에 넣어 10분 안에 `main`에 커밋하고 **소유권 확인 및 Repository 등록**을 누릅니다.
3. **연결됨** 상태와 Portal에 표시된 최신 커밋이 GitHub의 `main` 최신 커밋과 일치하는지 확인합니다.
4. 공개 DEV 질문 10개로 API를 점검합니다. 공식 제출에는 Runner에서 호출할 수 있는 경로 없는 기본 주소와 `main`에 반영된 40자리 커밋 SHA를 입력합니다. 평가가 끝날 때까지 제출한 커밋과 실행 중인 서버 코드를 일치시키고 인덱스를 유지합니다.
