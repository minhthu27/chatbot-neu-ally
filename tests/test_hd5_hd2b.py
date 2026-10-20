"""[dinhtuyen-5/2b] 0 LLM: bộ chặn TÊN bịa của agent bảng + bộ nhận diện "bảng thừa nhận thiếu dữ liệu"."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402


class TenBiaTest(unittest.TestCase):
    def test_ten_gia_bi_chan(self):
        out = "Dưới đây là danh sách:\n1. Nguyễn Văn A\n2. Trần Thị B\n3. Lê Văn C"
        self.assertGreaterEqual(len(A._agent_fabricated_names(out, "name\nBùi Cẩm Vân\nĐào Tuấn Anh", "Liệt kê phó giáo sư")), 2)

    def test_ten_co_trong_observation_khong_bi_chan(self):
        fam, vocab, full = A._person_name_vocab()
        real = sorted(full)[0]                      # một tên thật trong bảng (đã bỏ dấu)
        name = " ".join(w.capitalize() for w in real.split())
        self.assertEqual(A._agent_fabricated_names(f"Người đó là {name}.", real, ""), [])

    def test_ten_trong_cau_hoi_khong_bi_chan(self):
        fam, vocab, full = A._person_name_vocab()
        real = sorted(full)[0]
        name = " ".join(w.capitalize() for w in real.split())
        self.assertEqual(A._agent_fabricated_names(f"{name} làm ở khoa nào.", "", f"{name} làm ở đâu"), [])

    def test_cum_viet_hoa_khong_phai_ten_nguoi_khong_bi_chan(self):
        for t in ("Phòng Đào Tạo phụ trách việc này.", "Đại học Kinh tế Quốc dân có 16 giảng viên.", "Trường Công nghệ thuộc Đại học."):
            self.assertEqual(A._agent_fabricated_names(t, "", ""), [], t)

    def test_co_the_tat(self):
        old = A._rag_flag
        A._rag_flag = lambda name, default=True: False if name == "enable_name_guard" else default
        try:
            self.assertEqual(A._agent_fabricated_names("Nguyễn Văn A", "", ""), [])
        finally:
            A._rag_flag = old


class ThuaNhanThieuDuLieuTest(unittest.TestCase):
    def test_cau_dau_thua_nhan(self):
        for t in ("Xin chào bạn, hiện tại hệ thống của chúng tôi chưa có dữ liệu cụ thể về địa chỉ Văn phòng khoa.",
                  "Hiện tại, hệ thống chưa có dữ liệu về danh sách giáo sư.",
                  "Mình chưa xác định chắc chắn được dữ liệu cho câu hỏi này nên chưa đưa ra con số.",
                  "Không tìm thấy dữ liệu phù hợp với câu hỏi.",
                  "Chào bạn, hiện tại hệ thống chưa có thông tin về quy định này."):
            self.assertTrue(A._answer_admits_no_data(t), t)

    def test_cau_tra_loi_co_du_lieu_khong_bi_gan(self):
        for t in ("Điểm chuẩn ngành Kiểm toán năm 2024 là 27.79.",
                  "Dưới đây là thông tin bạn hỏi về **X**:\n- **Học hàm**: chưa có thông tin\n- **Đơn vị**: Khoa Y",
                  "**Marketing** có điểm chuẩn cao nhất ở mọi mục so được (ghép cùng năm và phương thức xét tuyển)",
                  "Khoa được thành lập năm 1968. Hiện chưa có dữ liệu về số lượng sinh viên."):
            self.assertFalse(A._answer_admits_no_data(t), t)


if __name__ == "__main__":
    unittest.main()
