"""[dinhtuyen-T1] table_query (đếm/liệt kê/xếp hạng theo facet, thực thể không có, từ ngoài bảng) + xu hướng nhiều năm.
0 LLM. Bảng giả lập (KHÔNG phải bảng thật) để chứng minh tính tổng quát theo registry: tên bảng/cột/giá trị đều khác."""
import json
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import table_ops          # noqa: E402
import table_query as tq  # noqa: E402


def _staff():
    rows = []
    def add(i, name, dept, role, deg, sex, title=None):
        rows.append({"ma": f"nv{i}", "ten": name, "donvi": dept, "chucvu": role, "trinhdo": deg, "gioitinh": sex,
                     "hocham": title})
    add(1, "Lê Văn An", "Phòng Kế hoạch", "Trưởng phòng", "Tiến sĩ", "Nam", "Giáo sư")
    add(2, "Trần Thị Bình", "Phòng Kế hoạch", "Chuyên viên", "Thạc sĩ", "Nữ")
    add(3, "Phạm Quốc Cường", "Phòng Kế hoạch", "Chuyên viên", "Thạc sĩ", "Nam")
    add(4, "Đỗ Minh Dũng", "Phòng Tài vụ", "Trưởng phòng", "Thạc sĩ", "Nam")
    add(5, "Hoàng Thu Hà", "Phòng Tài vụ", "Kế toán", "Cử nhân", "Nữ")
    add(6, "Vũ Hải Long", "Phòng Tài vụ", "Kế toán", "Cử nhân", "Nam")
    add(7, "Ngô Bảo Châu", "Viện Nghiên cứu số", "Viện trưởng", "Tiến sĩ", "Nam", "Giáo sư")
    add(8, "Đặng Thị Mai", "Viện Nghiên cứu số", "Nghiên cứu viên", "Tiến sĩ", "Nữ", "Phó giáo sư")
    add(9, "Bùi Quang Huy", "Viện Nghiên cứu số", "Nghiên cứu viên", "Tiến sĩ", "Nam", "Phó giáo sư")
    add(10, "Cao Xuân Sơn", "Viện Nghiên cứu số", "Nghiên cứu viên", "Thạc sĩ", "Nam")
    rows.append(dict(rows[8]))                     # dòng trùng khóa (như email trùng) -> đếm không được tính 2 lần
    return pd.DataFrame(rows)


CFG = {
    "primary_key": "ma", "name_columns": ["ten"], "table_kind": "nguoi",
    "column_labels": {"ma": "Mã", "ten": "Họ tên", "donvi": "Đơn vị", "chucvu": "Chức vụ", "trinhdo": "Trình độ",
                      "gioitinh": "Giới tính", "hocham": "Học hàm"},
    "group_columns": ["donvi"], "query_nouns": ["nhân viên", "người"],
    "value_abbreviations": {"hocham": {"gs": "Giáo sư", "pgs": "Phó giáo sư"}, "trinhdo": {"ts": "Tiến sĩ"}},
    "list_columns": ["chucvu", "donvi"], "display_columns": ["ten", "chucvu", "donvi"],
}


def ans(q, cfg=CFG, df=None):
    return tq.try_answer(_staff() if df is None else df, cfg, q)


