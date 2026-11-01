"""[noinfo] Nhận diện câu trả lời bảng "dữ liệu không chứa thông tin này"; câu có dữ liệu / số liệu / danh sách KHÔNG bị nhận nhầm."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from answer_signals import says_no_info as N


class TestNoInfo(unittest.TestCase):
    def test_negatives(self):
        for t in ["Không tìm thấy thông tin về các trường con thuộc Đại học KTQD trong dữ liệu. Dữ liệu hiện có chỉ chứa thông tin về các ngành.",
                  "Dữ liệu trong dữ liệu không chứa thông tin về các trường đại học hoặc các cơ sở của Đại học.",
                  "Dữ liệu trong dữ liệu chỉ chứa thông tin về các **ngành đào tạo** (ví dụ: A, B).",
                  "Không có thông tin về chủ đề này trong bảng dữ liệu.",
                  "Bảng dữ liệu hiện tại không có cột nào liệt kê các trường thành viên.",
                  "Xin lỗi, hiện tại hệ thống không tìm thấy dữ liệu về nội dung này.",
                  "Không thể xác định được từ dữ liệu trong bảng.",
                  "Không tìm thấy dữ liệu về ngành X năm 2024 trong dữ liệu."]:
            self.assertTrue(N(t), t)

    def test_positives_not_flagged(self):
        for t in ["Có **5** giảng viên với đơn vị công tác **Ban Giám đốc**:\n\n- A — Phó Giám đốc\n- B — Phó Giám đốc",
                  "**Kiểm toán** có điểm chuẩn cao nhất:\n\n- 2025 · Chuẩn: Kiểm toán 28.38 — Kế toán (mã TT1) không có dữ liệu → cao nhất **Kiểm toán**",
                  "Điểm chuẩn của ngành **Công nghệ thông tin** năm 2025 là **25.89**.",
                  "| Ngành | Điểm |\n|---|---|\n| A | 25.1 |",
                  "Giảng viên Nguyễn Văn A hiện công tác tại Khoa Marketing, chức vụ Trưởng khoa.",
                  "Có 3 trường thành viên: Công nghệ, Kinh doanh, Kinh tế và Quản lý công.",
                  "", None]:
            self.assertFalse(N(t), t)

    def test_extra_patterns(self):
        self.assertFalse(N("Rất tiếc, mình bó tay."))
        self.assertTrue(N("Rất tiếc, mình bó tay.", [r"\bbo tay\b"]))
        self.assertFalse(N("Rất tiếc, mình bó tay.", ["(["]))       # regex hỏng bị bỏ qua, không văng lỗi


if __name__ == "__main__":
    unittest.main()
