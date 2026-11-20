# jb 파이프라인

명령은 저장소 루트에서 실행합니다. 공식 설명서 두 개는 [팀 README](../../README.md)에 나온 위치에 둡니다. 팀 연습 질문은 저장소의 `eval/practice-questions.jsonl`을 사용합니다.

```powershell
python -m venv .venv
$ragPython = '.\.venv\Scripts\python.exe'
& $ragPython -m pip install -r pipelines/jb/requirements.txt
& $ragPython main.py --pipeline jb --build
& $ragPython main.py --pipeline jb --question 'DCP-T530DW에서 저소음 모드는 어떻게 켜나요?'
& $ragPython main.py --pipeline jb --eval eval/practice-questions.jsonl
```

- `__init__.py`에서 파싱, 검색, 답변을 변경하세요. 공용 실행기는 `build_index(data_dir)`와 `answer(question)`을 호출합니다.
- 공용 패키지에 더 필요한 패키지는 이 폴더의 `requirements.txt`에 추가하세요.
- Q01은 키 없이 실행됩니다. API를 추가할 때는 `.env.example`을 같은 폴더의 `.env`로 복사하고 필요한 키만 입력하세요. 파이프라인에서 해당 파일을 읽는 코드를 추가하면 됩니다.
- 검색 인덱스는 `data/.indexes/jb/`에 저장됩니다. 로컬 실험 결과는 이 폴더의 `artifacts/`에 두세요.
