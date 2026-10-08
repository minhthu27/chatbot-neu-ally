"""[G2c] So sánh N (>= 3) thực thể bằng code — bảng giả, tên cột lạ: chứng minh chỉ đọc registry, áp dụng cho bảng khác."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import table_ops as T

# bảng "giá vé" giả: 4 tuyến, theo năm + hạng ghế; 1 dòng bị loại trừ (ghi chú khuyến mãi)
DF = pd.DataFrame([
    {"ma": "R1", "tuyen": "Hà Nội Huế", "nam": 2024, "hang": "Thường", "gia": 500, "ghichu": None},
    {"ma": "R2", "tuyen": "Hà Nội Vinh", "nam": 2024, "hang": "Thường", "gia": 300, "ghichu": None},
    {"ma": "R3", "tuyen": "Hà Nội Đà Nẵng", "nam": 2024, "hang": "Thường", "gia": 700, "ghichu": "giá khuyến mãi"},
    {"ma": "R4", "tuyen": "Hà Nội Hải Phòng", "nam": 2024, "hang": "Thường", "gia": 150, "ghichu": None},
    {"ma": "R1", "tuyen": "Hà Nội Huế", "nam": 2025, "hang": "Thường", "gia": 550, "ghichu": None},
    {"ma": "R2", "tuyen": "Hà Nội Vinh", "nam": 2025, "hang": "Thường", "gia": 320, "ghichu": None},
    {"ma": "R1", "tuyen": "Hà Nội Huế", "nam": 2024, "hang": "VIP", "gia": 900, "ghichu": None},
])
CFG = {"primary_key": "ma", "name_columns": ["tuyen"], "entity_nouns": ["tuyến"],
       "column_labels": {"ma": "Mã tuyến", "tuyen": "Tuyến", "nam": "Năm", "hang": "Hạng ghế", "gia": "Giá vé",
                         "ghichu": "Ghi chú"},
       "comparison_defaults": {"group_column": "hang", "default_measure": "gia",
                               "cross_entity_exclude_nonnull": ["ghichu"],
                               "cross_entity_exclude_note": "Không tính giá khuyến mãi."}}


def ask(q, pks, df=DF, cfg=CFG, year_col="nam"):
    return T.try_answer(df, cfg, q, entity_pks=pks, year_col=year_col)


class TestCompareN(unittest.TestCase):
    def test_four_entities(self):
        r = ask("So sánh giá vé hạng Thường năm 2024 của Hà Nội Huế, Hà Nội Vinh, Hà Nội Đà Nẵng và Hà Nội Hải Phòng",
                ["R1", "R2", "R3", "R4"])
        self.assertIsNotNone(r)
        t = r["text"]
        self.assertEqual(r["op"], "compare")
        for v in ("500", "300", "700", "150"):
            self.assertIn(v, t)
        self.assertIn("cao nhất **Hà Nội Huế**", t)          # R3 (700) bị loại trừ -> không xếp hạng
        self.assertIn("thấp nhất **Hà Nội Hải Phòng**", t)
        self.assertIn("chênh 350", t)
        self.assertIn("không so trực tiếp", t)
        self.assertIn("Không tính giá khuyến mãi", t)
        self.assertNotIn("VIP", t)                           # hạng được hỏi = Thường

    def test_missing_entity_in_year(self):
        r = ask("So sánh giá vé năm 2025 của Hà Nội Huế, Hà Nội Vinh và Hà Nội Hải Phòng", ["R1", "R2", "R4"])
        self.assertIn("Hà Nội Hải Phòng không có dữ liệu", r["text"])
        self.assertIn("cao nhất **Hà Nội Huế**", r["text"])

    def test_no_year_column(self):
        df = DF[DF.nam == 2024].drop(columns=["nam", "hang"])
        cfg = {**CFG, "comparison_defaults": {"default_measure": "gia"}}
        r = ask("So sánh giá vé của Hà Nội Huế, Hà Nội Vinh và Hà Nội Hải Phòng", ["R1", "R2", "R4"], df, cfg, "")
        self.assertIsNotNone(r)
        self.assertIn("cao nhất **Hà Nội Huế**", r["text"])

    def test_no_numeric_column_not_applicable(self):
        df = pd.DataFrame({"ma": ["A", "B", "C"], "ten": ["An", "Bình", "Chi"], "khoa": ["X", "Y", "Z"]})
        cfg = {"primary_key": "ma", "name_columns": ["ten"], "column_labels": {"khoa": "Khoa"}}
        self.assertIsNone(T.try_answer(df, cfg, "So sánh An, Bình và Chi", entity_pks=["A", "B", "C"], year_col=""))

    def test_limit(self):
        cfg = {**CFG, "comparison_defaults": {**CFG["comparison_defaults"], "max_compare_entities": 3}}
        self.assertIsNone(ask("So sánh giá vé hạng Thường năm 2024 của 4 tuyến", ["R1", "R2", "R3", "R4"], cfg=cfg))

    def test_two_entities_unchanged_path(self):
        r = ask("So sánh giá vé hạng Thường năm 2024 của Hà Nội Huế và Hà Nội Vinh", ["R1", "R2"])
        self.assertIn("cao hơn", r["text"])                   # vẫn là đầu ra của _compare_two


if __name__ == "__main__":
    unittest.main()
