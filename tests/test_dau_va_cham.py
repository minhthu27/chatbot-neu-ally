"""[dinhtuyen-1] Va chạm bỏ dấu (0 LLM): người dùng đã gõ dấu thì dấu phải khớp; gõ không dấu giữ hành vi cũ.
Dùng matcher + registry + cấu hình THẬT. Không hard-code câu của bộ kiểm thử."""
import re
import sys
import unicodedata
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import multi_entity_matcher as mem  # noqa: E402
from memory import resolver as rs  # noqa: E402
from general_config import get_config  # noqa: E402

_M = None


def matcher():
    global _M
    if _M is None:
        _M = mem.MultiEntityMatcher(str(BASE / "registry.json"), base_dir=str(BASE))
    return _M


class MatcherDauTest(unittest.TestCase):
    def role_hits(self, q):
        return [h for h in matcher().match(q) if h.ten_khop.startswith("[chức vụ")]

    def test_cong_nhan_co_dau_khac_dau_khong_khop_chuc_vu(self):
        self.assertEqual(self.role_hits("Quy trình xét công nhận tốt nghiệp diễn ra vào thời gian nào?"), [])
        self.assertEqual(self.role_hits("Điều kiện công nhận kết quả học tập là gì"), [])

    def test_cong_nhan_dung_dau_van_khop(self):
        self.assertTrue(self.role_hits("Ai thuộc ngạch công nhân viên chức?"))

    def test_khong_dau_giu_hanh_vi_cu(self):
        self.assertTrue(self.role_hits("Ai thuoc ngach cong nhan vien chuc"))

    def test_chuc_vu_pho_biet_van_khop(self):
        for q in ("Hiệu trưởng Trường Công nghệ là ai?", "Giám đốc Đại học Kinh tế Quốc dân là ai?"):
            self.assertTrue(matcher().match(q), q)

    def test_co_the_tat_bang_co(self):
        cfg = mem._matcher_cfg
        mem._matcher_cfg = lambda: {"diacritic_guard": False}
        try:
            self.assertEqual(mem._diac_map("công nhận"), {})
        finally:
            mem._matcher_cfg = cfg


class ResolverDauTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import api8018
        cls.env = api8018._mem_env
        cls.cfg = api8018._mem_cfg()

    def res(self, q, state=None):
        hits = matcher().match(q)
        return rs.resolve(q, hits, state or {}, self.env, self.cfg)

    def test_co_do_khong_phai_dai_tu(self):
        for q in ("Với 26 điểm thi THPT, tôi có đỗ ngành Kiểm toán năm 2023 không?",
                  "Kết quả có độ chính xác bao nhiêu?", "Điểm chỉ độ khó bao nhiêu"):
            r = self.res(q)
            self.assertNotEqual(r.kind, "ambiguous", (q, r))

    def test_dai_tu_that_van_nhan(self):
        for q in ("thầy ấy làm ở khoa nào", "ngành đó điểm chuẩn bao nhiêu", "cô ấy có email không"):
            r = self.res(q)
            self.assertEqual((r.kind, r.clarify), ("ambiguous", r.clarify), q)   # chưa có thực thể trước đó → hỏi lại
            self.assertIn(r.kind, ("ambiguous",))

    def test_khong_dau_giu_hanh_vi_cu(self):
        r = self.res("nganh do diem chuan bao nhieu")
        self.assertEqual(r.kind, "ambiguous")


class KhoVaChamTest(unittest.TestCase):
    def test_kho_khong_con_khop_sai_nghia_dai_tu(self):
        """Quét văn bản kho: số dòng khớp "danh xưng người + chỉ định" (kho không có cách dùng này) phải ≈ 0."""
        import api8018
        cfg = api8018._mem_cfg()
        p = rs._patterns(cfg, api8018._mem_env)
        bad = 0
        for f in (BASE / "data" / "processed" / "markdown").glob("*.md"):
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if len(line) > 400:
                    continue
                ql = line.lower()
                nq = rs.norm_aligned(ql)
                m = rs._pron(p, ql, nq)
                if m and m.group(1) in p["person_words"]:
                    bad += 1
        self.assertLessEqual(bad, 3, f"{bad} dòng văn bản vẫn khớp đại từ")


if __name__ == "__main__":
    unittest.main()
