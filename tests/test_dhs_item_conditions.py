"""A follow-up compound item keeps the measured condition stated in an earlier item."""

import unittest

from pipelines.dhs import compound_items


class ItemConditionTest(unittest.TestCase):
    def test_follow_up_item_carries_the_length(self):
        items = compound_items("길이 320 mm의 원본 여러 장을 DCP-T730DW로 스캔하려 한다. "
                               "ADF와 스캐너 유리 중 어디가 길이 조건에 맞는가? ADF에 한꺼번에 여러 장을 넣어도 되는가?")
        self.assertEqual(len(items), 2)
        self.assertTrue(items[1].endswith("(조건: 길이 320 mm)"))
        self.assertNotIn("조건:", items[0])

    def test_item_with_its_own_number_is_unchanged(self):
        items = compound_items("DCP-T730DW ADF에 길이 320 mm 원본을 넣을 수 있나요? 길이 400 mm 원본도 되나요?")
        self.assertTrue(all("조건:" not in item for item in items))


if __name__ == "__main__":
    unittest.main()
