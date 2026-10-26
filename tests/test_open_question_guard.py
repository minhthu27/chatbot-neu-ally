"""[gioithieu] 0 LLM: câu MỞ (không hỏi thuộc tính nào bảng có) khớp tên thực thể bảng nhiều dòng -> bỏ hit, đi router/RAG
thay vì Pandas agent. Gồm bảng thật `nganh` và một bảng MÔ PHỎNG mới (không phụ thuộc tên bảng/cột của kho hiện tại)."""
import sys
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
import table_query  # noqa: E402


class _Hit:
    def __init__(self, table, pk, ten_khop):
        self.table, self.pk, self.ten_khop = table, pk, ten_khop


def _nganh_hits(q):
    return [h for h in A.matcher.match(q) if h.table == "nganh" and not str(h.ten_khop).startswith("[")]


class NganhThatTest(unittest.TestCase):
    def _dropped(self, q):
        hs = _nganh_hits(q)
        self.assertTrue(hs, f"tầng 0 phải khớp ngành: {q}")
        return A._open_question_on_table("nganh", hs, q)

    def test_cau_mo_bi_bo(self):
        for q in ("giới thiệu khoa công nghệ thông tin", "Khoa Công nghệ thông tin đào tạo những ngành nào?",
                  "giới thiệu ngành Marketing", "Ngành Thống kê kinh tế ra trường làm được những việc gì?"):
            self.assertTrue(self._dropped(q), q)

    def test_cau_hoi_cot_bang_giu(self):
        for q in ("điểm chuẩn ngành công nghệ thông tin năm 2024", "chỉ tiêu ngành công nghệ thông tin",
                  "công nghệ thông tin xét tuyển kết hợp bao nhiêu điểm", "điểm chuẩn công nghệ thông tin các năm thế nào",
                  "so sánh điểm chuẩn công nghệ thông tin và Marketing", "điểm chuẩn công nghệ thông tin có tăng không",
                  "ngành công nghệ thông tin", "giới thiệu điểm chuẩn ngành Marketing",
                  "tổ hợp môn xét tuyển ngành công nghệ thông tin"):
            self.assertFalse(self._dropped(q), q)

    def test_co_the_tat(self):
        old = A._cfg_flag
        A._cfg_flag = lambda k, d=True: False if k == "enable_open_question_guard" else old(k, d)
        try:
            self.assertFalse(self._dropped("giới thiệu khoa công nghệ thông tin"))
        finally:
            A._cfg_flag = old

    def test_drop_unexplained_hits_bo_nhom_nganh(self):
        q = "giới thiệu khoa công nghệ thông tin"
        self.assertEqual([h for h in A._drop_unexplained_hits(_nganh_hits(q), q) if h.table == "nganh"], [])


# Bảng MÔ PHỎNG mới: học phí chương trình × năm (nhiều dòng / thực thể), khai báo như registry thật
_SIM_CFG = {
    "primary_key": "MaCT", "name_columns": ["TenCT"], "year_column": "Nam", "table_kind": "chuoi_thoi_gian",
    "column_labels": {"MaCT": "Mã chương trình", "TenCT": "Tên chương trình", "Nam": "Năm", "HocPhi": "Học phí",
                      "HeDaoTao": "Hệ đào tạo"},
    "column_synonyms": {"HocPhi": ["mức thu", "tiền học"]},
    "entity_nouns": ["chương trình"],
}
_SIM_DF = pd.DataFrame([
    {"MaCT": f"CT{i}", "TenCT": n, "Nam": str(y), "HocPhi": str(20 + i + y - 2023), "HeDaoTao": h}
    for i, n in enumerate(["Phân tích kinh doanh", "Kinh tế số", "Tài chính định lượng"])
    for y in (2023, 2024, 2025) for h in ("Chuẩn", "Chất lượng cao")])


class _FakeMatcher:
    registry = {"hocphi_ct": _SIM_CFG}

    def dataframe_safe(self, t):
        return _SIM_DF.copy()

    def rows_by_pk(self, t, pk):
        return _SIM_DF[_SIM_DF["MaCT"] == pk]

    def is_single_row_entity(self, t, pk):
        return len(self.rows_by_pk(t, pk)) == 1


