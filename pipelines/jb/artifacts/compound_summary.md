# jb 복합 질문 Step 6: 비교와 기본값 결정

2026-11-26 · 브랜치 `jb/pipeline-dev` · 작업 문서: [docs/jb-compound-question-tasks.md](../../../docs/jb-compound-question-tasks.md) Step 6 · 앞 단계: [compound_baseline.md](compound_baseline.md), [compound_decompose.md](compound_decompose.md), [compound_retrieval.md](compound_retrieval.md), [compound_retry.md](compound_retry.md)

비공개 규칙에 따라 이 문서에는 질문 문장을 쓰지 않고 id만 적습니다.

## 결론

**채택: 리라이트 expand, compound 끔** → `DEFAULTS["rewrite"] = {"mode": "expand"}`, `DEFAULTS["compound"] = None`

| 채택 규칙 (expand 기준) | 리라이트 끔 | decompose + compound | + retry_missing |
| --- | --- | --- | --- |
| 정답 키 50 + portal31 점수가 expand보다 높음 | 88.3 < 93.5 ✗ | 90.1 < 93.5 ✗ | 89.7 < 93.5 ✗ |
| 답할 수 없는 문항 거절이 줄지 않음 | 48/48 (expand 46/48) | 47/48 | 46/48 |
| P95 ≤ 30초 | 6.8 s | 9.5 s | 9.7 s |
| 형식 오류 0 | 0 | 0 | 0 |

- **compound 후보는 둘 다 규칙을 통과하지 못했습니다.** compound의 가장 좋은 실행(91.3)도 expand의 가장 나쁜 실행(93.0)보다 낮습니다. 실행 편차 안의 차이가 아닙니다.
- **리라이트 끔(지금까지의 기본값)은 expand보다 5.2점 낮습니다.** 실행 편차(끔 2.4, expand 0.8)보다 큰 차이입니다. 부당 거절도 실행마다 2~6건입니다(expand는 1건). 그래서 기본값을 끔에서 expand로 바꿉니다.
- 단, 답할 수 없는 문항의 거절은 끔이 48/48, expand가 46/48입니다. expand가 응답한 2건은 실행마다 다른 문항이었습니다(D1-03 run3, N08 run1). 아래 "남은 오답 유형" 6번과 "사람이 확인할 점"에 적었습니다.
- compound는 복합 질문에서는 가장 좋았습니다. compound_eval은 99.6으로 expand의 97.4보다 높고, 항목 답변률은 0.995로 expand의 0.965보다 높습니다. 손해는 단일 질문에서 났습니다. decompose 모드에서는 parts가 1개인 질문이 expand 검색어 없이 원 질문으로만 검색되기 때문입니다(Step 3의 4.2절과 같은 원인).

## 1. 측정 조건

**후보 구성** (4개, 작업 트리 기본값 위의 override, `llm_evidence` k 3, rerank gpt-6-luna top_n 20, cited_first, prompt v3)

| 이름 | override |
| --- | --- |
| `s6_off` 리라이트 끔 | `{}` (측정 당시 기본값 `rewrite None`) |
| `s6_expand` 리라이트 expand | `{"rewrite": {"mode": "expand"}}` |
| `s6_compound` decompose + compound + 항목별 프롬프트 | `{"rewrite": {"mode": "decompose"}, "compound": {"min_parents_per_part": 2, "min_pages_per_part": 1, "llm_k_per_part": 2, "answer_parts": true}}` |
| `s6_retry` + retry_missing | 위 + `"retry_missing": true` |

- compound 후보에는 Step 3 보충의 `llm_k_per_part` 2를 넣었습니다. 기본값 k 3에서는 parts 2개 × 최소 2개가 자리를 넘기 때문입니다(compound_retrieval.md 13절).

**질문셋** (각 3회)
- compound_eval 32
- portal31 31 (답 없음 4)
- 정답 키 50 (`eval/brother10-public-v2-answer-key-review.jsonl`, 답 없음 5)
- jb_eval 51 (답 없음 5)
- dev 10 (답 없음 2)

**실행 방법**
- 정답 키 50에 DEV-01~10이 들어 있어, dev는 같은 구성을 `<이름>_dev` 폴더에서 따로 실행했습니다(dev 자체 힌트로 채점).

