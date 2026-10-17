"""Đợt docfix: danh sách tài liệu thấy cả thư mục Word cũ data/raw/doc;
so sánh giá trị xung đột chéo không phân biệt hoa/thường. Chỉ đọc, không ghi dữ liệu."""
import os
import unittest
from pathlib import Path


class TestGiaTriKhacNhau(unittest.TestCase):
    def test_upload_bang_van_phan_biet_hoa_thuong(self):
        from structured_conflict_detection import _gia_tri_khac_nhau as f
        self.assertTrue(f("Hà Nội", "hà nội"))

    def test_hoa_thuong_va_khoang_trang(self):
        from structured_conflict_detection import _gia_tri_khac_nhau_cheo as f
        self.assertFalse(f("BÍ THƯ ĐẢNG ỦY - GIÁM ĐỐC ĐẠI HỌC", "Bí thư Đảng ủy - Giám đốc Đại học"))
        self.assertFalse(f("Phó Giám đốc Đại học", "Phó giám đốc  Đại học "))

    def test_khac_that_van_khac(self):
        from structured_conflict_detection import _gia_tri_khac_nhau_cheo as f
        self.assertTrue(f("Phó Giám đốc", "Phó giám đốc Đại học"))
        self.assertTrue(f("Tiến sĩ", "NGƯT.PGS.TS"))
        self.assertFalse(f(3, "3.0"))
        self.assertTrue(f(None, "x"))


class TestListFilesDocAlias(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("API_AUTH_TOKEN", "docfix-unit-test-token")
        import admin_api
        cls.a = admin_api
        cls.h = {"X-API-Key": admin_api.ADMIN_TOKEN}

    def test_thay_du_van_ban_word(self):
        doc = self.a.RAW_DOC_ALIAS
        if not doc.exists():
            self.skipTest("không có data/raw/doc")
        stems = {f.stem for f in doc.iterdir() if f.suffix.lower() in (".doc", ".docx")}
        r = self.a.app.test_client().get("/admin/files", headers=self.h)
        names = {x["base_name"]: x for x in r.get_json()["files"]}
        self.assertTrue(stems <= set(names), stems - set(names))
        for s in stems:
            self.assertEqual(names[s]["file_type"], "docx")
            self.assertTrue(names[s]["has_chunk"] and names[s]["has_md"])

    def test_find_raw_file_trong_doc(self):
        doc = self.a.RAW_DOC_ALIAS
        if not doc.exists():
            self.skipTest("không có data/raw/doc")
        s = next(f.stem for f in doc.iterdir() if f.suffix.lower() == ".docx")
        self.assertIsNotNone(self.a._find_raw_file(s, "docx"))


class TestPendingCrossLoc(unittest.TestCase):
    def test_loc_hoa_thuong_khi_doc(self):
        import json, tempfile
        import conflict_detection as c
        d = Path(tempfile.mkdtemp(prefix="pc_"))
        it = lambda a, b: {"gia_tri_van_ban": a, "gia_tri_bang": b}
        (d / "x.json").write_text(json.dumps({"base_name": "x", "items": [
            it("BÍ THƯ", "Bí thư"), it("Phó Giám đốc", "Phó giám đốc Đại học")]}), encoding="utf-8")
        old = c._PENDING_CROSS_FOLDER
        c._PENDING_CROSS_FOLDER = d
        try:
            r = c.doc_pending_cross_conflicts_web()
        finally:
            c._PENDING_CROSS_FOLDER = old
        self.assertEqual(r["tong_so"], 1)
        self.assertEqual(r["groups"][0]["items"][0]["gia_tri_van_ban"], "Phó Giám đốc")
        self.assertEqual(len(json.loads((d / "x.json").read_text())["items"]), 2)  # file gốc giữ nguyên


if __name__ == "__main__":
    unittest.main()
