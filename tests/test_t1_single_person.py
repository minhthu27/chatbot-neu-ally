"""[dinhtuyen-T1] Đường 1 người: "Ai là <chức vụ> X và có học vị gì?" nêu cả NGƯỜI; chủ đề câu mở dựng từ dữ liệu
(không lặp nguyên văn câu hỏi); cột năm nhận học vị/học hàm nhận ra từ field_patterns. 0 LLM."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A

CFG = json.load(open(BASE / "registry.json", encoding="utf-8"))["giangvien"]
ROW = {"email": "x@neu.edu.vn", "name": "Hoàng Xuân Trường", "gender": "Nam", "academic_title": None, "degree": "Tiến sĩ",
       "degree_year": 2022.0, "academic_title_year": None, "academic_position": "Giảng viên chính (Hạng II)",
       "position": "Trưởng khoa", "department": "Khoa Luật"}
HIT = SimpleNamespace(ten_khop="[chức vụ + đơn vị kết hợp]")


class SinglePersonT1(unittest.TestCase):
    def test_who_is_plus_field_names_person(self):
        out = A.render_single_person_answer("Ai là trưởng khoa Luật và có học vị gì?", HIT, ROW, CFG)
        self.assertIn("Hoàng Xuân Trường", out)
        self.assertIn("Tiến sĩ", out)

    def test_subject_built_from_data_not_echo(self):
        out = A.render_single_person_answer("Cho mình hỏi trưởng khoa luật là thầy cô nào", HIT, ROW, CFG)
        self.assertNotIn("Cho mình hỏi", out)
        out2 = A.render_single_person_answer("khoa luat truong khoa la ai", HIT, ROW, CFG)
        self.assertNotIn("truong khoa la ai", out2)
        self.assertIn("Trưởng khoa", out2)
        self.assertTrue(A._sp_role_subject("Giám đốc Đại học Kinh tế Quốc dân", ROW, CFG).startswith("Giám đốc Đại học"))

    def test_clean_phrase_kept(self):
        out = A.render_single_person_answer("Trưởng khoa Luật là ai?", HIT, ROW, CFG)
        self.assertTrue(out.startswith("Trưởng khoa"), out[:60])

    def test_year_fields_detected(self):
        f = A.detect_field_question("Thầy Lâm giữ chức vụ gì, học vị gì, nhận học vị năm nào?", CFG, ROW)
        self.assertIn("degree_year", f)
        self.assertIn("degree", f)


if __name__ == "__main__":
    unittest.main()
