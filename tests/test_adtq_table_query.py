"""[adtq] table_query: "ở chỗ nào / như thế nào / ở đâu" về MỘT đơn vị không phải câu liệt kê người -> None + lý do
subunit_of_unit (RAG); câu liệt kê ("có những ai", "… nào") giữ nguyên. Bảng giả lập dùng chung với test_table_query."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import table_query as tq                 # noqa: E402
from tests.test_table_query import CFG, _staff, ans  # noqa: E402


def reason(q):
    tq.global_reason("")
    r = ans(q)
    return r, tq.LAST_REASON


class TestPlaceDescNotList(unittest.TestCase):
    def test_place_or_description_of_unit(self):
        for q in ("Phòng Kế hoạch ở chỗ nào", "Viện Nghiên cứu số là đơn vị như thế nào", "Phòng Tài vụ ở đâu",
                  "phong ke hoach o cho nao"):
            r, why = reason(q)
            self.assertIsNone(r, q)
            self.assertEqual(why, "subunit_of_unit", q)

    def test_lists_unchanged(self):
        for q in ("Phòng Kế hoạch có những ai", "Viện Nghiên cứu số có những phó giáo sư nào",
                  "Phòng Tài vụ có ai là kế toán"):
            r = ans(q)
            self.assertIsNotNone(r, q)
            self.assertEqual(r["op"], "list", q)

    def test_non_list_nao_does_not_trigger_list(self):
        meta = tq.get_meta(_staff(), CFG)
        sp = tq.parse("Phòng Kế hoạch ở chỗ nào", meta)
        self.assertIsNotNone(sp)
        self.assertNotIn("list", sp.ops)
        self.assertTrue(sp.place_desc)
        sp2 = tq.parse("Phòng Kế hoạch có những nhân viên nào", meta)
        self.assertIn("list", sp2.ops)


if __name__ == "__main__":
    unittest.main()
