# 검색 구성 54가지 비교 평가 계획

2026-11-23 · 근거 문서: [11/23 작업 리스트](2026-11-23-tasks.md) B항, [공식 제출·평가 규칙](official-submission.md) 4번, [3단계 결론](../pipelines/jb/artifacts/stage3_summary.md), [jb 3단계](jb-stage3-retrieval-tasks.md)

이 문서의 목적은 두 가지입니다. 첫째, 공식 임베딩(`text-embedding-3-small`)으로 바뀐 조건에서 **오늘 제출할 검색 구성(청킹·검색기·Hybrid 가중치)**을 다시 정합니다. 둘째, 지금 하네스로 시험할 수 있는 54가지 조합을 같은 질문셋과 같은 판정 기준으로 한 표에 남깁니다. 3단계 수치는 Gemini 기준이라 공식 구성 판정에 그대로 쓸 수 없습니다.

## 1. 54가지의 정의

| 축 | 값 | 수 | 비고 |
| --- | --- | --- | --- |
| 청킹 | D(`chunks_D.jsonl`, 2,473), D′(`chunks_Dp.jsonl`, 2,477), B(`chunks_B.jsonl`, 1,331) | 3 | 부모는 모두 `chunks_B.jsonl`(하네스 기본값) |
| 임베딩 | `openai`(text-embedding-3-small), `gemini`(gemini-embedding-2, 접두어), `kure`(KURE-v1, 로컬) | 3 | 공식 제출은 `openai`만 허용 |
| 검색기 | BM25, A Vector, B Hybrid | 3 | Hybrid = RRF k60 · 후보 50 · BM25:Vector 1:2 · 다중 모델 union |
| 모델 필터 | on, off | 2 | |

3 × 3 × 3 × 2 = **54칸**

- **실제로 다른 실행은 42개입니다.** BM25는 임베딩을 쓰지 않아서 임베딩 3종의 결과가 같습니다. BM25 6개(청킹 3 × 필터 2)는 한 번만 돌리고 세 임베딩 칸에 똑같이 적습니다.
- **공식 제출 후보는 OpenAI 18칸뿐입니다**(BM25 6칸 포함). Gemini·KURE 36칸은 참고용입니다. 공식 모델로 바꿔서 손해 본 정도를 재고, 발표 자료에 씁니다.
- **고정 조건:** 색인 텍스트 `embed_text`, 질문셋 3개(우선 검증용 공개 DEV `eval/dev-questions.jsonl` 10문항, 공통 `jb_questions.jsonl` 10문항, 확장 `jb_eval.jsonl` 51문항), 판정 방식(작은 청크 쪽 범위로 Hit·MRR@10, 부모 쪽 범위로 Evidence@5)은 3단계와 같습니다. 세트별 결과를 따로 기록하고 합산하지 않습니다.

### 우선 평가 질문셋

