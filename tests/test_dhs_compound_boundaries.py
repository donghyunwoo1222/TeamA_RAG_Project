import unittest

from pipelines import dhs


class QuestionBoundaryTest(unittest.TestCase):
    def test_question_mark_inside_a_quoted_label_is_not_a_boundary(self):
        question = ("DCP-T530DW 빠른 설정 그림에서 제품 제어판으로 직접 초기 설정을 계속하려면 "
                    "‘설정할까요?’ 다음에 어떤 설정 방법을 골라야 하나요?")
        self.assertEqual(dhs.compound_items(question), ())
        for label in ("“설정할까요?”", "'설정할까요?'", '"설정할까요?"', "[설정할까요?]"):
            self.assertEqual(dhs.compound_items(question.replace("‘설정할까요?’", label)), (), label)

    def test_a_second_question_after_a_quoted_label_is_kept(self):
        parts = dhs.compound_items(
            "DCP-T530DW LCD에 ‘설정할까요?’가 나오면 무엇을 누르나요? 설정을 마친 뒤 몇 분 기다려야 하나요?")
        self.assertEqual(len(parts), 2)
        self.assertIn("‘설정할까요?’가 나오면 무엇을 누르나요", parts[0])
        self.assertIn("몇 분 기다려야", parts[1])

    def test_indirect_question_that_is_the_object_of_the_next_verb_is_not_split(self):
        for question in (
            "DCP-T730DW의 잉크 탱크를 언제 다시 채워야 하는지 창으로 확인하고 있습니다. "
            "남은 잉크가 어느 표시까지 내려오면 보충해야 하나요?",
            "DCP-T530DW에서 용지가 급지되지 않을 때, 용지함과 제품 뒷면의 걸림 해제 커버가 "
            "어떤 상태인지 먼저 확인해야 하나요?",
        ):
            self.assertEqual(dhs.compound_items(question), (), question)

    def test_listed_indirect_question_still_splits(self):
        parts = dhs.compound_items("DCP-T730DW 잉크는 언제 보충해야 하는지, 잉크병은 몇 개가 들어 있나요?")
        self.assertEqual(len(parts), 2)
        self.assertIn("언제 보충해야", parts[0])
        self.assertIn("몇 개가 들어 있나요", parts[1])

    def test_regular_compound_questions_are_kept(self):
        for question, count in (
            ("MFC-T930DW가 USB 메모리의 사진을 직접 인쇄할 때 읽는 파일 확장자는 무엇이며, 메모리에서 최대 몇 개까지 읽나요?", 2),
            ("MFC-T930DW에 외부 자동응답기를 연결할 때 몇 번 울린 안에 응답하도록 설정하는 게 좋나요? "
             "송신 팩스의 CNG 신호음은 몇 초 동안 전송되나요?", 2),
            ('DCP-L2605DW 화면에 "토너 부족"이 떴어요. 바로 인쇄를 멈춰야 하나요? 지금 해 둘 일은 무엇인가요?', 2),
            ("MFC-L2805DW에서 팩스/전화 모드의 빠른 이중 벨 시간을 어디서 설정하나요? "
             "그 벨이 울릴 때 외선 전화로 받으려면 어떻게 해야 하나요?", 2),
        ):
            self.assertEqual(len(dhs.compound_items(question)), count, question)


if __name__ == "__main__":
    unittest.main()