class FacetQueryTest(unittest.TestCase):
    def test_count_with_two_facets(self):
        r = ans("Phòng Kế hoạch có bao nhiêu thạc sĩ?")
        self.assertEqual(r["op"], "count")
        self.assertIn("**2**", r["text"])

    def test_count_dedup_by_pk(self):
        r = ans("Viện Nghiên cứu số có bao nhiêu nghiên cứu viên?")
        self.assertIn("**3**", r["text"])                       # 3 người (dòng trùng không tính)
        self.assertIn("bỏ dòng trùng", r["text"])

    def test_list_names_from_data(self):
        r = ans("Liệt kê các giáo sư của Viện Nghiên cứu số")
        self.assertEqual(r["op"], "list")
        self.assertIn("Ngô Bảo Châu", r["text"])
        self.assertNotIn("Đặng Thị Mai", r["text"])             # phó giáo sư KHÔNG nằm trong "giáo sư"
        self.assertIn("**1**", r["text"])

    def test_longest_value_wins(self):
        r = ans("Liệt kê các phó giáo sư")
        self.assertIn("Bùi Quang Huy", r["text"])
        self.assertNotIn("Ngô Bảo Châu", r["text"])

    def test_abbreviation_from_registry(self):
        r = ans("Có bao nhiêu PGS ở Viện Nghiên cứu số?")
        self.assertIn("**2**", r["text"])

    def test_multi_value_breakdown(self):
        r = ans("Viện Nghiên cứu số có bao nhiêu giáo sư và bao nhiêu phó giáo sư?")
        self.assertIn("Giáo sư: **1**", r["text"])
        self.assertIn("Phó giáo sư: **2**", r["text"])

    def test_rank_group_with_prefix_and_exclusion(self):
        r = ans("Phòng nào có nhiều thạc sĩ nhất?")
        self.assertEqual(r["op"], "rank_group")
        self.assertIn("Phòng Kế hoạch", r["text"].split("\n")[0])
        r2 = ans("Trong các đơn vị (không tính phòng), đơn vị nào có nhiều nhân viên nhất?")
        self.assertIsNotNone(r2)
        self.assertIn("Viện Nghiên cứu số", r2["text"].split("\n")[0])

    def test_unknown_word_declines(self):
        self.assertIsNone(ans("Phòng Kế hoạch có bao nhiêu thạc sĩ biết lái xe?"))
        self.assertIsNone(ans("Mật khẩu wifi của Phòng Tài vụ là gì?"))

    def test_single_lookup_declines(self):
        self.assertIsNone(ans("Ai là trưởng phòng Phòng Tài vụ?"))       # tra 1 người -> đường thẻ người cũ
        self.assertIsNone(ans("Lê Văn An giữ chức vụ gì?"))

    def test_diacritic_guard_nam_vs_year(self):
        # "năm 2013" không được hiểu thành giới tính "Nam"
        self.assertIsNone(ans("Có bao nhiêu nhân viên nhận học hàm năm 2013?"))
        r = ans("Có bao nhiêu nhân viên Nam?")
        self.assertIn("**7**", r["text"])

    def test_alias_in_registry_keeps_old_path(self):
        cfg = dict(CFG, column_value_aliases={"chucvu": {"viện trưởng": "Giám đốc"}})
        self.assertIsNone(ans("Có bao nhiêu viện trưởng?", cfg))

    def test_no_result_is_stated(self):
        r = ans("Liệt kê các giáo sư của Phòng Tài vụ")
        self.assertIn("Không có", r["text"])

    def test_list_without_filter_declines(self):
        self.assertIsNone(ans("Liệt kê tất cả nhân viên"))

    def test_same_phrase_in_two_columns_is_or(self):
        df = _staff()
        df.loc[df.ma == "nv2", "hocham"] = "Chuyên viên"          # cùng giá trị "Chuyên viên" nằm ở 2 cột
        r = ans("Liệt kê các chuyên viên", df=df)
        self.assertIn("Trần Thị Bình", r["text"])
        self.assertIn("Phạm Quốc Cường", r["text"])

    def test_homograph_may_is_not_count(self):
        # "học máy" (máy) không phải "mấy"; chỉ "mấy" có dấu mới là phép đếm
        self.assertIsNone(ans("Nhân viên nào ở Phòng Kế hoạch nghiên cứu về học máy?"))
        self.assertIsNotNone(ans("Phòng Kế hoạch có mấy nhân viên?"))
        self.assertIsNotNone(ans("phong ke hoach co may nhan vien"))        # không dấu vẫn hiểu

    def test_homograph_vien_is_not_unit_prefix(self):
        # "giảng viên nào" không được hiểu là "viện nào" (đơn vị)
        cfg = dict(CFG, query_nouns=["giảng viên"])
        self.assertIsNone(ans("Giảng viên nào nghiên cứu về học máy?", cfg))

    def test_followup_deictic_declines(self):
        self.assertIsNone(ans("trong số đó ai là giáo sư?"))
        self.assertIsNone(ans("Họ là những ai? giáo sư"))

    def test_stray_label_word_not_explained(self):
        self.assertIsNone(ans("Phòng Kế hoạch thành lập năm nào, có bao nhiêu nhân viên?"))
        self.assertIsNotNone(ans("Phòng Kế hoạch có bao nhiêu nhân viên có trình độ Thạc sĩ?"))

    def test_role_plus_unit_overlap_declines(self):
        # "trưởng phòng Phòng Tài vụ": chức vụ + đơn vị chồng nhau ở từ "phòng" -> không tự hiểu
        self.assertIsNone(ans("Danh sách trưởng phòng Phòng Tài vụ là ai"))

    def test_name_word_filter(self):
        r = ans("Có bao nhiêu nhân viên tên Long?")
        self.assertIn("**1**", r["text"])
        self.assertIn("tên **Long**", r["text"])
        r = ans("Liệt kê các nhân viên tên Bình ở Phòng Kế hoạch")
        self.assertIn("Trần Thị Bình", r["text"])
        self.assertIsNone(ans("Nhân viên tên là gì?"))

    def test_new_table_needs_no_code_change(self):
        df = pd.DataFrame({"id": ["a", "b", "c", "d", "e", "f"],
                           "tenhang": ["Máy A", "Máy B", "Máy C", "Máy D", "Máy E", "Máy F"],
                           "kho": ["Kho 1", "Kho 1", "Kho 1", "Kho 2", "Kho 2", "Kho 2"],
                           "loai": ["Điện", "Điện", "Cơ", "Cơ", "Cơ", "Điện"]})
        cfg = {"primary_key": "id", "name_columns": ["tenhang"], "column_labels": {"kho": "Kho", "loai": "Loại"},
               "query_nouns": ["thiết bị"], "group_columns": ["kho"]}
        r = tq.try_answer(df, cfg, "Kho 2 có bao nhiêu thiết bị loại cơ?")
        self.assertIn("**2**", r["text"])
        r = tq.try_answer(df, cfg, "Kho nào có nhiều thiết bị điện nhất?")
        self.assertIn("Kho 1", r["text"].split("\n")[0])


