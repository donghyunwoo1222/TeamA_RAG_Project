# QSG 청킹: JB WorkPlace 작업 등록용

2026-11-24 · 근거 문서: [QSG 청킹 전략](jb-qsg-chunking-strategy.md) 10절(Step Q0~Q8)

JB WorkPlace에 아래 6개 작업을 등록합니다. 각 작업의 "제목"과 "프롬프트" 블록을 그대로 복사해 붙여 넣습니다. Q0(평가 규칙 확인)과 Q8(반영)은 WorkPlace 작업이 아닙니다. Q0은 사람이 Portal 공지로 확인하고, Q8은 WP6 결과와 Q0 결론을 보고 따로 정합니다.

| 순서 | 작업 | Step | 선행 조건 | 같이 돌려도 되는 작업 |
| --- | --- | --- | --- | --- |
| WP1 | 모델 카탈로그·`models.py` 도입과 질문 모델 해석 수정 | Q1, Q2 | 없음 | WP3, WP4 |
| WP2 | 카탈로그 속성 채우기 | Q3 | WP1 | WP3, WP4 |
| WP3 | QSG 쪽 이미지와 영역 명세 작성 | Q4 | 없음 | WP1, WP2, WP4 |
| WP4 | QSG 질문셋 초안 | Q6 | 없음(WP3 이미지가 있으면 사용) | WP1, WP2, WP3 |
| WP5 | QSG 어댑터 `qsg.py` | Q5 | WP2 완료, WP3 **사람 검토 통과** | 없음 |
| WP6 | 실험 비교와 반영 권고 | Q7 | WP1, WP5 완료, WP4 **사람 검토 통과** | 없음 |

WP1·WP2와 WP5·WP6은 `retrieve.py`·`models.py`·`models.json`을 함께 고치므로 동시에 돌리지 않습니다.

사람이 확인할 지점은 세 곳입니다.

1. WP3 뒤: `pipelines/jb/artifacts/qsg/spec_review.md`와 쪽 이미지를 보고 분기·모델 조건을 확정합니다.
2. WP4 뒤: `qsg_eval.jsonl`의 질문과 정답 쪽을 확정합니다.
3. WP6 뒤: Q8 반영 여부를 정합니다.

## 모든 작업에 공통으로 붙는 주의

각 프롬프트 안에도 들어 있습니다.

- 공식 색인(`data/.indexes/jb/chunk_index.npz`·`chunk_index.json`), 매뉴얼 청크(`chunks.jsonl`·`chunks_B.jsonl`·`blocks*.jsonl`), `pipelines/jb/__init__.py`의 `DEFAULTS`는 바꾸지 않습니다. `main.py --build`도 실행하지 않습니다.
- 이 저장소 사본이 공식 제출 서버를 돌리는 사본이고 제출 결과가 아직 FINALIZED되지 않았다면, 코드를 고치지 말고 멈춘 뒤 보고합니다.
- 실험 산출물은 `pipelines/jb/artifacts/qsg/`에 둡니다.
- API 키 값은 출력하거나 파일에 쓰지 않습니다.

---

## WP1

**제목**

