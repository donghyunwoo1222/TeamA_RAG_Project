# 공식 제출 기록

규칙: [공식 제출·평가 규칙](official-submission.md) · 실행 절차: [jb README "공식 제출 실행"](../pipelines/jb/README.md#공식-제출-실행) · 그날 작업: [11/23 작업 리스트](2026-11-23-tasks.md)

- 하루 2회(KST 09:00~22:00 접수). 11/23은 첫 번째 제출 점수만 반영합니다.
- 접수 뒤 결과가 FINALIZED될 때까지 서버·터널·PC를 유지하고 코드·색인을 바꾸지 않습니다.
- Commit SHA는 main의 40자리 전체를 적습니다(서버에서 실행 중인 코드와 같아야 함).
- 상태: SUBMITTED → QUEUED → RUNNING → AUTO_EVALUATED → MANUAL_REVIEW → FINALIZED (실패면 그 단계와 사유를 비고에).
- 점수: Composite = Answer Accuracy 70% + Evidence 30% 기준. Portal에 나온 값을 그대로 적습니다.
- API 키, Endpoint의 토큰, 비밀번호는 이 문서에 적지 않습니다.

## 기록

| 날짜 | 차수 | 접수 시각(KST) | 파이프라인 | Commit SHA (40자리) | index_run_id | 검색 구성(임베딩·가중치·임계값) | 메모(200자 이내) | 상태 | 점수(Answer/Evidence/Composite) | 비고 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-23 | 1차 (점수 반영) | | jb | | `a2ceaa3932aa` | `text-embedding-3-small` · Hybrid BM25:Vector 1:1 (RRF k=60, 후보 50, 모델 필터 on, union) · 거절 `rrf_top1` < 0.0261 · 청킹 D′ · 생성 `gpt-6-luna` 근거 5개 1회 | `jb hybrid openai + gpt-6-luna v1` | 미제출 | / / | 로컬 preflight_check 10/10 PASS (P95 3.68s) |
| 2026-11-23 | 2차 (점수 미반영, 선택) | | | | | | | | / / | |

## 행 채우는 법

1. 접수 직전: Commit SHA(`git rev-parse HEAD`, 서버 PC), index_run_id(`data/.indexes/jb/chunk_index.json`), 검색 구성(`pipelines/jb/__init__.py`의 `DEFAULTS`), 메모.
2. 접수 직후: 접수 시각, 상태 `SUBMITTED`.
3. FINALIZED 뒤: 상태, 점수 세 개, 비고(눈에 띄는 피드백, 실패 사유).
