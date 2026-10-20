"""Đợt xdcheo – HỒI QUY: bấm "phát hiện xung đột" (và thoát) KHÔNG được làm đổi dữ liệu.

Bug từng xảy ra: chunk tự chuyển 'active' khi admin mới bấm phát hiện, chưa xác nhận
quyết định mà thoát tab. Bộ test này chạy trên SANDBOX (thư mục tạm, embedding/LLM giả),
mỗi test nêu: trạng thái trước -> thao tác -> kỳ vọng -> điều KHÔNG được xảy ra.
"""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import conflict_detection as cd
from tests.xdcheo_support import Sandbox, FakeEmbeddings

CU = ["Học phí ngành Công nghệ thông tin là 500 nghìn đồng mỗi tín chỉ",
      "Sinh viên được xét học bổng khuyến khích học tập mỗi học kỳ",
      "Thời gian đăng ký học phần bắt đầu từ ngày đầu tháng"]
MOI = ["Học phí ngành Công nghệ thông tin là 600 nghìn đồng mỗi tín chỉ",
       "Sinh viên được xét học bổng khuyến khích học tập mỗi học kỳ",
       "Thời gian đăng ký học phần bắt đầu từ ngày mười của tháng"]
LAC_DE = ["Bảo tàng lịch sử trưng bày hiện vật khảo cổ thời đồ đá",
          "Giải bóng đá giao hữu diễn ra vào chiều chủ nhật"]


def chay_cli(*argv) -> str:
    """Chạy conflict_detection.main() trong tiến trình với argv cho trước (không mạng)."""
    old = sys.argv
    sys.argv = ["conflict_detection.py", *argv]
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            cd.main()
    finally:
        sys.argv = old
    return buf.getvalue()


class _Base(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox().__enter__()
        self.addCleanup(self.sb.__exit__, None, None, None)
        # trạng thái trước: 1 văn bản production (active) + 1 văn bản mới chờ duyệt (cho_duyet)
        self.sb.add_doc("VB_cu", CU, status="active", in_manifest=True)
        self.sb.add_doc("VB_moi", MOI, status="cho_duyet", in_manifest=False)
        cd.ensure_chunk_ids_and_status("VB_moi")      # chuẩn hóa định dạng file 1 lần
        self.truoc = self.sb.snapshot_state()

    def khong_doi_gi(self, msg=""):
        sau = self.sb.snapshot_state()
        self.assertEqual(self.truoc, sau, f"Dữ liệu bị đổi sau thao tác chỉ-phát-hiện. {msg}")
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"cho_duyet"}, msg)
        self.assertNotIn("VB_moi", self.sb.manifest(), msg)
        self.assertEqual(self.sb.decision_log(), [], msg)
        self.assertEqual(self.sb.rebuild_calls, 0, msg)
        self.assertEqual(self.sb.reload_calls, 0, msg)
        self.assertFalse(self.sb.vec_dir.exists(), msg)