```text
QSG Q1·Q2: 모델 카탈로그·models.py 도입과 질문 모델 해석 수정
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md를 먼저 읽고, 10절의 Step Q1과 Q2를 수행하세요. 설계는 7.1절(카탈로그와 models.py 함수)과 7.3절(질문 쪽 모델 해석)을 따릅니다. 참고: pipelines/jb/README.md, pipelines/jb/parse.py의 DOCUMENTS, pipelines/jb/retrieve.py의 question_models·model_mask, pipelines/jb/__init__.py의 abstain_reason.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. 파이프·리다이렉트·export는 쓰지 않습니다.

금지: 공식 색인(data/.indexes/jb/chunk_index.*), chunks.jsonl·chunks_B.jsonl·blocks*.jsonl, __init__.py의 DEFAULTS는 바꾸지 않습니다. main.py --build는 실행하지 않습니다. 이 사본이 공식 제출 서버를 돌리는 사본이고 제출 결과가 아직 FINALIZED되지 않았다면, 아무것도 고치지 말고 멈춘 뒤 보고합니다.

0. 기준선(코드를 고치기 전에 실행)
   .venv/Scripts/python.exe pipelines/jb/artifacts/compare_retrieval.py --chunks pipelines/jb/artifacts/chunks_Dp.jsonl --retriever hybrid --embedder openai --weights 1:1 --multi-model union --model-filter on --out pipelines/jb/artifacts/qsg/compare_q2_before.md --log pipelines/jb/artifacts/qsg/compare_q2_before.jsonl --quiet
   - --out을 빼면 compare_retrieval.md를 덮어쓰므로 절대 빼지 않습니다.
   - 실행 전에 이 스크립트가 임베딩 캐시를 어디에 쓰는지 확인합니다. data/.indexes/jb/chunk_index.*를 건드리면 멈추고 보고합니다.
   - 기존 테스트도 한 번 실행해 둡니다: .venv/Scripts/python.exe -m unittest tests.test_jb

1. Q1: 카탈로그
   - pipelines/jb/models.json을 만듭니다. 범위 안 10개 모델과 범위 밖 11개 모델에 family, in_scope, manual, fax를 넣습니다. 값은 지금 parse.DOCUMENTS와 같아야 합니다.
   - display, wired_lan, wireless는 이 작업에서 null로 둡니다(WP2에서 채움).
   - 레이저 QSG에만 있는 5개 모델(DCP-L2600D, DCP-L2625DW, MFC-L2806DW, MFC-L2861DW, MFC-L2886DW)은 in_scope false, manual null로 넣고 note에 "QSG에만 표기"라고 적습니다.

2. Q1: pipelines/jb/models.py
   - 7.1절 표의 load_catalog, targets, out_of_scope, resolve_codes를 구현합니다.
   - hint_signals와 models_for_condition은 이름과 docstring만 두고 NotImplementedError를 냅니다(WP2·WP6에서 구현).
   - parse.DOCUMENTS의 targets·out_of_scope는 models.targets()·out_of_scope()에서 읽도록 바꿉니다. page_offset·reference는 parse.py에 그대로 둡니다.
   - retrieve.TARGET_MODELS도 models 모듈에서 읽습니다.
   - targets()·out_of_scope()가 이전 DOCUMENTS 값과 순서까지 같은지 테스트로 고정합니다.
   - parse.py를 다시 실행해 blocks.jsonl의 SHA-256이 같은지 확인할 수 있으면 확인합니다. 단, 결과는 --out으로 pipelines/jb/artifacts/qsg/ 아래에 씁니다. 먼저 --help와 코드를 읽고, blocks_stage1.jsonl·blocks_excluded.jsonl 같은 부산물이 고정 경로의 기존 파일을 덮어쓰는지 확인합니다. 덮어쓴다면 이 확인은 건너뛰고 그 사실을 보고합니다.

3. Q2: 질문 모델 해석
   - resolve_codes는 정확한 코드에 더해 다음 변형 표기를 정식 코드로 풉니다: 하이픈·공백 없음(DCPT830DW, DCP T830DW), 소문자, 접두어 생략(T830DW, L2885DW), 접미어 DW 생략(MFC-L2885, T830).
   - 변형 표기는 카탈로그에서 후보가 정확히 하나일 때만 인정합니다. 둘 이상이면 모르는 코드로 둡니다.
   - retrieve.question_models는 (범위 안, 범위 밖)을 돌려주는 지금 형식을 유지합니다. 모르는 코드는 둘 중 어디에도 넣지 않고, 필터와 거절에 쓰지 않습니다.
   - __init__.abstain_reason의 out_of_scope 판정은 카탈로그에서 범위 밖으로 확정된 모델만 있을 때만 일어나야 합니다. 현재 동작을 읽고 필요하면 고칩니다.
   - 단위 테스트를 tests/test_jb.py에 추가합니다. 최소한 다음 질문이 들어가야 합니다:
     · "DCP-T830DW 잉크 채우기" → 범위 안 {DCP-T830DW}
     · "DCP T830DW 잉크", "T830DW 잉크" → 범위 안 {DCP-T830DW}
     · "MFC-L2885 무선 설정" → 범위 안 {MFC-L2885DW}, 거절 아님
     · "HL-L2480DW 토너 설치" → 범위 밖 {HL-L2480DW}, 거절
     · "DCP-L2600D 토너" → 범위 밖
     · 모르는 코드(예: "MFC-J1010DW") → 필터 없음, 거절 아님
   - 7.3절의 약한 신호(가중치)는 이 작업에서 구현하지 않습니다.

4. 검증
   - 테스트를 실행합니다: .venv/Scripts/python.exe -m unittest tests.test_jb
   - 0번과 같은 명령으로 --out pipelines/jb/artifacts/qsg/compare_q2_after.md --log pipelines/jb/artifacts/qsg/compare_q2_after.jsonl을 실행합니다.
   - 질문셋(DEV, 공통, 확장)마다 필터 on Hit@1/Hit@5/MRR을 전후로 비교합니다.
   - 필터가 바뀐 질문을 모두 나열합니다(전후 models 값이 다른 질문).
   - 완료 기준: 어느 질문셋에서도 MRR이 0.02 넘게 떨어지지 않음, 부당 거절 증가 0.

5. pipelines/jb/artifacts/qsg/q1_q2_summary.md에 결과를 씁니다.
   - 바뀐 파일
   - 전후 지표 표
   - 필터가 바뀐 질문 목록
   - 변형 표기 규칙
   - 남은 문제

마지막 보고: 바뀐 파일, 테스트 결과, 질문셋별 MRR 전후, 완료 기준 충족 여부를 적습니다.
```

