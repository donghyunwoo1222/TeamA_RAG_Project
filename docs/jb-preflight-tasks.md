# jb 파이프라인: 사전 테스트·첫 공식 제출 준비 (WorkPlace 작업)

2026-11-23 · 브랜치 `jb/pipeline-dev` · 선행 문서 [오늘 작업 리스트](2026-11-23-tasks.md), [공식 제출·평가 규칙](official-submission.md), [jb 3단계](jb-stage3-retrieval-tasks.md)

jb는 3단계 Step 5(`0bb44ec`)까지 끝나 검색 → evidence·retrieved_chunk_ids·거절까지 동작합니다. 이 문서는 사전 테스트(Preflight)를 통과하고 22:00 전에 첫 공식 제출을 하기까지의 WorkPlace 작업을 정리합니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다. 사전 테스트는 Step 1~4를 모두 마친 뒤 사람이 한 번에 실행합니다.

## 1. 범위와 공통 조건

| 포함 | 제외 (11/24 이후) |
| --- | --- |
| 공식 임베딩(`text-embedding-3-small`) 전환, Hybrid·거절 임계값 재조정 | Step 6 Re-ranking, Step 7·8 |
| `gpt-6-luna` 최소 답변 생성(근거 5개로 1회 호출) | 쿼리 리라이트·캐시, 프롬프트 튜닝 |
| 응답 `usage`(실제 토큰)와 `usage.embedding_model` | 생성 모델 비교 |
| 로컬 Contract 검사(Preflight 흉내), 제출 기록 양식 | Streamlit |

공통 조건(모든 Step):
- 수정은 `pipelines/jb/`와 `tests/test_jb.py` 안에서만 합니다. `main.py`는 바꾸지 않습니다(공용 파일).
- 실행은 `.venv/Scripts/python.exe`로 합니다. 패키지 설치, git commit/push는 WorkPlace에서 할 수 없으므로 필요하면 "사람이 할 일"로 적습니다.
- API 키는 루트 `.env`에서 읽고, 키 값을 출력·로그·파일·응답에 쓰지 않습니다.
- 공식 모델 외(Gemini, KURE-v1, 다른 OpenAI 모델)는 답변 경로에서 쓰지 않습니다. 비교용 코드는 남겨도 됩니다.

## 2. 사람이 먼저 할 일

- [ ] 루트 `.env`에 `OPENAI_API_KEY`가 있는지 확인 (`pipelines/jb/.env.example`에 키 이름만)
- [ ] 서버 PC 지정, 절전 해제, 방화벽 8001 인바운드 허용 또는 ngrok/Cloudflare Tunnel 준비
- [ ] `python main.py --pipeline jb --serve --host 0.0.0.0 --port 8001`로 띄워 다른 PC·휴대폰에서 `/health` 200 확인 (Step 1 전 현재 코드로 해도 됨)
- [ ] Portal [Agent 설정]에 기본 주소 저장 (인증 "없음")

## 3. Step 목록

| Step | 제목 | 실행 한도 | 선행 | 결과물 |
| --- | --- | --- | --- | --- |
| 1 | 공식 임베딩 전환과 거절 임계값 재설정 | 짧은 작업 | 사람 준비(.env) | `__init__.py` 설정, 새 색인, `preflight_step1_summary.md` |
| 2 | gpt-6-luna 연결 확인 | 짧은 작업 | 없음 (1과 동시 가능) | `pipelines/jb/generate.py --check` 결과 |
| 3 | LLM 답변 생성과 usage | 긴 작업 | 1, 2 | `generate.py`, `answer()` 교체, 테스트 |
| 4 | 로컬 Contract 검사와 회귀 확인 | 짧은 작업 | 3 | `artifacts/preflight_check.py`, `preflight_summary.md` |
| 5 | 제출 준비 문서 | 짧은 작업 | 4 | README, `docs/submissions.md` |

### Preflight - Step 1. 공식 임베딩 전환과 거절 임계값 재설정

실행 한도: 짧은 작업