class TestPhatHienKhongDoiDuLieu(_Base):
    def test_quick_scan(self):
        r = cd.quick_scan("VB_moi")
        self.assertTrue(r["candidate_files"], "fixture phải sinh ứng viên")
        self.khong_doi_gi("quick_scan")

    def test_quick_scan_khong_co_ung_vien(self):
        self.sb.add_doc("VB_lac_de", LAC_DE, status="cho_duyet")
        cd.ensure_chunk_ids_and_status("VB_lac_de")
        self.truoc = self.sb.snapshot_state()
        r = cd.quick_scan("VB_lac_de")
        self.assertEqual(r["candidate_files"], [])
        sau = self.sb.snapshot_state()
        self.assertEqual(self.truoc, sau)
        self.assertEqual(set(self.sb.statuses("VB_lac_de")), {"cho_duyet"})
        self.assertNotIn("VB_lac_de", self.sb.manifest())

    def test_quick_scan_trung_tuyet_doi(self):
        self.sb.add_doc("VB_trung", CU, status="cho_duyet", md_text=(self.sb.md_dir / "VB_cu.md").read_text("utf-8"))
        cd.ensure_chunk_ids_and_status("VB_trung")
        self.truoc = self.sb.snapshot_state()
        r = cd.quick_scan("VB_trung")
        self.assertEqual([d["base_name"] for d in r["exact_duplicates"]], ["VB_cu"])
        self.assertEqual(self.truoc, self.sb.snapshot_state())
        self.assertEqual(set(self.sb.statuses("VB_trung")), {"cho_duyet"})

    def test_analyze_pair_subset(self):
        r = cd.analyze_pair_subset("VB_moi", ["VB_cu"])
        self.assertTrue(r["candidates"] and r["n_pairs_analyzed"] > 0)
        self.khong_doi_gi("analyze_pair_subset")

    def test_analyze_conflicts_mot_luot_cu(self):
        cd.analyze_conflicts("VB_moi")
        self.khong_doi_gi("analyze_conflicts")

    def test_cli_quickscan_web(self):
        out = self.sb.tmp / "qs.json"
        chay_cli("quickscan-web", "VB_moi", "--out", str(out))
        self.truoc = {k: v for k, v in self.truoc.items()}
        self.assertTrue(json.loads(out.read_text("utf-8"))["candidate_files"])
        # file --out nằm trong sandbox nên loại khỏi so sánh
        sau = {k: v for k, v in self.sb.snapshot_state().items() if k != "qs.json"}
        self.assertEqual(self.truoc, sau)
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"cho_duyet"})

    def test_cli_analyze_pairs_web(self):
        out = self.sb.tmp / "pairs.json"
        chay_cli("analyze-pairs-web", "VB_moi", "--files", json.dumps(["VB_cu"]), "--out", str(out))
        self.assertTrue(json.loads(out.read_text("utf-8"))["candidates"])
        sau = {k: v for k, v in self.sb.snapshot_state().items() if k != "pairs.json"}
        self.assertEqual(self.truoc, sau)
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"cho_duyet"})

    def test_chunk_thieu_trang_thai_khong_thanh_active(self):
        # trước: chunk không có 'trang_thai' (file chunk sinh bởi pipeline cũ)
        chunks = self.sb.chunks("VB_moi")
        for c in chunks:
            c["metadata"].pop("trang_thai", None)
        (self.sb.chunks_dir / "VB_moi.json").write_text(json.dumps(chunks, ensure_ascii=False), "utf-8")
        cd.quick_scan("VB_moi")
        cd.analyze_pair_subset("VB_moi", ["VB_cu"])
        self.assertNotIn("active", self.sb.statuses("VB_moi"))
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"cho_duyet"})
        self.assertNotIn("VB_moi", self.sb.manifest())

    def test_phat_hien_lap_lai_nhieu_lan_van_khong_doi(self):
        for _ in range(3):
            cd.quick_scan("VB_moi")
            cd.analyze_pair_subset("VB_moi", ["VB_cu"])
        self.khong_doi_gi("lặp 3 lần")

    def test_phat_hien_khong_dung_vao_van_ban_production(self):
        cu_truoc = (self.sb.chunks_dir / "VB_cu.json").read_bytes()
        cd.quick_scan("VB_moi"); cd.analyze_pair_subset("VB_moi", ["VB_cu"])
        self.assertEqual((self.sb.chunks_dir / "VB_cu.json").read_bytes(), cu_truoc)
        self.assertEqual(set(self.sb.statuses("VB_cu")), {"active"})


class TestRebuildChiLayChunkActive(unittest.TestCase):
    """FAISS thật (embedding giả) – chunk cho_duyet/bi_bo_qua/vo_hieu_hoa/thay_the KHÔNG vào index."""

    def test_rebuild_khong_nap_chunk_cho_duyet_cua_van_ban_khac(self):
        with Sandbox(rebuild_that=True) as sb:
            sb.add_doc("VB_cu", CU, status="active", in_manifest=True)
            # văn bản trong manifest nhưng có chunk chờ duyệt / bị bỏ / vô hiệu hóa
            sb.add_doc("VB_tron", [(MOI[0], "active"), ("Chờ duyệt: lịch thi cuối kỳ", "cho_duyet"),
                                   ("Bị bỏ qua: danh sách câu lạc bộ", "bi_bo_qua"), (LAC_DE[0], "vo_hieu_hoa"),
                                   (LAC_DE[1], "thay_the")], in_manifest=True)
            truoc = {n: sb.status_of(n) for n in ("VB_cu", "VB_tron")}
            cd.rebuild_production_vectorstore(force=True)
            from langchain_community.vectorstores import FAISS
            vs = FAISS.load_local(str(sb.vec_dir), FakeEmbeddings(), allow_dangerous_deserialization=True)
            docs = list(vs.docstore._dict.values())
            self.assertEqual({d.metadata["trang_thai"] for d in docs}, {"active"})
            self.assertEqual(len(docs), 3 + 1)      # 3 của VB_cu + 1 active của VB_tron
            noi_dung = {d.page_content for d in docs}
            for cho in ("Chờ duyệt: lịch thi cuối kỳ", "Bị bỏ qua: danh sách câu lạc bộ", LAC_DE[0], LAC_DE[1]):
                self.assertNotIn(cho, noi_dung)
            # rebuild chỉ ĐỌC trạng thái, không kích hoạt gì
            self.assertEqual(truoc, {n: sb.status_of(n) for n in ("VB_cu", "VB_tron")})

    def test_rebuild_khong_doi_tap_active_thi_bo_qua(self):
        with Sandbox(rebuild_that=True) as sb:
            sb.add_doc("VB_cu", CU, status="active", in_manifest=True)
            cd.rebuild_production_vectorstore(force=True)
            dau = (sb.vec_dir / cd.FAISS_FINGERPRINT_FILE).read_text()
            n = sb.reload_calls
            cd.rebuild_production_vectorstore()
            self.assertEqual((sb.vec_dir / cd.FAISS_FINGERPRINT_FILE).read_text(), dau)
            self.assertEqual(sb.reload_calls, n, "tập active không đổi thì không reload lại")


