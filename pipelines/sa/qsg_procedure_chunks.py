"""Build retrieval chunks from the visually verified QSG branch annotations.

This module is opt-in and does not modify the production page index.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import DATA_DIR, GUIDE_MODELS, QUICK_GUIDES
from .retrieval import bm25_ranking, bm25_weights, models_in, terms


DEFAULT_SPEC = Path(__file__).parent / "artifacts" / "qsg_verified_v2" / "review_spec.json"


def applicable_models(branch: dict) -> list[str]:
    """Return only model scopes positively supported by the reviewed QSG.

    Explicit branch headings are strongest.  A few source conditions also have
    an unambiguous document-level scope: guide-common instructions, MFC-only
    instructions, and the LCD DCP character-entry instruction.  Other broad
    labels such as "wireless model" remain unexpanded.
    """
    explicit = list(branch["explicit_models"])
    if explicit:
        return explicit
    guide_models = sorted(GUIDE_MODELS[branch["document_id"]])
    condition = branch["condition"]
    if condition == "가이드 공통 안내":
        return guide_models
    if "MFC 모델" in condition:
        return [model for model in guide_models if model.startswith("MFC-")]
    if "LCD DCP" in condition:
        return [model for model in guide_models if model.startswith("DCP-")]
    return []


def load_chunks(spec_path: Path = DEFAULT_SPEC) -> list[dict]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    for doc, expected in spec["documents"].items():
        if doc not in QUICK_GUIDES or QUICK_GUIDES[doc] != expected:
            raise ValueError(f"untrusted QSG in review spec: {doc}")
        if hashlib.sha256((DATA_DIR / f"{doc}.pdf").read_bytes()).hexdigest() != expected:
            raise ValueError(f"official QSG hash mismatch: {doc}")

    chunks = []
    seen = set()
    for branch in spec["branches"]:
        if branch["id"] in seen:
            raise ValueError(f"duplicate branch: {branch['id']}")
        seen.add(branch["id"])
        pages = sorted({span["pdf_page"] for span in branch["source_spans"]})
        source_ids = [source_id for span in branch["source_spans"] for source_id in span["source_ids"]]
        models = branch["explicit_models"]
        applies_to = applicable_models(branch)
        flows = [edge for edge in spec["flow_edges"]
                 if edge["document_id"] == branch["document_id"] and edge["from_step"] == branch["step"]]
        flow_text = " ".join(
            f"이동: {edge['condition']}이면 {edge['to_step']}단계. {edge['note']}" for edge in flows
        )
        if models:
            model_text = ", ".join(models)
        elif branch["condition"] == "가이드 공통 안내":
            model_text = "이 빠른 설정 가이드의 대상 모델 공통"
        elif "MFC 모델" in branch["condition"]:
            model_text = "이 빠른 설정 가이드의 MFC 대상 모델 공통"
        else:
            model_text = "원문 조건 유지; 모델 목록 자동 확장 안 함"
        text = "\n".join(filter(None, [
            f"문서: {branch['document_id']}",
            f"단계: {branch['step']} {branch['label']}",
            f"조건: {branch['condition']}",
            f"명시 모델: {model_text}",
            f"적용 모델(원문 조건과 가이드 대상 범위의 교집합): {', '.join(applies_to)}"
            if applies_to else "적용 모델 자동 확장 안 함",
            branch["verified_transcription"],
            flow_text,
            "주의: 명시 모델 목록에 없다는 사실만으로 미지원이라고 단정하지 않는다.",
        ]))
        chunks.append({
            "chunk_id": branch["id"], "document_id": branch["document_id"],
            "pdf_page": pages[0], "pdf_pages": pages, "step": branch["step"],
            "label": branch["label"], "condition": branch["condition"],
            "explicit_models": models, "applicable_models": applies_to,
            "scope_status": branch["scope_status"],
            "source_ids": source_ids, "text": text,
        })
    if len(chunks) != 37:
        raise ValueError(f"expected 37 verified QSG branches, got {len(chunks)}")
    return chunks


class ProcedureSearch:
    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self.postings = bm25_weights(chunks)
        self.page_models = [models_in(chunk["text"]) for chunk in chunks]

    def search(self, question: str, limit: int = 3) -> list[dict]:
        expanded = question
        if re.search(r"(?:네트워크|SSID).*키|키.*(?:문자|입력)", question, re.I):
            expanded += " SSID 네트워크 키 문자 선택 길게 반복 ▲ ▼"
        ranking = bm25_ranking(self.postings, terms(expanded))
        # Narrow, source-defined intents should not be diluted by neighboring
        # setup steps that happen to share the same models or page.
        if re.search(r"펌웨어\s*업데이트\s*알림", question, re.I):
            ranking = [i for i in ranking if re.search(
                r"펌웨어\s*(?:업데이트|정보).*(?:알림|화면)|업데이트\s*알림",
                self.chunks[i]["text"], re.I,
            )]
        elif re.search(r"네트워크\s*키.*(?:문자|버튼|누르)|(?:문자|버튼).*네트워크\s*키", question, re.I):
            ranking = [i for i in ranking if re.search(
                r"문자.*(?:길게|반복)|(?:길게|반복).*문자",
                self.chunks[i]["text"], re.I,
            )]
        query_models = models_in(question)
        if query_models:
            candidate_docs = {doc for doc, models in GUIDE_MODELS.items() if query_models.intersection(models)}
            if candidate_docs:
                ranking = [i for i in ranking if self.chunks[i]["document_id"] in candidate_docs]
            # An explicitly matching branch is strongest. A common branch is
            # still applicable; only an explicitly different-model branch is
            # demoted. This avoids treating absence from a model list as false.
            ranking = sorted(ranking, key=lambda i: (
                1 if self.chunks[i]["applicable_models"]
                and not query_models.intersection(self.chunks[i]["applicable_models"])
                else 1 if self.chunks[i]["explicit_models"]
                and not query_models.intersection(self.chunks[i]["explicit_models"])
                else 0
            ))
        return [self.chunks[index] for index in ranking[:limit]]