---

## WP2

**제목**

```text
QSG Q3: 모델 카탈로그 속성(display·wired_lan·wireless) 채우기
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md 7.1·7.2절과 10절 Step Q3을 읽고, pipelines/jb/models.json의 display, wired_lan, wireless 값을 매뉴얼 근거로 채우세요. WP1(models.py 도입)이 끝나 있어야 합니다. pipelines/jb/models.py가 없으면 멈추고 보고합니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다.

금지: 공식 색인, 매뉴얼 청크·블록 파일, DEFAULTS는 바꾸지 않습니다. main.py --build는 실행하지 않습니다.

1. 근거 찾기
   - pipelines/jb/artifacts/blocks.jsonl(또는 blocks_e2.jsonl)에서 제품 개요, 제어판 개요, 사양(일반·네트워크·인터페이스) 절을 찾습니다. 대상은 MAN-INKJET-CVT830와 MAN-LASER-CVL2508입니다.
   - 범위 안 10개 모델마다 다음을 정합니다:
     · display: "touch"(터치스크린) / "lcd"(버튼식 LCD) / "none"
     · wired_lan: 유선 LAN 지원 여부
     · wireless: 무선 LAN 지원 여부
   - 매뉴얼에 있는 범위 밖 모델도 같은 방식으로 채웁니다. QSG에만 있는 5개 모델은 null로 둡니다.
   - 각 값의 출처를 models.json의 "source" 항목에 {document_id, pdf_page}로 남깁니다.
   - 근거를 찾지 못한 값은 추정하지 말고 null로 두고, note에 사유를 적습니다.

2. models.py
   - load_catalog의 검증에 속성 값 범위 검사를 추가합니다.
   - models_for_condition(condition_text, doc_models)을 구현합니다. 전략 문서 7.2절의 매핑을 쓰며, 결과에서 범위 밖 모델은 빼지 않습니다(빼는 일은 qsg.py가 합니다).
   - 매핑 대상 표기: "MFC 모델", "터치스크린 모델", "LCD 모델", "LCD DCP 모델", "무선 모델", "유선 네트워크 모델".
   - 모르는 표기, 또는 속성이 null인 모델 때문에 판정할 수 없는 경우에는 예외를 냅니다.
   - 단위 테스트를 tests/test_jb.py에 추가합니다.

3. pipelines/jb/artifacts/qsg/models_attr_check.md를 씁니다.
   - 모델 × 속성 표: 값과 출처 쪽
   - null로 남은 값과 사유
   - 레이저 QSG의 각 분류 표기("터치스크린 모델의 경우" 등)를 models_for_condition으로 풀었을 때 나오는 범위 안 모델 목록

4. 테스트를 실행합니다: .venv/Scripts/python.exe -m unittest tests.test_jb

마지막 보고: 채운 값의 수, null로 남은 값과 사유, 분류 표기별 범위 안 모델 목록을 적습니다.
```

