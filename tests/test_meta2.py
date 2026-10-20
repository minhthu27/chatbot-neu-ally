"""[meta2 17/10] Unit test cơ chế (0 LLM): router mở rộng (prompt/parse), định danh văn bản tự động từ catalog, nhãn PHẦN theo
cấu trúc thật, chỉ định không đối tượng, chất lượng cấu trúc + đoạn đại diện, danh mục có cả bảng lẫn văn bản.
Dùng docstore + registry THẬT (như các test khác). Không assert nguyên văn câu trả lời LLM.
"""
import json
import pickle
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import corpus_catalog as cc  # noqa: E402
import meta_route as mr  # noqa: E402

_CAT = None


def real_catalog():
    global _CAT
    if _CAT is None:
        with open(BASE / "data" / "processed" / "vectorstore" / "index.pkl", "rb") as f:
            ds = pickle.load(f)[0]
        reg = json.loads((BASE / "registry.json").read_text(encoding="utf-8"))
        _CAT = cc.build(ds._dict.values(), reg, cc.load_overlay(str(BASE / "data" / "catalog" / "catalog_overlay.json")),
                        str(BASE / "data" / "processed" / "markdown"),
                        lambda n: pd.read_csv(BASE / reg[n]["path"]))
    return _CAT


OLD_PROMPT = '''Câu hỏi: "Q?"

Các bảng dữ liệu có sẵn (CHỈ dùng khi câu hỏi cần tra cứu số liệu/danh sách cụ thể từ bảng):
  - "nganh": X

QUY TẮC: Nếu câu hỏi hỏi về NỘI DUNG VĂN BẢN (quy chế, quyết định, quy định, điều khoản,
thủ tục, quy trình...), PHẢI chọn "rag" - dù câu hỏi có chứa số (số hiệu văn bản, số điều,
số khoản...) thì đó KHÔNG đồng nghĩa với việc cần tra bảng dữ liệu.

Trả lời DUY NHẤT 1 dòng JSON, không thêm chữ nào khác, đúng định dạng:
{"tool": "table" hoặc "rag", "table": "<tên bảng nếu tool=table, hoặc null>"}'''


class TestRouter(unittest.TestCase):
    def test_meta_off_prompt_identical_to_old(self):
        self.assertEqual(mr.build_router_prompt("Q?", '  - "nganh": X', meta=False), OLD_PROMPT)

    def test_meta_on_prompt_has_labels_and_principle(self):
        p = mr.build_router_prompt("Q?", '  - "nganh": X', meta=True)
        for k in ('"catalog"', '"capability"', '"overview"', '"table"', '"rag"', "BƯỚC 1", "BƯỚC 2", "BƯỚC 3",
                  '"tables"', 'Câu hỏi: "Q?"', '  - "nganh": X', "KHÔNG có nghĩa là cần tra bảng"):
            self.assertIn(k, p)

    def test_parse_safe_defaults(self):
        names = ["nganh", "giangvien"]
        P = mr.parse_router_output
        self.assertEqual(P('{"tool":"table","table":"nganh"}', names, True)["tool"], "table")
        self.assertEqual(P('{"tool":"table","table":"khong_co"}', names, True)["tool"], "rag")
        self.assertEqual(P('{"tool":"catalog"}', names, False)["tool"], "rag")          # cờ tắt → không nhận nhãn meta
        self.assertEqual(P('{"tool":"overview","tables":["nganh","xx",3]}', names, True)["tables"], ["nganh"])
        self.assertEqual(P("không phải json", names, True)["tool"], "rag")
        self.assertEqual(P('{"tool":"lung_tung"}', names, True)["tool"], "rag")
        self.assertEqual(P('{"tool":"capability","why":"hỏi trợ lý làm gì"}', names, True)["why"], "hỏi trợ lý làm gì")


