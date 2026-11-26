# jb 브로슈어 PDF 추가: 청킹·색인 (WorkPlace 작업, 간소화판)

2026-11-26 · 브랜치 `jb/pipeline-dev` · 근거: 운영진 공지 BROTHER10-PUBLIC-v3 (공지 #730 재정리)

## 공지 요약

| 항목 | 내용 |
| --- | --- |
| 일정 | **Day-4(11/26, 오늘)는 기존 4종만** 씁니다. **Day-5(11/27)부터 브로슈어 2종을 포함할 예정**이며, 최종 범위는 Day-5 평가 안내 공지에서 확정됩니다. |
| 신규 문서 | `BRO-INKJET-T830`(8쪽, 대상 DCP-T730DW·DCP-T830DW·MFC-T930DW), `BRO-LASER-L2805`(6쪽, 대상 MFC-L2805DW) |
| SHA256 | INKJET `9e91abc9…f7adad`, LASER `74f6a2f8…988949`. 로컬 파일이 이 값과 같음을 확인함(11/26). |
| 근거 표기 | document_id = 파일명(`.pdf` 제외), pdf_page = PDF 실제 쪽(1부터). 바뀌지 않음. |
| 대상 모델 | 기존 10종 그대로. 브로슈어의 DCP-T236, DCP-T436W, DCP-T536DW, MFC-T935DW, HL-L2400D는 **대상이 아니며, 그 값을 답에 쓰면 안 됨**. |
| 출제 방식 | 측정 조건·각주(ESAT, 에코 모드, A4/Letter, ISO 기준)가 붙은 값이 많음. 설명서와 값이 다른 항목은 질문에 출처("브로슈어 사양표 기준")나 조건을 밝히거나 출제하지 않음. 설명서 + 브로슈어를 함께 쓰는 질문이 나올 수 있음. |
| 이용 조건 | 개인 학습·대회 용도로만 사용, 파일 재공개 금지(공개 저장소 업로드 포함). `data/`는 Git 제외 상태. |

두 파일은 홍보 쪽(기능 소개 문단, 이미지)과 모델 비교 사양표로 되어 있습니다. 사양표에는 다음 특징이 있어 기존 설명서 청킹(`parse.py` → `chunk.py`)으로는 행(항목)과 열(모델)의 관계가 사라집니다.
- 열 사이 가운데 값은 모든 모델의 공통 값입니다.
- "―", "-"는 미지원입니다.
- 한 칸이 여러 줄로 나뉩니다.
- (i), #, ^, * 각주가 붙습니다.

그래서 QSG(`qsg.py`)처럼 브로슈어 전용 변환기 `pipelines/jb/brochure.py`를 만들고, 기존 청크에 합칩니다. 각 Step의 `text` 블록을 그대로 WorkPlace 작업 프롬프트로 씁니다.

## 공통 조건

- **오늘(11/26) Day-4 평가가 끝나 FINALIZED될 때까지 제출 서버의 코드·`.env`·`data/.indexes/jb/`를 바꾸지 않습니다.** 작업은 코드와 새 파일까지만 하고, 색인 교체(Step 4의 빌드)는 Day-4가 확정된 뒤에 합니다.
- 코드 수정은 `pipelines/jb/`와 `tests/test_jb.py`, 질문셋은 `eval/expected/` 안에서만 합니다. `main.py`와 다른 파이프라인은 바꾸지 않습니다.
- 실행은 `.venv/Scripts/python.exe`. 커밋·push는 사람이 합니다. 브로슈어 PDF와 PDF 원문을 길게 옮긴 파일은 커밋하지 않습니다.
- 기존 설명서·QSG 청크 파일(`chunks.jsonl`, `chunks_B.jsonl`, `qsg/chunks_*_qsg.jsonl`)은 바꾸지 않습니다. 브로슈어 청크와 합본은 새 파일로 만듭니다.
- 색인을 다시 만들기 전에 `data/.indexes/jb/`를 날짜 붙은 폴더로 복사해 둡니다.
- 새 동작은 옵션으로 넣고 기본값은 바꾸지 않습니다(Step 6에서 결정).
- 결과 요약은 짧게: 개수 표와 문제 목록만 씁니다.

## Step 목록

| Step | 제목 | 선행 | API 사용 |
| --- | --- | --- | --- |
| 1 | 사양표 복원과 검토표 | 없음 | 없음 |
| 2 | 홍보·기타 쪽 청크 | 1 | 없음 |
| 3 | 모델 목록·문서 등록·출처 힌트 | 없음 | 없음 |
| 4 | 합본 청크와 색인 | 1, 2, 3 (+ Day-4 확정) | 있음 (새 청크 임베딩만) |
| 5 | 브로슈어 질문셋 | 없음 | 없음 |
| 6 | 측정과 기본값 결정 | 4, 5 | 있음 |

Step 1·2는 같은 파일(`brochure.py`)을 고치므로 차례로 합니다. Step 3과 Step 5는 Step 1·2와 동시에 할 수 있습니다. Day-5가 내일이므로 Step 1~3·5를 오늘 끝내고, Day-4 확정 뒤 Step 4·6을 진행합니다.

### Step 1. 사양표 복원과 검토표

```text
브로슈어 PDF의 사양표를 좌표로 복원하는 변환기를 만들어 주세요. 새 파일 pipelines/jb/brochure.py와 tests/test_jb.py만 고칩니다.

대상 쪽: BRO-LASER-L2805 p.5 (MFC-L2805DW | HL-L2400D), BRO-INKJET-T830 p.6 (DCP-T236 | DCP-T436W | DCP-T536DW | DCP-T730DW), p.7 (DCP-T830DW | MFC-T930DW/MFC-T935DW).
PDF SHA256(공지): BRO-INKJET-T830 9e91abc9a92ca6fa0e7ff5178b2228d5fa931732b4cde043a616051524f7adad, BRO-LASER-L2805 74f6a2f8f628ae346593f52b6d330a0cba95e2f8f9f4edc53d5f2c27e9988949. 다르면 멈춥니다.

1. pymupdf의 줄 좌표(get_text("dict"))로 표를 복원합니다.
   - 열 머리: 모델명 줄의 x 중심으로 열을 정합니다. "MFC-T930DW/MFC-T935DW"처럼 한 열에 여러 모델이 있으면 열 안의 모델 목록을 그대로 기록합니다.
   - 행 이름: 왼쪽 열의 줄. 값 칸은 x 중심이 가장 가까운 열에 배정합니다.
   - 두 열 이상에 걸친 가운데 값은 공통 값으로 보고 걸친 열 모두에 복사합니다. 판정 기준과 경계 사례를 검토표에 남깁니다.
   - y가 가까운 줄(행 이름·값이 2~3줄로 나뉜 경우)은 한 행으로 합칩니다. 예: "메모리 전송/" + "용지 부족 수신", "약 2.5 초" + "(ITU-T 테스트 차트 …)".
   - 값 없이 행 이름만 있는 행("복사 기능", "팩스 기능", "일반", "컬러 인쇄 기능" 등)은 분류 제목으로 씁니다.
   - "―", "-" 칸은 "미지원"으로 바꿔 씁니다(원래 기호는 raw에 보존).
   - 측정 조건은 값에서 떼지 않습니다(ESAT, 에코 모드, sESAT, FPOT/FCOT, A4/Letter, 흑백/컬러, ADF/평판, 100 dpi 기준 등). 행 이름의 조건도 그대로 둡니다.
   - 각주 표시((i), (ii), (iv)~(vii), #, ^, *)는 같은 쪽이나 문서 안의 각주 설명을 찾아 값 뒤에 "(i: ISO/IEC 19752 기준)"처럼 붙입니다. 못 찾으면 표시만 남기고 검토표에 적습니다.
2. 결과를 pipelines/jb/artifacts/brochure/spec_rows.jsonl에 행 단위로 씁니다: document_id, pdf_page, section(분류), label(행 이름), column_models(열의 모델 목록), value, raw, shared(bool), footnotes.
3. pipelines/jb/artifacts/brochure/spec_review.md: 쪽마다 복원한 표(Markdown, 열 = 모델)와 공통 값 판정 칸, 각주를 못 찾은 칸, 합친 줄 목록. 사람이 PDF와 대조해 확인할 표입니다.
4. 테스트: 작은 가짜 줄 목록으로 열 배정, 공통 값 판정, 미지원 변환, 여러 줄 합치기, 조건 보존, 각주 붙이기를 확인합니다(PDF 없이).

결과 요약: 쪽별 행 수, 열별 값 수, 공통 값 칸 수, 검토가 필요한 칸 목록.
```

### Step 2. 홍보·기타 쪽 청크

```text
pipelines/jb/brochure.py에 청크 생성과 파일 출력을 추가해 주세요. brochure.py와 tests/test_jb.py만 고칩니다.

대상 모델(공지): BRO-INKJET-T830 → DCP-T730DW, DCP-T830DW, MFC-T930DW / BRO-LASER-L2805 → MFC-L2805DW.
대상이 아닌 모델(DCP-T236, DCP-T436W, DCP-T536DW, MFC-T935DW, HL-L2400D)의 값은 답에 쓰면 안 됩니다.

1. 사양표 청크(Step 1의 spec_rows.jsonl 사용):
   - 작은 청크(검색 대상) = 대상 모델 1개 × 분류 1개. text 예:
     "[MFC-L2805DW 제품 브로슈어 사양표] 팩스 기능 — 모뎀 속도: 33,600 bps / 전송 속도: 약 2.5 초 (ITU-T 테스트 차트, 표준 해상도, JBIG) / 스피드 다이얼: 200 개 / 그룹 다이얼: 20 개 그룹 / 브로드캐스팅: 260 개 …"
     applicable_models = 그 모델(MFC-T930DW/MFC-T935DW 열은 ["MFC-T930DW", "MFC-T935DW"], 기존 QSG처럼 범위 밖 모델은 필터에서 걸러짐).
   - 부모 청크(LLM 전달) = 같은 쪽·같은 분류의 **대상 모델 열만** 담은 Markdown 표(공통 값 포함). 대상이 아닌 열(DCP-T236, DCP-T436W, DCP-T536DW, HL-L2400D)은 작은 청크·부모 모두에서 빼고 brochure_excluded.jsonl에 사유와 함께 남깁니다.
   - 머리말에 출처와 문서를 밝힙니다("제품 브로슈어 사양표"). 설명서 값과 구분하기 위함입니다.
2. 홍보 쪽(L2805 p.1~4, T830 p.1~5):
   - 제목 + 문단 블록 하나 = 작은 청크 하나. 같은 쪽 전체 = 부모.
   - 홍보 수치의 *, **, #, ^, + 표시는 같은 쪽(또는 문서) 아래 조건 설명을 찾아 붙입니다("최대", "약", "~까지"는 그대로 둠).
   - 모델별 특징 목록(T830 p.2, p.4)은 대상 모델만 모델마다 청크 하나로 만들고, 대상이 아닌 모델 블록은 제외합니다.
   - 모델명이 없는 블록은 문서의 대상 모델로 태그합니다(L2805: MFC-L2805DW, T830: 그 쪽에 나오는 대상 모델들, 없으면 3종 모두). 판단이 어려운 블록은 검토표에 적습니다.
3. 기타 쪽: 연락처(회사·고객센터 전화, 웹 주소)는 청크 하나로 남기고, 상표·면책·템플릿 안내 문구는 brochure_excluded.jsonl로 뺍니다.
4. 청크 필드는 기존 QSG 청크와 같게 합니다(chunk_id, document_id, parent_chunk_id, title, pdf_page_start/end, applicable_models, text, split_method). chunk_id 예: "BRO-LASER-L2805#p5#fax#MFC-L2805DW". 출력: artifacts/brochure/chunks_bro.jsonl(작은 청크), chunks_bro_B.jsonl(부모).
5. 실행 명령: python -m pipelines.jb.brochure (출력 경로 옵션 --out-dir). 청크가 400토큰을 넘으면 경고만 냅니다.
6. 테스트: 사양표 작은 청크/부모 구성, 대상이 아닌 열 제외, 조건·각주 보존, 제외 문구, chunk_id 중복 없음.

결과 요약: 문서별 작은 청크·부모 수, 토큰 분포(최대·평균), 제외 수(사유별), 검토가 필요한 블록.
```

### Step 3. 모델 목록·문서 등록·출처 힌트

```text
브로슈어 문서를 jb에 등록하고, 질문이 출처를 밝힌 경우 그 문서를 우선하는 옵션을 추가해 주세요. pipelines/jb/ 안과 tests/test_jb.py만 고칩니다.

1. MANUAL_LABELS(pipelines/jb/__init__.py)에 "BRO-LASER-L2805": "레이저 제품 브로슈어", "BRO-INKJET-T830": "잉크젯 제품 브로슈어"를 추가합니다.
2. 브로슈어 PDF 두 개의 SHA256(공지 값)을 QSG처럼 고정하고, 빌드 때 확인합니다(다르면 멈춤).
3. models.json: DCP-T236, DCP-T436W, HL-L2400D를 out_of_scope로 추가합니다(family, in_scope: false, manual: null, brochure: 문서 ID). DCP-T536DW, MFC-T935DW는 이미 out_of_scope이므로 그대로 둡니다. 대상 10종의 항목은 바꾸지 않습니다(설명서 출처 유지).
   이 모델만 묻는 질문은 지금 규칙대로 out_of_scope 거절이 되는지 테스트합니다.
4. 출처 힌트 옵션 DEFAULTS["doc_hint"](기본 None = 끔): {"brochure": true}이면
   - 질문에 "브로슈어", "브로셔", "카탈로그", "제품 소개서"가 있으면 브로슈어 문서의 후보를 검색 결과에서 앞쪽으로 올립니다(같은 모델 필터 안에서, RRF 가산점 방식; 가산점 크기는 상수로).
   - 질문에 "설명서", "사용자 가이드", "매뉴얼"이 있으면 설명서 문서를 같은 방식으로 올립니다.
   - 로그 record["doc_hint"]에 적용 여부와 올린 문서를 남깁니다.
5. 테스트: 문서 등록, 해시 확인, 범위 밖 모델 거절, doc_hint 켬/끔에 따른 순위 변화(가짜 색인).

결과 요약: 추가한 모델과 문서, doc_hint 동작 예.
```

### Step 4. 합본 청크와 색인

```text
브로슈어 청크를 기존 청크에 합친 새 청킹을 만들고 색인을 다시 만들어 주세요. pipelines/jb/ 안과 tests/test_jb.py만 고칩니다.
주의: Day-4(11/26) 평가가 FINALIZED되기 전에는 1·2와 테스트까지만 하고, 3(색인 빌드)은 하지 않습니다.

1. 합본: artifacts/brochure/chunks_Dp_qsg_bro.jsonl = qsg/chunks_Dp_qsg.jsonl + chunks_bro.jsonl, chunks_B_qsg_bro.jsonl = qsg/chunks_B_qsg.jsonl + chunks_bro_B.jsonl. 기존 파일의 바이트는 그대로 복사합니다(QSG --merge와 같은 방식).
2. DEFAULTS["chunking"]에 "Dp_qsg_bro" 값을 허용하고, 이 값이면 위 합본 파일을 CHUNKS_FILE/PARENTS_FILE로 씁니다. check_defaults()도 맞춥니다. 기본값은 아직 "Dp_qsg"입니다.
3. 빌드 전에 data/.indexes/jb/를 data/.indexes/jb_backup_YYYYMMDD/로 복사합니다. 그다음 chunking을 "Dp_qsg_bro"로 지정해 색인을 만듭니다. 기존 임베딩 캐시를 재사용하고 새 청크만 임베딩되는지 로그로 확인합니다. 되돌리는 방법(백업 폴더 복원 명령)을 README에 적습니다.
4. pipelines/jb/chunk_view.py로 브로슈어 청크를 조회할 수 있는지 확인합니다(--find "브로드캐스팅", --find "ESAT" 등).
5. tests/ 전체 통과.

결과 요약: 합본 청크·부모 수, 새로 임베딩한 청크 수와 토큰, index_run_id(이전/새), 되돌리는 방법.
```

### Step 5. 브로슈어 질문셋

```text
브로슈어 질문셋을 만들어 주세요. eval/expected/ 안에서만 작업합니다. 공지의 출제 방식(조건·출처를 밝힌 질문, 여러 문서를 함께 쓰는 질문)에 맞춥니다.

1. eval/expected/brochure-20.jsonl: expected-100과 같은 형식(id, question, structure, models, answerable, gold, answer_hint, items)으로 20문항. 모델은 대상 4종(DCP-T730DW, DCP-T830DW, MFC-T930DW, MFC-L2805DW)만.
   - 사양 값 + 조건 5: 조건을 질문에 밝힘. 예: "브로슈어 사양표 기준 DCP-T830DW의 ESAT 흑백 인쇄 속도", "에코 모드 기준"
   - 같은 항목·다른 조건 2: 예: ESAT와 에코 모드 속도를 모두 묻기 (조건 혼동 방지)
   - 열 혼동 함정 3: 대상 모델 값을 묻되 같은 표의 대상이 아닌 열(DCP-T536DW, HL-L2400D, MFC-T935DW 공용 열 등)과 값이 다른 항목
   - 미지원 2: 표의 "―"/"-" 칸 (예: DCP-T830DW의 팩스 기능)
   - 홍보 수치 3: "최대", "약"과 각주 조건을 함께 답해야 하는 문항 (예: 기본 잉크 세트 인쇄 매수와 기준)
   - 설명서 + 브로슈어 함께 3: 설명서의 설정 방법 + 브로슈어의 사양 (gold에 두 문서 모두, items로 나눔)
   - 대상이 아닌 모델 2: DCP-T236, HL-L2400D 질문 → answerable=false (거절이 정답)
2. 정답과 gold 쪽은 PDF 텍스트로 확인한 값만 씁니다. answer_hint에는 단위와 조건을 포함합니다.
3. 설명서와 브로슈어 값이 다른 항목을 따로 표로 정리합니다(eval/expected/brochure-conflicts.md: 항목, 브로슈어 값·쪽, 설명서 값·쪽, 조건 차이). 예: 스피드 다이얼 200 개 / 주소록 200 위치, MFC-T930DW 그룹 다이얼.
4. check_expected.py로 형식을 검사합니다(필요하면 BRO 문서 ID를 허용 목록에 추가).

결과 요약: 구조별 문항 수, 모델별 문항 수, 확인하지 못한 값, 충돌 항목 수.
```

### Step 6. 측정과 기본값 결정

```text
브로슈어 청크를 넣은 색인(Dp_qsg_bro)을 기존 색인(Dp_qsg)과 비교하고 기본값을 정해 주세요. Day-4 확정 뒤에 진행합니다.

1. 측정(각 1회, stage4_eval.py, 현재 jb 기본값 그대로; 리라이트 끔, llm_evidence k 3):
   - 브로슈어 질문 기준선: --sets eval/expected/brochure-20.jsonl --config bro_old (Dp_qsg 색인, Step 4 빌드 전에 실행하거나 백업 색인을 복원해 실행)
   - 브로슈어 질문: --config bro_new (Dp_qsg_bro 색인)
   - 출처 힌트: --config bro_hint --override '{"doc_hint": {"brochure": true}}' (Dp_qsg_bro 색인)
   - 근거 수: --config bro_k5 --override '{"llm_evidence": {"k": 5}}' — 설명서 + 브로슈어를 함께 써야 하는 문항에서 k 3이 모자라지 않은지 확인
   - 회귀 확인: --sets eval/expected/round2-pre-20261125.jsonl --config r2_bro (Dp_qsg_bro 색인)을 같은 기본값의 최근 기준선(r2_k3)과 --compare
2. 채택 규칙:
   - Dp_qsg_bro: 브로슈어 질문 점수가 bro_old보다 확실히 오르고, round2 추정 점수가 1점 넘게 떨어지지 않으며, 답할 수 있는 문항의 거절이 늘지 않으면 DEFAULTS["chunking"]을 "Dp_qsg_bro"로 바꿉니다.
   - doc_hint, k 5: 같은 규칙으로 1점 넘게 오를 때만 켭니다. k 5는 토큰 증가(질문당 약 +900)도 함께 적습니다.
3. 열 혼동·조건 혼동·대상이 아닌 모델 값 사용 사례를 문항 id로 적습니다. 반복되면 답변 프롬프트 규칙 추가(대상이 아닌 모델 열의 값을 쓰지 않음, 값의 조건·출처를 함께 씀)를 별도 옵션으로 제안합니다.
4. eval/expected/jb-brochure-compare.md에 짧게: 구성별 Answer·Evidence@5·추정 점수·P95·토큰 표, 바뀐 문항 id, 채택 여부.
```

## 사람이 할 일

- [ ] Day-4(11/26) 평가가 FINALIZED될 때까지 제출 서버·색인을 그대로 유지
- [ ] Step 1 검토표(spec_review.md)를 PDF와 대조해 확인 (특히 공통 값과 열 배정)
- [ ] Step 4 빌드 전 색인 백업 위치 확인
- [ ] Day-5 평가 안내 공지에서 최종 범위·채점 기준 확인 후 Step 6 채택 결정 반영
- [ ] Step 6 결과 확인, 커밋·push (PDF와 원문 발췌 파일 제외)
- [ ] jb로 제출한다면 main에 합치고 서버 재시작 후 Preflight