---

## WP3

**제목**

```text
QSG Q4: 쪽 이미지 렌더링과 단계별 영역 명세(qsg_spec.json) 작성
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md 2·4·5절과 10절 Step Q4를 읽고, 빠른 설정 가이드 두 개의 단계별 영역 명세 pipelines/jb/qsg_spec.json을 작성하세요. 대상 파일은 data/cv_dcpt830dw_kor_qsg_a.pdf(7쪽)와 data/cv_hll2480dw_kor_qsg.pdf(2쪽)입니다. 이 작업은 명세와 검토 자료만 만들고, 청크는 만들지 않습니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. pymupdf는 import pymupdf로 씁니다(import fitz 금지). 한글 출력은 sys.stdout.reconfigure(encoding="utf-8")를 쓰거나 파일로 씁니다.

금지: 공식 색인, 매뉴얼 청크·블록 파일, DEFAULTS, retrieve.py·models.py는 바꾸지 않습니다.

1. 검토 자료 만들기 (스크립트: pipelines/jb/artifacts/qsg_render.py)
   - 각 쪽을 110dpi PNG로 pipelines/jb/artifacts/qsg/pages/{document_id}_p{쪽}.png에 씁니다.
   - get_text("blocks") 결과를 쪽별로 좌표(x0 y0 x1 y1)와 텍스트 앞 80자로 pipelines/jb/artifacts/qsg/blocks_bbox.txt에 씁니다.

2. 명세 작성
   - 전략 문서 5.1절 형식으로 pipelines/jb/qsg_spec.json을 씁니다.
   - 문서마다 다음을 넣습니다:
     · steps(단계 번호, 제목, regions, branches)
     · ignore(쪽 번호, "다음 열에서 계속", 문서 코드, 그림 번호·그림 속 글자 블록의 좌표 또는 텍스트 패턴)
     · step_letter_map(잉크젯 a~m → 1~13)
     · supplements(5.3절 보충 후보: 대상 문장, 보충 문구, 근거 이미지)
   - 단계 목록은 전략 문서 4.1·4.2절 표를 따릅니다. 표와 다르게 판단되면 명세를 이미지 근거대로 쓰고, 차이를 검토 문서에 적습니다.
   - 쪽 이미지를 직접 열어(Read 도구) 확인한 뒤 다음 "확인 필요" 항목을 정합니다:
     · 잉크젯 ② 2-A/2-B가 각각 어느 모델의 절차인지
     · ⑧ 날짜·시간 설정의 DCP/MFC 분기 위치(4쪽 하단~5쪽 상단)
     · ⑫를 포트 위치 기준으로 두 분기로 나눌지
     · 레이저 5·8단계의 터치스크린/LCD 분기 영역
     · 레이저 7단계의 유선·USB·무선 문제 해결 경로를 한 청크에 둘지
   - 이미지로도 정할 수 없으면 명세에 "unresolved": true와 사유를 남깁니다.
   - branches의 models에는 PDF에 적힌 모델명을 그대로 씁니다(범위 밖 모델 포함). 분류 표기만 있는 분기는 models 대신 condition_text만 씁니다.

3. 적용 범위 점검 (스크립트: pipelines/jb/artifacts/qsg_spec_check.py)
   - 명세를 읽어 모든 텍스트 블록이 정확히 영역 하나 또는 ignore 하나에 속하는지 확인합니다.
   - 어디에도 속하지 않은 블록, 두 영역에 걸친 블록을 출력합니다. 0건이 되도록 명세를 고칩니다.
   - 단계·분기마다 영역에서 읽은 텍스트(y, x 순)를 pipelines/jb/artifacts/qsg/spec_preview.md에 씁니다.

4. pipelines/jb/artifacts/qsg/spec_review.md를 씁니다. 사람이 검토할 문서입니다.
   - 단계·분기별 표: 단계, 쪽, 조건, 모델, 근거 이미지 경로
   - 확인 필요 항목의 결론과 근거
   - 전략 문서 4절 표와 달라진 점
   - 보충 후보 목록
   - unresolved 목록

마지막 보고: 단계·분기 수, 점검 결과(미소속·중복 0 여부), unresolved 항목, 전략 문서와 달라진 점을 적습니다. 사람 검토 전이므로 이 결과로 청크를 만들지 않습니다.
```

