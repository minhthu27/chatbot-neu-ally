"""[gioithieu2] 0 LLM: câu nối tiếp dùng danh từ loại trơn sau lượt RAG có tài liệu chủ đạo KHÔNG có số hiệu."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
from memory import resolver as R  # noqa: E402


def _st(title, kind="topic"):
    return {"focus": None, "last_resolved": "x", "turn": 1, "last_kind": kind,
            "topic": {"source": title.replace(" ", "_"), "title": title, "ts": 0}}


def _res(q, st):
    return R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg())


class TopicFollowupTest(unittest.TestCase):
    def test_ke_thua_khoa(self):
        st = _st("Giới thiệu khoa Công nghệ thông tin")
        r = _res("giới thiệu về khoa", st)
        self.assertEqual(r.kind, "dependent")
        self.assertEqual(r.question, "giới thiệu về khoa Công nghệ thông tin")
        r = _res("khoa có những ngành nào?", st)
        self.assertEqual(r.question, "khoa Công nghệ thông tin có những ngành nào?")

    def test_tai_lieu_mo_phong_moi(self):
        st = _st("Giới thiệu ban Quản lý dự án")       # danh từ "ban" không nằm trong cấu hình ("trung tâm" có từ p1p4)
        self.assertEqual(_res("giới thiệu về ban", st).kind, "standalone")
        st = _st("Giới thiệu Khoa Du lịch và Khách sạn")
        self.assertEqual(_res("Khoa có bao nhiêu giảng viên?", st).question,
                         "Khoa Du lịch và Khách sạn có bao nhiêu giảng viên?")

    def test_khong_ke_thua(self):
        st = _st("Giới thiệu khoa Công nghệ thông tin")
        for q in ("trường có bao nhiêu khoa?", "các khoa của trường", "khoa nào đào tạo kế toán?",
                  "giới thiệu khoa khác", "giới thiệu về trường", "Khoa Hệ thống thông tin quản lý ở đâu?"):
            self.assertNotEqual(_res(q, st).reason, "chủ đề tài liệu (không số hiệu)", q)

    def test_hit_chuc_vu_khong_chan(self):
        st = _st("Giới thiệu khoa Công nghệ thông tin")
        self.assertEqual(_res("Thế trưởng khoa là ai?", st).question, "Thế trưởng khoa Công nghệ thông tin là ai?")
        self.assertEqual(_res("Khoa Toán kinh tế ở phòng nào?", st).kind, "standalone")     # nêu đơn vị khác

    def test_chi_dinh_va_dau(self):
        st = _st("Giới thiệu Khoa Khoa học cơ sở")
        self.assertEqual(_res("Khoa đó năm 2026 tuyển sinh chương trình gì?", st).question,
                         "Khoa Khoa học cơ sở năm 2026 tuyển sinh chương trình gì?")
        st = _st("Giới thiệu về Trường Công nghệ")
        self.assertEqual(_res("Hiệu trưởng của trường là ai?", st).question,
                         "Hiệu trưởng của Trường Công nghệ là ai?")          # "trưởng" ≠ "trường"

    def test_cum_khuon_mau_ten_tai_lieu(self):
        self.assertIn("gioi thieu", A._title_boilerplate_bigrams(3))
        cits = [{"source_file": "Khác"}, {"source_file": "Giới_thiệu_Khoa_thống_kê"}]
        self.assertEqual(A._mem_topic_of(cits, "Cho mình biết đôi nét về Khoa Thống kê")["source"], "Giới_thiệu_Khoa_thống_kê")

    def test_chu_de_con_hieu_luc_sau_luot_bang(self):
        st = _st("Giới thiệu Khoa Hệ thống thông tin quản lý", kind="entity")
        st["topic_turn"] = st["turn"]
        self.assertEqual(_res("website của khoa đó là gì", st).question, "website của Khoa Hệ thống thông tin quản lý là gì")
        st["topic_turn"] = st["turn"] - 1                   # chủ đề từ 2 lượt trước -> hết hiệu lực
        self.assertNotEqual(_res("website của khoa đó là gì", st).reason, "chủ đề tài liệu (không số hiệu)")

    def test_o_do(self):
        st = _st("Giới thiệu Khoa Hệ thống thông tin quản lý")
        self.assertEqual(_res("Ở đó có bao nhiêu giảng viên?", st).question,
                         "Ở Khoa Hệ thống thông tin quản lý có bao nhiêu giảng viên?")

    def test_da_neu_don_vi_khac(self):
        st = _st("Giới thiệu khoa Công nghệ thông tin")
        for q in ("Còn khoa Thống kê thì trưởng khoa là ai?", "còn khoa thống kê thì trưởng khoa là ai?"):
            self.assertNotEqual(_res(q, st).reason, "chủ đề tài liệu (không số hiệu)", q)

    def test_chu_de_tu_cau_bang(self):
        self.assertEqual((A._mem_topic_from_question("Ai là trưởng khoa Khoa học dữ liệu và Trí tuệ nhân tạo?") or {})
                         .get("title", "").lower(), "giới thiệu khoa khoa học dữ liệu và trí tuệ nhân tạo")
        self.assertIn("công nghệ thông tin", (A._mem_topic_from_question("Trưởng khoa CNTT là thầy nào ạ?") or {})
                      .get("title", "").lower())
        self.assertIsNone(A._mem_topic_from_question("Điều kiện xét học bổng là gì?"))

    def test_chi_khi_luot_truoc_la_topic(self):
        st = _st("Giới thiệu khoa Công nghệ thông tin", kind="other")
        self.assertEqual(_res("giới thiệu về khoa", st).kind, "standalone")

    def test_mem_topic_of(self):
        cits = [{"source_file": "Giới_thiệu_Khoa_Du_lịch_và_Khách_sạn", "so_hieu": None}, {"source_file": "Khác"}]
        self.assertEqual(A._mem_topic_of(cits, "giới thiệu khoa du lịch và khách sạn")["title"],
                         "Giới thiệu Khoa Du lịch và Khách sạn")
        self.assertIsNone(A._mem_topic_of(cits, "giới thiệu khoa thống kê"))          # câu không nhắc tên tài liệu
        self.assertIsNone(A._mem_topic_of([{"source_file": "QĐ", "so_hieu": "110/QĐ"}], "QĐ"))
        self.assertIsNone(A._mem_topic_of([{"source_file": "Hệ_thống_thông_tin"}], "thống kê thông tin"))


if __name__ == "__main__":
    unittest.main()
