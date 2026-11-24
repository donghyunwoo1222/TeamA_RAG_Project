"""Regression tests for the SA Agent's response contract and retry budget."""

import asyncio
import json
import unittest
from time import monotonic
from unittest.mock import patch

import httpx

from . import answer, answer_from_results
from . import generation as api
from .rerank import select_pages
from .retrieval import page_sections


QUESTION = "테스트 질문"
PAGES = [{
    "document_id": "MAN-LASER-CVL2508", "pdf_page": 52, "text": "테스트 근거",
    "button_glyphs_fixed": True,
}]


def completion(reason="stop", *, content=None):
    if content is None:
        content = json.dumps({
            "answer": "테스트 답변입니다.",
            "abstained": False,
            "citation_ids": ["MAN-LASER-CVL2508#p52"],
        })
    return {
        "model": api.DEFAULT_MODEL,
        "usage": {"prompt_tokens": 310, "completion_tokens": 71},
        "choices": [{"finish_reason": reason, "message": {"content": content}}],
    }


class ResponseTest(unittest.TestCase):
    def test_cited_answer_reports_upstream_usage(self):
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=completion()) as request:
            result = answer_from_results(QUESTION, PAGES)
        self.assertEqual(result["evidence"], [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 52}])
        self.assertEqual(request.call_args.args[0]["model"], "gpt-6-luna")
        self.assertGreater(request.call_args.args[0]["max_completion_tokens"], 650)
        self.assertEqual(result["usage"], {
            "model": "gpt-6-luna", "input_tokens": 310, "output_tokens": 71, "total_tokens": 381,
            "embedding_model": "text-embedding-3-small", "cache_hit": False,
        })

    def test_multiple_child_ids_map_to_one_pdf_page(self):
        ids = ["MAN-LASER-CVL2508#p52/row", "MAN-LASER-CVL2508#p52/note"]
        chunks = [dict(PAGES[0], chunk_id=chunk_id) for chunk_id in ids]
        response = completion(content=json.dumps({
            "answer": "테스트 답변", "abstained": False, "citation_ids": ids,
        }))
        cited = []
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=response):
            result = answer_from_results(QUESTION, chunks, on_citations=cited.extend)
        self.assertEqual(cited, ids)
        self.assertEqual(result["retrieved_chunk_ids"], ids)
        self.assertEqual(result["evidence"], [{"document_id": "MAN-LASER-CVL2508", "pdf_page": 52}])

    def test_structured_child_maps_to_all_source_pages(self):
        chunk_id = "MAN-LASER-CVL2508#section-1/child-1"
        chunk = dict(PAGES[0], chunk_id=chunk_id, source_pages=[52, 53])
        response = completion(content=json.dumps({
            "answer": "두 쪽 답변", "abstained": False, "citation_ids": [chunk_id],
        }))
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=response):
            result = answer_from_results(QUESTION, [chunk])
        self.assertEqual(result["evidence"], [
            {"document_id": "MAN-LASER-CVL2508", "pdf_page": 52},
            {"document_id": "MAN-LASER-CVL2508", "pdf_page": 53},
        ])

    def test_unknown_child_id_is_rejected_even_if_page_matches(self):
        chunk = dict(PAGES[0], chunk_id="MAN-LASER-CVL2508#p52/actual")
        response = completion(content=json.dumps({
            "answer": "테스트 답변", "abstained": False, "citation_ids": ["MAN-LASER-CVL2508#p52/unknown"],
        }))
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=response):
            result = answer_from_results(QUESTION, [chunk])
        self.assertTrue(result["abstained"])
        self.assertEqual(result["evidence"], [])

    def test_truncated_json_returns_abstention_with_usage(self):
        truncated = completion("length", content='{"answer": "incomplete')
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=truncated):
            result = answer_from_results(QUESTION, PAGES)
        self.assertTrue(result["abstained"])
        self.assertEqual(result["answer"], api.LENGTH_MESSAGE)
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["usage"]["total_tokens"], 381)

    def test_no_search_results_skip_the_model(self):
        with patch.object(api, "request_completion") as request:
            result = answer_from_results(QUESTION, [])
        request.assert_not_called()
        self.assertTrue(result["abstained"])
        self.assertIs(type(result["abstained"]), bool)
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["usage"], api.response_usage(api.DEFAULT_MODEL, 0, 0))

    def test_model_refusal_is_returned_as_boolean_true_with_no_evidence(self):
        refused = completion(content=json.dumps({
            "answer": "검색된 설명서에서 답할 근거를 확인하지 못했습니다.",
            "abstained": True,
            "citation_ids": [],
        }))
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=refused):
            result = answer_from_results(QUESTION, PAGES)
        self.assertIs(result["abstained"], True)
        self.assertEqual(result["evidence"], [])

    def test_invalid_model_config_prevents_the_call(self):
        with patch.dict(api.os.environ, {"OPENAI_MODEL": "other-model"}, clear=True), \
             patch.object(api, "request_completion") as request:
            with self.assertRaisesRegex(ValueError, "OPENAI_MODEL must be gpt-6-luna"):
                answer_from_results(QUESTION, PAGES, model_override=api.DEFAULT_MODEL)
        request.assert_not_called()

    def test_missing_usage_is_not_reported_as_zero(self):
        incomplete = completion()
        del incomplete["usage"]
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", return_value=incomplete):
            with self.assertRaisesRegex(api.GenerationError, "did not report token usage"):
                answer_from_results(QUESTION, PAGES)