class AbsentEntityTest(unittest.TestCase):
    NG = pd.DataFrame({"Manganh": ["1", "2", "3"], "Tennganh": ["Ngôn ngữ Anh", "Kinh tế đầu tư", "Marketing"],
                       "Nam": [2025, 2025, 2025], "Diemchuan": [1.0, 2.0, 3.0]})
    NCFG = {"primary_key": "Manganh", "name_columns": ["Tennganh"], "entity_nouns": ["ngành"],
            "column_labels": {"Diemchuan": "Điểm chuẩn", "Nam": "Năm"}, "table_kind": "chuoi_thoi_gian"}

    def absent(self, q, **kw):
        return tq.absent_entity(self.NG, self.NCFG, q, "Nam", **kw)

    def test_absent_program(self):
        r = self.absent("Cho mình hỏi điểm chuẩn ngành Ngôn ngữ Nhật năm 2024")
        self.assertIsNotNone(r)
        self.assertIn("Ngôn ngữ Nhật", r["text"])

    def test_existing_not_flagged(self):
        self.assertIsNone(self.absent("Điểm chuẩn ngành Kinh tế đầu tư năm 2025"))
        self.assertIsNone(self.absent("Điểm chuẩn ngành Marketing xét tuyển kết hợp 2025",
                                      extra_stopwords=["xet", "tuyen", "ket", "hop"]))

    def test_lowercase_or_vague_not_flagged(self):
        self.assertIsNone(self.absent("ngành mới mở năm 2026 là gì"))
        self.assertIsNone(self.absent("điểm chuẩn ngành nào cao nhất"))

    def test_abbreviation_expanded(self):
        self.assertIsNone(self.absent("Ngành KTĐT có điểm chuẩn bao nhiêu", abbreviations={"ktđt": "Kinh tế đầu tư"}))

    def test_person_absent_and_present(self):
        df = _staff()
        r = tq.absent_entity(df, CFG, "TS Phan Thị Kim Oanh đang giữ chức vụ gì?")
        self.assertIsNotNone(r)
        self.assertIn("Phan Thị Kim Oanh", r["text"])
        self.assertIsNone(tq.absent_entity(df, CFG, "TS Lê Văn An đang giữ chức vụ gì?"))
        self.assertIsNone(tq.absent_entity(df, CFG, "thầy An dạy gì"))      # 1 tên: không kết luận


