"""[M1] Bộ nhớ hội thoại: nhận biết + giải ngữ cảnh (48 câu tests/eval/followup_cases.json), cache trạng thái
(lock, TTL, lượt sau thắng), chọn thực thể (focus), cờ bật/tắt. Không gọi LLM."""
import json
import sys
import threading
import time
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import api8018 as A

if not hasattr(A, "_mem_env"):                 # code trước M1
    raise unittest.SkipTest("code chưa có M1")

from memory import resolver as R
from memory.state import StateCache

CASES = json.loads((BASE / "tests/eval/followup_cases.json").read_text(encoding="utf-8"))["cases"]


def _states():
    now = time.time()
    env = A._mem_env
    gv = A.matcher.match("Thầy Nguyễn Trung Tuấn")[0].pk
    return {
        "NNA": {"focus": {"table": "nganh", "pk": "7220201", "name": "Ngôn ngữ Anh", "noun": "ngành", "ts": now},
                "last_resolved": "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024"},
        "GV": {"focus": {"table": "giangvien", "pk": gv, "name": env.entity_name("giangvien", gv), "noun": "thầy", "ts": now},
               "last_resolved": "Thầy Nguyễn Trung Tuấn dạy môn gì?"},
        "EMPTY": {},
    }


class TestFollowupCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = _states()
        cls.cfg = A._mem_cfg()

    def run_case(self, c, st_name):
        q = A.patterns.expand_abbreviations(c["q"], A.get_config().get("abbreviations"), A._abbr_patterns())
        r = R.resolve(q, A.matcher.match(q), self.st[st_name], A._mem_env, self.cfg)
        return q, r

    def test_cases(self):
        for c in CASES:
            for st_name in (["NNA", "GV", "EMPTY"] if c["state"] == "ALL" else [c["state"]]):
                with self.subTest(id=c["id"], q=c["q"], state=st_name):
                    q, r = self.run_case(c, st_name)
                    self.assertIn(r.kind, c["expect"], f"{r.kind} ({r.reason}) -> {r.question}")
                    if c.get("contains"):
                        self.assertIn(c["contains"], r.question)
                    if c.get("not_contains"):
                        self.assertNotIn(c["not_contains"], r.question)
                    if c.get("must_not_rewrite") or "standalone" == c["expect"][0]:
                        self.assertEqual(r.question, q)

    def test_recall_dependent(self):
        dep = [c for c in CASES if set(c["expect"]) & {"dependent", "soft"}]
        ok = sum(self.run_case(c, c["state"])[1].kind in c["expect"] for c in dep)
        self.assertGreaterEqual(ok / len(dep), 0.9)

    def test_surface_no_false_positive_on_locked_standalone(self):
        for c in CASES:
            if c["state"] == "ALL" and c.get("locked"):
                with self.subTest(q=c["q"]):
                    self.assertFalse(R.surface_signal(c["q"], self.cfg, A._mem_env))

    def test_old_function_unchanged(self):
        # tests/test_followup.py khóa has_followup_signal — hàm cũ giữ nguyên (dùng khi memory tắt)
        self.assertTrue(A.has_followup_signal("ngành đó thì sao"))
        self.assertTrue(A.has_followup_signal("cho em hỏi thêm về học bổng"))   # báo nhầm của hàm cũ, M1 không dùng


class TestStateCache(unittest.TestCase):
    def test_ttl(self):
        c = StateCache(ttl_s=0.05)
        c.put("k", {"focus": None, "last_resolved": "x"}, 1)
        self.assertEqual(c.get("k")["last_resolved"], "x")
        time.sleep(0.08)
        self.assertEqual(c.get("k")["last_resolved"], "")

    def test_later_turn_wins(self):
        c = StateCache()
        self.assertTrue(c.put("k", {"last_resolved": "a"}, 2))
        self.assertFalse(c.put("k", {"last_resolved": "b"}, 2))
        self.assertFalse(c.put("k", {"last_resolved": "c"}, 1))
        self.assertEqual(c.get("k")["last_resolved"], "a")

    def test_copy_isolated(self):
        c = StateCache()
        c.put("k", {"focus": {"name": "A"}}, 1)
        g = c.get("k")
        g["focus"]["name"] = "B"
        self.assertEqual(c.get("k")["focus"]["name"], "A")

    def test_concurrent(self):
        c, errs = StateCache(ttl_s=60), []

        def work(i):
            try:
                for j in range(200):
                    key = f"s{i % 7}"
                    st = c.get(key)
                    c.put(key, st, st["turn"] + 1)
            except Exception as e:      # noqa
                errs.append(e)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(16)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertLessEqual(len(c), 7)


class TestFocusAndFlags(unittest.TestCase):
    def test_apply_focus_keeps_entity(self):
        df = A.matcher.dataframe_safe("giangvien")
        pks = df[df["name"] == "Nguyễn Quang Huy"]["email"].tolist()        # 3 người trùng tên
        self.assertGreater(len(pks), 1)
        hits = [A.TableMatch(table="giangvien", pk=x, rows=A.matcher.rows_by_pk("giangvien", x), ten_khop="t")
                for x in pks]
        pk = pks[1]
        out = A._mem_apply_focus(hits, ("giangvien", pk))
        self.assertEqual({h.pk for h in out if h.table == "giangvien"}, {pk})

    def test_apply_focus_adds_when_missing(self):
        out = A._mem_apply_focus([], ("nganh", "7220201"))
        self.assertEqual([(h.table, h.pk) for h in out], [("nganh", "7220201")])

    def test_apply_focus_none_pk_noop(self):          # H4: last_pk=None không dựng TableMatch rỗng
        self.assertEqual(A._mem_apply_focus([], ("nganh", None)), [])

    def test_flag_default_off_and_ab(self):
        import os
        old = os.environ.pop("MEMORY_ENABLE", None)
        try:
            A._warning_ctx.memory_off = False
            self.assertIs(A._mem_enabled(), A._mem_cfg().get("enable_memory") is True)
            os.environ["MEMORY_ENABLE"] = "1"
            self.assertTrue(A._mem_enabled())
            A._warning_ctx.memory_off = True
            self.assertFalse(A._mem_enabled())
        finally:
            A._warning_ctx.memory_off = False
            os.environ.pop("MEMORY_ENABLE", None)
            if old is not None:
                os.environ["MEMORY_ENABLE"] = old

    def test_attribute_labels_exclude_year_name_method(self):
        labs = {R.norm_aligned(x).strip() for x in A._mem_env.attribute_labels("nganh")}
        for bad in ("nam", "ten nganh", "phuong thuc xet tuyen"):
            self.assertNotIn(bad, labs)
        self.assertIn("diem chuan", labs)


if __name__ == "__main__":
    unittest.main()