공개 문항 원본과 정답 근거: [evaluation_practice.md](https://github.com/GilbertMoon/ai-agent-practice/blob/main/rag-league/student/evaluation_practice.md).

1. **먼저 공개 DEV 10문항**을 평가합니다. DEV-01~08은 근거 페이지 Hit@5·Evidence@5를 보고(분모 8), DEV-09~10은 정보 부족 질문을 답변 보류했는지 각각 확인합니다. DEV-06~08은 유사 모델 구분·복합 조건 평가입니다.
2. 그 다음 기존 공통셋 `pipelines/jb/artifacts/jb_questions.jsonl` 10문항과 확장셋 `pipelines/jb/artifacts/jb_eval.jsonl` 51문항을 각각 평가합니다. 이들은 DEV 점수와 별도로 보고합니다.
3. DEV는 공개 개발·튜닝용 표본입니다. 임계값은 확장셋 규칙으로 정하고, DEV 10개에 맞춘 하드코딩이나 100% 성능 결론은 피합니다.

### 54칸에 넣지 않은 것

| 항목 | 넣지 않은 이유 | 처리 |
| --- | --- | --- |
| 검색 C(Re-ranking, bge-reranker-v2-m3) | 로컬 모델이라 공식 규칙에 걸릴 수 있습니다. 또 Step 6에서 채택 기준(+0.02)에 못 미쳤습니다 | 하지 않음. LLM 리랭킹은 4단계에서 `gpt-6-luna`로 따로 봅니다 |
| `gemini-raw`(접두어 없음) | 공식 모델이 아닌 참고용 변형 | 하지 않음 |
| Hybrid 가중치 1:1·2:1 | 54칸은 1:2로 고정 | **OpenAI만 보조 실행 S1으로 추가**(아래 3절) |
| Hybrid per_model | Step 4에서 union이 다중 모델 질문에서 +0.2 | 하지 않음 |

## 2. 실행 순서

오늘 22:00 전에 공식 제출을 끝내야 하므로 두 번에 나눕니다.

| 단계 | 대상 | 칸 수(실행 수) | 언제 | 결과 파일(`pipelines/jb/artifacts/`) |
| --- | --- | --- | --- | --- |
| **R1** | OpenAI × 청킹 3 × BM25·Vector·Hybrid 1:2 × 필터 on/off | 18 (18) | 지금, 11/23 B항 | `compare_grid54_openai.md` / `.jsonl` |
| **S1** | OpenAI Hybrid 1:1·2:1 × 청킹 3 × 필터 on | 보조 6 | R1 직후 | `compare_grid54_openai_weights.md` / `.jsonl` |
| R2 | Gemini·KURE × 청킹 3 × Vector·Hybrid 1:2 × 필터 on/off | 36 (24, BM25는 R1 결과 재사용) | 1차 공식 제출 후 또는 11/24 | `compare_grid54_ref.md` / `.jsonl` |
| 정리 | 54칸 표, 판정, 후속 작업 | | R1·S1 직후 1차, R2 후 보완 | `grid54_summary.md` |

R1·S1만으로 오늘 공식 구성을 정할 수 있습니다. R2가 늦어지거나 실패해도 오늘 제출에는 영향이 없습니다.

## 3. 사전 점검

- [ ] `.env`(루트)에 `OPENAI_API_KEY`가 있는지 확인합니다. R2에서는 Gemini 키와 KURE용 CUDA도 확인합니다.
- [ ] 청크 수가 D 2,473 · D′ 2,477 · B 1,331인지 확인합니다. `chunks.jsonl`과 `chunks_Dp.jsonl`의 SHA-256이 같아야 합니다(`ff2e7251…`).
- [ ] 임베딩 캐시 `data/.indexes/jb/emb_{모델}_{D|Dp|B}.npy`가 모두 있습니다. 캐시는 청크 파일 SHA-256이 바뀌면 자동으로 다시 만들어집니다(`embed.py`). Step 5에서 청크를 다시 만들었기 때문에 OpenAI·KURE의 D·B 캐시는 다시 만들어질 수 있습니다. 실행 보고서의 "색인 비용" 표에서 "이번 실행에서 생성 / 재사용"을 확인하고 기록합니다. OpenAI로 다시 만들면 청킹당 약 $0.013, 7초입니다.
- [ ] `--out`을 꼭 줍니다. 주지 않으면 `compare_retrieval.md`를 덮어써서, 손으로 쓴 Step 6 결론 절이 사라집니다.
- [ ] `--multi-model union`을 꼭 줍니다. 하네스 기본값은 `per_model`입니다.
- [ ] 실행 중에는 `pipelines/jb/__init__.py`의 `DEFAULTS`와 청크 파일을 바꾸지 않습니다. 결과를 반영하는 것은 5절에서 합니다.

## 4. 실행 명령

PowerShell 기준입니다(`$ragPython` = `.venv\Scripts\python.exe`, README와 같음). `compare_retrieval.py` 기본 질문셋 세 개(DEV 10, 공통 10, 확장 51)를 사용합니다. 보고서에서 세 질문셋 결과가 따로 나오며 DEV 점수는 합산하지 않습니다.

**R1 (OpenAI 18칸)**

```powershell
& $ragPython pipelines/jb/artifacts/compare_retrieval.py `
  --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl `
  --retriever bm25 vector hybrid --embedder openai `
  --weights 1:2 --multi-model union --model-filter on off `
  --out pipelines/jb/artifacts/compare_grid54_openai.md `
  --log pipelines/jb/artifacts/compare_grid54_openai.jsonl
```

**S1 (OpenAI Hybrid 가중치)**

```powershell
& $ragPython pipelines/jb/artifacts/compare_retrieval.py `
  --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl `
  --retriever hybrid --embedder openai `
  --weights 1:1 2:1 --multi-model union --model-filter on `
  --out pipelines/jb/artifacts/compare_grid54_openai_weights.md `
  --log pipelines/jb/artifacts/compare_grid54_openai_weights.jsonl
```

**R2 (Gemini·KURE 참고, BM25 제외)**

```powershell
& $ragPython pipelines/jb/artifacts/compare_retrieval.py `
  --chunks pipelines/jb/artifacts/chunks_D.jsonl pipelines/jb/artifacts/chunks_Dp.jsonl pipelines/jb/artifacts/chunks_B.jsonl `
  --retriever vector hybrid --embedder gemini kure `
  --weights 1:2 --multi-model union --model-filter on off `
  --out pipelines/jb/artifacts/compare_grid54_ref.md `
  --log pipelines/jb/artifacts/compare_grid54_ref.jsonl
```

- **소요 시간(추정):** 기본 세 질문셋(DEV 10 + 공통 10 + 확장 51)에서 질문 벡터는 질문마다 한 번만 받고, 다른 청킹·필터 변형에서 다시 씁니다. 그래서 API 호출은 임베딩 모델당 최대 약 71회입니다(질문 중복이 있으면 감소). R1·S1은 각각 5분 안쪽입니다. R2는 Gemini 질문 임베딩(P95 약 0.6 s)과 KURE 모델 로드를 합쳐 10~20분입니다.
- **비용(추정):** R1·S1은 캐시를 다시 만들어도 $0.05 미만입니다. R2는 Gemini 캐시를 재사용하면 질문 임베딩 비용만 듭니다.
- **실패할 때:** 한 임베딩만 실패하면(키, CUDA 등) 그 임베딩만 빼고 다시 실행합니다. 출력 이름 끝에 `_kure` 같은 구분을 붙여서, 앞서 만든 결과 파일을 덮어쓰지 않게 합니다.

## 5. 지표와 판정 규칙

3단계 3절 규칙을 그대로 씁니다.

| 구분 | 지표 |
| --- | --- |
| **주 지표** | 확장셋(답 있음 46), 필터 on MRR@10 |
| 우선 DEV 지표 | DEV Hit@5·Evidence@5(답 있음 8개 기준), DEV-09·10의 거부 여부, Model@5, 부모 토큰@5, 질문 임베딩 P95 |
| 보조 지표 | 확장셋 Hit@1·Hit@5·Evidence@5, 공통셋(답 9) MRR·Hit@5, Model@5(필터 off일 때 다른 모델 섞임 정도), 부모 토큰@5, 질문 임베딩 P95 |
| 거절 신호 | 필터 on Vector 1위 코사인의 답 있음 최솟값 / 답 없음 최댓값(Ans top1 / NoAns top1) |

**판정 순서 (R1·S1, OpenAI만)**

1. **필터:** on이 off보다 확장셋 MRR이 낮지 않으면 on으로 유지합니다. 지금까지는 늘 on이 이겼습니다.
2. **검색기:** 청킹마다 BM25·Vector·Hybrid를 비교합니다. **0.02 넘게** 앞서야 이긴 것으로 봅니다. 0.02 안이면 더 단순한 쪽을 고릅니다(BM25 → Vector → Hybrid 순으로 단순).
   - 주의: OpenAI는 Vector(D′ 0.598)가 BM25(0.617)보다 낮았습니다. Gemini 때와 달리 Hybrid나 BM25가 이길 수 있습니다.
   - BM25 단독은 질문 임베딩을 쓰지 않습니다. 그래도 거절 신호(코사인)를 쓰려면 질문 임베딩이 필요하므로, 이긴다면 거절 방식을 따로 정해야 합니다.
3. **Hybrid 가중치:** R1의 1:2와 S1의 1:1·2:1을 필터 on으로 비교합니다. 0.02 안이면 1:1이 가장 단순합니다.
4. **청킹:** 앞에서 정한 검색기로 D·D′·B를 비교합니다. 0.02 안이면 B → D′ → D 순으로 단순한 쪽을 고릅니다. B로 바꾸면 `DEFAULTS["chunking"]`, `chunk.DEFAULT_STRATEGY`, `CHUNKS_FILE`을 함께 바꿉니다.
5. **동률 보조 기준:** DEV 근거 적중 및 DEV-09·10 거부 여부를 먼저 확인하고, 공통셋 MRR, 확장셋 Evidence@5, 놓치는 질문 수 순서로 봅니다. DEV 10문항은 표본이 작으므로 작은 수치 차이로 구성을 선택하지 않습니다.

**R2 (참고)**는 판정에 쓰지 않습니다. 대신 아래를 기록합니다.

- 같은 청킹·검색기에서 OpenAI 대비 Gemini·KURE의 MRR 차이
- 임베딩이 바뀌어도 순위가 유지되는 구성인지(예: 필터 on이 늘 이기는지, Hybrid가 늘 Vector보다 낮은지)

## 6. 결과 정리 형식 (`grid54_summary.md`)

1. **54칸 표:** 행은 청킹 × 검색기(9행), 열은 임베딩 3종입니다. 각 칸에 "확장 MRR on / off (공통 MRR on)"을 적습니다. R2 전에는 Gemini·KURE 칸을 "미실행"으로 둡니다.
2. **OpenAI 상세표:** 18칸 + S1 6칸에 대해 Hit@1, Hit@5, MRR, Evidence@5, 부모 토큰@5, 거절 신호, 질문 임베딩 P95를 적습니다. 질문셋별 표를 유지하고 DEV 결과를 먼저 기록합니다.
3. **판정 기록:** 5절 순서대로 비교한 쌍, 차이, 결론을 적습니다.
4. **놓치는 질문:** 선택한 구성의 확장셋에서 상위 5개 근거에 gold가 없는 질문을 적고, 3단계(N04·T05·T09·T10)와 비교합니다.
5. **재현 정보:** 실행 시각, 명령, 임베딩 캐시 생성/재사용 여부, 청크 SHA-256을 적습니다.

## 7. 결과 반영 (R1·S1 직후, 11/23 B항 나머지)

- [ ] 선택한 구성을 `pipelines/jb/__init__.py` `DEFAULTS`에 반영합니다(`EMBEDDER = "openai"`, 검색기, 청킹, Hybrid 가중치). `check_defaults()`가 통과하는지 확인합니다.
- [ ] `main.py --pipeline jb --build`를 실행하고 새 `index_run_id`를 기록합니다.
- [ ] 거절 임계값을 다시 정합니다. `stage3_step5_threshold.py --prefix grid54_openai`로 OpenAI 코사인 분포를 보고, "확장셋 부당 거절 1건 이하"를 만족하는 값을 정합니다. 지금의 0.736은 Gemini 기준이라 그대로 두면 거의 모든 질문을 거절합니다.
- [ ] `main.py --pipeline jb --eval eval/dev-questions.jsonl`을 먼저 실행합니다. DEV Hit@5·Evidence@5(답 있음 8개), DEV-09·10 거부 여부, P95를 `grid54_summary.md`에 별도로 기록합니다.
- [ ] 이어서 `main.py --pipeline jb --eval pipelines/jb/artifacts/jb_questions.jsonl` 및 `main.py --pipeline jb --eval pipelines/jb/artifacts/jb_eval.jsonl`을 각각 실행합니다. evidence 적중, 거절 수(확장셋 답 없음 5/5 목표), P95를 각각 기록하고 Gemini 기준(3단계 4절)과 비교합니다.
- [ ] `tests/`를 실행합니다.
- [ ] 결과 파일(`compare_grid54_*.md`·`.jsonl`, `grid54_summary.md`)을 커밋 대상에 넣습니다. `pipelines/jb/.gitignore`에서 제외되지 않는지 확인합니다.

## 8. 완료 기준

| 기준 | 확인 |
| --- | --- |
| R1 18칸, S1 6칸이 같은 질문셋·판정으로 실행되고 질문별 JSONL이 남음 | `compare_grid54_openai*.jsonl` |
| OpenAI 기준 공식 구성(필터·검색기·가중치·청킹)이 5절 규칙으로 정해짐 | `grid54_summary.md` 판정 기록 |
| 선택 구성의 확장셋 Hit@5 ≥ 0.828, 공통셋 Hit@5 ≥ 0.889 (3단계 기준 유지) | 상세표 |
| 새 임계값으로 확장셋 부당 거절 ≤ 1 | `--eval` |
| DEV 10문항을 먼저 검증하고 Hit@5(답 있음 8개), 정보 부족 거부 2개, P95를 기록 | `--eval eval/dev-questions.jsonl` |
| 기존 공통 10문항 `--eval` P95 ≤ 10 s | `--eval` |
| R2 36칸 기록 (오늘 필수 아님) | 54칸 표 |

## 9. 위험과 대응

| 위험 | 대응 |
| --- | --- |
| OpenAI에서 모든 구성이 3단계 기준(확장 Hit@5 0.828)에 못 미침 | 가장 높은 구성으로 오늘 제출합니다. 4단계 쿼리 리라이트·LLM 리랭킹을 앞당겨 검토합니다 |
| 답 있음과 답 없음의 코사인이 겹쳐서 임계값으로 나눌 수 없음 | 부당 거절 0을 우선해 임계값을 낮춥니다. 남는 답 없음 질문은 LLM 생성 단계의 "근거로 답할 수 없음" 표식으로 거절합니다(11/23 C항) |
| BM25가 이김 | 거절 신호에 필요한 질문 임베딩을 계속 쓰므로 지연은 같습니다. 검색 순위만 BM25로 정하고, 거절은 Vector 코사인으로 하는 구성을 검토합니다 |
| 실행 중 API 오류·지연 | 하네스를 다시 실행합니다(질문 벡터 캐시는 실행 단위라 다시 받음). 시간이 모자라면 R1만으로 판정합니다 |
| 결과 파일 덮어쓰기 | 단계마다 `--out`·`--log` 이름을 따로 씁니다(4절) |
