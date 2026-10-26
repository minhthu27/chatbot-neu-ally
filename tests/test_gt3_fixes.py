"""[gioithieu3] 0 LLM: đơn vị con của đơn vị (tầng bảng người), "năm đó", văn bản bị thay thế được nêu đích danh, dòng bảng
cùng nhóm khi mở rộng bảng. Có dữ liệu MÔ PHỎNG (không phụ thuộc bảng/văn bản thật)."""
import sys
import time
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
import table_query as TQ  # noqa: E402
from memory import resolver as R  # noqa: E402

_CFG = {"primary_key": "email", "name_columns": ["ten"], "table_kind": "nguoi", "group_columns": ["donvi"],
        "column_labels": {"ten": "Họ tên", "donvi": "Đơn vị", "hocham": "Học hàm"}, "query_nouns": ["nhân viên", "người"]}
_UNITS = ["Viện Alpha", "Viện Beta", "Phòng Gamma", "Phòng Delta"]
_DF = pd.DataFrame([{"email": f"u{i}@x", "ten": f"Người {i}", "donvi": _UNITS[i % 4],
                     "hocham": ("Phó giáo sư" if i % 3 == 0 else "Giáo sư" if i % 5 == 0 else "Không")}
                    for i in range(24)])


class DonViConTest(unittest.TestCase):
    def test_mo_phong(self):
        self.assertIsNone(TQ.try_answer(_DF, _CFG, "Viện Alpha gồm những phòng nào?"))
        self.assertIsNotNone(TQ.try_answer(_DF, _CFG, "Viện Alpha có bao nhiêu người?"))
        self.assertIsNotNone(TQ.try_answer(_DF, _CFG, "viện nào có nhiều phó giáo sư nhất"))

    def test_bang_that(self):
        cfg, df = A.matcher.registry["giangvien"], A.matcher.dataframe_safe("giangvien")
        ab = A.get_config().get("abbreviations")
        for q in ("Trường Công nghệ gồm những khoa nào?", "Khoa Toán kinh tế nằm ở phòng nào?"):
            self.assertIsNone(TQ.try_answer(df, cfg, q, abbreviations=ab), q)
        self.assertIsNotNone(TQ.try_answer(df, cfg, "Trường Công nghệ có bao nhiêu giảng viên?", abbreviations=ab))

    def test_don_vi_con_di_thang_rag(self):
        self.assertTrue(A._subunit_question("giangvien", "Trường Kinh tế và Quản lý công có những khoa nào?"))
        self.assertFalse(A._subunit_question("giangvien", "Trường Công nghệ có bao nhiêu giảng viên?"))
        q = "Trường Kinh tế và Quản lý công có những khoa nào?"
        self.assertEqual([h for h in A._drop_unexplained_hits(A.matcher.match(q), q) if h.table == "giangvien"], [])


class NamDoTest(unittest.TestCase):
    def _st(self, last, pk=None):
        f = {"table": "nganh", "pk": pk, "name": "Khoa học máy tính", "noun": "ngành", "ts": time.time()} if pk else None
        return {"focus": f, "last_resolved": last, "turn": 1, "last_kind": "entity" if pk else "other"}

    def _res(self, q, st):
        return R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg())

    def test_thay_nam(self):
        st = self._st("Chỉ tiêu ngành Khoa học máy tính năm 2024?", "7480101")
        self.assertEqual(self._res("Ngành đó năm đó chỉ tiêu bao nhiêu?", st).question,
                         "Ngành Khoa học máy tính năm 2024 chỉ tiêu bao nhiêu?")
        self.assertIn("năm 2024", self._res("Điểm chuẩn năm đó?", st).question)
        self.assertIn("Khoa học máy tính", self._res("Điểm chuẩn năm đó?", st).question)

    def test_khong_thay(self):
        st = self._st("So sánh điểm chuẩn Kế toán năm 2023 và 2024")
        self.assertNotIn("2023", self._res("năm đó ngành nào cao nhất?", st).question)       # câu trước 2 năm
        st = self._st("Chỉ tiêu ngành Khoa học máy tính năm 2024?", "7480101")
        self.assertEqual(self._res("năm nay điểm chuẩn bao nhiêu?", st).kind, "standalone")  # "năm nay" khác nghĩa


