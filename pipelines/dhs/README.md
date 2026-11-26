# Brother RAG E (dhs)

평가한 E를 `--pipeline dhs`로 선택합니다. 기존 파이프라인과 인덱스는 각자의 실행 경로를 사용합니다. E는 사양표 행 근거와 값 검증에 검색어 확장, 복합 질문의 항목별 검색, 사양 부록 검색을 추가합니다. 추가 검색은 TF-IDF를 사용합니다.

저장소 루트에서 실행합니다. `data/` 또는 `DH_DATA_DIR`에 일반 설명서 `MAN-INKJET-CVT830.pdf`, `MAN-LASER-CVL2508.pdf`와 빠른 설정 가이드 `QSG-INKJET-CVT830.pdf`, `QSG-LASER-CVL2480.pdf`를 둡니다.

DHS는 `pipelines/dhs/.env`에서 설정을 읽습니다. 파일이 없다면 `.env.example`을 복사하고 공식 실행에 필요한 `OPENAI_API_KEY`를 설정합니다. 셸이나 배포 환경에 지정한 값이 파일보다 우선합니다. 파일을 수정한 뒤에는 실행 중인 DHS 프로세스를 다시 시작하세요.

```powershell
python -m pip install -r pipelines/dhs/requirements.txt
python main.py --pipeline dhs --build
python main.py --pipeline dhs --serve --host 0.0.0.0 --port 8001
```

빌드는 PDF의 SHA-256을 확인합니다. 인덱스는 데이터 디렉터리의 `.indexes/dhs/`에 생성합니다. 공식 페이지 벡터가 없으면 빌드할 때 API 호출이 필요합니다. 서버는 `GET /health`와 `POST /agent/invoke`를 제공합니다. 이 버전은 `brother-v2.manual-rows.v4.json.gz`를 읽으므로 기존 설치는 인덱스를 다시 빌드합니다.

예상 질문 49문항 비교를 재현할 때는 `DH_MODE=official`, `DH_QSG_MODE=hybrid`, `DH_MANUAL_TABLES=rows`, `DH_SEARCH_SUPPLEMENT=on`을 사용합니다. `.env.example`의 추가 검색 값은 `off`입니다.

## LLM 검색어 확장

`pipelines/dhs/.env.example`을 같은 폴더의 `.env`로 복사한 뒤, 공식 모드에서 단일 질문에 적용하려면 다음처럼 설정합니다.

```dotenv
DH_LLM_QUERY_REWRITE=on
```

기본값은 `off`입니다. 값을 바꾼 뒤 DHS를 다시 시작하세요. 같은 이름의 셸 환경 변수가 있으면 그 값이 우선합니다.

기존 후보를 구한 뒤 `gpt-6-luna`가 짧은 검색 구절을 하나 제안합니다. 원문에 붙여 키워드 검색을 한 번 더 하고, 제안이 원문 PDF 텍스트에 있는 적용 모델의 새 페이지를 최대 두 개 추가합니다. 원문 질문을 답변 모델에 그대로 전달합니다. 제안이 비어 있거나 호출이 실패하면 기존 검색 결과로 답합니다. 기존 인덱스를 재사용합니다.

옵션을 켜면 해당 질문에 생성 호출이 최대 한 번 추가됩니다. 리라이팅 호출의 타임아웃은 5초입니다. 추가 임베딩은 없습니다. 응답 `usage`의 `input_tokens`·`output_tokens`는 답변 생성 호출만 집계하고, 리라이팅을 포함한 전체 생성 호출 토큰은 `usage.llm_calls`에 나옵니다(`DH_LLM_LOG`가 `off`가 아닐 때). 복합 질문과 오프라인 모드는 기존 실행 경로를 사용합니다. 옵션을 끄려면 `.env`에서 `DH_LLM_QUERY_REWRITE=off`로 설정합니다.

## 토큰 절감 옵션

네 옵션 모두 기본값은 `off`이며 `.env`에서 켭니다. `off`일 때는 기존 동작과 요청 내용이 같습니다.

| 설정 | `on`일 때 |
| --- | --- |
| `DH_RULE_FIRST` | 단일 질문(`DH_MANUAL_TABLES=rows`)에서 생성 답을 쓰지 않는 결정 규칙(용지 무게, 급지 슬롯, Legal 복사, ADF 적재, QSG 전화 범위, 팩스 그룹, 검증된 설명서 사실, 주소록 길이, 사양·용량, 항목 없음)을 생성 호출 전에 확인합니다. 규칙이 답을 정하면 LLM을 호출하지 않고 `usage.llm_skipped=true`, 토큰 0으로 반환합니다. 기본 순서와 달리 이 규칙들이 생성 답의 근거 검사(`missing_requested_fact`, 수동 급지 걸림 근거 재확인)보다 먼저 실행됩니다. |
| `DH_LEAN_PROMPT` | 보내는 페이지에 표 행 근거(`grounding.rows`)가 없으면 행 관련 지시와 `row_claims` 스키마를, 빠른 설정 가이드 페이지가 없으면 가이드 관련 지시를 뺍니다. 복합 질문은 한 항목이라도 필요한 지시는 공통 지시에 남깁니다. 제한 인용(`limitation`) 지시와 스키마는 항상 보냅니다. |
| `DH_EVIDENCE_DEDUP` | 표 행 근거(`grounding.rows`)로 이미 전달되는 복원 행의 `행 요약:` 줄을 페이지 발췌에서 뺍니다. 원문 행과 `grounding.rows`는 그대로 보냅니다. |
| `DH_EVIDENCE_RERANK` | 생성 직전 발췌에서 (1) 질문 모델이 적용되지 않는 다른 제품군 설명서·빠른 설정 가이드 쪽을 빼고(알려진 모델이 없으면 모두 유지, `grounding` 필수 쪽은 항상 유지), (2) 쪽이 `>>` 모델 목록으로 절차가 나뉘어 있으면 질문 모델의 절차는 끝까지, 다른 모델의 절차는 빼고 보냅니다. 검색 후보와 `retrieved_chunk_ids`는 바뀌지 않습니다. |

