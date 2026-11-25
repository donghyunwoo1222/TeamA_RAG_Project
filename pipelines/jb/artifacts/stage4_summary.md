# jb 4단계 Step 7: 최종 비교, 기본값 결정, 제출 준비

2026-11-24~25 · 브랜치 `jb/pipeline-dev` · 색인 `c67385d13a0b`(다시 만들지 않음) · 과제: [docs/jb-stage4-generation-tasks.md](../../../docs/jb-stage4-generation-tasks.md) Step 7 · 집계: `stage4_final.py` → `data/.eval/stage4/final_compare.md`

## 1. 결론

**채택: `s7_rerank` = 프롬프트 v3 + 문장 거절 규칙 + `cited_first` + 리라이트 `multi` + LLM 리랭킹 `t20_child`.** `DEFAULTS`를 이 값으로 바꿨습니다(`evidence_order: "cited_first"`, `rewrite: {"mode": "multi", "max_queries": 3}`, `rerank: {"model": "gpt-6-luna", "top_n": 20, "input": "child"}`). 나머지 값(v3, `text_rule` on, 임계값 0.0261, `llm_evidence` k 8, neighbor on, 캐시 off)은 그대로입니다. `check_defaults()` 통과, `tests/` 121개 OK, 로컬 Preflight 10/10 ALL PASS(6절).

- 대회 점수 추정은 기준선 85.8에서 **93.7**로 올라갑니다(+7.9). Answer Acc 0.896 → 0.947, Evidence@5 0.770 → 0.914입니다.
- 비용은 질문당 $0.00043에서 $0.00107로 약 2.5배가 됩니다(LLM 호출 1회 → 3회). P95는 2.8초에서 8.5초가 됩니다. 둘 다 공식 한도(60초, 토큰 규격) 안입니다.
- **사람이 확인할 위험**: (1) 바로 앞 구성 `s7_multi`와의 차이는 +2.0점입니다. 반복 편차 밖이긴 하지만 여유가 작습니다(rerank의 가장 낮은 실행 92.8 > multi의 가장 높은 실행 92.1). (2) rerank에서 **답 없음 문항에 답한 경우가 새로 생겼습니다**(실행별 2 / 0 / 2건, N08·T19·D1-03). 채택 규칙(부당 거절)에는 걸리지 않지만 5단계 첫 과제로 넘깁니다(5절). 비용이 문제라면 `s7_multi`가 차선입니다(점수 91.7, 비용 절반, P95 5.0초). 되돌리려면 `rerank`만 `None`으로 바꾸면 됩니다.

## 2. 측정 조건

| 항목 | 값 |
| --- | --- |
| 코드 | HEAD `0d2ec4f` + 이번 변경 전의 작업 트리. 후보 구성은 모두 `stage4_eval.py --override`로 지정했고, 답변 LLM·채점 모두 `gpt-6-luna` |
| 질문셋 | dev 10, jb_eval 51, day1 30(답 있음 81 / 답 없음 10). day1 정답 키는 `eval/2026-11-24-answer-key-review-jb.jsonl` |
| 반복 | 구성마다 3회. 구성끼리는 차례로 실행(동시 실행 없음). 캐시 off |
| 채점 | Step 1의 j3 자동 채점(사람 판정 30/30 일치). 지표 정의는 `stage4_baseline.md` 2절과 같음 |
| 형식 검사 | `stage4_final.py`가 저장된 응답 전부(구성마다 273개)를 `preflight_check.py`와 같은 규칙(answer 빈 값, evidence 5개·document_id·pdf_page, abstained, retrieved_chunk_ids ≤ 20, usage 모델·토큰 합계, 64KB, 60초)으로 검사 |

실행 중 사고와 처리:

