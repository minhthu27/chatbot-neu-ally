"""[bgd] Cụm tên trường ("Đại học Kinh tế Quốc dân / ĐHKTQD / NEU") là PHẠM VI, không phân biệt đơn vị: hỏi "Ban giám đốc Đại học
KTQD" phải ra Ban Giám đốc (dù dữ liệu ghi "Ban Giám đốc" hay "Ban Giám đốc Đại học Kinh tế Quốc dân"), không ra Giám đốc của đơn vị
khác có chữ "Đại học Kinh tế quốc dân" trong tên (Nhà xuất bản Trường ĐH KTQD). Bảng giả (tên lạ) -> không phụ thuộc dữ liệu thật."""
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

SCHOOL = "Đại học Kinh tế Quốc dân"


def rows(board):
    return [
        ("a@x", "Tạ Văn Ánh", "Bí thư Đảng ủy - Giám đốc Đại học", board),
        ("b@x", "Lã Thị Bích", "Phó Giám đốc Đại học", board),
        ("c@x", "Khổng Văn Cường", "Phó Giám đốc Đại học", f"{board} "),      # \xa0 dán từ Excel
        ("d@x", "Mạc Thị Dung", "Giám đốc", "Nhà xuất bản Trường Đại học Kinh tế quốc dân"),
        ("e@x", "Lục Văn Em", "Biên tập viên", "Nhà xuất bản Trường Đại học Kinh tế quốc dân"),
        ("f@x", "Ông Thị Phương", "Giám đốc", "Trung tâm Ươm tạo Dữ liệu Mở"),
        ("g@x", "Doãn Văn Giang", "Trưởng phòng", "Phòng Truyền thông"),
        ("h@x", "Phí Văn Hải", "Chủ tịch", f"Hội đồng Trường {SCHOOL}"),
        ("i@x", "Quản Thị Khuê", "Chuyên viên", "Viện Đào tạo sau Đại học"),
        ("k@x", "Sử Văn Lâm", "Viện trưởng", "Viện Đào tạo sau Đại học"),
    ]


BOARD_QS = ["Ban giám đốc gồm những ai", "Ban giám đốc đại học gồm những ai", "Ban giám đốc đại học ktqd gồm những ai",
            "Ban giám đốc Đại học Kinh tế quốc dân gồm những ai", "Ban giám đốc trường đại học kinh tế quốc dân gồm những ai",
            "Ban giám đốc NEU gồm những ai", "Ban giám đốc ĐHKTQD gồm những ai"]
BOARD = ["Lã Thị Bích", "Khổng Văn Cường", "Tạ Văn Ánh"]