```dotenv
DH_RULE_FIRST=on
DH_LEAN_PROMPT=on
DH_EVIDENCE_DEDUP=on
DH_EVIDENCE_RERANK=on
```

## 답변 정책 (`DH_ANSWER_POLICY`)

기본값은 `v1`(기존 동작)입니다. `v2`는 추론형 질문에서 맞는 "아니요·불가" 답이 보류로 바뀌는 문제를 줄입니다.

| 항목 | `v2`일 때 |
| --- | --- |
| 부정 답변 검증 | 제한 인용이 없거나 기존 검사를 통과하지 못한 부정 답이라도, 인용한 페이지가 다음 중 하나로 뒷받침하면 통과합니다. G1: 명시적 제한 문장이 있고 답과 표현이 겹침. G2: 답의 숫자가 모두 인용 페이지나 질문에 있고(사양 범위·목록), 제한 인용은 원문에 그대로 있음. G3: "충분한가", "바로 써도 되나요"처럼 전제나 방법을 묻는 질문. "목록에 없음"만으로 미지원이라고 하는 답은 지금처럼 보류합니다. |
| 복합 질문 모델 범위 | 제한 인용 페이지에 모델 표시가 없으면 `grounding.source_models`의 페이지 적용 모델로 확인합니다. |
| 지시문 | 모든 하위 질문에 답하기, 일부만 확인되면 확인된 부분은 답하고(`abstained=false`) 나머지만 확인 불가로 밝히기, 범위·목록으로 판단한 불가는 그 원문 줄을 `limitation`에 인용하기 |

추론 연습 60문항에서 52.7 → 71.3~71.9점, 대조군 10문항과 포털 30문항은 변화가 없었습니다(`eval/dhs_v2/2026-11-26-evaluation-summary.md`).

## 예약 설정 키

`DH_INDEX_VERSION`(`v2`/`v3`), `DH_EMBED_CACHE`는 [작업 분할 문서](../../docs/2026-11-26-dhs-retrieval-token-workstreams.md)의 작업 E·A2가 구현할 키입니다. 지금은 값 검증만 하고 동작에 영향이 없습니다.

## 설정 확인과 LLM 호출 로그

`--build`, `--question`, `--eval`, `--serve` 모두 시작할 때 모든 `DH_*` 값을 검증하고, 적용된 값과 출처(`.env` 또는 `shell`)를 stderr에 한 줄로 출력합니다. 허용되지 않은 값이 있으면 질문을 처리하기 전에 종료합니다. `OPENAI_API_KEY`는 `set`/`missing`으로만 표시합니다.

다른 설정 파일로 실행하려면 셸에서 `DH_ENV_FILE`을 지정합니다. 상대 경로는 현재 폴더에서 찾고, 없으면 `pipelines/dhs/`에서 찾습니다.

```powershell
$env:DH_ENV_FILE = '.env.eval'   # pipelines/dhs/.env.eval
python main.py --pipeline dhs --eval eval/dev-questions.jsonl
```

`DH_LLM_LOG`는 질문마다 LLM 호출 내용을 `data/.logs/dhs/llm-YYYYMMDD.jsonl`에 한 줄로 남깁니다.

| 값 | 기록 내용 |
| --- | --- |
| `off` | 기록하지 않음 |
| `meta` (기본값) | 적용 설정, 호출별 종류(`answer`, `compound_answer`, `query_rewrite`, `embedding`)·모델·파라미터·소요 시간·토큰(`cached_tokens`, `reasoning_tokens` 포함)·요청/응답 길이, 내부 검증 이벤트, 최종 보류 여부와 근거 |
| `full` | `meta`에 더해 보낸 지시문과 입력(질문, 페이지 본문, draft, grounding), 검증 전 모델 원래 출력, 최종 답변. 질문당 약 10KB |

응답 `usage.trace_id`로 `invoke-YYYYMMDD.jsonl`의 응답과 `llm-YYYYMMDD.jsonl`의 호출 기록을 연결합니다. API 키와 요청 헤더는 기록하지 않으며, 기록에 실패해도 답변은 정상으로 반환합니다. 임베딩은 벡터 없이 입력 텍스트만 남기고, 인덱스 빌드의 임베딩 호출은 메타 정보만 기록합니다.

## 평가 범위

E는 기존 50문항에서 엄격 기준 42/50 및 44/50, 별도 20문항에서 13/20을 기록했습니다. 별도 20문항을 원문으로 대조한 답변 정확도는 12/15이며, 보류 정확도는 2/5입니다. 이 평가에서 근거 없이 미지원을 단정한 응답이 세 건 있었습니다.
