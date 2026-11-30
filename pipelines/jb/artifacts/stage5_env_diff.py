"""Stage-5 WP8: which DEFAULTS keys the project .env switches change (no API call, no secret printed).

    .venv/Scripts/python.exe pipelines/jb/artifacts/stage5_env_diff.py
"""
import copy
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values  # noqa: E402

file_env = {k: v for k, v in dotenv_values(ROOT / ".env").items() if k.startswith("JB_")}
for name in file_env:                  # empty = unset for apply_env_switches; load_dotenv does not override
    os.environ[name] = ""

import pipelines.jb as jb  # noqa: E402

base = copy.deepcopy(jb.DEFAULTS)
probe = copy.deepcopy(base)
applied = jb.apply_env_switches(probe, environ=file_env)
print("switches set:", sorted(applied))
changed = 0
for key in sorted(set(base) | set(probe)):
    if base.get(key) != probe.get(key):
        changed += 1
        print(f"{key}: code {json.dumps(base.get(key), ensure_ascii=False)} -> env "
              f"{json.dumps(probe.get(key), ensure_ascii=False)}")
print("keys changed by .env:", changed)