**실행·채점**
- 실행 명령: `stage4_eval.py --config <이름> --override ... --repeat 3 --item-judge --sets compound_eval.jsonl portal31.jsonl brother10-public-v2-answer-key-review.jsonl jb_eval.jsonl`
- dev 실행: `--sets eval/dev-questions.jsonl`
- 채점 프롬프트: j3, 항목 판정은 j3i
- 집계: `compound_summary.py` → `data/.eval/compound_summary/compare.{md,json}`
- 실행 결과: `data/.eval/stage4/s6_*/`

**실행 환경과 사고**
- 색인 `c67385d13a0b`, 같은 코드(60bf12a)에서 4개 구성을 동시에 실행했습니다. 4개 구성이 같은 부하를 받았으므로, P95는 서로 비교할 수 있습니다.
- 사고 1건: 동시 실행 중 두 프로세스가 판정 캐시(`judge_cache.jsonl`)에 함께 쓰면서 조각난 줄 2개가 생겼습니다.
  - 그 때문에 `s6_expand_dev`의 첫 시작이 실패했습니다.
  - 조각 줄만 지우고(백업 `judge_cache.jsonl.bak`) 다시 실행했습니다. 답변 결과에는 영향이 없습니다.

## 2. 최종 비교표 (각 3회, 평균. 괄호는 run1 / run2 / run3)

| 구성 | 질문셋 | Answer Acc | Evidence@5 | 대회 점수 추정 | 판정 바뀐 문항 | P95 s | 입력 토큰/문항 | 출력 토큰/문항 | USD/문항 |
| --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 끔 | compound_eval | 0.911 | 0.969 | 92.9 (92.5 / 92.5 / 93.6) | 2 | 6.49 | 7,325 | 153.8 | 0.00081 |
| 끔 | portal31 | 0.849 | 0.889 | 86.1 (87.6 / 84.2 / 86.5) | 2 | 7.09 | 7,125 | 165.4 | 0.00080 |
| 끔 | 정답 키 50 | 0.967 | 0.763 | 90.6 (91.9 / 90.6 / 89.2) | 3 | 5.11 | 7,320 | 96.5 | 0.00078 |
| 끔 | jb_eval | 0.912 | 0.812 | 88.2 (88.0 / 89.3 / 87.3) | 3 | 6.68 | 6,841 | 187.5 | 0.00078 |
| 끔 | dev | 0.900 | 0.875 | 89.2 (89.2 / 89.2 / 89.2) | 0 | 4.35 | 7,263 | 84.3 | 0.00077 |
| **expand** | compound_eval | 0.964 | 1.000 | 97.4 (97.8 / 97.8 / 96.7) | 1 | 9.00 | 7,857 | 249.5 | 0.00091 |
| **expand** | portal31 | 0.962 | 1.000 | **97.4** (95.5 / 98.9 / 97.7) | 2 | 7.83 | 7,569 | 253.3 | 0.00088 |
| **expand** | 정답 키 50 | 0.957 | 0.756 | **89.6** (90.5 / 88.5 / 89.9) | 5 | 7.63 | 7,858 | 187.7 | 0.00088 |
| **expand** | jb_eval | 0.941 | 0.848 | **91.3** (92.7 / 90.6 / 90.6) | 8 | 8.13 | 7,367 | 234.8 | 0.00085 |
| **expand** | dev | 1.000 | 1.000 | **100.0** (100.0 / 100.0 / 100.0) | 0 | 6.84 | 7,998 | 141.4 | 0.00087 |
| compound | compound_eval | 0.995 | 1.000 | **99.6** (100.0 / 100.0 / 98.9) | 1 | 9.88 | 14,399 | 325.7 | 0.00160 |
| compound | portal31 | 0.887 | 0.926 | 89.9 (91.0 / 92.1 / 86.5) | 4 | 7.85 | 9,659 | 258.9 | 0.00110 |
| compound | 정답 키 50 | 0.967 | 0.756 | **90.3** (89.9 / 90.6 / 90.6) | 1 | 8.23 | 10,415 | 216.5 | 0.00115 |
| compound | jb_eval | 0.935 | 0.841 | 90.6 (90.6 / 90.0 / 91.3) | 6 | 9.26 | 9,846 | 300.3 | 0.00113 |
| compound | dev | 0.933 | 0.917 | 92.8 (100.0 / 89.2 / 89.2) | 1 | 7.84 | 10,045 | 175.1 | 0.00109 |
| + retry | compound_eval | 0.958 | 1.000 | 97.1 (96.7 / 97.8 / 96.7) | 2 | 10.68 | 14,517 | 316.6 | 0.00161 |
| + retry | portal31 | 0.903 | 0.926 | 91.0 (92.1 / 87.6 / 93.3) | 3 | 8.39 | 9,654 | 259.8 | 0.00110 |
| + retry | 정답 키 50 | 0.937 | 0.763 | 88.5 (88.4 / 87.8 / 89.2) | 6 | 7.93 | 10,473 | 203.1 | 0.00115 |
| + retry | jb_eval | 0.918 | 0.833 | 89.3 (89.3 / 88.6 / 89.9) | 8 | 9.51 | 9,909 | 290.2 | 0.00114 |
| + retry | dev | 0.850 | 0.917 | 87.0 (93.0 / 85.8 / 82.2) | 2 | 7.69 | 9,715 | 156.0 | 0.00105 |

