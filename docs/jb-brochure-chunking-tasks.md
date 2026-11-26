# jb 브로셔 PDF 추가: 청킹·색인 (WorkPlace 작업, 간소화판)

2026-11-26 · 브랜치 `jb/pipeline-dev` · 대상: `data/BRO-LASER-L2805.pdf`(6쪽), `data/BRO-INKJET-T830.pdf`(8쪽)

두 파일은 설명서가 아니라 제품 브로셔입니다. 구성은 홍보 쪽(기능 소개 문단, 이미지)과 모델 비교 사양표입니다. 사양표에는 다음 특징이 있어 기존 설명서 청킹(`parse.py` → `chunk.py`)으로는 표의 뜻이 사라집니다.
- 열 사이 가운데에 있는 값은 모든 모델의 공통 값입니다.
- "―", "-"는 그 모델에 해당 기능이 없다는 뜻입니다.
- 한 칸이 여러 줄로 나뉩니다.
- (i), #, ^, * 같은 각주 표시가 붙습니다.

그래서 빠른 설정 가이드(`qsg.py`)처럼 브로셔 전용 변환기 `pipelines/jb/brochure.py`를 만들고, 기존 청크에 합칩니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 공통 조건

- 코드 수정은 `pipelines/jb/`와 `tests/test_jb.py`, 질문셋은 `eval/expected/` 안에서만 합니다. `main.py`와 다른 파이프라인은 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`. 커밋·push는 사람이 합니다.
- 기존 설명서·QSG 청크 파일(`chunks.jsonl`, `chunks_B.jsonl`, `qsg/chunks_*_qsg.jsonl`)은 바꾸지 않습니다. 브로셔 청크는 새 파일로 만들고, 합본도 새 이름으로 만듭니다.
- 색인을 다시 만드는 것은 Step 4에서만 합니다. 다시 만들기 전에 `data/.indexes/jb/`를 날짜 붙은 폴더로 복사해 둡니다. 공식 평가가 진행 중일 때는 다시 만들지 않습니다.
- 새 동작은 옵션으로 넣고 기본값은 바꾸지 않습니다(Step 6에서 결정).
- 결과 요약은 짧게: 개수 표와 문제 목록만 씁니다.

## Step 목록

| Step | 제목 | 선행 | API 사용 |
| --- | --- | --- | --- |
| 0 | 범위 결정 (사람) | 없음 | 없음 |
| 1 | 사양표 복원과 검토표 | 없음 | 없음 |
| 2 | 홍보·기타 쪽 청크 | 1 | 없음 |
| 3 | 모델 목록과 문서 등록 | 0 | 없음 |
| 4 | 합본 청크와 색인 | 1, 2, 3 | 있음 (새 청크 임베딩만) |
| 5 | 브로셔 질문셋 | 0 | 없음 |
| 6 | 측정과 기본값 결정 | 4, 5 | 있음 |

Step 1·2는 같은 파일(`brochure.py`)을 고치므로 차례로 합니다. Step 3과 Step 5는 Step 1·2와 동시에 할 수 있습니다.

### Step 0. 범위 결정 (사람)

- [ ] 브로셔가 다음 평가 범위에 들어가는지 확인
- [ ] 브로셔에만 있는 모델(HL-L2400D, DCP-T236, DCP-T436W)을 답할 대상으로 둘지 결정
  - 대상으로 두면 Step 3에서 모델 목록에 추가합니다.
  - 아니면 해당 열은 범위 밖 모델로 태그하고, 지금처럼 거절하게 둡니다.
- [ ] 문서 ID를 파일 이름 그대로 `BRO-LASER-L2805`, `BRO-INKJET-T830`으로 쓸지 확인 (공식 문서 ID가 따로 있으면 그 값을 씀)

### Step 1. 사양표 복원과 검토표

```text
브로셔 PDF의 사양표를 좌표로 복원하는 변환기를 만들어 주세요. 새 파일 pipelines/jb/brochure.py와 tests/test_jb.py만 고칩니다.

