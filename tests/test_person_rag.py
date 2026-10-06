"""[GĐ-B1] Câu hỏi 1 giảng viên về thứ bảng không có -> RAG. Không cần Ollama."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as a


def _row(q):
    hs = [h for h in a.matcher.match(q) if h.table == "giangvien"]
    assert len(hs) == 1, (q, [h.pk for h in hs])
    return hs[0].pk, hs[0].rows.iloc[0].to_dict()


class TestPersonRag(unittest.TestCase):
    def gap(self, q):
        _, row = _row(q)
        return a.uncovered_content(q, "giangvien", a.matcher.registry["giangvien"], row)

    def test_gap_detected(self):
        self.assertEqual(self.gap("Kinh nghiệm làm việc của TS. Nguyễn Quang Huy trường Công nghệ"),
                         "Kinh nghiệm làm việc")

    def test_table_fields_no_gap(self):
        for q in ("Số điện thoại của TS. Nguyễn Quang Huy trường Công nghệ",
                  "Email của Bùi Cẩm Vân", "Bùi Đức Thọ giữ chức vụ gì?",
                  "Học hàm của Bạch Ngọc Thắng là gì", "Phạm Thảo công tác ở đơn vị nào?",
                  "Bạch Ngọc Thắng có học vị gì?"):
            self.assertEqual(self.gap(q), "", q)

    def test_yesno_no_gap(self):
        self.assertEqual(self.gap("Bùi Cẩm Vân có phải Phó giáo sư không?"), "")
        self.assertEqual(self.gap("Bùi Cẩm Vân có phải là Trưởng khoa không?"), "")

    def test_person_chunks_filter(self):
        mine = SimpleNamespace(metadata={"entity_email": "huynqtkt@neu.edu.vn"}, page_content="x")
        other = SimpleNamespace(metadata={"entity_email": "khac@neu.edu.vn"}, page_content="y")
        by_title = SimpleNamespace(metadata={"chuong_hoac_muc": "TS. Nguyễn Quang Huy"}, page_content="z")
        unrelated = SimpleNamespace(metadata={"tieu_de": "Quy chế học bổng"}, page_content="w")
        got = a._person_chunks([(mine, 1), (other, 1), (by_title, 1), (unrelated, 1)],
                               "huynqtkt@neu.edu.vn", "Nguyễn Quang Huy")
        self.assertEqual([d for d, _ in got], [mine, by_title])

    def test_entity_chunks_ranked(self):
        pk = "huynqtkt@neu.edu.vn"
        got = a._entity_chunks_ranked(pk, "Kinh nghiệm làm việc")
        if not got:
            self.skipTest("kho không có chunk tiểu sử của người này")
        self.assertEqual(got[0][0].metadata.get("dieu"), "Kinh nghiệm làm việc")
        self.assertTrue(all(d.metadata.get("entity_email") == pk for d, _ in got))
        self.assertEqual(a._entity_chunks_ranked(pk, "khớp nhau"), [])

    # ---------- [GĐ-B7] lỗi so khớp bỏ dấu / từ vựng bảng ----------
    def test_no_false_cover_by_row_tokens(self):
        """"giảng"(trong "Giảng viên chính"), "Công"(trong "Trường Công nghệ") không làm bảng
        'phủ' câu hỏi về giảng dạy / công bố."""
        self.assertEqual(self.gap("Các môn thầy Nguyễn Trung Tuấn giảng dạy"), "giảng dạy")
        self.assertEqual(self.gap("Công bố khoa học của thầy Nguyễn Trung Tuấn"), "Công bố khoa học")
        self.assertEqual(self.gap("Sách giáo trình của Trần Thị Bích"), "Sách giáo trình")
        self.assertEqual(self.gap("Chứng chỉ của TS. Nguyễn Quang Huy trường Công nghệ"), "Chứng chỉ")

    def test_honorific_by_phrase_not_by_token(self):
        # "chỉ" (có dấu) không phải "chị"; "giáo" không phải "giáo sư"
        self.assertIn("chỉ", self.gap("Chứng chỉ của Trần Thị Bích").lower())
        self.assertEqual(self.gap("Nguyễn Trung Tuấn giảng viên chính hạng mấy?"), "")
        self.assertEqual(self.gap("Nguyễn Trung Tuấn có học hàm gì?"), "")

    def test_mixed_question_reports_covered_terms(self):
        _, row = _row("Nguyễn Trung Tuấn giảng dạy ở đơn vị nào?")
        gap, covered = a.uncovered_content("Nguyễn Trung Tuấn giảng dạy ở đơn vị nào?", "giangvien",
                                           a.matcher.registry["giangvien"], row, return_covered=True)
        self.assertEqual(gap, "giảng dạy")
        self.assertTrue(covered)          # "đơn vị" là cột bảng -> không trả nguyên văn mục
        gap2, covered2 = a.uncovered_content("Các môn thầy Nguyễn Trung Tuấn giảng dạy", "giangvien",
                                             a.matcher.registry["giangvien"], row, return_covered=True)
        self.assertEqual((gap2, covered2), ("giảng dạy", []))

    def test_long_text_values_not_in_vocab(self):
        ph = a._table_phrase_vocab("giangvien")
        self.assertFalse(any(len(p.split()) > a.PHRASE_VOCAB_MAX_WORDS for p in ph
                             if p not in {a.normalize_vn(str(c)) for c in a.matcher.dataframe_safe("giangvien").columns}
                             and len(p.split()) > 12))

    def test_ranking_prefers_title(self):
        got = a._entity_chunks_ranked("huynqtkt@neu.edu.vn", "Công bố khoa học")
        self.assertTrue(got and all(d.metadata.get("dieu") == "Công bố khoa học" for d, _ in got))

    def test_verbatim_short_sections(self):
        got = a._entity_chunks_ranked("huynqtkt@neu.edu.vn", "Kinh nghiệm làm việc")
        text = a.render_person_sections(got)
        self.assertIsNotNone(text)
        for must in ("MetLife", "Worldquant", "ISFA", "Fubon Life"):   # đủ mục, không bỏ sót
            self.assertIn(must, text)
        self.assertNotIn("Trường Công nghệ", text)     # không gán đơn vị của bảng vào công việc cũ
        self.assertIsNone(a.render_person_sections(got, max_chars=50))   # quá dài -> để LLM


if __name__ == "__main__":
    unittest.main()
