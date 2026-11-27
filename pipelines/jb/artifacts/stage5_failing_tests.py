"""Stage-5 WP8: list failing tests.test_jb cases with their first error line (compact output).

    .venv/Scripts/python.exe pipelines/jb/artifacts/stage5_failing_tests.py
"""
import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

suite = unittest.defaultTestLoader.loadTestsFromName("tests.test_jb")
result = unittest.TestResult()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    suite.run(result)
print(f"ran {result.testsRun}, failures {len(result.failures)}, errors {len(result.errors)}")
for test, trace in result.failures + result.errors:
    lines = [ln for ln in trace.strip().splitlines() if ln.strip()]
    where = next((ln.strip() for ln in reversed(lines) if 'test_jb.py", line' in ln), "")
    print(f"- {test.id().split('.', 2)[-1]} | {where.split(', in ')[0].split('line ')[-1]} | {lines[-1][:160]}")
