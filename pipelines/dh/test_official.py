import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pipelines import dh
from pipelines.dh import official


class OfficialAnswerTest(unittest.TestCase):
    def test_optional_supplement_adds_fax_stamp_evidence_within_original_budget(self):
        doc = "MAN-INKJET-CVT830"
        chunks = [{"document_id": doc, "pdf_page": page, "text": "일반 안내"} for page in range(1, 10)]
        chunks[-1]["text"] = (
            "Home > 팩스 수신 스탬프 설정\n관련 모델: MFC-T930DW\n"
            "각 수신 팩스 페이지의 상단에 수신 날짜 및 시간을 인쇄하도록 설정합니다."
        )
        index = {
            "chunks": chunks, "idf": {}, "embedding_model": official.EMBEDDING_MODEL,
            "vectors": [[1.0]] * 8 + [[0.0]],
        }
        question = "MFC-T930DW에서 받은 팩스에 수신 시각을 찍으면 어디에 나오나요?"
        with (
            patch.dict("os.environ", {"DH_SEARCH_SUPPLEMENT": "off"}) as env,
            patch.object(dh, "read_index", return_value=index),
            patch.object(dh, "lexical_ranking", side_effect=lambda _, __, limit: list(range(9))[:limit]),
            patch.object(dh, "embed", return_value=(official.EMBEDDING_MODEL, [[1.0]])) as embed,
        ):
            off, _ = dh.hybrid_search(question, Mock())
            env["DH_SEARCH_SUPPLEMENT"] = "on"
            on, _ = dh.hybrid_search(question, Mock())
        self.assertEqual([p["pdf_page"] for p in off], list(range(1, 9)))
        self.assertEqual(len(on), len(off))
        self.assertEqual(on[0]["pdf_page"], 9)
        self.assertEqual([c.args[1] for c in embed.call_args_list], [[question], [question]])

    def test_hybrid_search_follows_direct_reference_outside_ranked_candidates(self):
        doc = "MAN-INKJET-CVT830"
        chunks = [
            {"document_id": doc, "pdf_page": page, "text": "일반 안내"}
            for page in range(1, 10)
        ]
        chunks[0]["text"] = "세부 내용은 uu 설치 사양\nuu  관련 정보: 정비"
        chunks.extend([
            {"document_id": "MAN-LASER-CVL2508", "pdf_page": 10, "text": "설치 사양\n다른 모델의 규격"},
            {"document_id": doc, "pdf_page": 11, "text": "설치 사양\n높이 제한은 40 mm입니다."},
            {"document_id": doc, "pdf_page": 12, "text": "관련 정보: 정비\n정비 안내"},
        ])
        index = {
            "chunks": chunks,
            "idf": {},
            "postings": {},
            "embedding_model": official.EMBEDDING_MODEL,
            "vectors": [[1.0, 0.0]] * 9 + [[0.0, 1.0]] * 3,
        }
        with (
            patch.object(dh, "read_index", return_value=index),
            patch.object(dh, "embed", return_value=(official.EMBEDDING_MODEL, [[1.0, 0.0]])),
        ):
            results, model = dh.hybrid_search("높이 제한은 얼마인가요?", Mock())

        self.assertEqual(model, official.EMBEDDING_MODEL)
        self.assertEqual([page["pdf_page"] for page in results], [1, 2, 3, 4, 5, 6, 7, 8, 11])
        self.assertIn("높이 제한은 40 mm", results[-1]["text"])

    def test_semantic_search_and_generation_return_provider_usage_and_retrieved_citation(self):
        doc = "MAN-LASER-CVL2508"
        index = {
            "chunks": [
                {"document_id": doc, "pdf_page": 1, "text": "목차"},
                {"document_id": doc, "pdf_page": 52, "text": "최대 50매"},
            ],
            "idf": {},
            "postings": {},
            "embedding_model": official.EMBEDDING_MODEL,
            "vectors": [[0.0, 1.0], [1.0, 0.0]],
        }
        client = Mock()
        client.embeddings.create.return_value = SimpleNamespace(
            model=official.EMBEDDING_MODEL,
            data=[SimpleNamespace(index=0, embedding=[1.0, 0.0])],
        )
        response = client.responses.create.return_value
        response.status = "completed"
        response.model = "provider-model-id"
        response.usage = SimpleNamespace(input_tokens=101, output_tokens=20, total_tokens=121)
        response.output_text = json.dumps({
            "answer": "최대 50매입니다.",
            "abstained": False,
            "citations": [f"{doc}#p52"],
        })

        question = "원고를 한꺼번에 얼마나 넣을 수 있나요?"
        with (
            patch.dict("os.environ", {"DH_MODE": "official"}),
            patch.object(dh, "read_index", return_value=index),
            patch.object(dh, "openai_client", return_value=client),
        ):
            result = dh.answer(question)

        client.embeddings.create.assert_called_once_with(
            model="text-embedding-3-small", input=[question], timeout=10,
        )
        client.responses.create.assert_called_once()
        call = client.responses.create.call_args.kwargs
        self.assertEqual(call["model"], "gpt-6-luna")
        self.assertEqual(json.loads(call["input"])["pages"][f"{doc}#p52"], "최대 50매")
        self.assertEqual(result["retrieved_chunk_ids"][0], f"{doc}#p52")
        self.assertEqual(result["evidence"], [{"document_id": doc, "pdf_page": 52}])
        self.assertFalse(result["abstained"])
        self.assertEqual(result["usage"], {
            "model": "provider-model-id",
            "input_tokens": 101,
            "output_tokens": 20,
            "total_tokens": 121,
            "embedding_model": "text-embedding-3-small",
        })

    def test_preserves_draft_symbols_only_in_cited_button_instructions(self):
        client = Mock()
        doc = "MAN-INKJET-CVT830"
        pages = [{"document_id": doc, "pdf_page": page, "text": "제어판 안내"} for page in (17, 18)]
        draft = {
            "answer": "▲/▼로 각 항목을 선택하고 ▶ 버튼을 누르세요.",
            "abstained": False,
            "evidence": [{"document_id": doc, "pdf_page": 17}],
        }
        original = "a 또는 b를 눌러 선택하세요. **c** 버튼을 누릅니다. a/b 설정과 c 값을 확인합니다."
        restored = "▲/▼를 눌러 선택하세요. ▶ 버튼을 누릅니다. a/b 설정과 c 값을 확인합니다."
        for page, expected in ((17, restored), (18, original)):
            with self.subTest(page=page):
                client.responses.create.return_value = SimpleNamespace(
                    status="completed",
                    model="provider-model-id",
                    usage=SimpleNamespace(input_tokens=101, output_tokens=20, total_tokens=121),
                    output_text=json.dumps({"answer": original, "abstained": False, "citations": [f"{doc}#p{page}"]}),
                )
                result = official.generate(client, "메뉴를 어떻게 선택하나요?", pages, draft, official.EMBEDDING_MODEL)
                self.assertEqual(result["answer"], expected)
                self.assertEqual(result["evidence"], [{"document_id": doc, "pdf_page": page}])
                self.assertEqual(result["usage"]["total_tokens"], 121)

    def test_unretrieved_citation_causes_abstention(self):
        client = Mock()
        client.responses.create.return_value = SimpleNamespace(
            status="completed",
            model="provider-model-id",
            usage=SimpleNamespace(input_tokens=11, output_tokens=2, total_tokens=13),
            output_text='{"answer":"unknown","abstained":false,"citations":["not-retrieved"]}',
        )
        result = official.generate(client, "question", [], {"abstained": True}, official.EMBEDDING_MODEL)
        self.assertTrue(result["abstained"])
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["usage"]["total_tokens"], 13)
