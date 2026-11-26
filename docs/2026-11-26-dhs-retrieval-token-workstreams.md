# DHS 정확도·토큰 계획: 분리 환경별 작업 분할

2026-11-26 · 근거 문서: [DHS 정확도 개선 및 입력 토큰 절감 계획](2026-11-26-dhs-retrieval-token-optimization-plan.md) · 기준 브랜치 `dhs/token-v2`

물리적으로 분리된 환경(PC)마다 AI 하나가 작업 하나를 맡습니다. 환경끼리는 **git 브랜치와 커밋된 결과 파일로만** 주고받습니다. 각 작업의 "제목"과 "프롬프트"를 그대로 복사해 해당 환경의 AI에 등록합니다.

## 한눈에 보기

| 환경 | 작업 | 브랜치 | 소유 파일 (이 작업만 수정) | 선행 조건 |
| --- | --- | --- | --- | --- |
| 0 (조정) | 공통 준비, 통합, 최종 비교 | `dhs/token-v2` | `pipelines/dhs/settings.py`, 이 문서 | 없음 |
| A | 평가 기반: 새 30문항, 하위 항목 추적, 토큰 집계 | `dhs/ws-a-eval` | `eval/dhs_v2/` 아래 전부 | 0 |
| B | 실험 1: 동일 근거 중복 제거 | `dhs/ws-b-dedup` | `pipelines/dhs/evidence_dedup.py`(신규), `official.py`의 `answer_input`·`generate_compound` | 0 (A의 추적 도구는 측정 단계부터) |
| C | 실험 2: 하위 질문별 리랭킹·원문 발췌 | `dhs/ws-c-rerank` | `pipelines/dhs/generation_evidence.py`, `pipelines/dhs/evidence_rerank.py`(신규) | 0 (최종 측정은 B 병합 후) |
| D | 복합 질문 분해 진단 (R2-E25 `#51` 누락) | `dhs/ws-d-compound` | `pipelines/dhs/compound.py`, `__init__.py`의 `compound_items`·`compound_contexts` | 0, A의 추적 도구 |
| E | v3 브로슈어 색인 | `dhs/ws-e-brochure` | `pipelines/dhs/brochure.py`(신규), `__init__.py`의 `DOCUMENTS`·`index_path`·`build_index`·`build_mode_index` | 0 |

- **실행 시점:** A·B·C·D·E는 동시에 시작할 수 있습니다. 다만 B·C·D가 효과를 측정하려면 A의 추적 도구가 필요하므로, A는 추적 도구(작업 A의 1~3)를 먼저 커밋합니다.
- **나중에 맡길 작업:** 계획의 "질문 임베딩·검색 결과 캐시"는 내부 반복 테스트용이라 우선순위가 낮습니다. A가 끝난 뒤 같은 환경에 작업 A2로 맡깁니다(맨 아래).
- **이번 분할에서 제외:** 완성 답변 캐시는 공식 평가에서 쓰지 않으므로 다루지 않습니다. 프롬프트 캐시 적중 여부는 이미 `DH_LLM_LOG`의 `cached_tokens`로 기록됩니다.

## 0. 공통 준비 (조정 환경, 다른 작업보다 먼저) — 완료

1. **기준 브랜치 (완료):** `jb/pipeline-dev`의 dhs 커밋 `c751e65`에서 `dhs/token-v2`를 만들어 push했습니다. jb 작업과 섞이지 않게, 이후 dhs 작업은 모두 이 브랜치에서 갈라지고 이 브랜치로 합칩니다.
   - **run2 결과 복원:** `jb/pipeline-dev`의 jb 커밋 `91c1e35`·`60bf12a`가 같은 이름의 파일에 다른 dhs 실행 결과를 덮어썼습니다. 그래서 `eval/expected/dhs-round2-*-run2.*`를 원본(`3529cf2`, 병합 전 87.9)으로 되돌렸습니다.
   - **파일 이름 규칙:** 이후 결과는 각 작업의 `eval/dhs_v2/<작업>/` 아래에만 씁니다. 다른 작업이나 jb 쪽 결과 파일 이름을 재사용하지 않습니다.