class TestChiApplyMoiKichHoat(_Base):
    """Chỉ quyết định TƯỜNG MINH (apply) mới đưa chunk vào production."""

    def test_apply_giu_2_kich_hoat_dung_van_ban(self):
        r = cd.apply_conflict_decisions("VB_moi", {"file_decisions": [
            {"source_file": "VB_cu", "action": "giu_2"}]})
        self.assertTrue(r["ok"])
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"active"})
        self.assertIn("VB_moi", self.sb.manifest())
        self.assertEqual(set(self.sb.statuses("VB_cu")), {"active"})
        self.assertEqual(self.sb.rebuild_calls, 1)
        self.assertTrue(any(e["su_kien"] == "web_file_giu_2" for e in self.sb.decision_log()))

    def test_apply_thay_the_toan_bo(self):
        cd.apply_conflict_decisions("VB_moi", {"file_decisions": [
            {"source_file": "VB_cu", "action": "thay_the"}]})
        self.assertEqual(set(self.sb.statuses("VB_cu")), {"thay_the"})
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"active"})
        self.assertEqual(self.sb.manifest()["VB_cu"]["trang_thai_van_ban"], "thay_the")

    def test_apply_chunk_dung_moi_giu_cu_giu_ca_hai(self):
        moi = self.sb.chunks("VB_moi"); cu = self.sb.chunks("VB_cu")
        mid = [c["metadata"]["chunk_id"] for c in moi]; oid = [c["metadata"]["chunk_id"] for c in cu]
        cd.apply_conflict_decisions("VB_moi", {"file_decisions": [
            {"source_file": "VB_cu", "action": "xuong_cap_doan"}],
            "chunk_decisions": [
                {"source_file": "VB_cu", "new_chunk_id": mid[0], "old_chunk_id": oid[0], "action": "thay_the"},
                {"source_file": "VB_cu", "new_chunk_id": mid[1], "old_chunk_id": oid[1], "action": "giu_cu"},
                {"source_file": "VB_cu", "new_chunk_id": mid[2], "old_chunk_id": oid[2], "action": "giu_ca_2",
                 "analysis": {"quan_he": cd.QUAN_HE_KHAC_THOI_DIEM, "valid_from_doan_moi": "2026-09-01",
                              "valid_to_doan_cu": "2026-08-31"}}]})
        st_moi, st_cu = self.sb.status_of("VB_moi"), self.sb.status_of("VB_cu")
        self.assertEqual(st_moi[mid[0]], "active"); self.assertEqual(st_cu[oid[0]], "vo_hieu_hoa")
        self.assertEqual(st_moi[mid[1]], "bi_bo_qua"); self.assertEqual(st_cu[oid[1]], "active")
        self.assertEqual(st_moi[mid[2]], "active"); self.assertEqual(st_cu[oid[2]], "active")
        md = {c["metadata"]["chunk_id"]: c["metadata"] for c in self.sb.chunks("VB_moi")}
        mo = {c["metadata"]["chunk_id"]: c["metadata"] for c in self.sb.chunks("VB_cu")}
        self.assertEqual(md[mid[2]]["nhan_phan_biet"], "ban_moi"); self.assertEqual(md[mid[2]]["valid_from"], "2026-09-01")
        self.assertEqual(mo[oid[2]]["nhan_phan_biet"], "ban_cu"); self.assertEqual(mo[oid[2]]["valid_to"], "2026-08-31")

    def _hai_cap_cung_doan_moi(self, act_a, act_b):
        """1 đoạn mới ghép với 2 đoạn cũ (A, B) của cùng văn bản: trả (trạng thái đoạn mới, cũ A, cũ B)."""
        mid = self.sb.chunks("VB_moi")[0]["metadata"]["chunk_id"]
        oa, ob = [c["metadata"]["chunk_id"] for c in self.sb.chunks("VB_cu")[:2]]
        cd.apply_conflict_decisions("VB_moi", {"file_decisions": [{"source_file": "VB_cu", "action": "xuong_cap_doan"}],
            "chunk_decisions": [{"source_file": "VB_cu", "new_chunk_id": mid, "old_chunk_id": oa, "action": act_a},
                                {"source_file": "VB_cu", "new_chunk_id": mid, "old_chunk_id": ob, "action": act_b}]})
        return self.sb.status_of("VB_moi")[mid], self.sb.status_of("VB_cu")[oa], self.sb.status_of("VB_cu")[ob]

    def test_mot_doan_moi_hai_cap_thay_the_va_giu_cu_khong_mat_ca_hai(self):
        moi, a, b = self._hai_cap_cung_doan_moi("thay_the", "giu_cu")
        self.assertEqual((moi, a, b), ("active", "vo_hieu_hoa", "active"))
        moi, a, b = None, None, None

    def test_mot_doan_moi_hai_cap_deu_giu_cu_thi_bo_doan_moi(self):
        moi, a, b = self._hai_cap_cung_doan_moi("giu_cu", "giu_cu")
        self.assertEqual((moi, a, b), ("bi_bo_qua", "active", "active"))

    def test_apply_giu_cu_ban_trung_khong_nap_ban_moi(self):
        self.sb.add_doc("VB_trung", CU, status="cho_duyet", md_text=(self.sb.md_dir / "VB_cu.md").read_text("utf-8"))
        cd.apply_conflict_decisions("VB_trung", {"exact_duplicates": [
            {"old_base_name": "VB_cu", "action": "giu_cu"}]})
        self.assertEqual(set(self.sb.statuses("VB_trung")), {"bi_bo_qua"})
        self.assertNotIn("VB_trung", self.sb.manifest())

    def test_apply_bo_qua_kiem_tra_la_hanh_dong_tuong_minh_va_co_log(self):
        cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"active"})
        self.assertTrue(any(e["su_kien"] == "web_admin_xac_nhan_khong_xung_dot" for e in self.sb.decision_log()))


