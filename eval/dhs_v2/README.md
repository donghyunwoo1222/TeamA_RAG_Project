# eval/dhs_v2 — DHS v2 측정 도구 (작업 A-1)

작업 B·C·D·E가 같은 기준으로 효과를 재기 위한 도구입니다. 작업 분할: [docs/2026-11-26-dhs-retrieval-token-workstreams.md](../../docs/2026-11-26-dhs-retrieval-token-workstreams.md)

| 파일 | 내용 |
| --- | --- |
| `run.py` | 설정 이름과 문항 파일을 받아 dhs 실행 → 채점 → 추적을 한 번에 합니다. `--rounds 2`로 두 회차 재현성을 비교합니다 |
| `trace.py` | 하위 항목마다 정답 근거가 a 검색 후보 → b 모델 입력 → c 최종 인용(앞 5개)까지 남았는지와, 문항별 토큰(생성·임베딩·캐시)을 집계합니다 |
| `controls.jsonl` | 회귀 대조군 10문항: EXP-001·002·013·014·039~043, R2-E25 |
| `llm_inputs.py` | 질문별 답변 리포트(answers.md): 질문·정답 키·판정·최종 답·근거 추적·LLM 입출력(지시문, 입력 페이지, 검증 전 출력)·검증 이벤트 |
| `day4-practice-60.jsonl` | Day-4 추론 연습 60문항(RSN-01~30, Q01~30), 팀 자체 문항과 정답 키 |

## 사용법

저장소 루트에서 실행합니다. `pipelines/dhs/.env`의 공통 설정을 쓰고, `--set`으로 이번 실행에만 값을 바꿉니다.

```bat
.venv\Scripts\python.exe eval\dhs_v2\run.py --name baseline --questions eval\dhs_v2\controls.jsonl eval\expected\round2-pre-20261125.jsonl
.venv\Scripts\python.exe eval\dhs_v2\run.py --name dedup --set DH_EVIDENCE_DEDUP=on --questions eval\dhs_v2\controls.jsonl
.venv\Scripts\python.exe eval\dhs_v2\run.py --name dedup_rerank --set DH_EVIDENCE_DEDUP=on --set DH_EVIDENCE_RERANK=on --questions eval\dhs_v2\controls.jsonl --rounds 2
```

결과는 `eval/dhs_v2/runs/<이름>/`에 남습니다. 문항 파일마다 `-r1-results.jsonl`, `-r1-graded.md`, `-r1-trace.md`가 생기고, `--rounds 2`이면 `-rounds.md`가 더 생깁니다.

- **로그:** `DH_LLM_LOG=full`로 강제해 모델 입력(b)을 볼 수 있게 합니다. 로그는 이 폴더의 `data/.logs/dhs/llm-*.jsonl`에 남습니다.
- **채점 키:** 채점자는 셸 또는 저장소 맨 위 `.env`의 키를 씁니다. 둘 다 없으면 `pipelines/dhs/.env`의 키를 채점자에게만 넘깁니다.
- **비용:** 문항당 LLM 1회(공통 `.env` 기준 약 2.6k 토큰)와 채점자 호출이 듭니다. 개발 중에는 3~5문항 파일로만 실행합니다.

## 추적 리포트 읽는 법

| 표시 | 뜻 |
| --- | --- |
| a / b / c | 검색 후보 / 모델 입력 / 최종 인용에 정답 근거가 있음(O), 없음(X), 해당 없음(-, LLM 생략 또는 로그 없음) |
| 실패 단계 `retrieval` | 정답 근거가 검색 후보에 없음 |
| 실패 단계 `input reduction` | 검색 후보에는 있었는데 모델 입력에서 빠짐. **B·C 같은 입력 축소 작업의 회귀 신호** |
| 실패 단계 `generation/validation` | 모델 입력에는 있었는데 최종 인용에 없음(생성 또는 사후 검증) |
| 실패 단계 `rule` | LLM 없이 규칙이 답했는데 정답 근거를 인용하지 않음 |
| 실제 API 합계 | 생성 입력 + 출력 + 임베딩 토큰 |
| 보고 T | 응답 `usage.total_tokens`의 합(포털이 집계하는 값, 임베딩 제외) |

기존 run4 결과에 적용해 보면 R2-E09·E21·E29가 `input reduction`으로 나옵니다. 정답 쪽이 검색 후보에는 있었지만, 근거 축소(PR #30) 이후 모델 입력에서 빠진 경우입니다.
