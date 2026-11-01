"""[adtq] Văn bản chủ đạo của lượt RAG: tỉ lệ tính trên MỌI trích dẫn văn bản (cả tài liệu không số hiệu) — 1 đoạn phụ lục
của quyết định lẫn giữa các đoạn tài liệu giới thiệu không làm quyết định đó thành chủ đề để lọc chặt câu sau."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import api8018 as A  # noqa: E402

GT = {"kind": "doc", "source": "Giới thiệu chung", "so_hieu": None}
QD = {"kind": "doc", "source": "Quy chế văn thư", "so_hieu": "2269/QĐ-X", "loai_van_ban": "Quyết định"}
QE = {"kind": "doc", "source": "Quy chế khác", "so_hieu": "712/QĐ-X", "loai_van_ban": "Quy chế"}
TB = {"kind": "table", "source": "nganh"}


class TestDocOf(unittest.TestCase):
    def setUp(self):
        self.dt = A._mem_cfg().setdefault("doc_topic", {})
        self.old = self.dt.get("share_over_all_docs")

    def tearDown(self):
        if self.old is None:
            self.dt.pop("share_over_all_docs", None)
        else:
            self.dt["share_over_all_docs"] = self.old

    def test_minority_numbered_doc_not_dominant(self):
        self.assertIsNone(A._mem_doc_of([GT, GT, QD, GT]))

    def test_numbered_majority_kept(self):
        self.assertEqual(A._mem_doc_of([QD, QD, GT])["so_hieu"], "2269/QĐ-X")
        self.assertEqual(A._mem_doc_of([QD, TB, TB])["so_hieu"], "2269/QĐ-X")     # trích dẫn bảng không tính

    def test_flag_off_old_behaviour(self):
        self.dt["share_over_all_docs"] = False
        self.assertEqual(A._mem_doc_of([GT, GT, QD, GT])["so_hieu"], "2269/QĐ-X")


if __name__ == "__main__":
    unittest.main()