```text
jb 파이프라인의 임베딩을 공식 모델 text-embedding-3-small로 바꾸고, Hybrid 설정과 거절 임계값을 이 모델 기준으로 다시 정해 주세요. 수정은 pipelines/jb/ 안에서만 하고 main.py는 바꾸지 않습니다. 실행은 .venv/Scripts/python.exe로 합니다. 판정 규칙은 docs/jb-stage3-retrieval-tasks.md 3절(주 지표 확장셋 필터 on MRR@10, 0.02 안의 차이는 단순한 쪽, 거절은 확장셋 부당 거절 1건 이하)을 따릅니다. 배경: docs/official-submission.md 4절(공식 평가에서 Gemini 임베딩 금지), docs/2026-11-23-tasks.md 1절.

[할 일]
1. pipelines/jb/__init__.py의 EMBEDDER를 "openai"로 바꿉니다. data/.indexes/jb/emb_text-embedding-3-small_Dp 캐시가 있으므로 다시 임베딩하지 않는지 확인합니다.
2. artifacts/compare_retrieval.py로 청킹 D′(chunks.jsonl, 부모 chunks_B.jsonl), --embedder openai, 필터 on, --multi-model union에서 bm25 / vector / hybrid(weights 1:1, 1:2, 2:1, k_rrf 60, candidates 50)를 확장셋(artifacts/jb_eval.jsonl)과 기본셋(eval/practice-questions.jsonl)으로 비교합니다. --out은 artifacts/compare_retrieval_openai.md, --log는 같은 이름의 .jsonl로 지정해 기존 compare_retrieval.md를 덮어쓰지 않습니다.
3. 3절 규칙으로 검색 구성(A vector 또는 B hybrid)과 가중치를 정해 __init__.py의 HYBRID(또는 검색 방식 설정)에 반영합니다. 결정 이유를 주석 한 줄로 남깁니다.
4. artifacts/stage3_step5_threshold.py를 OpenAI 임베딩 기준으로 실행해 1위 Vector 코사인(필요하면 RRF 점수도) 분포를 답 있음/없음으로 나눠 보고, ABSTAIN_SIGNAL·ABSTAIN_THRESHOLD를 다시 정합니다. 기존 0.736은 Gemini 기준이라 그대로 쓰면 안 됩니다.
5. python main.py --pipeline jb --build로 색인을 다시 만들고 새 index_run_id를 확인합니다. --question "DCP-T730DW 저소음 모드 설정 방법"이 이전과 같은 답·쪽을 내는지, --eval eval/practice-questions.jsonl의 evidence 적중과 P95를 확인합니다.
6. pipelines/jb/README.md의 환경 변수 설명을 "OPENAI_API_KEY 필수, GEMINI_API_KEY는 비교 실험에만"으로 고칩니다.
7. tests/test_jb.py를 실행하고, 임계값·임베딩 이름에 묶인 테스트가 있으면 새 값에 맞게 고칩니다.

[완료 기준] pipelines/jb/artifacts/preflight_step1_summary.md에 지표표(Gemini Step 4 수치와 나란히), 채택 구성과 이유, 임계값 분포·혼동표(답 있음/없음 × 거절/응답), 기본 10문항 evidence 적중·P95, 새 index_run_id를 적어 주세요.
```

### Preflight - Step 2. gpt-6-luna 연결 확인

실행 한도: 짧은 작업

```text
공식 생성 모델 gpt-6-luna를 호출하는 작은 모듈과 연결 확인 명령을 만들어 주세요. 수정은 pipelines/jb/ 안에서만 합니다. API 키는 루트 .env의 OPENAI_API_KEY를 embed.load_env()와 같은 방식으로 읽고, 키 값은 출력하지 않습니다. 패키지는 이미 설치된 openai를 씁니다(pipelines/jb/requirements.txt).

[pipelines/jb/generate.py]
- 상수 GENERATION_MODEL = "gpt-6-luna", EMBEDDING_MODEL = "text-embedding-3-small"(embed.OPENAI_MODEL과 같은 값인지 assert).
- generate(messages, timeout_s, max_output_tokens) -> (text, usage dict{input_tokens, output_tokens}, latency_ms). SDK 응답의 usage 값을 그대로 쓰고 추정하지 않습니다. 네트워크·5xx만 1회 재시도하고, 재시도 토큰도 합산합니다.
- python -m pipelines.jb.generate --check: ① openai 패키지 버전 ② 짧은 한국어 질문 1회 호출 성공 여부(실패하면 401/404(모델 없음)/429/네트워크를 구분) ③ 응답에 보고된 model 문자열 ④ usage 필드 이름과 값 ⑤ 호출 시간을 표로 출력합니다. Chat Completions와 Responses API 중 SDK 버전에서 동작하는 쪽을 쓰고, 어느 쪽을 썼는지 출력합니다.

[완료 기준] --check 출력 표를 결과 요약에 붙여 주세요. 모델 이름이 다르게 보고되거나(예: 날짜 접미사) 호출이 실패하면 그 사실과 오류 종류를 그대로 적고, 사람이 Portal Q&A에 물어볼 문장을 제안해 주세요.
```

### Preflight - Step 3. LLM 답변 생성과 usage

실행 한도: 긴 작업

