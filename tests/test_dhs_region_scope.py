import unittest

from pipelines.dhs.claim_evidence import selected_citations


class RegionScopeTest(unittest.TestCase):
    model = "DCP-L2640DW"
    other = "MFC-L2800DW"
    page = "MAN-LASER-CVL2508#p10"
    decoy = "MAN-LASER-CVL2508#p11"
    header = "비품 제품 코드 대략적인 수명 (페이지 출력량) 적용 가능한 모델"
    starter = "인박스 토너:\n(제품과 함께 제공됨)"
    question = f"호주에서 구입한 {model}의 동봉 토너 수명은 약 몇 페이지인가요?"
    answer = f"호주 및 뉴질랜드의 {model} 동봉 토너는 약 1,200페이지입니다."

    def table(self, heading, rows, toner=None):
        return f"{heading}\n{self.header}\n{toner or self.starter}\n{rows}\n"

    def resolve(self, text, answer=None, *, include_support=True, question=None):
        context = {self.decoy: {"text": "문서 일반 사양"}}
        if include_support:
            context[self.page] = {"text": text}
        grounding = {"unknown_models": [],
                     "source_models": {self.decoy: [self.model], self.page: [self.model]}}
        return selected_citations(question or self.question, None, answer or self.answer,
                                  [self.decoy], context, grounding)

    def test_shared_row_replaces_unsupported_citation_in_same_item(self):
        text = self.table("호주 및 뉴질랜드의 경우", f"약 1,200페이지 1 2 {self.model}")
        self.assertEqual(self.resolve(text), [self.page])
        self.assertEqual(self.resolve(text, include_support=False), [])

    def test_same_number_on_separate_rows_is_not_shared_support(self):
        separate_sections = (
            self.table("호주의 경우", f"약 1,200페이지 {self.model}")
            + self.table("뉴질랜드의 경우", f"약 1,200페이지 {self.model}")
        )
        separate_rows = self.table("기타 국가의 경우",
                                   f"약 1,200페이지 (호주의 경우) {self.model}\n"
                                   f"약 1,200페이지 (뉴질랜드의 경우) {self.model}")
        for text in (separate_sections, separate_rows):
            with self.subTest(text=text):
                self.assertEqual(self.resolve(text), [])
                self.assertEqual(self.resolve(text, "호주 구매 제품의 동봉 토너는 약 1,200페이지입니다."),
                                 [self.page])

    def test_row_exclusion_rejects_expansion_but_preserves_requested_region(self):
        text = self.table("기타 국가의 경우", f"약 1,200페이지 (뉴질랜드 제외) {self.model}")
        self.assertEqual(self.resolve(text), [])
        self.assertEqual(self.resolve(text, "호주에서는 동봉 토너 약 1,200페이지입니다."), [self.page])

    def test_other_model_and_other_toner_are_not_support(self):
        for text in (
            self.table("호주 및 뉴질랜드의 경우", f"약 1,200페이지 {self.other}"),
            self.table("호주 및 뉴질랜드의 경우", f"약 1,200페이지 {self.model}", toner="대용량 토너:"),
            self.table("기타 국가의 경우",
                       f"약 1,200페이지 (호주의 경우) {self.model}\n(뉴질랜드의 경우) {self.other}"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.resolve(text), [])
        shared = self.table("호주 및 뉴질랜드의 경우", f"약 1,200페이지 {self.model}")
        self.assertEqual(self.resolve(shared, self.answer.replace(self.model, self.other)), [])
        self.assertEqual(self.resolve(shared, self.answer.replace("동봉 토너", "대용량 토너")), [])

    def test_ambiguous_value_for_requested_region_still_abstains(self):
        text = self.table("호주 및 뉴질랜드의 경우",
                          f"약 1,200페이지 {self.model}\n약 1,500페이지 (호주의 경우) {self.model}")
        self.assertEqual(self.resolve(text), [])
