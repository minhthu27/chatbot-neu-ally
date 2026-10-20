"""Đợt xdcheo – TẦNG 4 (xung đột chéo văn bản <-> bảng): phát hiện sau khi áp dụng, hành động của
admin ở tab RAG, và LỜI NHẮC bền vững sang tab Bảng. Sandbox + LLM/embedding giả, không mạng."""
import json
import unittest
from unittest import mock

import conflict_detection as cd
import structured_conflict_detection as scd
from tests.xdcheo_support import Sandbox, FakeEmbeddings
from tests.test_xdcheo_hoi_quy import CU, MOI, LAC_DE


def xd(chunk_id, cot="hoc_phi", pk="7480201", table="nganh", vb="600", bang="500", **kw):
    return {"chunk_id": chunk_id, "table": table, "pk_value": pk, "ten_thuc_the": "Công nghệ thông tin",
            "cot": cot, "gia_tri_van_ban": vb, "gia_tri_bang": bang, "trich_dan": "…600 nghìn…", **kw}


class _Base(unittest.TestCase):
    rebuild_that = False

    def setUp(self):
        self.sb = Sandbox(rebuild_that=self.rebuild_that).__enter__()
        self.addCleanup(self.sb.__exit__, None, None, None)
        self.sb.add_doc("VB_cu", CU, status="active", in_manifest=True)
        self.sb.add_doc("VB_moi", MOI, status="cho_duyet")
        cd.ensure_chunk_ids_and_status("VB_moi")
        self.goi = []                      # các lần gọi đối chiếu (danh sách content)
        self.ket_qua = lambda chunks: [xd(c["metadata"]["chunk_id"]) for c in chunks if "600" in c["content"]]
        p = mock.patch.object(scd, "doi_chieu_chunks_voi_bang", side_effect=self._doi_chieu)
        p.start(); self.addCleanup(p.stop)
        p2 = mock.patch.object(scd, "save_table_df", side_effect=AssertionError("tab RAG không được ghi bảng"))
        p2.start(); self.addCleanup(p2.stop)

    def _doi_chieu(self, chunks, *a, **k):
        self.goi.append([c["content"] for c in chunks])
        r = self.ket_qua(chunks)
        if isinstance(r, Exception):
            raise r
        return r

    def ap_dung_giu_2(self, base="VB_moi", **extra):
        return cd.apply_conflict_decisions(base, {"file_decisions": [
            {"source_file": "VB_cu", "action": "giu_2"}], **extra})

    def chunk_600(self):
        return next(c for c in self.sb.chunks("VB_moi") if "600" in c["content"])

    def tao_pending(self):
        """Sau khi áp dụng: 1 cảnh báo chờ duyệt cho đoạn '600'."""
        r = self.ap_dung_giu_2()
        p = self.sb.pending_cross("VB_moi")
        self.assertTrue(p and p["items"], r)
        return p["items"][0]


