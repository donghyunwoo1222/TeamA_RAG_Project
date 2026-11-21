# JB 1단계(파서·모델 태깅) 검토 보고서

검토일 2026-11-21 · 브랜치 `jb/pipeline-dev` (HEAD `00682f5`와 커밋하지 않은 변경 3개 파일) · 기준 문서 `docs/jb-stage1-parser-tasks.md`

- 원칙: 기존 산출물과 코드는 고치지 않았습니다. 다시 실행한 결과와 검토용 스크립트는 모두 `pipelines/jb/artifacts/review/` 아래에 두었습니다.
- 실행: 모두 `.venv/Scripts/python.exe`로 실행했습니다.
- 이 환경에서는 `git branch`와 `git check-ignore`를 쓸 수 없습니다. 대신 `git status`(현재 브랜치 표시)와 `git status --ignored`(무시 목록)로 확인했습니다.

## 1. 요약

**1단계 완료.** 파서(작업 1)는 완료 기준을 채웠고 모든 변형이 재현됩니다. `stage1_summary.md`도 아래 결과를 반영해 갱신했습니다(2026-11-21). 남은 개선 과제(`import fitz` 정리, 2단계 청킹)는 5절에 있습니다.

후속 조치(2026-11-21, 사용자 결정)로 두 가지를 정리했습니다.
- **질문셋:** 공통 질문셋 `eval/practice-questions.jsonl` 10문항에 PDF에서 확인한 gold 쪽을 붙여 `jb_questions.jsonl`을 만들었습니다.
- **비교 결과:** 모든 변형을 비교한 `compare_results.md`를 만들었습니다(1.1절).

`tag_review.csv`는 사용자 판단에 따라 그대로 인정합니다.

| 작업 | 판정 | 근거 한 줄 |
|---|---|---|
| 0. 공통 환경 | 부분 완료 | 브랜치·SHA-256·Python 3.14.7·pymupdf 정상. 다만 `import fitz` 2곳이 남아 있고, 브랜치에 pipelines/jb 밖 변경 4개 파일이 있음 |
| 1. 기본안 파서 | 완료 | 재실행 결과가 기존과 같음(892블록, 차이 0, 2.5초). 필드 12개·쪽 범위·쪽번호 오프셋·모델 범위 위반 0. 425쪽 저소음 절이 모델 그룹 2개로 나뉘고 PDF와 일치 |
| 2. 검증 스크립트·점검표 | 완료 (사용자 판단으로 인정) | `check_parse.py`와 `check_base.txt`는 정상. `tag_review.csv`는 340행이고 correct_models가 파서 결과와 같음. 사용자가 "대충 맞다"고 판단해 인정함. 검토자가 PDF와 대조한 그룹 분할 7절 16블록도 모두 일치 |
| 3. 개인 확인용 질문셋 | 완료 (공통 질문셋으로 대체) | `jb_questions.jsonl` 10문항(답 없음 1). gold 쪽 13개를 PDF에서 직접 확인함. 지시서의 18문항·유형 구성과는 다름(사용자 결정) |
| 4. 비교 하네스 | 완료 | 옵션·지표·적중 판정·검색기 모두 지시대로 구현됨. `compare_results.md`에 쪽 기준선 vs 블록 변형 8개를 필터 on/off로 비교 |
| 5. C축 | 완료 | c1 = c3 > c2(필터 on 기준 Hit@5 0.778 vs 0.667, MRR 0.520 vs 0.472). c1 기본값이 지표로도 뒷받침됨 |
| 6. E축 | 완료 | e2/e3 구현·재현됨, `table_samples.md` 있음. 공통 질문셋에서 e1·e2·e3 지표가 같아 e1 유지로 결정하고, 근거를 `stage1_summary.md` 2절에 기록함 |
| 7. A·D축과 결론 | 완료 | 변형 구현·재현됨, 기본 옵션 실행 결과 = `blocks.jsonl`. `stage1_summary.md`에 검색 지표표(1.1)·구조 지표·최종 조합·남은 문제·2단계 사항을 갱신함 |
| 저장소와 보안 | 완료 | PDF 내용이 담긴 산출물은 모두 무시 대상이고, 올려야 할 스크립트 3개는 추적 중. 비밀값·절대 경로 0건. `table_samples.py`에 참고 문서의 표 개수가 옮겨진 점만 사소한 문제로 적음 |
| 통합 확인 | 완료 | `main.py --build`로 1099쪽 색인, 질문에 425쪽 근거로 정답 반환. `tests/` 1개 통과(pytest 미설치로 unittest 사용) |

### "중요" 문제 목록

1. ~~질문셋과 비교 결과 없음~~ → 해결. 공통 질문셋으로 `jb_questions.jsonl`과 `compare_results.md`를 만들었습니다(3.1절).
2. ~~tag_review.csv 정답 미검증~~ → 사용자 판단으로 인정(3.2절). 다만 `stage1_summary.md`의 "339/339"는 독립 검증된 정확도가 아니라는 점을 적어 두는 것이 좋습니다.
3. ~~stage1_summary.md가 현재 상태와 맞지 않음~~ → 해결. 검색 지표, C축 c1 확정, E축 e1 유지, 태깅 표현("사람이 훑어보고 승인, 독립 검증 아님")을 반영했습니다(3.3절).

현재 남은 "중요" 문제는 없습니다.

### 1.1 공통 질문셋 비교 결과 (`compare_results.md`, 답 있는 9문항)

