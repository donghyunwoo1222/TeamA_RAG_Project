# 예상 질문 근거 쪽 후보 (Step 1)

2026-11-25 · `eval/expected/pool_scan.py`(쪽별 신호) → `build_pool.py`(후보·검증·배정) · 결과 `pool.jsonl`

- 후보 164개(거절 검색어가 설명서에 있어 제외 2개), 이 중 우선 후보(priority 1) 100개 = 1절 목표 문항 수와 같은 구성. 나머지는 예비.
- 검증: anchor·쪽 오류 0건, 경고 0건, 두 Step에 걸친 쪽 0개.
- 각 후보의 `note`는 물을 수 있는 사실 요지, `avoid`는 공개·비공개 질문이 이미 물은 사실(같은 쪽을 쓸 때 피할 것), `used_overlap`은 같은 쪽을 쓴 기존 질문 id입니다. 질문 문장은 Step 2·3·4에서 작업자가 직접 씁니다.

## 1. 구조별 후보 수

| 구조 | 세부 | 목표 | 후보(유효) | 우선 | 예비 | 1.5배 충족 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| compound | diff | 15 | 26 | 15 | 11 | |
| compound | three | 3 | 5 | 3 | 2 | |
| compound | same | 4 | 6 | 4 | 2 | |
| **compound 합계** | | **22** | **37** | | | 예 (1.68배) |
| two_models | diff | 12 | 19 | 12 | 7 | |
| two_models | only | 6 | 8 | 6 | 2 | |
| **two_models 합계** | | **18** | **27** | | | 예 (1.50배) |
| conditional | - | 10 | 17 | 10 | 7 | |
| **conditional 합계** | | **10** | **17** | | | 예 (1.70배) |
| false_premise | - | 8 | 13 | 8 | 5 | |
| **false_premise 합계** | | **8** | **13** | | | 예 (1.62배) |
| hard_answerable | - | 7 | 12 | 7 | 5 | |
| **hard_answerable 합계** | | **7** | **12** | | | 예 (1.71배) |
| undeterminable | - | 5 | 8 | 5 | 3 | |
| **undeterminable 합계** | | **5** | **8** | | | 예 (1.60배) |
| unanswerable | external | 3 | 5 | 3 | 2 | |
| unanswerable | price_as | 3 | 5 | 3 | 2 | |
| unanswerable | cert | 2 | 4 | 2 | 2 | |
| unanswerable | elsewhere | 2 | 4 | 2 | 2 | |
| **unanswerable 합계** | | **10** | **18** | | | 예 (1.80배) |
| single | procedure | 5 | 7 | 5 | 2 | |
| single | condition | 4 | 6 | 4 | 2 | |
| single | troubleshoot | 4 | 6 | 4 | 2 | |
| single | setting | 3 | 5 | 3 | 2 | |
| single | screen | 2 | 3 | 2 | 1 | |
| single | spec | 2 | 3 | 2 | 1 | |
| **single 합계** | | **20** | **30** | | | 예 (1.50배) |

조건부의 세부 유형(우선 후보): country 5, paper_size 1, footnote 2, page_split 1, paper_weight 1

## 2. Step별 배정

| Step | 구조 | 목표 문항 | 후보 | 우선 | 배정 쪽 수 |
| --- | --- | ---: | ---: | ---: | ---: |
| 2 | compound, two_models | 40 | 64 | 40 | 68 |
| 3 | conditional, false_premise, undeterminable, hard_answerable | 30 | 50 | 30 | 42 |
| 4 | single, unanswerable | 30 | 48 | 30 | 24 |

같은 쪽이 두 Step에 가지 않도록 문서 쪽 단위로 나눴습니다(아래 `pool.jsonl`의 `step`). 주요 공유 쪽 배분:
- 잉크젯 사양: p.460·461 → Step 2(두 모델·복합), p.456~459 → Step 3(쪽 넘는 표·각주), p.462~464 → Step 4(단일·다른 곳 안내 거절)
- 레이저 사양: p.623·624·626·627·628 → Step 2, p.622·625·630·631 → Step 3(국가 행·평량 각주·확정 불가), p.629·632 → Step 4
- QSG: 레이저 p.2·잉크젯 p.5·p.7 → Step 2, 레이저 p.1·잉크젯 p.1·p.2 → Step 3, 잉크젯 p.3·p.4·p.6 → Step 4

