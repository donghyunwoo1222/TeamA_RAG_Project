# jb 5단계 WP8: 합친 구성 비교·기본값·제출 준비

2026-11-27 · HEAD `6bf5e50` + `.env` 스위치 · 색인 `c67385d13a0b` · WP1과 같은 6개 셋(262문항) × 3회 · **원래 정답 키로 채점**(WP5 보정안 미승인)

## 1. 후보 구성

- WP2: 권고 없음(`lead_refusal`은 부당 보류 증가, v7은 미측정이고 v11로 대체됨) → 제외
- WP4: 권고 없음(`intent` 끔) → 제외
- 남은 후보:
  - `s5f_base` = 지금 구성에서 WP3 끔
  - `s5f_wp3` = 지금 구성(WP3 켜짐)
  - `s5f_wp35` = WP3 + `evidence_order: cited_span`
- WP1 `s5_base`는 코드가 달라져 다시 쟀습니다(`s5f_base`).

## 2. 최종 비교 (전체 262문항, 평균 (run1 / run2 / run3))

| 구성 | 점수 추정 | Answer Acc | Evidence@5 | 부당 보류 | 답 없음인데 답함 | P95 s | 입력+출력 토큰/문항 | 비용/문항 | 판정 바뀐 문항 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s5f_base | 79.9 (80.8/79.5/79.4) | 0.811 | 0.772 (0.770/0.775/0.770) | 19/20/20 | 3/5/4 | 3.42 | 2,432+83 | $0.00028 | 25 |
| s5f_wp3 | 79.8 (80.8/79.8/79.0) | 0.811 | 0.768 | 17/22/20 | 3/3/3 | 3.36 | 2,445+83 | $0.00029 | 27 |
| **s5f_wp35** | **80.2 (80.6/80.0/80.1)** | 0.807 | **0.790 (0.798/0.793/0.779)** | 17/19/18 | 4/3/4 | 3.62 | 2,445+84 | $0.00029 | 19 |

결과: `data/.eval/stage5/s5f_*/`. 형식 오류 0(preflight 10/10).

## 3. 채택: `s5f_wp35`

- 채택 규칙을 모두 만족합니다. 점수 80.2 > 79.9, 부당 보류 평균 18.0 ≤ 19.7, 답 없음인데 답함 3.7 ≤ 4.0, P95 3.6초, 토큰 +0.6%.
- 점수 차 +0.3은 반복 편차(base 1.4)보다 작습니다. 그런데도 단순한 구성 대신 wp35를 고른 이유는 Evidence@5입니다.
  - `cited_span`은 답 생성은 그대로 두고 근거 순서만 바꿉니다.
  - wp35 세 회차 Evidence@5의 최소값(0.779)이 base 최대값(0.775)보다 높습니다.
- WP3만 켠 구성은 전체 점수 차가 없습니다(79.8). WP3에서 확인한 유형 C 개선(portal-18·cmp-portal-18·EXP-022)과 답 없음인데 답함 감소(3/3/3)를 보고 유지했습니다.
- 재지 않은 조합: base + `cited_span`(WP3 없이)은 재지 않았습니다.

## 4. 회귀 확인 (`s5f_base` → `s5f_wp35`)

- 비교 md: `data/.eval/stage5/compare_s5f_base_vs_s5f_wp35.md`, `compare_s5f_wp3_vs_s5f_wp35.md`
- 문항별 판정·보류 표: `stage5_wp8_probe.py`
- `stage4_eval --compare`는 구성 이름에 `../`가 있으면 결과 md를 쓰지 못했습니다. 이번에 출력 경로를 고쳤습니다.
- 판단 근거: `s5f_wp3`와 `s5f_wp35`는 LLM 입력이 같습니다. `cited_span`은 응답 evidence 순서만 바꿉니다. 그래서 둘 사이에서 판정이 바뀌면 회차 사이 흔들림입니다(32문항).

| 구분 | id | base → wp3 → wp35 (회차별) | 판단 |
| --- | --- | --- | --- |
| 정답→부분·오답 | EXP-001 | ccc → ccc → pcp | 흔들림(wp3와 입력이 같음) |
| 〃 | EXP-011 | ccc → ccc → pcc | 흔들림 |
| 〃 | EXP-019 | ccc → ccc → cwc | 흔들림 |
| 〃 | portal-19 | ccc → cpc → ppc | 흔들림. 따로 5회씩 쟀을 때 base c 2/5, wp35 c 3/5 (`wp8_p19_*`). 형제 부모가 붙어 입력 +513 토큰 |
| 〃 | D4-11 | ccp → ppp → ppp | 흔들림. 질문 모델이 하나라 `sibling_parents`가 적용되지 않고, `table_labels`는 p.461 부모에만 걸림. 원인은 아이콘 유실(WP3 범위 밖) |
| 〃 | portal-15 | wcc → cwc → www | 흔들림(wp3와 입력이 같음). 유형 B |
| 〃 | BRO-13 | cpp → ccc → ppp | 흔들림(wp3와 입력이 같음) |
| 유효 근거가 빠짐 | BRO-16 (x/x/O→x/x/x), EXP-008 (OOO→OOx), EXP-038 (OOO→OOx), cmp-NEW-12 (OOO→OOx) | | 3회 중 1회만 빠짐 |
| 근거 새로 적중 | EXP-030·048·067 (xxx→OOO), EXP-077 (xxx→xOO), EXP-064, EXP-014 (1회), cmp-NEW-01, EXP-074 | | WP5 대상 |
| 정상 보류→답변 | 없음. 정상 보류 15문항(EXP-088~092, DEV-09·10, D1-24, BRO-19·20 등)이 세 구성 모두 AAA. EXP-086은 base A.A → wp35 AAA | | |

