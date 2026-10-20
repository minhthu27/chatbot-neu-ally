"""[dinhtuyen-2] 0 LLM: (a) gợi ý tên gần đúng không còn đưa tên rác; gõ sai nhẹ vẫn gợi ý; (b) nhận diện bảng thất bại."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402


class GoiYTenTest(unittest.TestCase):
    def names(self, q):
        return [n for n, _ in A._name_suggestions(q)]

    def test_nganh_khong_ton_tai_khong_goi_y_rac(self):
        for q in ("Điểm chuẩn ngành Y đa khoa của trường năm nay là bao nhiêu?", "Danh sách các ngành POHE"):
            self.assertEqual(self.names(q), [], q)

    def test_go_sai_nhe_van_goi_y(self):
        self.assertIn("Marketing", self.names("Điểm chuẩn ngành Marketting năm 2024"))
        self.assertTrue(any("Kiểm toán" in n for n in self.names("điểm chuẩn ngành Kiểm tonn 2024")))

    def test_nguong_doc_tu_cau_hinh(self):
        old = A._rag_cfg
        A._rag_cfg = lambda: {"name_suggest_min": 0.99}
        try:
            self.assertEqual(self.names("Điểm chuẩn ngành Marketting năm 2024"), [])
        finally:
            A._rag_cfg = old


class BangThatBaiTest(unittest.TestCase):
    def setUp(self):
        self._t = A._get_trace

    def tearDown(self):
        A._get_trace = self._t

    def test_unsure_la_that_bai(self):
        A._get_trace = lambda: {"agent_answer": "unsure_debug_output"}
        self.assertEqual(A._table_attempt_failed("[nganh]\nMình chưa xác định…"), "agent_unsure")

    def test_rong_la_that_bai(self):
        A._get_trace = lambda: {"agent_answer": "observation"}
        self.assertEqual(A._table_attempt_failed("[nganh]\n"), "empty")
        self.assertEqual(A._table_attempt_failed("[nganh]\n" + A._EMPTY_ANSWER_TEXTS[0]), "empty")

    def test_co_du_lieu_khong_that_bai(self):
        A._get_trace = lambda: {"agent_answer": "final_verified"}
        self.assertIsNone(A._table_attempt_failed("[nganh]\nĐiểm chuẩn Kiểm toán 2024: 27.79"))


if __name__ == "__main__":
    unittest.main()
