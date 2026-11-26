import os
import unittest
from unittest.mock import patch

from pipelines import dhs
from pipelines.dhs import manual_facts, manual_rows, official


DRAFT = {"answer": "", "evidence": [], "abstained": True}
ROW = {"core": [], "scope": [], "notes": {}, "models": ["MFC-L2885DW"]}


def page(document="MAN-LASER-CVL2508", number=188, text="차단 목록에 번호 등록\n본문"):
    return {"document_id": document, "pdf_page": number, "text": text}


def grounding(rows=None, pages=()):
    return {"requested_models": ["MFC-L2885DW"], "unknown_models": [], "rows": rows or {},
            "source_models": {f"{p['document_id']}#p{p['pdf_page']}": ["MFC-L2885DW"] for p in pages}}


class LeanPromptTest(unittest.TestCase):
    def build(self, lean, rows=None, pages=None):
        pages = pages or [page()]
        with patch.dict(os.environ, {"DH_LEAN_PROMPT": lean}):
            return official.answer_input("MFC-L2885DW 차단 목록 최대 개수?", pages, DRAFT, grounding(rows, pages))

    def test_off_keeps_full_rules_and_schema(self):
        _, _, schema, instructions = self.build("off")
        self.assertIn("row_claims", schema["properties"])
        self.assertEqual(instructions, official.grounding_rules())
        self.assertIn("빠른 설정 가이드", instructions)

    def test_on_drops_row_and_qsg_rules_when_unused(self):
        _, _, schema, instructions = self.build("on")
        self.assertNotIn("row_claims", schema["properties"])
        self.assertNotIn("row_claims", instructions)
        self.assertNotIn("빠른 설정 가이드", instructions)
        self.assertIn("limitation", schema["properties"])
        self.assertIn("limitation", instructions)

    def test_on_keeps_rules_that_apply(self):
        _, _, schema, instructions = self.build("on", rows={"r1": ROW})
        self.assertIn("row_claims", schema["properties"])
        self.assertIn("grounding.rows의 복원 행", instructions)
        # QSG rules follow the pages actually sent, not every retrieved page.
        with patch.dict(os.environ, {"DH_LEAN_PROMPT": "on"}):
            sent = {"pages": {"QSG-LASER-CVL2480#p3": "단계", "MAN-LASER-CVL2508#p1": "본문"}}
            self.assertEqual(official.prompt_rules(sent, grounding()), (False, True))
        self.assertIn("빠른 설정 가이드", official.grounding_rules(False, True))

    def test_citations_resolve_without_row_claims(self):
        output = {"answer": "최대 100개", "abstained": False, "citations": ["MAN-LASER-CVL2508#p188"],
                  "limitation": None}
        cited = official.resolve_grounded_citations(output, grounding(pages=[page()]))
        self.assertEqual(cited, ["MAN-LASER-CVL2508#p188"])

    def test_compound_shares_rules_needed_by_any_item(self):
        captured = {}

        def fake_request(client, request, schema, instructions, *, kind="answer"):
            captured.update(schema=schema, instructions=instructions)
            empty = {"answer": "", "abstained": True, "citations": [], "limitation": None}
            return {key: dict(empty) for key in schema["properties"]}, None

        requests = [("항목 1", [page()], DRAFT, grounding({"r1": ROW}, [page()])),
                    ("항목 2", [page(number=189)], DRAFT, grounding(None, [page(number=189)]))]
        with patch.dict(os.environ, {"DH_LEAN_PROMPT": "on"}), \
                patch.object(official, "request_answer", fake_request), \
                patch.object(official, "usage", lambda response, model: {}):
            official.generate_compound(None, "원래 질문", requests, "emb")
        self.assertIn("grounding.rows의 복원 행", captured["instructions"])
        self.assertIn("row_claims", captured["schema"]["properties"]["item_1"]["properties"])
        self.assertNotIn("row_claims", captured["schema"]["properties"]["item_2"]["properties"])


class RuleFirstTest(unittest.TestCase):
    QUESTION = "MFC-L2885DW 메모리 용량은?"
    SPEC = {"answer": "128 MB입니다.", "evidence": [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 626}],
            "abstained": False}

    def run_answer(self, mode):
        calls = []

        def fake_generate(*args, **kwargs):
            calls.append(args)
            return {"answer": "LLM", "evidence": [], "abstained": False, "retrieved_chunk_ids": ["MAN#p1"],
                    "usage": {"input_tokens": 3000, "output_tokens": 90}}

        none = lambda *args, **kwargs: None  # noqa: E731
        patches = [
            patch.dict(os.environ, {"DH_RULE_FIRST": mode, "DH_LLM_LOG": "off"}),
            patch.object(dhs, "official_mode", lambda: True),
            patch.object(dhs, "manual_table_mode", lambda: "rows"),
            patch.object(dhs, "openai_client", lambda: object()),
            patch.object(dhs, "compound_items", lambda question: ()),
            patch.object(dhs, "hybrid_search", lambda question, client: ([page(number=626)], "text-embedding-3-small")),
            patch.object(dhs, "extracted_answer", lambda question, results: DRAFT),
            patch.object(dhs, "read_row_index", lambda: {"chunks": []}),
            patch.object(dhs, "phone_scope_answer", none),
            patch.object(dhs, "generate", fake_generate),
            patch.object(manual_rows, "generation_grounding", lambda *args, **kwargs: grounding()),
            patch.object(manual_rows, "capacity_answer", lambda question, grounding: dict(self.SPEC)),
        ]
        for name in ("paper_weight_answer", "feed_slot_answer", "legal_copy_answer", "adf_loading_answer",
                     "missing_requested_fact", "repair_manual_feed_jam", "grounded_fact",
                     "regional_starter_yield", "scoped_feature", "wlan_icon_status", "manual_procedure"):
            patches.append(patch.object(manual_facts, name, none))
        for name in ("fax_group_menu_and_count_answer", "fax_group_table_answer", "address_book_length_answer"):
            patches.append(patch.object(manual_rows, name, none))
        for item in patches:
            item.start()
        try:
            return dhs.answer(self.QUESTION), calls
        finally:
            for item in reversed(patches):
                item.stop()

    def test_on_skips_generation_when_a_rule_answers(self):
        result, calls = self.run_answer("on")
        self.assertEqual(calls, [])
        self.assertEqual(result["answer"], self.SPEC["answer"])
        self.assertEqual(result["evidence"], self.SPEC["evidence"])
        self.assertTrue(result["usage"]["llm_skipped"])
        # Official API v2: usage.model is always the official model; no generation call -> 0 tokens.
        usage = result["usage"]
        self.assertEqual(usage["model"], "gpt-6-luna")
        self.assertEqual(usage["embedding_model"], "text-embedding-3-small")
        self.assertEqual((usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]), (0, 0, 0))
        self.assertIs(usage["cache_hit"], False)
        self.assertEqual(result["retrieved_chunk_ids"], ["MAN-LASER-CVL2508#p626"])

    def test_off_calls_generation_and_rule_still_wins(self):
        result, calls = self.run_answer("off")
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["answer"], self.SPEC["answer"])
        self.assertEqual(result["usage"]["input_tokens"], 3000)


if __name__ == "__main__":
    unittest.main()
