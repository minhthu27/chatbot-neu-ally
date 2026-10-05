"""Test K3 v3 — conditional alias 'hiệu trưởng' ↔ 'Giám đốc Đại học'."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from multi_entity_matcher import MultiEntityMatcher


class TestHieuTruong(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = MultiEntityMatcher(str(BASE / "registry.json"),
                                         base_dir=str(BASE))

    def _gv_emails(self, q):
        return [h.pk for h in self.matcher.match(q) if h.table == "giangvien"]

    def test_hieu_truong_alone(self):
        """'Hiệu trưởng là ai' → Bùi Đức Thọ, không có 3 Hiệu trưởng trường."""
        emails = self._gv_emails("Hiệu trưởng là ai")
        self.assertIn("thobd@neu.edu.vn", emails,
                      f"Phải match Bùi qua alias. Nhận: {emails}")
        for e in ["hadh@neu.edu.vn", "huynqtkt@neu.edu.vn", "loitv@neu.edu.vn"]:
            self.assertNotIn(e, emails,
                             f"{e} không nên match khi không có 'trường X'")
        self.assertEqual(len(emails), 1,
                         f"Phải CHÍNH XÁC 1 giangvien. Nhận: {emails}")

    def test_hieu_truong_truong_cong_nghe(self):
        """'Hiệu trưởng trường Công nghệ là ai' → chỉ Nguyễn Quang Huy."""
        emails = self._gv_emails("Hiệu trưởng trường Công nghệ là ai")
        self.assertIn("huynqtkt@neu.edu.vn", emails,
                      f"Phải match Nguyễn Quang Huy. Nhận: {emails}")
        self.assertNotIn("thobd@neu.edu.vn", emails,
                         "Không alias khi có 'trường X'")
        self.assertNotIn("tuannt@neu.edu.vn", emails,
                         "Không match Phó Hiệu trưởng cùng trường")
        self.assertEqual(len(emails), 1,
                         f"Phải CHÍNH XÁC 1 người. Nhận: {emails}")

    def test_hieu_truong_truong_thanh_vien(self):
        """'Hiệu trưởng trường thành viên là ai' → 3 người, không Phó."""
        emails = self._gv_emails("Hiệu trưởng trường thành viên là ai")
        for e in ["hadh@neu.edu.vn", "huynqtkt@neu.edu.vn", "loitv@neu.edu.vn"]:
            self.assertIn(e, emails, f"Phải match {e}")
        for e in ["sonnn@neu.edu.vn", "chinhntbh@neu.edu.vn",
                  "tuannt@neu.edu.vn", "phamvantuan@neu.edu.vn"]:
            self.assertNotIn(e, emails, f"Không match Phó {e}")
        # Không match Chánh văn phòng (trường thành viên)
        for e in ["buiquochoan@neu.edu.vn", "haluongthu@neu.edu.vn",
                  "nuind@neu.edu.vn"]:
            self.assertNotIn(e, emails, f"Không match Chánh văn phòng {e}")
        self.assertEqual(len(emails), 3,
                         f"Phải CHÍNH XÁC 3 người. Nhận: {emails}")

    def test_giam_doc_dai_hoc(self):
        """'Giám đốc Đại học là ai' → Bùi Đức Thọ (không đổi)."""
        emails = self._gv_emails("Giám đốc Đại học là ai")
        self.assertIn("thobd@neu.edu.vn", emails)

    def test_pho_hieu_truong_khong_crash(self):
        """'Phó hiệu trưởng là ai' — match gốc, chỉ cần không crash."""
        self.matcher.match("Phó hiệu trưởng là ai")


if __name__ == "__main__":
    unittest.main()