- **`s7_cited` 무효**: 실행 도중(11/24 20:22) 다른 작업이 커밋하지 않은 채 `__init__.py`의 `DEFAULTS["rewrite"]`를 `expand`로 바꿨습니다. 그래서 그 뒤에 시작한 `s7_cited`(override에 `evidence_order`만 지정)에 expand 리라이트가 섞였습니다(90/91행에 rewrite 로그). 이 구성은 참고용("cited + expand", 90.6점)으로만 남기고, `rewrite: null, rerank: null`을 명시해 **`s7_cited_nr`**로 다시 쟀습니다. `s7_base`는 변경 전에 시작해 영향이 없고(rewrite 로그 0행), `s7_multi`·`s7_rerank`는 override에 rewrite를 명시해 영향이 없습니다. 이번에 `DEFAULTS`를 정하면서 그 `expand` 줄은 `multi`로 덮어썼습니다.
- **`s7_multi` 중단**: run2의 E10에서 PC가 절전에 들어가 멈췄습니다(그 문항 41,447초). 끝나지 않은 `run2.jsonl.part`를 지우고 run2·run3을 11/25에 다시 실행했습니다. run1(11/24)과 run2·3(11/25)은 같은 코드·override입니다.

## 3. 최종 비교표

값은 3회 평균, 괄호 안은 실행별 값입니다. P95는 구성의 응답 273개 전체 기준입니다. 비용은 `usage` 토큰 × gpt-6-luna 입력 $0.10 / 출력 $0.50 per 1M입니다.

| 구성 | 대회 점수 추정 | sd | Answer Acc | Evidence@5 | 부당 거절 (실행별) | 답 없음·응답 (실행별) | P50 s | P95 s | 입력 / 출력 토큰/문항 | USD/문항 | 형식 오류 | 판정 바뀐 문항 |
| --- | --- | ---: | --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| `s7_base` 기준선 (v3 + text_rule, retrieval) | 85.8 (84.9 / 85.7 / 86.8) | 0.97 | 0.896 | 0.770 | 2 / 6 / 3 | 0 / 0 / 0 | 1.64 | 2.83 | 3,974 / 57 | 0.00043 | 0 | 6 |
| `s7_cited_nr` + cited_first | 87.1 (86.8 / 87.1 / 87.5) | 0.37 | 0.894 | 0.819 | 5 / 4 / 5 | 0 / 0 / 0 | 1.63 | 2.88 | 4,043 / 68 | 0.00044 | 0 | 7 |
| `s7_multi` + cited_first + 리라이트 multi | 91.7 (90.9 / 92.1 / 92.1) | 0.68 | 0.940 | 0.864 | 2 / 2 / 1 | 0 / 0 / 0 | 3.51 | 5.00 | 4,571 / 175 | 0.00054 | 0 | 16 |
| **`s7_rerank`** + cited_first + multi + 리랭킹 t20_child | **93.7** (93.2 / 95.1 / 92.8) | 1.25 | **0.947** | **0.914** | **0 / 1 / 0** | 2 / 0 / 2 | 5.58 | 8.45 | 9,470 / 240 | 0.00107 | 0 | 13 |
| (참고, 무효) `s7_cited` cited + 리라이트 expand | 90.6 (89.8 / 90.9 / 90.9) | - | 0.929 | 0.852 | 2 / 2 / 1 | 0 / 0 / 0 | 3.64 | 5.61 | 4,559 / 163 | 0.00054 | - | 12 |

질문셋별 대회 점수 추정(3회 평균):

| 질문셋 | s7_base | s7_cited_nr | s7_multi | s7_rerank |
| --- | ---: | ---: | ---: | ---: |
| dev (10) | 96.2 | 100.0 | 96.4 | 92.8 |
| jb_eval (51) | 80.2 | 81.3 | 87.8 | **91.3** |
| day1 (30) | 92.0 | 93.1 | 96.9 | **98.1** |

- dev에서만 rerank가 낮습니다. DEV-02 한 문항이 3회 중 2회 wrong이었기 때문입니다(5절 유형 B). dev는 10문항이라 한 문항이 3.6점에 해당합니다.

거절 혼동표(전체 91문항, 실행별):