2. **설정 키 선등록 (완료):** 여러 작업이 `settings.py`의 `SETTINGS`를 동시에 고쳐 충돌하지 않도록, 아래 키를 기본값 `off`(E는 `v2`)로 미리 등록했습니다. 값 검증만 하고 동작은 없습니다. 동작은 각 작업이 구현합니다.

   | 키 | 값 | 담당 |
   | --- | --- | --- |
   | `DH_EVIDENCE_DEDUP` | `off`/`on` | B |
   | `DH_EVIDENCE_RERANK` | `off`/`on` | C |
   | `DH_INDEX_VERSION` | `v2`/`v3` | E |
   | `DH_EMBED_CACHE` | `off`/`on` | A2 |

3. **공통 `.env` (`pipelines/dhs/.env`):** 모든 환경은 아래 값으로 맞춥니다. API 키만 각자 넣습니다. 계획 3단계의 "같은 모델·색인·설정" 조건이 이것입니다.

   ```dotenv
   DH_MODE=official
   DH_QSG_MODE=hybrid
   DH_MANUAL_TABLES=rows
   DH_SEARCH_SUPPLEMENT=on
   DH_LLM_QUERY_REWRITE=off
   DH_LLM_LOG=full
   DH_RULE_FIRST=on
   DH_LEAN_PROMPT=on
   DH_EVIDENCE_DEDUP=off
   DH_EVIDENCE_RERANK=off
   DH_INDEX_VERSION=v2
   DH_EMBED_CACHE=off
   OPENAI_API_KEY=본인_키
   ```

   **채점용 키 (저장소 맨 위 `.env`):** 채점 스크립트 `eval/grade_results.py`는 jb의 채점 코드를 그대로 써서, 키를 저장소 맨 위 `.env`에서 읽습니다. 그래서 저장소 맨 위에도 `.env`를 만들고 같은 키를 한 줄 넣습니다. 이 파일이 없으면 채점이 모두 "OPENAI_API_KEY not set"으로 실패합니다. 이 파일도 커밋하지 않습니다.

   ```dotenv
   OPENAI_API_KEY=본인_키
   ```

4. **git에 없는 자료 배포:** `data/`는 git 추적 대상이 아닙니다. 공유 드라이브 등으로 아래 파일을 각 환경의 같은 경로에 복사합니다. 각 환경이 색인을 다시 빌드하면 임베딩 비용이 드므로 색인도 복사해서 씁니다.

   | 경로 | 크기(바이트) | SHA-256 | 필요 |
   | --- | ---: | --- | --- |
   | `data/MAN-INKJET-CVT830.pdf` | 8,739,442 | `8887de50224f50958ce4652873feb1761904176854e3f70517e6710a9d401287` | 전체 |
   | `data/MAN-LASER-CVL2508.pdf` | 6,680,155 | `b53fe97856ebb4cf5c7c1a1f0c21893452bd70337363a4e16e4f5b64e0992280` | 전체 |
   | `data/QSG-INKJET-CVT830.pdf` | 8,463,180 | `9c48b9b77861f38384c260dc3156bbc616ab35d113d21de8aad74b7b90891c10` | 전체 |
   | `data/QSG-LASER-CVL2480.pdf` | 2,087,017 | `46ae3f930e39901434c11ebaf7dd18d31102f2bff567b783cf2aa074eb1ee43b` | 전체 |
   | `data/BRO-INKJET-T830.pdf` | 1,783,078 | `9e91abc9a92ca6fa0e7ff5178b2228d5fa931732b4cde043a616051524f7adad` | E (다른 작업은 선택) |
   | `data/BRO-LASER-L2805.pdf` | 783,912 | `74f6a2f8f628ae346593f52b6d330a0cba95e2f8f9f4edc53d5f2c27e9988949` | E (다른 작업은 선택) |
   | `data/.indexes/dhs/brother-v2.steps.official.json.gz` | 8,923,130 | `be2a4fb2aed38d9a80ffbdd02dedf7f62210416a6511835c07cb3e3bfd7537f2` | 전체 |
   | `data/.indexes/dhs/brother-v2.pages.official.json.gz` | 8,729,536 | `c3f917a64edaf81d77adc36019f92bed7094c09873c6b43f65428c4b6df93486` | 전체 |
   | `data/.indexes/dhs/brother-v2.manual-rows.v4.json.gz` | 13,452 | `a3d803cc17ab5754b51bdf900fc30f0d3cb29f9988c66f01fd6ceb4dd8a561ee` | 전체 |

   복사한 뒤 저장소 루트에서 해시를 확인합니다(cmd):

   ```bat
   .venv\Scripts\python.exe -c "import hashlib,pathlib;[print(hashlib.sha256(p.read_bytes()).hexdigest(), p) for p in sorted(pathlib.Path('data').glob('*.pdf'))+sorted(pathlib.Path('data/.indexes/dhs').glob('*.gz'))]"
   ```

   해시가 맞으면 질문 하나로 설정 요약과 동작을 확인합니다. 시작 줄에 공통 `.env` 값이 `(.env)`로 나와야 합니다.

   ```bat
   .venv\Scripts\python.exe main.py --pipeline dhs --question "DCP-T830DW는 어떤 방식의 프린터입니까?"
   ```
