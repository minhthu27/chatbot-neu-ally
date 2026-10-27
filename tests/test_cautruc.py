"""[cautruc] 0 LLM: cấu trúc mục tài liệu (doc_sections), thứ tự tài liệu theo file chunk (R2), nhãn ngữ cảnh + chèn đoạn theo mục
(S-a/S-b), câu mô tả thực thể có mục riêng đi RAG (S-c). Dữ liệu MÔ PHỎNG (tên đơn vị bịa) — không phụ thuộc kho hiện tại."""
import sys
import types
import unittest
from pathlib import Path

from langchain_core.documents import Document

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
import doc_sections  # noqa: E402

N = A.normalize_vn


def D(cid, text, sf="sim", **md):
    return Document(page_content=text, metadata={"chunk_id": cid, "source_file": sf, **md})


def sim_docs():
    """Trường > Khoa Alpha > (Ngành Xenon: Học phần, Cơ hội nghề nghiệp) + Ngành Yttrium; tiêu đề trang 'BẢN TIN' lặp 3 lần."""
    return [
        D("sim::0", "# BẢN TIN\n# TRƯỜNG ZETA\n## KHOA ALPHA\nGiới thiệu khoa Alpha.", chuong_hoac_muc="BẢN TIN"),
        D("sim::1", "### XENON (ĐHCQ)\nNgành Xenon đào tạo kỹ sư.\n#### Học phần\nToán rời rạc, Mạng máy tính."),
        D("sim::2", "#### Cơ hội nghề nghiệp\nKỹ sư Xenon làm việc tại tập đoàn lớn.\n# BẢN TIN"),
        D("sim::3", "### YTTRIUM\nNgành Yttrium đào tạo chuyên gia.\n#### Học phần\nĐại số, Xác suất.\n# BẢN TIN"),
        D("sim::4", "#### Cơ hội nghề nghiệp\nChuyên gia Yttrium làm ở ngân hàng."),
        D("sim::5", "## KHOA BETA\nGiới thiệu khoa Beta."),
    ] + [D(f"sim::{i}", f"Nội dung khoa Beta phần {i}.") for i in range(6, 14)]


class SectionIndexTest(unittest.TestCase):
    def setUp(self):
        self.ix = doc_sections.SectionIndex({"sim": sim_docs()}, N)

    def test_duong_dan_theo_thu_tu_tai_lieu(self):
        self.assertEqual(self.ix.path["sim::1"][-2:], ("KHOA ALPHA", "XENON (ĐHCQ)"))   # nhãn tại dòng nội dung đầu chunk
        self.assertEqual(self.ix.path["sim::2"][-2:], ("XENON (ĐHCQ)", "Cơ hội nghề nghiệp"))
        self.assertEqual(self.ix.path["sim::4"][-2:], ("YTTRIUM", "Cơ hội nghề nghiệp"))
        self.assertNotIn("BẢN TIN", self.ix.path["sim::4"])      # tiêu đề trang lặp ≥3 bị bỏ

    def test_ten_rieng_khop_ten_loai_muc_khong(self):
        keys = set(self.ix.match_keys)
        self.assertIn("xenon", keys)                  # phần trong ngoặc bỏ khi so khớp
        self.assertIn("yttrium", keys)
        self.assertIn("khoa alpha", keys)
        self.assertNotIn("hoc phan", keys)            # tên LOẠI mục lặp dưới các mục cha anh em
        self.assertNotIn("co hoi nghe nghiep", keys)
        self.assertNotIn("ban tin", keys)

    def test_nut_la_khong_khop(self):
        # 'Cơ hội nghề nghiệp' là lá; một mục lá riêng lẻ không phải tên riêng
        ix = doc_sections.SectionIndex({"s": [D("s::0", "# TÀI LIỆU\n## Sứ mệnh\nNội dung sứ mệnh dài dài dài.")]}, N)
        self.assertNotIn("su menh", ix.match_keys)

    def test_mentioned_dai_truoc_khong_chong_lan(self):
        found = [k for k, _ in self.ix.mentioned("giới thiệu khoa Alpha", single_word_ok=lambda w: w == "nganh")]
        self.assertEqual(found, ["khoa alpha"])

    def test_tieu_de_mot_tu_can_danh_tu_loai(self):
        ok = lambda w: w in {"nganh", "khoa"}
        self.assertEqual([k for k, _ in self.ix.mentioned("ngành Xenon học gì", single_word_ok=ok)], ["xenon"])
        self.assertEqual(self.ix.mentioned("xenon là nguyên tố gì", single_word_ok=ok), [])

    def test_ngoac_viet_tat_khong_chen_giua_tieu_de(self):
        # "Khoa Alpha (ABC) …": phần trong ngoặc (viết tắt đã mở rộng) không được cắt đứt tiêu đề dài
        found = [k for k, _ in self.ix.mentioned("giới thiệu Khoa (ABC) Alpha", single_word_ok=lambda w: w == "khoa")]
        self.assertEqual(found, ["khoa alpha"])
        found = [k for k, _ in self.ix.mentioned("ngành Xenon (XN) học gì", single_word_ok=lambda w: w == "nganh")]
        self.assertEqual(found, ["xenon"])

    def test_nhan(self):
        self.assertEqual(self.ix.label("sim::4", 2), "YTTRIUM › Cơ hội nghề nghiệp")
        self.assertEqual(self.ix.label("khong-co"), "")

    def test_muc_con(self):
        node = self.ix.match_keys["xenon"][0]
        self.assertEqual(self.ix.nodes[node]["children"], ["Học phần", "Cơ hội nghề nghiệp"])