class UnexplainedTest(unittest.TestCase):
    def test_unexplained_words(self):
        u = tq.unexplained(_staff(), CFG, "Mật khẩu wifi của Phòng Tài vụ là gì vậy bạn?", known_text="Phòng Tài vụ")
        self.assertTrue({"mat", "khau", "wifi"} <= set(u))
        self.assertEqual(tq.unexplained(_staff(), CFG, "Phòng Tài vụ ở đâu?", known_text="Phòng Tài vụ"), [])


class TrendYearsTest(unittest.TestCase):
    CFGT = {"primary_key": "ma", "name_columns": ["ten"], "entity_nouns": ["mặt hàng"], "table_kind": "chuoi_thoi_gian",
            "column_labels": {"ma": "Mã", "ten": "Tên", "nam": "Năm", "gia": "Giá", "ghichu": "Ghi chú"},
            "year_column": "nam",
            "comparison_defaults": {"group_column": "kenh", "default_group_value": "Lẻ", "default_measure": "gia",
                                    "cross_entity_exclude_nonnull": ["ghichu"]}}

    def df(self):
        rows = []
        for y, g, note in [(2021, 10, None), (2022, 12, None), (2023, 24, "đã nhân đôi"), (2024, 13, None)]:
            rows.append({"ma": "x1", "ten": "Cà phê", "nam": y, "gia": float(g), "kenh": "Lẻ", "ghichu": note})
        return pd.DataFrame(rows)

    def test_trend_table_and_marked_year(self):
        r = table_ops.try_answer(self.df(), self.CFGT, "Giá cà phê từ 2021 đến 2024 biến động thế nào?",
                                 entity_pks=["x1"], year_col="nam")
        self.assertIsNotNone(r)
        self.assertEqual(r["op"], "trend_years")
        t = r["text"]
        self.assertIn("| 2021 | 10 |", t)
        self.assertIn("đã nhân hệ số", t)                       # năm 2023 đánh dấu, không so trực tiếp
        self.assertIn("từ 2021 đến 2024 tăng 3", t)
        self.assertIn("cao nhất năm 2024 (13)", t)

    def test_trend_intent_flag(self):
        self.assertTrue(table_ops.has_trend_intent("biến động thế nào"))
        self.assertFalse(table_ops.has_trend_intent("giá năm 2024"))


@unittest.skipUnless(os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                  "data/processed/tables/giangvien.csv")), "không có dữ liệu thật")
class RealDataTest(unittest.TestCase):
    def setUp(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.reg = json.load(open(os.path.join(root, "registry.json")))
        df = pd.read_csv(os.path.join(root, "data/processed/tables/giangvien.csv"))
        cfg = self.reg["giangvien"]
        self.df = df.drop(columns=[c for c in cfg.get("pii_columns", []) + cfg.get("hidden_columns", []) if c in df.columns])
        self.cfg = cfg

    def test_facets_detected_from_data(self):
        m = tq.get_meta(self.df, self.cfg, None)
        for c in ("academic_title", "degree", "position", "department", "gender"):
            self.assertIn(c, m.facets)
        for c in ("email", "name", "linh_vuc_chuyen_sau", "mobile"):
            self.assertNotIn(c, m.facets)

    def test_counts_by_distinct_email(self):
        r = tq.try_answer(self.df, self.cfg, "Có bao nhiêu giáo sư?")
        self.assertEqual(r["n"], self.df[self.df.academic_title == "Giáo sư"].email.nunique())
        r = tq.try_answer(self.df, self.cfg, "Toàn trường có bao nhiêu người giữ chức Trưởng khoa?")
        self.assertEqual(r["n"], self.df[self.df.position == "Trưởng khoa"].email.nunique())


if __name__ == "__main__":
    unittest.main()
