"""[adtq] Câu đem embed bỏ từ nối hội thoại chỉ ở cấu trúc "còn X thì Y" (Y là câu hỏi thật)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import api8018 as A  # noqa: E402


class TestDiscourseStrip(unittest.TestCase):
    def tearDown(self):
        A.get_config().setdefault("rag", {}).pop("enable_discourse_strip", None)

    def test_topic_comment(self):
        self.assertEqual(A._discourse_strip("Còn Khoa Thống kê thì văn phòng ở đâu?"), "Khoa Thống kê văn phòng ở đâu?")
        self.assertEqual(A._discourse_strip("thế còn Phòng X thì ở đâu"), "Phòng X ở đâu")
        self.assertEqual(A._discourse_strip("vậy còn khoa luật thì có những ngành nào"), "khoa luật có những ngành nào")

    def test_unchanged(self):
        for q in ("Còn năm 2024?", "còn trường Bách Khoa thì sao?", "Còn trường hợp vi phạm thì sao? (theo Quyết định 1)",
                  "còn chương trình Actuary thì thế nào ạ", "Khoa Thống kê thì ở đâu", "điểm chuẩn còn bao nhiêu",
                  "còn X thì Y"):
            self.assertEqual(A._discourse_strip(q), q, q)

    def test_flag_off(self):
        A.get_config().setdefault("rag", {})["enable_discourse_strip"] = False
        q = "Còn Khoa Thống kê thì văn phòng ở đâu?"
        self.assertEqual(A._discourse_strip(q), q)


if __name__ == "__main__":
    unittest.main()
