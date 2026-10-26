"""[N1.5] Trả lời trực tiếp từ bảng (direct_answer.py) — chạy trên dữ liệu thật,
không cần Ollama. Giá trị kỳ vọng đọc từ CSV lúc chạy (không hardcode số) để
test không vỡ khi admin cập nhật bảng."""
import os
import sys
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import direct_answer as da
import patterns
from multi_entity_matcher import MultiEntityMatcher

WL = {"30", "40"} | {str(y) for y in range(2015, 2030)}


class TestDirectAnswer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # TEST_REGISTRY: chạy trên registry/CSV thử (sandbox) trước khi thay dữ liệu thật.
        reg = os.getenv("TEST_REGISTRY") or str(BASE / "registry.json")
        cls.m = MultiEntityMatcher(reg, base_dir=str(BASE))
        cls.cfg = cls.m.registry["nganh"]
        cls.df = cls.m.dataframe_safe("nganh")

    def _rows(self, q):
        hits = [h for h in self.m.match(q) if h.table == "nganh"]
        self.assertTrue(hits, f"matcher không khớp: {q}")
        df = pd.concat([h.rows for h in hits]) if len(hits) > 1 else hits[0].rows
        ys = patterns.extract_years(q)
        if ys:
            f = df[df["Nam"].astype(str).isin(ys)]
            df = f if not f.empty else df
        return df

    def _truth(self, ten, nam, loai="Chuẩn", col="Diemchuan"):
        r = self.df[(self.df["Tennganh"] == ten) & (self.df["Nam"].astype(str) == nam)
                    & (self.df["LoaiXetTuyen"] == loai)]
        return da._fmt(r.iloc[0][col])

    def test_single_value_has_number_and_context(self):
        q = "Điểm chuẩn Ngành Công nghệ thông tin 2025"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn(self._truth("Công nghệ thông tin", "2025"), out)
        self.assertIn("năm 2025", out)   # [GĐ-B6] câu mẫu tự nhiên
        self.assertIn("phương thức xét tuyển Chuẩn", out)
        # [06/10] Bỏ cột ThangDiem (thang các năm cũ không xác minh được)
        self.assertNotIn("Thang điểm", out)

    def test_constant_value_not_repeated(self):
        q = "Mã ngành của Công nghệ thông tin là gì?"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn("**7480201**", out)
        self.assertEqual(out.count("7480201"), 1)

    def test_multi_method_table_keeps_coefficient_note(self):
        q = "Điểm chuẩn ngành Công nghệ thông tin 2024"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn("| Phương thức xét tuyển |", out)
        # Ghi chú hệ số giải thích vì sao điểm Chuẩn (35.x) cao hơn XTKH — không được mất
        self.assertIn("hệ số 2", out)
        self.assertIn(self._truth("Công nghệ thông tin", "2024"), out)

    def test_label_subphrase(self):
        q = "Ngành Kế toán xét tuyển tổ hợp môn nào?"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn("Tổ hợp môn xét tuyển", out)

    def test_two_entities_show_name_column(self):
        q = "Điểm chuẩn Công nghệ thông tin và Khoa học máy tính năm 2025"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn("| Tên ngành |", out)
        self.assertIn(self._truth("Khoa học máy tính", "2025"), out)

    def test_too_many_rows_falls_back(self):
        q = "Cho tôi biết về ngành Kinh tế quốc tế"
        self.assertIsNone(da.render_direct(self._rows(q), self.cfg, q))

    def test_requires_explicit_column(self):
        # Khớp nhầm thực thể / không nêu cột -> không đoán
        # [gioithieu3] "mã tuyển sinh" nay là từ đồng nghĩa đã khai của cột mã (registry column_synonyms) -> dùng cụm
        # CHƯA khai để giữ ý "không đoán cột"
        for q in ["Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?",
                  "Ngành Quản lý công có mã hồ sơ là gì?"]:
            hits = [h for h in self.m.match(q) if h.table == "nganh"]
            if hits:
                self.assertIsNone(da.render_direct(hits[0].rows, self.cfg, q), q)

    def test_column_synonyms(self):
        cfg = dict(self.cfg, column_synonyms={"Manganh": ["mã tuyển sinh"]})
        q = "Ngành Quản lý công có mã tuyển sinh là gì?"
        hits = [h for h in self.m.match(q) if h.table == "nganh"]
        self.assertIn("7340403", da.render_direct(hits[0].rows, cfg, q))
        self.assertEqual(da.requested_columns(q, ["Manganh"], {"Manganh": "Mã ngành"}), [])
        self.assertEqual(da.requested_columns(q, ["Manganh"], {"Manganh": "Mã ngành"}, {"Manganh": ["mã tuyển sinh"]}),
                         ["Manganh"])

    def test_context_column_can_be_asked(self):
        q = "Năm 2018 ngành Ngôn ngữ Anh xét tuyển theo phương thức nào?"
        out = da.render_direct(self._rows(q), self.cfg, q)
        self.assertIn("Phương thức xét tuyển của", out)
        self.assertIn("**Chuẩn**", out)
        self.assertNotIn("Tổ hợp môn", out)

    def test_unrecognized_year_falls_back(self):
        q = "Điểm chuẩn ngành Công nghệ thông tin 2030"
        self.assertIsNone(da.render_direct(self._rows(q), self.cfg, q))

    def test_compute_intent(self):
        for q in ["Ngành nào có điểm chuẩn cao nhất 2025?",
                  "Điểm chuẩn Marketing 2023 cao hơn 2022 bao nhiêu?",
                  "So sánh điểm chuẩn CNTT và KHMT",
                  "Chỉ tiêu CNTT thay đổi thế nào qua các năm?",
                  "Ngành Ngôn ngữ Anh có bao nhiêu phương thức xét tuyển trong năm 2022?",
                  "Tổ hợp môn nào phổ biến nhất cho ngành Ngôn ngữ Anh?",
                  "Năm nào ngành Ngôn ngữ Anh có nhiều nhóm XTKH nhất?",
                  "Ngành Ngôn ngữ Anh năm 2015 có xét tuyển bằng phương thức ĐGNL không?"]:
            self.assertTrue(da.has_compute_intent(q), q)
        for q in ["Điểm chuẩn ngành Công nghệ thông tin năm 2025 là bao nhiêu?",
                  "Mã ngành của Kế toán là gì?",
                  "Điểm chuẩn ngành Khoa học máy tính 2025",
                  "Thông tin cập nhật về điểm chuẩn ngành Ngôn ngữ Nhật"]:
            self.assertFalse(da.has_compute_intent(q), q)
        self.assertTrue(da.has_compute_intent("ngành hot nhất", extra=["hot nhất"]))

    def test_numbers_dropped(self):
        self.assertTrue(da.numbers_dropped(
            "Hiện tại tôi không có thông tin về điểm chuẩn năm 2025.", "25.89", WL))
        self.assertFalse(da.numbers_dropped("Điểm chuẩn năm 2025 là 25.89.", "25.89", WL))
        self.assertFalse(da.numbers_dropped("Không có.", "Năm 2025, thang 30", WL))
        self.assertFalse(da.numbers_dropped("Liên hệ thầy A.", "SĐT 0912345678", WL))


if __name__ == "__main__":
    unittest.main()