5. **토큰 사용 규칙:**
   - 개발 중에는 3~5문항 스모크 실행만 합니다.
   - 30문항 이상 전체 실행은 작업별 측정 단계에서 한 번씩만 합니다. 현재 30문항 1회는 생성 약 80~100k 토큰입니다.
   - 결과 파일은 반드시 커밋해서 다른 환경이 다시 실행하지 않고 재사용하게 합니다(AGENTS.md "검증 결과 재사용").

## 공통 규칙 (모든 작업 프롬프트에 포함됨)

- AGENTS.md를 먼저 읽고 따릅니다. 특히 "DHS 회귀 방지 규칙"을 지킵니다.
- 소유 파일 밖은 수정하지 않습니다. 다른 작업의 파일을 고쳐야 하면 멈추고 보고합니다.
- 새 동작은 모두 `.env` 플래그 뒤에 두고, `off`일 때 기존 요청 내용과 결과가 같아야 합니다.
- 결과·리포트는 `eval/dhs_v2/<작업>/` 아래에 커밋합니다. `.env`와 `data/`는 커밋하지 않습니다.

---

## 작업 A — 평가 기반

**제목**

```text
DHS v2 평가 기반: 새 30문항 고정, 하위 항목 추적, 토큰 집계
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md의 "0. 공통 준비"와 "공통 규칙", 그리고 AGENTS.md를 먼저 읽으세요. 브랜치 dhs/token-v2에서 dhs/ws-a-eval을 만들어 작업합니다. 이 작업이 수정할 수 있는 곳은 eval/dhs_v2/ 아래뿐입니다. pipelines/는 수정하지 않습니다.

목표: B·C·D가 같은 기준으로 효과를 측정할 수 있게 평가 도구와 고정 문항을 만듭니다. 우선순위는 정확도와 인용 유효성, 그다음이 토큰입니다.

1. 새 30문항 세트 eval/dhs_v2/new30.jsonl을 만듭니다.
   - 원문(PDF 쪽)과 정답 근거가 있는 질문만 씁니다. 기존 round2·expected-100과 겹치지 않게 합니다.
   - 단일·두 모델·복합·보류·사양표·오류 메시지·절차가 고루 섞이게 합니다. 복합 질문은 6문항 이상 넣습니다.
   - 각 문항에 sub_items를 둡니다. 하위 항목마다 질문 조각, 정답 핵심(answer_hint), 정답 근거(document_id, pdf_page)를 적습니다. 단일 질문은 sub_items 1개입니다.
   - 같은 형식으로 회귀 대조군 eval/dhs_v2/controls.jsonl을 만듭니다. eval/expected/expected-100.jsonl의 EXP-001·002·013·014·039~043과, R2-E25를 포함합니다.

2. 하위 항목 추적 도구 eval/dhs_v2/trace.py를 만듭니다.
   - 입력: 문항 파일, main.py --eval 결과 파일, data/.logs/dhs/llm-*.jsonl(DH_LLM_LOG=full).
   - 결과와 로그는 응답 usage.trace_id로 연결합니다.
   - 하위 항목마다 세 가지를 판정합니다: (a) 정답 근거가 검색 후보(retrieved_chunk_ids)에 있는가, (b) 실제 모델 입력(LLM 요청의 pages 또는 source_texts)에 남았는가, (c) 최종 인용이 그 주장을 뒷받침하는가.
   - 실패를 분류합니다: a 실패는 검색 문제, a 성공·b 실패는 입력 축소 회귀, b 성공·c 실패는 생성·검증 문제.
   - 문항별 토큰을 집계합니다: 생성 입력, 생성 출력, 임베딩, cached_tokens, 호출 수, 지연. llm_skipped 문항도 표시합니다.
   - 출력: 문항별 표와 합계를 담은 md 리포트, 같은 내용의 jsonl.

3. 실행 스크립트 eval/dhs_v2/run.py를 만듭니다.
   - 설정 이름(예: baseline, dedup, dedup_rerank)과 문항 파일을 받아 main.py --eval과 eval/grade_results.py를 차례로 실행합니다. 이어서 trace.py를 실행해 eval/dhs_v2/runs/<설정>/에 결과를 저장합니다.
   - --rounds 2를 주면 같은 문항을 두 회차 순차 실행하고, 회차 간 답변·유효 인용이 유지됐는지 비교합니다(포털 재현성 확인).
   - 플래그는 셸 환경 변수로 넘깁니다. 셸 값이 .env보다 우선합니다.

4. 개발 중에는 3문항 스모크로만 확인합니다. 1~3을 커밋하고 push한 뒤 다른 환경에 알립니다.

5. 기준선을 측정합니다: baseline 설정(공통 .env 그대로)으로 new30과 controls를 각 1회 실행합니다. 결과와 리포트를 eval/dhs_v2/runs/baseline/에 커밋합니다.

완료 기준: trace.py가 R2-E25에서 벨 시간·외선 수신·내선 수신 세 하위 항목을 각각 a/b/c로 판정합니다. baseline 리포트에 30문항의 실제 API 총 토큰(임베딩 포함)과 생성 토큰이 분리돼 나옵니다.
```

