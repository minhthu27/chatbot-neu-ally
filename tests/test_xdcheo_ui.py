"""Đợt xdcheo – giao diện admin: kiểm tra hợp đồng HTML/JS (tĩnh) + chạy khối JS lời nhắc trong Node."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PAGES = [BASE / "frontend_dev" / "admin.html", BASE / "frontend" / "admin.html"]


class TestHopDongHtml(unittest.TestCase):
    def test_hai_ban_frontend_giong_nhau(self):
        self.assertEqual(PAGES[0].read_bytes(), PAGES[1].read_bytes(), "frontend/ và frontend_dev/ phải đồng bộ")

    def test_moi_trang(self):
        for p in PAGES:
            h = p.read_text(encoding="utf-8")
            with self.subTest(page=str(p.relative_to(BASE))):
                # card lời nhắc nằm trong tab Bảng, chip ở tab RAG
                tab_bang = h[h.index('id="tab-tables"'):h.index('id="tab-test"')]
                tab_rag = h[h.index('id="tab-upload"'):h.index('id="tab-tables"')]
                self.assertIn('id="cross-reminder-card"', tab_bang)
                self.assertIn('id="cross-reminder-list"', tab_bang)
                self.assertIn('id="cross-reminder-chip"', tab_rag)
                # tab RAG: 4 hành động, KHÔNG còn sửa bảng trực tiếp
                for a in ("giu_doan", "loai_doan", "sua_doan", "sang_tab_bang"):
                    self.assertIn(f'data-action="{a}"', tab_rag + h, a)
                rag_js = h[h.index("async function loadPendingCrossConflicts"):h.index("async function applyPendingCrossGroup")]
                self.assertNotIn("sua_bang", rag_js, "tab RAG không còn nút sửa bảng trực tiếp")
                self.assertIn("Sang tab Bảng để xử lý", h)
                # mã cảnh báo là chuỗi băm, không ép số
                self.assertNotIn("parseInt(row.dataset.warningId)", rag_js)   # (tab Bảng có bộ id số riêng)
                # nhãn 4 tầng
                for t in ("Tầng 1–2", "Tầng 3", "Tầng 4"):
                    self.assertIn(t, h)
                # sau apply tự tải tầng 4 + lời nhắc; vào tab Bảng và lúc khởi động tải lời nhắc
                ap = h[h.index("async function applyDecisions"):h.index("async function doRagIn")]
                self.assertIn("cross_count", ap); self.assertIn("loadPendingCrossConflicts()", ap)
                self.assertIn("loadCrossReminders()", ap)
                self.assertRegex(h, r"subtab === 'tables'\) \{ loadTables\(\); loadCrossReminders\(\);")
                self.assertIn("loadCrossReminders();\n(function initAdmUser", h)
                # hiệu lực cấp đoạn
                self.assertIn("conflict-hieuluc", h)
                for k in ("valid_from_doan_cu", "valid_to_doan_cu", "valid_from_doan_moi"):
                    self.assertIn(k, h)

    def test_moi_cap_doan_co_quyet_dinh_rieng(self):
        """1 đoạn mới ghép nhiều đoạn cũ: chỉ số quyết định phải gồm cả old_chunk_id (lỗi cũ làm nút áp dụng không bao giờ bật)."""
        for p in PAGES:
            h = p.read_text(encoding="utf-8")
            with self.subTest(page=str(p.relative_to(BASE))):
                self.assertEqual(h.count("d.old_chunk_id === pair.old_chunk_id"), 2)
                self.assertNotRegex(h, r"d\.new_chunk_id === pair\.new_chunk_id\);")

    def test_cac_script_hop_le_cu_phap(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        import tempfile, os
        h = PAGES[0].read_text(encoding="utf-8")
        for i, b in enumerate(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", h, re.S)):
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
                f.write(b)
            try:
                r = subprocess.run([node, "--check", f.name], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"script #{i}: {r.stderr[:300]}")
            finally:
                os.unlink(f.name)


class TestJsLoiNhacTrongNode(unittest.TestCase):
    def test_chay_khoi_js(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        r = subprocess.run([node, str(BASE / "tests" / "ui_xdcheo.js"), str(PAGES[0])],
                           capture_output=True, text=True, cwd=str(BASE))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