| 변형 | 필터 | Hit@1 | Hit@5 | MRR | Model@5 | NoAns top1 / Ans top1 |
|---|---|---|---|---|---|---|
| 쪽 단위 기준선 | off | **0.444** | 0.778 | **0.578** | 0.760 | 3.705 / 6.915 |
| blocks_base (c1) | on | 0.333 | 0.778 | 0.520 | 1.000 | 4.058 / 7.104 |
| blocks_base (c1) | off | 0.222 | 0.667 | 0.426 | 0.600 | 4.058 / 7.346 |
| blocks_c2 | on | 0.333 | 0.667 | 0.472 | 1.000 | 3.841 / 6.536 |
| blocks_c3 | on | 0.333 | 0.778 | 0.520 | 1.000 | 4.058 / 7.104 |
| a1(pypdf)·d1·blocks(a3)·e2·e3 | on | 0.333 | 0.778 | 0.520 | 1.000 | 4.06~4.10 / 7.10 |

- **C축:** c2는 Q05(레이저 인쇄 속도)와 Q08(자동 양면 스캔)을 10위 안에서 놓칩니다. c3는 c1과 같습니다. **c1 유지가 맞습니다.**
- **A·D·E축:** 순위 차이가 없습니다. 기본값(pymupdf_blocks·d2)은 구조 지표(그림 번호 제거, 줄 병합)를 근거로 유지하면 됩니다. e2·e3는 이득이 없고 실행이 537초로 느립니다. **e1 유지를 제안합니다.**
- **모델 필터:** 켜면 모든 블록 변형이 좋아집니다(Hit@1 0.222 → 0.333, Model@5 0.600 → 1.000). 2단계에서도 켜는 것을 기본으로 합니다.
- **블록 대 쪽:** Hit@1과 MRR은 쪽 단위가 더 높습니다. Q03(MP 용지 걸림)은 쪽 1위·블록 4위, Q05는 쪽 1위·블록 3위입니다. 긴 블록에서 점수가 희석되는 것으로 보이며, 2단계 청킹 과제로 넘깁니다(3.9절).
- **Q06(ADF 50매, LASER p52):** 모든 변형이 10위 안에서 놓칩니다. 질문의 "스캔"·"인쇄면" 같은 단어가 복사·스캔 절에 더 많아서로 보입니다.
- **한계:** 답 있는 문항이 9개뿐이라 1문항이 Hit@1을 0.111씩 바꿉니다. 변형 간 작은 차이는 판단 근거로 약합니다.

## 2. 작업별 상세

### 0. 공통 환경

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| 현재 브랜치 | `jb/pipeline-dev`, origin과 같음 | `git status` → "On branch jb/pipeline-dev / up to date with origin" |
| 바뀐 파일 범위 | **pipelines/jb 밖 변경 있음** | `git diff --stat main...HEAD`: `.gitignore`(루트, `/pipelines/*/artifacts/` → `/pipelines/*/artifacts/*`), `docs/jb-stage1-parser-tasks.md`, `docs/jb-stage1-review-task.md`, `eval/practice-questions.jsonl`(질문 10개 신규) |
| main.py·pipelines/__init__.py·sa·dh | 변경 없음 | 위 diff에 없음 |
| 커밋하지 않은 변경 | `parse.py`(146줄 변경), `README.md`, `table_samples.py` | `git diff --stat HEAD`: 3개 파일, 161줄 추가 / 62줄 삭제. e2/e3 병렬 표 검출 등 |
| PDF SHA-256 | 두 문서 모두 일치 | `review/review_check.py` → `sha256 ... OK` ×2 |
| Python | 3.14.7 | `.venv/Scripts/python.exe --version` |
| import pymupdf | 정상(VersionBind 2.1), pdfplumber 0.11.10도 설치됨 | `review_check.txt` |
| requirements.txt | `pymupdf>=1.24`, `pdfplumber>=0.11` 있음 | `pipelines/jb/requirements.txt:4-5` |
| `import fitz` 잔존 | **2곳** | `pipelines/jb/parse.py:212`(pypdf 추출기 안), `pipelines/jb/artifacts/check_parse.py:81`. 실행 시 FutureWarning이 출력됨 |

