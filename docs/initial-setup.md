# Brother RAG Agent 초기 세팅

2026-11-20

> 원본: [Claude Docs – Brother RAG Agent 초기 세팅](https://claude.ai/artifact/AQEjgnrKSrwXiZ34ZiZkSp)

11/23(월)부터 공식 제출이 시작됩니다. 그 전까지 Portal 가입, 저장소 연결, Agent API 뼈대, 외부 접속 주소를 갖춰야 합니다. 이 문서는 2026-11-20 운영 공지 4건(저장소 연결, 공개 데이터, 팀 계정, Agent API 규격 v1)을 정리한 것입니다.

## 1. 공지로 달라진 점

| 항목 | 기존 가정 | 공지 내용 |
| --- | --- | --- |
| 일정 | 5일 개발, 날짜 미정 | 11/23(월)~11/29(일) 매일 09:00~22:00 정규 제출, 하루 2회. 11/30(월) 09:00 Final Freeze |
| 리더보드 | 최종 1회 평가 | 가장 최근에 성공한 제출이 대표 기록(최고점 아님) |
| 평가 방식 | Streamlit 시연 중심 | Runner가 우리 서버의 GET /health, POST /agent/invoke를 직접 호출. Streamlit은 보조 UI |
| document_id | 파일명 기반 | MAN-INKJET-CVT830(잉크젯), MAN-LASER-CVL2508(레이저)로 고정 |
| 근거 페이지 | 인쇄 쪽번호와 PDF 쪽번호 병기 | 채점은 pdf_page(PDF 기준, 1부터)만 사용. 두 값을 모두 저장하는 기존 설계가 맞음 |
| 청크 ID | 형식 미정 | 예시 형식 MAN-LASER-CVL2508#p622#01. retrieved_chunk_ids는 Hit@5 진단용 |
| source_url | 미확인 | 공식 URL 2개와 SHA-256 공개. 우리 파일과 앞자리 일치(8887DE50…, B53FE978…) |
| 질문 형식 | 모델 필드가 있을 수 있음 | 모델명은 질문 문장 안에만 있고, 한 질문에 2개 이상일 수 있음. 질문에서 모델 추출과 다중 모델 필터 필요 |

## 2. Portal 팀 계정과 GitHub 저장소

계정은 팀당 1개이고, 저장소는 Private 1개만 연결합니다. Portal에 연결된 저장소의 main이 공식 제출 대상입니다. 비밀번호·토큰이 들어가는 단계는 팀 대표가 직접 합니다.

Portal 주소: 교실은 Wi-Fi KANT_16F 연결 후 http://10.2.160.231:8000/, 외부는 https://unawarely-lubricatory-lanita.ngrok-free.dev/ 입니다. 두 주소는 로그인이 따로 유지되고, 주소 뒤에 /health를 붙여 접속을 확인합니다.

### Portal 팀 계정

- [ ] 팀 대표 1명이 [팀 회원가입 신청] (로그인 ID 3~64자, 비밀번호 12자 이상, 팀명, 조원과 대표 지정)
- [ ] 운영진 승인 후 로그인
- [ ] [내 팀]에서 조원별 이메일·Slack ID·GitHub 사용자명 입력

### GitHub 저장소

- [x] 저장소 위치 결정: C:\dev\Brother RAG Agent를 독립 저장소로 분리(git init -b main). 상위 C:\dev 저장소에서는 .git/info/exclude로 제외
- [x] 첫 push 전에 .gitignore 추가: Data Source/, *.pdf, data/, blocks·chunks JSONL, 색인·캐시·logs 폴더, .env
- [ ] GitHub에서 Private 저장소 생성 ("Add a README file" 체크), 기본 branch main 확인. 로컬 저장소와 연결(remote 추가 후 README가 있는 main을 pull)
- [ ] Portal [저장소] → [GitHub App 설치하기]로 rag-league-ax2 설치. "Only select repositories"에서 이 저장소 1개만 선택
- [ ] Portal에 설치 번호가 채워졌는지 확인 (비어 있으면 App Configure 주소 끝 숫자를 직접 입력)
- [ ] 저장소 주소 입력 → [소유권 확인 시작]
- [ ] Portal에 표시된 두 줄을 .rag-league/ownership-proof.txt로 main에 commit. 확인 코드는 10분 뒤 만료되므로 [GitHub에서 파일 만들기] 링크 사용을 권장
- [ ] [소유권 확인 및 Repository 등록] → 상태 "연결됨", main 최신 커밋 7자리 일치 확인

하지 않는 것: App을 직접 만들기, 교수자를 collaborator로 초대, PAT·비밀번호 입력, App에 쓰기 권한 부여, All repositories 설치.

## 3. 데이터 준비

데이터셋 버전은 BROTHER10-PUBLIC-v1이고, 이미 받아 둔 PDF 2개가 공지 파일과 같은 파일입니다(SHA-256 앞자리 일치). 운영진은 파일을 배포하지 않으므로 팀원은 각자 공식 사이트에서 받습니다.

| document_id | 기존 파일 | 쪽수 | 공식 URL | SHA-256 |
| --- | --- | --- | --- | --- |
| MAN-INKJET-CVT830 | ColorPrinter.pdf | 466 | [PDF](https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpt830dw/kor/PDF/PDF.pdf) | 8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287 |
| MAN-LASER-CVL2508 | NonColorPrinter.pdf | 633 | [PDF](https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpl2508dw/kor/PDF/PDF.pdf) | b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280 |

- [x] PDF 2개를 MAN-INKJET-CVT830.pdf, MAN-LASER-CVL2508.pdf로 이름 변경 (large_sections.md 표기도 수정)
- [x] SHA-256 전체 64자리 대조: 두 파일 모두 공지 값과 일치 (sha256sum으로 확인)
- [ ] 학생 패키지 확보: student/data_collection_guide.md, qa/requirements-verified.txt, 공개 DEV 10문항
- [x] PDF와 PDF로 만든 청크·임베딩이 Git에 올라가지 않도록 .gitignore 적용 (git status에서 Data Source/가 무시됨을 확인)

FAQ는 선택이고 자동 수집은 금지입니다. 설명서 2개만 쓰는 기존 방침을 유지합니다.

## 4. Team Agent API (규격 v1)

Runner는 제출한 기본 주소(scheme://host:port) 뒤에 두 경로를 붙여 인증 없이 호출합니다. 한 번에 한 문항씩 순서대로 호출하고, 문항당 60초 안에 응답해야 합니다.

| 항목 | 규격 |
| --- | --- |
| GET /health | 10초 안에 HTTP 200 + {"status": "ok"}. LLM 호출 금지 |
| POST /agent/invoke 요청 | question(질문 원문), request_id(추적용, 로그에만). 그 외 필드는 무시 |
| 응답 필수 | answer(빈 문자열 금지), evidence(배열, 근거 없으면 []) |
| evidence 항목 | document_id(문자열, 필수), pdf_page(정수 또는 null). title·section·url은 참고용. 앞 5개만 채점 |
| 응답 선택 | abstained(거부 시 true), retrieved_chunk_ids(최대 20개, 1위부터) |
| 형식 | HTTP 200, JSON, UTF-8, 64KB 이하 |
| 시간 | 문항당 60초(접속·전송·재시도 포함). 초과하면 오답 |
| 재시도 | 연결 실패, 500·502·503·504일 때만 1회(같은 60초 안) |

형식 오류는 그 문항이 0점입니다: 200이 아닌 응답, JSON이 아닌 응답, answer 누락·빈 값, evidence 누락·배열 아님, document_id 비문자열, pdf_page 비정수, 64KB 초과, 리다이렉트.

거부 응답 예: {"answer": "제공된 설명서에서 해당 정보를 찾을 수 없습니다.", "evidence": [], "abstained": true}. 답할 수 있는 질문을 거부하면 오답입니다.

### 구현 체크리스트

- [ ] FastAPI + uvicorn으로 /health, /agent/invoke 뼈대 (처음에는 고정 거부 응답으로 형식부터 통과)
- [ ] 어떤 예외가 나도 HTTP 200과 형식에 맞는 JSON을 돌려주는 안전망
- [ ] 내부 타임아웃 약 45초, 넘으면 거부 응답으로 전환
- [ ] 질문에서 대상 모델 코드 추출(여러 개 가능) → 다중 모델 필터
- [ ] 청크 ID를 {document_id}#p{pdf_page}#{nn} 형식으로 만들어 retrieved_chunk_ids에 그대로 사용
- [ ] 요청마다 상태 없음(질문 간 기억 금지), 평가 중 외부 웹 검색 없음
- [ ] request_id를 남기는 질문별 JSONL 로그 (API 키·비밀값은 기록하지 않음)
- [ ] DEV 10문항 형식·시간 검사 스크립트

## 5. 배포·제출 운영과 보안

리더보드는 가장 최근에 성공한 제출을 대표 기록으로 쓰므로, DEV 10문항 회귀를 통과한 버전만 제출합니다. 사전 확인(주소 규칙 → /health → 공개 질문 1개 → 커밋 SHA)을 통과하면 횟수가 차감되고, 우리 쪽 원인의 실패는 복구되지 않습니다.

### 주요 일정 (KST)

| 날짜 | 내용 |
| --- | --- |
| 11/20(금)~11/22(일) | 초기 세팅, API 뼈대, 최소 파이프라인 |
| 11/23(월)~11/29(일) | 정규 제출, 매일 09:00~22:00 제출 버튼, 하루 최대 2회. 결과가 나올 때까지 서버 유지 |
| 11/30(월) 09:00 | Final 제출 마감과 Final Freeze (최종 Endpoint + main 40자리 SHA) |
| 11/30(월) 09:30~12:30 | Final 공식 평가. 12:30까지 서버 유지, 14:00 최종 발표 |

### 배포 체크리스트

- [ ] 서버는 0.0.0.0에 바인딩 (예: uvicorn app:app --host 0.0.0.0 --port 8001)
- [ ] 제출 주소 준비: 교실은 KANT_16F에 연결된 PC의 IP + Windows 방화벽 인바운드 허용, 외부는 ngrok 또는 Cloudflare Tunnel의 https 주소
- [ ] 금지 주소 피하기: localhost, 127.0.0.1, 0.0.0.0, VPN 내부, 22·3389·5432·3306 포트, 외부인데 http
- [ ] 다른 PC 또는 휴대폰 LTE에서 /health 접속 확인
- [ ] 서버를 띄울 PC 지정, 절전 해제, 터널 유지 방법 정리
- [ ] 실행 중인 코드 = main에 push한 커밋, 인덱스 run_id 고정. 평가가 끝날 때까지 코드·인덱스 변경 금지
- [ ] 매 제출마다 Endpoint, 40자리 Commit SHA, 메모(200자 이내) 기록

### 보안

- LLM API 키는 서버 환경변수에만 둡니다. 응답·로그·Git·제출 메모·Q&A·Slack 어디에도 넣지 않습니다.
- 제출 주소에 토큰이나 비밀번호를 붙이지 않습니다.
- Portal 비밀번호는 팀 안에서만 공유하고, 잊으면 운영진에게 대면으로 알립니다.
- 문의에는 .env, 비밀번호, 토큰, 쿠키, 증명 파일의 nonce 값을 적지 않습니다.

## 6. 결정할 것과 반영 대기 항목

저장소 분리 방식과 학생 패키지 위치가 정해져야 코드 작업을 시작할 수 있습니다.

### 결정할 것

- [x] 저장소 분리 방식: C:\dev\Brother RAG Agent에서 git init 후 상위 저장소에서 제외 (적용 완료)
- [ ] 학생 패키지(DEV 10문항, requirements-verified.txt) 확보 위치
- [ ] 서버를 띄울 PC와 외부 주소 방식(교실 IP / ngrok / Cloudflare Tunnel)
- [ ] 팀 인원·역할, 생성·임베딩 LLM과 예산

### 다른 문서 반영 (2026-11-20 적용 완료)

1. 프로젝트 계획 1번: document_id·공식 URL·SHA-256 반영, Team Agent API 규격 요약 소절 추가
2. 프로젝트 계획 2번: 실제 날짜 기준 일정 재작성, 하루 2회 제출 운영 원칙, Final 일정
3. 프로젝트 계획 추천 스택: FastAPI·uvicorn, ngrok 또는 Cloudflare Tunnel 추가, Streamlit은 보조 UI
4. 프로젝트 계획 3번: source_url 완료 처리, Portal·저장소·방화벽 항목 추가
5. Indexing 설계 4번: chunk_id 형식, evidence는 pdf_page만 사용, source_url 확정
6. Indexing 설계 0번: 파일명과 데이터셋 버전 BROTHER10-PUBLIC-v1, SHA-256 일치 확인
7. 파일 작업: PDF 이름 변경, large_sections.md 표기 수정, .gitignore 생성, 저장소 분리