class TestIdentifyDoc(unittest.TestCase):
    def setUp(self):
        self.cat = real_catalog()

    def one(self, q):
        st, sfs, _ = mr.identify_doc(q, self.cat)
        return sfs[0] if st == "one" else (st, sfs)

    def test_by_number(self):
        self.assertEqual(self.one("QĐ 756 gồm những nội dung gì"), "QĐ Quy che nguoi hoc")
        self.assertEqual(self.one("thông báo 1559 nói về gì"),
                         "Thong-Bao-so-1559-ngay-26.6.2026-ve-phuong-huong-tuyen-sinh-DHCQ-nam-2027-cua-DH-KTQD")

    def test_by_name_without_alias(self):
        self.assertEqual(self.one("quy chế công tác người học gồm những nội dung gì"), "QĐ Quy che nguoi hoc")
        self.assertEqual(self.one("Quy định tiếp công dân trình bày gì"), "QD ve viec ban hanh Quy dinh tiep cong dan")

    def test_shared_number_is_ambiguous(self):
        st, sfs, _ = mr.identify_doc("QĐ 501 gồm những nội dung gì", self.cat)
        self.assertEqual(st, "many")
        self.assertEqual(len(sfs), 2)

    def test_generic_words_do_not_identify(self):
        for q in ("tóm tắt điều kiện tốt nghiệp", "các quy định về thi cử", "văn bản này nói gì", "trong này có gì"):
            self.assertEqual(mr.identify_doc(q, self.cat)[0], "none", q)

    def test_new_doc_identified_from_title_only(self):
        docs = [SimpleNamespace(metadata={"source_file": "moi_2027", "tieu_de": "Quy định về ký túc xá sinh viên năm 2027",
                                          "so_hieu": "77/QĐ-ĐHKTQD", "loai_van_ban": "Quyết định", "trang_thai": "active"},
                                page_content="x")]
        cat = cc.build(docs + [SimpleNamespace(metadata=dict(d.metadata), page_content="y")
                               for d in list(real_catalog().docs["QĐ Quy che nguoi hoc"]["chunks"])[:2]],
                       {}, {}, "/khong_co")
        self.assertEqual(mr.identify_doc("quy định về ký túc xá sinh viên gồm những gì", cat)[1], ["moi_2027"])
        self.assertEqual(mr.identify_doc("QĐ 77 gồm những gì", cat)[1], ["moi_2027"])


class TestParts(unittest.TestCase):
    def test_roman_arabic_equivalent(self):
        self.assertEqual(mr.part_refs("Chương II trình bày gì"), {("chuong", 2)})
        self.assertEqual(mr.part_refs("chuong 2 trinh bay gi"), {("chuong", 2)})
        self.assertEqual(mr.part_refs("Phụ lục 1 và Điều 5"), {("phu luc", 1), ("dieu", 5)})

    def test_not_a_part(self):
        self.assertEqual(mr.part_refs("chương trình đào tạo gồm những gì"), set())
        self.assertEqual(mr.part_refs("quy chế gồm 5 chương"), set())

    def test_parts_checked_against_real_structure(self):
        cat = real_catalog()
        self.assertIn(("chuong", 2), cat.docs["QĐ Quy che nguoi hoc"]["parts"])
        self.assertNotIn(("chuong", 3), cat.docs["Số 3147-QD-DHKTQD-21_12_2022-Nhom tu van chinh sach"]["parts"])
        self.assertIn(("muc", 2), cat.docs["Giới_thiệu_Khoa_thống_kê"]["parts"])

    def test_deictic(self):
        self.assertTrue(mr.deictic_doc("Hãy tóm tắt văn bản này giúp mình"))
        self.assertTrue(mr.deictic_doc("Tài liệu đang mở nói về những nội dung chính nào?"))
        self.assertFalse(mr.deictic_doc("quy chế đào tạo gồm những gì"))
        self.assertFalse(mr.deictic_doc("trong này có gì"))