---

## WP4

**제목**

```text
QSG Q6: 빠른 설정 가이드 질문셋 초안(qsg_eval.jsonl)
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md 8절 1번과 10절 Step Q6을 읽고, 빠른 설정 가이드 두 개를 겨냥한 질문셋 초안 pipelines/jb/artifacts/qsg/qsg_eval.jsonl을 15문항 안팎으로 만드세요. 대상 파일은 data/cv_dcpt830dw_kor_qsg_a.pdf와 data/cv_hll2480dw_kor_qsg.pdf입니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. pymupdf는 import pymupdf로 씁니다.

금지: 코드, 색인, 기존 질문셋 파일(eval/*, pipelines/jb/artifacts/jb_eval.jsonl·jb_questions.jsonl)은 바꾸지 않습니다.

1. 형식 맞추기
   - pipelines/jb/artifacts/jb_eval.jsonl과 eval/dev-questions.jsonl의 키와 형식을 읽고, compare_retrieval.py가 --questions로 그대로 읽을 수 있는 형식으로 씁니다.
   - 정답 문서는 파일 이름 줄기(cv_dcpt830dw_kor_qsg_a, cv_hll2480dw_kor_qsg)를 document_id로 씁니다.
   - 정답 쪽은 PDF 쪽(1부터)입니다.
   - 문항 id는 Q-QSG-01부터 붙입니다.

2. 문항 구성(전략 문서 8절 1번의 네 유형을 모두 포함)
   - 순서형 4문항 이상. 예: "DCP-T830DW 처음 설치할 때 잉크 채우기 전에 무엇을 해야 하나요?"
   - 모델 분기형 4문항 이상. 잉크젯 DCP/MFC 분기와 레이저 터치스크린/LCD 분기를 각각 포함합니다.
   - 범위 밖 모델 2문항 이상. HL-L2480DW와 QSG에만 있는 모델(예: DCP-L2600D)로, 정답은 거절입니다.
   - 매뉴얼과 겹치는 3문항 이상. 잉크 탱크 채우기, 수동 무선 설정 등입니다. 매뉴얼의 정답 쪽도 함께 적어 둡니다(blocks.jsonl에서 찾음). QSG와 매뉴얼 중 어느 쪽이 맞아도 정답으로 인정할지 문항마다 표시합니다.
   - 질문의 모델 표기는 일부러 섞습니다: 정확한 코드, 하이픈 없음, 접미어 생략.

3. 근거 확인
   - 각 문항의 정답 쪽 텍스트를 PDF에서 다시 읽어 답이 실제로 그 쪽에 있는지 확인합니다.
   - pipelines/jb/artifacts/qsg/pages/*.png가 있으면 그림도 확인합니다.
   - 그림에만 있는 정보(예: 2-A/2-B 절차)를 묻는 문항은 만들지 않습니다.

4. pipelines/jb/artifacts/qsg/qsg_eval_review.md를 씁니다. 사람이 검토할 문서입니다.
   - 문항, 유형, 정답 문서·쪽, 근거 문장(30자 이내 발췌)
   - 매뉴얼 정답 인정 여부

마지막 보고: 유형별 문항 수와 검토가 필요한 문항을 적습니다.
```

---

## WP5

**제목**

