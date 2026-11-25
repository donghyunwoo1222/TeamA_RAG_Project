import unittest

from pipelines import dhs
from pipelines.dhs import manual_facts as facts


class ManualFactTest(unittest.TestCase):
    @staticmethod
    def page(text, document=facts.INK_MANUAL, no=463):
        return {"document_id": document, "pdf_page": no, "text": text}

    def test_mac_support_and_external_lookup_are_distinct(self):
        note = self.page("AirPrint 지원: macOS를 통해 인쇄하거나 스캔하려면 AirPrint를 사용해야 합니다. "
                         "본 제품에서는 Mac 드라이버가 제공되지 않습니다.")
        question = "DCP-T830DW를 Mac에서 인쇄하려는데 Mac 드라이버를 못 찾았습니다. 어떤 방법인가요?"
        answer, evidence = facts.grounded_fact(question, [note], {"chunks": []})
        self.assertIn("AirPrint", answer)
        self.assertIn("드라이버가 제공되지", answer)
        self.assertEqual(evidence, [{"document_id": facts.INK_MANUAL, "pdf_page": 463}])
        latest = "DCP-T835DW가 지원하는 최신 운영 체제의 버전 목록을 알려주세요."
        self.assertIsNone(facts.grounded_fact(latest, [note], {"chunks": []}))
        self.assertTrue(facts.missing_requested_fact(latest, [note]))
        self.assertFalse(facts.missing_requested_fact("최신 드라이버 버전 번호를 어디서 확인하나요?", [note]))
        self.assertIsNone(facts.grounded_fact(question.replace("DCP-T830DW", "DCP-T9999DW"), [note], {"chunks": []}))

    def test_adf_mode_model_and_citation(self):
        scanner = self.page("스캐너 사양\n(스캐너 유리에서)\n최대 1200 × 2400dpi(광학)\n"
                            "(ADF에서) 3\n최대 1200 × 600dpi(광학)\n3 ADF 모델만 해당", no=461)
        scope = self.page("자동 문서 공급장치(ADF)", no=458), self.page("(DCP-T730DW/MFC-T930DW)", no=459)
        rows = {"chunks": [{"kind": "adf", "document_id": facts.INK_MANUAL, "models": ["DCP-T730DW", "MFC-T930DW"],
                            "sources": {"item": [(458, "자동 문서 공급장치(ADF)")], "model": [(459, "(DCP-T730DW/MFC-T930DW)")]}}]}
        question = "DCP-T730DW와 DCP-T530DW의 ADF 광학 스캔 해상도 차이는 무엇인가요?"
        answer, evidence = facts.grounded_fact(question, [scanner, *scope], rows)
        self.assertIn("1200 × 600dpi", answer)
        self.assertNotIn("2400", answer)
        self.assertIn("DCP-T530DW는 설명서의 ADF 적용 모델에 해당하지 않습니다", answer)
        self.assertEqual([ref["pdf_page"] for ref in evidence], [461, 458, 459])
        self.assertIsNone(facts.grounded_fact(question, [scanner], rows))
        self.assertIsNone(facts.grounded_fact(question.replace("ADF", "스캐너 유리"), [scanner, *scope], rows))

    def test_router_key_and_device_password_do_not_share_candidate(self):
        router = self.page("라우터의 SSID와 네트워크 키(암호)를 찾을 수 없으면 네트워크 관리자 또는 라우터 제조업체에 문의",
                           facts.INK, 6)
        index = {"chunks": [router]}
        self.assertEqual(facts.procedure_candidates(index, "DCP-T835DW에서 라우터 SSID와 네트워크 키는 누구에게 문의하나요?", []), [0])
        password = "DCP-T835DW의 Pwd 기본 암호를 못 찾으면 누구에게 문의하나요?"
        self.assertEqual(facts.procedure_candidates(index, password, []), [])
        self.assertTrue(facts.missing_requested_fact(password, [router]))
        note = self.page("기본 암호는 제품 뒷면에서 확인합니다. 라우터 암호는 제조업체에 문의하세요.")
        self.assertTrue(facts.missing_requested_fact(password, [note]))

    def test_nfc_row_adds_only_applicable_evidence(self):
        nfc = self.page("NFC (MFC-L2885DW/MFC-L2920DW)\n예\n", facts.LASER_MANUAL, 628)
        index = {"chunks": [self.page("기존 문서"), nfc]}
        self.assertEqual(facts.procedure_candidates(index, "MFC-L2885DW의 NFC 기능이 있나요?", [0]), [1])
        self.assertEqual(facts.procedure_candidates(index, "MFC-L2880DW의 NFC 기능이 있나요?", [0]), [])
        self.assertIsNone(facts.manual_procedure("MFC-L2880DW의 NFC 기능이 있나요?", [nfc]))

    def test_recovery_is_not_initial_setup(self):
        recovery = self.page("이 끊어집니다.\n• HL-L2464DW/DCP-L2605DW\n1. Wi-Fi을 누릅니다.\n"
                             "2. a 또는 b를 눌러 [WLAN 복구] 옵션을 선택한 다음 OK를 누릅니다.", facts.LASER_MANUAL, 495)
        q = "HL-L2464DW에서 무선 연결이 끊긴 뒤 복구하려면 어떤 메뉴를 선택하나요?"
        self.assertIn("[WLAN 복구]", facts.manual_procedure(q, [recovery])[0])
        self.assertIsNone(facts.manual_procedure(q.replace("HL-L2464DW", "HL-L2480DW"), [recovery]))
        self.assertIsNone(facts.manual_procedure("HL-L2464DW 무선 초기 설정 메뉴는 무엇인가요?", [recovery]))

    def test_dependent_followup_retains_subject(self):
        items = dhs.compound_items("MFC-L2805DW에서 코로나 와이어를 청소해야 합니다. "
                                   "그림에서 녹색 탭을 어떻게 움직이고, 마지막에 무엇을 확인해야 하나요?")
        self.assertIn("어떻게 움직이나요", items[0])
        self.assertIn("MFC-L2805DW", items[1])
        self.assertIn("코로나 와이어 청소", items[1])
        self.assertIn("녹색 탭", items[1])

    def test_teams_requires_direct_feature_evidence(self):
        question = "MFC-L2885DW로 Microsoft Teams 채팅에서 파일을 바로 인쇄할 수 있나요?"
        self.assertTrue(facts.missing_requested_fact(question, [self.page("이메일 첨부 파일 인쇄")]))
        self.assertFalse(facts.missing_requested_fact(question, [self.page("Teams에서 직접 인쇄하는 방법")]))
        self.assertFalse(facts.missing_requested_fact("이메일 첨부 파일을 어떻게 인쇄하나요?", []))

    def test_scoped_capability_needs_the_same_section_and_model(self):
        page = self.page(
            "팩스 사양\n이 기능은 MFC-T930DW/MFC-T935DW에서 사용할 수 있습니다.\n그룹 최대 6",
            no=460,
        )
        question = "MFC-T930DW와 DCP-T835DW 중 팩스 그룹 최대 수가 표기된 모델은 어느 쪽이며, 몇 개까지인가요?"
        answer, refs = facts.scoped_feature(question, [page])
        self.assertIn("최대 6개", answer)
        self.assertIn("DCP-T835DW는 이 기능의 적용 모델에 해당하지", answer)
        self.assertEqual(refs[0]["pdf_page"], 460)
        self.assertIsNone(facts.scoped_feature(question, [self.page("그룹 최대 6", no=460)]))
        self.assertIsNone(facts.scoped_feature(question.replace("DCP-T835DW", "DCP-T9999DW"), [page]))
        self.assertEqual(dhs.compound_items(question), ())

    def test_icon_admits_ambiguous_disconnected_appearance(self):
        page = self.page("LCD 개요\n관련 모델: MFC-T930DW/MFC-T935DW\n"
                         "제품에서 WLAN 설정이 실행되었지만 무선 설정이 구성되지 않았습니다.\n"
                         "제품에서 WLAN 설정이 해제되었습니다.", no=19)
        question = "MFC-T930DW 화면에서 WLAN 아이콘이 비활성처럼 보이면 무슨 상태인가요?"
        answer, _ = facts.wlan_icon_status(question, [page])
        self.assertIn("빗금이 그어진", answer)
        self.assertIn("구분할 수 없습니다", answer)
        self.assertIsNone(facts.wlan_icon_status(question.replace("MFC-T930DW", "DCP-T530DW"), [page]))
