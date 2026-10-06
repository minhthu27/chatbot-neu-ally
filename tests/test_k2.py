"""[K2] approved_answers.py — khớp chính xác + chống stale (không cần Ollama).
Ghi vào thư mục tạm, KHÔNG đụng approved_answers.json thật."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import approved_answers as k2

ABBR = {"cntt": "Công nghệ thông tin"}


def rec(key, answer="A", tables=None, chunks=None, index_fp="fp1", variants=(), at=None):
    return {"key": key, "question": key, "answer": answer,
            "variant_keys": [k2.question_key(v, ABBR) for v in variants],
            "sources": {"tables": tables or [], "chunks": chunks or []},
            "index_fp": index_fp, "approved_at": at or k2._now(), "approved_by": "t"}


class TestQuestionKey(unittest.TestCase):
    def test_same_key_for_variants_of_writing(self):
        a = k2.question_key("Điểm chuẩn CNTT 2025?", ABBR)
        b = k2.question_key("điểm chuẩn  công nghệ thông tin 2025", ABBR)
        self.assertEqual(a, b)

    def test_filler_words_ignored(self):
        a = k2.question_key("Điểm chuẩn Ngành Công nghệ thông tin 2025", ABBR)
        b = k2.question_key("điểm chuẩn CNTT năm 2025 là bao nhiêu?", ABBR)
        self.assertEqual(a, b)
        self.assertNotEqual(k2.question_key("học phí ngành CNTT 2025", ABBR), a)

    def test_year_is_part_of_key(self):
        self.assertNotEqual(k2.question_key("điểm chuẩn CNTT 2025", ABBR),
                            k2.question_key("điểm chuẩn CNTT 2026", ABBR))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "approved.json"

    def test_save_find_variant_and_version(self):
        key = k2.question_key("điểm chuẩn CNTT 2025", ABBR)
        k2.save_approval(rec(key, "v1", variants=["CNTT 2025 lấy bao nhiêu điểm"]), self.path)
        time.sleep(0.01)
        saved = k2.save_approval(rec(key, "v2"), self.path)
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["history"][0]["answer"], "v1")
        cache = k2.load(self.path)
        self.assertEqual(k2.find(key, cache)["answer"], "v2")
        self.assertIsNone(k2.find(k2.question_key("học phí CNTT", ABBR), cache))

    def test_revoke(self):
        key = k2.question_key("abc", ABBR)
        k2.save_approval(rec(key), self.path)
        self.assertTrue(k2.revoke(key, "t", self.path))
        time.sleep(0.01)
        self.path.touch()
        self.assertIsNone(k2.find(key, k2.load(self.path)))


class TestStale(unittest.TestCase):
    def test_table_checksum(self):
        r = rec("q", tables=[{"table": "nganh", "pk": "7480201", "scope": "rows", "checksum": "c1"}])
        ok = k2.stale_reasons(r, lambda t, p, s: "c1", lambda c: None, "fp1")
        self.assertEqual(ok, [])
        changed = k2.stale_reasons(r, lambda t, p, s: "c2", lambda c: None, "fp1")
        self.assertTrue(any("thay đổi" in x for x in changed))
        gone = k2.stale_reasons(r, lambda t, p, s: None, lambda c: None, "fp1")
        self.assertTrue(any("không còn" in x for x in gone))

    def test_chunk_and_index(self):
        r = rec("q", chunks=[{"chunk_id": "doc::1", "sha": "s1"}], index_fp="fp1")
        no_tbl = lambda t, p, s: None
        self.assertEqual(k2.stale_reasons(r, no_tbl, lambda c: "s1", "fp1"), [])
        self.assertTrue(k2.stale_reasons(r, no_tbl, lambda c: "s2", "fp1"))
        self.assertTrue(k2.stale_reasons(r, no_tbl, lambda c: None, "fp1"))
        self.assertTrue(k2.stale_reasons(r, no_tbl, lambda c: "s1", "fp2"))   # rebuild

    def test_table_only_ignores_index_rebuild(self):
        r = rec("q", tables=[{"table": "t", "pk": "1", "scope": "rows", "checksum": "c"}])
        self.assertEqual(k2.stale_reasons(r, lambda t, p, s: "c", lambda c: None, "fp-new"), [])


class TestContentWarnings(unittest.TestCase):
    def test_pii_list(self):
        txt = " ".join(f"gv{i}@neu.edu.vn" for i in range(5))
        self.assertTrue(k2.content_warnings(txt))
        self.assertEqual(k2.content_warnings("Điểm chuẩn là 25.89."), [])


if __name__ == "__main__":
    unittest.main()
