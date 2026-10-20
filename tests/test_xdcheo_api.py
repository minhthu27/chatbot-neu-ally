"""Đợt xdcheo – API admin end-to-end (Flask test client, sandbox): luồng web
kiểm tra -> xem cặp đoạn -> áp dụng -> tầng 4 -> RAG xử lý -> lời nhắc ở tab Bảng.
Tiến trình con (conflict_detection.py ...) được thay bằng chạy main() ngay trong tiến trình
với đường dẫn sandbox, LLM/embedding giả; không mạng, không chạm dữ liệu thật."""
import io
import json
import os
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

os.environ.setdefault("API_AUTH_TOKEN", "xdcheo-unit-test-token")

import admin_api
import conflict_detection as cd
import structured_conflict_detection as scd
from tests.xdcheo_support import Sandbox
from tests.test_xdcheo_hoi_quy import CU, MOI


def _chay_main(argv):
    old, sys.argv = sys.argv, ["conflict_detection.py", *argv]
    buf, rc = io.StringIO(), 0
    try:
        with redirect_stdout(buf):
            cd.main()
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    finally:
        sys.argv = old
    return buf.getvalue(), rc


def _fake_run_cmd(args, *a, **k):
    if len(args) > 1 and str(args[1]).endswith("conflict_detection.py"):
        out, rc = _chay_main([str(x) for x in args[2:]])
        return {"ok": rc == 0, "returncode": rc, "stdout": out, "stderr": ""}
    return {"ok": True, "returncode": 0, "stdout": "(giả lập)", "stderr": ""}   # finalize: đã có chunk sẵn


class _FakePopen:
    def __init__(self, cmd, **kw):
        out, self.returncode = _chay_main([str(x) for x in cmd[2:]]) \
            if str(cmd[1]).endswith("conflict_detection.py") else ("", 0)
        self.stdout = io.StringIO(out)

    def wait(self, timeout=None):
        return self.returncode


