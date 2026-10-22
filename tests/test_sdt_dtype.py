"""[sdt] SĐT không bị mất số 0 đầu: preview→update của admin không ghi '.0'; _sp_val sửa SĐT lỡ lưu dạng số.
Dùng bảng tạm (monkeypatch admin_api.BASE), KHÔNG đụng registry/CSV thật, KHÔNG gọi chatbot."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path


class TestAdminPreviewUpdateKeepsPhone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("API_AUTH_TOKEN", "k1-unit-test-token")
        import admin_api
        cls.a = admin_api
        cls.h = {"X-API-Key": admin_api.ADMIN_TOKEN}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sdt_test_"))
        self._base = self.a.BASE
        self.a.BASE = self.tmp
        (self.tmp / "t.csv").write_text(
            "ten,mobile,nam\nAn,0966100689,2009\nBình,,2010\nCường,0945364668,\n", encoding="utf-8")
        (self.tmp / "registry.json").write_text(
            json.dumps({"t": {"path": "t.csv", "primary_key": "ten"}}), encoding="utf-8")
        self.c = self.a.app.test_client()

    def tearDown(self):
        self.a.BASE = self._base
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_preview_keeps_text(self):
        r = self.c.get("/admin/table-preview?name=t&all=1", headers=self.h).get_json()
        self.assertEqual([x["mobile"] for x in r["rows"]], ["0966100689", "", "0945364668"])
        self.assertEqual([x["nam"] for x in r["rows"]], ["2009", "2010", ""])

    def test_preview_then_update_roundtrip(self):
        r = self.c.get("/admin/table-preview?name=t&all=1", headers=self.h).get_json()
        r["rows"][0]["ten"] = "An B"                       # sửa một ô khác
        u = self.c.post("/admin/table-update", headers=self.h,
                        json={"name": "t", "columns": r["columns"], "rows": r["rows"]})
        self.assertEqual(u.status_code, 200)
        txt = (self.tmp / "t.csv").read_text(encoding="utf-8")
        self.assertNotIn(".0", txt)
        self.assertIn("An B,0966100689,2009", txt)
        self.assertIn("Bình,,2010", txt)


class TestSpValPhone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("API_AUTH_TOKEN", "k1-unit-test-token")
        import api8018
        cls.m = api8018

    def test_phone_column_fixed(self):
        f = self.m._sp_val
        self.assertEqual(f({"mobile": "966986689.0"}, "mobile"), "0966986689")
        self.assertEqual(f({"mobile": 966986689.0}, "mobile"), "0966986689")
        self.assertEqual(f({"mobile": "0966986689"}, "mobile"), "0966986689")
        self.assertEqual(f({"mobile": "02438695"}, "mobile"), "02438695")

    def test_other_columns_untouched(self):
        f = self.m._sp_val
        self.assertEqual(f({"hotel_id": "966986689.0"}, "hotel_id"), "966986689.0")
        self.assertEqual(f({"nam": "2009.0"}, "nam"), "2009.0")
        self.assertEqual(f({"ma": "912345678"}, "ma"), "912345678")


if __name__ == "__main__":
    unittest.main()
