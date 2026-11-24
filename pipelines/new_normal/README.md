# new_normal (sa + dhs 라우팅)

질문마다 sa와 dhs 중 하나를 골라 답합니다. 두 파이프라인의 코드는 바꾸지 않고 `answer()`만 불러 씁니다.

| 질문 | 답하는 파이프라인 | 근거 (2회 평균 추정 점수) |
| --- | --- | --- |
| 빠른 설정 가이드(QSG) 질문 | dhs | QSG 10문항: dhs 96.5, sa 83.0 |
| 그 밖의 설명서 질문 | sa | DEV 10문항: sa 96.5, dhs 78.5 / D1 30문항: sa 98.3, dhs 94.8 |

점수는 [eval/2026-11-24-answer-key-review-3pipelines-run2.md](../../eval/2026-11-24-answer-key-review-3pipelines-run2.md)에 있습니다.

## QSG 질문을 가르는 규칙

다음 중 하나면 dhs로 보내고, 아니면 sa로 보냅니다.

1. 질문에 첫 설치·초기 설정 표현이 있음 (`QSG_KEYWORDS`: 빠른 설정 가이드, 처음 설치·설정, 보호 테이프, 잉크 탱크 채우기, 전화선, 인쇄 정렬, 간편 설정, 펌웨어 업데이트 알림, 화면·LCD 언어, 수동 무선 설정 등)
2. sa의 BM25(로컬 색인, API 호출 없음) 1위 문서가 `QSG-INKJET-CVT830` 또는 `QSG-LASER-CVL2480`

v2 정답 키 50문항에서는 QSG 10문항을 모두 dhs로, 나머지 40문항을 모두 sa로 보냈습니다. 두 파이프라인 모두 4개 문서를 다 색인하므로, 잘못 보내도 답은 나옵니다.

고른 파이프라인에서 오류가 나면 다른 파이프라인이 답합니다. 응답은 고른 파이프라인의 응답을 그대로 돌려주고, 어느 쪽으로 보냈는지는 `data/.logs/new_normal/route.jsonl`에만 남깁니다.

## 준비

- `data/`에 PDF 4개: `MAN-INKJET-CVT830.pdf`, `MAN-LASER-CVL2508.pdf`, `QSG-INKJET-CVT830.pdf`, `QSG-LASER-CVL2480.pdf`
- `pipelines/sa/.env`: sa 설정과 키 (sa README)
- 루트 `.env`의 `OPENAI_API_KEY`: dhs는 `.env` 파일을 읽지 않으므로 new_normal이 셸에 키가 없을 때 루트 `.env`에서 넣어 줍니다
- 패키지: sa와 dhs의 requirements

## 설정 (환경 변수가 있으면 그 값을 씀)

| 이름 | 기본값 | 뜻 |
| --- | --- | --- |
| `NEW_NORMAL_ROUTE` | `auto` | `sa` 또는 `dhs`로 두면 모든 질문을 한쪽으로 보냄 |
| `DH_MODE` | `official` | dhs README 평가 구성 |
| `DH_QSG_MODE` | `hybrid` | 〃 |
| `DH_MANUAL_TABLES` | `rows` | 〃 |
| `DH_SEARCH_SUPPLEMENT` | `off` | 〃 |
| `SA_DATASET_VERSION` | `v2` (고정) | QSG 문서는 sa v2 색인에만 있음 |

## 실행

저장소 루트에서 실행합니다.

```powershell
.\.venv\Scripts\python.exe main.py --pipeline new_normal --build
.\.venv\Scripts\python.exe main.py --pipeline new_normal --question "HL-L2464DW 설치 시 보호 테이프 외에 분리할 부품 색상은?"
.\.venv\Scripts\python.exe main.py --pipeline new_normal --serve --host 0.0.0.0 --port 8001
```

`--build`는 sa v2 색인(BM25, API 없음)과 dhs 색인(official 벡터는 기존 캐시 재사용)을 차례로 만듭니다.

## 주의

- 라우팅 키워드는 공개 문항 26개(v2 키 QSG 10, `qsg_eval` 16)를 보고 정했습니다. 비공개 문항에서는 다르게 갈릴 수 있습니다.
- 한 프로세스에서 sa와 dhs를 함께 불러오므로, 서버 시작 시 두 색인을 모두 읽습니다.