class TestApiXdcheo(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox().__enter__()
        self.addCleanup(self.sb.__exit__, None, None, None)
        sb = self.sb
        for name, val in (("PROCESSED", sb.tmp), ("MD_FOLDER", sb.md_dir), ("CHUNK_FOLDER", sb.chunks_dir),
                          ("MANIFEST_PATH", sb.conf_dir / "manifest.json")):
            p = mock.patch.object(admin_api, name, val); p.start(); self.addCleanup(p.stop)
        for tgt, new in ((admin_api, {"run_cmd": _fake_run_cmd}),
                         (admin_api.subprocess, {"Popen": _FakePopen})):
            for k, v in new.items():
                p = mock.patch.object(tgt, k, v); p.start(); self.addCleanup(p.stop)
        sb.add_doc("VB_cu", CU, status="active", in_manifest=True)
        sb.add_doc("VB_moi", MOI, status="cho_duyet")
        (sb.md_dir / "VB_moi_review.json").write_text("{}", encoding="utf-8")
        self.conflicts = lambda chunks: [
            {"chunk_id": c["metadata"]["chunk_id"], "table": "nganh", "pk_value": "7480201",
             "ten_thuc_the": "CNTT", "cot": "hoc_phi", "gia_tri_van_ban": "600", "gia_tri_bang": "500",
             "trich_dan": "600 nghìn"} for c in chunks if "600" in c["content"]]
        p = mock.patch.object(scd, "doi_chieu_chunks_voi_bang", side_effect=lambda ch, *a, **k: self.conflicts(ch))
        p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(scd, "save_table_df", side_effect=AssertionError("tab RAG không được ghi bảng"))
        p.start(); self.addCleanup(p.stop)
        self.c = admin_api.app.test_client()
        self.h = {"X-API-Key": admin_api.ADMIN_TOKEN}

    # ---------- tiện ích ----------
    def post(self, path, body):
        return self.c.post(path, json=body, headers=self.h)

    def cho_job(self, resp, timeout=30):
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        jid = resp.get_json()["job_id"]
        t0 = time.time()
        while time.time() - t0 < timeout:
            j = self.c.get(f"/admin/job/{jid}", headers=self.h).get_json()
            if j["status"] == "done":
                return j
            time.sleep(0.05)
        self.fail("job không kết thúc")

    # ---------- test ----------
    def test_route_moi_can_xac_thuc(self):
        for m, path in (("get", "/admin/cross-reminders"), ("post", "/admin/cross-reminders/confirm"),
                        ("post", "/admin/cross-reminders/recheck")):
            r = getattr(self.c, m)(path)
            self.assertEqual(r.status_code, 401, path)

    def test_route_xac_nhan_thieu_ids_bi_tu_choi(self):
        self.assertEqual(self.post("/admin/cross-reminders/confirm", {}).status_code, 400)
        self.assertEqual(self.post("/admin/cross-reminders/recheck", {"ids": []}).status_code, 400)
        self.assertEqual(self.post("/admin/cross-reminders/confirm", {"ids": [1, 2]}).status_code, 400)

    def test_luong_day_du_tu_kiem_tra_den_loi_nhac(self):
        sb = self.sb
        # 1) bấm "Kiểm tra xung đột" -> chỉ phát hiện, KHÔNG đổi dữ liệu
        j = self.cho_job(self.post("/admin/analyze-conflict", {"base_name": "VB_moi"}))
        self.assertTrue(j["ok"]); self.assertTrue(j["result"]["candidate_files"])
        self.assertEqual(set(sb.statuses("VB_moi")), {"cho_duyet"}); self.assertNotIn("VB_moi", sb.manifest())
        self.assertEqual(sb.rebuild_calls, 0)
        # 2) xuống cấp đoạn -> vẫn chỉ phát hiện
        j = self.cho_job(self.post("/admin/analyze-chunk-pairs", {"base_name": "VB_moi", "source_files": ["VB_cu"]}))
        self.assertTrue(j["result"]["candidates"]); self.assertEqual(set(sb.statuses("VB_moi")), {"cho_duyet"})
        # 3) thoát tab không xác nhận: sau thao tác 1-2 chưa có pending chéo, chưa có manifest
        self.assertIsNone(sb.pending_cross("VB_moi"))
        # 4) Xác nhận & áp dụng -> đoạn active + tầng 4 tự chạy
        j = self.cho_job(self.post("/admin/apply-decisions", {"base_name": "VB_moi", "decisions": {
            "file_decisions": [{"source_file": "VB_cu", "action": "giu_2"}]}}))
        self.assertTrue(j["ok"]); self.assertEqual(j["result"]["cross_count"], 1)
        self.assertEqual(set(sb.statuses("VB_moi")), {"active"})
        # 5) card chéo ở tab RAG có dữ liệu
        g = self.c.get("/admin/pending-cross-conflicts", headers=self.h).get_json()
        self.assertEqual(g["tong_so"], 1)
        item = g["groups"][0]["items"][0]
        # 6) admin chọn "Sang tab Bảng" -> lời nhắc; đoạn/bảng không đổi
        j = self.cho_job(self.post("/admin/apply-cross-conflict-decisions", {
            "base_name": "VB_moi", "decisions": [{**item, "action": "sang_tab_bang"}]}))
        self.assertEqual(j["result"]["so_loi_nhac"], 1)
        self.assertEqual(self.c.get("/admin/pending-cross-conflicts", headers=self.h).get_json()["tong_so"], 0)
        # 7) tab Bảng thấy lời nhắc đúng bảng
        ln = self.c.get("/admin/cross-reminders?table=nganh", headers=self.h).get_json()
        self.assertEqual(ln["tong_so"], 1); rid = ln["items"][0]["reminder_id"]
        self.assertEqual(rid, item["warning_id"])
        self.assertEqual(self.c.get("/admin/cross-reminders?table=giangvien", headers=self.h).get_json()["tong_so"], 0)
        # 8) "Admin đã sửa" -> ẩn; đối chiếu lại còn xung đột -> mở lại
        self.assertEqual(self.post("/admin/cross-reminders/confirm", {"ids": [rid]}).get_json()["da_xac_nhan"], [rid])
        self.assertEqual(self.c.get("/admin/cross-reminders", headers=self.h).get_json()["tong_so"], 0)
        r = self.post("/admin/cross-reminders/recheck", {"ids": [rid]}).get_json()
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "mo_lai")
        self.assertEqual(self.c.get("/admin/cross-reminders", headers=self.h).get_json()["tong_so"], 1)
        # 9) admin sửa bảng thật, xác nhận, đối chiếu lại hết xung đột -> đã giải quyết
        self.conflicts = lambda chunks: []
        self.post("/admin/cross-reminders/confirm", {"ids": [rid]})
        r = self.post("/admin/cross-reminders/recheck", {"ids": [rid]}).get_json()
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "da_giai_quyet")
        self.assertEqual(self.c.get("/admin/cross-reminders", headers=self.h).get_json()["tong_so"], 0)
        self.assertEqual(self.c.get("/admin/cross-reminders?all=1", headers=self.h).get_json()["items"][0]["trang_thai"],
                         "da_giai_quyet")

    def test_rag_loai_doan_qua_api_rebuild(self):
        self.cho_job(self.post("/admin/apply-decisions", {"base_name": "VB_moi", "decisions": {
            "file_decisions": [{"source_file": "VB_cu", "action": "giu_2"}]}}))
        item = self.c.get("/admin/pending-cross-conflicts", headers=self.h).get_json()["groups"][0]["items"][0]
        n = self.sb.rebuild_calls
        j = self.cho_job(self.post("/admin/apply-cross-conflict-decisions", {
            "base_name": "VB_moi", "decisions": [{**item, "action": "loai_doan"}]}))
        self.assertTrue(j["result"]["rebuild"]); self.assertEqual(self.sb.rebuild_calls, n + 1)
        self.assertIn("bi_bo_qua", self.sb.statuses("VB_moi"))


if __name__ == "__main__":
    unittest.main()