class TestTang4SauKhiApDung(_Base):
    def test_ap_dung_co_doan_active_thi_doi_chieu_va_ghi_canh_bao(self):
        r = self.ap_dung_giu_2()
        self.assertTrue(r["ok"]); self.assertEqual(r["cross_count"], 1)
        self.assertEqual(len(self.goi), 1)
        self.assertEqual(len(self.goi[0]), 3, "chỉ đoạn ACTIVE của VB_moi được đối chiếu")
        it = self.sb.pending_cross("VB_moi")["items"][0]
        self.assertTrue(it["warning_id"].startswith("cw_"))
        self.assertIn("600", it["noi_dung_day_du"])
        self.assertEqual(set(self.sb.statuses("VB_moi")), {"active"}, "đối chiếu không đổi trạng thái đoạn")

    def test_khong_doi_chieu_khi_khong_co_doan_active(self):
        self.sb.add_doc("VB_trung", CU, status="cho_duyet",
                        md_text=(self.sb.md_dir / "VB_cu.md").read_text("utf-8"))
        r = cd.apply_conflict_decisions("VB_trung", {"exact_duplicates": [
            {"old_base_name": "VB_cu", "action": "giu_cu"}]})
        self.assertTrue(r["ok"])
        self.assertEqual(self.goi, [])
        self.assertIsNone(self.sb.pending_cross("VB_trung"))

    def test_van_ban_khong_co_ung_vien_van_duoc_doi_chieu(self):
        self.sb.add_doc("VB_lac_de", ["Học phí 600 nghìn của khóa đặc biệt"] + LAC_DE, status="cho_duyet")
        r = cd.apply_conflict_decisions("VB_lac_de", {"bo_qua_kiem_tra": True})
        self.assertEqual(r["cross_count"], 1)
        self.assertEqual(len(self.goi), 1)

    def test_bo_qua_doi_chieu_cheo_khi_duoc_yeu_cau(self):
        r = self.ap_dung_giu_2(khong_doi_chieu_cheo=True)
        self.assertEqual(self.goi, []); self.assertNotIn("cross_count", r)

    def test_loi_doi_chieu_khong_lam_hong_ap_dung_va_khong_xoa_canh_bao_cu(self):
        self.tao_pending()
        truoc = self.sb.pending_cross("VB_moi")
        self.ket_qua = lambda chunks: RuntimeError("LLM sập")
        r = cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})
        self.assertTrue(r["ok"])
        self.assertEqual(self.sb.pending_cross("VB_moi"), truoc, "lỗi tạm thời không được xóa cảnh báo đã có")

    def test_het_xung_dot_thi_don_canh_bao_cu(self):
        self.tao_pending()
        self.ket_qua = lambda chunks: []
        cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})
        self.assertIsNone(self.sb.pending_cross("VB_moi"))

    def test_nhieu_xung_dot_cung_tai_lieu_co_ma_rieng(self):
        def kq(chunks):
            c = next(c for c in chunks if "600" in c["content"])["metadata"]["chunk_id"]
            return [xd(c, cot="hoc_phi"), xd(c, cot="chi_tieu", vb="90", bang="80"),
                    xd(c, cot="hoc_phi", pk="7340101")]
        self.ket_qua = kq
        self.ap_dung_giu_2()
        ids = [i["warning_id"] for i in self.sb.pending_cross("VB_moi")["items"]]
        self.assertEqual(len(ids), 3); self.assertEqual(len(set(ids)), 3)

    def test_ma_canh_bao_on_dinh_giua_cac_lan_phat_hien(self):
        a = self.tao_pending()["warning_id"]
        cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})
        self.assertEqual(self.sb.pending_cross("VB_moi")["items"][0]["warning_id"], a)


class TestHanhDongCheoORag(_Base):
    def quyet_dinh(self, it, action, **kw):
        return cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": action, **kw}])

    def test_giu_doan_chi_ghi_log(self):
        it = self.tao_pending(); n = self.sb.rebuild_calls
        r = self.quyet_dinh(it, "giu_doan")
        self.assertTrue(r["ok"]); self.assertFalse(r["rebuild"])
        self.assertEqual(self.sb.rebuild_calls, n)
        self.assertEqual(self.chunk_600()["metadata"]["trang_thai"], "active")
        self.assertIsNone(self.sb.pending_cross("VB_moi"))
        self.assertTrue(any(e["su_kien"] == "xung_dot_cheo_giu_doan_web" for e in self.sb.decision_log()))
        self.assertEqual(self.sb.reload_calls, 1)

    def test_loai_doan_doi_trang_thai_va_rebuild(self):
        it = self.tao_pending(); n = self.sb.rebuild_calls
        r = self.quyet_dinh(it, "loai_doan")
        self.assertTrue(r["rebuild"]); self.assertEqual(self.sb.rebuild_calls, n + 1)
        self.assertEqual(self.chunk_600()["metadata"]["trang_thai"], "bi_bo_qua")

    def test_sua_doan_doi_noi_dung_va_rebuild(self):
        it = self.tao_pending(); n = self.sb.rebuild_calls
        r = self.quyet_dinh(it, "sua_doan", noi_dung_moi="Học phí ngành CNTT là 500 nghìn đồng mỗi tín chỉ")
        self.assertTrue(r["rebuild"]); self.assertEqual(self.sb.rebuild_calls, n + 1)
        self.assertTrue(any("500 nghìn" in c["content"] and c["metadata"].get("da_sua_tay_luc")
                            for c in self.sb.chunks("VB_moi")))

    def test_sua_doan_noi_dung_rong_coi_nhu_giu_doan(self):
        it = self.tao_pending(); n = self.sb.rebuild_calls
        r = self.quyet_dinh(it, "sua_doan", noi_dung_moi="   ")
        self.assertFalse(r["rebuild"]); self.assertEqual(self.sb.rebuild_calls, n)

    def test_sang_tab_bang_tao_loi_nhac_khong_dong_vao_bang_hay_doan(self):
        it = self.tao_pending()
        truoc = self.sb.chunks("VB_moi")
        r = self.quyet_dinh(it, "sang_tab_bang")           # save_table_df bị chặn bởi setUp
        self.assertTrue(r["ok"]); self.assertEqual(r["so_loi_nhac"], 1); self.assertFalse(r["rebuild"])
        self.assertEqual(self.sb.chunks("VB_moi"), truoc)
        self.assertIsNone(self.sb.pending_cross("VB_moi"))
        ln = cd.liet_ke_loi_nhac_cheo_web()["items"]
        self.assertEqual(len(ln), 1)
        self.assertEqual((ln[0]["trang_thai"], ln[0]["muc"], ln[0]["table"], ln[0]["pk_value"], ln[0]["cot"]),
                         ("cho_xu_ly", "ban_ghi", "nganh", "7480201", "hoc_phi"))
        self.assertEqual(ln[0]["reminder_id"], it["warning_id"])
        self.assertTrue(any(e["su_kien"] == "xung_dot_cheo_sang_tab_bang_web" for e in self.sb.decision_log()))

    def test_sua_bang_cu_khong_con_ghi_bang_tu_tab_rag(self):
        it = self.tao_pending()
        r = self.quyet_dinh(it, "sua_bang")                # nếu ghi bảng -> AssertionError từ setUp
        self.assertEqual(r["so_loi_nhac"], 1)