### 작업 1. 기본안 파서

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| CLI 옵션 | `--extractor --models --clean --tables --out` 모두 있음(+`--table-workers`, `--data-dir`) | `python -m pipelines.jb.parse --help` |
| 기본안 재생성·결정성 | 블록 892개, block_id 순서·text·모든 필드가 같음. **2.5초** | `review/run_timed.py -- --extractor pymupdf --out review/blocks_base_rerun.jsonl`. 현재 CLI 기본값이 pymupdf_blocks라서 기본안 재현에는 `--extractor pymupdf`가 필요함 |
| 필드 12개·형식 | 누락 0, 여분 0, 형식 오류 0(배열·정수·문자열·model_source 값·block_id 패턴) | `review_check.txt` "field / format checks" |
| 쪽 범위 | 위반 0(1 ≤ start ≤ end ≤ 466/633) | 같은 파일 |
| printed_page_start | 오프셋(잉크젯 6, 레이저 7) 위반 0 | 같은 파일 |
| block_id 중복 | 0 | 같은 파일, `check_base.txt` "duplicate block_id 0" |
| 블록 수 대 참고값 | 잉크젯 362(절 316 대비 +14.6%), 레이저 530(443 대비 +19.6%) → 10% 초과 | 원인: 모델 그룹 분할로 블록이 늘어남. 그룹 분할 절을 하나로 세면 본문 절 311·413이고, "목차" 쪽(5·6)과 대상 모델 없는 절(레이저 24)을 더하면 316·443으로 참고값과 정확히 같음 |
| "Home >" 쪽 | 316·443(목차 쪽 포함), 목차 제외 311·437 = 참고값 일치 | 파서 출력 |
| "관련 모델:" 쪽 | 126·226 = 참고값 일치 | 파서 출력, `check_base.txt` |
| 제외된 절 | 잉크젯 5(목차 5), 레이저 31(목차 6, 대상 모델 없는 절 24, 그룹 일부 1 = `s0056-g3` MFC-L2820DW 전용) | `blocks_base_excluded.jsonl` |
| model_source | 잉크젯 default 134 / related_models 125 / group_heading 103, 레이저 162 / 136 / 232 | `check_base.txt`. c2 기준 "관련 모델" 절은 잉크젯 126, 레이저 202+제외 24 = 226으로 쪽 수와 일치 |
| 모델 범위 | 10개 밖 코드 0, 다른 문서 모델 0, 범위 밖 모델이 applicable에 들어간 블록 0. 범위 밖 모델은 raw_models에만 있음(해당 블록 589개) | `review_check.txt` |
| text 잔여물 | "Home >" 줄 0, "관련 정보" 머리줄 0, NFC 아님 0 | 같은 파일 |
| 숫자만 있는 줄 | 69블록 247줄(blocks_base), 최종 `blocks.jsonl`은 23블록 80줄 | 쪽번호는 아님(쪽번호 줄 459·625개 제거, 불일치 0). 남은 것은 그림 번호 한 개짜리 줄(예: `s0020-g2` "…커버(1)를 열린 위치로…" 다음 줄 "1"). d2는 숫자 줄이 2개 이상 연속될 때만 지움 |
| related_sections | 744블록에 있음 | 같은 파일 |
| 425쪽 저소음 모드 | **나뉨, PDF와 일치** | PDF 425쪽 소제목 `>> DCP-T530DW/…/DCP-T835DW`, `>> MFC-T930DW/MFC-T935DW` → `s0298-g1` [DCP-T530DW, DCP-T730DW, DCP-T830DW, DCP-T835DW], `s0298-g2` [MFC-T930DW]. 범위 밖 DCP-T535DW·T536DW·T735DW·MFC-T935DW는 raw에만 있음. 레이저 559쪽 `s0420-g1/g2`도 같은 방식 |
| 본문 괄호 조건 | 태그가 좁혀지지 않음 | default/related 블록 중 괄호 모델이 있는 34개 가운데 태그가 괄호 모델로 좁혀진 블록 0. 사례: `s0024`(31쪽, "3. (DCP-T830DW/DCP-T835DW/MFC-T930DW/MFC-T935DW) 출력 용지함 커버…"), `s0026`(38쪽). 두 블록 모두 default 5개 모델이고, 해당 쪽에 "관련 모델" 줄 없음(`review_pdf.txt`) |

추가 표본 대조(`review/review_pdf.txt`): 모델 그룹으로 나뉜 7개 절(잉크젯 s0020·s0241·s0298, 레이저 s0015·s0021·s0054·s0056)의 16블록과 제외 1건이 모두 PDF의 `>>` 소제목과 맞았습니다.

### 작업 2. 검증 스크립트와 태깅 점검표

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| check_parse.py 단일 실행 | 오류 없음(fitz FutureWarning만 나옴) | 2파일 비교 실행 결과에 단일 리포트도 포함됨 |
| 두 파일 비교 | 동작함: 문서별 diff 열, only-in 목록, 블록 수가 달라진 절 166개, 태그 변경, 쪽 범위, text 차이 | `check_parse.py blocks_base.jsonl blocks_c2.jsonl --out review/check_base_vs_c2.txt` |
| check_base.txt 항목 | 블록 수 ✓, 쪽 누락 ✓, 70자 미만 ✓(26), 모델 이상(빈 태그·10개 밖·다른 문서) ✓, model_source별 ✓, "관련 모델:" 쪽 수 ✓(126/226), 가장 긴 10개 ✓ | `artifacts/check_base.txt:1-101` |
| tag_review.csv 행 수 | **340행**(25행 안팎 아님) | `review_check.txt`. `check_base.txt:104` "wrote tag_review.csv: 340 rows"로 보아 커밋 `99716f8`("패턴별 1개 표본") 이전 코드로 만든 파일. 현재 코드로 다시 뽑으면 36행(`review/sim_tag_review.py` → `review/tag_review_sim.csv`) |
| 열 7개 | 일치 | 머리행 확인 |
| 그룹 분할 절 전부 포함 | 167절 중 167절 포함 | `review_check.txt` |
| 범위 밖 모델과 묶였던 절 | 포함(MFC-L2800DW/MFC-L2805DW 블록 193개 중 113개, 예: `s0015-g1`, `s0021-g2`) | 같은 파일 |
| block_id 존재 | 340행 모두 blocks_base(+excluded)에 있음. `MAN-LASER-CVL2508#s0056-g3`은 제외 목록에만 있음(applicable 빈칸) | 같은 파일 |
| 일치율 | 계산값 339/339 = 100% | correct_models가 applicable_models와 339/339 같고 note 0이라 독립 검증으로 보기는 어려움. **후속: 사용자가 "양이 많고 대충 맞다"고 판단해 그대로 인정함.** 검토자가 PDF와 대조한 그룹 분할 7절 16블록도 모두 일치 |
| 무작위 표본 | 4행뿐(s0146, s0164, s0314, s0431). 문서별 고른 무작위 표본이 사실상 없음 | 같은 파일 |