**채택 규칙 확인** (정답 키 50 + portal31은 run별로 두 질문셋 점수를 평균한 값. 거절·P95·형식 오류·토큰은 다섯 질문셋 전체 3회 기준)

| 구성 | 정답 키+portal31 (run별) | 실행 편차 | expand 대비 | 답 없음 거절 (run별) | 부당 거절 (run별) | P95 s (run 중 최대) | 형식 오류 | 입력 토큰/문항 | USD/문항 |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |
| 끔 | 88.3 (89.8 / 87.4 / 87.8) | 2.4 | −5.2 | 16/16 · 16/16 · 16/16 | 2 · 4 · 6 | 6.81 | 0 | 7,143 | 0.00079 |
| **expand** | **93.5** (93.0 / 93.7 / 93.8) | 0.8 | - | 15/16 · 16/16 · 15/16 | 1 · 1 · 1 | 8.56 | 0 | 7,670 | 0.00088 |
| compound | 90.1 (90.4 / 91.3 / 88.5) | 2.8 | −3.4 | 16/16 · 16/16 · 15/16 | 2 · 3 · 3 | 9.49 | 0 | 10,825 | 0.00122 |
| + retry | 89.7 (90.3 / 87.7 / 91.2) | 3.5 | −3.8 | 15/16 · 15/16 · 16/16 | 2 · 4 · 3 | 9.68 | 0 | 10,862 | 0.00121 |

- **형식 오류**: 저장된 응답 필드(answer, evidence, abstained, retrieved_chunk_ids, usage) 2,088행(174문항 × 3회 × 4구성)을 `preflight_check.check_response`로 검사했습니다. 4구성 모두 0건입니다.
  - 검사 항목: 문서 id, 쪽 정수, chunk id 20개 이하, usage 모델·토큰 합, 64KB, 60초
- **부당 거절의 주요 문항**
  - 끔: portal-09(3회), portal-03·E04·T11(각 2회), DEV-02(정답 키 1, dev 1), N04(1회)
  - expand: D1-10, NEW-QSG-07, D1-05가 실행마다 1건씩 번갈아 거절됨
  - compound: portal-09·E04(3회 모두), portal-03, T11

## 3. 복합 질문 항목 (compound_eval 32문항, 하위 항목 66개, j3i)

| 구성 | 항목 답변률 run1 / run2 / run3 (평균) | 항목 틀림 | 항목 빠짐 |
| --- | --- | --- | --- |
| 끔 | 60 / 60 / 61 of 66 (0.914) | 4 / 3 / 3 | 2 / 3 / 2 |
| expand | 64 / 64 / 63 (0.965) | 0 / 0 / 1 | 2 / 2 / 2 |
| compound | **66 / 66 / 65 (0.995)** | 0 / 0 / 0 | 0 / 0 / 1 |
| + retry | 62 / 63 / 64 (0.955) | 3 / 3 / 1 | 1 / 0 / 1 |

