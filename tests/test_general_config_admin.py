"""[A6] Unit test sửa general_config.json từ admin (GET/POST /admin/general-config).

Dùng file tạm — KHÔNG đụng general_config.json / approved_answers.json thật,
KHÔNG gọi chatbot (ca /apply trỏ tới cổng đóng -> 502).
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

GOOD = {
    "version": 1,
    "followup_rules": {"keywords": ["đó"], "pronouns": ["thầy ấy"]},
    "pii_keywords": ["dia chi nha"],
    "thresholds": {"duyet_similarity": 0.88, "lien_quan_similarity": 0.45},
    "matcher": {"enable_direct_table_answer": True},
    "abbreviations": {"cntt": "Công nghệ thông tin"},
}


class TestGeneralConfigAdmin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("API_AUTH_TOKEN", "k1-unit-test-token")
        import admin_api  # noqa: E402
        cls.a = admin_api
        cls.h = {"X-API-Key": admin_api.ADMIN_TOKEN}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gc_test_"))
        self._orig = (self.a.GC_PATH, self.a.k2.APPROVED_PATH)
        self.a.GC_PATH = self.tmp / "general_config.json"
        self.a.k2.APPROVED_PATH = self.tmp / "approved_answers.json"
        self.a.GC_PATH.write_text(json.dumps(GOOD, ensure_ascii=False, indent=2), encoding="utf-8")
        self.c = self.a.app.test_client()

    def tearDown(self):
        self.a.GC_PATH, self.a.k2.APPROVED_PATH = self._orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _get(self):
        r = self.c.get("/admin/general-config", headers=self.h)
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def _post(self, cfg_or_text, sha, confirm=False):
        text = cfg_or_text if isinstance(cfg_or_text, str) else json.dumps(cfg_or_text, ensure_ascii=False)
        return self.c.post("/admin/general-config", headers=self.h,
                           json={"text": text, "base_sha": sha, "confirm": confirm})

    def test_auth_required(self):
        self.assertEqual(self.c.get("/admin/general-config").status_code, 401)
        self.assertEqual(self.c.post("/admin/general-config", json={}).status_code, 401)
        self.assertEqual(self.c.post("/admin/general-config/apply").status_code, 401)

    def test_save_ok_with_backup(self):
        d = self._get()
        new = json.loads(d["text"])
        new["abbreviations"]["khdl"] = "Khoa học dữ liệu"
        r = self._post(new, d["sha"])
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(json.loads(self.a.GC_PATH.read_text(encoding="utf-8"))["abbreviations"]["khdl"],
                         "Khoa học dữ liệu")
        self.assertTrue((self.tmp / r.get_json()["backup"]).exists())
        self.assertFalse(r.get_json()["applied"])

    def test_bad_json_and_bad_types_not_written(self):
        d = self._get()
        before = self.a.GC_PATH.read_text(encoding="utf-8")
        r = self._post('{"version": 1,', d["sha"])
        self.assertEqual(r.status_code, 400)
        bad = json.loads(d["text"])
        bad["abbreviations"] = {"CNTT ": "x", "ab": ""}
        bad["pii_keywords"] = "dia chi"
        bad["thresholds"]["duyet_similarity"] = 5
        r = self._post(bad, d["sha"])
        self.assertEqual(r.status_code, 400)
        errs = " ".join(r.get_json()["errors"])
        for frag in ("CNTT ", "'ab'", "pii_keywords", "thresholds"):
            self.assertIn(frag, errs)
        self.assertEqual(self.a.GC_PATH.read_text(encoding="utf-8"), before)

    def test_stale_sha_conflict(self):
        d = self._get()
        r = self._post(json.loads(d["text"]), "deadbeef")
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.get_json().get("conflict"))

    def test_remove_section_needs_confirm(self):
        d = self._get()
        new = json.loads(d["text"])
        del new["matcher"]
        r = self._post(new, d["sha"])
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.get_json()["need_confirm"])
        self.assertIn("matcher", " ".join(r.get_json()["warnings"]))
        self.assertIn("matcher", json.loads(self.a.GC_PATH.read_text(encoding="utf-8")))
        r = self._post(new, d["sha"], confirm=True)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("matcher", json.loads(self.a.GC_PATH.read_text(encoding="utf-8")))

    def test_abbreviation_change_warns_k2(self):
        k2 = self.a.k2
        q = "Điểm chuẩn CNTT 2025"
        rec = {"key": k2.question_key(q, GOOD["abbreviations"]), "question": q}
        self.a.k2.APPROVED_PATH.write_text(json.dumps({rec["key"]: rec}, ensure_ascii=False), encoding="utf-8")
        d = self._get()
        new = json.loads(d["text"])
        new["abbreviations"] = {"khdl": "Khoa học dữ liệu"}   # bỏ cntt
        r = self._post(new, d["sha"])
        self.assertEqual(r.status_code, 409)
        w = " ".join(r.get_json()["warnings"])
        self.assertIn("cntt", w)
        self.assertIn("1 câu trả lời đã duyệt", w)

    def test_apply_unreachable_returns_502(self):
        old = os.environ.get("API8018_BASE_URL")
        os.environ["API8018_BASE_URL"] = "http://127.0.0.1:9"
        try:
            r = self.c.post("/admin/general-config/apply", headers=self.h)
            self.assertEqual(r.status_code, 502)
        finally:
            if old is None:
                os.environ.pop("API8018_BASE_URL", None)
            else:
                os.environ["API8018_BASE_URL"] = old


if __name__ == "__main__":
    unittest.main()
