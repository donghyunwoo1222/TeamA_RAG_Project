# sa 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개는 [팀 README](../../README.md)에 나온 위치에 둡니다. 팀 연습 질문은 저장소의 `eval/practice-questions.jsonl`을 사용합니다.

답변을 생성하려면 수업에서 허용한 OpenAI API 키를 환경 변수 `OPENAI_API_KEY`에 설정하거나, 이 폴더의 `.env.example`을 `.env`로 복사해 값을 넣습니다. 기본 생성 모델은 `gpt-6-luna`입니다. `SA_OPENAI_MODEL`로 구조화된 JSON 응답을 지원하는 다른 OpenAI 모델을 지정할 수 있습니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/sa/requirements.txt
& $ragPython main.py --pipeline sa --build
& $ragPython main.py --pipeline sa --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline sa --eval eval/practice-questions.jsonl
```

- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- 기본 검색은 PDF 페이지 단위 BM25입니다. 질문의 모델명이 본문에 적힌 페이지를 우선합니다. 기존 TF-IDF를 사용하려면 `.env` 또는 환경 변수에 `SA_RETRIEVER=tfidf`를 설정하세요. 환경 변수가 `.env` 설정에 우선합니다.
- 답변 생성에는 질문과 상위 5개 청크를 전송하므로, 외부 모델에 설명서 일부를 보낼 수 있는 수업 정책과 자료 이용 조건을 먼저 확인하세요. `artifacts/answer_key.md`는 로컬 평가용입니다.
- 생성 모델이 선택한 청크 ID를 실제 검색 결과와 대조해 문서 ID와 PDF 기준 페이지를 반환합니다. 근거가 부족하거나 인용 ID를 확인할 수 없으면 `abstained: true`와 빈 `evidence`를 반환합니다. 키 누락이나 API 오류는 실행 오류로 표시됩니다.
- PDF의 버튼 전용 글꼴에서 ▲·▼·▶를 복원합니다. 기존 인덱스는 검색 결과에 깨진 글자가 의심되는 경우 해당 PDF 페이지를 다시 읽습니다. 인덱스를 새로 빌드하면 이 보정이 색인 텍스트에 반영됩니다.
- 검색 인덱스는 `data/.indexes/sa/`에 저장됩니다. 로컬 실험 결과는 `pipelines/sa/artifacts/`에 두세요.
- 기준 실행을 완료한 뒤 `python -m pipelines.sa.baseline --retriever bm25`로 BM25 답변을 평가합니다. 이미 저장한 실행을 다시 채점할 때는 `--score-only`를 추가하세요.