| 구성 | 답 있음·응답 | 답 있음·거절(부당) | 답 없음·거절 | 답 없음·응답 |
| --- | --- | --- | --- | --- |
| s7_base | 79 / 75 / 78 | 2 / 6 / 3 | 10 / 10 / 10 | 0 / 0 / 0 |
| s7_cited_nr | 76 / 77 / 76 | 5 / 4 / 5 | 10 / 10 / 10 | 0 / 0 / 0 |
| s7_multi | 79 / 79 / 80 | 2 / 2 / 1 | 10 / 10 / 10 | 0 / 0 / 0 |
| s7_rerank | 81 / 80 / 81 | 0 / 1 / 0 | 8 / 10 / 8 | 2 / 0 / 2 |

- 부당 거절 id: base D1-07·E04·E07·N04·T07·T11, cited_nr D1-07·E04·E07·N04·T11, multi DEV-06·E04·E07·T06, rerank E07(1회).
- 점수 거절(`low_score`)은 모든 구성에서 0건입니다. 임계값 0.0261은 안전망으로만 남아 있습니다.
- 그 밖에: 생성 오류 0, 리라이트 실패 0, 리랭킹 270회 호출 중 순서를 못 받은 호출 13(빈 목록, Hybrid 순서 사용), 시간 초과 0, 로그 누락 0. 인용 줄은 rerank에서 ok 240 / missing 3입니다.

### 채택 규칙 적용

| 구성 | 점수 > 기준선 | 부당 거절 늘지 않음 (실행 평균) | P95 ≤ 30 s | 형식 오류 0 | 통과 |
| --- | --- | --- | --- | --- | --- |
| s7_cited_nr | O (+1.3) | **x** (4.7 > 3.7) | O | O | x |
| s7_multi | O (+5.9) | O (1.7) | O | O | O |
| s7_rerank | O (+7.9) | O (0.3) | O | O | O |

- "부당 거절이 늘지 않음"은 실행 평균으로 봤습니다. 기준선 자체가 실행마다 2~6건으로 흔들려, 실행별 최솟값과 비교하면 잡음에 좌우됩니다.
- "차이가 반복 편차보다 작으면 단순한 구성": 단순한 구성부터 차례로, 더 복잡한 구성의 **가장 낮은 실행 점수가 지금 구성의 가장 높은 실행 점수보다 높을 때만** 바꿨습니다. base(최고 86.8) → multi(최저 90.9) 교체, multi(최고 92.1) → rerank(최저 92.8) 교체.
- `cited_first`만 켠 구성은 Evidence@5를 올리지만(+0.049), 부당 거절이 늘어 단독으로는 탈락합니다. Step 3에서 본 T09처럼, 인용 규칙이 붙은 프롬프트가 근거가 약할 때 "확인되지 않습니다"로 멈추는 경향 때문입니다. 리라이트로 근거가 늘어나면 이 손해가 사라지므로 리라이트와 함께 채택합니다.

## 4. 필수 구현 대응표