**expand에서 매번 빠지는 항목**: cmp-portal-26 항목 2(레이저 p.505), cmp-NEW-10 항목 3
- compound는 두 문항 모두 3회 정답입니다.
- portal31의 portal-26도 expand 3회 partial에서 compound 정답 쪽으로 바뀝니다(+0.50).

**retry_missing 결과** (로그 `compound.retry`)
- 3회 × 5질문셋에서 재시도 8건, 채움 5건이었습니다.
- 그런데도 compound_eval 점수(99.6 → 97.1)와 항목 틀림(0 → 3·3·1)은 나빠졌습니다.
  - 예: cmp-DEV-06 −0.50, cmp-NEW-07 −0.50, DEV-06 −0.83
- Step 5의 결론(덜 관련된 근거를 더 주면 답을 지어냄)과 같습니다.

**compound 적용 비율** (parts 2개 이상)
- compound_eval 96/96, portal31 24/93, 정답 키 54/150, jb_eval 54/153, dev 9/30
- 시간 예산 초과로 질문 전체 검색으로 돌아간 행은 0건입니다.

## 4. 거절 혼동표 (run1 / run2 / run3)

| 구성 | 질문셋 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답(오답) |
| --- | --- | --- | --- | --- | --- |
| 끔 | portal31 | 26 / 25 / 25 | 1 / 2 / 2 | 4 / 4 / 4 | 0 / 0 / 0 |
| 끔 | 정답 키 50 | 45 / 45 / 44 | 0 / 0 / 1 | 5 / 5 / 5 | 0 / 0 / 0 |
| 끔 | jb_eval | 45 / 45 / 43 | 1 / 1 / 3 | 5 / 5 / 5 | 0 / 0 / 0 |
| 끔 | dev | 8 / 7 / 8 | 0 / 1 / 0 | 2 / 2 / 2 | 0 / 0 / 0 |
| expand | portal31 | 27 / 27 / 27 | 0 / 0 / 0 | 4 / 4 / 4 | 0 / 0 / 0 |
| expand | 정답 키 50 | 44 / 44 / 44 | 1 / 1 / 1 | 5 / 5 / 4 | 0 / 0 / **1** (D1-03) |
| expand | jb_eval | 46 / 46 / 46 | 0 / 0 / 0 | 4 / 5 / 5 | **1** (N08) / 0 / 0 |
| expand | dev | 8 / 8 / 8 | 0 / 0 / 0 | 2 / 2 / 2 | 0 / 0 / 0 |
| compound | portal31 | 26 / 26 / 25 | 1 / 1 / 2 | 4 / 4 / 3 | 0 / 0 / **1** (portal-29) |
| compound | 정답 키 50 | 45 / 45 / 45 | 0 / 0 / 0 | 5 / 5 / 5 | 0 / 0 / 0 |
| compound | jb_eval | 45 / 44 / 45 | 1 / 2 / 1 | 5 / 5 / 5 | 0 / 0 / 0 |
| compound | dev | 8 / 8 / 8 | 0 / 0 / 0 | 2 / 2 / 2 | 0 / 0 / 0 |
| + retry | portal31 | 26 / 25 / 25 | 1 / 2 / 2 | 4 / 3 / 4 | 0 / 1 / 0 |
| + retry | 정답 키 50 | 45 / 45 / 45 | 0 / 0 / 0 | 4 / 5 / 5 | 1 / 0 / 0 |
| + retry | jb_eval | 45 / 44 / 45 | 1 / 2 / 1 | 5 / 5 / 5 | 0 / 0 / 0 |
| + retry | dev | 8 / 8 / 8 | 0 / 0 / 0 | 2 / 2 / 2 | 0 / 0 / 0 |

- compound_eval은 모두 답 있는 문항입니다. 4구성 × 3회 모두 응답했고 거절은 0건입니다.
- 답 없는 문항 응답은 리라이트를 켠 세 구성 모두 3회 중 1~2건입니다. 모두 3회 중 한 번만 응답했고, 문항은 실행마다 달랐습니다. Step 3·5(2회씩)에서는 expand가 9/9를 모두 거절했습니다.

