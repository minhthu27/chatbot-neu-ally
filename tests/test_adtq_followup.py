"""[adtq] Nối tiếp sau câu về MỘT người tìm qua chức vụ: đổi chức vụ giữ đơn vị / đổi đơn vị giữ chức vụ; nhiều mã cùng
một tên = 1 thực thể. Env giả (đơn vị/chức vụ/người lạ) — quy tắc không phụ thuộc dữ liệu thật."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
from memory import resolver as R  # noqa: E402


class FakeEnv(type(A._mem_env)):
    def is_person_table(self, t):
        return t == "nv"

    def role_names(self):
        return ["pho giam doc", "pho truong phong", "truong phong", "giam doc", "truong khoa"]

    def person_unit(self, t, pk):
        return {"p1": "Trung tâm Ươm tạo Số", "p2": "Phòng Khảo nghiệm Chất lượng", "p3": "Khoa Hội họa"}.get(pk)

    def unit_names(self):
        return ["trung tam uom tao so", "phong khao nghiem chat luong", "khoa hoi hoa", "khoa dieu khac"]

    def unit_display(self, n):
        return {"khoa dieu khac": "Khoa Điêu khắc"}.get(n, n)


ENV = FakeEnv()


def res(q, last, pk, hits=()):
    st = {"focus": {"table": "nv", "pk": pk, "name": "X", "ts": 0}, "last_resolved": last, "turn": 1}
    cfg = A._mem_cfg()
    return R._role_unit_followup(q, R.norm_aligned(q), list(hits), st, ENV, cfg, R._patterns(cfg, ENV))


class RoleUnitFollowupTest(unittest.TestCase):
    def test_change_role_keep_unit(self):
        r = res("còn phó giám đốc thì sao", "ai là giám đốc trung tâm ươm tạo số", "p1")
        self.assertEqual(r.question, "phó giám đốc Trung tâm Ươm tạo Số là ai")
        r = res("phó trưởng phòng đó là ai", "trưởng phòng khảo nghiệm là ai", "p2")
        self.assertEqual(r.question, "phó trưởng phòng Khảo nghiệm Chất lượng là ai")

    def test_change_unit_keep_role(self):
        r = res("còn Điêu khắc", "trưởng khoa hội họa là ai", "p3")
        self.assertEqual(r.question, "trưởng khoa Điêu khắc là ai")
        r = res("thế còn khoa điêu khắc thì sao", "trưởng khoa hội họa là ai", "p3")
        self.assertIsNone(r)          # câu đã nêu trọn tên đơn vị -> matcher tự xử lý

    def test_not_applied(self):
        self.assertIsNone(res("còn phó giám đốc thì sao", "điểm chuẩn ngành A năm 2024", "p1"))       # câu trước không có chức vụ
        self.assertIsNone(res("còn Mỹ thuật", "trưởng khoa hội họa là ai", "p3"))                     # không phải tên đơn vị
        self.assertIsNone(res("phó giám đốc là ai", "ai là giám đốc trung tâm ươm tạo số", "p1"))     # không có dạng nối tiếp
        hit = SimpleNamespace(table="nv", pk="p9", ten_khop="nguyen van b")
        self.assertIsNone(res("còn thầy Nguyễn Văn B thì sao", "ai là giám đốc trung tâm ươm tạo số", "p1", [hit]))

    def test_flag_off(self):
        cfg = A._mem_cfg().setdefault("followup", {})
        cfg["role_unit_followup"] = False
        try:
            self.assertIsNone(res("còn phó giám đốc thì sao", "ai là giám đốc trung tâm ươm tạo số", "p1"))
        finally:
            cfg.pop("role_unit_followup", None)


class UnitSwapFollowupTest(unittest.TestCase):
    def swap(self, q, last):
        st = {"focus": None, "last_resolved": last, "turn": 1}
        cfg = A._mem_cfg()
        return R._unit_swap_followup(q, R.norm_aligned(q), [], st, ENV, cfg, R._patterns(cfg, ENV))

    def test_swap(self):
        self.assertEqual(self.swap("còn khoa điêu khắc", "khoa hội họa ở phòng nào").question, "Khoa Điêu khắc ở phòng nào")
        self.assertEqual(self.swap("thế còn điêu khắc thì sao", "trưởng khoa hội họa là ai").question,
                         "trưởng Khoa Điêu khắc là ai")

    def test_not_applied(self):
        self.assertIsNone(self.swap("còn khoa mỹ thuật", "khoa hội họa ở phòng nào"))           # không phải đơn vị trong dữ liệu
        self.assertIsNone(self.swap("còn năm 2024", "khoa hội họa ở phòng nào"))
        self.assertIsNone(self.swap("khoa điêu khắc ở đâu", "khoa hội họa ở phòng nào"))         # không có dạng "còn …"
        self.assertIsNone(self.swap("còn khoa điêu khắc", "điểm chuẩn ngành A năm 2024"))        # câu trước không có đơn vị


if __name__ == "__main__":
    unittest.main()