| 필수 구현 | 대응 | 근거·수치 |
| --- | --- | --- |
| 최적화 ① 캐싱 (전후 측정) | 같은 질문 캐시(`cache.py`): 답변 + 질문 임베딩. 키는 정규화한 질문 + index_run_id + 프롬프트 해시 + 설정 해시. 히트하면 토큰 0 + `cache_hit: true`(공식 규격) | `stage4_cache.md`: 61문항 히트 시 P50 2.1~2.3 s → 0.00 s, 비용 $0.00041 → $0/문항, 답변 61/61 동일. 공식 평가는 한 질문을 한 번만 묻기 때문에 **제출 기본값은 off**. 데모·재시도·반복 평가용 |
| 최적화 ② 쿼리 리라이트 (전후 측정) | `rewrite.py` multi: 설명서 용어 질의 2개 + 원 질문을 RRF로 합침. **채택(기본값 on)** | 같은 조건 3회: `s7_cited_nr` 87.1 → `s7_multi` 91.7(+4.6), Answer Acc 0.894 → 0.940, 부당 거절 4.7 → 1.7/실행, P95 2.9 → 5.0 s, 비용 +23%. 검색만 보면 jb_eval Hit@5 0.696 → 0.685(expand는 0.815). 답변 점수와 안정성이 더 좋은 multi를 고름(`stage4_rewrite.md`) |
| (추가) LLM 리랭킹 | `rerank.py`, 검색 C′. **채택** | MRR 0.632 → 0.871(+0.240, `stage4_llm_rerank.md`), 답변 91.7 → 93.7 |
| 근거 기반 답변 | 근거 부모 8개만 넣고 "근거 밖 내용 금지" 프롬프트(v3). 답 끝에 인용 번호를 받아 그 쪽을 evidence 앞에 둠(`cited_first`) | Evidence@5 0.770 → 0.914. 인용 줄 읽기 성공 240/243 |
| 거절 구분 | 다섯 경로를 `abstain_reason`으로 로그: `llm_no_answer`(`[NO_ANSWER]` 표식, v3 규칙 3), 문장 거절 규칙(`text_rule`, 거절 문장으로만 된 답), `low_score`(rrf_top1 < 0.0261), `unknown_model`·`out_of_scope`(설명서에 없는 모델). 거절하면 `abstained: true`, `evidence: []` | 답 없음 10문항 거절: base 10/10/10, 채택 구성 8/10/8. 부당 거절: base 3.7 → 채택 0.3/실행(`stage4_abstain.md`, 3절 혼동표) |
| 생성·임베딩 모델 각 1개, 모델 비교 안 함 | 생성 `gpt-6-luna`(리라이트·리랭킹·답변·자동 채점 모두), 임베딩 `text-embedding-3-small`만 씀. 코드에 고정(`generate.GENERATION_MODEL`, `rerank.MODEL`, `embed.OPENAI_MODEL`, `rerank.check_config`가 다른 모델 거부) | **공식 규칙**(`docs/official-submission.md` 4·5절): 질문 처리 중 생성형 호출은 `gpt-6-luna`만, 임베딩은 `text-embedding-3-small`만 허용. Local LLM·로컬 임베딩·다른 API 모델은 공식 평가에서 형식 오류(`usage.model` 불일치)이거나 금지라, 비교해도 제출에 쓸 수 없음. 팀 결정(11/24)으로 생성 모델 비교는 하지 않고 발표 자료에 이 이유를 적음. 임베딩은 3단계에서 OpenAI·Gemini·KURE-v1 3종 비교를 이미 남김(`compare_retrieval_openai.md`, `stage3_summary.md`). 모델 대신 **같은 모델 안의 구성**(호출 수·입력·프롬프트)을 비교함 |

## 5. 남은 오답 유형과 5단계(11/26~27)로 넘길 사항

채택 구성 `s7_rerank` 3회에서 wrong 또는 partial이 한 번이라도 나온 문항을 유형별로 나눴습니다(id만).

