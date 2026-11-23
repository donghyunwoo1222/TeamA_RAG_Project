# Brother RAG Agent 프로젝트 계획

2026-11-20

> 원본: [Claude Docs – Brother RAG Agent 프로젝트 계획](https://claude.ai/artifact/56i32g4EdveUzS6VLdPfzg)

## 1. 발제문 요약

3~4명이 5일(40시간) 동안 Brother 프린터·복합기 10개 모델의 기술지원 질문에 답하는 RAG Agent를 만듭니다. 공식 한국어 PDF 2종에서 근거를 인용하고, 자료로 확인할 수 없는 질문은 거부합니다. 공개 질문 10개로 개발하고, 최종 평가는 교수자의 비공개 100문항으로 합니다. ([발제문](https://app.notion.com/p/teamsparta/3-Brother-RAG-Agent-41d2dc3ef51480288d60e850c0d02beb))

### 대상 모델

| 공통 PDF | document_id (파일명) | 쪽수 | 과제 대상 모델 (5개) | 범위 밖 모델 (제외) |
| --- | --- | --- | --- | --- |
| 잉크젯 | MAN-INKJET-CVT830 (MAN-INKJET-CVT830.pdf) | 466 | DCP-T530DW, DCP-T730DW, DCP-T830DW, DCP-T835DW, MFC-T930DW | DCP-T535DW, DCP-T536DW, DCP-T735DW, MFC-T935DW |
| 흑백 레이저 | MAN-LASER-CVL2508 (MAN-LASER-CVL2508.pdf) | 633 | HL-L2464DW, DCP-L2605DW, DCP-L2640DW, MFC-L2805DW, MFC-L2885DW | HL-L2480DW, DCP-L2680DW, MFC-L2800DW, MFC-L2820DW, MFC-L2880DW, MFC-L2880DWXL, MFC-L2920DW |

데이터셋 버전은 BROTHER10-PUBLIC-v1입니다. PDF는 팀이 Brother 공식 사이트에서 직접 받고, SHA-256으로 동일본을 확인합니다. 표지에 범위 밖 모델 11개가 함께 실려 있고, 이 모델들은 색인과 응답에서 제외합니다. PDF 구조 분석은 RAG Indexing 설계 문서의 0번 섹션에 있습니다.

| document_id | 공식 URL | SHA-256 |
| --- | --- | --- |
| MAN-INKJET-CVT830 | [PDF](https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpt830dw/kor/PDF/PDF.pdf) | 8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287 |
| MAN-LASER-CVL2508 | [PDF](https://support.brother.com/g/s/id/htmldoc/mfc/cv_dcpl2508dw/kor/PDF/PDF.pdf) | b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280 |

공식 FAQ는 선택 자료이며 등록된 4개 제품에만 있고, 자동 수집은 금지입니다. 설명서 2개만으로 진행합니다.

### 필수 구현

1. PDF 파싱·청킹과 메타데이터: document_id, chunk_id, applicable_models, document_type, source_url, title, page/section, version, collected_at
2. 검색 3단계 비교: A. Vector → B. Hybrid(BM25+Vector, RRF 등) → C. Hybrid + Re-ranking. 단계마다 후보·순위·점수·청크 ID를 기록
3. 근거 기반 답변: 제목·URL·페이지(절) 인용. 근거 부족·검색 오류·생성 오류를 구분해 표시
4. 최적화 1개 이상: 캐싱 또는 쿼리 리라이트, 적용 전후 효과 측정
5. 생성 모델 2개 이상 비교: 같은 검색 결과와 프롬프트로 정확도·시간·비용 비교
6. 인터페이스: Streamlit 또는 웹/API
7. 재현성: README에 고정 버전, 다른 팀원의 재실행 기록

### 평가 배점 (100점)

| 영역 | 배점 | 세부 |
| --- | --- | --- |
| 답변 정확도·근거 신뢰성 | 45 | 정답 25, 근거 15, 근거 없음 대응 5 |
| RAG 기술 구현 | 20 | Vector, Hybrid, Re-ranking, 최적화 |
| 응답 속도·토큰·비용 | 15 | 응답 시간 5, 토큰 5, 비용·안정성 5 |
| 데이터 수집·처리 | 10 | 파싱, 메타데이터, 출처 추적 |
| 모델 비교 | 5 | 생성 모델 2개 이상 |
| 협업·재현성 | 5 | GitHub 기여, 재실행, 시연 |

- Answer Accuracy가 0.40 미만이면 효율성 15점은 0점입니다.
- 문항당 제한 시간은 60초, 재시도는 네트워크·5xx 오류에 한해 1회입니다.
- 답할 수 있는 질문을 거부하면 오답입니다.
- 경진대회 순위: Answer Accuracy → Evidence Accuracy → P95 Latency(낮은 순)

비공개 100문항 구성: 기본 기능·사양 25, 사용 방법·설정·오류 해결 25, 유사 제품 간 구분 20, 복합 조건·예외 20, 근거 없는 질문 10.

### 주의사항

- PDF 원문, 정제 결과, 청크, 색인은 저장소에 넣지 않습니다. 공식 URL·버전·해시와 재현 절차로 대신 제출합니다.
- API 키, .env, 비공개 문항은 저장소·보고서·시연에서 제외합니다.
- 최종 평가 중 인터넷 검색과 질문별 수동 보정은 금지입니다.

### Team Agent API 규격 (v1)

공식 평가는 주최측 Runner가 우리 서버를 인증 없이 직접 호출해 채점합니다. 한 문항씩 순서대로 호출하며, 질문 간 기억과 평가 중 웹 검색은 금지입니다.

| 항목 | 규격 |
| --- | --- |
| GET /health | 10초 안에 HTTP 200 + {"status": "ok"}, LLM 호출 없이 |
| POST /agent/invoke 요청 | question(모델명은 문장 안에만, 2개 이상 가능), request_id(로그용) |
| 응답 필수 | answer(빈 값 금지), evidence(배열, 근거 없으면 []) |
| evidence 항목 | document_id(문자열), pdf_page(PDF 기준 정수 또는 null). 앞 5개만 채점 |
| 응답 선택 | abstained, retrieved_chunk_ids(최대 20개, Hit@5 진단용) |
| 제한 | HTTP 200·JSON·UTF-8·64KB 이하, 문항당 60초(재시도 포함). 형식 오류는 0점 |
| 제출값 | 기본 주소(교실 IP 또는 https 터널), main의 40자리 Commit SHA, 메모 |

자세한 체크리스트는 초기 세팅 문서에 있습니다.

## 2. 개발 일정 (11/20~11/30)

11/23(월)에 첫 공식 제출을 하려면 주말 안에 파서부터 Hybrid 검색까지 이어진 최소 파이프라인이 필요합니다. 청킹과 모델 태깅이 정확도 45점을 좌우하므로 11/22(일) 작업이 가장 중요합니다. 팀은 4명(데이터 / 검색 / 생성·API / 평가·재현)으로 가정했고, 주말 작업 여부·인원·LLM은 아직 확정되지 않았습니다.

### 추천 스택

| 구성 | 선택 |
| --- | --- |
| PDF 파싱 | pymupdf(텍스트+페이지), 표는 pdfplumber로 보완 |
| 벡터 DB | Supabase pgvector(메인), Chroma(로컬 기준선), 필요 시 Elasticsearch/OpenSearch(nori) 또는 numpy 기준선 |
| BM25 | rank_bm25 + kiwipiepy |
| Re-ranker | bge-reranker-v2-m3 |
| 생성 모델 | 미정 (Gemini 유력, 2개 이상 비교) |
| API 서버 | FastAPI + uvicorn (GET /health, POST /agent/invoke) |
| 외부 주소 | 교실 KANT_16F IP 또는 ngrok / Cloudflare Tunnel(https) |
| UI | Streamlit (시연·디버깅용 보조 UI, 평가는 API로) |
| 로그 | 질문별 JSONL 원본(request_id 포함) → pandas 집계 |

### 일차별 작업

| 날짜 | 주요 작업 | 완료 기준 |
| --- | --- | --- |
| 11/20(금) 세팅 | Portal 가입, 저장소 분리·.gitignore·Portal 연결, sources.csv(document_id·URL·SHA-256·버전), DEV 10문항 JSONL, FastAPI 뼈대(고정 거부 응답), 외부 주소 확인 | Portal "연결됨", 다른 망에서 /health 200 |
| 11/21(토) | PDF 구조에 맞춘 파서(Home 경로·관련 모델 줄·모델 그룹 소제목·pdf_page) 구현과 blocks.jsonl 저장, 청크 스키마와 모델 추출 규칙, 질문 속 모델 추출, 미니 평가셋(30~50문항) 초안, 로그 스키마 | blocks.jsonl, 스키마 문서, 역할표 |
| 11/22(일) | 청킹 전략 3종(A 절 그대로·B 구조 분할·D 작은 청크+부모 확장) 비교와 확정, 모델 태깅 검증, A. Vector와 B. Hybrid, 다중 모델 필터, 근거 답변 초안을 API에 연결 | 청킹 확정, Hit@5 첫 측정, DEV 10문항 형식·60초 통과 |
| 11/23(월) | 첫 공식 제출(B. Hybrid + 생성), C. Re-ranking, 근거 기반 답변과 거부 기준 | 첫 제출 성공 기록 |
| 11/24(화)~11/25(수) | A/B/C 비교, 임베딩 모델 2~3개 비교, 생성 모델 2개 비교, 쿼리 리라이트 또는 캐싱 전후 비교, 자체 확장 질문셋 30~50문항 | 비교표와 원본 로그 |
| 11/26(목)~11/27(금) | 실패 유형 분류와 개선, 목적에 맞는 비교 DB 1종, Streamlit UI | 개선 버전 제출 |
| 11/28(토)~11/29(일) | 최종 구성 고정, README, 타 팀원 재실행, 발표 자료 | 고정 버전, 재실행 기록 |
| 11/30(월) Final | 09:00까지 최종 Endpoint와 SHA 제출, 09:30~12:30 평가 동안 서버 유지, 14:00 발표 | Final 평가 완료 |

자체 확장 질문셋은 비공개 100문항의 유형 비율에 맞춰 만듭니다. 공개 10문항만으로 개선하면 과적합 위험이 큽니다.

### 제출 운영 원칙

- 정규 제출은 11/23~11/29 매일 09:00~22:00, 하루 최대 2회입니다. 사전 확인을 통과하면 1회가 차감되고, 우리 쪽 원인의 실패는 복구되지 않습니다.
- 리더보드는 가장 최근에 성공한 제출이 대표 기록입니다. DEV 10문항과 미니 평가셋 회귀에서 직전 제출보다 나은 버전만 제출합니다.
- 제출마다 Endpoint, 40자리 SHA, 인덱스 run_id, 메모를 기록합니다. 평가가 끝날 때까지 코드와 인덱스를 바꾸지 않습니다.
- 22:00 직전에 제출했다면 결과가 나올 때까지 서버·터널·PC를 켜 둡니다.

### 위험 요소와 대응

| 위험 | 대응 |
| --- | --- |
| 표 파싱 실패 (설정·기능 표·사양표 등, 2,048토큰 초과 절 26개의 대부분) | 11/21(토) 파서 구현 때에 pymupdf 표 검출 결과를 표본 점검, 안 되면 pdfplumber로 보완. 그래도 안 되면 페이지 단위 청크로 대체 |
| 모델 혼동 (가장 큰 감점 요인) | 메타데이터 필터를 프롬프트보다 우선, 유사 모델 질문을 회귀 테스트로 고정. 범위 밖 모델과 같은 그룹으로 묶인 절(예: MFC-L2800DW/MFC-L2805DW)은 대상 모델만 남겨 태깅 |
| 부당 거부 증가 | 거부 임계값은 11/24~25 비교 데이터로 조정 (정답형이 90%) |
| P95 지연 | Re-ranker 후보 수와 생성 모델 크기로 조절, Supabase 리전은 서울 |
| API 예산 | 평가 시 캐시 사용, 비용을 단가 기준으로 자동 집계 |

## 3. 미확인 사항과 다음 단계

- [x] 공식 PDF 2종 확보: Data Source 폴더 (MAN-INKJET-CVT830.pdf, MAN-LASER-CVL2508.pdf, SHA-256 일치)
- [x] 공식 source_url 확인: 운영 공지로 확정 (1번 섹션 표)
- [x] 한글 추출 품질 점검: pymupdf로 정상 추출, NFC 문제 없음 (단어 중간 줄바꿈은 정리 필요)
- [ ] Portal 팀 계정 가입 신청과 승인, [내 팀] 정보 입력
- [ ] 저장소 분리 후 GitHub Private 저장소 생성, rag-league-ax2 App 설치(이 저장소만), 소유권 확인
- [ ] 학생 패키지 확보 (공개 DEV 10문항, data_collection_guide.md, requirements-verified.txt)
- [ ] 서버 PC 지정, Windows 방화벽 인바운드 허용 또는 https 터널, 외부망에서 /health 확인
- [ ] 팀 인원(3명/4명)과 역할 분담 확정
- [ ] 생성·임베딩 LLM과 예산 확정 (운영 공지 확인)
- [ ] Supabase 프로젝트 생성 (서울 리전, 비공개, RLS)
