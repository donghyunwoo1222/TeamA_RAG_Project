# Day-3 후보 pool (Step 1-B)

`build_pool_day3.py`가 만든 `pool_day3.jsonl` 요약.

| 구조 | 1절 수량 | 목표(×1.2) | 후보 | 기존 pool에서 | 새 후보 | Step |
| --- | --- | --- | --- | --- | --- | --- |
| compound | 14 | 17 | 17 | 17 | 0 | 2 |
| two_models | 10 | 12 | 12 | 12 | 0 | 2 |
| near_model | 8 | 10 | 10 | 0 | 10 | 2 |
| table_cell | 12 | 15 | 15 | 0 | 15 | 3 |
| numeric | 8 | 10 | 10 | 0 | 10 | 3 |
| conditional | 6 | 8 | 8 | 8 | 0 | 3 |
| false_premise | 4 | 5 | 5 | 5 | 0 | 3 |
| undeterminable | 4 | 5 | 5 | 5 | 0 | 3 |
| figure | 14 | 17 | 17 | 0 | 17 | 4 |
| hard_answerable | 5 | 6 | 6 | 6 | 0 | 4 |
| unanswerable | 8 | 10 | 10 | 10 | 0 | 4 |
| single | 7 | 9 | 9 | 9 | 0 | 4 |
| 합계 | 100 | 124 | 124 | 72 | 52 | |

| Step | 구조 | 후보 수 | 쪽 수 |
| --- | --- | --- | --- |
| 2 | compound 17, two_models 12, near_model 10 | 39 | 44 |
| 3 | table_cell 15, numeric 10, conditional 8, false_premise 5, undeterminable 5 | 43 | 39 |
| 4 | figure 17, hard_answerable 6, unanswerable 10, single 9 | 42 | 28 |