class _FakeVS:
    def __init__(self, docs):
        self.docstore = types.SimpleNamespace(_dict={d.metadata["chunk_id"]: d for d in docs})


class _Patched(unittest.TestCase):
    def setUp(self):
        self._old = (A.vector_store, dict(A._doc_order_cache), A._chunk_file_positions)
        self.docs = sim_docs()
        A.vector_store = _FakeVS(self.docs)
        A._doc_order_cache.update(vs=None, by_source={}, pos={}, sections=None)

    def tearDown(self):
        A.vector_store, cache, A._chunk_file_positions = self._old
        A._doc_order_cache.clear()
        A._doc_order_cache.update(cache)


class DocOrderTest(_Patched):
    def test_theo_vi_tri_file_chunk_khong_theo_ma(self):
        # chunk sau finalize mang mã băm: thứ tự mã đảo thứ tự tài liệu; vị trí trong file mới đúng
        pos = {"sim::0": 0, "sim::1": 1, "sim::2": 2, "sim::3": 3, "sim::4": 4, "sim::5": 5}
        for d, new in zip(self.docs, ["sim::h9", "sim::h2", "sim::h7", "sim::h1", "sim::h8", "sim::h3"]):
            old = d.metadata["chunk_id"]
            d.metadata["chunk_id"] = new
            pos[new] = pos.pop(old)
        A.vector_store = _FakeVS(self.docs)
        A._chunk_file_positions = lambda sources: pos
        A._doc_order_cache.update(vs=None)
        by_source, _ = A._doc_order()
        self.assertEqual([d.metadata["chunk_id"] for d in by_source["sim"]][:6],
                         ["sim::h9", "sim::h2", "sim::h7", "sim::h1", "sim::h8", "sim::h3"])

    def test_cho_tat_lui_ve_ma(self):
        A._chunk_file_positions = lambda sources: {d.metadata["chunk_id"]: 9 - i for i, d in enumerate(self.docs)}
        old = A._rag_flag
        A._rag_flag = lambda k, d=True: False if k == "enable_chunk_file_order" else old(k, d)
        try:
            A._doc_order_cache.update(vs=None)
            by_source, _ = A._doc_order()
            self.assertEqual([d.metadata["chunk_id"] for d in by_source["sim"]], sorted(d.metadata["chunk_id"] for d in self.docs))
        finally:
            A._rag_flag = old

    def test_khong_co_file_chunk_lui_ve_ma(self):
        by_source, _ = A._doc_order()          # 'sim' không có file chunk JSON
        self.assertEqual([d.metadata["chunk_id"] for d in by_source["sim"]], sorted(f"sim::{i}" for i in range(14)))


