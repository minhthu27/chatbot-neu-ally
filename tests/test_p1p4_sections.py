"""[p1p4] 0 LLM: khớp mục tài liệu cho tên trùng nhiều chỗ (biến thể ĐHCQ/CTTA, mục lá cùng tên), mục theo khóa chính thực thể
(tên cũ / mã), câu "học những môn gì" theo nội dung mục, "có … không" mô tả, câu chỉ nêu tên đơn vị."""
import io
import contextlib
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
import direct_answer  # noqa: E402


def _open(q):
    A._warning_ctx.ab_off = set()
    A._warning_ctx.section_route_nodes = None
    q = A.patterns.expand_abbreviations(q, A.get_config().get("abbreviations"), A._abbr_patterns())
    hs = [h for h in A.matcher.match(q) if h.table == "nganh"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return A._open_question_on_table("nganh", hs, q)
    finally:
        A._warning_ctx.section_route_nodes = None


class SectionMatchTest(unittest.TestCase):
    def test_bien_the_va_muc_la(self):
        S = A._sections()
        self.assertIn("kinh te quoc te", S.match_keys)          # (ĐHCQ) + (CTTA) cùng cha
        self.assertIn("kinh te so", S.match_keys)               # mục lá học phần cùng tên không tính
        for k in ("co hoi nghe nghiep", "quy che", "quy dinh", "to chuc thuc hien"):
            self.assertNotIn(k, S.match_keys, k)                # tên loại mục vẫn bị loại
        self.assertNotIn("kinh te quoc te", S.match_keys_legacy)

    def test_muc_theo_thuc_the(self):
        n = A._entity_section_nodes("nganh", "EP15")
        self.assertEqual(len(n), 1)
        self.assertIn("KHOA HỌC DỮ LIỆU TRONG TÀI CHÍNH", n[0][1][-1])
        n = A._entity_section_nodes("nganh", "EP02")                 # tên 2026 = tiêu đề mục, câu gõ "Actuary"
        self.assertTrue(n and "KHOA HỌC TÍNH TOÁN" in n[0][1][-1])

    def test_cau_mo_ta_di_rag(self):
        for q in ("Ngành Kinh tế số học gì, có học về AI không?", "Khoa học dữ liệu EP15 học những môn gì theo từng kỳ ạ",
                  "Luật kinh tế khác gì, học những môn nào", "Kinh tế quốc tế học gì vậy", "chương trình Actuary học gì",
                  "Quản trị khách sạn hệ chính quy học những môn chuyên ngành nào ạ",
                  "Học ngành Bảo hiểm thì học những môn gì, có chứng chỉ quốc tế không?"):
            self.assertTrue(_open(q), q)

    def test_cau_bang_giu_bang(self):
        for q in ("Ngành Kế toán xét tuyển những môn nào", "Ngành Kế toán có chỉ tiêu không", "Ngành Luật kinh tế tổ hợp môn gì",
                  "Ngành Marketing có xét XTKH1 không", "Điểm chuẩn EP15 năm 2025", "EP15 chỉ tiêu bao nhiêu",
                  "Ngành Quản trị khách sạn hệ số môn nào", "Ngành Kinh tế số"):
            self.assertFalse(_open(q), q)

    def test_co_khong(self):
        ph = {"chi tieu", "xtkh1", "phuong thuc xet tuyen", "xet tuyen"}
        self.assertFalse(direct_answer.has_compute_intent("Ngành X có học về AI không?", yesno_vocab=ph))
        self.assertTrue(direct_answer.has_compute_intent("Ngành X có chỉ tiêu không?", yesno_vocab=ph))
        self.assertTrue(direct_answer.has_compute_intent("Ngành X có học về AI không?"))       # mặc định: hành vi cũ

    def test_ab_off(self):
        A._warning_ctx.ab_off = {"section_title_variants", "enable_section_by_entity", "section_route_content_words",
                                 "section_route_phrase_vocab", "compute_yesno_needs_table_word"}
        q = "Ngành Kinh tế số học gì, có học về AI không?"
        hs = A.matcher.match(q)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(A._open_question_on_table("nganh", hs, q))
        A._warning_ctx.ab_off = set()

    def test_ten_don_vi_tran(self):
        self.assertTrue(A._bare_unit_question("Viện Đào tạo Sau đại học"))
        self.assertTrue(A._bare_unit_question("Phòng Hợp tác quốc tế?"))
        self.assertFalse(A._bare_unit_question("Phòng Hợp tác quốc tế ở đâu"))
        self.assertFalse(A._bare_unit_question("Ngành Marketing"))


if __name__ == "__main__":
    unittest.main()
