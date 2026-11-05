"""Đợt rmtest – trang admin không còn "Test cases": giao diện, API, file dữ liệu; Snapshot/Reset vẫn còn nhật ký."""
import re
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HTML = (BASE / "frontend" / "admin.html").read_text(encoding="utf-8")
API = (BASE / "admin_api.py").read_text(encoding="utf-8")


class TestKhongConTestCases(unittest.TestCase):
    def test_giao_dien_het_test_cases(self):
        for tok in ('data-subtab="test"', 'id="tab-test"', "loadTestCases", "runTestCase", "verifyTestCase",
                    "run-test-case", "verify-test-case", "test-cases-list", "allTestCases", "loadPending(", "loadConflictStatus"):
            self.assertNotIn(tok, HTML, tok)

    def test_api_het_test_cases(self):
        for tok in ("/admin/test-cases", "/admin/run-test-case", "_run_test_case_job", "TEST_CASES_PATH"):
            self.assertNotIn(tok, API, tok)
        self.assertFalse((BASE / "test_cases.json").exists())

    def test_snapshot_reset_con_nhat_ky(self):
        self.assertIn('id="snap-log"', HTML)
        self.assertIn('id="test-log"', HTML)
        self.assertIn('id="conflict-output"', HTML)
        self.assertIn('/admin/reset-test', API)
        self.assertIn('/admin/snapshot', API)
        self.assertIn("function takeSnapshot", HTML)
        self.assertIn("function resetAllTest", HTML)

    def test_moi_id_duoc_goi_deu_ton_tai(self):
        ids = set(re.findall(r'\bid="([^"]+)"', HTML))
        for m in re.findall(r"getElementById\('([^']+)'\)", HTML):
            if m in ("test-cases-list", "pending-list"):
                self.fail(f"còn tham chiếu {m}")
        for need in ("snap-log", "test-log", "test-log-status", "conflict-output"):
            self.assertIn(need, ids)

    def test_subtab_con_lai(self):
        self.assertEqual(sorted(re.findall(r'<button[^>]*data-subtab="(\w+)"', HTML)), ["tables", "upload"])


if __name__ == "__main__":
    unittest.main()
