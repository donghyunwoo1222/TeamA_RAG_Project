# jb 기본값 baseline v2 — expected-100 (2026-11-25)

- 명령: `stage4_eval.py --sets eval/expected/expected-100.jsonl --config exp_base --repeat 1` (코드·DEFAULTS 변경 없음)
- 채점 hint: `answer_hint` 뒤에 `| 항목: ask → hint / …`를 붙였습니다(items 있는 93문항). 채점 모델은 gpt-6-luna, 프롬프트는 j3입니다.
- 이번 측정은 `exp_base/run2`입니다. 실행이 두 번 끊겨 `.part`에서 이어 돌렸습니다(`eval/expected/resume_run.py`).
  같은 폴더의 run1은 오늘 14:52에 이전 실행에서 만든 것이며, 같은 hint로 다시 채점하면 Acc 0.865 / Ev@5 0.860 / 86.4점입니다(참고).

## 지표 (run2)

| Answer Accuracy | Evidence@5 | 추정 점수 (0.7·Acc + 0.3·Ev) | P50 | P95 | 입력 토큰/문항 | 출력 토큰/문항 | 비용/문항 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.895 | 0.871 | 88.8 | 6.7 s | 10.3 s | 9,488 | 256 | $0.00108 |

판정: correct 87 / partial 5 / wrong 8. 거절 혼동표: 답 있음·거절 1, 답 없음·응답 2, 답 없음·거절 5.

## 구조별 정답률 (correct 1, partial 0.5)

| 구조 | 문항 | correct | partial | wrong | 정답률 |
| --- | ---: | ---: | ---: | ---: | ---: |
| compound | 14 | 11 | 3 | 0 | 0.893 |
| conditional | 6 | 5 | 0 | 1 | 0.833 |
| false_premise | 4 | 3 | 0 | 1 | 0.750 |
| figure | 14 | 13 | 0 | 1 | 0.929 |
| hard_answerable | 6 | 6 | 0 | 0 | 1.000 |
| near_model | 8 | 7 | 1 | 0 | 0.938 |
| numeric | 8 | 8 | 0 | 0 | 1.000 |
| single | 7 | 6 | 0 | 1 | 0.857 |
| table_cell | 12 | 11 | 0 | 1 | 0.917 |
| two_models | 10 | 9 | 1 | 0 | 0.950 |
| unanswerable | 7 | 5 | 0 | 2 | 0.714 |
| undeterminable | 4 | 3 | 0 | 1 | 0.750 |

## 틀리거나 부분 정답인 문항

- EXP-001 (compound, partial): 최대 20개는 맞았으나 메뉴 경로 `팩스 > 그룹 설정`이 빠졌습니다.
- EXP-003 (compound, partial): TS-02일 때 확인할 라우터 거리·MAC 필터가 빠졌습니다.
- EXP-006 (compound, partial): 내선 전화로 받을 때 쓰는 코드 #51이 빠졌습니다.
- EXP-022 (two_models, partial): MFC-T930DW의 Progressive JPEG 미지원 예외가 빠졌습니다.
- EXP-032 (near_model, partial): 방향은 맞았으나 최대 20매가 빠졌습니다.
- EXP-036 (table_cell, wrong): 답이 있는 문항인데 거절했습니다(llm_no_answer).
- EXP-056 (conditional, wrong): DCP-T530DW는 Legal 원본을 복사할 수 없는데 가능하다고 답했습니다.
- EXP-062 (false_premise, wrong): HL-L2464DW에는 ADF가 없는데 있다고 단정했습니다.
- EXP-063 (undeterminable, wrong): 한국의 인박스 토너 페이지 수를 3,000으로 단정했습니다.
- EXP-079 (figure, wrong): '약 절반' 패턴 번호(3번)를 제시하지 않았습니다.
- EXP-087 (unanswerable, wrong): 답 없는 문항인데 답했습니다.
- EXP-088 (unanswerable, wrong): 답 없는 문항인데 답했습니다.
- EXP-098 (single, wrong): 문의 대상(네트워크 관리자·AP 제조사) 대신 재설정 방법을 안내했습니다.

run1과 판정이 달라진 문항은 14개입니다(EXP-001·006·020·022·032·042·057·062·064·065·066·079·086·089). 1회 측정값의 변동폭은 약 ±1.5점으로 봐야 합니다.
