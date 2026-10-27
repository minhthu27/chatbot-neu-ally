"""[p1p4] 0 LLM: câu nối tiếp về ĐƠN VỊ (phòng / viện / khoa) và "còn X thì sao?" sau lượt RAG mô tả ngành."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
from memory import resolver as R  # noqa: E402


def _st(title, kind="topic", source=True, focus=None):
    return {"focus": focus, "last_resolved": "x", "turn": 1, "last_kind": kind, "topic_turn": 1,
            "topic": {"source": title.replace(" ", "_") if source else None, "title": title, "ts": 0}}


def _res(q, st):
    return R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg())


class UnitTopicTest(unittest.TestCase):
    def test_chu_de_don_vi_tu_du_lieu(self):
        self.assertEqual(A._mem_unit_from_question("Phòng Hợp tác quốc tế có nhiệm vụ gì")["title"], "Phòng Hợp tác quốc tế")
        self.assertIsNone(A._mem_unit_from_question("Điều kiện xét học bổng là gì?"))
        self.assertIsNone(A._mem_unit_from_question("Phòng Quản lý đào tạo và Phòng Hợp tác quốc tế ở đâu"))   # 2 đơn vị

    def test_danh_tu_don_vi(self):
        st = _st("Phòng Quản lý đào tạo", source=False)
        self.assertEqual(_res("phòng đó ở đâu", st).question, "Phòng Quản lý đào tạo ở đâu")
        self.assertEqual(_res("trưởng phòng là ai", st).question, "trưởng Phòng Quản lý đào tạo là ai")
        self.assertEqual(_res("phòng ở đâu?", st).question, "Phòng Quản lý đào tạo ở đâu?")

    def test_thuoc_tinh_don_vi(self):
        st = _st("Giới thiệu Khoa thống kê")
        self.assertEqual(_res("văn phòng ở đâu", st).question, "văn phòng của Khoa thống kê ở đâu")
        self.assertEqual(_res("phòng làm việc ở đâu", st).question, "phòng làm việc của Khoa thống kê ở đâu")
        self.assertEqual(_res("website là gì?", st).question, "website của Khoa thống kê là gì?")

    def test_khong_ke_thua(self):
        st = _st("Phòng Quản lý đào tạo", source=False)
        for q in ("thư viện ở đâu", "điều kiện để được xét học bổng khuyến khích học tập là gì",
                  "học phí hệ đại trà khóa 68 bao nhiêu một tín chỉ", "Phòng Hợp tác quốc tế ở đâu?",
                  "trưởng phòng đào tạo là ai", "Viện Đào tạo Sau đại học ở đâu", "các phòng ban của trường"):
            self.assertEqual(_res(q, st).question, q, q)

    def test_vua_noi_ve_nguoi(self):
        pk = A.matcher.match("trưởng Khoa thống kê là ai")[0].pk
        st = _st("Giới thiệu Khoa thống kê", kind="entity", focus=A._mem_focus_entry("giangvien", pk, "cô"))
        self.assertNotIn("Khoa thống kê", _res("email là gì", st).question)       # email của người vừa nói
        self.assertIn("Khoa thống kê", _res("văn phòng ở đâu", st).question)

    def test_het_hieu_luc(self):
        st = _st("Phòng Quản lý đào tạo", kind="other", source=False)
        st["topic_turn"] = 0
        self.assertEqual(_res("trưởng phòng là ai", st).kind, "standalone")


class RagTurnFocusTest(unittest.TestCase):
    def test_thuc_the_duy_nhat(self):
        self.assertEqual(A._mem_env.entity_name(*A._mem_rag_turn_focus("Toán kinh tế học gì")), "Toán kinh tế")
        self.assertEqual(A._mem_env.entity_name(*A._mem_rag_turn_focus("Giới thiệu ngắn gọn ngành Kinh tế đầu tư")).lower(),
                         "kinh tế đầu tư")
        self.assertIsNone(A._mem_rag_turn_focus("So sánh ngành Marketing và Kế toán"))
        self.assertIsNone(A._mem_rag_turn_focus("trưởng khoa là ai"))                 # chỉ khớp qua chức vụ

    def test_con_x_thi_sao(self):
        f = A._mem_rag_turn_focus("Ngành Marketing ở NEU học gì?")
        st = {"focus": A._mem_focus_entry(f[0], f[1], ""), "last_resolved": "Ngành Marketing ở NEU học gì?",
              "turn": 1, "last_kind": "other"}
        self.assertEqual(_res("Công nghệ Marketing thì sao", st).question, "Ngành Công nghệ Marketing ở NEU học gì?")
        self.assertEqual(_res("còn kinh tế quốc tế thì sao ạ?", st).question, "Ngành Kinh tế quốc tế ở NEU học gì?")
        self.assertEqual(_res("ngành đó tổng bao nhiêu tín chỉ", st).question, "ngành Marketing tổng bao nhiêu tín chỉ")


if __name__ == "__main__":
    unittest.main()
