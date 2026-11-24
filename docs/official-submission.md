# 공식 제출·평가 규칙 정리

2026-11-23

11/23(월) 09:00에 공식 제출이 시작되었습니다. 이 문서는 Portal 공지 11건(2026-11-20~11-22 게시, 11/23 오전 확인)을 정리한 것입니다. 11/20 초기 공지 4건(팀 계정, 저장소 연결, 공개 데이터, API 규격 v1)은 [초기 세팅](initial-setup.md)에 있고, 여기서는 그 이후 바뀐 내용을 다룹니다. 공지끼리 다르면 "[RAG League] 공식 제출 일정 및 최종 평가·순위 산정 안내"(#698)가 우선이고, 제출 직전에는 Portal의 최신 공지를 다시 확인합니다.

| 번호 | 게시 | 제목 |
| --- | --- | --- |
| #700 | 11/22 | [팀 안내] 공식 제출 전 Agent Endpoint 등록이 필요합니다 (우리 팀 GOGUMA22 대상) |
| #699 | 11/22 | [필독] 11/23(월) 09:00 공식 제출 전 준비 체크리스트 |
| #698 | 11/22 | [RAG League] 공식 제출 일정 및 최종 평가·순위 산정 안내 |
| #697 | 11/22 | [필독] RAG League 공식 평가 모델 사용 기준 안내 |
| #696 | 11/21 | RPM RAG Pacemaker 운영 안내 |
| #695 | 11/21 | [긴급] Team Agent Endpoint 및 사전 테스트 재확인 안내 |
| #694 | 11/20 | [변경 안내] Team Agent 설정: 사전 테스트 전에 Endpoint를 저장하세요 |
| #621 | 11/20 (11/22 개정) | [필독] Team Agent API 규격 v2 및 공식 제출 준비 안내 |
| #584, #529, #528 | 11/20 | 팀 계정, 공개 데이터, 저장소 연결 ([초기 세팅](initial-setup.md) 참고) |

## 1. 지금 해야 할 일 (#700, #699)

우리 팀은 저장소 연결은 끝났지만 Agent Endpoint가 등록되지 않아 공식 제출을 할 수 없는 상태입니다(11/22 밤 기준). 11/23은 그날 첫 번째 제출 점수만 반영되므로, 아래를 모두 마친 뒤 제출합니다.

- [ ] [Agent 설정]에 외부에서 접근 가능한 Endpoint 저장 (경로 없는 기본 주소, localhost·127.0.0.1·0.0.0.0 불가)
- [ ] 평가받을 코드를 main에 push
- [ ] Agent 서버 실행, 평가가 끝날 때까지 유지 (노트북 절전·터널 종료 주의)
- [ ] 11/23 09:00 이후 사전 테스트(Preflight) 실행 → PASS (09:00 이전 PASS는 만료됨)
- [ ] PASS가 유효할 때 [공식 제출]
- [ ] 11/24 09:00 전에 응답에 `usage`와 `usage.embedding_model` 추가 → 11/24 09:00 이후 Preflight 다시 실행

## 2. 제출 일정 (#698)

| 날짜 | 단계 | 제출 시간 (KST) | 횟수 |
| --- | --- | --- | --- |
| 11/23(월) | BASELINE | 09:00~22:00 | 2회 (첫 번째만 점수 반영) |
| 11/24(화) | SCALE | 09:00~22:00 | 2회 |
| 11/25(수) | STRUCTURE | 09:00~22:00 | 2회 |
| 11/26(목) | REASONING | 09:00~22:00 | 2회 |
| 11/27(금) | MAXIMUM | 09:00~22:00 | 2회 |
| 11/28(토) | WEEKEND IMPROVEMENT | 09:00~22:00 | 2회 |
| 11/29(일) | FINAL PREPARATION | 09:00~22:00 | 2회 |
| 11/30(월) | FINAL | 09:00~12:00 | 1회 |

- 전체 최대 15회. 주말에도 제출할 수 있습니다.
- 횟수는 KST 날짜 기준이고 다음 날 09:00에 다시 생깁니다. 22:00:00부터(11/30은 12:00:00부터) 그날 접수를 받지 않습니다.
- 한도를 넘는 제출은 서버가 거절합니다. 같은 버튼을 여러 번 눌러도 한 번만 차감됩니다.
- 마감 직전에 접수된 제출도 끝까지 평가하므로 결과가 나올 때까지 서버를 켜 둡니다.
- 날짜마다 문항 난이도가 다르고, 점수는 보정 없이 그대로 평균합니다.

### 횟수 차감

| 상황 | 차감 |
| --- | --- |
| Preflight 실행, 공개 DEV 질문 로컬 테스트 | 없음 |
| 제출 전 확인 실패 (Preflight 미통과, 접수 시간 아님, 저장소·SHA 불일치) | 없음 (제출이 만들어지지 않음) |
| Rehearsal | 11/23~11/30에는 접수하지 않음 |
| 공식 제출 접수 | 1회 |
| 접수 후 우리 쪽 원인 실패 (서버 꺼짐, 60초 초과, 형식 오류) | 차감 유지, 점수 없음, 재평가 없음 |
| 운영진 시스템 장애 | 운영진 확인 후 횟수 복구 또는 같은 제출 재실행 |

## 3. 점수와 순위 (#698)

```text
최종 점수 = 0.56 × D + 0.24 × F + 0.20 × P   (100점 만점)

D = 11/23~11/29 일별 점수 7개의 합 / 7
F = 11/30 Final 확정 점수
P = 발표·질의응답 점수 / 20 × 100
회당 점수 = 100 × (0.70 × Answer Accuracy + 0.30 × Evidence Accuracy)
```

| 구분 | 비중 | 기준 |
| --- | --- | --- |
| 일별 평균 D | 56점 | 11/23은 첫 번째 제출 점수, 11/24~11/29는 그날 확정 점수 중 최고점. 제출하지 않았거나 모두 실패한 날은 0점 |
| Final F | 24점 | 11/30 1회 제출. Checkpoint와 다른 별도 Final 세트로 평가. 제출 순간의 Commit SHA로 고정 |
| 발표·질의응답 P | 20점 | 11/30 14:00, 자료 없이 팀원 전체 대상 Technical Q&A |

- 운영진 검토(MANUAL_REVIEW)를 거쳐 확정(FINALIZED)된 점수만 반영합니다. 목표 처리 시간은 제출 후 1시간 이내입니다.
- 11/23 첫 제출이 우리 쪽 원인으로 실패하면 11/23은 0점입니다.
- Hit@5, P95, Token, 비용은 참고 지표이며 점수에 들어가지 않습니다.
- 동점이면 F → D → P 순서로 비교하고, 모두 같으면 공동 순위입니다.
- 계산 예: 일별 80·82·84·85·86·86·87(D=84.29), F=92, 질의응답 18/20(P=90) → 47.20 + 22.08 + 18.00 = 87.28

### 리더보드 화면

| 화면 | 내용 |
| --- | --- |
| 일일 순위 | 날짜별 1·2차 결과와 그날 반영 점수 |
| 누적 종합 | 진행 중 임시 순위. 아직 오지 않은 날은 "미도래"(0점 아님) |
| 최종 순위 | 운영진이 잠정 순위 게시 → 독립 검산 → 최종 확정 순위 게시 후에만 표시 |
| 운영 리더보드 (기존) | 가장 최근 확정 제출 기준(최고점 아님). 최종 점수 계산과 다름 |

RPM(Pacemaker)팀은 제출·평가 흐름을 먼저 검증하는 운영 팀입니다(#696). 대회 순위 화면에는 참고 기록으로만 나오고 순위·수상 대상이 아닙니다. Hidden 문항이나 유리한 정보를 받지 않습니다.

## 4. 공식 모델 (#697, #621)

```env
OPENAI_MODEL=gpt-6-luna
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
```

- 질문 처리에 쓰는 모든 생성형 LLM 호출(Query Rewrite, 답변 생성, LLM 기반 Reranking, 검증)은 `gpt-6-luna`입니다.
- 임베딩은 `text-embedding-3-small`입니다.
- 금지: 다른 OpenAI 생성 모델, Gemini, Claude, Local LLM, 다른 Embedding 모델, Local Embedding 모델, 여러 생성 모델 혼용.

| 시점 (KST) | 적용 |
| --- | --- |
| 11/23(월) 09:00 | 공식 모델 필수. Preflight가 응답에 보고된 모델이 공식 모델과 다르면 FAIL |
| 11/23(월) 하루 | `usage`, `usage.embedding_model` 미반환은 경고만 (제출 가능) |
| 11/24(화) 09:00 | `usage`(model·input/output/total tokens)와 `usage.embedding_model` 필수. 없거나 형식 오류면 FAIL |

11/23 09:00 이전 PASS는 11/23 09:00에, 11/24 09:00 이전 PASS는 11/24 09:00에 만료되므로 다시 실행합니다.

## 5. Team Agent API 규격 v2 (#621)

v1([초기 세팅](initial-setup.md) 4번)에서 바뀌거나 추가된 부분입니다.

| 항목 | v2 규격 |
| --- | --- |
| 요청 | `{"question": ..., "request_id": ...}`. qid는 전달되지 않음. 제품명은 질문 안에만 있고 여러 개일 수 있음 |
| 응답 필수 | `answer`(빈 문자열 금지), `evidence`(배열), `usage` (11/24 09:00부터) |
| `abstained` | Boolean. 본문에 "모르겠습니다"라고 써도 false면 답한 것으로 판정. 운영진이 텍스트를 보고 바꿔 주지 않음 |
| `usage.model` | `gpt-6-luna` (별칭 "GPT", "Luna" 등 불가) |
| `usage.input_tokens` / `output_tokens` / `total_tokens` | 0 이상 정수, total = input + output. 실제 API/SDK가 돌려준 usage 값 |
| `usage.embedding_model` | `text-embedding-3-small` (모델 ID만, 임베딩 토큰은 넣지 않음) |
| `usage.cache_hit` | 선택. Boolean만 인정. LLM을 전혀 호출하지 않고 캐시로 답했을 때만 true, 이때 토큰 0 |
| `usage.calls` | 선택 (호출별 내역 배열) |
| 인증 | [Agent 설정]에서 팀이 선택. 기본값·권장은 "인증 없음". Bearer를 고르면 `/agent/invoke`에서만 검증하고 `/health`에는 인증 금지. 바꾸면 Preflight 다시 실행 |

응답 예:

```json
{
  "answer": "MFC-L2805DW의 피크 소비 전력은 약 920 W입니다.",
  "evidence": [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 622, "title": "소비 전력", "section": null, "url": null}],
  "abstained": false,
  "retrieved_chunk_ids": ["MAN-LASER-CVL2508#p622#01", "MAN-LASER-CVL2508#p621#03"],
  "usage": {
    "model": "gpt-6-luna",
    "input_tokens": 1234,
    "output_tokens": 256,
    "total_tokens": 1490,
    "embedding_model": "text-embedding-3-small",
    "cache_hit": false
  }
}
```

### 토큰 집계

- 문자열 길이/4, 글자 수, 별도 tokenizer 재계산, 평균값·고정값·추정값은 인정되지 않습니다.
- 한 질문에서 LLM을 여러 번 부르면(예: Query Rewrite 300/30 + 답변 생성 1200/200) 모두 합산합니다(1500/230/1730). 마지막 호출만 보내면 안 됩니다.
- 실제로 API를 호출했는데 토큰을 0으로 적으면 안 됩니다. 캐시 구현은 필요하면 저장소 분석으로 확인합니다.

### 형식 오류 (그 문항 실패)

200이 아님, JSON 아님, `answer` 누락·빈 값, `evidence` 누락·배열 아님, `document_id`·`pdf_page` 형식 오류, `usage`·`usage.model` 누락(11/24부터), 공식 모델과 다른 `usage.model`·`usage.embedding_model`, 토큰 필드 누락·비정수·음수·합계 불일치, 64KB 초과, 리다이렉트.

### 그대로인 것

- `GET /health`: 10초 안에 HTTP 200 + `{"status": "ok"}`, LLM 호출 금지
- 문항당 60초(접속·전송·재시도 포함), 연결 실패와 500·502·503·504에서만 같은 60초 안에 1회 재시도
- 한 번에 한 문항씩 순서대로 호출, 문항 간 상태 공유 금지(같은 질문 캐시는 허용), 외부 웹 검색 금지
- evidence는 앞 5개만 채점, `pdf_page`는 PDF 파일 기준 1부터, `retrieved_chunk_ids`는 최대 20개(Hit@5 진단용)

## 6. Endpoint와 제출 값 (#694, #695, #621)

- Endpoint는 Portal [Agent 설정]에 먼저 저장하고, Preflight는 저장된 주소로 실행됩니다. 주소를 바꾸면 기존 PASS가 "다시 실행 필요(STALE)"가 됩니다.
- PC의 IP가 바뀌면 등록한 주소가 쓸모없어집니다. 내 PC에서 `/health`가 되더라도 Portal 서버에서 접속되는지는 따로 확인해야 합니다(Wi-Fi, 유선망, VPN, 방화벽, VLAN 영향).
- 확인 순서: 현재 IP 확인 → [Agent 설정] 주소와 비교 → 서버가 `0.0.0.0:<PORT>`에서 LISTENING인지 확인 → `/health` 확인 → 주소 수정 → Preflight 다시 실행.
- [공식 제출]에 넣는 값: Team Agent Endpoint, main의 40자리 Commit SHA, 제출 메모(선택, 200자 이내). 제출 SHA의 코드 = 실제 실행 중인 코드여야 하고, 평가가 끝날 때까지 코드와 인덱스를 바꾸지 않습니다.
- 결과 확정 흐름: SUBMITTED → QUEUED → RUNNING → AUTO_EVALUATED → MANUAL_REVIEW → FINALIZED.

### 11/30(월)

| 시각 | 내용 |
| --- | --- |
| 09:00~12:00 | Final 제출 1회. 제출 즉시 SHA 고정, 접수 순서대로 한 팀씩 평가 (11:59 직전 제출은 피함) |
| 12:00 이후 | 새 제출 없음, 진행 중 평가는 계속. 결과가 나올 때까지 서버·터널·PC 유지 |
| 14:00 | 최종 발표·질의응답 |
| 이후 | 질의응답 채점 확정 → 잠정 순위 → 독립 검산 → 최종 확정 순위 게시 |

## 7. 보안

- `OPENAI_API_KEY`, DB 비밀번호, 클라우드·터널 자격 증명은 서버 환경변수에만 둡니다.
- answer, evidence, usage, 애플리케이션 로그, GitHub, README, 제출 메모, Q&A, Slack, 스크린샷 어디에도 넣지 않습니다.
- 운영진은 API Key나 비밀번호를 묻지 않습니다. 문의에는 팀명, 발생 시각(KST), 오류 메시지, Preflight 단계만 적습니다.

## 8. 우리 프로젝트에 반영할 것

- [ ] 임베딩 모델: `pipelines/jb/retrieve.py`의 Step-4 결정은 `gemini-embedding-2`입니다. 공식 평가에서는 `text-embedding-3-small`(`pipelines/jb/embed.py`의 `OpenAIEmbedder`)만 쓸 수 있으므로 하이브리드 기본값을 바꾸고 다시 측정합니다. KURE-v1(로컬)도 공식 평가에서는 쓸 수 없습니다.
- [ ] 생성·Rerank 모델: 질문 처리 중 LLM 호출은 모두 `gpt-6-luna`로 통일합니다.
- [ ] `/agent/invoke` 응답에 `usage`(실제 usage 합산)와 `usage.embedding_model` 추가 (11/24 09:00 전)
- [ ] 캐시를 쓴다면 `cache_hit`을 Boolean으로 보내고, 캐시로 답할 때만 토큰 0
- [ ] `abstained`를 항상 Boolean으로 명시
- [x] 추가 문서(QSG) 사용 여부 (QSG 전략 Step Q0, 2026-11-24 확인): **허용**. 빠른 설정 가이드(QSG) 두 파일을 근거로 참조해도 됩니다. → Q8에서 `build_index` 연결과 `check_pdfs` 대상 추가를 진행합니다.
- [ ] 로컬 Re-ranker(`BAAI/bge-reranker-v2-m3`, cross-encoder) 사용 가능 여부 확인: 4절은 LLM 기반 Reranking을 `gpt-6-luna`로 정하고 Local LLM·Local Embedding을 금지합니다. cross-encoder가 여기에 해당하는지 Portal에 문의한 뒤 검색 C를 검토합니다.
- [ ] [프로젝트 계획](project-plan.md) 3번의 "생성·임베딩 LLM과 예산 확정" 항목 갱신, [초기 세팅](initial-setup.md) 5번 일정표(11/30 Final 09:00~12:00, 운영 리더보드와 최종 점수 차이) 갱신
