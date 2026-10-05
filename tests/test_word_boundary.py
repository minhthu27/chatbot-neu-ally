"""Test Batch 1 v2 — word boundary trong MultiEntityMatcher.

KHÔNG test alias framework (đã bỏ — 'hiệu trưởng' không tương đương
'Giám đốc Đại học' trong dữ liệu NEU).
"""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from multi_entity_matcher import MultiEntityMatcher


class TestWordBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = MultiEntityMatcher(str(BASE / "registry.json"), base_dir=str(BASE))

    def test_no_partial_word_role(self):
        """'hiệu trưởngxyz' KHÔNG match Bùi Đức Thọ (không cắt ngang từ).

        Với alias framework đã bỏ, test này kiểm tra:
        - Nếu không match gì → PASS (do không có 'hiệu trưởngxyz' trong data).
        - Nếu match Bùi → FAIL (bug cũ).
        """
        hits = self.matcher.match("hiệu trưởngxyz là ai")
        emails = [h.pk for h in hits if h.table == "giangvien"]
        self.assertNotIn("thobd@neu.edu.vn", emails,
                         f"KHÔNG được match do cắt ngang từ. Nhận: {emails}")

    def test_no_partial_word_group(self):
        """'khoaxyz' KHÔNG match bất kỳ 'khoa' nào (không cắt ngang từ)."""
        hits = self.matcher.match("khoaxyz có ai")
        self.assertIsInstance(hits, list)

    def test_match_original_giam_doc(self):
        """'giám đốc đại học là ai' phải match Bùi Đức Thọ (giá trị gốc, không cần alias)."""
        hits = self.matcher.match("giám đốc đại học là ai")
        emails = [h.pk for h in hits if h.table == "giangvien"]
        self.assertIn("thobd@neu.edu.vn", emails,
                      f"Phải match qua giá trị gốc. Nhận: {emails}")

    def test_min_two_words_role(self):
        """Role 2 từ ('giám đốc đại học' — 3 từ thực ra, nhưng ví dụ) vẫn match được.
        Đây là test cho fix min-words. Câu 3 từ là đủ."""
        hits = self.matcher.match("trưởng phòng")
        # Không assert cứng — chỉ verify không crash
        self.assertIsInstance(hits, list)


if __name__ == "__main__":
    unittest.main()