"""[phanhoi] Câu GIỚI THIỆU trường/khoa/ngành được giới hạn độ dài; câu tra cứu / thống kê / liệt kê / thuộc tính thì KHÔNG.
Dùng tên lạ cho phần lớn ca để chứng minh không phụ thuộc dữ liệu thật."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import intro_answer as I


class TestClassify(unittest.TestCase):
    def kind(self, q, cfg=None):
        r = I.classify(q, cfg)
        return r[0] if r else None

    def test_intro_kinds(self):
        self.assertEqual(self.kind("giới thiệu trường Mây Xanh"), "truong")
        self.assertEqual(self.kind("Giới thiệu về Trường Kinh doanh"), "truong")
        self.assertEqual(self.kind("giới thiệu về đại học kinh tế quốc dân"), "truong")
        self.assertEqual(self.kind("giới thiệu khoa du lịch và khách sạn"), "khoa")     # "du lịch" không phải "lịch học"
        self.assertEqual(self.kind("cho mình thông tin tổng quan về viện Gió Lành"), "khoa")
        self.assertEqual(self.kind("tìm hiểu về khoa Cầu Vồng"), "khoa")
        self.assertEqual(self.kind("giới thiệu ngành học máy ứng dụng"), "nganh")       # "máy" ≠ "mấy"
        self.assertEqual(self.kind("ngành an toàn thông tin là gì"), "nganh")
        self.assertEqual(self.kind("giới thiệu chương trình kinh tế số"), "nganh")

    def test_not_intro(self):
        for q in ["Trường công nghệ có những khoa nào", "Khoa X đào tạo những ngành nào", "Ngành Y học những môn gì",
                  "Học phí năm học 2026-2027 là bao nhiêu", "Điều kiện tốt nghiệp đại học chính quy là gì",
                  "Cơ hội nghề nghiệp ngành kế toán", "Liệt kê các ngành của trường kinh doanh",
                  "Mã xét tuyển ngành kinh tế số là gì", "Ngành Marketing có mã là gì", "Sứ mệnh của Khoa Z là gì?",
                  "Chữ viết tắt của Phòng Quản lý đào tạo trong ký hiệu văn bản là gì?", "khoa X có mấy giảng viên",
                  "giới thiệu quy chế đào tạo trình độ đại học", "So sánh ngành A và ngành B", "Phòng đào tạo ở đâu",
                  "giới thiệu điểm chuẩn ngành kế toán", "giới thiệu lịch thi của khoa X", "xin chào"]:
            self.assertIsNone(I.classify(q), q)

    def test_config(self):
        self.assertIsNone(I.classify("giới thiệu khoa X", {"intro_length": {"enabled": False}}))
        self.assertEqual(I.classify("giới thiệu khoa X", {"intro_length": {"words": {"khoa": 120}}}), ("khoa", 120))
        self.assertIsNone(I.classify("giới thiệu khoa X học bổng", {"intro_length": {}}))
        self.assertIsNone(I.classify("giới thiệu khoa X nội trú", {"intro_length": {"exclude": ["nội trú"]}}))
        self.assertEqual(self.kind("điểm qua khoa X", {"intro_length": {"triggers": ["điểm qua"]}}), "khoa")

    def test_instruction(self):
        t = I.length_instruction("truong", 200)
        self.assertIn("200 từ", t)
        self.assertIn("KHÔNG bỏ sót tên", t)
        self.assertIn("câu mở đầu nêu nguồn và câu kết", t)


class TestWholeInstitution(unittest.TestCase):
    """[instov] Giới thiệu CHÍNH trường (tên trường + không đơn vị nào khác) -> chèn đoạn đầu mục tài liệu giới thiệu trường."""
    PH = ["truong dai hoc kinh te quoc dan", "dai hoc kinh te quoc dan", "dhktqd", "ktqd", "neu"]

    def whole(self, q):
        k = I.classify(q)
        return bool(k and k[0] == "truong" and I.whole_institution(q, self.PH))

    def test_yes(self):
        for q in ["giới thiệu về Đại học KTQD", "giới thiệu về NEU", "giới thiệu về Đại học Kinh tế Quốc dân",
                  "giới thiệu chung về NEU", "tổng quan về trường đại học kinh tế quốc dân", "giới thiệu trường ĐH KTQD",
                  "cho mình thông tin tổng quan về ĐHKTQD"]:
            self.assertTrue(self.whole(q), q)

    def test_no(self):
        for q in ["giới thiệu trường công nghệ", "giới thiệu khoa công nghệ thông tin của Đại học KTQD",
                  "giới thiệu ngành kế toán NEU", "Đại học KTQD có những trường nào", "học phí Đại học KTQD",
                  "giới thiệu quy chế đào tạo của NEU", "giới thiệu trường kinh doanh của NEU", "xin chào"]:
            self.assertFalse(self.whole(q), q)

    def test_custom_phrase(self):
        self.assertTrue(I.whole_institution("giới thiệu về Học viện Mẫu", ["hoc vien mau"]))
        self.assertFalse(I.whole_institution("giới thiệu về Học viện Mẫu", self.PH))


class TestUnitQuestion(unittest.TestCase):
    """[unitq] Liệt kê đơn vị của CHÍNH trường -> danh từ loại; đơn vị con / chủ đề khác -> None."""
    PH = TestWholeInstitution.PH

    def test_yes(self):
        for q, n in [("Đại học KTQD có những trường nào", "truong"), ("NEU có mấy trường", "truong"),
                     ("Đại học Kinh tế Quốc dân gồm những trường nào", "truong"), ("Các trường thành viên của Đại học KTQD", "truong"),
                     ("Đại học KTQD có những viện nào", "vien"), ("Đại học KTQD có bao nhiêu trung tâm", "trung tam"),
                     ("liệt kê các khoa của NEU", "khoa")]:
            self.assertEqual(I.unit_question(q, self.PH), n, q)

    def test_no(self):
        for q in ["Trường Công nghệ có những khoa nào", "Khoa CNTT có những ngành nào", "Đại học KTQD có những quy định nào về học phí",
                  "học phí Đại học KTQD", "giới thiệu về Đại học KTQD", "Đại học KTQD ở đâu", "có những trường nào"]:
            self.assertIsNone(I.unit_question(q, self.PH), q)

    def test_bare_subject(self):
        for q, n in [("đại học gồm những trường nào?", "truong"), ("Đại học có mấy trường", "truong"),
                     ("trường đại học gồm những khoa nào", "khoa"), ("Các trường thành viên của đại học", "truong"),
                     ("nhà trường có những viện nào", "vien"), ("Đại học này có bao nhiêu trung tâm", "trung tam")]:
            self.assertEqual(I.unit_question(q, self.PH), n, q)

    def test_bare_subject_not_other_units(self):
        for q in ["Viện đào tạo sau đại học có những phòng nào", "Đại học Bách Khoa có những trường nào", "đại học là gì",
                  "học đại học cần những giấy tờ nào", "đại học có những ngành nào", "Điểm chuẩn đại học có mấy khoa",
                  "Ngành Marketing đại học có những môn nào", "trường có những khoa nào"]:
            self.assertIsNone(I.unit_question(q, self.PH), q)
        self.assertEqual(I.unit_question("alpha gồm những ban nào", self.PH, {"institution_bare_subjects": ["alpha"], "institution_unit_nouns": ["ban"]}), "ban")

    def test_config_nouns(self):
        self.assertEqual(I.unit_question("NEU có những ban nào", self.PH, {"institution_unit_nouns": ["ban"]}), "ban")
        self.assertIsNone(I.unit_question("NEU có những trường nào", self.PH, {"institution_unit_nouns": ["ban"]}))


class TestEntityFilter(unittest.TestCase):
    def test_keys_and_mentions(self):
        keys = I.entity_keys(["TRƯỜNG MÂY XANH", "KHOA GIÓ LÀNH", "KẾ TOÁN (ĐHCQ)", "X", "LUẬT", "MARKETING (ĐHCQ)"])
        self.assertEqual(keys, ["truong may xanh", "khoa gio lanh", "ke toan", "marketing"])
        self.assertTrue(I.mentions("Khoa Gió Lành thuộc Trường Mây Xanh", keys))
        self.assertTrue(I.mentions("Giới_thiệu_khoa_Gió_lành", keys))                  # tên tệp có "_"
        self.assertFalse(I.mentions("Quy chế công tác văn thư lưu trữ của Trường", keys))
        self.assertFalse(I.mentions("trường mây xanhh", keys))                          # ranh giới từ


if __name__ == "__main__":
    unittest.main()
