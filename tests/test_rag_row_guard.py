"""[gioithieu2] 0 LLM: câu trả lời RAG gán số/mã của dòng bảng KHÁC cho thực thể -> bỏ/thay số đó. Bảng tài liệu MÔ PHỎNG
(học phí theo chương trình), không dùng dữ liệu thật của kho."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402


class _Doc:
    def __init__(self, text):
        self.page_content, self.metadata = text, {}


_HDR = "| TT | Mã chương trình | Tên chương trình | Học phí (triệu/năm) |\n|---|---|---|---|\n"
HITS = [(_Doc(_HDR + "| 1 | 9010101 | Phân tích kinh doanh | 45.5 |"), 0.9),
        (_Doc(_HDR + "| 2 | 9020202 | Kinh tế số | 38 |"), 0.9),
        (_Doc("Đoạn văn thường về chương trình Kinh tế số, thành lập năm 2019."), 0.8)]


class RowGuardTest(unittest.TestCase):
    def test_so_cua_dong_khac_bi_bo(self):
        ans = ("Các chương trình:\n\n1. **Kinh tế số**\n   * Mã chương trình: 9010101\n   * Học phí: 38 triệu/năm\n\n"
               "2. **Phân tích kinh doanh**\n   * Mã chương trình: 9010101")
        out = A._rag_row_guard(ans, HITS)
        self.assertNotIn("Mã chương trình: 9010101\n   * Học phí", out)
        self.assertIn("Học phí: 38", out)
        self.assertTrue(out.rstrip().endswith("Mã chương trình: 9010101"))     # đúng dòng -> giữ

    def test_dong_dau_muc_in_dam_cung_dong(self):
        out = A._rag_row_guard("- **Kinh tế số**: học phí 45.5 triệu", HITS)
        self.assertIn("(chưa xác định)", out)
        self.assertEqual(A._rag_row_guard("- **Kinh tế số**: học phí 38 triệu", HITS), "- **Kinh tế số**: học phí 38 triệu")

    def test_cau_tra_loi_dung_khong_doi(self):
        for ans in ("Chương trình **Phân tích kinh doanh** (mã 9010101) có học phí 45.5 triệu/năm.",
                    "Có **2 chương trình**: Phân tích kinh doanh và Kinh tế số.",
                    "Kinh tế số thành lập năm 2019.",
                    "1. **Kinh tế số**\n   * Năm thành lập: 2019"):
            self.assertEqual(A._rag_row_guard(ans, HITS), ans, ans)

    def test_khong_co_bang_khong_doi(self):
        ans = "1. **Kinh tế số**\n   * Mã: 9010101"
        self.assertEqual(A._rag_row_guard(ans, [(_Doc("văn bản không có bảng"), 0.9)]), ans)

    def test_co_the_tat(self):
        old = A._rag_flag
        A._rag_flag = lambda n, d=True: False if n == "enable_row_guard" else old(n, d)
        try:
            ans = "1. **Kinh tế số**\n   * Mã: 9010101"
            self.assertEqual(A._rag_row_guard(ans, HITS), ans)
        finally:
            A._rag_flag = old


if __name__ == "__main__":
    unittest.main()