- Step 2 쪽: `MAN-INKJET-CVT830` 26, 51, 99, 146, 157, 166, 195, 201, 259, 260, 267, 269, 368, 379, 397, 401, 405, 413, 418, 420, 421, 422, 426, 460, 461; `MAN-LASER-CVL2508` 55, 77, 79, 135, 143, 145, 172, 175, 178, 194, 199, 204, 206, 212, 223, 227, 241, 298, 299, 300, 510, 513, 515, 528, 534, 536, 537, 540, 541, 543, 544, 548, 553, 555, 557, 623, 624, 626, 627, 628; `QSG-INKJET-CVT830` 5, 7; `QSG-LASER-CVL2480` 2
- Step 3 쪽: `MAN-INKJET-CVT830` 44, 47, 60, 61, 64, 66, 97, 100, 277, 372, 387, 394, 408, 456, 457, 458, 459; `MAN-LASER-CVL2508` 16, 21, 36, 39, 41, 44, 46, 52, 54, 64, 99, 154, 182, 187, 416, 499, 520, 529, 622, 625, 630, 631; `QSG-INKJET-CVT830` 1, 2; `QSG-LASER-CVL2480` 1
- Step 4 쪽: `MAN-INKJET-CVT830` 170, 177, 181, 211, 298, 342, 363, 462, 463, 464; `MAN-LASER-CVL2508` 442, 443, 465, 466, 472, 475, 480, 483, 484, 629, 632; `QSG-INKJET-CVT830` 3, 4, 6

## 3. 분포 예상 (우선 후보 100개 기준)

### 모델 등장 횟수 (목표 8~14회)

| 모델 | 횟수 | Step 2 | Step 3 | Step 4 | 목표 안 |
| --- | ---: | ---: | ---: | ---: | --- |
| DCP-T530DW | 13 | 6 | 4 | 3 | 예 |
| DCP-T730DW | 11 | 6 | 2 | 3 | 예 |
| DCP-T830DW | 9 | 5 | 1 | 3 | 예 |
| DCP-T835DW | 12 | 3 | 3 | 6 | 예 |
| MFC-T930DW | 14 | 8 | 2 | 4 | 예 |
| HL-L2464DW | 14 | 7 | 5 | 2 | 예 |
| DCP-L2605DW | 8 | 3 | 3 | 2 | 예 |
| DCP-L2640DW | 10 | 4 | 4 | 2 | 예 |
| MFC-L2805DW | 13 | 8 | 3 | 2 | 예 |
| MFC-L2885DW | 14 | 8 | 3 | 3 | 예 |

### 문서 (목표: 설명서 75 — 잉크젯·레이저 반씩, QSG 25 — 반씩)

| 문서 | 우선 후보 | Step 2 | Step 3 | Step 4 |
| --- | ---: | ---: | ---: | ---: |
| (거절: 문서 없음) | 8 | 0 | 0 | 8 |
| MAN-INKJET-CVT830 | 34 | 17 | 8 | 9 |
| MAN-LASER-CVL2508 | 37 | 15 | 16 | 6 |
| QSG-INKJET-CVT830 | 15 | 4 | 4 | 7 |
| QSG-LASER-CVL2480 | 6 | 4 | 2 | 0 |

거절 10문항은 근거 문서가 없으므로, 질문의 모델 계열(잉크젯/레이저)로 설명서 몫에 넣어 계산하면 아래와 같습니다.

| 구분 | 수 | 목표 |
| --- | ---: | ---: |
| 설명서-잉크젯 | 37 | 37~38 |
| 설명서-레이저 | 42 | 37~38 |
| QSG-잉크젯 | 15 | 12~13 |
| QSG-레이저 | 6 | 12~13 |

### 근거 형태 (목표: 표 행·각주·쪽 넘는 표·여러 쪽 합계 50% 이상)