class SectionScopeTest(_Patched):
    def test_chen_dung_muc_duoc_nem(self):
        extra = A._section_scoped_extra("Ngành Xenon có cơ hội nghề nghiệp gì", [])
        ids = [d.metadata["chunk_id"] for d in extra]
        self.assertTrue(any(i.startswith("sim::1") for i in ids))
        self.assertIn("sim::2", ids)
        self.assertNotIn("sim::4", ids)                # cơ hội nghề nghiệp của ngành KHÁC không vào
        self.assertTrue(any(i.endswith("#muc_con") for i in ids))

    def test_tu_chung_khong_lap_chen_doan(self):
        # "học" có ở > 50% đoạn của mục -> không phân biệt; không đoạn nào có từ hiếm -> chỉ đoạn đầu mục + liệt kê mục con
        extra = A._section_scoped_extra("Ngành Xenon đào tạo chương trình gì", [])
        ids = [d.metadata["chunk_id"] for d in extra]
        self.assertTrue(any(i.endswith("#muc_con") for i in ids))
        self.assertNotIn("sim::3", ids)

    def test_khong_nem_muc_nao_thi_rong(self):
        self.assertEqual(A._section_scoped_extra("học phí năm 2025 là bao nhiêu", []), [])

    def test_tran_so_chunk_va_ky_tu(self):
        old = A._rag_int
        A._rag_int = lambda k, d: {"section_max_chunks": 1, "section_max_chars": 10 ** 6}.get(k, old(k, d))
        try:
            self.assertLessEqual(len(A._section_scoped_extra("Ngành Xenon học gì", [])), 1)
        finally:
            A._rag_int = old
        A._rag_int = lambda k, d: {"section_max_chars": 5}.get(k, old(k, d))
        try:
            self.assertEqual([d for d in A._section_scoped_extra("Ngành Xenon học gì", []) if "#muc_con" not in d.metadata["chunk_id"]], [])
        finally:
            A._rag_int = old

    def test_cho_tat(self):
        old = A._rag_flag
        A._rag_flag = lambda k, d=True: False if k == "enable_section_scope" else old(k, d)
        try:
            self.assertEqual(A._section_scoped_extra("Ngành Xenon học gì", []), [])
        finally:
            A._rag_flag = old

    def test_khong_trung_doan_da_co(self):
        extra = A._section_scoped_extra("Ngành Xenon học gì", [self.docs[1], self.docs[2]])
        ids = [d.metadata["chunk_id"] for d in extra]
        self.assertNotIn("sim::1", ids)
        self.assertNotIn("sim::2", ids)