### 작업 3. 개인 확인용 질문셋

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| jb_questions.jsonl (최초 검토) | 없음 | Glob 검색 결과 없음. `compare_parse.py` 기본 실행이 `FileNotFoundError`로 실패함 |
| **후속: 공통 질문셋으로 생성** | 10줄, JSON 파싱 정상, 필드 7개(id, question, type, models, gold, answer_hint, answerable) 모두 있음 | `pipelines/jb/artifacts/jb_questions.jsonl`. 질문 문장은 `eval/practice-questions.jsonl`을 그대로 써서 설명서를 베낀 문장이 아님 |
| 유형 구성 | model_procedure 2(Q01, Q07), comparison 2(Q02, Q05), troubleshooting 2(Q03, Q04), spec 1(Q06), model_distinction 2(Q08, Q09), no_answer 1(Q10) | 지시서의 18문항 구성(4/4/4/2/2/2)과는 다름. 공통 질문셋 사용은 사용자 결정 |
| 모델 범위 | models 코드가 모두 대상 모델 10개 안에 있음 | 질문 본문에서 뽑음 |
| 답 없는 질문 | Q10(가격): gold [], answerable false | — |
| gold 쪽 확인 | 13개 쪽을 PDF에서 직접 확인함 | Q01 INK p425(저소음), Q02 INK p64·p459(ADF 길이 210/148mm부터, 297mm 초과는 한 장씩), Q03 INK p337(플러그 뽑기 → MP 용지함 용지 제거), Q04 INK p264(0.0.0.0이면 1분 대기 후 재인쇄), Q05 LAS p627(28/30페이지), Q06 LAS p52(최대 50매, 인쇄면 위로), Q07 LAS p515(드럼 미교체 시 재설정 금지, 절차), Q08 LAS p120·p627(자동 양면 스캔은 ADF에서만), Q09 INK p462·p26(LAN은 DCP-T830DW 계열, 이더넷 UTP 범주 5 이상). 검색 도구: `review/find_gold.py`, `review/dump_pages.py` |
| 대체 파일 | `e_axis_spec_questions.jsonl` 12개(spec 9, settings 3, 답 없는 질문 0) | 작업 6용 임시 질문. spec 9개는 gold 쪽에 answer_hint 수치가 실제로 있음(E01 3.0W·p456, E02 9.7kg·p458, E05 128 MB·p622, E09 33,600 bps·p625 등, `review_pdf.txt`). E04는 두 번째 gold(39쪽)에 "80" 키워드가 없음. 메뉴 경로형 E10~E12는 단순 문자열 대조로는 판정할 수 없어 사람 확인이 필요함 |

최초 검토 때는 `eval/practice-questions.jsonl`에 gold가 없어 작업 3을 대신할 수 없다고 봤습니다. 후속 조치에서 사용자 지시에 따라 이 공통 질문셋에 gold 쪽을 붙여 대체했습니다.

### 작업 4. 비교 하네스

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| 옵션 | `--blocks`(여러 개), `--questions`, `--model-filter on off` 동작 | 블록 파일 6개, on/off로 실행 → `review/compare_all_variants_e_questions.md` |
| compare_results.md | 최초 검토 때는 없었음. **후속으로 생성**: 쪽 기준선과 블록 변형 8개(base, c2, c3, a1, d1, blocks, e2, e3)를 필터 on/off로 비교 | `compare_parse.py --blocks (8개) --questions jb_questions.jsonl --model-filter on off` → `artifacts/compare_results.md`. 요약은 1.1절 |
| compare_results_e.md 재현 | 요약표·유형별·사양표·질문별 표가 모두 같음 | `--blocks blocks.jsonl blocks_e2.jsonl blocks_e3.jsonl --questions e_axis_spec_questions.jsonl --model-filter on off --out review/compare_rerun_e.md` |
| 지표 | Hit@1·Hit@5·MRR@10·Model@5·Ans top1·NoAns top1 열이 모두 있음. NoAns는 임시 질문셋에 답 없는 질문이 없어 "-" | 같은 파일 |
| 적중 판정 | 같은 document_id이고 `start <= gold pdf_page <= end`이면 적중. 지시대로 구현됨 | `compare_parse.py:151-156` |
| 검색기 | `pipelines.jb`의 `terms`, `MODEL`, `QUIET_MODE`를 import하고 idf·log-tf·정규화·저소음 질의 확장이 같음. 노름 0 방지(`or 1.0`)만 추가됐고 순위에는 영향 없음 | `compare_parse.py:47,117-142` vs `pipelines/jb/__init__.py:22-29,50-58,81-96` |
| main.py·__init__.py 동작 | 변경 없음 | `git diff main...HEAD`에 두 파일 없음 |
| 지시한 표(쪽 기준선 vs blocks_base, 필터 on/off) | **후속: 공통 질문셋으로 생성**(쪽 0.444/0.778/0.578, base on 0.333/0.778/0.520, off 0.222/0.667/0.426). 참고로 임시 질문셋으로 다시 실행하면 쪽 단위 Hit@1 0.167 / Hit@5 0.333 / MRR 0.277, blocks_base on 0.000 / 0.333 / 0.132, off 0.000 / 0.167 / 0.049 | `review/compare_all_variants_e_questions.md`(참고용. spec·settings 12문항뿐) |

