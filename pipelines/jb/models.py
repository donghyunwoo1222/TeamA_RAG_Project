"""jb model catalog: pipelines/jb/models.json read, checked and interpreted in one place.

Design: docs/jb-qsg-chunking-strategy.md 7.1 (catalog) and 7.3 (question-side model resolution).
parse.py, retrieve.py (and later qsg.py) call this module; nothing else reads models.json.

- load_catalog()                 checked, cached catalog {code: attributes} in file order
- targets(doc_id), out_of_scope(doc_id)
                                 in-scope / out-of-scope model tuples of a manual (parse.DOCUMENTS order)
- resolve_codes(text)            model codes and variant spellings in a question -> (in scope, out of scope, unknown)
- hint_signals(text)             weak signals (ink/toner/fax/touch screen); Step Q6, not implemented
- models_for_condition(...)      class wording ("MFC 모델의 경우") -> model subset (strategy 7.2)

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
DISPLAYS = (None, "touch", "lcd", "none")
REQUIRED = ("family", "in_scope", "manual", "fax", "display", "wired_lan", "wireless")
OPTIONAL = ("note", "source", "brochure")    # brochure: BRO-* document id of a brochure-only model
SOURCED = ("display", "wired_lan", "wireless")  # Step Q3: filled from the manual, source page required

# Class wording in the laser QSG (strategy 7.2) -> test on catalog attributes. Longest label first so
# "LCD DCP 모델" is not read as "LCD 모델".
CONDITIONS = (
    ("유선 네트워크", ("wired_lan",), lambda code, a: a["wired_lan"]),
    ("터치스크린", ("display",), lambda code, a: a["display"] == "touch"),
    ("LCD DCP", ("display",), lambda code, a: a["display"] == "lcd" and code.startswith("DCP-")),
    ("LCD", ("display",), lambda code, a: a["display"] == "lcd"),
    ("MFC", ("fax",), lambda code, a: a["fax"]),
    ("무선", ("wireless",), lambda code, a: a["wireless"]),
)
CONDITION = re.compile(r"(?<![0-9A-Za-z가-힣])(" + "|".join(re.escape(label) for label, _, _ in CONDITIONS)
                       + r") 모델")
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
        if attrs["fax"] is not code.startswith("MFC-"):
            raise CatalogError(f"{code}: fax must be true exactly for MFC models")
        if "brochure" in attrs and not (isinstance(attrs["brochure"], str) and attrs["brochure"].startswith("BRO-")):
            raise CatalogError(f"{code}: brochure must be a BRO-* document id")
        if "note" in attrs and not isinstance(attrs["note"], str):
            raise CatalogError(f"{code}: note must be a string")
        _check_source(code, attrs)
    return models


def _check_source(code, attrs):
    """Step Q3 range check: every non-null display/wired_lan/wireless value names its manual page;
    a source entry needs a non-null value and must point at the model's own manual."""
    source = attrs.get("source", {})
    if not isinstance(source, dict):
        raise CatalogError(f"{code}: source must be an object")
    unknown = [k for k in source if k not in SOURCED]
    if unknown:
        raise CatalogError(f"{code}: source for unknown attributes {unknown}")
    for key in SOURCED:
        ref = source.get(key)
        if attrs[key] is None:
            if ref is not None:
                raise CatalogError(f"{code}: source for {key} but the value is null")
            continue
        if ref is None:
            raise CatalogError(f"{code}: {key} has a value but no source page")
        if not isinstance(ref, dict) or set(ref) != {"document_id", "pdf_page"}:
            raise CatalogError(f"{code}: source.{key} must be {{document_id, pdf_page}}")
        if ref["document_id"] != attrs["manual"]:
            raise CatalogError(f"{code}: source.{key} document {ref['document_id']!r} is not its manual")
        page = ref["pdf_page"]
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            raise CatalogError(f"{code}: source.{key}.pdf_page must be a positive integer")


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


class ConditionError(ValueError):
    pass


def models_for_condition(condition_text, doc_models):
    """Turn class wording such as "MFC 모델의 경우" into the subset of `doc_models` it names, using
    catalog attributes (strategy 7.2). Returns a tuple in `doc_models` order.

    Out-of-scope models are kept (qsg.py drops them). Raises ConditionError when the text holds no
    known label or two different labels, when a model is not in the catalog, or when a model's
    attribute needed for the decision is null (no manual evidence)."""
    labels = {m.group(1) for m in CONDITION.finditer(condition_text or "")}
    if len(labels) != 1:
        raise ConditionError(f"class wording not understood: {condition_text!r} (labels {sorted(labels)})")
    label = labels.pop()
    _, needed, test = next(c for c in CONDITIONS if c[0] == label)
    catalog = load_catalog()
    chosen = []
    for code in doc_models:
        if code not in catalog:
            raise ConditionError(f"{code}: not in the model catalog")
        attrs = catalog[code]
        missing = [key for key in needed if attrs[key] is None]
        if missing:
            raise ConditionError(f"{code}: {missing} unknown (null), cannot decide {label!r} 모델")
        if test(code, attrs):
            chosen.append(code)
    return tuple(chosen)