class ThuGonMucChuaTest(_Patched):
    def setUp(self):
        super().setUp()
        for d in self.docs[6:]:                 # đoạn phụ của Khoa Beta xếp SAU (mã "sim::z…"), không lọt vào mục Xenon
            d.metadata["chunk_id"] = d.metadata["chunk_id"].replace("sim::", "sim::z")
        # Trường thứ hai để Trường Zeta không bao > 50% tài liệu (khớp được tên)
        self.docs += [D("sim::zz00", "# TRƯỜNG OMEGA\n## KHOA GAMMA\nGiới thiệu khoa Gamma.")] + \
                     [D(f"sim::zz{i:02}", f"Nội dung Omega {i}.") for i in range(1, 17)]
        A.vector_store = _FakeVS(self.docs)
        A._doc_order_cache.update(vs=None, by_source={}, pos={}, sections=None)

    def test_truong_hai_tang_chi_doan_mo_dau_va_muc_con(self):
        ids = [d.metadata["chunk_id"] for d in A._section_scoped_extra("giới thiệu trường Zeta có học phần gì", [])]
        self.assertTrue(any(i.endswith("#muc_con") for i in ids), ids)
        self.assertTrue(set(ids) <= {"sim::0", "sim::0#muc_con"}, ids)

    def test_khoa_mot_tang_khong_thu_gon(self):
        ids = [d.metadata["chunk_id"] for d in A._section_scoped_extra("giới thiệu khoa Alpha có học phần gì", [])]
        self.assertTrue(any(i in ids for i in ("sim::1", "sim::3")), ids)

    def test_cho_tat(self):
        old = A._rag_flag
        A._rag_flag = lambda k, d=True: False if k == "enable_section_container_compact" else old(k, d)
        try:
            ids = [d.metadata["chunk_id"] for d in A._section_scoped_extra("giới thiệu trường Zeta có học phần gì", [])]
        finally:
            A._rag_flag = old
        self.assertTrue(len(ids) > 2, ids)


class NhanNguCanhTest(_Patched):
    def test_nhan_la_duong_dan_muc(self):
        ctx = A._build_rag_context([(self.docs[4], 0.1)])
        text = ctx[0] if isinstance(ctx, tuple) else ctx
        self.assertIn("YTTRIUM", text)
        self.assertIn("Cơ hội nghề nghiệp", text)


class MoTaThucTheTest(unittest.TestCase):
    """Bảng `nganh` thật + mục tài liệu thật: dùng tín hiệu chung, chỉ khẳng định các ca không phụ thuộc nội dung tài liệu."""

    def _drop(self, q):
        import patterns
        q = patterns.expand_abbreviations(q, A.get_config().get("abbreviations"), A._abbr_patterns())
        hits = [h for h in A.matcher.match(q) if not str(h.ten_khop).startswith("[")]
        by = {}
        for h in hits:
            by.setdefault(h.table, []).append(h)
        if not hits:
            return any(A._open_question_on_table(t, [], q) for t in A.matcher.registry if A._multi_row_table(t))
        return any(A._open_question_on_table(t, hs, q) for t, hs in by.items())

    def test_giu_bang_khi_chi_nem_ten_hoac_hoi_cot_hoac_noi_tiep(self):
        for q in ("Ngành CNTT", "điểm chuẩn ngành CNTT năm 2025", "Chỉ tiêu ngành CNTT", "còn ngành KHMT?",
                  "Còn ngành Luật thì sao?", "thế ngành Kinh doanh quốc tế?", "ngành Marketing thì sao",
                  "công nghệ thông tin xét tuyển kết hợp bao nhiêu điểm", "ngành công nghệ thông tin của khoa nào",
                  "ngành CNTT dùng tổ hợp nào", "ngành CNTT lấy bao nhiêu điểm", "ngành CNTT xét tuyển bằng học bạ không"):
            self.assertFalse(self._drop(q), q)

    def test_mo_ta_di_rag(self):
        for q in ("cơ hội nghề nghiệp ngành CNTT", "Ngành KHMT học những gì", "ngành Marketing học những gì",
                  "Ngành Toán kinh tế học bao nhiêu tín chỉ và gồm những học phần chính nào?",
                  "Ngành An toàn thông tin ở NEU học những môn gì vậy ạ?"):     # "môn" (nhãn cột tổ hợp môn) không đủ giữ bảng
            self.assertTrue(self._drop(q), q)

    def test_co_the_tat(self):
        old = A._rag_flag
        A._rag_flag = lambda k, d=True: False if k == "enable_section_route" else old(k, d)
        try:
            self.assertFalse(self._drop("cơ hội nghề nghiệp ngành CNTT"))
        finally:
            A._rag_flag = old


if __name__ == "__main__":
    unittest.main()
