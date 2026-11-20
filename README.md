# TeamA RAG Project

Brother 제품 설명서를 검색해 사용자 질문에 한국어로 답변하고, 근거가 된 문서와 PDF 페이지를 반환하는 RAG 공모전 프로젝트입니다.

## 프로젝트 구조

아래는 구현을 시작할 때 사용할 권장 구조입니다.

```text
app/            Team Agent API와 요청·응답 검증
rag/            PDF 텍스트 추출, 청킹, 인덱싱, 검색, 답변 생성
tests/          공개 DEV 질문과 API 규격 검증
data/raw/       원본 PDF (로컬 전용)
data/chunks/    추출 텍스트와 청크 (로컬 전용)
data/index/     임베딩과 검색 인덱스 (로컬 전용)
```

1. Brother 공식 사이트에서 공지의 `BROTHER10-PUBLIC-v1` PDF 두 개를 내려받고 공지의 SHA-256과 비교합니다.
2. PDF 텍스트를 추출하고 청크마다 문서 ID, PDF 기준 페이지, 적용 제품 모델을 보존합니다.
3. 질문에 나온 제품 모델을 확인하고 관련 청크를 검색합니다. 근거를 바탕으로 답변하고, 근거가 부족하면 답변을 유보합니다.

## 저장소와 데이터 관리

- 저장소는 **Private**으로 유지하고 기본 브랜치는 **`main`**으로 설정합니다. 평가 대상 코드는 공식 제출 전에 `main`에 반영합니다.
- 원본 PDF, 추출 텍스트, 청크, 임베딩, 벡터 인덱스는 Git에 커밋하거나 외부에 공개하지 않습니다. 구현 시 `data/`, `*.pdf`, `.env`를 `.gitignore`에 추가하고 커밋할 파일 목록을 확인합니다.
- API 키, 비밀번호, 토큰, 비공개 키는 로컬 환경 변수로 관리합니다.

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