```text
QSG Q5: 명세 기반 QSG 어댑터(qsg.py)와 청크 생성
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md 3~7절과 10절 Step Q5를 읽고, pipelines/jb/qsg.py를 구현해 빠른 설정 가이드 청크를 만드세요. 입력은 사람 검토를 마친 pipelines/jb/qsg_spec.json과 pipelines/jb/models.json입니다.

시작 조건:
- pipelines/jb/artifacts/qsg/spec_review.md에 검토 완료 표시가 없으면 멈추고 보고합니다.
- qsg_spec.json에 "unresolved": true 항목이 남아 있으면 멈추고 보고합니다.
- models.py의 models_for_condition이 구현되어 있지 않으면 멈추고 보고합니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다. pymupdf는 import pymupdf로 씁니다.

금지: 공식 색인, chunks.jsonl·chunks_B.jsonl·blocks*.jsonl, DEFAULTS, parse.py·chunk.py의 매뉴얼 경로 동작은 바꾸지 않습니다. main.py --build는 실행하지 않습니다.

1. 구현(pipelines/jb/qsg.py, 실행: python -m pipelines.jb.qsg)
   - 명세의 영역 안 블록을 y, x 순서로 읽고 5.2절 정리 규칙을 적용합니다.
   - 블록이 두 영역에 걸치거나 어디에도 속하지 않으면(ignore 제외) 예외로 멈춥니다.
   - 단계마다 부모 하나, 분기마다 자식 하나를 만듭니다. 분기가 없으면 자식 하나가 부모와 같은 텍스트입니다.
   - 스키마는 6절을 따릅니다: chunk_id, section_path, printed_page_start, doc_type, step, condition_text, supplemented.
   - 머리말 형식도 6절 예시를 따릅니다.
   - applicable_models: 명세의 models 또는 models_for_condition 결과에서 범위 밖 모델을 뺍니다. 범위 안 모델이 없는 청크는 qsg_excluded.jsonl로 보냅니다.
   - 토큰은 chunk.py와 같은 함수로 셉니다. 400토큰을 넘는 청크가 있으면 예외로 멈춥니다.
   - 옵션:
     · --supplement on|off (5.3절 보충, 기본 off)
     · --out-dir (기본 pipelines/jb/artifacts/qsg/)
     · --merge: 매뉴얼 청크 뒤에 QSG 청크를 이어 붙여 chunks_Dp_qsg.jsonl·chunks_B_qsg.jsonl을 씀. 매뉴얼 부분은 바이트 단위로 그대로 둡니다.
   - 출력:
     · chunks_qsg.jsonl, chunks_qsg_B.jsonl, qsg_excluded.jsonl
     · --merge일 때 chunks_Dp_qsg.jsonl, chunks_B_qsg.jsonl
     · 보충 on이면 파일 이름에 _sup을 붙입니다.

2. 테스트(tests/test_jb.py에 추가)
   - 영역 충돌 시 예외
   - 잉크젯 a~m → ①~⑬ 변환과 본문 참조("f 단계로" → "⑥단계로")
   - 범위 밖 모델 태그 0
   - 결정성(두 번 실행한 출력이 같음)
   - --merge 시 매뉴얼 부분 SHA-256 불변

3. 실행과 점검
   - 보충 off와 on을 각각 --merge로 실행합니다.
   - pipelines/jb/artifacts/check_chunks.py로 스키마와 부모 일치를 점검합니다. --determinism을 지원하면 함께 씁니다. 출력은 pipelines/jb/artifacts/qsg/check_chunks_qsg.txt입니다.
   - 테스트를 실행합니다: .venv/Scripts/python.exe -m unittest tests.test_jb

4. pipelines/jb/artifacts/qsg/qsg_chunks_summary.md를 씁니다.
   - 문서별 부모·자식 수, 토큰 분포(최소·중앙·최대)
   - 제외된 청크와 사유
   - 청크 3개 예시(분기 없는 단계, 잉크젯 분기, 레이저 분류 분기)
   - 보충 on/off 차이 예시
   - 매뉴얼 부분 SHA-256 확인 결과

마지막 보고: 청크 수, 점검·테스트 결과, 제외 청크, 전략 문서와 달라진 점을 적습니다.
```

---

## WP6

**제목**

```text
QSG Q7: 실험 비교(넣기 전후·밀어내기·보충·약한 신호)와 반영 권고
```

**프롬프트**

