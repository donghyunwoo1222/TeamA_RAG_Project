# Preflight 로컬 검사 (preflight_check.py)

- 대상 http://127.0.0.1:8011 (--spawn: main.py --pipeline jb --serve --host 0.0.0.0)
- 질문 `eval\practice-questions.jsonl` 10문항, 실행 2026-11-26 11:12:42

## /health

- PASS (0.016s)

## 문항별

| ID | 결과 | 시간(s) | 바이트 | 시도 | abstained | evidence | 토큰 in/out/total | 실패 사유 |
|---|---|---|---|---|---|---|---|---|
| Q01 | PASS | 8.99 | 1,237 | 1 | False | 5 | 5618/268/5886 | - |
| Q02 | PASS | 5.73 | 1,304 | 1 | False | 5 | 7766/273/8039 | - |
| Q03 | PASS | 5.87 | 1,138 | 1 | False | 5 | 7831/226/8057 | - |
| Q04 | PASS | 6.05 | 1,464 | 1 | False | 5 | 6880/340/7220 | - |
| Q05 | PASS | 5.15 | 1,103 | 1 | False | 5 | 8707/151/8858 | - |
| Q06 | PASS | 6.31 | 1,209 | 1 | False | 5 | 8097/303/8400 | - |
| Q07 | PASS | 6.21 | 1,454 | 1 | False | 5 | 7212/286/7498 | - |
| Q08 | PASS | 5.45 | 1,135 | 1 | False | 5 | 7777/236/8013 | - |
| Q09 | PASS | 5.90 | 1,209 | 1 | False | 5 | 8181/125/8306 | - |
| Q10 | PASS | 6.29 | 834 | 1 | True | 0 | 8528/296/8824 | - |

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

- 지연: P95 8.99s, 최대 8.99s, 평균 6.19s (한도 60s)
- 최대 응답 1,464 bytes (한도 64,000)
- 최종: ALL PASS