```text
pipelines/jb/__init__.py의 answer()가 검색 근거로 gpt-6-luna 답변을 만들고, 응답에 Team Agent API v2의 usage를 넣도록 바꿔 주세요. 수정은 pipelines/jb/와 tests/test_jb.py 안에서만 하고 main.py는 바꾸지 않습니다. 규격은 docs/official-submission.md 5절(응답 필드, 토큰 집계, 형식 오류)을 그대로 따릅니다. Step 1(임베딩·임계값)과 Step 2(generate.py)가 끝난 상태에서 시작합니다.

[답변 생성]
- 거절이 아니면 상위 부모 근거 최대 5개(부모 text, 절 경로, document_id, PDF 쪽)와 질문으로 generate()를 1회 호출합니다. 부모 text가 길면 근거당 토큰 상한을 두고 자릅니다(tiktoken).
- 프롬프트(한국어, 상수로 둠): 주어진 근거 안에서만 답함 / 질문의 모델과 다른 모델 내용은 쓰지 않음 / 근거로 답할 수 없으면 정해진 표식(예: [NO_ANSWER])만 출력 / 간결하게 절차·값 위주 / 근거 번호를 답에 표시하지 않아도 됨.
- 표식이 나오면 abstained true, evidence [], 거절 문장으로 바꿉니다. 거절 사유(low_score / out_of_scope / llm_no_answer)를 로그에 남깁니다.
- 저소음 모드 추출 답변 경로는 LLM 경로로 통일할지 유지할지 결과를 보고 정하고, 이유를 주석으로 남깁니다.
- LLM 타임아웃은 약 30초. 실패하면 지금의 근거 안내 문장(guide_answer)으로 대체하고 answer 앞에 오류를 붙이지 않되 로그에 "generation_error"를 남깁니다. 어떤 예외에도 answer()는 형식에 맞는 dict를 돌려줘야 합니다(문항당 60초 안).

[usage]
- 모든 응답에 usage = {model: "gpt-6-luna", input_tokens, output_tokens, total_tokens(= input + output), embedding_model: "text-embedding-3-small"}를 넣습니다. LLM을 부르지 않은 응답(임계값 거절, 범위 밖 모델, 추출 답변)은 토큰 0. cache_hit은 넣지 않습니다(캐시 미구현).
- 토큰은 SDK usage 합계만 씁니다. 키·헤더·request 원문은 usage와 로그에 넣지 않습니다.
- 질문 로그(data/.logs/jb/retrieval.jsonl)에 생성 시간, 토큰, 프롬프트 길이를 추가합니다.

[테스트] tests/test_jb.py에 LLM을 가짜 함수로 바꿔 끼운 테스트를 추가합니다: usage 필드·정수·합계, [NO_ANSWER] → abstained, LLM 예외 → guide 대체, 거절 시 토큰 0, 응답 64KB 이하.

[실행] main.py --pipeline jb --question 3개(저소음 모드, 다중 모델 질문 1개, 답 없는 질문 1개), --eval eval/practice-questions.jsonl(P95), 확장셋 artifacts/jb_eval.jsonl을 --eval로 돌려 부당 거절 수를 셉니다. tests/ 실행.

[완료 기준] pipelines/jb/artifacts/preflight_step3_summary.md에 응답 예시 3개(JSON 전체), 10문항 P95와 질문당 평균 토큰·예상 비용, 확장셋 거절 혼동표(Step 1과 비교), 눈으로 본 오답 유형을 적어 주세요.
```

### Preflight - Step 4. 로컬 Contract 검사와 회귀 확인

실행 한도: 짧은 작업

```text
Portal 사전 테스트(Preflight)를 흉내 내는 로컬 검사 스크립트를 만들고 실행해 주세요. 수정은 pipelines/jb/ 안에서만 합니다. 규격은 docs/official-submission.md 5절과 6절입니다.

[pipelines/jb/artifacts/preflight_check.py]
- 옵션: --base-url(기본 http://127.0.0.1:8001), --questions(기본 eval/practice-questions.jsonl), --spawn(지정하면 main.py --pipeline jb --serve --host 0.0.0.0 --port 8001을 하위 프로세스로 띄우고 끝나면 종료).
- 검사: GET /health 10초 안 200 + {"status":"ok"} / POST /agent/invoke를 질문마다 {"question", "request_id"}로 호출 / HTTP 200, JSON, UTF-8, 64KB 이하, 리다이렉트 없음 / answer 비어 있지 않은 문자열 / evidence 배열, 항목마다 document_id ∈ {MAN-INKJET-CVT830, MAN-LASER-CVL2508}, pdf_page 정수 또는 null / abstained Boolean / retrieved_chunk_ids 20개 이하 / usage.model == "gpt-6-luna", usage.embedding_model == "text-embedding-3-small", 토큰 3개가 0 이상 정수이고 total = input + output / 문항당 60초 이내.
- 질문마다 PASS/FAIL과 실패 사유, 마지막에 항목별 합계와 P95를 표로 출력합니다. 하나라도 FAIL이면 종료 코드 1.
- 응답 본문에 "sk-" 같은 키 모양 문자열이 있는지도 검사합니다.

[실행] --spawn으로 기본 10문항을 돌리고, 결과 표를 pipelines/jb/artifacts/preflight_summary.md에 저장합니다. tests/ 전체를 실행합니다. git status로 data/.indexes, data/.logs, .env가 추적 대상이 아닌지 확인합니다.

[완료 기준] preflight_summary.md에 항목별 PASS 수, P95, 실패가 있으면 원인과 수정 내용을 적어 주세요. 모두 PASS여야 다음 단계(사람의 Portal 사전 테스트)로 넘어갑니다.
```