| 근거 형태 | 수 |
| --- | ---: |
| table_row | 27 |
| footnote | 7 |
| page_split | 1 |
| multi_page | 26 |
| body | 29 |
| none | 10 |

답할 수 있는 우선 후보 90개 중 본문 외 형태 61개(68%), 100문항 전체 기준 61%.

### 정보 유형 (한 유형 25% 이하)

| 정보 유형 | 수 |
| --- | ---: |
| 설치(QSG) | 21 |
| 기능 유무·지원 모델 | 14 |
| 동작 조건·결과·제약 | 12 |
| 문제 해결 | 9 |
| 사양 수치 | 8 |
| 소모품·수명 | 8 |
| 설정값·범위·기본값 | 7 |
| 절차 순서 | 6 |
| 메뉴 경로 | 3 |
| 화면·표시등 상태 | 2 |

두 모델 비교 우선 18개의 조합: 잉크젯끼리 7, 레이저끼리 8, 섞음 3

## 4. 거절 후보 검색어와 설명서 전체 검색 결과

설명서 2개 + QSG 2개 전체 텍스트(pymupdf, 공백 정규화)에서 대소문자 무시로 검색. 영문 4자 이하 약어는 단어 경계로 확인.

| id | 유형 | 모델 | 묻는 것 | 검색어(건수) | 결과 |
| --- | --- | --- | --- | --- | --- |
| P-UN01 | external | MFC-L2885DW | Teams 채팅 파일 바로 인쇄 연동 | Teams(0), 팀즈(0) | 0건 — 유지 |
| P-UN02 | external | DCP-T730DW | 카카오톡 사진 바로 인쇄 | 카카오(0), KakaoTalk(0), 카톡(0) | 0건 — 유지 |
| P-UN03 | external | HL-L2464DW | 아이폰 Siri·단축어 음성 인쇄 | Siri(0), 시리(0), 단축어(0) | 0건 — 유지 |
| P-UN04 | external | DCP-T835DW | 삼성 SmartThings 연동 | SmartThings(0), 스마트싱스(0) | 0건 — 유지 |
| P-UN05 | external | DCP-L2640DW | Linux(Ubuntu) 드라이버 | Linux(0), Ubuntu(0), CUPS(0), 리눅스(0) | 0건 — 유지 |
| P-UN19 | external | MFC-T930DW | Chromebook 인쇄 — 레이저 사양(p.629)엔 Chrome OS가 있어 잉크젯만 후보 | Chromebook(0), 크롬북(0), Chrome OS(1), ChromeOS(0) | 있음 — 제외 {'Chrome OS': ['MAN-LASER-CVL2508:629']} |
| P-UN06 | price_as | DCP-L2605DW | 국내 출시일 | 출시(0), 발매(0) | 0건 — 유지 |
| P-UN07 | price_as | MFC-T930DW | 무상 보증 기간 | 보증 기간(0), 보증기간(0), 무상 수리(0), 무상수리(0) | 0건 — 유지 |
| P-UN08 | price_as | DCP-T830DW | 잉크병 판매 가격 | 가격(0), 판매가(0) | 0건 — 유지 |
| P-UN09 | price_as | MFC-L2805DW | 렌탈·임대 요금 | 렌탈(0), 임대(0), 대여(0) | 0건 — 유지 |
| P-UN10 | price_as | DCP-T530DW | 출장 수리비 | 출장(0), 방문 수리(0), A/S(0) | 0건 — 유지 |
| P-UN11 | cert | DCP-L2640DW | KC 전파인증 번호 | KC(0), 전파인증(0), 적합성평가(0) | 0건 — 유지 |
| P-UN12 | cert | MFC-L2805DW | EPEAT 등급 | EPEAT(0) | 0건 — 유지 |
| P-UN13 | cert | DCP-T835DW | 환경표지 인증 | 환경표지(0), 환경마크(0), 녹색인증(0) | 0건 — 유지 |
| P-UN14 | cert | HL-L2464DW | TCO Certified 인증 | TCO(0) | 0건 — 유지 |
| P-UN20 | cert | DCP-T730DW | ENERGY STAR 인증 — 레이저 p.624 각주에 시험 방법으로 1건 있음(제외 예상) | ENERGY STAR(1), 에너지스타(0) | 있음 — 제외 {'ENERGY STAR': ['MAN-LASER-CVL2508:624']} |
| P-UN15 | elsewhere | MFC-T930DW | 분당 인쇄 속도 → 설명서는 '현지 Brother 웹 사이트 참조'만 안내(p.462) | (안내 쪽 확인) | 안내 쪽: MAN-INKJET-CVT830 p.462 |
| P-UN16 | elsewhere | DCP-T835DW | 지원 최신 OS(목록 밖 macOS 버전) → support.brother.com/os 안내만(p.463) | (안내 쪽 확인) | 안내 쪽: MAN-INKJET-CVT830 p.463 |
| P-UN17 | elsewhere | DCP-L2605DW | 최신 드라이버 버전 → support.brother.com/downloads 안내만(p.629) | (안내 쪽 확인) | 안내 쪽: MAN-LASER-CVL2508 p.629 |
| P-UN18 | elsewhere | HL-L2464DW | 현지 Brother 사무소 연락처 → www.brother.com 안내만(p.632) | (안내 쪽 확인) | 안내 쪽: MAN-LASER-CVL2508 p.632 |

