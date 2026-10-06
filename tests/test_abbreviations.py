"""[N1/V3.2] Mở rộng viết tắt trước matcher (patterns.expand_abbreviations)."""
import json
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import patterns
from multi_entity_matcher import MultiEntityMatcher

ABBR = {"cntt": "Công nghệ thông tin", "httt": "Hệ thống thông tin",
        "htttql": "Hệ thống thông tin quản lý", "tmđt": "Thương mại điện tử",
        "kt": "Kinh tế"}


class TestExpandAbbreviations(unittest.TestCase):
    def test_basic_case_insensitive(self):
        out = patterns.expand_abbreviations("Điểm chuẩn CNTT 2025", ABBR)
        self.assertEqual(out, "Điểm chuẩn Công nghệ thông tin (CNTT) 2025")
        out = patterns.expand_abbreviations("điểm chuẩn cntt", ABBR)
        self.assertIn("Công nghệ thông tin (cntt)", out)

    def test_word_boundary(self):
        self.assertEqual(patterns.expand_abbreviations("xcntt abc", ABBR), "xcntt abc")

    def test_longest_first(self):
        out = patterns.expand_abbreviations("HTTTQL lấy bao nhiêu điểm", ABBR)
        self.assertEqual(out, "Hệ thống thông tin quản lý (HTTTQL) lấy bao nhiêu điểm")

    def test_vietnamese_letter(self):
        out = patterns.expand_abbreviations("ngành TMĐT", ABBR)
        self.assertEqual(out, "ngành Thương mại điện tử (TMĐT)")

    def test_short_key_ignored(self):
        self.assertEqual(patterns.expand_abbreviations("ngành KT", ABBR), "ngành KT")

    def test_already_full_name(self):
        q = "Công nghệ thông tin (CNTT) điểm chuẩn"
        self.assertEqual(patterns.expand_abbreviations(q, ABBR), q)

    def test_bad_config(self):
        self.assertEqual(patterns.expand_abbreviations("CNTT", None), "CNTT")
        self.assertEqual(patterns.expand_abbreviations("CNTT", {"cntt": 1}), "CNTT")

    def test_config_targets_exist_in_nganh(self):
        """Mọi tên đầy đủ trong general_config.json phải khớp được 1 ngành thật."""
        cfg = json.loads((BASE / "general_config.json").read_text(encoding="utf-8"))
        matcher = MultiEntityMatcher(str(BASE / "registry.json"), base_dir=str(BASE))
        for abbr, full in (cfg.get("abbreviations") or {}).items():
            q = patterns.expand_abbreviations(f"điểm chuẩn {abbr.upper()} năm 2025",
                                              cfg["abbreviations"])
            tables = {h.table for h in matcher.match(q)}
            self.assertIn("nganh", tables, f"{abbr} -> {full}: không khớp bảng nganh ({q})")


if __name__ == "__main__":
    unittest.main()
