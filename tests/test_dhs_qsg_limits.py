import unittest

from pipelines.dhs.setup_guide import INK, LASER, guide_chunks, qsg_limited_answer


class QsgLimitationTest(unittest.TestCase):
    def step(self, doc, number):
        return [chunk for chunk in guide_chunks(doc) if chunk["step"] == number]

    def test_step_scope_does_not_prove_product_feature_support(self):
        pages = self.step(INK, "9")
        question = "MFC-T935DW와 DCP-T835DW 중 펌웨어 업데이트 알림 설정 단계를 따라야 하는 모델은?"
        result = qsg_limited_answer(question, "아니요. 이 단계는 MFC-T935DW에만 적용됩니다.", None, pages)
        self.assertIn("DCP-T835DW에는 이 단계가 적용되지 않습니다.", result)
        self.assertEqual(qsg_limited_answer(question, "DCP-T835DW는 펌웨어 기능을 지원하지 않습니다.", None, pages), "")
        branch = self.step(INK, "6")[:1]
        self.assertIsNone(qsg_limited_answer(
            "MFC-T935DW와 DCP-T835DW의 제품 제어판에서 설정 단계의 적용 여부는?",
            "다른 모델은 해당되지 않습니다.", None, branch,
        ))

    def test_compact_restriction_does_not_extend_to_device_or_manual_setup(self):
        pages = self.step(INK, "5")
        proof = {"page": f"{INK}#p3", "quote": "macOS에서 간편 설정 불가"}
        question = "DCP-T835DW의 macOS 간편 설정이 되나요? 수동 설정은 어느 단계인가요?"
        result = qsg_limited_answer(question, "아니요. 간편 설정은 안 되므로 6단계로 이동합니다.", proof, pages)
        self.assertIn("수동 설정은 6단계로 이동", result)
        self.assertEqual(qsg_limited_answer(question, "macOS에서는 제품 자체를 사용할 수 없습니다.", proof, pages), "")
        self.assertEqual(qsg_limited_answer(question, "간편 설정 및 수동 설정도 사용할 수 없습니다.", proof, pages), "")
        self.assertEqual(qsg_limited_answer(
            "DCP-T835DW 프린터 자체를 macOS에서 사용할 수 있나요?",
            "macOS에서 제품을 사용할 수 없습니다.", proof, pages,
        ), "")

    def test_conditional_laser_step_keeps_the_next_step(self):
        pages = self.step(LASER, "6")
        answer = qsg_limited_answer(
            "MFC-L2920DW는 팩스를 사용하지 않아도 전화선 연결 단계를 해야 하나요?",
            "아니요. 7단계로 이동하세요.", None, pages,
        )
        self.assertIn("팩스를 사용하지 않으면 전화선 연결을 건너뛰고 7단계로 이동", answer)


if __name__ == "__main__":
    unittest.main()