class VanBanThayTheTest(unittest.TestCase):
    def setUp(self):
        self._old = (A._superseded_docs, set(A._known_so_hieu))
        A._superseded_docs = lambda: {"77/QĐ-XYZ": {"new": "88/QĐ-XYZ", "valid_to": "2025-01-02"}}
        A._known_so_hieu.add("88/QĐ-XYZ")

    def tearDown(self):
        A._superseded_docs = self._old[0]
        A._known_so_hieu.discard("88/QĐ-XYZ")
        A._known_so_hieu.update(self._old[1])

    def test_neu_dich_danh(self):
        r = A._superseded_mention("Theo QĐ 77, thời hạn nộp hồ sơ là bao lâu?")
        self.assertEqual((r["old"], r["new"]), ("77/QĐ-XYZ", "88/QĐ-XYZ"))
        self.assertIn("02/01/2025", r["note"])

    def test_khong_bat_nham(self):
        for q in ("Có 77 sinh viên đạt học bổng", "QĐ 88 quy định gì?", "ngành có mã 7340077 điểm chuẩn bao nhiêu"):
            self.assertIsNone(A._superseded_mention(q), q)


class _Doc:
    def __init__(self, text):
        self.page_content, self.metadata = text, {}


class DongCungNhomTest(unittest.TestCase):
    def test_uu_tien_dong_cung_nhom(self):
        hdr = "| TT | Mã | Tên chương trình | Tên ngành |\n|---|---|---|---|\n"
        rows = [("A1", "Phân tích dữ liệu", "Toán học ứng dụng"), ("B1", "Kế toán số", "Kế toán"),
                ("B2", "Kiểm toán số", "Kế toán"), ("C1", "Marketing số", "Marketing"), ("C2", "PR", "Marketing"),
                ("D1", "Luật kinh tế", "Luật"), ("A2", "Rủi ro định lượng", "Toán học ứng dụng")]
        items = [_Doc(hdr + f"| {i} | {m} | {p} | {n} |") for i, (m, p, n) in enumerate(rows)]
        sc = A._table_sibling_scores(items, list(range(len(items))), [0])
        self.assertEqual(sorted(sc), [6])              # chỉ dòng cùng "Toán học ứng dụng", không phải dòng gần nhất

    def test_dong_tieu_de_bang_con_khong_uu_tien(self):
        # [gt5fix] chunk gộp nhiều bảng con: dòng trúng là TIÊU ĐỀ bảng con (toàn chữ) → không kéo tiêu đề bảng con khác
        hdr = "| Bước | Nội dung |\n|---|---|\n"
        rows = ["| Trình độ | IELTS (điểm*/9) | Điểm quy đổi |", "| Cao cấp | C2 | 7.5-9.0 |",
                "| Trình độ | TOEIC (điểm*/990) | Điểm quy đổi |", "| Cao cấp | C2 | 945-990 |", "| Trung cấp | B2 | 800-845 |",
                "| Trình độ | TOEFL (điểm*/120) | Điểm quy đổi |"]
        items = [_Doc(hdr + r) for r in rows]
        self.assertFalse(A._row_has_number(items[2]))
        self.assertTrue(A._row_has_number(items[4]))
        self.assertEqual(A._table_sibling_scores(items, list(range(len(items))), [2]), {})


class TopicChunkRankTest(unittest.TestCase):
    def test_doan_lien_he_duoc_chon(self):
        src = next((s for s in A._title_index() if len(A._title_index()[s][1]) > 8
                    and any("Phòng" in d.page_content and "Địa chỉ" in d.page_content for d in A._title_index()[s][1])), None)
        if not src:
            self.skipTest("kho không có tài liệu dài có đoạn địa chỉ")
        A._warning_ctx.rag_topic_source, A._warning_ctx.rag_topic_query = src, "văn phòng đơn vị này ở phòng nào, địa chỉ ở đâu?"
        try:
            ex = A._topic_source_extra([])
            self.assertTrue(any("Địa chỉ" in d.page_content for d in ex))
        finally:
            A._warning_ctx.rag_topic_source = A._warning_ctx.rag_topic_query = None


if __name__ == "__main__":
    unittest.main()
