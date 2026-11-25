# Preflight 로컬 검사 (preflight_check.py)

- 대상 http://127.0.0.1:8011 (--spawn: main.py --pipeline jb --serve --host 0.0.0.0)
- 질문 `eval\practice-questions.jsonl` 10문항, 실행 2026-11-25 09:21:04

## /health

- PASS (0.015s)

## 문항별

| ID | 결과 | 시간(s) | 바이트 | 시도 | abstained | evidence | 토큰 in/out/total | 실패 사유 |
|---|---|---|---|---|---|---|---|---|
| Q01 | PASS | 11.04 | 1,237 | 1 | False | 5 | 5599/131/5730 | - |
| Q02 | PASS | 7.44 | 1,261 | 1 | False | 5 | 8949/245/9194 | - |
| Q03 | PASS | 9.35 | 1,213 | 1 | False | 5 | 9783/357/10140 | - |
| Q04 | PASS | 12.55 | 1,453 | 1 | False | 5 | 8876/486/9362 | - |
| Q05 | PASS | 9.15 | 1,130 | 1 | False | 5 | 11035/164/11199 | - |
| Q06 | PASS | 8.14 | 1,153 | 1 | False | 5 | 9548/116/9664 | - |
| Q07 | PASS | 7.02 | 1,419 | 1 | False | 5 | 9100/315/9415 | - |
| Q08 | PASS | 16.88 | 1,145 | 1 | False | 5 | 10155/350/10505 | - |
| Q09 | PASS | 14.21 | 1,122 | 1 | False | 5 | 9702/120/9822 | - |
| Q10 | PASS | 9.52 | 837 | 1 | True | 0 | 11204/236/11440 | - |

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

- 지연: P95 16.88s, 최대 16.88s, 평균 10.53s (한도 60s)
- 최대 응답 1,453 bytes (한도 64,000)
- 최종: ALL PASS

