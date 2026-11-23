# 검색 54가지 비교: JB WorkPlace 작업 등록용

2026-11-23 · 근거 문서: [검색 구성 54가지 비교 평가 계획](2026-11-23-grid54-eval-plan.md), [11/23 작업 리스트](2026-11-23-tasks.md) B항

JB WorkPlace에 아래 3개 작업을 순서대로 등록합니다. 각 작업의 "제목"과 "프롬프트" 블록을 그대로 복사해 붙여 넣습니다.

| 순서 | 작업 | 시점 | 선행 조건 |
| --- | --- | --- | --- |
| 1 | R1·S1 실행과 판정 | 지금 | 없음 |
| 2 | 결과 반영(DEFAULTS·빌드·임계값·eval) | 1 완료 후 | `grid54_summary.md`의 '공식 구성 결정' |
| 3 | R2 참고 실행 | 1차 공식 제출 후 또는 11/24 | 1 완료(`compare_grid54_openai.jsonl`) |

---

## 작업 1

**제목**

```text
검색 54가지 비교: OpenAI R1·S1 실행과 판정
```

**프롬프트**

```text
docs/2026-11-23-grid54-eval-plan.md(검색 구성 54가지 비교 평가 계획)를 먼저 읽고, 그 문서의 3절 사전 점검, 4절 R1·S1 실행, 5절 판정, 6절 결과 정리를 수행하세요. 참고 문서: docs/2026-11-23-tasks.md B항, pipelines/jb/artifacts/stage3_summary.md, pipelines/jb/README.md.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. 파이프·리다이렉트·export는 쓰지 않습니다.

1. 사전 점검(계획 3절)
   - 루트 .env에 OPENAI_API_KEY가 있는지 확인합니다. 값은 출력하지 않습니다.
   - 청크 수가 chunks_D 2,473, chunks_Dp 2,477, chunks_B 1,331인지 확인합니다.
   - chunks.jsonl과 chunks_Dp.jsonl의 SHA-256이 같은지 확인합니다.
   - 문제가 있으면 멈추고 보고합니다.

2. R1을 실행합니다. 기본 질문셋인 공개 DEV(`eval/dev-questions.jsonl`), 공통셋(`jb_questions.jsonl`), 확장셋(`jb_eval.jsonl`)이 모두 평가되고 결과에서 세 세트가 각각 표시되는지 확인합니다:
   .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl --retriever bm25 vector hybrid --embedder openai --weights 1:2 --multi-model union --model-filter on off --out pipelines/jb/artifacts/compare_grid54_openai.md --log pipelines/jb/artifacts/compare_grid54_openai.jsonl --quiet

3. S1도 같은 기본 질문셋 세 개로 실행합니다:
   .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl --retriever hybrid --embedder openai --weights 1:1 2:1 --multi-model union --model-filter on --out pipelines/jb/artifacts/compare_grid54_openai_weights.md --log pipelines/jb/artifacts/compare_grid54_openai_weights.jsonl --quiet
   - --out을 빼면 compare_retrieval.md를 덮어쓰므로 절대 빼지 않습니다.

4. 판정(계획 5절)
   - 주 지표는 확장셋(jb_eval.jsonl) 필터 on MRR입니다. 0.02 넘게 앞서야 이긴 것으로 봅니다.
   - 0.02 안이면 더 단순한 쪽을 고릅니다: 검색기 BM25→Vector→Hybrid, 가중치 1:1 우선, 청킹 B→D′→D.
   - 정하는 순서는 필터 → 검색기 → Hybrid 가중치 → 청킹입니다.
   - 동률이면 공통셋 MRR, Evidence@5, 놓치는 질문 수 순서로 봅니다.

5. pipelines/jb/artifacts/grid54_summary.md를 계획 6절 형식으로 씁니다.
   - 54칸 표: Gemini·KURE 칸은 '미실행'으로 둡니다.
   - OpenAI 상세표: Hit@1/Hit@5/MRR/Evidence@5/부모 토큰@5/Ans·NoAns top1/질문 임베딩 P95
   - 판정 기록
   - 놓치는 질문: 3단계의 N04·T05·T09·T10과 비교합니다.
   - 재현 정보: 명령, 시각, 임베딩 캐시 생성/재사용, 청크 SHA
   - 마지막에 '공식 구성 결정' 절을 둡니다. 필터, 검색기, 가중치, 청킹을 한 줄씩 적습니다.

6. 이 작업에서는 pipelines/jb/__init__.py의 DEFAULTS, 청크 파일, 색인을 바꾸지 않습니다. 반영은 다음 작업에서 합니다.

산출물(모두 pipelines/jb/artifacts/): compare_grid54_openai.md/.jsonl, compare_grid54_openai_weights.md/.jsonl, grid54_summary.md

마지막 보고: 결정된 공식 구성과 그 근거 수치, 3단계 기준(확장 Hit@5 ≥ 0.828, 공통 Hit@5 ≥ 0.889) 충족 여부를 적습니다.
```

---

## 작업 2

**제목**

```text
OpenAI 공식 구성 반영: DEFAULTS·빌드·거절 임계값·eval
```

**프롬프트**

