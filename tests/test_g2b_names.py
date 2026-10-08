"""[G2b] Nhận diện tên thực thể có dấu câu / bí danh / đổi tên theo năm; khoảng năm; lọc phương thức; chặn "trường khác";
agent không lộ bản in gỡ lỗi. Bảng giả (tên lạ) chứng minh không phụ thuộc tên cụ thể + vài ca bắt buộc trên dữ liệu thật."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import multi_entity_matcher as M
import patterns


def _fake_matcher(extra_cfg=None):
    d = tempfile.mkdtemp(dir=str(BASE / "data" / "staging"))
    pd.DataFrame([
        {"ma": "X1", "ten": "Phân tích dữ liệu & Tối ưu (PDTU)", "nam": 2024, "loai": "Chuẩn", "diem": 25.5},
        {"ma": "X1", "ten": "Phân tích dữ liệu & Tối ưu (PDTU)/khối Kỹ thuật", "nam": 2025, "loai": "Chuẩn", "diem": 26.0},
        {"ma": "X2", "ten": "Tối ưu", "nam": 2024, "loai": "Chuẩn", "diem": 22.0},
        {"ma": "X3", "ten": "Thiết kế (ngành Mỹ thuật)", "nam": 2024, "loai": "Chuẩn", "diem": 23.0},
        {"ma": "X4", "ten": "Điêu khắc (ngành Mỹ thuật)", "nam": 2024, "loai": "Chuẩn", "diem": 24.0},
        {"ma": "X5", "ten": "Hội họa", "nam": 2024, "loai": "Chuẩn", "diem": 21.0},
        {"ma": "X6", "ten": "Hội họa**", "nam": 2024, "loai": "Chuẩn", "diem": 27.0},
        {"ma": "X7", "ten": "Truyền thông (A-COM)", "nam": 2024, "loai": "Chuẩn", "diem": 24.5},
    ]).to_csv(Path(d) / "t.csv", index=False)
    reg = {"tt": {"path": str(Path(d, "t.csv").relative_to(BASE)), "primary_key": "ma", "name_columns": ["ten"],
                  "entity_nouns": ["ngành"], "column_labels": {"diem": "Điểm chuẩn", "nam": "Năm"}, **(extra_cfg or {})}}
    (Path(d) / "r.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    try:
        return M.MultiEntityMatcher(str(Path(d) / "r.json"), base_dir=str(BASE))   # dữ liệu nạp vào RAM
    finally:
        shutil.rmtree(d, ignore_errors=True)


class TestMatchNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = _fake_matcher()

    def pks(self, q):
        return sorted({h.pk for h in self.m.match(q)})

    def test_full_name_with_punctuation(self):
        self.assertEqual(self.pks("Phân tích dữ liệu & Tối ưu (PDTU) điểm chuẩn 2024"), ["X1"])
        self.assertEqual(self.pks("điểm chuẩn Thiết kế (ngành Mỹ thuật) 2024"), ["X3"])

    def test_longest_wins_over_contained_name(self):
        # "Tối ưu" (X2) nằm trong tên dài của X1 -> chỉ X1
        self.assertEqual(self.pks("Phân tích dữ liệu & Tối ưu (PDTU) điểm chuẩn"), ["X1"])
        self.assertEqual(self.pks("điểm chuẩn ngành Tối ưu 2024"), ["X2"])

    def test_auto_aliases(self):
        self.assertEqual(self.pks("điểm chuẩn PDTU 2025"), ["X1"])
        self.assertEqual(self.pks("điểm chuẩn Phân tích dữ liệu và Tối ưu 2025"), ["X1"])
        self.assertEqual(self.pks("điểm chuẩn ngành A-COM"), ["X7"])
        self.assertEqual(self.pks("điểm chuẩn ngành A COM"), ["X7"])
        self.assertEqual(self.pks("điểm chuẩn ngành ACOM"), ["X7"])

    def test_ambiguous_alias_dropped(self):
        # "ngành Mỹ thuật" thuộc 2 mã -> không thành bí danh (không đoán)
        self.assertNotIn("nganh my thuat", self.m.name_aliases("tt", "X3"))
        self.assertEqual(self.pks("điểm chuẩn ngành Mỹ thuật 2024"), [])

    def test_star_is_meaningful(self):
        self.assertEqual(self.pks("điểm chuẩn Hội họa** 2024"), ["X6"])
        self.assertEqual(self.pks("điểm chuẩn ngành Hội họa 2024"), ["X5"])

    def test_renamed_rows_same_pk(self):
        self.assertEqual(self.pks("Phân tích dữ liệu & Tối ưu (PDTU)/khối Kỹ thuật 2025"), ["X1"])

    def test_admin_aliases_and_flag(self):
        m = _fake_matcher({"entity_aliases": {"X5": ["vẽ tranh"]}})
        self.assertEqual(sorted({h.pk for h in m.match("điểm chuẩn ngành vẽ tranh")}), ["X5"])


class TestRealNganh(unittest.TestCase):
    """Ca bắt buộc người dùng nêu 08/10 (registry staging)."""
    @classmethod
    def setUpClass(cls):
        cls.m = M.MultiEntityMatcher(str(BASE / "data/staging/gdB/registry_gdB.json"), base_dir=str(BASE))

    def pks(self, q):
        return sorted({h.pk for h in self.m.match(q) if h.table == "nganh"})

    def test_required(self):
        self.assertEqual(self.pks("Quản trị điều hành thông minh (E-SOM) điểm chuẩn 2026"), ["EP07"])
        self.assertEqual(self.pks("Định phí Bảo hiểm & Quản trị rủi ro (Actuary) điểm chuẩn 2025"), ["EP02"])
        self.assertEqual(self.pks("Định phí Bảo hiểm & Quản trị rủi ro (Actuary) EP02 điểm chuẩn 2025"), ["EP02"])
        self.assertEqual(self.pks("Khởi nghiệp và phát triển kinh doanh (BBAE) điểm chuẩn 2025"), ["EP01"])
        self.assertEqual(self.pks("điểm chuẩn BBAE 2026"), ["EP01"])
        self.assertEqual(self.pks("Điểm chuẩn ngành Bảo hiểm năm 2025"), ["7340204"])

    def test_weak_key_in_list(self):
        self.assertEqual(self.pks("So sánh điểm chuẩn năm 2022 của các ngành Kinh tế quốc tế và Marketing"),
                         ["7310106", "7340115"])
        self.assertEqual(self.pks("so sánh ngành Luật và Marketing 2024"), ["7340115", "7380101"])
        self.assertEqual(self.pks("kỷ luật và khen thưởng sinh viên"), [])
        self.assertEqual(self.pks("chiến lược marketing và luật kinh tế"), ["7380107"])

    def test_every_name_found(self):
        df = self.m.dataframe("nganh")
        for pk, n in df[["Manganh", "Tennganh"]].drop_duplicates().itertuples(index=False):
            self.assertIn(str(pk).strip(), self.pks(f"{n} điểm chuẩn"), n)


class TestYearsAndFilters(unittest.TestCase):
    def test_year_range(self):
        self.assertEqual(patterns.extract_years("từ năm 2021 đến năm 2024"), ["2021", "2022", "2023", "2024"])
        self.assertEqual(patterns.extract_years("2021 đến hết năm 2023"), ["2021", "2022", "2023"])
        self.assertEqual(patterns.extract_years("năm 2024 và 2025"), ["2024", "2025"])


class TestApiGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import api8018
        cls.a = api8018

    def test_categorical_filter(self):
        a = self.a
        cfg = {"column_labels": {"diem": "Điểm chuẩn", "loai": "Phương thức xét tuyển"},
               "categorical_filters": {"loai": {"chuẩn": "Chuan", "xét tuyển kết hợp": "XTKH", "xtkh": "XTKH"}}}
        df = pd.DataFrame({"loai": ["Chuẩn", "XTKH1", "XTKH2"], "diem": [1, 2, 3]})
        f = lambda q: list(a.apply_categorical_filters(df, cfg, q)[0].loai)
        self.assertEqual(f("điểm chuẩn ngành X 2024"), ["Chuẩn", "XTKH1", "XTKH2"])     # "chuẩn" của nhãn cột
        self.assertEqual(f("điểm chuẩn phương thức Chuẩn ngành X"), ["Chuẩn"])
        self.assertEqual(f("phương thức xét tuyển kết hợp ngành X"), ["XTKH1", "XTKH2"])
        cfg["comparison_defaults"] = {"group_column": "loai"}
        self.assertEqual(f("điểm chuẩn XTKH1 ngành X 2024"), ["XTKH1"])
        self.assertEqual(f("điểm chuẩn ngành X 2024"), ["Chuẩn", "XTKH1", "XTKH2"])

    def test_other_university_not_major_name(self):
        a = self.a
        self.assertFalse(a.mentions_other_university("So sánh điểm chuẩn ngành Thương mại điện tử và Quản lý công 2025"))
        self.assertTrue(a.mentions_other_university("Điểm chuẩn Đại học Thương mại năm 2025"))
        self.assertTrue(a.mentions_other_university("Học phí trường Bách Khoa"))

    def test_agent_debug_output_hidden(self):
        a = self.a
        dump = "| Manganh | Tennganh |\n| EP01 | X | nan |\nKiểu dữ liệu cột Nam: int64\nCác năm: [2015 2016 2017]"
        out = a._agent_safe_observation(dump, "điểm chuẩn ngành X 2025")
        self.assertNotIn("nan", out)
        self.assertNotIn("int64", out)
        ok = "Các năm có dữ liệu: [2018 2019 2020 2021]"
        self.assertEqual(a._agent_safe_observation(ok, "q"), ok)


if __name__ == "__main__":
    unittest.main()
