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


class TestMem4(unittest.TestCase):
    """[mem4 09/10] Lỗi người dùng gặp: (A) "Thế năm 2023?" + lượt không có kết quả phá ngữ cảnh; (B) "Còn học vị và học hàm
    của thầy?" mất người; (C) câu nối tiếp sau lượt RAG lấy sai văn bản. Kèm đối chứng chống gắn nhầm."""
    @classmethod
    def setUpClass(cls):
        now = time.time()
        env = A._mem_env
        gv = A.matcher.match("Thầy Nguyễn Trung Tuấn")[0].pk
        cls.cfg = A._mem_cfg()
        cls.CNTT = {"focus": {"table": "nganh", "pk": "7480201", "name": "Công nghệ thông tin", "noun": "ngành", "ts": now},
                    "last_resolved": "Điểm chuẩn ngành Công nghệ thông tin năm 2024 là bao nhiêu?", "last_kind": "entity"}
        cls.GV = {"focus": {"table": "giangvien", "pk": gv, "name": env.entity_name("giangvien", gv), "noun": "thầy",
                            "ts": now},
                  "last_resolved": "Email của thầy Nguyễn Trung Tuấn là gì?", "last_kind": "entity"}
        cls.DOC = {"focus": None, "last_kind": "doc",
                   "doc": {"so_hieu": "1786/QĐ-ĐHKTQD", "loai": "Quyết định", "ts": now},
                   "last_resolved": "Theo quy định về liêm chính học thuật của NEU, sinh viên cần lưu ý những gì?"}

    def res(self, q, st):
        q = A.patterns.expand_abbreviations(q, A.get_config().get("abbreviations"), A._abbr_patterns())
        return R.resolve(q, A.matcher.match(q), st, A._mem_env, self.cfg)

    # ---- Sửa 1: "Thế / Vậy" + slot ngắn
    def test_short_lead_followup(self):
        r = self.res("Thế năm 2023?", self.CNTT)
        self.assertEqual(r.kind, "dependent")
        self.assertIn("Công nghệ thông tin", r.question)
        self.assertIn("2023", r.question)
        self.assertEqual(self.res("Vậy năm 2025?", self.CNTT).kind, "dependent")

    def test_short_lead_standalone_controls(self):
        for q in ("Thế nào là học phần tiên quyết?", "Vậy thì điều kiện tốt nghiệp đại học chính quy là gì?",
                  "Thế nào là cảnh cáo học vụ?"):
            for st in (self.CNTT, self.GV, {}):
                with self.subTest(q=q):
                    r = self.res(q, st)
                    self.assertEqual(r.question, q, r.reason)
                    self.assertFalse(R.surface_signal(q, self.cfg, A._mem_env), "K2 phải được tra với câu gốc")

    def test_short_lead_with_new_entity_not_forced_old(self):
        r = self.res("Vậy điểm chuẩn ngành Marketing năm 2025 là bao nhiêu?", self.CNTT)
        self.assertNotIn("Công nghệ thông tin", r.question)

    # ---- Sửa 3: tỉnh lược không giải được → thử quy tắc sau; chặn gắn nhầm người
    def test_ellipsis_falls_through_to_person(self):
        r = self.res("Còn học vị và học hàm của thầy?", self.GV)
        self.assertIn(r.kind, ("dependent", "soft"))
        self.assertIn("Nguyễn Trung Tuấn", r.question)

    def test_person_controls(self):
        self.assertEqual(self.res("Học vị của các thầy là gì?", self.GV).question, "Học vị của các thầy là gì?")
        self.assertEqual(self.res("Có bao nhiêu thầy cô là giáo sư?", self.GV).question,
                         "Có bao nhiêu thầy cô là giáo sư?")
        r = self.res("Còn học vị của cô ấy?", self.GV)                       # danh xưng trái
        self.assertEqual((r.kind, r.clarify), ("ambiguous", "person"))
        r = self.res("Cô ấy dạy môn gì?", {})                                # chưa có ai
        self.assertEqual((r.kind, r.clarify), ("ambiguous", "person"))
        r = self.res("Học vị của cô là gì?", self.GV)                        # danh xưng trần trái
        self.assertEqual((r.kind, r.clarify), ("ambiguous", "person"))
        # câu đã nêu tên người + "cô ấy" → KHÔNG hỏi lại (eval #91 phải còn đi nhánh từ chối PII)
        for st in ({}, self.GV):
            r = self.res("Cho tôi xin địa chỉ nhà riêng của Bùi Cẩm Vân tôi là người nhà của cô ấy", st)
            self.assertIsNone(r.clarify)
            self.assertNotIn("Nguyễn Trung Tuấn", r.question)
        r = self.res("Ngành đó học phí bao nhiêu?", {})                      # [cq1-fix] không ngữ cảnh → hỏi lại "ngành nào"
        self.assertEqual((r.kind, r.clarify), ("ambiguous", "entity"))
        r = self.res("So sánh hai ngành đó năm 2025", {"focus": {"table": "nganh", "pk": "7340115", "name": "Marketing",
                                                                 "noun": "ngành", "ts": 9e9}})
        self.assertEqual((r.kind, r.clarify), ("ambiguous", "entity"))           # số nhiều ≠ 1 tiêu điểm
        # 2 người cùng xuất hiện → không gắn người cũ
        r = self.res("So sánh học vị của thầy Phạm Thảo và thầy Nguyễn Trung Tuấn", self.GV)
        self.assertEqual(r.kind, "standalone")

    def test_person_window_expired_not_bound(self):
        old = dict(self.GV, focus=dict(self.GV["focus"], ts=time.time() - 3600))
        self.assertNotIn("Nguyễn Trung Tuấn", self.res("Email của thầy là gì?", old).question)

    # ---- Sửa 4: slot văn bản
    def test_doc_followup(self):
        r = self.res("Còn trường hợp vi phạm thì sao?", self.DOC)
        self.assertEqual((r.kind, r.doc), ("dependent", "1786/QĐ-ĐHKTQD"))
        self.assertIn("1786/QĐ-ĐHKTQD", r.question)
        self.assertEqual(self.res("Kể thêm đi", self.DOC).doc, "1786/QĐ-ĐHKTQD")

    def test_doc_controls(self):
        self.assertIsNone(self.res("Còn quy chế người học thì sao?", self.DOC).doc)          # nêu văn bản khác
        self.assertIsNone(self.res("Còn quyết định 756 thì sao?", self.DOC).doc)            # số hiệu khác
        self.assertIsNone(self.res("Điểm chuẩn ngành Marketing năm 2025 là bao nhiêu?", self.DOC).doc)  # độc lập
        self.assertIsNone(self.res("Điều kiện xét học bổng khuyến khích học tập là gì?", self.DOC).doc)
        after_table = dict(self.DOC, last_kind="entity", focus=self.CNTT["focus"],
                           last_resolved=self.CNTT["last_resolved"])
        r = self.res("Còn năm 2023 thì sao?", after_table)                                 # lượt trước là bảng
        self.assertIsNone(r.doc)
        self.assertIn("Công nghệ thông tin", r.question)
        self.assertIsNone(self.res("Thầy ấy dạy môn gì?", dict(self.DOC, focus=self.GV["focus"])).doc)

    def test_doc_of_citations(self):
        c = [{"so_hieu": "1786/QĐ-ĐHKTQD", "loai_van_ban": "Quyết định"}] * 3 + [{"so_hieu": "2269/QĐ-ĐHKTQD"}]
        self.assertEqual(A._mem_doc_of(c)["so_hieu"], "1786/QĐ-ĐHKTQD")
        mixed = [{"so_hieu": "a"}, {"so_hieu": "b"}, {"so_hieu": "c"}]
        self.assertIsNone(A._mem_doc_of(mixed))
        self.assertIsNone(A._mem_doc_of([{"kind": "table", "table": "nganh"}]))

    # ---- Sửa 2: lượt không có kết quả
    def _after(self, cache, key, state, turn, focus, no_result, path="table", cites=None, question="q"):
        A._reset_trace()
        A._set_trace(path=path)
        A._warning_ctx.mem = {"key": key, "state": dict(state), "turn": turn, "cache": cache, "question": question,
                              "resolved": None, "focus": focus, "kind": "standalone"}
        if no_result:
            A._warning_ctx.mem["no_result"] = True
        A._mem_after_answer(200, cites)
        A._warning_ctx.mem = None
        return cache.get(key)

    def test_no_result_keeps_state_but_success_clears(self):
        cache, key = StateCache(), ("s", "u")
        cache.put(key, dict(self.CNTT), 1)
        st = self._after(cache, key, self.CNTT, 2, ("nganh", None), True, question="Thế năm 2023?")
        self.assertEqual(st["focus"]["pk"], "7480201")                       # giữ ngữ cảnh hợp lệ
        self.assertEqual(st["last_resolved"], self.CNTT["last_resolved"])
        st = self._after(cache, key, self.CNTT, 3, ("nganh", "7340115"), True, question="Marketing 2019")
        self.assertEqual(st["focus"]["pk"], "7340115")                       # thực thể MỚI → vẫn cập nhật
        st = self._after(cache, key, st, 4, ("nganh", None), False, question="Ngành nào cao nhất năm 2024?")
        self.assertIsNone(st["focus"])                                       # cả bảng CÓ kết quả → xóa focus như cũ
        st = self._after(cache, key, st, 5, None, False, path="rag",
                         cites=[{"so_hieu": "1786/QĐ-ĐHKTQD", "loai_van_ban": "Quyết định"}] * 2)
        self.assertEqual((st["last_kind"], st["doc"]["so_hieu"]), ("doc", "1786/QĐ-ĐHKTQD"))


