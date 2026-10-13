"""[GĐ-B5] table_ops: đếm/so sánh/cao nhất/trung bình bằng code — không cần Ollama.

Registry: TEST_REGISTRY, nếu không có thì data/staging/gdB/registry_gdB.json (có
comparison_defaults), nếu không có nữa thì registry.json + comparison_defaults mẫu.
Kiểm tra CƠ CHẾ trên dữ liệu bảng ngành thật (chỉ đọc).
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from multi_entity_matcher import MultiEntityMatcher, normalize_vn
import table_ops

_SAMPLE_COMP = {
    "group_column": "LoaiXetTuyen", "default_group_value": "Chuẩn",
    "default_group_note": "Kết quả tính theo phương thức Chuẩn. Các phương thức XTKH có điểm riêng.",
    "group_aliases": {"xét tuyển kết hợp": "XTKH*", "thpt": "Chuẩn"},
    "cross_entity_exclude_nonnull": ["GhiChuHeSo"],
    "cross_entity_exclude_note": "Không tính các dòng điểm đã nhân hệ số môn.",
}


def _registry_path() -> str:
    for p in (os.getenv("TEST_REGISTRY"), str(BASE / "data/staging/gdB/registry_gdB.json")):
        if p and Path(p).exists():
            return p
    return str(BASE / "registry.json")


class TestTableOps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = MultiEntityMatcher(_registry_path(), base_dir=str(BASE))
        cls.cfg = dict(cls.m.registry["nganh"])
        cls.cfg.setdefault("comparison_defaults", _SAMPLE_COMP)
        cls.cfg.setdefault("entity_nouns", ["ngành", "chuyên ngành"])
        cls.df = cls.m.dataframe_safe("nganh")
        vocab = set()
        for c in cls.df.columns:
            vocab |= set(re.findall(r"[a-z0-9]+", normalize_vn(c)))
            vocab |= set(re.findall(r"[a-z0-9]+", normalize_vn(cls.cfg["column_labels"].get(c, ""))))
            if cls.df[c].nunique() <= 300:
                for v in cls.df[c].dropna().unique():
                    vocab |= set(re.findall(r"[a-z0-9]+", normalize_vn(str(v))))
        cls.vocab = vocab

    def ask(self, q, pks=None):
        if pks is None:
            pks = [h.pk for h in self.m.match(q) if h.table == "nganh"]
        return table_ops.try_answer(self.df, self.cfg, q, entity_pks=pks, vocab=self.vocab)

    def _expected_max(self, year):
        d = self.df[(self.df.Nam == year) & (self.df.LoaiXetTuyen == "Chuẩn")
                    & self.df.GhiChuHeSo.isna()]
        return d.loc[d.Diemchuan.idxmax()]

    def test_max_across_entities_default_group_and_exclusion(self):
        r = self.ask("Ngành nào có điểm chuẩn cao nhất năm 2024?", pks=[])
        self.assertEqual(r["op"], "max")
        best = self._expected_max(2024)
        self.assertIn(str(best.Tennganh), r["text"].split("\n")[0])
        self.assertIn("Chuẩn", r["text"])
        self.assertIn("XTKH", r["text"])          # ghi chú phương thức kết hợp
        self.assertIn("hệ số", r["text"])         # nói rõ đã bỏ dòng nhân hệ số
        top_line = r["text"].split("\n")[0]
        self.assertNotIn("37.49", top_line)       # dòng nhân hệ số không được thắng

    def test_compare_two_entities_same_year_same_group(self):
        r = self.ask("Ngành Kinh tế quốc tế và Ngôn ngữ Anh ngành nào điểm chuẩn cao hơn năm 2024?")
        self.assertEqual(r["op"], "compare")
        t = r["text"]
        self.assertIn("2024 · XTKH1", t)
        self.assertIn("2024 · Chuẩn", t)
        self.assertIn("không so trực tiếp", t)    # Chuẩn NNA là điểm nhân hệ số
        self.assertNotIn("35.6 → ", t)

    def test_count_distinct_group_per_year(self):
        r = self.ask("Năm nào ngành Ngôn ngữ Anh có nhiều nhóm xét tuyển XTKH nhất và có bao nhiêu nhóm?")
        self.assertIsNotNone(r)
        d = self.df[(self.df.Manganh == "7220201") & self.df.LoaiXetTuyen.str.startswith("XTKH")]
        cnt = d.groupby("Nam").LoaiXetTuyen.nunique()
        self.assertIn(f"**{int(cnt.idxmax())}**", r["text"])
        self.assertIn(f"**{int(cnt.max())}**", r["text"])
        self.assertNotIn("Name:", r["text"])
        self.assertNotIn("dtype", r["text"])

    def test_explicit_group_respected(self):
        r = self.ask("So sánh điểm chuẩn ngành Kinh tế quốc tế và Ngôn ngữ Anh năm 2024 theo xét tuyển kết hợp")
        self.assertEqual(r["op"], "compare")
        self.assertNotIn("Chuẩn:", r["text"])
        self.assertIn("XTKH1", r["text"])

    def test_diem_chuan_not_read_as_group(self):
        self.assertIsNone(table_ops.detect_group_values("Điểm chuẩn ngành CNTT 2024", self.df, self.cfg))
        self.assertEqual(table_ops.detect_group_values("điểm chuẩn theo XTKH1", self.df, self.cfg), ["XTKH1"])
        g = table_ops.detect_group_values("điểm chuẩn xtkh", self.df, self.cfg)
        self.assertTrue(g and all(v.startswith("XTKH") for v in g) and len(g) >= 2)

    def test_count_threshold(self):
        r = self.ask("Có bao nhiêu ngành có điểm chuẩn trên 28 năm 2025?", pks=[])
        d = self.df[(self.df.Nam == 2025) & (self.df.LoaiXetTuyen == "Chuẩn")
                    & self.df.GhiChuHeSo.isna() & (self.df.Diemchuan > 28)]
        self.assertEqual(r["op"], "count")
        self.assertIn(f"**{d.Tennganh.nunique()}**", r["text"])

    def test_unknown_criterion_falls_back(self):
        self.assertIsNone(self.ask("Ngành nào có học phí cao nhất năm 2024?", pks=[]))
        self.assertIsNone(self.ask("Ngành nào có tỷ lệ việc làm cao nhất năm 2024?", pks=[]))

    def test_ambiguous_falls_back(self):
        self.assertIsNone(self.ask("Ngành nào có điểm chuẩn cao nhất?", pks=[]))   # không nêu năm
        self.assertIsNone(self.ask("Điểm chuẩn ngành nào cao nhất năm 2030?", pks=[]))
        self.assertIsNone(self.ask("Điểm chuẩn ngành Công nghệ thông tin 2025"))   # không tính toán

    def test_group_target(self):
        r = self.ask("Điểm chuẩn ngành Ngôn ngữ Anh theo phương thức XTKH năm 2024 nhóm nào cao nhất?")
        if not (self.cfg.get("comparison_defaults") or {}).get("group_nouns"):
            self.skipTest("registry chưa có group_nouns")
        self.assertIn("**XTKH1**", r["text"].split("\n")[0])
        # so giữa các phương thức khi không nêu nhóm -> thang khác nhau -> agent
        self.assertIsNone(self.ask("Phương thức nào có điểm chuẩn cao nhất ngành Kinh tế quốc tế năm 2024?"))

    # ---------- [GĐ-B8] A1/A2 ----------
    def test_single_word_measure(self):
        r = self.ask("ngành nào có điểm cao nhất năm 2024", pks=[])
        self.assertEqual(r["op"], "max")
        self.assertEqual(r["text"].split("\n")[0], self.ask("Ngành nào có điểm chuẩn cao nhất năm 2024?", pks=[])["text"].split("\n")[0])

    def test_single_word_ambiguous_not_guessed(self):
        labels = {"A": "Điểm thi", "B": "Điểm chuẩn"}
        self.assertEqual(table_ops._single_word_measure("diem cao nhat", ["A", "B"], labels), [])
        self.assertEqual(table_ops._single_word_measure("diem cao nhat", ["B"], labels), ["B"])

    def test_default_measure(self):
        if not (self.cfg.get("comparison_defaults") or {}).get("default_measure"):
            self.skipTest("registry chưa có default_measure")
        r = self.ask("ngành nào cao nhất năm 2024", pks=[])
        self.assertEqual(r["op"], "max")
        self.assertIn("Tính theo điểm chuẩn", r["text"])
        self.assertNotIn("37.49", r["text"].split("\n")[0])
        # nhóm XTKH vẫn đi nhánh đếm nhóm, không bị cột mặc định chen vào
        r2 = self.ask("Năm nào ngành Ngôn ngữ Anh có nhiều nhóm XTKH nhất?")
        self.assertNotIn("Tính theo", r2["text"])

    def test_compare_years_one_entity(self):
        # [cq1] 1 ngành × 2 năm: giá trị + chênh lệch, theo phương thức mặc định; hệ số khác nhau → không tính chênh lệch
        r = self.ask("So sánh điểm chuẩn ngành Kiểm toán năm 2025 và năm 2024")
        self.assertEqual(r["op"], "compare_years")
        self.assertIn("27.79", r["text"]); self.assertIn("28.38", r["text"]); self.assertIn("0.59", r["text"])
        r = self.ask("Điểm chuẩn ngành Kiểm toán năm 2025 tăng hay giảm so với năm 2024?")
        self.assertIn("tăng", r["text"])
        r = self.ask("So sánh điểm chuẩn ngành Ngôn ngữ Anh năm 2024 và năm 2025")
        self.assertIn("không so trực tiếp", r["text"])
        self.assertNotIn("cao hơn", r["text"])
        r = self.ask("So sánh điểm chuẩn ngành Ngôn ngữ Anh năm 2024 và năm 2023 phương thức XTKH1")
        self.assertIn("2.96", r["text"])
        self.assertIsNone(self.ask("Điểm chuẩn ngành Kiểm toán năm 2025"))               # không phải so sánh


class TestAbsentGroupValue(unittest.TestCase):
    """[q1] câu có/không về phương thức không có trong dòng của thực thể/năm (eval #21)."""
    @classmethod
    def setUpClass(cls):
        m = MultiEntityMatcher(_registry_path(), base_dir=str(BASE))
        cls.cfg = dict(m.registry["nganh"])
        cls.cfg.setdefault("comparison_defaults", dict(_SAMPLE_COMP, group_nouns=["nhóm", "phương thức"]))
        cls.cfg.setdefault("entity_nouns", ["ngành"])
        df = m.dataframe_safe("nganh")
        cls.d15 = df[(df.Manganh.astype(str) == "7220201") & (df.Nam == 2015)]
        cls.d24 = df[(df.Manganh.astype(str) == "7220201") & (df.Nam == 2024)]

    def f(self, q, d):
        return table_ops.absent_group_value_answer(q, d, self.cfg, "Nam")

    def test_absent_value_answered(self):
        out = self.f("Ngành Ngôn ngữ Anh năm 2015 có xét tuyển bằng phương thức Đánh giá năng lực không nếu có "
                     "điểm chuẩn là bao nhiêu?", self.d15)
        self.assertIn("không có phương thức **Đánh giá năng lực**", out)
        self.assertIn("Chuẩn", out)
        out = self.f("Ngôn ngữ Anh 2015 có phương thức xét tuyển kết hợp không?", self.d15)
        self.assertIn("**xét tuyển kết hợp**", out)

    def test_present_or_unclear_left_to_normal_path(self):
        for q, d in [("Ngôn ngữ Anh 2015 có phương thức Chuẩn không?", self.d15),
                     ("Ngôn ngữ Anh 2024 có phương thức xét tuyển kết hợp không?", self.d24),
                     ("Ngôn ngữ Anh 2024 có phương thức thi THPT không?", self.d24),
                     ("Ngôn ngữ Anh 2024 có phương thức xét tuyển nào?", self.d24),
                     ("Ngôn ngữ Anh 2024 có phương thức xét tuyển không?", self.d24),
                     ("Ngôn ngữ Anh 2024 phương thức Đánh giá năng lực điểm bao nhiêu", self.d24),
                     ("Ngôn ngữ Anh 2024 có nhóm ngành kinh tế không?", self.d24)]:
            self.assertIsNone(self.f(q, d), q)


class TestMissingYears(unittest.TestCase):
    """[y2030] năm được hỏi không có trong dòng của thực thể → 0-LLM, nêu các năm hiện có (trước: agent cả bảng)."""
    @classmethod
    def setUpClass(cls):
        m = MultiEntityMatcher(_registry_path(), base_dir=str(BASE))
        cls.cfg = dict(m.registry["nganh"])
        cls.cfg.setdefault("entity_nouns", ["ngành"])
        df = m.dataframe_safe("nganh")
        cls.cntt = df[df.Manganh.astype(str) == "7480201"]
        cls.years = sorted({int(y) for y in cls.cntt.Nam.dropna()})

    def f(self, q, years, d=None):
        return table_ops.missing_years_answer(q, self.cntt if d is None else d, self.cfg, years, "Nam")

    def test_future_year(self):
        out = self.f("Điểm chuẩn Công nghệ thông tin 2030", ["2030"])
        self.assertIn("**2030**", out)
        self.assertIn("Công nghệ thông tin", out)
        self.assertIn(f"{self.years[0]}–{self.years[-1]}", out)
        self.assertIn("điểm chuẩn", out)                      # nhãn cột được hỏi, chữ thường giữa câu
        self.assertNotRegex(out, r"\d+\.\d+")                # không bịa / không in số liệu

    def test_present_year_left_to_normal_path(self):
        self.assertIsNone(self.f("Điểm chuẩn CNTT 2025", ["2025"]))
        self.assertIsNone(self.f("Điểm chuẩn CNTT 2025 và 2030", ["2025", "2030"]))   # còn 1 năm có dữ liệu
        self.assertIsNone(self.f("Điểm chuẩn CNTT", []))
        self.assertIsNone(self.f("Điểm chuẩn CNTT 2030", ["2030"], self.cntt.iloc[0:0]))


if __name__ == "__main__":
    unittest.main()