class RetrievalExperimentTest(unittest.TestCase):
    def test_breadcrumb_continues_within_document_until_new_heading(self):
        chunks = [
            {"document_id": "a", "text": "Home > 부록 > 사양\n표 제목"},
            {"document_id": "a", "text": "표 이어짐\nHome > 본문 예시"},
            {"document_id": "a", "text": "Home > 부록 > 비품"},
            {"document_id": "b", "text": "표지"},
        ]
        self.assertEqual(page_sections(chunks), [
            ("부록", "사양"), ("부록", "사양"), ("부록", "비품"), (),
        ])

    def test_rerank_usage_and_generation_usage_are_added(self):
        candidates = [dict(PAGES[0], pdf_page=number) for number in range(52, 58)]
        selection = completion(content='{"page_ids":[6,1,5,4,3]}')
        with patch(f"{answer.__module__}.search", return_value=candidates) as lookup, \
             patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", side_effect=[selection, completion()]) as calls:
            result = answer(QUESTION, retriever="bm25", spec_boost=False, llm_rerank=True)
        self.assertEqual(lookup.call_args.kwargs["limit"], 20)
        self.assertEqual(result["retrieved_chunk_ids"][0], "MAN-LASER-CVL2508#p57")
        self.assertEqual(result["usage"], api.response_usage(api.DEFAULT_MODEL, 620, 142))
        self.assertLess(calls.call_args_list[0].args[2], calls.call_args_list[1].args[2])

    def test_bad_selection_falls_back_and_still_records_usage(self):
        candidates = [dict(PAGES[0], pdf_page=number) for number in range(52, 58)]
        selection = completion(content='{"page_ids":[6,6,1,2,3]}')
        with patch.object(api, "local_settings", return_value={"OPENAI_API_KEY": "mock-key"}), \
             patch.object(api, "request_completion", side_effect=[selection, completion()]):
            with patch(f"{answer.__module__}.search", return_value=candidates):
                result = answer(QUESTION, retriever="bm25", spec_boost=False, llm_rerank=True)
        self.assertEqual(result["retrieved_chunk_ids"][0], "MAN-LASER-CVL2508#p52")
        self.assertEqual(result["usage"]["total_tokens"], 762)

    def test_too_little_time_for_rerank_keeps_lexical_order(self):
        candidates = [dict(PAGES[0], pdf_page=number) for number in range(52, 58)]
        with patch.object(api, "request_completion") as request:
            pages, status = select_pages(QUESTION, candidates, deadline=monotonic() + 10)
        request.assert_not_called()
        self.assertEqual(pages, candidates[:5])
        self.assertTrue(status.startswith("fallback"))


class RetryTest(unittest.IsolatedAsyncioTestCase):
    async def send(self, handler, timeout=1):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch.object(api.httpx, "AsyncClient", return_value=client):
            return await api.request_completion({}, "mock-key", monotonic() + timeout)

    async def test_transient_failures_retry_once(self):
        for first_failure in (429, 502, "timeout"):
            with self.subTest(first_failure=first_failure):
                attempts = []

                async def respond(request):
                    attempts.append(request.url)
                    if len(attempts) > 1:
                        return httpx.Response(200, json=completion())
                    if first_failure == "timeout":
                        raise httpx.ReadTimeout("mock timeout")
                    return httpx.Response(first_failure)

                with patch.object(api, "RETRY_DELAY", 0):
                    result = await self.send(respond)
                self.assertEqual(result["model"], api.DEFAULT_MODEL)
                self.assertEqual(len(attempts), 2)

    async def test_one_retry_limit_and_permanent_error(self):
        for status, expected in ((429, 2), (503, 2), (401, 1)):
            with self.subTest(status=status):
                attempts = []

                async def respond(request):
                    attempts.append(request.url)
                    return httpx.Response(status)

                with patch.object(api, "RETRY_DELAY", 0):
                    with self.assertRaisesRegex(api.GenerationError, f"HTTP {status}"):
                        await self.send(respond)
                self.assertEqual(len(attempts), expected)

    async def test_slow_response_obeys_remaining_budget(self):
        attempts = []

        async def respond(request):
            attempts.append(request.url)
            await asyncio.sleep(1)

        started = monotonic()
        with patch.object(api, "ATTEMPT_TIMEOUT", 0.03), patch.object(api, "RETRY_DELAY", 0):
            with self.assertRaisesRegex(api.GenerationError, "timed out"):
                await self.send(respond, timeout=0.12)
        self.assertEqual(len(attempts), 2)
        self.assertLess(monotonic() - started, 0.5)

    async def test_expired_request_budget_does_not_start_another_call(self):
        attempts = []

        async def respond(request):
            attempts.append(request.url)
            await asyncio.sleep(1)

        with self.assertRaisesRegex(api.GenerationError, "timed out"):
            await self.send(respond, timeout=0.03)
        self.assertEqual(len(attempts), 1)