### 작업 5. C축

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| c2·c3 구현과 파일 | 있음. 재실행 결과와 같음(724 / 892블록, 차이 0) | `review_check.txt` determinism |
| c2의 group_heading | 0 (default 396, related_models 328) | 같은 파일 |
| c3 상속 블록 | 1개: `MAN-LASER-CVL2508#s0076`(106쪽, 상위 `s0075` related_models [MFC-L2885DW]를 물려받음). 106쪽에는 모델 줄이 없어 상속이 그럴듯함 | `review_pdf.txt` |
| c1·c2·c3 비교 수치 | 최초 검토 때는 `stage1_summary.md` 1절의 구조 지표만 있었음. **후속:** `compare_results.md`에서 필터 on 기준 c1 = c3(0.333/0.778/0.520) > c2(0.333/0.667/0.472) | 1.1절 |
| 기본값 제안·근거 | `stage1_summary.md` 2절에 "c1"이 있으나, 근거는 "제안 없음 → 지시대로 c1"과 태깅 339/339(신뢰 불가) | `stage1_summary.md:43` |
| 태그가 달라진 대표 절 5개 | 결과 문서에 없음(`check_c2.txt` diff 목록에만 있음) | — |
| 참고(임시 질문셋) | c2 on: Hit@5 0.250, MRR 0.114. c1·c3 on: 0.333 / 0.132 | `review/compare_all_variants_e_questions.md` |

### 작업 6. E축

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| e2·e3 구현과 파일 | 있음. pdfplumber가 설치돼 있어 e3를 건너뛰지 않음 | `parse.py:420-533`, `blocks_e2/e3.jsonl` |
| e2 재현 | 892블록, 모든 필드 차이 0, 537.7초(병렬 8프로세스) | `review/blocks_e2_rerun.jsonl` |
| 표 검출 성공·실패 | 참고 문서상 표가 있는 큰 절 18개 중 17개 검출, L01(잉크젯 제어판 개요) 실패. 표가 없는 큰 절 6개는 정상적으로 표 없음 | `artifacts/table_samples.md:8-33` |
| Markdown 표가 든 블록 | e2 118, e3 118. e3는 e2와 2블록만 다름(`INKJET#s0314`, `LASER#s0441` 사양) | `review_check.txt`, `review_pdf.txt` |
| 표 영역 텍스트 중복(표본 3) | `INKJET#s0075`, `INKJET#s0314`, `LASER#s0441`: 셀과 똑같은 일반 줄 0 | `review_check.txt` |
| 중복 전수 | 118블록 중 9블록에 셀과 같은 짧은 줄이 있음(소제목 "MFC-L2800DW/MFC-L2805DW", "[보고서 인쇄]" 등). 큰 중복은 없음 | `review_pdf.txt` |
| 셀 일부 누락 | `table_samples.md` L10: "소비 전력" 셀이 "절전 4: 약 0.9W"에서 끝나고, 다음 줄 "전원 Off 4 5: 약 0.10W"와 "크기" 값이 표 밖 일반 텍스트로 남음 | `artifacts/table_samples.md:81-94` |
| table_samples.md | 사양·설정 절 3개(L10 잉크젯 사양, L06 잉크젯 설정 테이블, L26 레이저 사양) e1/e2 나란히 비교 있음 | `artifacts/table_samples.md:39-260` |
| table_samples.py Git 상태 | 추적 중(무시되지 않음). `pipelines/jb/.gitignore`의 `!/artifacts/table_samples.py` 예외로 올라감 | `git diff --stat main...HEAD`, `git status --ignored` |
| e1·e2·e3 비교 수치 | `compare_results.md`가 아닌 `compare_results_e.md`에 있음(임시 12문항). 사양 질문 MRR(필터 on) e1 0.109 → e2·e3 0.114, Hit@1은 모두 0 | `artifacts/compare_results_e.md:33-43` |
| 기본값 제안 | 어느 파일에도 없음 | — |

### 작업 7. A·D축과 1단계 결론

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| pypdf·pymupdf_blocks·d1 구현 | 있음. 변형별 파일 `blocks_a1/a3/d1.jsonl`과 `check_a1/a3/d1.txt` 있음, 재실행 결과와 같음(pypdf 9.8초) | `review_check.txt` |
| pypdf 추출기 | `import fitz` 사용(`parse.py:212`). 지시서의 "fitz 이름 쓰지 않음"과 어긋남 | — |
| stage1_summary.md 구성 | 지표표 ✓(구조 지표만, 검색 지표 "미측정"), 최종 조합과 이유 ✓, 남은 문제 ✓, 2단계 사항 ✓ | `stage1_summary.md` 1~4절 |
| 기본 옵션 = 최종 조합 | 일치(`pymupdf_blocks / c1 / d2 / e1`, 출력 `blocks.jsonl`) | `parse.py:938-945`, `stage1_summary.md:47` |
| 옵션 없이 실행 = blocks.jsonl | 892블록, 13개 필드(headings 포함), 차이 0, 2.5초 | `review/blocks_default_rerun.jsonl` |
| 요약 수치 대 check 파일 | 블록·제외·<70자·model_source·본문 글자 수가 모두 일치(예: base 603,506 / a3 603,179 / a1 605,718 / d1 607,919 / c2 605,726) | `check_*.txt`, `review_check.txt` |
| 요약 수치 대 compare_results.md | 요약에 검색 지표가 없어 대조할 수 없음("미측정"). `compare_results.md`는 후속 조치로 생성됨 | 3.3절 |
| 현재 상태 반영 | **맞지 않음**: "e2/e3 없음", "E축 비교 미실행"이라고 적혀 있으나 파일이 존재함. "jb_questions.jsonl(작업 4의 …)"는 작업 3의 오기 | `stage1_summary.md:9,24,45,68` |

