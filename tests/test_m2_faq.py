"""[M2/Q10] Người đăng nhập: FAQ log / feedback ghi asker_user_id, không ghi email rõ. Cờ auth tắt → /auth 404 và
/ask không đọc Bearer. Ghi vào file TẠM (không đụng FAQ log thật). Không gọi LLM."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as A  # noqa: E402

if not hasattr(A, "auth_api"):
    raise unittest.SkipTest("code chưa có M2")


class TestQ10(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.faq = Path(self.tmp.name) / "faq.json"
        self.fb = Path(self.tmp.name) / "fb.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_faq_user_id(self):
        with mock.patch.object(A, "FAQ_LOG_PATH", self.faq):
            A.log_faq_question("Học phí ngành Kế toán", "x", "Người dùng đăng nhập", "", asker_user_id="u" * 24)
            e = next(iter(json.loads(self.faq.read_text(encoding="utf-8")).values()))
            self.assertEqual((e["last_asker_user_id"], e["last_asker_email"]), ("u" * 24, ""))
            A.log_faq_question("Học phí ngành Kế toán", "x", "Khách", "")          # khách hỏi lại → bỏ id cũ
            e = next(iter(json.loads(self.faq.read_text(encoding="utf-8")).values()))
            self.assertNotIn("last_asker_user_id", e)

    def test_feedback_user_id(self):
        with mock.patch.object(A, "FEEDBACK_LOG_PATH", self.fb):
            A.log_feedback("q", "a", "r", "Người dùng đăng nhập", "", asker_user_id="v" * 24)
            A.log_feedback("q", "a", "r", "Khách", "")
            items = json.loads(self.fb.read_text(encoding="utf-8"))
            self.assertEqual(items[1]["asker_user_id"], "v" * 24)
            self.assertNotIn("asker_user_id", items[0])


class TestFlagOff(unittest.TestCase):
    def test_auth_routes_404_and_bearer_ignored(self):
        with mock.patch.dict(os.environ, {"MEMORY_AUTH_ENABLE": ""}), \
                mock.patch.object(A.auth_api, "_mem_cfg", lambda: {"enable_auth": False}):
            c = A.app.test_client()
            self.assertEqual(c.post("/auth/login", json={}).status_code, 404)
            self.assertEqual(c.get("/me").status_code, 404)
            with A.app.test_request_context(headers={"Authorization": "Bearer rac"}):
                self.assertEqual(A.auth_api.principal_from_request(), (None, None))
            self.assertFalse(A._guest_login_required())


if __name__ == "__main__":
    unittest.main()