class TestLoiNhacBenVung(_Base):
    def gui_sang_bang(self, **extra):
        it = self.tao_pending()
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": "sang_tab_bang", **extra}])
        return it["warning_id"]

    def test_luu_ra_file_ben_vung(self):
        rid = self.gui_sang_bang()
        raw = json.loads(cd._CROSS_REMINDER_PATH.read_text("utf-8"))      # đọc lại từ đĩa, không từ bộ nhớ
        self.assertEqual(raw["items"][rid]["trang_thai"], "cho_xu_ly")
        self.assertEqual(cd._doc_kho_loi_nhac()[rid]["base_name"], "VB_moi")

    def test_nhieu_loi_nhac_khong_xoa_nham(self):
        def kq(chunks):
            c = next(c for c in chunks if "600" in c["content"])["metadata"]["chunk_id"]
            return [xd(c, cot="hoc_phi"), xd(c, cot="chi_tieu", vb="90", bang="80")]
        self.ket_qua = kq
        self.ap_dung_giu_2()
        items = self.sb.pending_cross("VB_moi")["items"]
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**i, "action": "sang_tab_bang"} for i in items])
        a, b = [i["warning_id"] for i in items]
        cd.xac_nhan_da_sua_loi_nhac_web([a])
        con = {i["reminder_id"] for i in cd.liet_ke_loi_nhac_cheo_web()["items"]}
        self.assertEqual(con, {b}, "chỉ lời nhắc được xác nhận bị ẩn")

    def test_thieu_ban_ghi_thi_luu_muc_tai_lieu(self):
        self.ket_qua = lambda chunks: [xd(c["metadata"]["chunk_id"], pk=None, cot=None) for c in chunks if "600" in c["content"]]
        it = self.tao_pending()
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": "sang_tab_bang"}])
        ln = cd.liet_ke_loi_nhac_cheo_web(table="nganh")["items"]
        self.assertEqual(ln[0]["muc"], "tai_lieu")

    def test_loc_theo_bang(self):
        self.gui_sang_bang()
        self.assertEqual(len(cd.liet_ke_loi_nhac_cheo_web(table="nganh")["items"]), 1)
        self.assertEqual(len(cd.liet_ke_loi_nhac_cheo_web(table="giangvien")["items"]), 0)

    def test_da_sua_an_loi_nhac_con_sua_chua_xac_nhan_thi_van_hien(self):
        rid = self.gui_sang_bang()
        self.assertEqual(len(cd.liet_ke_loi_nhac_cheo_web()["items"]), 1)   # (sửa bảng nhưng chưa xác nhận)
        r = cd.xac_nhan_da_sua_loi_nhac_web([rid])
        self.assertEqual(r["da_xac_nhan"], [rid])
        self.assertEqual(cd.liet_ke_loi_nhac_cheo_web()["items"], [])
        tat_ca = cd.liet_ke_loi_nhac_cheo_web(tat_ca=True)["items"]
        self.assertEqual(tat_ca[0]["trang_thai"], "da_sua"); self.assertTrue(tat_ca[0]["da_sua_luc"])
        self.assertEqual(cd.xac_nhan_da_sua_loi_nhac_web(["khong_co"])["khong_tim_thay"], ["khong_co"])

    def test_doi_chieu_lai_het_xung_dot_thi_da_giai_quyet(self):
        rid = self.gui_sang_bang(); cd.xac_nhan_da_sua_loi_nhac_web([rid])
        self.ket_qua = lambda chunks: []
        r = cd.doi_chieu_lai_loi_nhac_web([rid])
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "da_giai_quyet")
        self.assertEqual(cd._doc_kho_loi_nhac()[rid]["trang_thai"], "da_giai_quyet")
        self.assertEqual(cd.liet_ke_loi_nhac_cheo_web()["items"], [])

    def test_doi_chieu_lai_van_xung_dot_thi_mo_lai(self):
        rid = self.gui_sang_bang(); cd.xac_nhan_da_sua_loi_nhac_web([rid])
        r = cd.doi_chieu_lai_loi_nhac_web([rid])       # ket_qua mặc định vẫn trả xung đột
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "mo_lai")
        self.assertEqual([i["trang_thai"] for i in cd.liet_ke_loi_nhac_cheo_web()["items"]], ["mo_lai"])

    def test_doi_chieu_lai_chi_khop_dung_ban_ghi_cot(self):
        rid = self.gui_sang_bang(); cd.xac_nhan_da_sua_loi_nhac_web([rid])
        self.ket_qua = lambda chunks: [xd(c["metadata"]["chunk_id"], cot="chi_tieu") for c in chunks if "600" in c["content"]]
        r = cd.doi_chieu_lai_loi_nhac_web([rid])       # xung đột KHÁC cột không giữ lời nhắc này
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "da_giai_quyet")

    def test_doi_chieu_lai_doan_da_bi_loai_thi_giai_quyet(self):
        rid = self.gui_sang_bang()
        cd.set_chunk_status("VB_moi", {self.chunk_600()["metadata"]["chunk_id"]}, "bi_bo_qua")
        r = cd.doi_chieu_lai_loi_nhac_web([rid])
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "da_giai_quyet")

    def test_doi_chieu_lai_loi_thi_giu_nguyen_trang_thai(self):
        rid = self.gui_sang_bang(); cd.xac_nhan_da_sua_loi_nhac_web([rid])
        self.ket_qua = lambda chunks: RuntimeError("LLM sập")
        r = cd.doi_chieu_lai_loi_nhac_web([rid])
        self.assertEqual(r["ket_qua"][0]["ket_qua"], "loi")
        self.assertEqual(cd._doc_kho_loi_nhac()[rid]["trang_thai"], "da_sua")

    def test_phat_hien_lai_loi_nhac_da_sua_thi_mo_lai_khong_lap_o_rag(self):
        rid = self.gui_sang_bang(); cd.xac_nhan_da_sua_loi_nhac_web([rid])
        cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})     # phát hiện lại cùng xung đột
        self.assertEqual(cd._doc_kho_loi_nhac()[rid]["trang_thai"], "mo_lai")
        self.assertIsNone(self.sb.pending_cross("VB_moi"), "đã có lời nhắc thì không lặp ở RAG")

    def test_phat_hien_lai_loi_nhac_dang_cho_khong_nhan_doi(self):
        self.gui_sang_bang()
        cd.apply_conflict_decisions("VB_moi", {"bo_qua_kiem_tra": True})
        self.assertEqual(len(cd._doc_kho_loi_nhac()), 1)
        self.assertIsNone(self.sb.pending_cross("VB_moi"))