## 5. 구성별로 판정이 달라진 문항 (expand 대비, 3회 평균 점수 차)

**compound**
- 좋아짐 14: cmp-NEW-10(+0.50), cmp-portal-26(+0.50), portal-26(+0.50), T09(+0.67), D1-03·D1-05·D1-10·NEW-QSG-07·N08(+0.33), cmp-NEW-04·portal-20·E11·E12·T06(+0.17)
- 나빠짐 13: portal-03(−1.00), portal-09(−1.00), E04(−1.00), DEV-02(−0.67, 정답 키·dev 모두), portal-15·portal-19·portal-29·T11·T15(−0.33), cmp-D1-22·NEW-QSG-04·T05(−0.17)
- −1.00인 portal-03·portal-09·E04와 DEV-02는 모두 parts 1개인 단일 질문입니다. Step 3 기록대로 expand 검색어가 있어야 근거가 들어오는 문항입니다.
- 손해가 이 네 문항에 몰려 있어, 복합 질문에서 얻은 이득(+0.5 × 3문항)을 넘습니다.

**끔**
- 나빠짐 17, 좋아짐 8입니다.
- portal-03·portal-09·portal-17·cmp-portal-17·E04가 −1.00입니다. 리라이트 없이는 gold 쪽이 응답 evidence에 들어오지 않는 문항들입니다(Ev@5 x).

## 6. 채택 구성(expand)에 남은 오답 유형

3회 중 한 번이라도 correct가 아닌 문항입니다. 유형별로 나눴습니다.

1. **복합 질문의 뒤 항목 근거가 밀림** (3회 모두 partial)
   - 해당 문항: portal-26, cmp-portal-26, cmp-NEW-10
   - expand의 검색 한 번으로는 두 번째·세 번째 항목의 근거 쪽(레이저 p.505 등)이 LLM 입력 3개 안에 들어오지 않습니다.
   - compound가 푸는 유형입니다(7절).
2. **"설명서에 없음 = 기능 없음"을 확인되지 않음으로 답함**
   - 해당 문항: portal-20 (2/3 partial, HL 모델의 LINE 단자), N04 (1/3, HL-L2464DW 유선 LAN)
   - 설명서가 없다는 사실을 따로 적지 않는 경우입니다. 검색으로는 풀리지 않습니다(compound_retry.md와 같은 결론).
3. **전제 교정 뒤 대체 방법을 빠뜨림**
   - 해당 문항: D1-05 (wrong / partial / 거절, 수동 급지 슬롯 1매)
   - 근거는 Evidence@5 안에 있었습니다. 답변 생성 쪽 문제입니다.
4. **절차·경로 일부 누락 또는 다른 경로**
   - 해당 문항: E11 (3회 모두 다른 메뉴 경로), N09 (2/3, [No] 선택 안내 누락), T06 (2/3, 메모리 수신 끄기 누락), E12 (1/3)
   - 모두 근거는 맞았고(Ev@5 O), 답변이 일부만 옮겼습니다.
5. **실행마다 흔들리는 답·거절** (3회 중 1~2회)
   - 부당 거절 1/3: D1-10, NEW-QSG-07
   - 근거가 빗나감 (Ev@5 x): DEV-02 run2 (인쇄 방식 대신 설정 절차), T09 2/3 (모델별 기능 유무)
   - 다른 절의 절차를 씀: portal-15 run1
   - 모델 기능을 잘못 단정: T11 run3
   - 값이 틀림: cmp-NEW-04 run3 (동보 전송 최대 수)
6. **답할 수 없는 문항에 응답** (각 1/3)
   - 해당 문항: D1-03 run3, N08 run1
   - `text_rule`과 `[NO_ANSWER]` 규칙을 통과한 답입니다. 리라이트 검색어가 비슷한 다른 기능의 근거를 끌어온 경우로 보입니다.

## 7. Preflight 결과 (채택 기본값)

