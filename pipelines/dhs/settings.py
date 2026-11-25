import os
from functools import lru_cache
from pathlib import Path


ENV_FILE = Path(__file__).with_name(".env")


@lru_cache(maxsize=1)
def file_settings(path):
    if not path.is_file():
        return {}

    from dotenv import dotenv_values

    return dotenv_values(path, encoding="utf-8-sig")


def get_setting(name, default=None):
    if name in os.environ:
        return os.environ[name]

    value = file_settings(ENV_FILE).get(name)
    return default if value is None else value
