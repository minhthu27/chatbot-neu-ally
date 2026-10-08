"""[G1] Đường "1 thực thể" chạy theo DỮ LIỆU registry — bảng MỚI chỉ cần column_labels (không mẫu/tên cột trong code);
câu chưa khớp cột/mục -> LLM khoanh vùng (không trả thẻ đầy đủ). Không gọi LLM."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as A

if not hasattr(A, "_sp_scoped_ok"):
    raise unittest.SkipTest("code chưa có G1")

# Bảng giả "cựu sinh viên" — tên cột lạ, chỉ khai column_labels (+ 1 từ đồng nghĩa) như admin làm ở panel cấu hình
CFG = {
    "primary_key": "ma_sv", "name_columns": ["ho_ten"], "pii_columns": ["cccd"],
    "display_columns": ["ma_sv", "ho_ten", "que_quan", "nam_tot_nghiep", "noi_lam_viec", "cccd"],
    "column_labels": {"ma_sv": "Mã sinh viên", "ho_ten": "Họ tên", "que_quan": "Quê quán",
                      "nam_tot_nghiep": "Năm tốt nghiệp", "noi_lam_viec": "Nơi làm việc", "cccd": "Căn cước"},
    "column_synonyms": {"noi_lam_viec": ["công ty"]},
}
ROW = {"ma_sv": "SV01", "ho_ten": "Trần Văn Bình", "que_quan": "Nam Định", "nam_tot_nghiep": "2019",
       "noi_lam_viec": "Ngân hàng X", "cccd": "001122334455"}
HIT = SimpleNamespace(ten_khop="Trần Văn Bình")


class TestNewTableNoCode(unittest.TestCase):
    def setUp(self):
        self._sp = A.get_config().get("single_person")
        A.get_config()["single_person"] = {**(self._sp or {}), "enable_scoped_llm": True}

    def tearDown(self):
        A.get_config()["single_person"] = self._sp

    def test_field_from_label(self):
        self.assertEqual(A.detect_field_question("Quê quán của Trần Văn Bình", CFG, ROW), ["que_quan"])
        out = A.render_single_person_answer("Quê quán của Trần Văn Bình", HIT, ROW, CFG)
        self.assertIn("Quê quán của Trần Văn Bình là Nam Định.", out)

    def test_field_from_synonym(self):
        self.assertEqual(A.detect_field_question("Trần Văn Bình làm ở công ty nào", CFG, ROW), ["noi_lam_viec"])

    def test_pii_column_never_detected(self):
        self.assertEqual(A.detect_field_question("Căn cước của Trần Văn Bình", CFG, ROW), [])

    def test_name_only_is_card(self):
        self.assertFalse(A.uncovered_content("Trần Văn Bình", "x", CFG, ROW, min_words=1))

    def test_unknown_field_goes_scoped(self):
        q = "Trần Văn Bình bao nhiêu tuổi"
        self.assertTrue(A._sp_scoped_ok(q, HIT, ROW, CFG))
        self.assertIn("tuổi", A.uncovered_content(q, "x", CFG, ROW, min_words=1))

    def test_field_question_not_scoped(self):
        self.assertFalse(A._sp_scoped_ok("Quê quán của Trần Văn Bình", HIT, ROW, CFG))

    def test_role_derived_not_scoped(self):
        self.assertFalse(A._sp_scoped_ok("Trần Văn Bình bao nhiêu tuổi", SimpleNamespace(ten_khop="[chức vụ] x"), ROW, CFG))

    def test_flag_off(self):
        A.get_config()["single_person"] = {"enable_scoped_llm": False}
        self.assertFalse(A._sp_scoped_ok("Trần Văn Bình bao nhiêu tuổi", HIT, ROW, CFG))

    def test_generic_honorific_and_yesno_empty_without_rules(self):
        cfg = {**CFG, "honorific_rules": [], "yesno_targets": []}
        self.assertEqual(A.honorific_for(ROW, cfg), "")
        self.assertIsNone(A.detect_yesno_question("Trần Văn Bình có phải tiến sĩ không", cfg, ROW))


if __name__ == "__main__":
    unittest.main()