**실행**
- 명령: `preflight_check.py --spawn --base-url http://127.0.0.1:8011 --summary pipelines/jb/artifacts/compound_preflight.md`
- 제출 서버 포트 8001은 피했습니다. 색인 `data/.indexes/jb/`는 읽기만 했습니다.
- 질문: `eval/practice-questions.jsonl` 10문항

**결과: ALL PASS**
- `/health` PASS (0.016s)
- 12개 검사 항목 모두 10/10 PASS: http, json_utf8, size, no_redirect, answer, evidence, abstained, chunk_ids, usage_model, usage_tokens, no_secret, time
- 지연: P95 8.99s, 평균 6.19s. 최대 응답 1,464 bytes
- **usage 대조**: 같은 요청의 로그(`retrieval.jsonl`)에서 리라이트(expand) 524~672 + 리랭킹 4,663~5,388 + 답변 토큰의 합이 10문항 모두 응답 `usage.total_tokens`와 같았습니다. `usage.model`은 `gpt-6-luna`입니다.

**기타 검사**
- `check_defaults()`: 통과 (`rewrite {"mode": "expand"}`, `compound None`, k 3)
- `tests/` unittest: 220개 모두 통과

## 8. 바꾼 것

**코드와 테스트**
- `__init__.py`
  - 모듈 docstring 끝에 현재 답변 쪽 기본값과 근거 파일을 적었습니다.
  - "Compound Step 6" 결정 블록을 추가했습니다.
  - `DEFAULTS["rewrite"]`를 `None`에서 `{"mode": "expand"}`로 바꿨습니다. `DEFAULTS["compound"]`는 `None`을 유지합니다.
- `tests/test_jb.py`: 기본값을 고정한 두 테스트를 고쳤습니다.
  - `RewriteTest.test_default_off_and_config_check`
  - `NeighborTest.test_stage4_step7_defaults`: compound None 확인도 추가

**문서와 스크립트**
- `README.md`: 4단계 표의 리라이트 행을 고치고 복합 질문 행을 추가했습니다. "복합 질문 처리" 절(흐름 5단계, 옵션 표, 켜는 예, 비채택 이유)도 새로 넣었습니다.
- `artifacts/compound_summary.py`(집계), 이 문서, `artifacts/compound_preflight.md`를 추가하고 `.gitignore` 예외를 넣었습니다.

## 9. 다음에 검토할 점

- **compound를 다시 시도한다면**: decompose에서 parts가 1개일 때 `rewrite.expand_text(question, [part["query"]])`로 검색하는 선택지를 재 볼 만합니다. 추가 LLM 호출은 없습니다(compound_retrieval.md 6절에서 제안).
  - 이번 손해(portal-03·portal-09·E04·DEV-02)는 모두 단일 질문이 expand 검색어를 잃어서 생겼습니다. 이득(portal-26 계열, cmp-NEW-10, T09)은 복합 질문에서 났습니다. 그래서 둘을 합치면 expand보다 높을 가능성이 있습니다.
  - 다만 토큰 부담이 남습니다. 이번 측정에서 전체 질문당 입력은 +41%(7,670 → 10,825)였습니다. Step 3 보충에서는 compound 적용 문항만 보면 +79%였고, 대부분 part별 재정렬 호출 때문이었습니다.
- **retry_missing**은 후보에서 빼도 됩니다. Step 5와 이번 측정 모두 점수를 낮췄습니다.

## 10. 사람이 확인할 점

- [x] 기본값이 끔에서 expand로 바뀝니다. 답할 수 없는 문항 거절이 48/48에서 46/48로 바뀌는 대신, 부당 거절은 12에서 3으로 줄고 점수는 +5.2입니다. 이 교환을 받아들일지 확인해 주세요. → 11/26 사용자가 expand 변경을 확정했습니다.
  - 11/25 끔 결정의 근거였던 round2-pre 60문항은 multi와 끔의 비교였고, expand는 재지 않았습니다.
- [ ] 결과를 확인한 뒤 커밋·push 해 주세요. jb로 제출한다면 서버 재시작 후 Preflight를 다시 실행해야 합니다(코드 SHA가 바뀜, 색인은 그대로).
- [ ] `data/.eval/stage4/judge_cache.jsonl.bak`(조각 줄 수리 전 백업)은 확인 후 지워도 됩니다.
