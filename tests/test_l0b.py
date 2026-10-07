"""[L0b] P1 router→RAG khi bảng thiếu cột, P2 nhãn ngữ cảnh, P3 lấy cả bảng, P4 mẫu viết tắt.
Không gọi LLM/embedding (vector store giả)."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as A
import approved_answers as k2
import patterns
from langchain_core.documents import Document

if not hasattr(A, "_build_rag_context"):     # code L0 (chưa có L0b) — vd deploy_l0.sh với L0_FROM_RELEASE=1
    raise unittest.SkipTest("code chưa có L0b")

PATS = [{"pattern": r"(?<![\w@./:\-])k(\d{2})(?![\w@./:\-])", "replace": r"khóa \1", "flags": "i"}]


class TestP4Patterns(unittest.TestCase):
    def test_replaced(self):
        for q, exp in [("học phí k68", "học phí khóa 68"), ("Học phí K65?", "Học phí khóa 65?"),
                       ("k66, k67 thế nào", "khóa 66, khóa 67 thế nào")]:
            self.assertEqual(patterns.apply_abbreviation_patterns(q, PATS), exp)

    def test_not_replaced(self):
        for q in ["câu K2 đã duyệt", "điểm chuẩn k2", "email abc.k68@neu.edu.vn", "xem http://neu.edu.vn/k68",
                  "lớp K65A", "mã ngành 7480201", "phương thức XTKH1", "k680", "kk68", "k6"]:
            self.assertEqual(patterns.apply_abbreviation_patterns(q, PATS), q, q)

    def test_bad_regex_skipped(self):
        self.assertEqual(patterns.apply_abbreviation_patterns("k68", [{"pattern": "(", "replace": "x"}]), "k68")

    def test_k2_key_shared(self):
        abbr = A.get_config().get("abbreviations")
        self.assertEqual(k2.question_key("học phí k68", abbr, PATS), k2.question_key("học phí khóa 68", abbr, PATS))
        # câu K2 hiện có không bị ảnh hưởng
        self.assertEqual(k2.question_key("Điểm chuẩn CNTT 2025", abbr, PATS),
                         k2.question_key("Điểm chuẩn CNTT 2025", abbr))

    def test_no_patterns_unchanged(self):
        self.assertEqual(patterns.expand_abbreviations("học phí k68", {}, None), "học phí k68")


class TestP1MissingColumn(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(A._missing_keyword_column(["nganh"], "hoc phi khoa 68"), "hoc phi")

    def test_present(self):
        self.assertIsNone(A._missing_keyword_column(["nganh"], "diem chuan nganh luat 2024"))
        self.assertIsNone(A._missing_keyword_column(["nganh"], "nganh nao cao nhat"))


def _doc(sf, n, content, dieu, extra=None):
    md = {"source_file": sf, "chunk_id": f"{sf}::{n:04d}", "dieu": dieu,
          "so_hieu": "985/QĐ-ĐHKTQD", "loai_van_ban": "Quy định", "tieu_de": "Quy định mức thu học phí năm học 2026-2027"}
    md.update(extra or {})
    return Document(page_content=content, metadata=md)


H1 = "| Đối tượng | Mức thu/tín chỉ |\n| :--- | :--- |\n"
H2 = "| Chương trình | Học phí/năm |\n| :--- | :--- |\n"
DOCS = [
    _doc("F", 0, "## Học phí hệ đại trà\nTính theo tín chỉ.", "Học phí hệ đại trà"),
    _doc("F", 1, H1 + "| Khóa 65, 66, 67 | 770.000 đồng |", "Học phí hệ đại trà"),
    _doc("F", 2, H1 + "| Khóa 68 | 880.000 đồng |", "Học phí hệ đại trà"),
    _doc("F", 3, "## CLC\nTính theo tháng.", "CLC"),
    _doc("F", 4, H2 + "| Chất lượng cao | 55 triệu |", "CLC"),
    _doc("F", 5, H2 + "| POHE | 55 triệu |", "CLC"),
    _doc("F", 6, H2 + "| Tiên tiến | 71 triệu |", "CLC"),
    _doc("G", 0, H2 + "| Khác | 1 |", "CLC", {"so_hieu": None, "tieu_de": "Văn bản khác"}),
]


class _FakeVS:
    def __init__(self, docs):
        self.docstore = SimpleNamespace(_dict={d.metadata["chunk_id"]: d for d in docs})


class TestP3P2(unittest.TestCase):
    def setUp(self):
        self._vs = A.vector_store
        A.vector_store = _FakeVS(DOCS)
        A._warning_ctx.ab_off = set()

    def tearDown(self):
        A.vector_store = self._vs
        A._warning_ctx.ab_off = set()

    def ids(self, docs):
        return [d.metadata["chunk_id"] for d in docs]

    def test_expand_whole_table_only(self):
        out = A._expand_table_rows([DOCS[4]])
        self.assertEqual(self.ids(out), ["F::0004", "F::0005", "F::0006"])   # không lấy bảng khác / file khác

    def test_trailing_note_same_section(self):
        src = DOCS[:3] + [_doc("F", 3, "*Ghi chú: khóa 68 tăng 2 đến 6%*", "Học phí hệ đại trà")] + DOCS[3:]
        docs = [Document(page_content=d.page_content,
                         metadata={**d.metadata, "chunk_id": f"{d.metadata['source_file']}::{i:04d}"})
                for i, d in enumerate(src)]
        A.vector_store = _FakeVS(docs)
        out = A._expand_table_rows([docs[1]])
        self.assertIn("*Ghi chú: khóa 68 tăng 2 đến 6%*", [d.page_content for d in out])
        self.assertNotIn("## CLC\nTính theo tháng.", [d.page_content for d in out])   # mục khác: không lấy

    def test_non_table_untouched(self):
        self.assertEqual(self.ids(A._expand_table_rows([DOCS[0], DOCS[3]])), ["F::0000", "F::0003"])

    def test_max_tables(self):
        out = A._expand_table_rows([DOCS[1], DOCS[4], DOCS[7]])
        self.assertIn("F::0002", self.ids(out))
        self.assertIn("F::0006", self.ids(out))
        self.assertEqual(self.ids(out).count("G::0000"), 1)        # bảng thứ 3 không mở rộng (G chỉ 1 dòng)

    def test_char_cap_keeps_nearest(self):
        orig = A._rag_int
        A._rag_int = lambda name, d: 100 if name == "table_expansion_max_chars" else orig(name, d)
        try:
            out = A._expand_table_rows([DOCS[4]])
        finally:
            A._rag_int = orig
        self.assertEqual(self.ids(out), ["F::0004", "F::0005"])        # dòng gần nhất trước

    def test_context_groups_table_and_labels_once(self):
        hits = [(d, None) for d in [DOCS[5], DOCS[3], DOCS[4], DOCS[6]]]
        ctx = A._build_rag_context(hits)
        self.assertEqual(ctx.count("| Chương trình | Học phí/năm |"), 1)
        self.assertLess(ctx.index("Chất lượng cao"), ctx.index("POHE"))    # thứ tự gốc
        self.assertIn("Quy định 985/QĐ-ĐHKTQD", ctx)
        self.assertIn("mục: CLC", ctx)

    def test_same_section_label_not_repeated(self):
        hits = [(DOCS[0], None), (DOCS[1], None), (DOCS[2], None)]
        ctx = A._build_rag_context(hits)
        self.assertEqual(ctx.count("mục: Học phí hệ đại trà"), 1)
        self.assertIn("770.000", ctx)
        self.assertIn("880.000", ctx)

    def test_label_has_date(self):
        m = {"so_hieu": "1786/QĐ-ĐHKTQD", "loai_van_ban": "Quyết định", "ngay_ban_hanh": "2021-10-12",
             "tieu_de": "Quy định Liêm chính học thuật", "source_file": "1786-QĐ-ĐHKTQD-12-10-2021-x"}
        self.assertEqual(A._doc_label(m, 60), "Quyết định 1786/QĐ-ĐHKTQD ngày 12/10/2021 – Quy định Liêm chính học thuật")
        m2 = {"loai_van_ban": "Thông báo", "tieu_de": "Phương hướng tuyển sinh",
              "source_file": "Thong-Bao-so-1559-ngay-26.6.2026-ve-phuong-huong"}
        self.assertIn("(tệp: Thong-Bao-so-1559-ngay-26.6.2026", A._doc_label(m2, 60))
        m3 = {"loai_van_ban": "Giới thiệu", "tieu_de": "Lịch sử NEU", "source_file": "Lich su NEU"}
        self.assertEqual(A._doc_label(m3, 60), "Giới thiệu – Lịch sử NEU")

    def test_flag_off_legacy(self):
        A._warning_ctx.ab_off = {"enable_section_labels"}
        self.assertFalse(A._rag_flag("enable_section_labels"))
        legacy = A._build_rag_context_legacy([(DOCS[4], None)])
        self.assertTrue(legacy.startswith("[F] | Chương trình"))


if __name__ == "__main__":
    unittest.main()


class TestAdminSide(unittest.TestCase):
    """admin_api dùng CÙNG mẫu khi tính khóa K2 lúc duyệt; regex lỗi bị chặn khi lưu cấu hình."""
    @classmethod
    def setUpClass(cls):
        import admin_api
        cls.a = admin_api

    def test_patterns_from_cfg(self):
        cfg = {"abbreviation_patterns": PATS, "rag": {"enable_abbreviation_patterns": True}}
        self.assertEqual(self.a._k2_abbr_patterns(cfg), PATS)
        self.assertIsNone(self.a._k2_abbr_patterns({**cfg, "rag": {"enable_abbreviation_patterns": False}}))

    def test_admin_key_equals_ask_key(self):
        abbr = A.get_config().get("abbreviations")
        self.assertEqual(k2.question_key("học phí k68", abbr, self.a._k2_abbr_patterns()),
                         A.k2.question_key(A.patterns.expand_abbreviations("học phí k68", abbr, A._abbr_patterns()),
                                           abbr, A._abbr_patterns()))

    def test_bad_regex_rejected(self):
        cfg = json.loads((BASE / "general_config.json").read_text(encoding="utf-8"))
        cfg["abbreviation_patterns"] = [{"pattern": "(", "replace": "x"}]
        self.assertTrue(any("regex lỗi" in e for e in self.a._gc_check(cfg)))
        cfg["abbreviation_patterns"] = PATS
        self.assertEqual(self.a._gc_check(cfg), [])
