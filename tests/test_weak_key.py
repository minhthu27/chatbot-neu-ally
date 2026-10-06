"""[GĐ-B4] Khóa tên 1 từ ("Luật", "Marketing") cần điểm neo; khóa ngắn nằm trong khóa
dài đã khớp thì bỏ. Không cần Ollama.

Dùng bản sao registry (TEST_REGISTRY hoặc registry.json) trong thư mục tạm, bổ sung
entity_nouns cho bảng nganh nếu chưa có -> test cơ chế, không phụ thuộc file thật.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from multi_entity_matcher import MultiEntityMatcher


class TestWeakKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = os.getenv("TEST_REGISTRY") or str(BASE / "registry.json")
        reg = json.loads(Path(src).read_text(encoding="utf-8"))
        reg["nganh"].setdefault("entity_nouns", ["ngành", "chuyên ngành"])
        cls._tmp = tempfile.TemporaryDirectory()
        p = Path(cls._tmp.name) / "registry.json"
        p.write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
        cls.m = MultiEntityMatcher(str(p), base_dir=str(BASE))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def pks(self, q):
        return [h.pk for h in self.m.match(q) if h.table == "nganh"]

    def test_weak_keys_detected(self):
        self.assertIn("luat", self.m._weak_keys)
        # mã ngành / khóa nhiều từ không phải khóa yếu
        self.assertNotIn("luat kinh te", self.m._weak_keys)
        self.assertFalse(any(k.isdigit() for k in self.m._weak_keys))

    def test_anchor_entity_noun(self):
        self.assertEqual(self.pks("Điểm chuẩn ngành Luật 2024"), ["7380101"])
        self.assertEqual(self.pks("ngành luật học những môn gì"), ["7380101"])

    def test_anchor_column_label(self):
        self.assertEqual(self.pks("điểm chuẩn luật 2024"), ["7380101"])
        self.assertEqual(self.pks("điểm chuẩn của luật năm 2025"), ["7380101"])
        self.assertEqual(self.pks("chỉ tiêu marketing 2025"), ["7340115"])

    def test_anchor_whole_content(self):
        self.assertEqual(self.pks("Luật 2024"), ["7380101"])
        self.assertEqual(self.pks("Luật điểm chuẩn bao nhiêu"), ["7380101"])

    def test_compound_words_rejected(self):
        self.assertEqual(self.pks("Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?"), [])
        self.assertEqual(self.pks("Văn bản pháp luật về học phí"), [])
        self.assertEqual(self.pks("chiến lược marketing của trường"), [])

    def test_shorter_key_inside_longer_key(self):
        self.assertEqual(self.pks("Điểm chuẩn ngành Luật kinh tế 2024"), ["7380107"])
        self.assertEqual(sorted(self.pks("Điểm chuẩn Luật kinh tế và ngành Luật 2024")),
                         ["7380101", "7380107"])

    def test_multiword_keys_unchanged(self):
        self.assertEqual(self.pks("Điểm chuẩn Ngôn ngữ Anh 2024"), ["7220201"])
        self.assertEqual(self.pks("điểm chuẩn 7380101"), ["7380101"])


if __name__ == "__main__":
    unittest.main()
