"""jb stage 4 Step 4: same-question cache (question embedding + whole answer), both off by default.

The official evaluation forbids sharing state between questions; only a cache of the SAME question is
allowed. So every key starts with the normalised question text and nothing else about the question:
no similarity lookup, no partial match, no reuse of another question's ranking or answer.

normalize(question)   NFKC applied to full-width / half-width forms only (U+3000, U+FF01-U+FFEF), every
                      whitespace run -> one space, strip. Case, punctuation, word order and wording are kept,
                      so "용지 걸림" and "용지가 걸림" are two keys.

Kinds (jb.DEFAULTS["cache"], read at call time):
    query_embedding   key (normalised question, embedding model, index_run_id) -> float32 vector
    answer            key (normalised question, index_run_id, prompt version + prompt hash, config hash)
                      -> the whole response dict (answer, evidence, abstained, retrieved_chunk_ids, usage)

Every key field is also stored in the entry and compared on read, so a hash collision or a hand-copied
file can never return another question's value. Entries live in data/.cache/jb/<kind>/<sha[:2]>/<sha>.json
(ignored by Git); the submission index folder data/.indexes/jb/ is never written. Writes go to a temp file
and are swapped in; a read or write error is a miss, never a failed answer.

Invalidation is by key: a rebuilt index (new index_run_id), another embedding model, another prompt
(version label or text) or any change of DEFAULTS / the answer-side constants (config_hash) gives new keys,
so old entries are simply never read again. Delete data/.cache/jb/ to reclaim space.
"""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / ".cache" / "jb"
FORMAT = 1
KINDS = ("answer", "query_embedding")

# Usage returned on an answer-cache hit.
#   "zero"      docs/official-submission.md section 5 (default): usage.cache_hit=true and tokens 0, because a
#               hit makes no LLM or embedding call. The original call's usage stays in the log.
#   "original"  the usage of the call that produced the cached answer, usage.cache_hit=true (kept for
#               comparison; reports tokens that were not spent on this request).
# With the answer cache on, a miss sends usage.cache_hit=false.
HIT_USAGE = "zero"

_WIDTH_FORMS = re.compile(r"[　！-￯]")
_SPACES = re.compile(r"\s+")


def normalize(question):
    """Normalised question text (see module doc). Only width and whitespace are touched."""
    text = _WIDTH_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m[0]), question or "")
    return _SPACES.sub(" ", text).strip()


def enabled(defaults, kind):
    return bool((defaults.get("cache") or {}).get(kind, False))


def _digest(fields):
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def config_hash(defaults, constants=None):
    """Hash of DEFAULTS (the "cache" switches themselves excluded) and the answer-side module constants."""
    payload = {"defaults": {k: v for k, v in defaults.items() if k not in ("cache", "llm_log")}, "constants": constants or {}}
    return _digest(json.loads(json.dumps(payload, sort_keys=True, default=str)))[:16]


def prompt_id(version, system_prompt):
    """Prompt version label + hash of the rendered system prompt (an edited prompt text is a new key)."""
    return f"{version}:{hashlib.sha256(system_prompt.encode('utf-8')).hexdigest()[:12]}"


def embedding_key(question, model, index_run_id):
    return {"kind": "query_embedding", "question": normalize(question), "embedding_model": model,
            "index_run_id": index_run_id, "format": FORMAT}


def answer_key(question, index_run_id, prompt, config):
    return {"kind": "answer", "question": normalize(question), "index_run_id": index_run_id,
            "prompt": prompt, "config": config, "format": FORMAT}


def _path(key, root=None):
    sha = _digest(key)
    return Path(root or CACHE_DIR) / key["kind"] / sha[:2] / f"{sha}.json"


def get(key, root=None):
    """Stored value for `key`, or None (missing, unreadable, or stored under different key fields)."""
    path = _path(key, root)
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict) or entry.get("key") != key:
        return None
    return entry


def put(key, value, root=None, **extra):
    """Store `value` under `key` (temp file + swap). Returns True when written; errors are swallowed."""
    path = _path(key, root)
    entry = {"key": key, "value": value, "stored_at": datetime.now().isoformat(timespec="seconds"), **extra}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".tmp-",
                                         suffix=".json", delete=False) as stream:
            json.dump(entry, stream, ensure_ascii=False)
            pending = stream.name
        os.replace(pending, path)
        return True
    except OSError:
        return False


def get_embedding(question, model, index_run_id, root=None):
    import numpy as np

    entry = get(embedding_key(question, model, index_run_id), root)
    if entry is None or not isinstance(entry.get("value"), list):
        return None
    return np.asarray(entry["value"], dtype=np.float32)


def put_embedding(question, model, index_run_id, vector, root=None):
    import numpy as np

    values = np.asarray(vector, dtype=np.float32).tolist()
    return put(embedding_key(question, model, index_run_id), values, root)