---

## 작업 B — 실험 1: 동일 근거 중복 제거

**제목**

```text
DHS 실험 1: 동일 근거 블록 중복 제거 (DH_EVIDENCE_DEDUP)
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md의 "0. 공통 준비"와 "공통 규칙", AGENTS.md, pipelines/dhs/README.md를 먼저 읽으세요. 브랜치 dhs/token-v2에서 dhs/ws-b-dedup을 만들어 작업합니다.

소유 파일: pipelines/dhs/evidence_dedup.py(신규), pipelines/dhs/official.py의 answer_input과 generate_compound, tests/test_dhs_evidence_dedup.py(신규). generation_evidence.py, compound.py, __init__.py는 수정하지 않습니다.

목표: DH_EVIDENCE_DEDUP=on이면 같은 원문 블록을 생성 입력에 한 번만 보냅니다. 검색 후보와 순서, 색인, 답변 판단 규칙은 고정합니다.

1. 현재 중복을 측정합니다. data/.logs/dhs/llm-*.jsonl(full)의 request에서 다음을 셉니다.
   - pages 본문에 이미 있는 표 행이 grounding.rows의 복원 행으로 다시 들어가는 경우
   - 복합 질문에서 같은 문서·PDF 쪽·원문 블록이 여러 item에 반복되는 경우
   중복 토큰이 어디에 몇 개 있는지 eval/dhs_v2/b-dedup/duplicates.md로 정리합니다.
2. 같은 문서·PDF 쪽·원문 블록이면 본문을 한 번만 보내고, 각 항목은 블록 ID로 참조합니다.
   - 인용에 쓰는 문서 ID와 실제 PDF 쪽수는 그대로 유지합니다.
   - 모델 범위나 적용 조건이 조금이라도 다른 조각은 합치지 않습니다.
   - LLM에 블록 ID 참조 방식을 설명하는 지시는 최소 길이로 씁니다.
3. 테스트를 작성합니다.
   - off일 때 요청(지시문·입력·스키마)이 바이트 단위로 같음
   - on일 때 모델 범위가 다른 조각은 남음
   - 인용 키가 원래 문서 ID와 PDF 쪽으로 해석됨
   tests/test_dhs_*.py 전체가 통과해야 합니다.
4. 측정: 작업 A의 eval/dhs_v2/run.py가 push되면, dedup 설정(DH_EVIDENCE_DEDUP=on)으로 new30과 controls를 1회 실행합니다. A의 baseline과 하위 항목별 a/b/c, 토큰을 비교한 리포트를 eval/dhs_v2/b-dedup/report.md로 커밋합니다.

채택 조건: 정답·유효 인용·정상 보류가 baseline과 같고, b(모델 입력에 남음) 실패가 늘지 않아야 합니다. 회귀가 있으면 적용 범위를 줄여 다시 확인하고, 그래도 남으면 원인과 함께 보고합니다.
```