### 저장소와 보안

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| PDF 내용 산출물의 추적 여부 | blocks*.jsonl, check_*.txt, compare_results_e.md, stage1_summary.md, table_samples*.md, tag_review.csv, e_axis_spec_questions.jsonl, `_tmp_compare.md`, review/ 모두 무시 대상(`!!`) | `git status --ignored --short pipelines/jb data` |
| 올려야 할 스크립트 | `check_parse.py`, `compare_parse.py`, `table_samples.py`는 추적 중이고 `.gitignore` 예외 3줄과 일치. `_check_home.py` 등 `_*.py` 임시 스크립트 4개는 무시됨(요약 5절에서 "지워도 됨"이라 했으므로 문제 없음) | `pipelines/jb/.gitignore:5-8` |
| Data Source 사용 | 코드는 읽거나 복사하지 않음(주석 2곳만 언급). 다만 `table_samples.py:27-51`에 `large_sections.md` 3절의 표 개수와 절 제목 24개가 옮겨져 있음. 본문 문장은 아니고 목차 제목과 수치뿐 | Grep `Data Source|large_sections` |
| 비밀값·절대 경로 | 0건(무시된 산출물 포함) | `review/scan_secrets.py` → hits 0. `.env.example`에는 빈 키 이름만 있음 |
| 추적 문서 속 원문 | `docs/jb-stage1-*.md`, `eval/practice-questions.jsonl`은 설명서 원문을 옮긴 긴 구절 없이 질문·지시만 있음 | 직접 읽음 |

### 통합 확인

| 확인 항목 | 결과 | 근거 |
|---|---|---|
| `main.py --pipeline jb --build` | "jb: indexed 1099 PDF pages" (data/.indexes/jb/pages.json.gz를 다시 만듦) | 실행 |
| `--question "DCP-T730DW 저소음 모드 설정 방법"` | abstained false, "메뉴 → 일반 설정 → 환경보호 → 저소음 모드 → 설정…", 근거 INKJET p425, 검색 1위 `#p425` | 실행 |
| tests/ | `test_dh.QuietModeTest` 1개 통과. pytest가 .venv에 없어 `python -m unittest discover -s tests -p "test_*.py"`로 실행. jb 전용 테스트는 없음 | 실행 |

## 3. 발견한 문제

### 중요

**3.1 질문셋과 비교 결과 없음**
- 위치: `pipelines/jb/artifacts/jb_questions.jsonl`, `compare_results.md`(둘 다 없음)
- 재현: `.venv/Scripts/python.exe pipelines/jb/artifacts/compare_parse.py --blocks pipelines/jb/artifacts/blocks_base.jsonl --out pipelines/jb/artifacts/review/x.md` → `FileNotFoundError`
- 영향: 작업 3 미완료. C·E·A·D축이 모두 검색 품질 없이 결정됨. 임시 질문셋으로 본 결과, 블록 단위가 쪽 단위보다 Hit@1이 낮았습니다(0.000 vs 0.167, 사양 질문 0.000 vs 0.222). 이 상태로는 블록화의 이득을 입증할 수 없습니다.
- 고칠 방향: 작업 3을 다시 실행해 18문항을 만듭니다. 그다음 `compare_parse.py`로 모든 변형(base, c2, c3, a1, blocks, d1, e2, e3)을 필터 on/off로 측정해 `compare_results.md`를 씁니다.
- **처리 결과(후속):** 사용자 지시에 따라 공통 질문셋 10문항으로 `jb_questions.jsonl`을 만들고, 위 8개 변형을 비교해 `compare_results.md`를 썼습니다(1.1절). 문항이 적어(답 있음 9) 변형 간 작은 차이는 판단 근거로 약하다는 한계는 남습니다.

**3.2 tag_review.csv의 정답이 파서 출력 복사본으로 보임**
- 위치: `pipelines/jb/artifacts/tag_review.csv`(340행), `stage1_summary.md:18-27,41,43`
- 재현: `.venv/Scripts/python.exe pipelines/jb/artifacts/review/review_check.py` → "correct_models filled 339/340; identical to applicable_models 339/339; notes filled 0"
- 영향: "태깅 정확도 c1 339/339"는 실제 정확도가 아닙니다. c1 선택 근거 중 하나가 사라집니다. 행 수(340)도 지시서(25개 안팎)와 다르고, 무작위 표본은 4행뿐입니다.
- 고칠 방향: 기존 파일을 `review/`로 백업한 뒤 현재 코드로 다시 만듭니다(`--make-tag-review --force`, 36행 예상). 사람이 PDF와 대조해 채운 뒤 c1/c2/c3 정확도를 다시 계산합니다. `stage1_summary.md`의 339/339 표현은 "미검증"으로 고칩니다.
- **처리 결과(후속):** 사용자가 "양이 너무 많고 대충 맞다"고 판단해 재작성 없이 그대로 인정했습니다. 검토자가 PDF와 대조한 표본(그룹 분할 7절 16블록)에서도 오류는 없었습니다. 요약에는 "파서 출력을 사람이 훑어보고 승인함(행별 독립 대조는 아님)" 정도로 적어 두기를 권합니다.

