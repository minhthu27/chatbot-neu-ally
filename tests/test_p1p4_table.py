"""[p1p4] 0 LLM: câu bảng tính bằng code thay Pandas agent (năm tương đối "N năm gần nhất", "cao nhất và chênh lệch so với
thấp nhất", liệt kê ngầm số nhiều / hỏi tồn tại ra 0–1 người), câu hỏi về đơn vị mà router chọn bảng người, mở rộng mục nhỏ."""
import io
import contextlib
import sys
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
import table_ops  # noqa: E402


def _ops(q):
    A._warning_ctx.ab_off = set()
    hs = A.matcher.match(q)
    pks = list(dict.fromkeys(str(h.pk) for h in hs if h.table == "nganh" and h.pk is not None))
    with contextlib.redirect_stdout(io.StringIO()):
        return A._try_table_ops_all("nganh", A.matcher.registry["nganh"], q, pks) or ""


def _tq(q, off=()):
    A._warning_ctx.ab_off = set(off)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return A._try_table_query("giangvien", A.matcher.registry["giangvien"], q) or ""
    finally:
        A._warning_ctx.ab_off = set()


class TableOpsTest(unittest.TestCase):
    def test_n_nam_gan_nhat(self):
        r = _ops("Trong 3 năm gần nhất có dữ liệu điểm chuẩn ngành Công nghệ thông tin tăng hay giảm?")
        self.assertIn("2024–2026", r)
        self.assertIn("Trong các năm so được", r)

    def test_cao_nhat_va_chenh_lech(self):
        r = _ops("Trong giai đoạn 2018 đến 2022 ngành Ngôn ngữ Anh thang 30 phương thức Chuẩn năm nào cao nhất và "
                 "chênh lệch bao nhiêu so với năm thấp nhất?")
        self.assertIn("cao nhất năm 2021 (37.3)", r)
        self.assertIn("thấp nhất năm 2018 (30.75)", r)
        self.assertIn("**6.55**", r)

    def test_thang_diem_khong_dem_phuong_thuc(self):
        r = _ops("Trong giai đoạn 2018 đến 2022 ngành Ngôn ngữ Anh thang 30 phương thức Chuẩn năm nào cao nhất?")
        self.assertNotIn("nhiều phương thức", r)

    def test_tat_co(self):
        df = A.matcher.dataframe_safe("nganh")
        cfg = A.matcher.registry["nganh"]
        q = "Trong 3 năm gần nhất có dữ liệu điểm chuẩn ngành Công nghệ thông tin tăng hay giảm?"
        self.assertIsNone(table_ops.try_answer(df, cfg, q, entity_pks=["7480201"], vocab=A._table_vocab("nganh"),
                                               year_col="Nam", relative_years=False))

    def test_khong_doan_nam_khi_nhieu_thuc_the(self):
        df = pd.DataFrame({"Ma": ["a", "a", "b", "b"], "Ten": ["X", "X", "Y", "Y"], "Nam": [2024, 2025, 2024, 2025],
                           "Diem": [1.0, 2.0, 3.0, 4.0]})
        cfg = {"primary_key": "Ma", "name_columns": ["Ten"], "column_labels": {"Diem": "Điểm"},
               "comparison_defaults": {"default_measure": "Diem"}}
        self.assertIsNone(table_ops.try_answer(df, cfg, "2 năm gần nhất điểm X và Y tăng hay giảm", entity_pks=["a", "b"],
                                               relative_years=True))


class TableQueryTest(unittest.TestCase):
    def test_so_nhieu_va_ton_tai(self):
        r = _tq("Các phó giáo sư của Khoa Du lịch và Khách sạn")
        self.assertIn("Nguyễn Văn Mạnh", r)
        self.assertIn("Phạm Trương Hoàng", r)
        self.assertIn("Nguyễn Quang Dong", _tq("Khoa Toán kinh tế có giáo sư nào không?"))
        self.assertIn("Không có giảng viên nào", _tq("Khoa Toán kinh tế có những phó giáo sư nào?"))

    def test_tra_mot_nguoi_giu_duong_cu(self):
        self.assertEqual(_tq("Ai là trưởng khoa Toán kinh tế?"), "")
        self.assertEqual(_tq("Khoa Toán kinh tế có những phó giáo sư nào?", off=["table_query_implicit_plural"]), "")

    def test_tu_la_van_tu_choi(self):
        self.assertEqual(_tq("Các phó giáo sư của Khoa Du lịch và Khách sạn nghiên cứu gì"), "")


class UnitQuestionTest(unittest.TestCase):
    def test_don_vi_khong_phai_bang_nguoi(self):
        A._warning_ctx.ab_off = set()
        self.assertTrue(A._unit_question_off_table("giangvien", "Khoa nào lâu đời nhất?"))
        self.assertTrue(A._unit_question_off_table("giangvien", "Viện nào đào tạo ngành Kế toán?"))
        for q in ("Khoa nào có nhiều phó giáo sư nhất?", "Thầy Huy ở viện nào?", "Trưởng khoa Marketing là ai"):
            self.assertFalse(A._unit_question_off_table("giangvien", q), q)
        self.assertFalse(A._unit_question_off_table("nganh", "Khoa nào lâu đời nhất?"))       # chỉ bảng người


class SmallSectionTest(unittest.TestCase):
    def test_lay_tron_muc_nho(self):
        by, pos = A._doc_order()
        sf = "Giới thiệu về Trường Công nghệ"
        if sf not in by:
            self.skipTest("không có tài liệu thật")
        d = next(x for x in by[sf] if x.metadata.get("chunk_id", "").endswith("::0036"))
        A._warning_ctx.ab_off = set()
        ids = [x.metadata.get("chunk_id") for x in A._expand_with_adjacent_chunks([d])]
        self.assertTrue(any(i.endswith("::0041") for i in ids))                # địa chỉ 1209B
        self.assertFalse(any(i.endswith("::0042") for i in ids))               # mục kế tiếp không lấy
        A._warning_ctx.ab_off = {"enable_small_section_expand"}
        ids = [x.metadata.get("chunk_id") for x in A._expand_with_adjacent_chunks([d])]
        A._warning_ctx.ab_off = set()
        self.assertFalse(any(i.endswith("::0041") for i in ids))


if __name__ == "__main__":
    unittest.main()
