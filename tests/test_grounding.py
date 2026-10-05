"""Test _check_grounding — không cần Ollama."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from api8018 import _check_grounding


class TestGrounding(unittest.TestCase):
    def test_phone_correct(self):
        w = _check_grounding(
            "SĐT của Bùi Đức Thọ là 0986426633.",
            "SĐT: 0986426633", [], "số điện thoại của Bùi Đức Thọ",
        )
        self.assertFalse(any(x["type"] == "ungrounded_phone" for x in w))

    def test_phone_fabricated(self):
        w = _check_grounding(
            "SĐT của Bùi Đức Thọ là 0111111111.",
            "SĐT: 0986426633", [], "số điện thoại của Bùi Đức Thọ",
        )
        phones = [x for x in w if x["type"] == "ungrounded_phone"]
        self.assertTrue(phones)
        self.assertEqual(phones[0]["value"], "0111111111")

    def test_phone_leading_zero_mismatch(self):
        """Source có 986426633, answer có 0986426633 → coi là cùng."""
        w = _check_grounding(
            "SĐT: 0986426633", "SĐT cũ: 986426633", [], "số điện thoại",
        )
        self.assertFalse(any(x["type"] == "ungrounded_phone" for x in w))

    def test_email_no_trailing_dot(self):
        """Bug cũ: regex bắt 'x@y.z.' có dot cuối → false positive."""
        w = _check_grounding(
            "Liên hệ lampx@neu.edu.vn.", "Email: lampx@neu.edu.vn", [],
            "email giảng viên",
        )
        self.assertFalse(any(x["type"] == "ungrounded_email" for x in w),
                         f"Email có dot cuối không được coi là ungrounded. Warnings: {w}")

    def test_citation_in_source(self):
        w = _check_grounding(
            "Theo QĐ 1786/QĐ-ĐHKTQD, ...", "Số hiệu: 1786/QĐ-ĐHKTQD", [],
            "quyết định liêm chính",
        )
        self.assertFalse(any(x["type"] == "ungrounded_citation" for x in w))

    def test_citation_fabricated(self):
        w = _check_grounding(
            "Theo QĐ 9999/QĐ-ĐHKTQD, ...", "Số hiệu: 1786/QĐ-ĐHKTQD", [],
            "quyết định",
        )
        self.assertTrue(any(x["type"] == "ungrounded_citation" for x in w))


if __name__ == "__main__":
    unittest.main()