class Base:
    board = ""

    @classmethod
    def setUpClass(cls):
        (BASE / "data" / "staging").mkdir(parents=True, exist_ok=True)
        cls.d = Path(tempfile.mkdtemp(dir=str(BASE / "data" / "staging")))
        pd.DataFrame(rows(cls.board), columns=["email", "name", "position", "department"]).to_csv(cls.d / "gv.csv", index=False)
        reg = {"gv": {"path": str(cls.d / "gv.csv"), "primary_key": "email", "name_columns": ["name"],
                      "role_columns": ["position"], "group_columns": ["department"]}}
        (cls.d / "registry.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        cls.m = M.MultiEntityMatcher(str(cls.d / "registry.json"), base_dir=str(BASE))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def names(self, q):
        out = set()
        for h in self.m.match(q):
            out.update(h.rows["name"])
        return sorted(out)

    def test_board_all_phrasings_same_group(self):
        for q in BOARD_QS:
            self.assertEqual(self.names(q), sorted(BOARD), q)

    def test_unit_head_not_confused_with_board(self):
        self.assertEqual(self.names("Giám đốc nhà xuất bản là ai"), ["Mạc Thị Dung"])
        self.assertEqual(self.names("Giám đốc trung tâm ươm tạo dữ liệu mở là ai"), ["Ông Thị Phương"])
        self.assertEqual(self.names("Nhà xuất bản Trường Đại học KTQD gồm những ai"), ["Lục Văn Em", "Mạc Thị Dung"])
        self.assertEqual(self.names("Nhà xuất bản gồm những ai"), ["Lục Văn Em", "Mạc Thị Dung"])

    def test_other_units_unchanged(self):
        self.assertEqual(self.names("Viện đào tạo sau đại học gồm những ai"), ["Quản Thị Khuê", "Sử Văn Lâm"])
        self.assertEqual(self.names("Hội đồng trường gồm những ai"), ["Phí Văn Hải"])
        self.assertEqual(self.names("Hội đồng trường đại học kinh tế quốc dân gồm những ai"), ["Phí Văn Hải"])

    def test_scope_phrase_alone_matches_no_unit(self):
        self.assertEqual(self.names("Đại học Kinh tế Quốc dân gồm những ai"), [])


class TableQueryMixin:
    """Đường table_query (liệt kê/đếm tất định): giá trị đơn vị có đuôi tên trường được gọi bằng nhiều cách."""

    def tq(self, q):
        import table_query as TQ
        df = M.read_csv_with_dtypes(self.d / "gv.csv", {})
        cfg = {"primary_key": "email", "name_columns": ["name"], "role_columns": ["position"],
               "group_columns": ["department"], "table_kind": "nguoi", "query_facets": ["department", "position"], "query_nouns": ["giảng viên", "người"]}
        r = TQ.try_answer(df, cfg, q)
        return r["text"] if r else ""

    def test_table_query_board(self):
        qs = ["Ban giám đốc gồm những ai"]
        if self.board != "Ban Giám đốc":      # dữ liệu không có đuôi tên trường: câu có đuôi giao đường matcher (kiểm ở trên)
            qs += ["Ban giám đốc đại học gồm những ai", "Ban giám đốc đại học ktqd gồm những ai",
                   "Ban giám đốc Đại học Kinh tế quốc dân gồm những ai"]
        for q in qs:
            t = self.tq(q)
            for n in BOARD:
                self.assertIn(n, t, q)
            self.assertNotIn("Mạc Thị Dung", t, q)
            self.assertNotIn("Ông Thị Phương", t, q)
        if self.board != "Ban Giám đốc":
            self.assertIn("**3**", self.tq("Ban giám đốc NEU có mấy người"))


class TestBoardShort(TableQueryMixin, Base, unittest.TestCase):
    board = "Ban Giám đốc"


class TestBoardWithScope(TableQueryMixin, Base, unittest.TestCase):
    board = f"Ban Giám đốc {SCHOOL}"


class TestHelpers(unittest.TestCase):
    def test_strip_and_pure(self):
        self.assertEqual(M._strip_scope_tail("ban giam doc dai hoc ktqd"), "ban giam doc dai hoc")
        self.assertEqual(M._strip_scope_tail("ban giam doc dai hoc", bare=True), "ban giam doc")
        self.assertEqual(M._strip_scope_tail("ban giam doc dai hoc kinh te quoc dan"), "ban giam doc")
        self.assertEqual(M._strip_scope_tail("vien dao tao sau dai hoc"), "vien dao tao sau dai hoc")
        self.assertTrue(M._is_pure_scope("dai hoc kinh te quoc dan"))
        self.assertTrue(M._is_pure_scope("kinh te quoc dan"))
        self.assertFalse(M._is_pure_scope("ban giam doc dai hoc"))
        self.assertFalse(M._is_pure_scope("khoa kinh te hoc"))

    def test_extra_phrase_from_config(self):
        old = M._matcher_cfg
        M._matcher_cfg = lambda: {"institution_phrases": ["Học viện Mẫu"]}
        try:
            self.assertEqual(M._strip_scope_tail("ban giam doc hoc vien mau"), "ban giam doc")
        finally:
            M._matcher_cfg = old


if __name__ == "__main__":
    unittest.main()