```text
pipelines/jb/artifacts/grid54_summary.md의 '공식 구성 결정' 절을 읽고, 그 구성을 jb 파이프라인 기본값으로 반영하세요. 절차는 docs/2026-11-23-grid54-eval-plan.md 7절과 docs/2026-11-23-tasks.md B항을 따릅니다. grid54_summary.md가 없거나 결정이 비어 있으면 아무것도 바꾸지 말고 멈춘 뒤 보고합니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. 파이프·리다이렉트는 쓰지 않습니다.

1. pipelines/jb/__init__.py의 DEFAULTS(와 EMBEDDER)를 결정된 구성으로 바꿉니다: embedder openai(text-embedding-3-small), 검색기, Hybrid 가중치, 청킹.
   - 청킹을 B로 바꾸면 chunk.DEFAULT_STRATEGY와 CHUNKS_FILE도 함께 바꿉니다.
   - 가중치를 바꾸면 retrieve.STEP4_HYBRID도 맞춥니다.
   - check_defaults()가 통과해야 합니다.

2. .venv/Scripts/python.exe main.py --pipeline jb --build 를 실행하고 새 index_run_id를 기록합니다.

3. 거절 임계값을 다시 정합니다.
   - pipelines/jb/artifacts/stage3_step5_threshold.py를 읽고, 현재(OpenAI) 색인 기준으로 실행합니다(예: --prefix grid54_openai).
   - '확장셋 부당 거절 1건 이하'를 만족하면서 답 없음을 가장 많이 거절하는 값으로 ABSTAIN_THRESHOLD를 바꿉니다.
   - 지금의 0.736은 Gemini 코사인 기준이라 그대로 쓰면 안 됩니다.
   - 여유(답 있음 최솟값 − 답 없음 최댓값)도 기록합니다.

4. 먼저 공개 DEV 10문항을 실행합니다: `.venv/Scripts/python.exe main.py --pipeline jb --eval eval/dev-questions.jsonl`. DEV-01~08 근거 적중(분모 8), DEV-09·10 정보 부족 거부 여부, 응답 형식과 P95를 기록합니다.
   이어서 공통셋(`pipelines/jb/artifacts/jb_questions.jsonl`)과 확장셋(`pipelines/jb/artifacts/jb_eval.jsonl`)을 각각 `--eval`로 실행합니다. 세 질문셋 결과를 섞지 말고 각각 기록합니다. 정확한 인자는 README.md와 pipelines/jb/README.md를 확인합니다. 다음을 점검합니다.
   - evidence 적중, 부당 거절 수, 답 없음 거절 수, P95
   - 형식: 빈 answer 0건, evidence ≤ 5, pdf_page 정수

5. tests/를 실행합니다(python -m pytest 또는 README의 unittest 명령).

6. 결과를 기록합니다.
   - grid54_summary.md에 '반영 결과' 절을 추가합니다. index_run_id, 새 임계값과 여유, eval 결과를 적고, 3단계 Gemini 기준(stage3_summary.md 4절)과 비교합니다.
   - pipelines/jb/README.md에서 기본 임베딩·검색 구성을 설명하는 문장도 바꿉니다.

주의: API 키 값을 출력하거나 파일에 쓰지 않습니다. 생성 모델(gpt-6-luna) 연결은 이 작업 범위가 아닙니다.

마지막 보고: 바뀐 파일, index_run_id, 임계값, eval 요약, 테스트 결과를 적습니다.
```

---

## 작업 3

**제목**

```text
검색 54가지 비교: Gemini·KURE R2 참고 실행
```

**프롬프트**

```text
docs/2026-11-23-grid54-eval-plan.md의 R2(4절)를 실행하고, pipelines/jb/artifacts/grid54_summary.md의 54칸 표를 완성하세요. 참고용 실행이라 공식 구성(pipelines/jb/__init__.py의 DEFAULTS, 색인, 임계값)은 바꾸지 않습니다. grid54_summary.md나 pipelines/jb/artifacts/compare_grid54_openai.jsonl이 없으면 멈추고 보고합니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다.

1. 사전 확인
   - 루트 .env에 Gemini API 키가 있는지 확인합니다. 값은 출력하지 않습니다.
   - KURE용 CUDA를 확인합니다:
     .venv/Scripts/python.exe -c "import torch; print(torch.cuda.is_available())"

2. 실행:
   .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl --retriever vector hybrid --embedder gemini kure --weights 1:2 --multi-model union --model-filter on off --out pipelines/jb/artifacts/compare_grid54_ref.md --log pipelines/jb/artifacts/compare_grid54_ref.jsonl --quiet
   - 한 임베딩만 실패하면 그 임베딩만 빼고 다시 실행합니다. 이때 출력 이름에 _gemini 또는 _kure를 붙여 앞서 만든 결과 파일을 덮어쓰지 않게 합니다.

3. grid54_summary.md의 54칸 표에서 '미실행' 칸을 채웁니다. BM25 칸은 임베딩과 무관하므로 compare_grid54_openai.md의 값을 세 임베딩 칸에 똑같이 적습니다.

4. 'R2 참고 비교' 절을 추가합니다.
   - 같은 청킹·검색기에서 OpenAI 대비 Gemini·KURE의 확장셋 MRR 차이
   - 임베딩과 상관없이 유지되는 경향(필터 on 우위, Hybrid 대 Vector 순위, 청킹 순위)
   - 거절 신호 분포(Ans/NoAns top1) 차이
   - 질문 임베딩 P95
   - 재현 정보: 명령, 시각, 캐시 생성/재사용

마지막 보고: 54칸 표 완성 여부와 공식 모델로 바꿔서 손해 본 정도(MRR 차이)를 요약합니다.
```