---

## 작업 C — 실험 2: 하위 질문별 리랭킹과 원문 발췌

**제목**

```text
DHS 실험 2: 하위 질문별 근거 리랭킹·유형별 발췌 (DH_EVIDENCE_RERANK)
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md의 "0. 공통 준비"와 "공통 규칙", AGENTS.md를 먼저 읽으세요. 브랜치 dhs/token-v2에서 dhs/ws-c-rerank를 만들어 작업합니다.

소유 파일: pipelines/dhs/generation_evidence.py, pipelines/dhs/evidence_rerank.py(신규), tests/test_dhs_evidence_rerank.py(신규). official.py, compound.py, __init__.py는 수정하지 않습니다.

목표: DH_EVIDENCE_RERANK=on이면, 이미 확보한 검색 후보 안에서 질문이 요구하는 모델·사양 항목·단위·적용 조건을 직접 뒷받침하는 블록을 우선 배치하고, 근거 유형에 맞는 범위만 발췌합니다. 기존 검색 점수와 문서 메타데이터만 씁니다. 근거 선택을 위한 LLM 추가 호출은 하지 않습니다. 모든 질문에 같은 상위 N개 제한을 두지 않습니다.

1. 유형별 발췌 범위
   - 사양표: 표 제목, 관련 열 제목, 요청 모델의 행 또는 열, 값·단위, 그 값에 적용되는 각주
   - 오류 메시지: 오류명 또는 코드, 원인, 조치, 해당 모델의 적용 범위
   - 절차: 요청한 절차의 제목, 필요한 전제·주의, 순서가 이어지는 단계
   - 복합 질문: 하위 질문마다 직접 근거를 확보합니다. 공유 블록은 B의 중복 제거가 처리하므로 여기서는 하위 질문별 선택만 합니다.
2. 기준 사례: 주소록의 이름 길이를 묻는 질문에서는 해당 모델의 "최대 16자" 문장이 "저장 용량 40개" 표보다 먼저 와야 합니다. 이 사례를 테스트로 고정합니다.
3. 안전장치: 필수 모델 행이나 각주가 빠지거나 적용 조건이 불명확하면, 생성 호출 전에 그 항목의 원문 범위를 넓힙니다. 원문에서 확인할 수 없는 값·기능은 기존 보류 규칙을 그대로 따릅니다.
4. 테스트: off일 때 select_excerpts 결과가 기존과 같아야 합니다. 유형별 발췌와 범위 확장 규칙을 테스트하고, tests/test_dhs_*.py 전체가 통과해야 합니다.
5. 측정: 조정 환경이 B를 dhs/token-v2에 병합하면, 그 브랜치를 rebase한 뒤 dedup_rerank 설정(DH_EVIDENCE_DEDUP=on, DH_EVIDENCE_RERANK=on)으로 new30과 controls를 1회 실행합니다. B 병합 전에는 rerank 단독 스모크만 합니다. 결과는 eval/dhs_v2/c-rerank/report.md로 커밋합니다.

채택 조건은 작업 B와 같습니다. 특히 b(모델 입력에 남음) 실패가 하나라도 생기면, 그 문항을 입력 축소 회귀로 보고 먼저 해결합니다.
```

---

## 작업 D — 복합 질문 분해 진단

**제목**