class BangMoPhongTest(unittest.TestCase):
    def setUp(self):
        self._old = A.matcher
        A.matcher = _FakeMatcher()

    def tearDown(self):
        A.matcher = self._old

    def _dropped(self, q):
        return A._open_question_on_table("hocphi_ct", [_Hit("hocphi_ct", "CT1", "kinh tế số")], q)

    def test_hoi_cot_giu(self):
        for q in ("học phí chương trình Kinh tế số", "mức thu Kinh tế số năm 2025", "Kinh tế số hệ chất lượng cao"):
            self.assertFalse(self._dropped(q), q)

    def test_cau_mo_bo(self):
        for q in ("giới thiệu chương trình Kinh tế số", "Kinh tế số thuộc viện nào, ra trường làm gì?"):
            self.assertTrue(self._dropped(q), q)

    def test_asked_columns(self):
        self.assertEqual(table_query.asked_columns(_SIM_DF, _SIM_CFG, "tiền học Kinh tế số", year_col="Nam"), ["HocPhi"])
        self.assertEqual(table_query.asked_columns(_SIM_DF, _SIM_CFG, "giới thiệu Kinh tế số", year_col="Nam"), [])

    def test_bang_mot_dong_moi_thuc_the_khong_xet(self):
        one = _SIM_DF.drop_duplicates("MaCT")
        A.matcher.rows_by_pk = lambda t, pk: one[one["MaCT"] == pk]
        A.matcher.dataframe_safe = lambda t: one.copy()          # [gioithieu3] xét theo BẢNG: bảng 1 dòng/thực thể
        self.assertFalse(self._dropped("giới thiệu chương trình Kinh tế số"))


class XungDotLoaiThucTheTest(unittest.TestCase):
    """[gioithieu2] danh từ loại của bảng khác (lấy từ dữ liệu) đứng ngay trước tên khớp bảng ngành."""
    def _dropped(self, q):
        return A._open_question_on_table("nganh", _nganh_hits(q), q)

    def test_danh_tu_loai_lay_tu_du_lieu(self):
        others = A._type_nouns_other("nganh")
        self.assertIn("khoa", others)
        self.assertIn("vien", others)
        self.assertNotIn("nganh", others)

    def test_khoa_truoc_ten_bi_bo(self):
        for q in ("Khoa Công nghệ thông tin có những ngành nào?", "Khoa Công nghệ thông tin có bao nhiêu ngành?",
                  "Có mấy phó giáo sư ở Khoa Bảo hiểm?"):
            self.assertTrue(self._dropped(q), q)

    def test_ma_mot_dong_khong_lam_thoat_som(self):
        q = "Viện Kế toán Kiểm toán đang tuyển sinh những ngành, chương trình nào?"
        self.assertTrue(A._open_question_on_table("nganh", _nganh_hits(q), q))

    def test_ten_don_vi_tu_du_lieu(self):
        self.assertIn("khoa thong ke", A._unit_names_other("nganh"))
        self.assertTrue(A._open_question_on_table("nganh", [], "Khoa thống kê có những chương trình nào?"))
        self.assertFalse(A._open_question_on_table("nganh", [], "điểm chuẩn các ngành của Khoa Thống kê năm 2024"))
        self.assertFalse(A._open_question_on_table("nganh", [], "có những ngành nào"))

    def test_nam_khong_tat_xung_dot(self):
        q = "Tầm nhìn của Khoa khoa học dữ liệu và trí tuệ nhân tạo đến năm 2030 là gì?"
        self.assertTrue(self._dropped(q))
        self.assertFalse(A._open_question_on_table("nganh", [], "điểm chuẩn khoa công nghệ thông tin năm 2024"))

    def test_router_chon_bang_cung_bo(self):
        self.assertTrue(A._open_question_on_table("nganh", [], "Khoa CNTT có những ngành nào?"))

    def test_giu_bang(self):
        for q in ("điểm chuẩn ngành công nghệ thông tin", "ngành Kinh tế quốc tế",
                  "ngành công nghệ thông tin của khoa nào"):
            self.assertFalse(self._dropped(q), q)
        self.assertFalse(A._open_question_on_table("nganh", [], "điểm chuẩn các ngành của Khoa CNTT"))

    def test_co_the_tat(self):
        old = A._cfg_flag
        A._cfg_flag = lambda k, d=True: False if k == "enable_type_noun_conflict" else old(k, d)
        try:
            self.assertFalse(self._dropped("Khoa Công nghệ thông tin có những ngành nào?"))
        finally:
            A._cfg_flag = old


if __name__ == "__main__":
    unittest.main()