| 유형 | 문항 (wrong/partial 횟수 / 3) | 원인 | 5단계 제안 |
| --- | --- | --- | --- |
| A. 답 없음인데 답함 | N08 (2), T19 (1), D1-03 (1) | 답이 "설명서에서 확인되지 않습니다"로 시작하지만 주변 정보(토너 제품 코드, 보증 제외 항목, 웹사이트 안내)를 덧붙임. `is_refusal`은 모든 문장이 거절일 때만 거절로 보므로 놓침. 리랭킹으로 관련 부모가 더 많이 들어오면서 생김(multi에서는 0건) | ① 프롬프트 v4: "질문한 값이 없으면 관련 정보를 덧붙이지 말고 `[NO_ANSWER]`만". ② 첫 문장이 거절이고 나머지가 질문한 값이 아닌 경우를 잡는 규칙을 혼동표로 검증(Step 2 6절의 N08·T10 사례 주의). ③ 리랭커의 빈 목록(`{"order": []}`, Step 6에서 답 없음 29/31)을 보조 신호로 쓰기 |
| B. 질문 의도 해석 | DEV-02 (2) | "인쇄 방법"을 인쇄 방식(전자사진 레이저)이 아니라 양면·보안 인쇄 절차로 해석. 리랭킹이 절차 쪽 부모를 앞에 둠 | 질문 유형 분류(사양/절차/방식) 뒤 리랭킹 지시에 반영, 또는 v4 프롬프트에 "방법/방식" 해석 규칙 |
| C. 메뉴 경로·대안 누락 | E11 (2), N04 (2), Q02·T06·T09·T15·T17·E12 (각 1) | 경로가 둘 이상인 기능에서 다른 경로를 고르거나, 대체 연결 방법(USB)을 빠뜨림. N04 run3은 "유선 LAN 지원"이라고 틀리게 단정(모델 목록 행 오독) | 경로·대안을 모두 쓰도록 규칙 추가, 모델 목록 표 행 읽기 사례 테스트 |
| D. 일관된 부분 답 | D1-05 (3) | 정답 키가 요구하는 항목 일부를 매번 빠뜨림(1일차부터 계속) | 정답 키와 근거 쪽을 사람이 다시 확인한 뒤 프롬프트 또는 청크 보완 |
| E. 검색 비결정성으로 거절 | E07 (1) | 리라이트 질의가 실행마다 달라 1회는 사양표 부모가 상위에 안 들어옴 | multi 원 질문 가중치(2:1:1)나 리라이트 temperature·질의 고정 검토 |
| F. Evidence@5 미적중 | E02, E03, E06, Q08, T10 (3회 모두), N04·DEV-02·E07 (일부) | 답은 맞지만 gold 쪽이 evidence 5개 밖, 또는 gold 정의(쪽 범위)와 인용 쪽이 다름 | gold 쪽과 인용 쪽을 문항별로 대조하고, 필요하면 정답 키 보정 |
| G. 반복 실행 편차 | 판정 바뀐 문항 13개, 점수 sd 1.25 | LLM 3회 호출(리라이트·리랭킹·답변)이 모두 비결정적 | 공식 평가는 1회 실행이므로 ±1.3점 안팎을 예상 범위로 보고, 제출 전 같은 구성 1회 재실행으로 확인 |

그 밖에 넘길 것:

- 비용·지연: 질문당 LLM 3회, 약 9.7k 토큰입니다. 로컬 Preflight P95는 16.9초로 평가 실행(8.5초)보다 높았습니다(11/25 오전 API 지연). 60초 한도 안이지만, 리라이트 5.5초 + 리랭킹 8.5초 + 답변의 최악 시간은 Step 8 검토에서 확인합니다.
- 인용 줄 `missing` 3건 중 T19는 "근거: 잉크 업소버 …"처럼 번호 대신 문장이 들어간 사례입니다(유형 A와 겹침).

## 6. preflight_check 결과

`pipelines/jb/artifacts/preflight_check.py --spawn --base-url http://127.0.0.1:8011`(새 기본값으로 `main.py --pipeline jb --serve`를 8011번 포트에 잠시 띄움. 8001 제출 서버와 `data/.indexes/jb/`는 건드리지 않음). 질문은 공통 10문항 `eval/practice-questions.jsonl`, 실행 시각 2026-11-25 09:21. 전체 결과는 `artifacts/stage4_preflight.md`에 있습니다.

| 항목 | 결과 |
| --- | --- |
| /health | PASS (0.015 s) |
| 문항 | **10/10 PASS** (http, json_utf8, size, no_redirect, answer, evidence, abstained, chunk_ids, usage_model, usage_tokens, no_secret, time 모두 10/10) |
| usage | 모든 응답이 `model: gpt-6-luna`, `embedding_model: text-embedding-3-small`, 토큰은 정수이고 total = input + output. 입력 5,599~11,204 토큰(리라이트 + 리랭킹 + 답변 합계) |
| 지연 | P95 16.88 s, 최대 16.88 s, 평균 10.53 s (한도 60 s) |
| 응답 크기 | 최대 1,453 bytes (한도 64,000) |
| 최종 | **ALL PASS** |