```text
DHS 복합 질문: 하위 항목 유지 진단과 수정 (R2-E25 #51 누락)
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md의 "0. 공통 준비"와 "공통 규칙", AGENTS.md, eval/expected/dhs-token-options-onoff-20261126.md의 R2-E25 항목을 먼저 읽으세요. 브랜치 dhs/token-v2에서 dhs/ws-d-compound를 만들어 작업합니다.

소유 파일: pipelines/dhs/compound.py, pipelines/dhs/__init__.py의 compound_items와 compound_contexts, tests/test_dhs_compound.py. official.py, generation_evidence.py, __init__.py의 다른 함수는 수정하지 않습니다.

목표: 근거를 줄이기 전에, 복합 질문의 모든 요청 항목이 분해·검색 후보·실제 생성 입력에 남는지 확인하고 빠지는 단계를 고칩니다.

1. R2-E25(벨 시간 설정, 외선 수신, 내선 수신 #51)를 단계별로 추적합니다.
   - 질문 분해: compound_items가 내선 수신을 별도 항목으로 만드는가
   - 검색 후보: 항목별 compound_contexts에 #51 원문 쪽이 있는가
   - 생성 입력: LLM 요청의 source_texts에 #51 문장이 남는가(DH_LLM_LOG=full 로그)
   어느 단계에서 빠지는지 eval/dhs_v2/d-compound/e25-trace.md로 정리합니다. 작업 A의 trace.py가 있으면 그것을 쓰고, 없으면 로그를 직접 읽습니다. 확인에 필요한 LLM 실행은 R2-E25 1문항 1~2회로 제한합니다.
2. round2와 expected-100의 복합 질문 전체를 API 없이 분해만 돌려, 질문의 요청 항목 수와 분해된 항목 수가 맞지 않는 문항을 목록으로 만듭니다.
3. 원인이 분해 단계이면 compound.py를 고칩니다. 원인이 검색이나 발췌 단계이면 고치지 말고, 해당 작업(C 또는 조정 환경)에 넘길 내용을 보고서에 적습니다.
4. 분해 규칙을 바꾸면 EXP-001·002를 정상 사례로 반드시 함께 확인합니다(AGENTS.md). 복합 질문 전체를 다시 분해해 다른 문항의 항목이 바뀌지 않았는지 비교표를 남깁니다.
5. 측정: 수정이 있으면 controls와 new30의 복합 질문만 1회 실행해 eval/dhs_v2/d-compound/report.md로 커밋합니다.

완료 기준: R2-E25의 세 하위 항목이 생성 입력까지 모두 남거나, 남지 않는 이유와 담당 단계가 보고서에 명시돼 있어야 합니다.
```

---

## 작업 E — v3 브로슈어 색인

**제목**

```text
DHS v3 색인: 브로슈어 2종 추가와 표 구조 보존 (DH_INDEX_VERSION=v3)
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md의 "0. 공통 준비"와 "공통 규칙", AGENTS.md, pipelines/dhs/README.md를 먼저 읽으세요. 브랜치 dhs/token-v2에서 dhs/ws-e-brochure를 만들어 작업합니다.

소유 파일: pipelines/dhs/brochure.py(신규), pipelines/dhs/__init__.py의 DOCUMENTS·index_path·build_index·build_mode_index, tests/test_dhs_brochure.py(신규), eval/dhs_v2/e-brochure/. 검색·생성 함수와 official.py는 수정하지 않습니다.

목표: Day-4용 v2 색인은 그대로 두고, Day-5 예고 자료인 브로슈어 2종(BRO-INKJET-T830, BRO-LASER-L2805)을 넣은 v3 색인을 별도로 만듭니다. DH_INDEX_VERSION=v2(기본)에서는 파일 이름, 색인 내용, 검색 결과가 지금과 같아야 합니다.

1. data/의 브로슈어 2종의 SHA-256과 PDF 쪽수를 공지 값과 대조하고, DOCUMENTS에 고정합니다.
2. v3 색인은 별도 파일 이름(예: brother-v3.*)으로 만듭니다.
   - 청크마다 문서 ID, 실제 PDF 쪽수, 모델 열, 사양 행, 측정 조건, 각주를 함께 보존합니다.
   - 표는 열(모델)과 행(사양) 관계가 청크 안에서 유지돼야 합니다.
   - 기존 문서의 벡터는 build_vectors의 텍스트 재사용으로 다시 임베딩하지 않습니다. 새로 임베딩하는 청크 수와 예상 토큰을 빌드 전에 출력합니다.
3. 대조 사례를 테스트로 고정합니다.
   - BRO-INKJET-T830 6·7쪽: 대상 모델과 비대상 모델의 열, ESAT의 ipm과 에코 모드의 ppm이 다른 값으로 구분됨
   - BRO-LASER-L2805 5쪽: MFC-L2805DW와 HL-L2400D 열이 구분되고, MFC-L2805DW의 ADF가 50매로 나옴
4. 브로슈어 질문 10문항을 eval/dhs_v2/e-brochure/questions.jsonl로 만듭니다. 작업 A의 sub_items 형식을 따르고, 브로슈어 사양과 설명서 설정 방법을 함께 묻는 질문을 3문항 이상 넣습니다.
5. 측정: DH_INDEX_VERSION=v3로 브로슈어 10문항과 controls를 1회 실행합니다.
   - 우선 검색 정확도를 봅니다. 정답 쪽이 검색 후보에 있는지 확인합니다.
   - 다음으로 불필요한 표 본문이 생성 입력에 들어가는지 봅니다.
   - 출처나 측정 조건이 다른 값을 구분해 답하는지, 주장마다 해당 문서와 쪽을 인용하는지 확인합니다.
   결과는 eval/dhs_v2/e-brochure/report.md로 커밋합니다. controls는 v2와 결과가 같아야 합니다.
```

