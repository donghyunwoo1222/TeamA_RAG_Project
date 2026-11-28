# jb Streamlit UI (5단계 WP7)

시연·디버깅용입니다. 평가는 API로 합니다. `answer()`와 코드의 `DEFAULTS`는 바꾸지 않습니다.

## 실행 (프로젝트 루트에서)

```powershell
.venv\Scripts\python.exe -m streamlit run pipelines/jb/ui/app.py
.venv\Scripts\python.exe pipelines/jb/ui/check_ui.py   # API 호출 없는 확인(화면 렌더·로그 읽기)
```

질문 1건마다 `gpt-6-luna`·`text-embedding-3-small`을 호출하고 `data/.logs/jb/retrieval.jsonl`에 `request_id = ui-…`로 한 줄을 남깁니다. 8001 제출 서버와는 다른 프로세스입니다.

## 화면 구성

| 영역 | 내용 |
| --- | --- |
| 사이드바: 구성 | index_run_id, **ENV_APPLIED**(.env로 바뀐 값: env 이름·DEFAULTS 키·적용 값), DEFAULTS 요약(읽기 전용, .env로 바뀐 키 ● 표시), 세션 override JSON |
| 질문하기 | 질문셋 불러오기(dev 10문항·expected-100만), 질문, 모델 선택(질문에 없으면 앞에 붙임), 답변, 상태 배너, 소요 시간·토큰·abstained, evidence 표(문서·제목·PDF 쪽·절 경로·source_url `#page=N` 링크), 응답 JSON |
| 상태 배너 | ✅ 정상 답변 / 🟡 근거 부족(보류, abstain_reason 설명) / 🔍 검색 오류(임베딩 실패·BM25 대체) / 🧠 생성 오류(generation_error) / ⛔ 내부 오류 / 📂 색인 없음 |
| 디버그 패널: 검색 단계 | Hybrid 상위 10(RRF 점수, BM25·Vector 순위), 리랭크 후 상위 10과 rerank 정보, BM25·Vector 상위 10, doc_hint·query_synonyms·page_route |
| 디버그 패널: LLM 입력·인용 | LLM에 넘긴 부모 목록(호출마다, UI 세션 캡처), llm_k, 인용 줄·번호·인용된 부모, generation, evidence_order·evidence_page·neighbor·sibling |
| 디버그 패널: 보조 경로 | router·ask_slots·followup·procedure_head 사용 여부와 상세, `record["assist"]` 전체, abstain_retry 등 |
| 디버그 패널: 11/27 이후 로그 키 | `bm25_slot`, `chain_link`, `prereq_link`, `section_next`, `evidence_cap`, `spec_main_row`, `env_switches`, `assist` |
| 로그 보기 탭 | API 호출 없이 retrieval.jsonl을 끝에서부터 읽음. 최근 UI 요청 목록, request_id·log_id 직접 조회, 같은 디버그 패널 |

## 제한과 보호

- 질문셋은 고정 목록 두 개만 열 수 있습니다(파일 선택·경로 입력 없음). 포털·day1·D4 문항 파일은 `load_question_set()`이 거부합니다.
- 로그 보기 목록은 `ui-` 요청만 보이고, id로 직접 찾은 UI 외 줄은 질문 문장을 숨깁니다.
- override는 이 프로세스의 `DEFAULTS`를 호출 하나 동안만 바꾸고 되돌립니다. import 때 모듈 상수로 복사되는 키(retriever, chunking, embedder, hybrid, neighbor, prompt_version, llm_evidence, abstain)는 반영되지 않으므로 거부합니다.
- "LLM에 넘긴 부모 목록"은 retrieval.jsonl에 없어 호출 동안 `build_messages`를 감싸 기록합니다(호출 뒤 원복). 로그 보기 탭·캐시 적중에서는 표시되지 않습니다.
- API 키는 화면에 쓰지 않습니다. 이름에 key/token/secret이 든 값과 `sk-…` 문자열은 가립니다.

## 확인 결과 (2026-11-28, API 호출 없음)

`check_ui.py` 26/26 PASS: 허용 질문셋 2개 로드·다른 파일 3건 거부, 실제 로그에서 log_id·request_id 조회, 오류 4종 구분, ENV_APPLIED 21행, override 거부·복원, 화면 렌더(질문 탭·로그 탭·디버그 탭 5개) 예외 없음, API 키 값 미노출.
실제 질문(dev 10문항 중 정상 답·보류·다중 모델 3문항)은 사람이 확인합니다.
