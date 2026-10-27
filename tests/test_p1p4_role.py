"""[p1p4] 0 LLM: chức danh = danh từ đơn vị + "trưởng" ("viện trưởng là ai") khi đang nói về một đơn vị."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import api8018 as A  # noqa: E402
from memory import resolver as R  # noqa: E402


class RoleSuffixTest(unittest.TestCase):
    def test_vien_truong(self):
        st = {"focus": None, "last_resolved": "x", "turn": 1, "last_kind": "topic", "topic_turn": 1,
              "topic": {"source": None, "title": "Viện Kế toán - Kiểm toán", "ts": 0}}
        q = "viện trưởng là ai"
        r = R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg())
        self.assertEqual(r.question, "viện trưởng Viện Kế toán - Kiểm toán là ai")
        self.assertEqual(A._mem_env.entity_name(A.matcher.match(r.question)[0].table, A.matcher.match(r.question)[0].pk),
                         "Nguyễn Hữu Ánh")
        q = "viện nghiên cứu nào lớn nhất"
        self.assertEqual(R.resolve(q, A.matcher.match(q), st, A._mem_env, A._mem_cfg()).question, q)


if __name__ == "__main__":
    unittest.main()
