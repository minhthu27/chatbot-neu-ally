"""[adtq] Chức vụ + đơn vị: cụm chức vụ dài nhất lấn sang tên đơn vị ("giám đốc | trung tâm X" khớp mảnh đầu của chức vụ
"Giám đốc Trung tâm Y") không được trả người của đơn vị khác. Bảng giả (tên lạ) chứng minh không phụ thuộc dữ liệu thật."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import multi_entity_matcher as M

ROWS = [
    ("a@x", "Tạ Văn Ánh", "Giám đốc", "Trung tâm Ươm tạo Dữ liệu Mở"),
    ("b@x", "Lã Thị Bích", "Phó giám đốc", "Trung tâm Ươm tạo Dữ liệu Mở"),
    ("c@x", "Khổng Văn Cường", "Giám đốc Trung tâm lưu trữ", "Trung tâm Lưu trữ, tư liệu"),
    ("d@x", "Mạc Thị Dung", "Giám đốc", "Trung tâm Huấn luyện Từ xa"),
    ("e@x", "Lục Văn Em", "Bí thư - Giám đốc Học viện", "Ban Giám đốc"),
    ("f@x", "Ông Thị Phương", "Giám đốc", "Nhà in Học viện Kỹ nghệ Quốc gia"),
    ("g@x", "Doãn Văn Giang", "Trưởng phòng", "Phòng Truyền thông"),
]


class TestRoleUnitOverlap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (BASE / "data" / "staging").mkdir(parents=True, exist_ok=True)
        cls.d = Path(tempfile.mkdtemp(dir=str(BASE / "data" / "staging")))
        pd.DataFrame(ROWS, columns=["email", "name", "position", "department"]).to_csv(cls.d / "gv.csv", index=False)
        reg = {"gv": {"path": str(cls.d / "gv.csv"), "primary_key": "email", "name_columns": ["name"],
                      "role_columns": ["position"], "group_columns": ["department"]}}
        (cls.d / "registry.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        cls.m = M.MultiEntityMatcher(str(cls.d / "registry.json"), base_dir=str(BASE))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def names(self, q):
        return sorted(h.rows.iloc[0]["name"] for h in self.m.match(q))

    def test_role_prefix_spills_into_unit(self):
        self.assertEqual(self.names("giám đốc Trung tâm Ươm tạo Dữ liệu Mở là ai"), ["Tạ Văn Ánh"])
        self.assertEqual(self.names("giám đốc trung tâm huấn luyện từ xa là ai"), ["Mạc Thị Dung"])
        self.assertEqual(self.names("trung tâm ươm tạo dữ liệu mở có giám đốc là ai"), ["Tạ Văn Ánh"])

    def test_vice_does_not_fall_back_to_head(self):
        self.assertEqual(self.names("phó giám đốc trung tâm ươm tạo dữ liệu mở là ai"), ["Lã Thị Bích"])
        self.assertNotIn("Mạc Thị Dung", self.names("phó giám đốc trung tâm huấn luyện từ xa là ai"))

    def test_complete_role_kept(self):
        # chức vụ TRỌN "Giám đốc Học viện" — không đổi sang giám đốc "Nhà in Học viện …" dù cụm đơn vị khớp
        self.assertEqual(self.names("giám đốc học viện kỹ nghệ quốc gia là ai"), ["Lục Văn Em"])
        self.assertEqual(self.names("giám đốc trung tâm lưu trữ là ai"), ["Khổng Văn Cường"])
        self.assertEqual(self.names("trưởng phòng truyền thông là ai"), ["Doãn Văn Giang"])

    def test_flag_off_restores_old(self):
        old = M._matcher_cfg
        M._matcher_cfg = lambda: {"enable_role_unit_overlap": False}
        try:
            self.assertEqual(self.names("giám đốc trung tâm huấn luyện từ xa là ai"), ["Khổng Văn Cường"])
        finally:
            M._matcher_cfg = old

    def test_helpers(self):
        self.assertFalse(M._role_complete("giam doc trung tam thu vien", "giam doc trung tam"))
        self.assertTrue(M._role_complete("bi thu dang uy - giam doc dai hoc", "giam doc dai hoc"))
        self.assertTrue(M._role_complete("hieu truong (truong thanh vien)", "hieu truong"))
        w = "giam doc trung tam ung dung cong nghe thong tin la ai".split()
        self.assertEqual(M._expand_span(w, (4, 10), ["trung tam ung dung cong nghe thong tin"]), (2, 10))


class TestContrastAnchor(unittest.TestCase):
    """[adtq] "còn X …" đầu câu là điểm neo cho khóa yếu (tên thực thể 1 từ)."""
    @classmethod
    def setUpClass(cls):
        (BASE / "data" / "staging").mkdir(parents=True, exist_ok=True)
        cls.d = Path(tempfile.mkdtemp(dir=str(BASE / "data" / "staging")))
        pd.DataFrame([{"ma": "N1", "ten": "Mosaic", "nam": 2024, "chitieu": 50},
                      {"ma": "N1", "ten": "Mosaic", "nam": 2023, "chitieu": 45},
                      {"ma": "N2", "ten": "Điêu khắc", "nam": 2024, "chitieu": 30}]).to_csv(cls.d / "ng.csv", index=False)
        reg = {"ng": {"path": str(cls.d / "ng.csv"), "primary_key": "ma", "name_columns": ["ten"],
                      "entity_nouns": ["ngành"], "column_labels": {"chitieu": "Chỉ tiêu", "nam": "Năm"}}}
        (cls.d / "registry.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        cls.m = M.MultiEntityMatcher(str(cls.d / "registry.json"), base_dir=str(BASE))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def pks(self, q):
        return sorted({h.pk for h in self.m.match(q)})

    def test_contrast(self):
        self.assertIn("mosaic", self.m._weak_keys)
        self.assertEqual(self.pks("còn mosaic năm đó chỉ tiêu bao nhiêu"), ["N1"])
        self.assertEqual(self.pks("thế còn mosaic thì sao"), ["N1"])
        self.assertEqual(self.pks("học xong làm mosaic hay vẽ tranh tường"), [])     # không có "còn" đầu câu -> không neo
        old = M._matcher_cfg
        M._matcher_cfg = lambda: {"weak_key_contrast_anchor": False}
        try:
            self.assertEqual(self.pks("còn mosaic năm đó chỉ tiêu bao nhiêu"), [])
        finally:
            M._matcher_cfg = old


class TestHeadWordKeys(unittest.TestCase):
    """[adtq] Từ đầu tên (từ vay mượn không dấu ≥ 6 chữ) dùng chung 2–3 thực thể -> trả cả các thực thể, cần điểm neo."""
    @classmethod
    def setUpClass(cls):
        (BASE / "data" / "staging").mkdir(parents=True, exist_ok=True)
        cls.d = Path(tempfile.mkdtemp(dir=str(BASE / "data" / "staging")))
        pd.DataFrame([{"ma": "F1", "ten": "Fintech và Ngân hàng số", "nam": 2024, "diem": 25},
                      {"ma": "F2", "ten": "Fintech ứng dụng", "nam": 2024, "diem": 24},
                      {"ma": "T1", "ten": "Thương mại điện tử", "nam": 2024, "diem": 26},
                      {"ma": "T2", "ten": "Thương mại quốc tế", "nam": 2024, "diem": 27}]).to_csv(cls.d / "ng.csv", index=False)
        reg = {"ng": {"path": str(cls.d / "ng.csv"), "primary_key": "ma", "name_columns": ["ten"],
                      "entity_nouns": ["ngành"], "column_labels": {"diem": "Điểm chuẩn", "nam": "Năm"}}}
        (cls.d / "registry.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        cls.m = M.MultiEntityMatcher(str(cls.d / "registry.json"), base_dir=str(BASE))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def pks(self, q):
        return sorted({h.pk for h in self.m.match(q)})

    def test_head_word(self):
        self.assertEqual(set(self.m._head_keys), {"fintech"})               # "thương" có dấu (tiếng Việt đơn âm) -> không
        self.assertEqual(self.pks("điểm chuẩn fintech năm 2024"), ["F1", "F2"])
        self.assertEqual(self.pks("điểm chuẩn fintech ứng dụng năm 2024"), ["F2"])   # tên đầy đủ thắng
        self.assertEqual(self.pks("học fintech xong ra trường làm nghề gì"), [])   # không có điểm neo
        old = M._matcher_cfg
        M._matcher_cfg = lambda: {"enable_head_word_keys": False}
        try:
            self.assertEqual(self.pks("điểm chuẩn fintech năm 2024"), [])
        finally:
            M._matcher_cfg = old


if __name__ == "__main__":
    unittest.main()