대상 쪽: BRO-LASER-L2805 p.5 (MFC-L2805DW | HL-L2400D), BRO-INKJET-T830 p.6 (DCP-T236 | DCP-T436W | DCP-T536DW | DCP-T730DW), p.7 (DCP-T830DW | MFC-T930DW/MFC-T935DW).

1. pymupdf의 줄 좌표(get_text("dict"))로 표를 복원합니다.
   - 열 머리: 모델명 줄의 x 중심으로 열을 정합니다. "MFC-T930DW/MFC-T935DW"처럼 한 열에 여러 모델이 있으면 그 모델들 모두에게 같은 값을 줍니다.
   - 행 이름: 왼쪽 열(x가 첫 모델 열보다 충분히 왼쪽)의 줄. 값 칸은 x 중심이 가장 가까운 열에 배정합니다.
   - 두 열 사이 가운데(양쪽 열 중심에서 비슷하게 떨어진 위치)에 있는 값은 공통 값으로 보고 모든 열에 복사합니다. 판정 기준과 경계 사례를 검토표에 남깁니다.
   - y가 가까운 줄(행 이름과 값이 2~3줄로 나뉜 경우)은 한 행으로 합칩니다. 예: "메모리 전송/" + "용지 부족 수신", "약 2.5 초" + "(ITU-T 테스트 차트 …)".
   - 값 없이 행 이름만 있는 행("복사 기능", "팩스 기능", "일반", "컬러 인쇄 기능" 등)은 분류 제목으로 씁니다.
   - "―", "-" 칸은 "미지원"으로 바꿔 씁니다(원래 기호는 raw 필드에 보존).
   - 각주 표시((i), (ii), (iv)~(vii), #, ^, *)는 같은 쪽이나 문서 안의 각주 설명을 찾아 값 뒤에 "(i: ISO/IEC 19752 기준)"처럼 붙입니다. 못 찾으면 표시만 남기고 검토표에 적습니다.
2. 결과를 pipelines/jb/artifacts/brochure/spec_rows.jsonl에 행 단위로 씁니다: document_id, pdf_page, section(분류), label(행 이름), model, value, raw, shared(bool), footnotes.
3. pipelines/jb/artifacts/brochure/spec_review.md: 쪽마다 복원한 표(Markdown, 열 = 모델)와 공통 값으로 판정한 칸, 각주를 못 찾은 칸, 합친 줄 목록. 사람이 PDF와 대조해 확인할 표입니다.
4. 테스트: 작은 가짜 줄 목록으로 열 배정, 공통 값 판정, 미지원 변환, 여러 줄 합치기, 각주 붙이기를 확인합니다(PDF 없이).

결과 요약: 쪽별 행 수, 모델별 값 수, 공통 값 칸 수, 검토가 필요한 칸 목록.
```

### Step 2. 홍보·기타 쪽 청크

```text
pipelines/jb/brochure.py에 홍보 쪽 청크와 청크 파일 출력을 추가해 주세요. brochure.py와 tests/test_jb.py만 고칩니다.

1. 사양표 청크(Step 1의 spec_rows.jsonl 사용):
   - 작은 청크(검색 대상) = 모델 1개 × 분류 1개. text 예: "[레이저 브로셔 사양 · MFC-L2805DW] 팩스 기능 — 모뎀 속도: 33,600 bps / 스피드 다이얼: 200 개 / 그룹 다이얼: 20 개 그룹 / 브로드캐스팅: 260 개 …". applicable_models = 그 모델.
   - 부모 청크(LLM 전달) = 같은 쪽·같은 분류의 모든 열을 담은 Markdown 비교 표. applicable_models = 표의 모든 모델.
2. 홍보 쪽(L2805 p.1~4, T830 p.1~5):
   - 제목 + 문단 블록 하나 = 작은 청크 하나. 같은 쪽 전체 = 부모.
   - *, **, #, ^, + 같은 표시는 같은 쪽(또는 문서) 아래 설명을 찾아 붙입니다.
   - 모델별 특징 목록(T830 p.2, p.4)은 모델마다 청크 하나, 그 모델로 태그합니다.
   - 모델명이 없는 블록은 문서의 대표 모델로 태그합니다(L2805: MFC-L2805DW, T830: 그 쪽에 나오는 모델들). 판단이 어려운 블록은 검토표에 적습니다.
3. 기타 쪽: 연락처(회사·고객센터 전화, 웹 주소)는 청크 하나로 남기고, 상표·면책·템플릿 안내 문구는 brochure_excluded.jsonl로 뺍니다.
4. 청크 필드는 기존 QSG 청크와 같게 합니다(chunk_id, document_id, parent_chunk_id, title, pdf_page_start/end, applicable_models, text, split_method). chunk_id 예: "BRO-LASER-L2805#p5#fax#MFC-L2805DW". 출력: artifacts/brochure/chunks_bro.jsonl(작은 청크), chunks_bro_B.jsonl(부모).
5. 실행 명령: python -m pipelines.jb.brochure (출력 경로 옵션 --out-dir). 청크가 400토큰을 넘으면 경고만 냅니다.
6. 테스트: 사양표 작은 청크/부모 구성, 각주 붙이기, 제외 문구, chunk_id 중복 없음.

결과 요약: 문서별 작은 청크·부모 수, 토큰 분포(최대·평균), 제외 수, 검토가 필요한 블록.
```

### Step 3. 모델 목록과 문서 등록

```text
Step 0 결정에 따라 jb의 모델 목록과 문서 등록을 고쳐 주세요. pipelines/jb/ 안과 tests/test_jb.py만 고칩니다.

1. MANUAL_LABELS(pipelines/jb/__init__.py)에 "BRO-LASER-L2805": "레이저 브로셔", "BRO-INKJET-T830": "잉크젯 브로셔"를 추가합니다.
2. 브로셔 PDF 두 개의 SHA-256을 QSG처럼 고정하고, 빌드 때 확인합니다(다르면 멈춤).
3. models.json:
   - 브로셔에만 있는 모델을 답할 대상으로 두기로 했다면 HL-L2400D, DCP-T236, DCP-T436W를 추가합니다. family, in_scope, manual: null, brochure: 문서 ID, 속성(fax, display, wired_lan, wireless)은 브로셔 사양표 값으로 채우고 source에 {document_id, pdf_page}를 적습니다.
   - 아니라면 out_of_scope로 추가해 질문 시 지금처럼 거절되게 합니다.
   - 기존 모델 항목에 브로셔 출처를 추가로 적지는 않습니다(설명서 값 우선).
4. 모델 필터·범위 판정(retrieve.question_models 등)이 새 모델로 기대대로 동작하는지 테스트합니다.

결과 요약: 추가한 모델과 속성, 바뀐 판정(예: HL-L2400D 질문이 unknown_model → 답함 / out_of_scope).
```

### Step 4. 합본 청크와 색인

```text
브로셔 청크를 기존 청크에 합친 새 청킹을 만들고 색인을 다시 만들어 주세요. pipelines/jb/ 안과 tests/test_jb.py만 고칩니다.

1. 합본: artifacts/brochure/chunks_Dp_qsg_bro.jsonl = qsg/chunks_Dp_qsg.jsonl + chunks_bro.jsonl, chunks_B_qsg_bro.jsonl = qsg/chunks_B_qsg.jsonl + chunks_bro_B.jsonl. 기존 파일의 바이트는 그대로 복사합니다(QSG --merge와 같은 방식).
2. DEFAULTS["chunking"]에 "Dp_qsg_bro" 값을 허용하고, 이 값이면 위 합본 파일을 CHUNKS_FILE/PARENTS_FILE로 씁니다. check_defaults()도 맞춥니다. 기본값은 아직 "Dp_qsg"입니다.
3. 빌드 전에 data/.indexes/jb/를 data/.indexes/jb_backup_YYYYMMDD/로 복사합니다. 그다음 chunking을 "Dp_qsg_bro"로 지정해 색인을 만듭니다. 기존 임베딩 캐시를 재사용하고 새 청크만 임베딩되는지 로그로 확인합니다.
   (색인 경로가 하나뿐이면, 비교를 위해 Dp_qsg 색인과 Dp_qsg_bro 색인을 오갈 수 있는 방법을 함께 만듭니다. 예: 백업 폴더 복원 명령을 README에 적음.)
4. pipelines/jb/chunk_view.py로 브로셔 청크를 조회할 수 있는지 확인합니다(--find "브로드캐스팅" 등).
5. tests/ 전체 통과.

결과 요약: 합본 청크·부모 수, 새로 임베딩한 청크 수와 토큰, index_run_id(이전/새), 되돌리는 방법.
```

### Step 5. 브로셔 질문셋

```text
브로셔 질문셋을 만들어 주세요. eval/expected/ 안에서만 작업합니다.

1. eval/expected/brochure-20.jsonl: expected-100과 같은 형식(id, question, structure, models, answerable, gold, answer_hint, items)으로 20문항.
   - 사양 값 6 (예: MFC-L2805DW 브로드캐스팅 최대 수, DCP-T830DW 첫 장 인쇄 시간)
   - 모델 비교 4 (예: MFC-L2805DW와 HL-L2400D의 인쇄 속도 차이, DCP-T236과 DCP-T730DW의 메모리)
   - 공통 값 2, 미지원 기능 3 (예: HL-L2400D의 팩스 기능 — 표의 "―")
   - 홍보 수치 3 (예: 자동 양면 인쇄로 줄일 수 있는 용지 비율, 기본 잉크 세트 인쇄 매수)
   - 설명서와 브로셔가 함께 답이 되는 문항 2 (gold에 두 문서 모두)
   Step 0에서 브로셔 전용 모델을 범위 밖으로 정했다면, 그 모델 문항은 answerable=false로 바꿉니다.
2. 정답과 gold 쪽은 PDF 텍스트로 확인한 값만 씁니다. answer_hint에는 단위를 포함합니다.
3. check_expected.py로 형식을 검사합니다(필요하면 brochure 문서 ID를 허용 목록에 추가).

결과 요약: 구조별 문항 수, 모델별 문항 수, 확인하지 못한 값.
```

### Step 6. 측정과 기본값 결정

```text
브로셔 청크를 넣은 색인(Dp_qsg_bro)을 기존 색인(Dp_qsg)과 비교하고 기본값을 정해 주세요.

1. 측정(각 1회, stage4_eval.py, 현재 jb 기본값 그대로):
   - 브로셔 질문 기준선: --sets eval/expected/brochure-20.jsonl --config bro_old (Dp_qsg 색인, 백업 색인을 복원하거나 Step 4 빌드 전에 실행)
   - 브로셔 질문: --sets eval/expected/brochure-20.jsonl --config bro_new (Dp_qsg_bro 색인)
   - 회귀 확인: --sets eval/expected/round2-pre-20261125.jsonl --config r2_bro (Dp_qsg_bro 색인), 기존 r2_k3(또는 같은 기본값의 최근 기준선)과 --compare
   - (선택) expected-100 50문항으로 같은 비교
2. 채택 규칙: 브로셔 질문의 추정 점수가 확실히 오르고(브로셔 없이 측정한 bro_old 대비), round2 추정 점수가 1점 넘게 떨어지지 않으며, 답할 수 있는 문항의 거절이 늘지 않으면 DEFAULTS["chunking"]을 "Dp_qsg_bro"로 바꿉니다.
3. 브로셔와 설명서 값이 다른 문항(예: 스피드 다이얼 200 개 / 주소록 200 위치, MFC-T930DW 그룹 다이얼)을 목록으로 적고, 답이 어느 출처를 따랐는지 확인합니다. 문제가 있으면 답변 프롬프트 규칙 추가(출처가 다르면 출처를 밝힘)를 별도 옵션으로 제안만 합니다.
4. eval/expected/jb-brochure-compare.md에 짧게: 구성별 Answer·Evidence@5·추정 점수·P95·토큰 표, 바뀐 문항 id, 채택 여부.
```

## 사람이 할 일

- [ ] Step 0 결정
- [ ] Step 1 검토표(spec_review.md)를 PDF와 대조해 확인
- [ ] Step 4 뒤 색인 백업 위치 확인
- [ ] Step 6 결과 확인, 커밋·push
- [ ] jb로 제출한다면 main에 합치고 서버 재시작 후 Preflight