### Preflight - Step 5. 제출 준비 문서

실행 한도: 짧은 작업

```text
첫 공식 제출을 위한 문서를 정리해 주세요. 코드는 바꾸지 않습니다.

[할 일]
1. pipelines/jb/README.md에 "공식 제출 실행" 절을 추가합니다: 필요한 환경 변수(OPENAI_API_KEY), build → preflight_check.py → serve(--host 0.0.0.0) 순서의 명령, 확인해야 할 index_run_id, 서버를 끄면 안 되는 시점.
2. docs/submissions.md를 새로 만들어 제출 기록 표를 둡니다. 열: 날짜, 차수, 접수 시각(KST), 파이프라인, 40자리 Commit SHA, index_run_id, 검색 구성(임베딩·가중치·임계값), 메모(200자 이내), 상태, 점수(Answer/Evidence/Composite), 비고. 11/23 1차 행은 SHA와 점수를 비운 채로 구성만 채웁니다.
3. docs/2026-11-23-tasks.md의 B·C·D 체크박스 중 Step 1~4로 끝난 항목을 체크하고, 남은 사람 작업(E: main merge, 서버 재시작, 사전 테스트, 공식 제출)을 그대로 둡니다.
4. git diff로 이번 작업에서 바뀐 파일 목록을 확인하고, main에 merge하기 전에 사람이 볼 확인 목록(변경 파일, 새 의존성 없음 또는 있음, .env·키 미포함)을 결과 요약에 적습니다.

[완료 기준] README 절, docs/submissions.md, 갱신한 체크박스, merge 전 확인 목록을 결과 요약에 적어 주세요.
```

## 4. Step 5 이후 사람이 할 일 (제출 담당)

1. `jb/pipeline-dev`를 PR로 main에 merge하고, main 최신 커밋의 40자리 SHA를 확인합니다.
2. 서버 PC에서 main의 그 커밋을 받아 `--build`(필요하면) → `preflight_check.py` 통과 → `--serve --host 0.0.0.0 --port 8001`로 실행합니다.
3. Portal [Agent 설정]의 Endpoint가 지금 주소와 같은지 확인하고 **사전 테스트**를 실행합니다. 실패하면 고친 뒤 다시 실행합니다(횟수 차감 없음). PASS 뒤에는 Endpoint와 인증 방식을 바꾸지 않습니다.
4. **1차 공식 제출**: 20:00 전 목표, 늦어도 21:00. 결과가 FINALIZED될 때까지 서버·터널·PC를 유지하고 코드·색인을 바꾸지 않습니다. `docs/submissions.md`에 기록합니다.
5. 2차 제출(선택, 11/23은 점수 미반영): 피드백용 실험 구성으로 22:00 전에 접수합니다.
6. 11/24 09:00 이후 사전 테스트를 다시 실행합니다(그 전 PASS는 만료).

## 5. 일정

| 시간 | 작업 |
| --- | --- |
| 오전 | 사람 준비, Step 1·2 (동시) |
| 오후 이른 시간 | Step 3 |
| 오후 늦은 시간 | Step 4·5 |
| 17:00~19:00 | 4절 1~3 (merge, 서버, 사전 테스트) |
| 19:00~21:00 | 1차 공식 제출 |

Step 3가 늦어지면 Step 1 결과(검색 근거 안내 답변)로 21:00 전에 제출합니다. 이때 LLM을 쓰지 않으므로 usage는 넣지 않습니다. 11/23에는 usage가 없어도 사전 테스트에서 경고만 나옵니다. 쓰지 않은 모델을 보고하지 않도록 하고, Step 4는 usage 검사를 빼고 실행합니다. 이 경우 11/24 09:00 전에 Step 3를 끝내야 합니다.
