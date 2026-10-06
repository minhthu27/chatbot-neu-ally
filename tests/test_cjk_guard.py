"""[GĐ-B] Câu LLM tổng hợp lẫn chữ Hán -> gọi lại 1 lần / trả dữ liệu gốc. LLM giả lập."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as a


class _FakeLLM:
    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), 0

    def invoke(self, _messages):
        self.calls += 1
        return SimpleNamespace(content=self.outputs.pop(0))


class TestCjkGuard(unittest.TestCase):
    def setUp(self):
        self._orig = a.llm

    def tearDown(self):
        a.llm = self._orig

    def test_clean_answer_single_call(self):
        a.llm = _FakeLLM(["Điểm chuẩn là 25.89."])
        self.assertEqual(a.synthesize_answer("[nganh]\n25.89", [], "q"), "Điểm chuẩn là 25.89.")
        self.assertEqual(a.llm.calls, 1)

    def test_retry_once_when_cjk(self):
        a.llm = _FakeLLM(["năm nhận学位为 2015", "Năm nhận học vị 2015."])
        self.assertEqual(a.synthesize_answer("[giangvien]\n2015", [], "q"), "Năm nhận học vị 2015.")
        self.assertEqual(a.llm.calls, 2)

    def test_fallback_structured_when_still_cjk(self):
        a.llm = _FakeLLM(["学位", "如果您需要"])
        out = a.synthesize_answer("[giangvien]\n- **Học vị**: Tiến sĩ", [], "q")
        self.assertNotRegex(out, r"[一-鿿]")
        self.assertIn("Tiến sĩ", out)


if __name__ == "__main__":
    unittest.main()