- 이번에 `preflight_check.py`의 `DOC_IDS`에 QSG 2종(`QSG-INKJET-CVT830`, `QSG-LASER-CVL2480`)을 추가했습니다. QSG는 근거 문서로 허용되고(`docs/official-submission.md` 8절, 11/24), 현재 색인 `Dp_qsg`가 실제로 QSG 쪽을 evidence에 넣습니다(예: E07의 `QSG-LASER-CVL2480` 1쪽). 그런데 예전 목록은 설명서 2종만 허용해, QSG 근거가 나오면 정상 응답을 형식 오류로 판정했습니다. 공식 Portal이 QSG document_id를 받는지는 Portal 사전 테스트에서 한 번 더 확인해야 합니다(사람이 할 일).

## 7. 바뀐 파일과 재현

| 파일 | 변경 |
| --- | --- |
| `pipelines/jb/__init__.py` | `DEFAULTS` 기본값 3개(`evidence_order`, `rewrite`, `rerank`)와 결정 근거 주석("Stage 4 Step 7" 블록) |
| `tests/test_jb.py` | 새 기본값 단언(`test_stage4_step7_defaults` 추가, rewrite·rerank 기본값 단언 수정). retrieval 순서를 전제로 한 2개 테스트는 `evidence_order: "retrieval"`을 명시. Rewrite 검색 테스트에서 rerank를 꺼 실제 API를 부르지 않게 함. 121개 OK |
| `pipelines/jb/artifacts/stage4_final.py` (새로 만듦) | 최종 비교, 채택 규칙, 오프라인 형식 검사 |
| `pipelines/jb/artifacts/preflight_check.py` | `DOC_IDS`에 QSG 2종 추가 |
| `pipelines/jb/README.md` | 4단계 구성, `stage4_eval.py` 사용법, 캐시 위치·지우는 방법, 자동 채점은 평가 전용이라는 설명 |
| `pipelines/jb/.gitignore` | `stage4_final.py` 예외 |

```
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config s7_base --repeat 3 --override '{"evidence_order": "retrieval", "rewrite": null, "rerank": null}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config s7_cited_nr --repeat 3 --override '{"evidence_order": "cited_first", "rewrite": null, "rerank": null}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config s7_multi --repeat 3 --override '{"evidence_order": "cited_first", "rewrite": {"mode": "multi", "max_queries": 3}, "rerank": null}'
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_eval.py --config s7_rerank --repeat 3      # 이제 기본값과 같음
.venv/Scripts/python.exe pipelines/jb/artifacts/stage4_final.py
```

(기본값이 바뀌었으므로, 위 재현 명령은 비교 키를 모두 명시한 형태입니다. 실제 11/24 실행의 `s7_base`는 override 없이, `s7_multi`·`s7_rerank`는 `rerank` 없이 실행했으며 당시 기본값으로 같은 구성이었습니다. 새 이름으로 실행하세요. 같은 이름에 다른 override를 주면 하네스가 거부합니다.)

비용(답변 + 채점): 답변 약 273 × ($0.00043 + $0.00044 + $0.00054 + $0.00107) ≈ $0.70, 무효 `s7_cited` 약 $0.15, 채점 약 $0.07, Preflight 약 $0.01.

## 8. 사람이 할 일

- [ ] 결과를 확인하고 커밋·push, main PR. 이번 Step 7과 관계없는 작업 트리 변경(`eval/dhs-portal-*` 파일)은 따로 판단해 주세요.
- [ ] `DEFAULTS["rewrite"]`를 `expand`로 바꿨던 다른 작업이 아직 필요한지 확인(이번 변경으로 `multi`로 덮어씀).
- [ ] 1절 위험 확인: 비용 2.5배와 답 없음 응답(유형 A)을 받아들일지, 아니면 `s7_multi`(`rerank: None`)로 갈지.
- [ ] 8001 제출 서버를 재시작하고 Portal 사전 테스트를 다시 실행(코드 SHA 변경, 색인은 그대로). 특히 QSG document_id가 PASS되는지와 보고 모델을 확인.
- [ ] `docs/submissions.md`에 SHA, 구성(`s7_rerank`), 비교 점수(93.7, 기준선 85.8)를 기록.
