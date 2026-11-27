# Preflight 로컬 검사 (preflight_check.py)

- 대상 http://127.0.0.1:8012 (--spawn: main.py --pipeline jb --serve --host 0.0.0.0)
- 질문 `eval\practice-questions.jsonl` 10문항, 실행 2026-11-28 08:41:46

## /health

- PASS (0.015s)

## 문항별

| ID | 결과 | 시간(s) | 바이트 | 시도 | abstained | evidence | 토큰 in/out/total | 실패 사유 |
|---|---|---|---|---|---|---|---|---|
| Q01 | PASS | 4.62 | 1,227 | 1 | False | 5 | 0/0/0 | - |
| Q02 | PASS | 4.87 | 1,651 | 1 | False | 5 | 2138/336/2474 | - |
| Q03 | PASS | 1.30 | 1,131 | 1 | False | 5 | 2402/46/2448 | - |
| Q04 | PASS | 1.69 | 1,343 | 1 | False | 5 | 2619/108/2727 | - |
| Q05 | PASS | 1.38 | 1,102 | 1 | False | 5 | 3196/76/3272 | - |
| Q06 | PASS | 1.37 | 1,164 | 1 | False | 5 | 3391/45/3436 | - |
| Q07 | PASS | 1.92 | 1,449 | 1 | False | 5 | 2304/130/2434 | - |
| Q08 | PASS | 1.18 | 1,107 | 1 | False | 5 | 3342/37/3379 | - |
| Q09 | PASS | 1.36 | 1,134 | 1 | False | 5 | 2968/44/3012 | - |
| Q10 | PASS | 1.10 | 825 | 1 | True | 0 | 3500/9/3509 | - |

## 항목별 합계

| 항목 | PASS | FAIL |
|---|---|---|
| http | 10/10 | 0 |
| json_utf8 | 10/10 | 0 |
| size | 10/10 | 0 |
| no_redirect | 10/10 | 0 |
| answer | 10/10 | 0 |
| evidence | 10/10 | 0 |
| abstained | 10/10 | 0 |
| chunk_ids | 10/10 | 0 |
| usage_model | 10/10 | 0 |
| usage_tokens | 10/10 | 0 |
| no_secret | 10/10 | 0 |
| time | 10/10 | 0 |
| **문항 전체** | **10/10** | **0** |

- 지연: P95 4.87s, 최대 4.87s, 평균 2.08s (한도 60s)
- 최대 응답 1,651 bytes (한도 64,000)
- 최종: ALL PASS