class TestDuongCuKhongTuongTac(_Base):
    """Đường cũ process_new_document(auto=...) (/admin/start-check, /admin/check-conflict, check-file):
    KHÔNG có stdin / trả 'n' cho mọi câu hỏi = admin CHƯA quyết định gì -> không được kích hoạt chunk."""

    def _chay_khong_tra_loi(self, base_name):
        import structured_conflict_detection as scd
        from unittest import mock
        with mock.patch.object(scd, "doi_chieu_chunks_voi_bang", return_value=[]), \
             mock.patch("builtins.input", side_effect=EOFError):
            cd.process_new_document(base_name, auto="safe")

    def test_ung_vien_admin_khong_tra_loi_thi_khong_active(self):
        self._chay_khong_tra_loi("VB_moi")
        self.assertEqual(set(self.sb.statuses("VB_cu")), {"active"})
        # đoạn đã ghép cặp với đoạn cũ mà admin chưa quyết định -> vẫn cho_duyet
        # (đoạn KHÔNG ghép cặp mới được tự active theo thiết kế "tri thức mới")
        self.assertIn("cho_duyet", self.sb.statuses("VB_moi"), self.sb.statuses("VB_moi"))

    def test_trung_tuyet_doi_admin_khong_tra_loi_thi_khong_nap_ban_moi(self):
        self.sb.add_doc("VB_trung", CU, status="cho_duyet",
                        md_text=(self.sb.md_dir / "VB_cu.md").read_text("utf-8"))
        self._chay_khong_tra_loi("VB_trung")
        self.assertNotIn("active", self.sb.statuses("VB_trung"), self.sb.statuses("VB_trung"))
        self.assertNotIn("VB_trung", self.sb.manifest())

    def test_khong_ung_vien_van_la_tri_thuc_moi_theo_thiet_ke(self):
        self.sb.add_doc("VB_lac_de", LAC_DE, status="cho_duyet")
        self._chay_khong_tra_loi("VB_lac_de")
        self.assertEqual(set(self.sb.statuses("VB_lac_de")), {"active"})   # hành vi thiết kế, ghi nhận


if __name__ == "__main__":
    unittest.main()