```text
docs/jb-qsg-chunking-strategy.md 7.3절, 8절, 10절 Step Q7을 읽고, QSG 청크를 넣기 전과 후의 검색 결과를 비교한 뒤 반영 여부를 권고하세요. 입력은 다음과 같습니다:
- pipelines/jb/artifacts/qsg/의 chunks_Dp_qsg.jsonl·chunks_B_qsg.jsonl과 _sup 변형
- qsg_eval.jsonl(사람 검토 완료본)
- 기존 질문셋 3개(DEV, 공통, 확장)

입력 파일이 없거나 qsg_eval_review.md에 검토 완료 표시가 없으면 멈추고 보고합니다.

실행 방법: 프로젝트 루트에서 Bash 도구로 한 번에 한 명령씩 실행합니다. 인터프리터는 .venv/Scripts/python.exe입니다.

금지: 공식 색인 data/.indexes/jb/chunk_index.*, 매뉴얼 청크, DEFAULTS는 바꾸지 않습니다. main.py --build는 실행하지 않습니다. compare_retrieval.py는 반드시 --out과 --log를 pipelines/jb/artifacts/qsg/ 아래로 지정합니다. 이 스크립트가 쓰는 임베딩 캐시는 새 파일 추가만 허용합니다. 기존 색인 파일을 고치면 멈춥니다.

1. 비교 실행(구성은 공식과 같음: hybrid 1:1, union, 필터 on, openai)
   - 질문셋: 기존 기본 질문셋 3개 + pipelines/jb/artifacts/qsg/qsg_eval.jsonl. --questions를 지정하면 기본 질문셋이 빠지는지 확인하고, 빠지면 네 개를 모두 지정합니다.
   - 실행할 세 변형:
     · 기준: --chunks pipelines/jb/artifacts/chunks_Dp.jsonl --parents pipelines/jb/artifacts/chunks_B.jsonl
     · QSG(보충 off): --chunks pipelines/jb/artifacts/qsg/chunks_Dp_qsg.jsonl --parents pipelines/jb/artifacts/qsg/chunks_B_qsg.jsonl
     · QSG(보충 on): _sup 파일
   - 출력: compare_qsg_base / compare_qsg_off / compare_qsg_sup (.md, .jsonl)

2. 밀어내기 집계(스크립트: pipelines/jb/artifacts/check_qsg_pushout.py)
   - 1번의 --log 파일을 읽어, 매뉴얼이 정답인 문항에서 상위 5개 근거 안에 든 QSG 청크 수와 그 때문에 정답이 5위 밖으로 밀린 문항을 셉니다.
   - 결과는 pipelines/jb/artifacts/qsg/pushout.md에 씁니다.

3. 약한 신호 가중치(선택 실험)
   - 2번에서 계열이 다른 근거(잉크젯 질문에 레이저 QSG 등)가 상위 5개에 섞이는 문항이 3건 이상일 때만 진행합니다.
   - models.hint_signals를 구현하고, retrieve.py에 기본 꺼짐 옵션으로 가중치를 넣습니다. 예: 신호와 맞지 않는 계열의 RRF 점수에 0.5를 곱합니다.
   - compare_retrieval.py에 --hint-boost 플래그를 추가해 꺼짐과 켜짐을 비교합니다.
   - 기본값은 꺼짐으로 두고, 공식 경로(answer)의 동작은 바꾸지 않습니다. 테스트를 추가합니다.

4. 판정(전략 문서 8절)
   - 기존 세 질문셋의 필터 on MRR이 기준보다 0.02 넘게 떨어지면 반영 불가입니다.
   - QSG 질문셋에서 Hit@5·MRR과 범위 밖 거절 정확도를 봅니다.
   - 보충 on/off 중 0.02 규칙으로 더 단순한 쪽(off)을 우선합니다.
   - 밀어내기가 있으면 전략 문서 8절 3번 (a)(b)를 시도하고, 그 결과를 함께 적습니다.

5. pipelines/jb/artifacts/qsg/qsg_summary.md를 씁니다.
   - 질문셋 × 변형 지표 표: Hit@1/Hit@5/MRR/Evidence@5, 거절 수
   - 밀어내기 결과
   - 보충 효과
   - 약한 신호 결과(했다면)
   - 놓친 QSG 문항 분석
   - 재현 정보: 명령, 시각, 청크 SHA-256, 캐시 생성/재사용
   - 마지막 절 "반영 권고": 반영 여부, 선택한 변형, Q8에서 할 일(build_index 연결, check_pdfs 대상 추가, 새 index_run_id, Preflight)

마지막 보고: 반영 권고와 근거 수치, 기존 질문셋 회귀 여부를 적습니다.
```
