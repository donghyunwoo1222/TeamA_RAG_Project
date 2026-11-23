"""jb model catalog: pipelines/jb/models.json read, checked and interpreted in one place.

Design: docs/jb-qsg-chunking-strategy.md 7.1 (catalog) and 7.3 (question-side model resolution).
parse.py, retrieve.py (and later qsg.py) call this module; nothing else reads models.json.

- load_catalog()                 checked, cached catalog {code: attributes} in file order
- targets(doc_id), out_of_scope(doc_id)
                                 in-scope / out-of-scope model tuples of a manual (parse.DOCUMENTS order)
- resolve_codes(text)            model codes and variant spellings in a question -> (in scope, out of scope, unknown)
- hint_signals(text)             weak signals (ink/toner/fax/touch screen); Step Q6, not implemented
- models_for_condition(...)      class wording ("MFC 모델의 경우") -> model set; WP6, not implemented

Variant spellings (resolve_codes): hyphen or space between prefix and body optional (DCPT830DW,
DCP T830DW), any letter case, prefix omitted (T830DW, L2885DW), trailing "DW" omitted (MFC-L2885,
T830). A variant counts only when it names exactly one catalog model; otherwise the written code is
"unknown". A written prefix must match (DCP-L2885DW is unknown, not MFC-L2885DW).
"""

import json
import re
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().with_name("models.json")

FAMILIES = ("inkjet", "laser")
DISPLAYS = (None, "touch", "lcd")
REQUIRED = ("family", "in_scope", "manual", "fax", "display", "wired_lan", "wireless")
OPTIONAL = ("note",)
CODE = re.compile(r"^(DCP|MFC|HL)-[A-Z][0-9]{3,5}[A-Z]*$")

# A model-like token in free text: optional prefix (+ optional hyphen/space), then a body such as
# T830DW / L2885 / L2880DWXL. Not glued to other ASCII letters or digits (Korean particles are fine).
TOKEN = re.compile(r"(?<![A-Za-z0-9])(?:(DCP|MFC|HL)[ \-]?)?([A-Z][0-9]{3,5}[A-Z]*)(?![A-Za-z0-9])",
                   re.ASCII | re.I)


class CatalogError(ValueError):
    pass


def _no_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise CatalogError(f"duplicate key {key!r} in {CATALOG_PATH.name}")
        seen[key] = value
    return seen


def check_catalog(models):
    """Raise CatalogError on a missing/unknown key, an unknown attribute value or a bad code."""
    if not isinstance(models, dict) or not models:
        raise CatalogError("catalog 'models' must be a non-empty object")
    for code, attrs in models.items():
        if not CODE.match(code):
            raise CatalogError(f"{code}: not a model code")
        missing = [k for k in REQUIRED if k not in attrs]
        extra = [k for k in attrs if k not in REQUIRED + OPTIONAL]
        if missing or extra:
            raise CatalogError(f"{code}: missing {missing}, unknown {extra}")
        if attrs["family"] not in FAMILIES:
            raise CatalogError(f"{code}: family {attrs['family']!r}")
        if attrs["display"] not in DISPLAYS:
            raise CatalogError(f"{code}: display {attrs['display']!r}")
        for key in ("in_scope", "fax"):
            if not isinstance(attrs[key], bool):
                raise CatalogError(f"{code}: {key} must be true/false")
        for key in ("wired_lan", "wireless"):
            if attrs[key] is not None and not isinstance(attrs[key], bool):
                raise CatalogError(f"{code}: {key} must be true/false/null")
        if attrs["manual"] is not None and not isinstance(attrs["manual"], str):
            raise CatalogError(f"{code}: manual must be a string or null")
        if attrs["in_scope"] and attrs["manual"] is None:
            raise CatalogError(f"{code}: in-scope model without a manual")
    return models


@lru_cache(maxsize=1)
def load_catalog():
    """Return {code: attributes} in file order (checked once, then cached)."""
    with CATALOG_PATH.open(encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=_no_duplicates)
    return check_catalog(data.get("models"))


def manuals():
    """Manual ids in catalog order."""
    return tuple(dict.fromkeys(a["manual"] for a in load_catalog().values() if a["manual"]))


def _select(doc_id, in_scope):
    return tuple(code for code, a in load_catalog().items()
                 if a["in_scope"] is in_scope and a["manual"] is not None
                 and (doc_id is None or a["manual"] == doc_id))


def targets(doc_id=None):
    """In-scope models of manual `doc_id` (all manuals when None), in catalog order."""
    return _select(doc_id, True)


def out_of_scope(doc_id=None):
    """Out-of-scope models listed in manual `doc_id` (all manuals when None), in catalog order.
    Models without a manual (QSG only) are out of scope too but belong to no manual; see
    resolve_codes for the full out-of-scope set."""
    return _select(doc_id, False)


def _key(text):
    return re.sub(r"[ \-]", "", text).upper()


@lru_cache(maxsize=1)
def _variant_maps():
    """({key with prefix: {codes}}, {key without prefix: {codes}}) over the whole catalog."""
    with_prefix, without_prefix = {}, {}
    for code in load_catalog():
        prefix, body = code.split("-", 1)
        bodies = [body] + ([body[:-2]] if body.endswith("DW") else [])
        for b in bodies:
            with_prefix.setdefault(prefix + b, set()).add(code)
            without_prefix.setdefault(b, set()).add(code)
    return with_prefix, without_prefix


def resolve_code(prefix, body):
    """Canonical catalog code for one written token, or None (unknown or ambiguous)."""
    with_prefix, without_prefix = _variant_maps()
    catalog = load_catalog()
    body = body.upper()
    if prefix:
        prefix = prefix.upper()
        exact = f"{prefix}-{body}"
        if exact in catalog:
            return exact
        found = with_prefix.get(prefix + body, set())
    else:
        found = without_prefix.get(body, set())
        exact = [c for c in found if c.split("-", 1)[1] == body]
        if len(exact) == 1:  # full body written (T830DW) beats a shortened match of another model
            return exact[0]
    return next(iter(found)) if len(found) == 1 else None


def resolve_codes(text):
    """Return (in_scope, out_of_scope, unknown) sets of model codes written in `text`.

    in_scope / out_of_scope hold canonical catalog codes. unknown holds prefixed codes (DCP/MFC/HL)
    that name no catalog model or more than one; prefix-less tokens that resolve to nothing are
    not model codes and are dropped.
    """
    catalog = load_catalog()
    inside, outside, unknown = set(), set(), set()
    for match in TOKEN.finditer(text or ""):
        prefix, body = match.group(1), match.group(2)
        code = resolve_code(prefix, body)
        if code is None:
            if prefix:
                unknown.add(f"{prefix.upper()}-{body.upper()}")
            continue
        (inside if catalog[code]["in_scope"] else outside).add(code)
    return inside, outside, unknown


def hint_signals(text):
    """Weak signals in a question ("잉크·토너·팩스·터치스크린") as {family, fax, display}, used as
    ranking weights only, never as a filter (Step Q6 / WP2)."""
    raise NotImplementedError("hint_signals: planned for WP2/Step Q6")


def models_for_condition(condition_text, doc_models):
    """Turn class wording such as "MFC 모델의 경우" into the subset of `doc_models` it names, using
    catalog attributes; unknown wording raises (WP6, qsg.py)."""
    raise NotImplementedError("models_for_condition: planned for WP6")