class TestRebuildThat(_Base):
    """FAISS thật (embedding giả): loại/sửa đoạn phải thể hiện trong index."""
    rebuild_that = True

    def docs_trong_faiss(self):
        from langchain_community.vectorstores import FAISS
        vs = FAISS.load_local(str(self.sb.vec_dir), FakeEmbeddings(), allow_dangerous_deserialization=True)
        return {d.page_content for d in vs.docstore._dict.values()}

    def test_loai_doan_mat_khoi_faiss(self):
        it = self.tao_pending()
        self.assertTrue(any("600" in t for t in self.docs_trong_faiss()))
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": "loai_doan"}])
        self.assertFalse(any("600" in t for t in self.docs_trong_faiss()))

    def test_sua_doan_noi_dung_moi_vao_faiss(self):
        it = self.tao_pending()
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": "sua_doan",
                                                            "noi_dung_moi": "Học phí ngành CNTT là 500 nghìn đồng mỗi tín chỉ"}])
        tx = self.docs_trong_faiss()
        self.assertFalse(any("600" in t for t in tx)); self.assertTrue(any("CNTT là 500" in t for t in tx))

    def test_giu_doan_khong_dung_faiss(self):
        it = self.tao_pending()
        fp = (self.sb.vec_dir / cd.FAISS_FINGERPRINT_FILE).read_text()
        cd.ap_dung_quyet_dinh_cheo_cau_truc_web("VB_moi", [{**it, "action": "giu_doan"}])
        self.assertEqual((self.sb.vec_dir / cd.FAISS_FINGERPRINT_FILE).read_text(), fp)
        self.assertTrue(any("600" in t for t in self.docs_trong_faiss()))


if __name__ == "__main__":
    unittest.main()
