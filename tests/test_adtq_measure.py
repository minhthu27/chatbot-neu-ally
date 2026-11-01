"""[adtq] Đại lượng bảng không có ("bao nhiêu tín chỉ" trên bảng điểm chuẩn/chỉ tiêu) -> không phải câu bảng (cổng câu mở
đưa sang RAG, không vào Pandas agent). Bảng giả lập (tên cột/giá trị lạ)."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import table_query as tq  # noqa: E402

DF = pd.DataFrame([
    {"Maso": "K1", "Tenkhoahoc": "Công nghệ thông tin", "Nam": 2024, "Hinhthuc": "Chuẩn", "Diemsan": 25.0, "Soluong": 100},
    {"Maso": "K1", "Tenkhoahoc": "Công nghệ thông tin", "Nam": 2025, "Hinhthuc": "Chuẩn", "Diemsan": 26.0, "Soluong": 120},
    {"Maso": "K2", "Tenkhoahoc": "Thiết kế đồ họa", "Nam": 2024, "Hinhthuc": "Chuẩn", "Diemsan": 22.0, "Soluong": 80},
    {"Maso": "K2", "Tenkhoahoc": "Thiết kế đồ họa", "Nam": 2025, "Hinhthuc": "Kết hợp", "Diemsan": 23.0, "Soluong": 90},
])
CFG = {"primary_key": "Maso", "name_columns": ["Tenkhoahoc"],
       "column_labels": {"Diemsan": "Điểm sàn", "Soluong": "Chỉ tiêu", "Hinhthuc": "Phương thức", "Nam": "Năm"},
       "column_synonyms": {"Soluong": ["số lượng tuyển", "sinh viên"]}}


def m(q):
    return tq.unknown_measure(DF, CFG, q, year_col="Nam")


class TestUnknownMeasure(unittest.TestCase):
    def test_measure_not_in_table(self):
        self.assertEqual(m("khóa Công nghệ thông tin bao nhiêu tín chỉ"), "tin chi")
        self.assertEqual(m("thiết kế đồ họa học mấy kỳ vậy"), "ky")
        self.assertEqual(m("công nghệ thông tin bao nhiêu tuổi"), "tuoi")

    def test_measure_in_table(self):
        for q in ("công nghệ thông tin bao nhiêu chỉ tiêu", "công nghệ thông tin bao nhiêu điểm",
                  "điểm sàn công nghệ thông tin là bao nhiêu", "thiết kế đồ họa có mấy phương thức",
                  "công nghệ thông tin tuyển bao nhiêu sinh viên", "công nghệ thông tin bao nhiêu năm 2025",
                  "công nghệ thông tin năm 2025 lấy bao nhiêu", "công nghệ thông tin bao nhiêu"):
            self.assertIsNone(m(q), q)

    def test_measure_before_question_word(self):
        self.assertEqual(m("khóa thiết kế đồ họa tổng số tín chỉ bao nhiêu"), "tin chi")
        for q in ("điểm sàn công nghệ thông tin là bao nhiêu", "chỉ tiêu thiết kế đồ họa là bao nhiêu",
                  "thiết kế đồ họa năm 2025 là bao nhiêu", "điểm sàn khóa thiết kế đồ họa bao nhiêu",
                  "khóa công nghệ thông tin là bao nhiêu"):
            self.assertIsNone(m(q), q)

    def test_study_duration(self):
        self.assertEqual(m("thiết kế đồ họa học mấy năm"), "nam hoc")
        self.assertEqual(m("công nghệ thông tin học bao nhiêu năm thì ra trường"), "nam hoc")
        self.assertIsNone(m("điểm sàn công nghệ thông tin mấy năm gần đây"))

    def test_object_only_inside_label(self):
        df = DF.assign(Tohop=["A00; A01", "A00", "D01", "D01; D07"])
        cfg = dict(CFG, column_labels=dict(CFG["column_labels"], Tohop="Tổ hợp môn xét tuyển"))
        mm = lambda q: tq.unknown_measure(df, cfg, q, year_col="Nam")
        self.assertEqual(mm("Thiết kế đồ họa học những môn gì"), "mon")
        self.assertEqual(mm("cong nghe thong tin co nhung mon nao"), "mon")
        for q in ("thiết kế đồ họa xét tuyển những môn nào", "thiết kế đồ họa thi những môn gì",
                  "thiết kế đồ họa có những tổ hợp nào", "thiết kế đồ họa có những phương thức nào",
                  "những môn xét tuyển nào của thiết kế đồ họa", "thiết kế đồ họa học những gì"):
            self.assertIsNone(mm(q), q)

    def test_no_quantity_word(self):
        self.assertIsNone(m("công nghệ thông tin học những gì"))


if __name__ == "__main__":
    unittest.main()
