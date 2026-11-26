import os
from functools import lru_cache
from pathlib import Path


ENV_FILE = Path(__file__).with_name(".env")

# Every dhs setting, its default and the values it accepts (None: free text).
SETTINGS = {
    "DH_MODE": ("auto", {"auto", "official", "offline"}),
    "DH_QSG_MODE": ("steps", {"steps", "pages", "hybrid"}),
    "DH_MANUAL_TABLES": ("off", {"off", "on", "rows"}),
    "DH_SEARCH_SUPPLEMENT": ("off", {"off", "on"}),
    "DH_LLM_QUERY_REWRITE": ("off", {"off", "on"}),
    "DH_LLM_LOG": ("meta", {"off", "meta", "full"}),
    "DH_RULE_FIRST": ("off", {"off", "on"}),
    "DH_LEAN_PROMPT": ("off", {"off", "on"}),
    "DH_ANSWER_POLICY": ("v1", {"v1", "v2"}),  # v2: grounded negatives pass, partial answers, all sub-questions
    # Reserved for the 2026-11-26 workstreams (docs/2026-11-26-dhs-retrieval-token-workstreams.md);
    # each owner implements its behaviour. Until then the values are validated but unused.
    "DH_EVIDENCE_DEDUP": ("off", {"off", "on"}),  # B (implemented): drop row-summary lines already in grounding.rows
    "DH_EVIDENCE_RERANK": ("off", {"off", "on"}),  # C (implemented): other-line documents out, requested model branch whole
    "DH_INDEX_VERSION": ("v2", {"v2", "v3"}),  # E: v3 index with brochures
    "DH_EMBED_CACHE": ("off", {"off", "on"}),  # A2: query embedding and search cache for internal tests
    "DH_DATA_DIR": (None, None),
    "OPENAI_API_KEY": (None, None),
}
SECRETS = {"OPENAI_API_KEY"}


def env_file():
    """pipelines/dhs/.env, or the file named by DH_ENV_FILE in the shell (e.g. .env.eval)."""
    chosen = os.environ.get("DH_ENV_FILE")
    if not chosen:
        return ENV_FILE
    path = Path(chosen)
    if not path.is_absolute() and not path.exists():
        path = ENV_FILE.with_name(chosen)
    return path


@lru_cache(maxsize=4)
def file_settings(path):
    if not path.is_file():
        return {}

    from dotenv import dotenv_values

    return dotenv_values(path, encoding="utf-8-sig")


def setting_source(name):
    if name in os.environ:
        return "shell"
    if file_settings(env_file()).get(name) is not None:
        return env_file().name
    return "default"


def get_setting(name, default=None):
    if name in os.environ:
        return os.environ[name]

    value = file_settings(env_file()).get(name)
    return default if value is None else value


def validate_settings():
    """Fail before the first question instead of at the first call that reads a bad value."""
    chosen = os.environ.get("DH_ENV_FILE")
    errors = []
    if chosen and not env_file().is_file():
        errors.append(f"DH_ENV_FILE: {chosen} not found")
    for name, (default, allowed) in SETTINGS.items():
        value = get_setting(name, default)
        if allowed is not None and value not in allowed:
            errors.append(f"{name}={value!r} (allowed: {', '.join(sorted(allowed))})")
    if errors:
        raise ValueError("dhs settings: " + "; ".join(errors))


def effective_settings():
    """{name: value} with secrets reduced to whether they are set."""
    result = {}
    for name, (default, _) in SETTINGS.items():
        value = get_setting(name, default)
        result[name] = ("set" if value else "missing") if name in SECRETS else value
    return result


def settings_summary():
    parts = []
    for name, value in effective_settings().items():
        if value is None:
            continue
        source = setting_source(name)
        parts.append(f"{name}={value}" + ("" if source == "default" else f" ({source})"))
    return f"dhs settings [{env_file()}]: " + ", ".join(parts)