이미 쓴 거절 주제(겹침 피함): 한국 판매 가격(MFC-L2885DW, Q10), A/S 운영 시간(DEV-09), 누적 판매량(DEV-10), Linux CUPS(T830, DHS-28), 스마트 스피커(L2885, DHS-29), Chromebook(HL-L2464DW, DHS-30), 에너지소비효율 등급(T930, DHS-31).
참고: 레이저 설명서 p.629 컴퓨터 요구 사항에 `Chrome OS`(인쇄·스캔)가 있어 레이저 Chromebook 질문은 거절 대상이 아닐 수 있습니다.

## 5. 공개·비공개 질문과 겹쳐서 뺀 쪽

수집 대상: `dev-questions.jsonl`, `practice-questions.jsonl`(gold 없음 → 질문 사실을 PDF에서 검색해 쪽 지정), `brother10-public-v2-answer-key-review.jsonl`, `2026-11-23-day1-baseline.jsonl`(gold 비어 있음 → `2026-11-24-answer-key-review-4systems.jsonl`의 gold 사용), `dhs-portal-answer-check-2026-11-24.md`(DHS 칸 근거 쪽과 판정에 적힌 정답 쪽). 결과 `used_pages.json`.

### 5-1. 후보에서 뺀 쪽 (48쪽)

