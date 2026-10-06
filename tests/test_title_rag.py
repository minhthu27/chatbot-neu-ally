"""[GĐ-B8 B1] Bổ sung đoạn theo TÊN VĂN BẢN khi tìm kiếm bỏ sót. Không cần Ollama
(dùng chunk có sẵn trong kho FAISS làm 'kết quả tìm kiếm' giả lập)."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as a

Q = "Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?"


def _chunks(pred):
    return [d for d in a.vector_store.docstore._dict.values() if pred(d)]


class TestTitleRag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if a.vector_store is None:
            raise unittest.SkipTest("không có FAISS")
        cls.hb = _chunks(lambda d: "hoc bong" in a.normalize_vn(str(d.metadata.get("source_file"))))
        cls.kl = _chunks(lambda d: "ky luat" in a.normalize_vn(str(d.metadata.get("dieu")))
                         and "hoc bong" not in a.normalize_vn(str(d.metadata.get("source_file"))))
        if not cls.hb or not cls.kl:
            raise unittest.SkipTest("kho thiếu văn bản học bổng / kỷ luật")

    def test_adds_missing_title_doc_when_better(self):
        extra = a._title_scoped_extra(Q, self.kl[:8])
        self.assertTrue(extra)
        self.assertTrue(all("hoc bong" in a.normalize_vn(str(d.metadata.get("source_file"))) for d in extra))
        self.assertTrue(any("khiển trách" in d.page_content for d in extra))

    def test_no_extra_when_doc_already_present(self):
        self.assertEqual(a._title_scoped_extra(Q, self.hb[:8] + self.kl[:4]), [])

    def test_generic_question_no_extra(self):
        self.assertEqual(a._title_scoped_extra("Trường có ký túc xá không?", self.kl[:8]), [])

    def test_flag_off(self):
        orig = a._cfg_flag
        a._cfg_flag = lambda k, d=True: False if k == "enable_title_scoped_rag" else orig(k, d)
        try:
            self.assertEqual(a._title_scoped_extra(Q, self.kl[:8]), [])
        finally:
            a._cfg_flag = orig


if __name__ == "__main__":
    unittest.main()