class TestStructureAndCatalog(unittest.TestCase):
    def setUp(self):
        self.cat = real_catalog()

    def test_quality_flags(self):
        q = {sf: d["chat_luong"]["tot"] for sf, d in self.cat.docs.items()}
        self.assertTrue(q["QĐ Quy che nguoi hoc"])
        self.assertTrue(q["quyche"])
        self.assertFalse(q["Danh-sach-cau-hoi-dap-Q-A-Tuyensinh-DHCQ-13-01-2026-dangbang-15-câu"])
        self.assertFalse(q["Quy trình học vụ Quản lý đào tạo "])

    def test_representative_spread_over_long_doc(self):
        sf = "GT Ngành và CTĐT - ĐHCQ 2026"
        reps = cc.representative_chunks(self.cat, sf)
        ids = [c.metadata["chunk_id"] for c in reps]
        allids = [c.metadata["chunk_id"] for c in self.cat.docs[sf]["chunks"]]
        self.assertLessEqual(len(reps), 8)
        self.assertGreater(allids.index(ids[-1]), len(allids) * 0.7)       # có đoạn ở cuối văn bản, không chỉ 8 mục đầu

    def test_representative_poor_structure_still_returns_content(self):
        reps = cc.representative_chunks(self.cat, "Quy trình học vụ Quản lý đào tạo ")
        self.assertTrue(1 <= len(reps) <= 3)

    def test_catalog_and_capability_cover_tables_and_docs(self):
        for txt in (cc.render_catalog(self.cat), cc.render_capability(self.cat)):
            self.assertIn("Điểm chuẩn".lower(), txt.lower())
            self.assertIn("giảng viên", txt.lower())
            self.assertIn("Quy chế công tác người học", txt)

    def test_clarify_renders_from_catalog(self):
        st, sfs, why = mr.identify_doc("QĐ 501 gồm những nội dung gì", self.cat)
        txt = cc.render_clarify_many(self.cat, sfs, why)
        for sf in sfs:
            self.assertIn(self.cat.docs[sf]["ten"], txt)
        self.assertIn("không xem được tài liệu bạn đang mở", cc.render_clarify_deictic(self.cat))



class TestDocDecision(unittest.TestCase):
    """[meta2-Lai] Tổng quan MỘT văn bản do code quyết định."""

    def setUp(self):
        self.cat = real_catalog()

    def act(self, q, sdn=None):
        d = mr.doc_decision(q, self.cat, sdn)
        return d["action"], d["docs"]

    def test_whole_doc_cue(self):
        self.assertTrue(mr.whole_doc_cue("QĐ 756 có những chương nào"))
        self.assertTrue(mr.whole_doc_cue("tóm tắt quy chế công tác người học"))
        self.assertFalse(mr.whole_doc_cue("quy chế đào tạo quy định gì về học lại"))
        self.assertFalse(mr.whole_doc_cue("giới thiệu khoa công nghệ thông tin"))

    def test_doc_overview(self):
        self.assertEqual(self.act("QĐ 756 gồm những nội dung gì"), ("doc", ["QĐ Quy che nguoi hoc"]))
        self.assertEqual(self.act("tóm tắt quy chế công tác người học"), ("doc", ["QĐ Quy che nguoi hoc"]))

    def test_specific_content_is_not_overview(self):
        for q in ("quy chế đào tạo quy định gì về học lại", "tóm tắt điều kiện tốt nghiệp", "điều kiện xét học bổng là gì",
                  "giới thiệu khoa công nghệ thông tin", "hệ thống tín chỉ hoạt động thế nào?"):
            self.assertEqual(self.act(q)[0], "none", q)

    def test_shared_number_clarify(self):
        self.assertEqual(self.act("QĐ 501 gồm những nội dung gì")[0], "clarify_many")

    def test_deictic(self):
        self.assertEqual(self.act("Hãy tóm tắt văn bản này giúp mình")[0], "clarify_deictic")
        self.assertEqual(self.act("Hãy tóm tắt văn bản này giúp mình", "756"), ("doc", ["QĐ Quy che nguoi hoc"]))
        self.assertEqual(self.act("Điều 5 của văn bản này quy định gì")[0], "rag_part")     # phần → không hỏi lại tổng quan

    def test_part_never_whole_overview(self):
        self.assertEqual(self.act("Chương II QĐ 756 trình bày gì"), ("rag_part", ["QĐ Quy che nguoi hoc"]))
        self.assertEqual(self.act("Chương III của QĐ 3147 gồm những nội dung gì"), ("rag_part", []))   # không có chương
        self.assertEqual(self.act("Tóm tắt riêng Phụ lục 1"), ("rag_part", []))


if __name__ == "__main__":
    unittest.main()


