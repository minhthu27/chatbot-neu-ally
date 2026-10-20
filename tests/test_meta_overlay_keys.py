"""[meta2-S0] Khóa lớp phủ danh mục (data/catalog/catalog_overlay.json) phải ứng với source_file thật.

Khóa lệch làm mục lớp phủ mất tác dụng LẶNG LẼ (văn bản rơi về nhóm "khác", tên in hoa từ tieu_de, mất bí danh) — test
này kiểm cơ chế BÁO CÁO khóa lệch (không sửa dữ liệu). Không gọi LLM / embedding.
"""
import json
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import corpus_catalog as cc  # noqa: E402


def _real_source_files() -> list:
    d = BASE / "data" / "processed" / "chunks"
    return sorted(p.stem for p in d.glob("*.json") if ".bak" not in p.name and "before" not in p.name)


class TestOverlayKeyReport(unittest.TestCase):
    def test_detects_orphan_key_and_suggests(self):
        ov = {"docs": {"Quy che dao tao 2025": {}, "doc_ok": {}}}
        rep = cc.overlay_key_report(ov, ["doc_ok", "Quy che dao tao 2025 (ban moi)", "van_ban_moi"])
        self.assertEqual(rep["khoa_khong_khop"], ["Quy che dao tao 2025"])
        self.assertEqual(rep["goi_y"], {"Quy che dao tao 2025": "Quy che dao tao 2025 (ban moi)"})
        self.assertEqual(sorted(rep["van_ban_chua_co_lop_phu"]), ["Quy che dao tao 2025 (ban moi)", "van_ban_moi"])

    def test_clean_overlay_reports_nothing(self):
        rep = cc.overlay_key_report({"docs": {"a": {}, "b": {}}}, ["a", "b"])
        self.assertEqual((rep["khoa_khong_khop"], rep["van_ban_chua_co_lop_phu"], rep["goi_y"]), ([], [], {}))

    def test_empty_or_missing_overlay(self):
        self.assertEqual(cc.overlay_key_report({}, ["a"])["van_ban_chua_co_lop_phu"], ["a"])
        self.assertEqual(cc.overlay_key_report(None, [])["khoa_khong_khop"], [])

    def test_real_overlay_is_checked_against_real_chunks(self):
        """Lớp phủ thật đối chiếu với file chunk thật: mọi khóa lệch phải được BÁO (kèm gợi ý nếu có).
        Không khẳng định lớp phủ sạch — chỉ khẳng định cơ chế phát hiện đúng: khóa báo lệch ⇔ không có file chunk tương ứng."""
        p = BASE / "data" / "catalog" / "catalog_overlay.json"
        if not p.exists():
            self.skipTest("không có lớp phủ")
        ov = json.loads(p.read_text(encoding="utf-8"))
        sfs = _real_source_files()
        rep = cc.overlay_key_report(ov, sfs)
        for k in ov["docs"]:
            self.assertEqual(k in rep["khoa_khong_khop"], k not in sfs, k)
        for k, s in rep["goi_y"].items():
            self.assertIn(s, sfs)


if __name__ == "__main__":
    unittest.main()