| 문서 | 쪽 | 기존 질문 id |
| --- | ---: | --- |
| MAN-INKJET-CVT830 | 19 | Q01 |
| MAN-INKJET-CVT830 | 34 | DHS-15 |
| MAN-INKJET-CVT830 | 48 | Q03 |
| MAN-INKJET-CVT830 | 55 | DHS-18, DHS-24 |
| MAN-INKJET-CVT830 | 67 | DHS-3 |
| MAN-INKJET-CVT830 | 98 | D1-27 |
| MAN-INKJET-CVT830 | 101 | DHS-14 |
| MAN-INKJET-CVT830 | 155 | DHS-19, DHS-23 |
| MAN-INKJET-CVT830 | 156 | DHS-19 |
| MAN-INKJET-CVT830 | 184 | DHS-21 |
| MAN-INKJET-CVT830 | 212 | DHS-27 |
| MAN-INKJET-CVT830 | 258 | DHS-17 |
| MAN-INKJET-CVT830 | 264 | Q04 |
| MAN-INKJET-CVT830 | 300 | Q03 |
| MAN-INKJET-CVT830 | 301 | Q03 |
| MAN-INKJET-CVT830 | 306 | Q03 |
| MAN-INKJET-CVT830 | 317 | Q03 |
| MAN-INKJET-CVT830 | 321 | Q03 |
| MAN-INKJET-CVT830 | 324 | Q03 |
| MAN-INKJET-CVT830 | 335 | Q03 |
| MAN-INKJET-CVT830 | 345 | Q01 |
| MAN-INKJET-CVT830 | 416 | DHS-27 |
| MAN-INKJET-CVT830 | 417 | DHS-10, DHS-27 |
| MAN-INKJET-CVT830 | 425 | Q01 |
| MAN-INKJET-CVT830 | 440 | Q01 |
| MAN-LASER-CVL2508 | 90 | Q08 |
| MAN-LASER-CVL2508 | 92 | Q08 |
| MAN-LASER-CVL2508 | 94 | Q08 |
| MAN-LASER-CVL2508 | 96 | Q08 |
| MAN-LASER-CVL2508 | 98 | Q08 |
| MAN-LASER-CVL2508 | 132 | D1-17 |
| MAN-LASER-CVL2508 | 136 | Q08 |
| MAN-LASER-CVL2508 | 157 | D1-02 |
| MAN-LASER-CVL2508 | 160 | Q08 |
| MAN-LASER-CVL2508 | 161 | DHS-26, DHS-7 |
| MAN-LASER-CVL2508 | 174 | DHS-11 |
| MAN-LASER-CVL2508 | 218 | D1-23 |
| MAN-LASER-CVL2508 | 405 | DHS-9 |
| MAN-LASER-CVL2508 | 446 | Q07 |
| MAN-LASER-CVL2508 | 450 | Q07 |
| MAN-LASER-CVL2508 | 505 | DHS-16, DHS-26 |
| MAN-LASER-CVL2508 | 506 | DHS-16 |
| MAN-LASER-CVL2508 | 509 | Q07 |
| MAN-LASER-CVL2508 | 514 | D1-12, Q07 |
| MAN-LASER-CVL2508 | 521 | DHS-6 |
| MAN-LASER-CVL2508 | 542 | DHS-12, DHS-5 |
| MAN-LASER-CVL2508 | 552 | DHS-13 |
| MAN-LASER-CVL2508 | 559 | Q05 |

### 5-2. 같은 쪽이지만 다른 모델·다른 항목으로만 쓰는 쪽 (31쪽)

사양 표·QSG처럼 한 쪽에 여러 사실이 있는 쪽은 뺄 수 없어 남겼습니다. 후보의 `avoid`에 피할 사실을 적었습니다.