class RouterPromptGuardTest(unittest.TestCase):
    """[meta2-routerfix] 0 LLM: prompt meta không được kéo câu bảng (giảng viên, ngành…) sang rag như V4 đã thấy (#37–39)."""

    def test_prompt_khong_dua_giang_vien_vao_nhanh_rag(self):
        import meta_route as mr
        p = mr.build_router_prompt("Có bao nhiêu giảng viên tên Huy?", "  - \"giangvien\": giảng viên", meta=True)
        rag_clause = p[p.index("c) Còn lại"):p.index("Ví dụ đối chứng")]
        self.assertNotIn("giảng viên", rag_clause)
        tbl_clause = p[p.index("b) Câu cần SỐ LIỆU"):p.index("c) Còn lại")]
        for w in ("giảng viên", "đếm", "liệt kê", "→ \"table\""):
            self.assertIn(w, tbl_clause)
        self.assertLess(p.index("b) Câu cần SỐ LIỆU"), p.index("c) Còn lại"))

    def test_prompt_cu_giu_nguyen_khi_tat_meta(self):
        import meta_route as mr
        old = mr._ROUTER_BASE.format(q="x", tables="t") + mr._ROUTER_OLD_TAIL.format()
        self.assertEqual(mr.build_router_prompt("x", "t", meta=False), old)

    def test_rag_kem_tables_van_la_rag(self):
        import meta_route as mr
        r = mr.parse_router_output('{"tool":"rag","table":null,"tables":["giangvien"]}', ["giangvien"], meta=True)
        self.assertEqual(r["tool"], "rag")


class PhuongAnATest(unittest.TestCase):
    """[meta2-A] 0 LLM: tổng quan MỘT văn bản mặc định TẮT; chỉ giữ hỏi lại khi SỐ HIỆU trùng; hỏi một phần vẫn lọc RAG."""

    @classmethod
    def setUpClass(cls):
        import api8018
        cls.api = api8018
        cls.cat = real_catalog()

    def run_try(self, q, cfg=None):
        a = self.api
        saved = (a._meta_catalog, a._meta_cfg, a._meta_respond, a._meta_doc_overview)
        calls = []
        try:
            a._meta_catalog = lambda: self.cat
            a._meta_cfg = lambda: cfg or {}
            a._meta_respond = lambda kind, why, *x, **k: ("respond", kind)
            a._meta_doc_overview = lambda *x, **k: calls.append("overview") or ("TXT", [], False)
            a._warning_ctx.mem = None
            return a._meta_doc_try(q, "s", 0, None), calls
        finally:
            a._meta_catalog, a._meta_cfg, a._meta_respond, a._meta_doc_overview = saved

    def test_mac_dinh_tong_quan_mot_van_ban_di_rag(self):
        for q in ("QĐ 756 gồm những nội dung gì", "tóm tắt quy chế công tác người học", "Điều kiện dự thi kết thúc học phần gồm những gì?"):
            r, calls = self.run_try(q)
            self.assertIsNone(r, q)
            self.assertEqual(calls, [], q)

    def test_bat_co_thi_van_tong_quan(self):
        r, calls = self.run_try("QĐ 756 gồm những nội dung gì", {"doc_overview": True})
        self.assertEqual(calls, ["overview"])

    def test_so_hieu_trung_van_hoi_lai(self):
        r, _ = self.run_try("QĐ 501 gồm những nội dung gì")
        self.assertEqual(r, ("respond", "doc:clarify"))

    def test_ten_khop_nhieu_khong_hoi_lai(self):
        self.assertEqual(self.api.meta_route.doc_decision("Tóm lược mảng văn bản hành chính của trường: văn thư, thanh tra, một cửa, tiếp công dân", self.cat)["action"], "clarify_many")
        r, _ = self.run_try("Tóm lược mảng văn bản hành chính của trường: văn thư, thanh tra, một cửa, tiếp công dân")
        self.assertIsNone(r)


class RouterBuoc1GuardTest(unittest.TestCase):
    """[meta2-buoc1] 0 LLM: BƯỚC 1 đòi chủ thể tường minh; có ví dụ đối chứng; prompt tắt meta không đổi."""

    def test_buoc1_doi_chu_the_tuong_minh(self):
        import meta_route as mr
        p = mr.build_router_prompt("x", "t", meta=True)
        b1 = p[p.index("BƯỚC 1"):p.index("BƯỚC 2")]
        for w in ("chủ thể", "trợ lý", "kho dữ liệu", "KHÔNG phải catalog"):
            self.assertIn(w, b1)
        self.assertIn('"Nguồn kinh phí của quỹ học bổng gồm những gì?" → rag', p)
        self.assertIn("b) Câu cần SỐ LIỆU", p)           # sửa BƯỚC 3 trước đó còn nguyên

    def test_tat_meta_van_prompt_cu(self):
        import meta_route as mr
        self.assertEqual(mr.build_router_prompt("x", "t", meta=False),
                         mr._ROUTER_BASE.format(q="x", tables="t") + mr._ROUTER_OLD_TAIL.format())
