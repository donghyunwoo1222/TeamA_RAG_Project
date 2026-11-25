# Brother RAG E (dhs)

평가한 E를 `--pipeline dhs`로 선택합니다. 기존 파이프라인과 인덱스는 각자의 실행 경로를 사용합니다. E는 사양표 행 근거와 값 검증에 검색어 확장, 복합 질문의 항목별 검색, 사양 부록 검색을 추가합니다. 추가 검색은 TF-IDF를 사용합니다.

저장소 루트에서 실행합니다. `data/` 또는 `DH_DATA_DIR`에 일반 설명서 `MAN-INKJET-CVT830.pdf`, `MAN-LASER-CVL2508.pdf`와 빠른 설정 가이드 `QSG-INKJET-CVT830.pdf`, `QSG-LASER-CVL2480.pdf`를 둡니다.

DHS는 `pipelines/dhs/.env`에서 설정을 읽습니다. 파일이 없다면 `.env.example`을 복사하고 공식 실행에 필요한 `OPENAI_API_KEY`를 설정합니다. 셸이나 배포 환경에 지정한 값이 파일보다 우선합니다. 파일을 수정한 뒤에는 실행 중인 DHS 프로세스를 다시 시작하세요.

```powershell
python -m pip install -r pipelines/dhs/requirements.txt
python main.py --pipeline dhs --build
python main.py --pipeline dhs --serve --host 0.0.0.0 --port 8001
```

빌드는 PDF의 SHA-256을 확인합니다. 인덱스는 데이터 디렉터리의 `.indexes/dhs/`에 생성합니다. 공식 페이지 벡터가 없으면 빌드할 때 API 호출이 필요합니다. 서버는 `GET /health`와 `POST /agent/invoke`를 제공합니다. 이 버전은 `brother-v2.manual-rows.v4.json.gz`를 읽으므로 기존 설치는 인덱스를 다시 빌드합니다.

예상 질문 49문항 비교를 재현할 때는 `DH_MODE=official`, `DH_QSG_MODE=hybrid`, `DH_MANUAL_TABLES=rows`, `DH_SEARCH_SUPPLEMENT=on`을 사용합니다. `.env.example`의 추가 검색 값은 `off`입니다.

## LLM 검색어 확장

`pipelines/dhs/.env.example`을 같은 폴더의 `.env`로 복사한 뒤, 공식 모드에서 단일 질문에 적용하려면 다음처럼 설정합니다.

```dotenv
DH_LLM_QUERY_REWRITE=on
```

기본값은 `off`입니다. 값을 바꾼 뒤 DHS를 다시 시작하세요. 같은 이름의 셸 환경 변수가 있으면 그 값이 우선합니다.

기존 후보를 구한 뒤 `gpt-6-luna`가 짧은 검색 구절을 하나 제안합니다. 원문에 붙여 키워드 검색을 한 번 더 하고, 제안이 원문 PDF 텍스트에 있는 적용 모델의 새 페이지를 최대 두 개 추가합니다. 원문 질문을 답변 모델에 그대로 전달합니다. 제안이 비어 있거나 호출이 실패하면 기존 검색 결과로 답합니다. 기존 인덱스를 재사용합니다.

옵션을 켜면 해당 질문에 생성 호출이 최대 한 번 추가됩니다. 리라이팅 호출의 타임아웃은 5초입니다. 추가 임베딩은 없고, 응답의 `usage`는 답변 생성 호출만 집계합니다. 복합 질문과 오프라인 모드는 기존 실행 경로를 사용합니다. 옵션을 끄려면 `.env`에서 `DH_LLM_QUERY_REWRITE=off`로 설정합니다.

## 평가 범위

E는 기존 50문항에서 엄격 기준 42/50 및 44/50, 별도 20문항에서 13/20을 기록했습니다. 별도 20문항을 원문으로 대조한 답변 정확도는 12/15이며, 보류 정확도는 2/5입니다. 이 평가에서 근거 없이 미지원을 단정한 응답이 세 건 있었습니다.