---

## 작업 A2 — 내부 테스트용 임베딩·검색 캐시 (A 완료 후, 선택)

**제목**

```text
DHS 내부 테스트용 질문 임베딩·검색 결과 캐시 (DH_EMBED_CACHE)
```

**프롬프트**

```text
docs/2026-11-26-dhs-retrieval-token-workstreams.md와 AGENTS.md를 먼저 읽으세요. dhs/token-v2의 최신 상태에서 dhs/ws-a2-cache를 만들어 작업합니다. 소유 파일: pipelines/dhs/cache.py(신규), official.py의 embed 함수 한 곳에 넣는 호출 연결, tests/test_dhs_cache.py(신규).

DH_EMBED_CACHE=on이면 같은 질문을 반복하는 내부 테스트에서 질문 임베딩과 검색 결과를 data/.cache/dhs/에 재사용합니다. 캐시 키에는 임베딩 모델, 질문 텍스트, 색인 파일(DH_INDEX_VERSION 포함)의 수정 시각, 검색 관련 설정(DH_SEARCH_SUPPLEMENT, DH_QSG_MODE, DH_MANUAL_TABLES, DH_EVIDENCE_*)을 넣습니다. 색인이나 검색 설정이 바뀌면 이전 캐시를 재사용하지 않습니다. 공식 평가와 포털 제출에서는 off로 둡니다.

측정: 작업 A의 run.py로 같은 30문항을 두 번 실행해 적중률, 임베딩 호출 수, 검색 시간을 기록하고, 답변·인용이 캐시 off와 같은지 확인합니다. 결과는 eval/dhs_v2/a2-cache/report.md로 커밋합니다.
```

---

## 통합과 최종 비교 (조정 환경)

1. **병합 순서:** A → B → D → C → E 순서로 `dhs/token-v2`에 병합합니다.
   - D를 C보다 먼저 합치는 이유: 분해 수정이 C의 하위 질문별 선택 입력을 바꾸기 때문입니다.
   - 각 병합 뒤 `tests/test_dhs_*.py` 전체와 controls 스모크를 확인합니다.
2. **최종 비교 (계획 "비교 순서와 채택 기준")**
   - 비교 대상: baseline → dedup → dedup_rerank
   - 실행: new30과 1차 포털 문항, controls를 같은 설정으로 실행합니다. 포털 방식 재현성이 필요하면 `--rounds 2`로 실행합니다.
   - 기록: 실제 API 총 토큰(임베딩 포함)과, 포털 T(두 회차 보고 생성 토큰 합)를 별도 열로 기록합니다.
3. **채택:** 정답·유효 인용·정상 보류를 유지하는 설정 중 30문항 실제 API 토큰이 90,000에 가장 가까운 것을 `.env` 기본값으로 정합니다.
   - 참고: R2-E는 현재 생성 토큰만 108,111이라, 목표까지 최소 18,111을 더 줄여야 합니다.
   - 모델·조건이 바뀌거나 복합 질문의 하위 항목·각주가 빠진 문항은 다시 확인한 뒤에 채택합니다.
4. **마무리:** 결과를 `eval/dhs_v2/final-report.md`로 정리하고, `dhs/token-v2`를 main에 PR로 올립니다.
