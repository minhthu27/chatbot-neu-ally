"""Test _check_grounding — không cần Ollama."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from api8018 import _check_grounding, _phat_hien_so_bia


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

    # ---------- [GĐ-B2] số do LLM tự tính ----------
    def _nums(self, w):
        return [x["value"] for x in w if x["type"] == "ungrounded_number"]

    def test_arith_correct_sum_ok(self):
        w = _check_grounding("Tổng chỉ tiêu: 180 + 170 = 350 sinh viên.",
                             "| 2023 | 180 |\n| 2024 | 170 |", [], "tổng chỉ tiêu 2023 và 2024")
        self.assertEqual(self._nums(w), [])
        self.assertFalse(_phat_hien_so_bia("180 + 170 = 350", "180 170"))

    def test_arith_wrong_result_flagged(self):
        w = _check_grounding("Tổng chỉ tiêu: 180 + 170 = 360.",
                             "| 2023 | 180 |\n| 2024 | 170 |", [], "tổng chỉ tiêu")
        self.assertIn("360", self._nums(w))
        self.assertTrue(_phat_hien_so_bia("180 + 170 = 360", "180 170"))

    def test_arith_ungrounded_operand_flagged(self):
        w = _check_grounding("Tổng: 180 + 190 = 370.", "180", [], "tổng chỉ tiêu")
        self.assertIn("190", self._nums(w))
        self.assertIn("370", self._nums(w))

    def test_arith_subtract_decimal_ok(self):
        w = _check_grounding("Chênh lệch điểm chuẩn: 35,6 − 35,1 = 0,5 điểm.",
                             "Điểm chuẩn: 35.6\nĐiểm chuẩn: 35.1", [], "chênh lệch điểm chuẩn")
        self.assertEqual(self._nums(w), [])

    def test_arith_divide_and_rounding_ok(self):
        w = _check_grounding("Trung bình: (vậy) 350 / 3 ≈ 116.67 sinh viên mỗi năm.",
                             "350", [], "trung bình chỉ tiêu")
        self.assertEqual(self._nums(w), [])

    def test_difference_without_expression_still_flagged(self):
        """Không có phép tính viết ra -> không đoán (giữ cảnh báo)."""
        w = _check_grounding("Ngành A cao hơn ngành B 0.75 điểm.",
                             "Điểm chuẩn: 35.6\nĐiểm chuẩn: 34.85", [], "điểm chuẩn ngành nào cao hơn")
        self.assertIn("0.75", self._nums(w))


if __name__ == "__main__":
    unittest.main()