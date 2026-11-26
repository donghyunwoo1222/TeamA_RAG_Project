"""RSN-18: '전환되지 않습니다' (power-off transition) is an explicit limit sentence."""

import unittest

from pipelines.dhs import official


class ValidationFixesTest(unittest.TestCase):
    def test_power_off_transition_is_an_explicit_limit(self):
        quote = "제품이 네트워크, USB 케이블 또는 전화선에 연결된 경우 제품은 전원 Off 모드로 전환되지 않습니다."
        self.assertTrue(official.EXPLICIT_LIMIT.search(quote))
        self.assertTrue(official.EXPLICIT_LIMIT.search("이 상태에서는 최대 절전 모드로 진입하지 않습니다."))

    def test_quote_matches_across_a_word_broken_by_a_pdf_line(self):
        key = "MAN-INKJET-CVT830#p417"
        text = ("자동 전원 끄기 기능으로 소비 전력을 줄일 수 있습니다. 제품이 네트워크, USB 케이블, NFC, Wi-Fi Direct 또\n"
                "는 전화선에 연결된 경우 제품은 전원 Off 모드로 전환되지 않습니다.")
        quote = "제품이 네트워크, USB 케이블, NFC, Wi-Fi Direct 또는 전화선에 연결된 경우 제품은 전원 Off 모드로 전환되지 않습니다."
        context = {key: {"document_id": "MAN-INKJET-CVT830", "pdf_page": 417, "text": text}}
        answer = "이 연결 상태에서는 전원 Off 모드로 들어가지 않습니다."
        self.assertTrue(official.limitation_supported(
            "USB로 연결된 상태에서 전원 Off 모드로 들어가나요", answer, {"page": key, "quote": quote}, [key], context))
        self.assertEqual(official.quote_split(text, "없는 문장")[1], False)


if __name__ == "__main__":
    unittest.main()
