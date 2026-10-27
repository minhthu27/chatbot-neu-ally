"""[p1p4, sau gt7 — đề đã nhiễm] 0 LLM: tên có dấu "*", tên đơn vị gọi thiếu đuôi, cao–thấp + chênh lệch viết rời, đếm + nêu
tên, câu mô tả chỉ có mã không bị cổng "chưa đủ căn cứ" chặn."""
import io
import contextlib
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
from memory import resolver as R  # noqa: E402


class PostGt7Test(unittest.TestCase):
    def setUp(self):
        A._warning_ctx.ab_off = set()
        A._warning_ctx.section_route_nodes = None

    def tearDown(self):
        A._warning_ctx.section_route_nodes = None

    def test_ten_co_sao(self):
        f = A._mem_rag_turn_focus("giới thiệu ngành quản trị khách sạn giúp em")
        self.assertIsNotNone(f)                       # "Quản trị khách sạn" + "Quản trị khách sạn**" = 1 thực thể
        f = A._mem_rag_turn_focus("ngành an toàn thông tin học những môn gì")
        st = {"focus": A._mem_focus_entry(f[0], f[1], ""), "last_resolved": "ngành an toàn thông tin học những môn gì",
              "turn": 1, "last_kind": "other"}
        q = "còn kỹ thuật phần mềm thì sao"
        self.assertEqual(R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg()).question,
                         "ngành kỹ thuật phần mềm học những môn gì")

    def test_ten_don_vi_thieu_duoi(self):
        self.assertEqual(A._mem_unit_from_question("Phòng Khảo thí và Đảm bảo chất lượng làm gì")["title"],
                         "Phòng Khảo thí và Đảm bảo chất lượng Giáo dục")
        self.assertIsNone(A._mem_unit_from_question("Phòng Quản lý làm gì"))

    def test_cao_thap_viet_roi(self):
        q = "ngành kinh doanh quốc tế từ 2020 đến 2026 năm nào điểm chuẩn cao nhất, cao hơn năm thấp nhất bao nhiêu"
        hs = A.matcher.match(q)
        with contextlib.redirect_stdout(io.StringIO()):
            r = A._try_table_ops_all("nganh", A.matcher.registry["nganh"], q, [str(hs[0].pk)])
        self.assertIn("cao nhất năm 2025 (28.6)", r)
        self.assertIn("**1.1**", r)

    def test_dem_va_neu_ten(self):
        with contextlib.redirect_stdout(io.StringIO()):
            r = A._try_table_query("giangvien", A.matcher.registry["giangvien"],
                                   "Khoa Môi trường, Biến đổi khí hậu và Đô thị có mấy giáo sư, là ai")
        self.assertIn("Đinh Đức Trường", r)
        self.assertIn("Trần Thọ Đạt", r)

    def test_cong_can_cu(self):
        A._get_trace()["rag_max_cos"] = 0.40
        self.assertIsNotNone(A._no_evidence_gate(None, False, "EP16 học những môn gì vậy"))
        A._warning_ctx.section_route_nodes = [("x", ("y",))]
        self.assertIsNone(A._no_evidence_gate(None, False, "EP16 học những môn gì vậy"))


if __name__ == "__main__":
    unittest.main()
