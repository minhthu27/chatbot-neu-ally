"""[unitq] Đếm không điều kiện: "có bao nhiêu giảng viên của trường" vẫn đếm cả bảng; "NEU có mấy trường" (từ dừng mang nghĩa,
không danh từ thực thể) không được trả tổng số dòng. Bảng giả, tên lạ."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import table_query as TQ

DF = pd.DataFrame({"email": [f"{i}@x" for i in range(6)], "name": list("ABCDEF"),
                   "position": ["Trưởng ban", "Trưởng ban", "Chuyên viên", "Chuyên viên", "Chuyên viên", "Nhân viên"],
                   "department": ["Ban Mây", "Ban Mây", "Ban Gió", "Ban Gió", "Ban Gió", "Ban Gió"]})
CFG = {"primary_key": "email", "name_columns": ["name"], "table_kind": "nguoi", "group_columns": ["department"],
       "query_facets": ["position", "department"], "query_nouns": ["giảng viên", "người"]}
STOP = ["neu", "ktqd", "truong", "dai", "hoc"]


class TestCountStopword(unittest.TestCase):
    def ans(self, q):
        r = TQ.try_answer(DF, CFG, q, extra_stopwords=STOP)
        return r["text"] if r else None

    def test_count_with_noun_still_works(self):
        self.assertIn("**6**", self.ans("Có bao nhiêu giảng viên"))
        self.assertIn("**6**", self.ans("Có bao nhiêu giảng viên của trường"))
        self.assertIn("**6**", self.ans("NEU có bao nhiêu người"))

    def test_count_with_condition_still_works(self):
        self.assertIn("**3**", self.ans("Có bao nhiêu chuyên viên"))

    def test_stopword_only_count_goes_elsewhere(self):
        self.assertIsNone(self.ans("NEU có mấy trường"))
        self.assertIsNone(self.ans("Đại học KTQD có mấy trường"))


if __name__ == "__main__":
    unittest.main()