**재현되는 회귀는 없어서 적용 범위와 순서는 바꾸지 않았습니다.**

회귀 기준 문항 (회차별 c=정답 p=부분 w=오답):

| id | s5f_base | s5f_wp3 | s5f_wp35 |
| --- | --- | --- | --- |
| EXP-001 | ccc | ccc | pcp (흔들림, 위 참조) |
| EXP-002 | ccc | ccc | ccc |
| EXP-013 | ccc | ccc | ccc |
| EXP-014 | www | www | www (기존 실패, Evidence 1회 적중) |
| EXP-039~043 | ccc ×5 | ccc ×5 | ccc ×5 |

- 답 없음인데 답함: EXP-087 www → ccw → www, EXP-093 www 그대로. 구성 차이가 아니라 기존 실패(WP2 대상)입니다.
- 남는 위험: EXP-001은 wp35에서 3회 중 2회 부분입니다. 회차 사이 흔들림으로 판단했지만 다음 측정에서 다시 봐야 합니다.

## 5. 필수 구현 대응표

| 항목 | 상태 | 근거 |
| --- | --- | --- |
| 검색 3단계 비교(A 벡터 / B Hybrid / C 리랭커) | 완료, B 채택 | `stage3_summary.md`, `compare_retrieval_openai.md` |
| 근거·오류 구분(보류, evidence) | 완료 | `stage4_abstain.md`, `stage5_abstain.md`, `stage5_evidence.md` |
| 최적화(토큰·P95) | 완료: 질문당 약 2,530 토큰, P95 3.6초 | 이 문서 2절 |
| 인터페이스(WP7 UI) | **미구현** (`pipelines/jb/ui/` 없음) | — |
| 비교 DB(WP6 Chroma) | 완료, numpy 유지 | `stage5_vectordb.md` |
| 모델 비교 | 하지 않음: 공식 규칙상 생성은 `gpt-6-luna`, 임베딩은 `text-embedding-3-small`만 쓸 수 있음 | 공통 조건 |

## 6. 남은 실패와 11/28~29로 넘길 일

- 부당 보류가 회차당 17~19건 남았습니다(대부분 `llm_no_answer`: D1-10, EXP-062·063 등).
- 유형 B: portal-15. 유형 E: cmp-portal-20. 아이콘 유실: D4-11. 남은 유형 F: EXP-056·095.
- 정답 키 보정안 승인(`eval/expected/stage5-key-proposals.jsonl`, NEW-QSG-04) 뒤 보정 키로 다시 채점합니다.
- WP7 UI는 아직 없습니다. 
- 다음 측정에서 EXP-001을 다시 봅니다(4절).
- `tests.test_jb` 307개 가운데 19개가 실패합니다.
  - WP8 전에는 25개였습니다.
  - 남은 실패는 이번 작업 전부터 있던 것입니다. `.env` 스위치(compact_header, evidence_cap, doc_hint)와 맞지 않는 예전 기대값과 프롬프트 문구 기대값 때문입니다.
  - 기본값과 관련된 기대값은 이번에 고쳤습니다(prompt v11, followup 끔, answer_effort, cited_span).
  - 11/28에 정리할 일로 넘깁니다.

## 7. 확인 결과

- `check_defaults()`: 서버를 띄울 때 실행되며 통과했습니다(preflight `--spawn`, 8012).
- `preflight_check.py --spawn --base-url http://127.0.0.1:8012`: **10/10 ALL PASS**(`stage5_preflight.md`).
  - 채택 구성(`cited_span` 기본값)으로 돌렸습니다.
  - P95 4.87초, 평균 2.08초.
  - usage_model·usage_tokens 10/10.
- 검사기의 허용 문서 목록에 Day-5 브로슈어 2종(`BRO-INKJET-T830`, `BRO-LASER-L2805`)을 추가했습니다. 추가 전에는 Q07이 FAIL이었습니다.

## 8. 사람이 할 일

1. 기본값 변경(`cited_span`, prompt v11·followup 끔을 코드 기본값에 적음)을 승인합니다.
2. 커밋, main 반영, push.
3. 8001 서버를 그 SHA로 다시 띄웁니다.
4. Portal에 개선 버전을 제출합니다.
5. `docs/submissions.md` 행을 채웁니다.
   - 커밋 SHA
   - index_run_id `c67385d13a0b`
   - 검색 구성 "`text-embedding-3-small` · Hybrid BM25:Vector 1:1 (RRF k=60, 후보 50, union) · 거절 `rrf_top1` < 0.0261 · 청킹 Dp_qsg_bro · 생성 `gpt-6-luna` prompt v11 · cited_span"
   - 메모 "jb stage5: WP3 sibling/table labels + WP5 cited_span"