**3.3 stage1_summary.md가 현재 산출물과 맞지 않음**
- 위치: `stage1_summary.md:9,24,45,68`
- 재현: 요약은 "blocks_e2/e3 없음"이라고 적었지만, `blocks_e2.jsonl`·`blocks_e3.jsonl`·`compare_results_e.md`(2026-11-21 15:53)가 존재함
- 영향: 1단계 결론 문서만 읽으면 E축이 실행되지 않은 것으로 오해합니다. E축 기본값(e1 유지 또는 e2)의 결정과 근거가 어디에도 없습니다.
- 고칠 방향: 3.1을 처리한 뒤 E축 결과(참고 문서상 표가 있는 큰 절 18개 중 17개 검출, L01 실패, 사양 MRR +0.005)와 기본값 제안을 반영해 요약을 다시 씁니다.
- **처리 결과(후속, 사용자 승인):** `stage1_summary.md`를 갱신했습니다.
  - 0절: 질문셋 출처, 태깅 검증의 한계
  - 1절: 검색·구조·표 검출 지표
  - 2절: c1·d2·e1·pymupdf_blocks·필터 on과 각 근거
  - 3절: 블록이 쪽보다 Hit@1이 낮은 점, Q06 실패, fitz
  - 4절: 2단계 1순위 과제

### 보통

**3.4 `import fitz` 잔존**
- 위치: `parse.py:212,217`(pypdf 추출기의 목차·표 읽기), `check_parse.py:81,89`
- 재현: `--extractor pypdf` 또는 `check_parse.py`를 실행하면 "The `fitz` API is deprecated" 경고가 나옴
- 고칠 방향: `import pymupdf`와 `pymupdf.open`으로 바꿉니다. 결과는 같아야 하므로 `blocks_a1.jsonl`과 check 리포트를 비교해 확인합니다.

**3.5 pipelines/jb 밖 변경**
- 위치: 루트 `.gitignore:9`(`/pipelines/*/artifacts/*`, 모든 파이프라인에 적용), `eval/practice-questions.jsonl`(공용 폴더 신규), `docs/jb-stage1-*.md`
- 재현: `git diff --stat main...HEAD`
- 고칠 방향: 루트 `.gitignore`와 `eval/` 변경은 팀 합의가 필요합니다. 별도 PR로 분리할지 사람이 결정합니다(4절).

**3.6 e2/e3 코드가 커밋되지 않음**
- 위치: `parse.py` 작업 트리 변경(+146줄, 표 검출 병렬화 등), `table_samples.py`, `README.md`
- 영향: `blocks_e2/e3.jsonl`은 커밋되지 않은 코드로 만들어졌습니다. 다른 사람이 HEAD로는 재현할 수 없습니다.
- 고칠 방향: 검토 후 커밋합니다(WorkPlace 승인 절차).

**3.7 check_base.txt와 tag_review.csv가 현재 코드의 출력이 아님**
- 위치: `check_base.txt:104-`(340행 생성 기록), `check_parse.py:278-308`(현재는 패턴별 표본)
- 재현: `review/sim_tag_review.py` → 36행
- 또 README는 `check_final.txt`를 언급하지만(`README.md` 블록 점검 줄) 그 파일은 없습니다.
- 고칠 방향: 3.2와 함께 다시 생성하고 README 예시와 맞춥니다.

**3.8 표 셀 일부가 표 밖으로 빠짐(e2)**
- 위치: `blocks_e2.jsonl`의 `INKJET#s0314`(사양). `table_samples.md:81-94`에서 보임
- 재현: `table_samples.md` L10 e2 열에서 "전원 Off 4 5: 약 0.10W"가 표 행 아래 일반 줄로 나옴
- 영향: 사양값 질문에서 일부 모델(MFC-T930DW 전원 Off 값 등)이 표 문맥을 잃습니다.
- 고칠 방향: 셀 bbox 밖으로 걸친 줄을 가장 가까운 셀에 붙이는 규칙을 검토합니다(2단계 표 처리와 함께).

**3.9 블록 단위 검색이 쪽 단위보다 약함**
- 위치: `compare_results.md`(공통 질문셋), `review/compare_all_variants_e_questions.md`(임시 질문셋)
- 내용: 공통 질문셋에서 Hit@1이 쪽 0.444, 블록(필터 on) 0.333이고 MRR은 0.578 대 0.520입니다. Hit@5는 0.778로 같습니다. 임시 사양 9문항에서는 Hit@1이 쪽 0.222, 모든 블록 변형 0.000입니다. 사양 절(`s0314` 7.7k자, `s0441` 9.5k자)이 길어 코사인 점수가 희석되는 것으로 추정합니다.
- 고칠 방향: 2단계 청킹의 1순위 과제로 넘깁니다(긴 블록 분할, 표 행 단위 청크).

### 사소

