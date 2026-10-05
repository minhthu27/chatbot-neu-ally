"""Test has_followup_signal (word boundary) — không cần Ollama."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from api8018 import has_followup_signal


class TestFollowup(unittest.TestCase):
    FALSE_CASES = [
        "đào tạo tín chỉ là gì",
        "học phí k65",
        "quy trình xét học phí",
        "Hiệu trưởng là ai",
        "điểm chuẩn ngành marketing 2024 là bao nhiêu",
        "cho mình hỏi thủ tục xin học bổng khuyến khích học tập",
        "chuyển ngành có được không",
        "học phí do nhà nước quy định",
        "nay mai có lịch gì",
        "vay vốn sinh viên",
    ]
    TRUE_CASES = [
        "kể thêm về thầy ấy",
        "còn gì nữa không",
        "chi tiết hơn đi",
        "ngành đó thì sao",
    ]

    def test_false_cases(self):
        for q in self.FALSE_CASES:
            with self.subTest(q=q):
                self.assertFalse(has_followup_signal(q), f"{q!r} phải False")

    def test_true_cases(self):
        for q in self.TRUE_CASES:
            with self.subTest(q=q):
                self.assertTrue(has_followup_signal(q), f"{q!r} phải True")


if __name__ == "__main__":
    unittest.main()