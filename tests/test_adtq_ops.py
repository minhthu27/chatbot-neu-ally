"""[adtq] table_ops: "năm nào (điểm chuẩn) cao nhất, năm nào thấp nhất, chênh nhau bao nhiêu" (không nêu năm) = mọi năm có dữ
liệu của 1 thực thể, tính bằng code theo phương thức mặc định."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import table_ops  # noqa: E402

DF = pd.DataFrame([
    {"ma": "K1", "ten": "Gốm sứ", "nam": y, "pt": p, "diem": d}
    for y, p, d in [(2021, "Chuẩn", 24.0), (2022, "Chuẩn", 26.5), (2023, "Chuẩn", 25.0), (2022, "KH", 30.0)]
])
CFG = {"primary_key": "ma", "name_columns": ["ten"], "table_kind": "chuoi_thoi_gian", "entity_nouns": ["ngành"],
       "column_labels": {"diem": "Điểm chuẩn", "nam": "Năm", "pt": "Phương thức"},
       "comparison_defaults": {"group_column": "pt", "default_group_value": "Chuẩn", "default_measure": "diem"}}


class YearExtremeTest(unittest.TestCase):
    def test_pattern(self):
        self.assertTrue(table_ops.has_trend_intent("năm nào điểm chuẩn cao nhất"))
        self.assertTrue(table_ops.has_trend_intent("năm nào có điểm thấp nhất"))
        self.assertFalse(table_ops.has_trend_intent("ngành nào điểm chuẩn cao nhất năm 2024"))

    def test_all_years_hilo(self):
        r = table_ops.try_answer(DF, CFG, "ngành gốm sứ năm nào điểm chuẩn cao nhất, năm nào thấp nhất, chênh nhau bao nhiêu",
                             entity_pks=["K1"], year_col="nam", relative_years=True, vocab={"gom", "su"})
        self.assertIsNotNone(r)
        self.assertIn("2022", r["text"])
        self.assertIn("2021", r["text"])
        self.assertNotIn("30", r["text"].split("Ghi chú")[0].replace("2023", ""))   # phương thức KH không lẫn vào


if __name__ == "__main__":
    unittest.main()