- **3.10** 숫자만 있는 그림 번호 줄이 남아 있습니다(blocks_base 247줄/69블록, 최종 blocks.jsonl 80줄/23블록). d2는 연속 2줄 이상만 지웁니다(`parse.py:823-832`).
- **3.11** `tag_review.csv`에 제외 블록 `LASER#s0056-g3`(applicable 빈칸)이 들어 있습니다. 정확도 계산에서는 빠지지만 점검표에서 혼동될 수 있습니다.
- **3.12** `table_samples.py:27-51`에 Data Source 참고 문서의 표 개수와 절 제목이 옮겨져 있습니다. 원문 문장은 아니지만, 참고 문서 내용을 추적 파일에 두는 것이 팀 규칙상 괜찮은지 확인이 필요합니다.
- **3.13** `blocks.jsonl`에는 지시서 12개 필드 외에 `headings`가 붙어 13개입니다. README와 요약에 기록돼 있어 의도된 확장입니다.
- **3.14** `_tmp_compare.md`(E축 중간 결과)가 남아 있습니다. 무시 대상이라 영향은 없습니다.
- **3.15** 검토 중 `review/sim_tag_review.py`가 check_parse를 import하면서 `artifacts/__pycache__/`가 생겼습니다(무시 대상). `rm` 권한이 없어 지우지 못했습니다.
- **3.16** jb 파이프라인용 테스트가 없고 pytest도 설치돼 있지 않습니다.

## 4. 사람이 할 일

1. ~~tag_review.csv 채우기~~ → 사용자 판단으로 현재 값을 인정(재작성 안 함).
2. **jb_questions.jsonl gold 훑어보기(선택).** 검토자가 13개 gold 쪽을 PDF에서 확인했습니다. 특히 Q04(재인쇄 절차가 264쪽 그룹 분할 안에 있음)와 Q08(120쪽·627쪽 두 곳)이 의도한 근거인지 한 번 보면 충분합니다.
3. **제외된 레이저 절 24개 표본 대조(선택).** 대상 모델이 정말 없는 절인지 확인합니다(`blocks_base_excluded.jsonl`의 reason "no target model").
4. **공용 파일 변경 결정.** 루트 `.gitignore`와 `eval/practice-questions.jsonl`을 이 브랜치에 둘지, 팀과 협의해 별도 PR로 낼지 정합니다.
5. ~~E축 기본값 확정~~ → e1 유지로 `stage1_summary.md`에 반영함.
6. **커밋.** 커밋하지 않은 `parse.py`·`table_samples.py`·`README.md` 변경을 검토하고 커밋합니다. `jb_questions.jsonl`을 Git에 올릴지도 정합니다. 질문은 공통 질문셋 그대로이고 answer_hint에는 짧은 수치만 들어 있지만, 현재는 `artifacts/*` 규칙으로 무시됩니다.

## 5. 다음 작업 제안

| 순서 | 제목 | 범위 | 실행 한도 |
|---|---|---|---|
| 1 | ~~작업 3 재실행~~ / ~~검색 지표 재측정~~ | 후속 조치로 완료(공통 질문셋 → `jb_questions.jsonl`, `compare_results.md`) | — |
| 2 | ~~1단계 결론 갱신~~ | 후속 조치로 완료(`stage1_summary.md` 갱신, 기본 옵션 변경 없음) | — |
| 3 | fitz 제거와 README 정리 | `parse.py:212`, `check_parse.py:81`을 pymupdf로 교체하고 a1·check 결과가 같은지 확인. README의 `check_final.txt` 예시를 실제 파일명과 맞춤 | 짧은 작업 |
| 4 | (2단계 연계) 긴 블록·표 청킹 시험 | 4,000자 초과 16블록과 사양·설정표를 행·소제목 단위로 나눔. 공통 질문셋 Hit@1을 쪽 기준선(0.444)과 비교하고, Q03·Q05·Q06 순위 변화를 확인. 3.8의 셀 누락 규칙 검토 | 긴 작업 |

## 부록: 검토 중 만든 파일 (`pipelines/jb/artifacts/review/`, Git 무시 대상)

- `run_timed.py`: parse.main을 시간 측정과 함께 실행합니다. `--out`이 review/ 아래가 아니면 거부합니다.
- `review_check.py` → `review_check.txt`: 환경·결정성·필드·태그·점검표·변형 수치를 확인합니다.
- `review_pdf.py` → `review_pdf.txt`: PDF 쪽 대조(그룹 분할, 괄호 조건, c3 상속, e2 중복, 임시 질문 근거)입니다.
- `sim_tag_review.py` → `tag_review_sim.csv`: 현재 코드로 점검표를 만들면 어떻게 나오는지 보는 시뮬레이션(36행)입니다.
- `scan_secrets.py`: 비밀값·절대 경로를 검색합니다.
- `find_gold.py`, `dump_pages.py`: 공통 질문셋의 gold 쪽 후보를 찾고 해당 쪽 원문을 확인합니다(후속 조치).
- 재실행 결과: `blocks_{base,default,c2,c3,a1,d1,e2}_rerun.jsonl`(+`_excluded`), `check_base_vs_c2.txt`, `compare_rerun_e.md`, `compare_all_variants_e_questions.md`
- 참고: 첫 e2 재실행은 제 래퍼에 `if __name__ == "__main__"` 가드가 없어 Windows 다중 프로세스 오류로 실패했습니다. 가드를 넣고 다시 실행해 성공했습니다(parse.py 문제 아님).