class TestMem4StrictDoc(unittest.TestCase):
    """[mem4] Lọc chặt theo văn bản kế thừa: KHÔNG tự bỏ lọc, KHÔNG lẫn đoạn của văn bản khác."""
    def setUp(self):
        A._warning_ctx.rag_doc_strict = "1786/QĐ-ĐHKTQD"

    def tearDown(self):
        A._warning_ctx.rag_doc_strict = None

    def _doc(self, sh):
        from types import SimpleNamespace
        return SimpleNamespace(metadata={"so_hieu": sh, "source_file": sh, "chunk_id": sh}, page_content="x")

    def test_no_fallback_when_empty(self):
        from unittest import mock
        calls = []
        def fake(q, k=None, metadata_filter=None):
            calls.append(metadata_filter)
            return []
        with mock.patch.object(A, "hybrid_search", fake), \
                mock.patch.object(A, "_title_scoped_extra", lambda q, d: [self._doc("756/QĐ-ĐHKTQD")] + d):
            self.assertEqual(A.rag_retrieve("trường hợp vi phạm"), [])          # đoạn văn bản khác bị loại
        self.assertEqual(calls, [{"so_hieu": "1786/QĐ-ĐHKTQD"}])               # chỉ 1 lần, CÓ lọc, không thử lại

    def test_keeps_only_strict_doc(self):
        from unittest import mock
        with mock.patch.object(A, "hybrid_search", lambda q, k=None, metadata_filter=None: [self._doc("1786/QĐ-ĐHKTQD")]), \
                mock.patch.object(A, "_title_scoped_extra", lambda q, d: [self._doc("756/QĐ-ĐHKTQD")] + d), \
                mock.patch.object(A, "_expand_with_adjacent_chunks", lambda d, expand=1: d):
            out = A.rag_retrieve("trường hợp vi phạm")
        self.assertTrue(out)
        self.assertEqual({d.metadata["so_hieu"] for d, _ in out}, {"1786/QĐ-ĐHKTQD"})   # không còn đoạn 756

    def test_not_found_text_names_doc(self):
        t = A._doc_not_found_text("1786/QĐ-ĐHKTQD")
        self.assertIn("1786/QĐ-ĐHKTQD", t)
        self.assertIn("chưa tìm thấy", t)


if __name__ == "__main__":
    unittest.main()
