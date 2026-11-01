"""[qclean] Làm sạch câu hỏi: bỏ dấu nháy/ngoặc THỪA, ký tự vô hình, gạch đầu dòng, emoji ở hai đầu; giữ nguyên câu hợp lệ."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from question_clean import clean_question as C


class TestClean(unittest.TestCase):
    def test_stray_quotes_and_wrapped(self):
        base = "Đại học KTQD có những trường nào"
        for raw in ['"' + base, base + '"', '"' + base + '"', "“" + base + "”", "“" + base, base + "”", "'" + base + "'",
                    "«" + base + "»", "`" + base + "`", "  " + base + "  ", "\n" + base + "\n", "​" + base + "﻿"]:
            self.assertEqual(C(raw), base, repr(raw))
        self.assertEqual(C('"' + base + '?'), base + "?")

    def test_brackets(self):
        self.assertEqual(C("(Đại học KTQD có mấy trường)"), "Đại học KTQD có mấy trường")
        self.assertEqual(C("[Học phí 2026"), "Học phí 2026")
        self.assertEqual(C("Học phí 2026)"), "Học phí 2026")

    def test_list_markers_and_symbols(self):
        self.assertEqual(C("- Học phí là bao nhiêu"), "Học phí là bao nhiêu")
        self.assertEqual(C("• Học phí là bao nhiêu"), "Học phí là bao nhiêu")
        self.assertEqual(C("1. Học phí là bao nhiêu"), "Học phí là bao nhiêu")
        self.assertEqual(C("2) Học phí là bao nhiêu"), "Học phí là bao nhiêu")
        self.assertEqual(C("🙂 Học phí là bao nhiêu 🎓"), "Học phí là bao nhiêu")
        self.assertEqual(C("Học phí là bao nhiêu,"), "Học phí là bao nhiêu")

    def test_valid_questions_unchanged(self):
        for q in ["Điểm chuẩn ngành Kế toán (ĐHCQ) năm 2025 là bao nhiêu?", "Điểm C+ quy đổi ra thang 4 là bao nhiêu",
                  "Ngành C++ có không?", "Điều 5 của Quy chế “đào tạo” là gì", 'Chữ "KTQD" là viết tắt của gì?',
                  "Học phí 2026-2027 (khóa 68) là bao nhiêu?", "50% chỉ tiêu xét tuyển thẳng?", "2026 có bao nhiêu chỉ tiêu",
                  "Xin chào!", "Có bao nhiêu giảng viên..."]:
            self.assertEqual(C(q), q, q)

    def test_never_empty_and_idempotent(self):
        for q in ["", "   ", '""', "()", "🙂", '"', "-", None]:
            self.assertEqual(C(C(q)), C(q))
        self.assertEqual(C("   "), "")
        self.assertTrue(C('"'))      # không rỗng: thừa dấu nháy duy nhất vẫn trả chuỗi không rỗng hoặc giữ gốc
        for q in ['"Học phí là gì', "(a) b", "“x”"]:
            self.assertEqual(C(C(q)), C(q))


if __name__ == "__main__":
    unittest.main()