| 문서 | 쪽 | 기존 질문 id | 이 쪽을 쓰는 후보 |
| --- | ---: | --- | --- |
| MAN-INKJET-CVT830 | 61 | D1-05, D1-14, D1-22 | P-KD06, P-KD14 |
| MAN-INKJET-CVT830 | 64 | D1-11 | P-FP01 |
| MAN-INKJET-CVT830 | 413 | D1-01 | P-CP07, P-CT3, P-TM14 |
| MAN-INKJET-CVT830 | 456 | D1-26, D1-29, DEV-01, DHS-1 | P-KD08 |
| MAN-INKJET-CVT830 | 458 | D1-07 | P-KD09 |
| MAN-INKJET-CVT830 | 459 | D1-05, D1-07, D1-11, D1-14, Q02 | P-KD08 |
| MAN-INKJET-CVT830 | 460 | D1-05, D1-09, DHS-4 | P-CP05, P-CP19, P-TO02 |
| MAN-INKJET-CVT830 | 461 | D1-27 | P-TO01, P-TO03 |
| MAN-INKJET-CVT830 | 462 | D1-21, Q09 | P-SG10, P-UN15 |
| MAN-INKJET-CVT830 | 464 | DHS-2 | P-SG09, P-SG32 |
| MAN-LASER-CVL2508 | 52 | D1-08, D1-28, DHS-25, DHS-8, Q06 | P-FP04 |
| MAN-LASER-CVL2508 | 64 | DHS-22, DHS-9 | P-FP11 |
| MAN-LASER-CVL2508 | 135 | Q08 | P-CP16 |
| MAN-LASER-CVL2508 | 443 | Q07 | P-SG21 |
| MAN-LASER-CVL2508 | 515 | Q07 | P-CP01, P-CT1, P-TM10 |
| MAN-LASER-CVL2508 | 534 | D1-13 | P-TM14 |
| MAN-LASER-CVL2508 | 622 | D1-06, DEV-02, DEV-03, DEV-05 | P-KD01 |
| MAN-LASER-CVL2508 | 623 | D1-06, DEV-07 | P-TM05, P-TM06 |
| MAN-LASER-CVL2508 | 624 | D1-04, DEV-04 | P-TM07 |
| MAN-LASER-CVL2508 | 625 | D1-08, D1-30, DEV-08 | P-KD10, P-KD11, P-FP05, P-FP08 |
| MAN-LASER-CVL2508 | 626 | D1-02, D1-17, D1-23, D1-25, D1-30 | P-CP04, P-CP16, P-CT5, P-TO06 |
| MAN-LASER-CVL2508 | 627 | D1-16, D1-17, D1-19, D1-20, DEV-06, DHS-20, Q05 | P-TM08, P-TO05 |
| MAN-LASER-CVL2508 | 630 | D1-15 | P-KD02, P-KD04, P-KD05, P-UD01, P-UD02, P-UD03, P-UD04, P-UD05, P-UD06, P-UD07 |
| MAN-LASER-CVL2508 | 631 | D1-12 | P-KD03, P-UD07 |
| QSG-INKJET-CVT830 | 2 | NEW-QSG-01 | P-FP07 |
| QSG-INKJET-CVT830 | 3 | NEW-QSG-05 | P-SG01, P-SG02, P-SG07 |
| QSG-INKJET-CVT830 | 4 | NEW-QSG-02 | P-SG03, P-SG04, P-SG29 |
| QSG-INKJET-CVT830 | 5 | NEW-QSG-03, NEW-QSG-04 | P-CP14, P-CP26 |
| QSG-INKJET-CVT830 | 6 | NEW-QSG-03 | P-SG05, P-SG06 |
| QSG-LASER-CVL2480 | 1 | NEW-QSG-06 | P-HA13, P-HA12 |
| QSG-LASER-CVL2480 | 2 | DHS-20, NEW-QSG-07, NEW-QSG-08, NEW-QSG-09, NEW-QSG-10 | P-CP12, P-CP25, P-CT4, P-TM18 |

## 6. 한계와 Step 2·3·4 작업자 메모

- **QSG 몫 미달**: 우선 후보의 QSG는 잉크젯 15 + 레이저 6 = 21개로 목표 25(반씩)에 4개 모자랍니다. QSG 레이저는 2쪽뿐이고 대부분의 항목을 NEW-QSG-06~10·DHS-20이 이미 물어, 남은 항목(다른 모델의 LCD 무선·언어 경로, 기본 암호 위치, 실패 시 재시작, USB 케이블, 용지 채움 한계)만 썼습니다. 또 쪽 단위 Step 배타 규칙 때문에 QSG 9쪽이 세 Step에 3쪽씩 나뉘어 Step 4에는 QSG 레이저 쪽이 없습니다. Step 5에서 문서 분포를 '설명서 79 · QSG 21'로 기록하거나, QSG 잉크젯 예비 후보(P-SG07 등)를 우선으로 올려 맞추는 것을 권합니다.
- 확정 불가 후보는 레이저 p.630(인박스·표준 토너 국가 행)에 몰려 있습니다. 설명서에서 '국가 제외 행 + 다른 모델만 있는 국가 행' 구조는 이 표가 사실상 유일합니다.
- 두 모델 비교 '한 모델만 해당' 후보는 설명서가 미지원을 직접 말하지 않는 경우가 많습니다(관련 모델·괄호 목록에서 빠짐). 정답은 '목록에 없음'으로 씁니다.
- `models`는 질문에 넣을 모델입니다. 공통 절차 쪽(모델명이 텍스트에 없는 쪽)은 경고로 표시했으며, 이런 쪽은 질문 모델이 그 절차의 적용 대상인지 분기·관련 모델 줄로 다시 확인하세요.
- anchor는 후보 확인용 문자열이며 Step 2·3·4에서 항목별 anchor를 다시 정합니다.

