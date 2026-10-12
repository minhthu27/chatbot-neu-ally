"""[cq1] Tầng 1 câu nối tiếp khó: cổng 0-LLM, kiểm câu viết lại bằng code, LLM giả lập (không mạng)."""
import json
import sys
import time
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from memory import llm_rewrite as L  # noqa: E402

CFG = L.cfg_of({})
STATE = {"recent": [
    {"q": "Điểm chuẩn ngành Kiểm toán năm 2024", "ent": "ngành Kiểm toán", "table": "nganh", "pk": "7340302",
     "name": "Kiểm toán", "a": "Chuẩn 27.79"},
    {"q": "Điểm chuẩn ngành Marketing năm 2024", "ent": "ngành Marketing", "table": "nganh", "pk": "7340115",
     "name": "Marketing", "a": "Chuẩn 27.78"},
    {"q": "Quy định liêm chính học thuật", "doc": "1786/QĐ-ĐHKTQD", "a": "Theo QĐ 1786/QĐ-ĐHKTQD…"}],
    "last_answer": {"q": "Quy định liêm chính học thuật", "text": "Theo QĐ 1786…", "citations": []}}
ALLOWED = {("nganh", "7340302", "Kiểm toán"), ("nganh", "7340115", "Marketing")}
NAMES = {"kiểm toán": ("nganh", "7340302", "Kiểm toán"), "marketing": ("nganh", "7340115", "Marketing"),
         "kế toán": ("nganh", "7340301", "Kế toán")}


def match(text):
    t = text.lower()
    return {v for k, v in NAMES.items() if k in t}


def sig(q, ents=0, year=None, resolved=False, amb=False, ctx=True):
    return L.hard_signal(q, n_entities=ents, has_year=bool(L.YEAR_RE.search(q)) if year is None else year,
                         rule_resolved=resolved, rule_ambiguous=amb, has_context=ctx, cfg=CFG)


class TestGate(unittest.TestCase):
    def test_hard_cases_on(self):
        for q, ents in [("so với năm ngoái thì sao?", 0), ("ngành nào cao hơn?", 0), ("tại sao vậy?", 0),
                        ("so với ngành Kế toán thì ngành nào cao hơn?", 1), ("tóm tắt lại giúp em", 0),
                        ("ý thứ 2 ở trên nghĩa là gì?", 0), ("thế còn cái kia thì sao?", 0)]:
            self.assertTrue(sig(q, ents).on, q)

    def test_refer_earlier_overrides_rule(self):
        s = sig("học vị của thầy hỏi trước đó là gì?", 0, resolved=True)
        self.assertTrue(s.on and s.override)
        self.assertTrue(sig("quay lại ngành em hỏi lúc nãy, năm 2025 thì sao?", 0, resolved=True).override)

    def test_standalone_off(self):
        for q, ents in [("Vậy học phí khóa 68 là bao nhiêu?", 0), ("Điều kiện xét học bổng khuyến khích học tập là gì?", 0),
                        ("So sánh điểm chuẩn ngành Kế toán và Kiểm toán năm 2024", 2),
                        ("Điểm chuẩn ngành Quản trị kinh doanh năm 2024", 1), ("cho em hỏi thêm về học bổng", 0),
                        ("đăng ký học thêm môn thế nào", 0), ("Thế nào là học phần tiên quyết?", 0),
                        ("Quay lại ngành Công nghệ thông tin, năm 2025 là bao nhiêu?", 1),
                        ("Ngành Kinh tế quốc tế cao hơn Marketing năm 2024 không?", 2)]:
            self.assertFalse(sig(q, ents).on, q)

    def test_rule_ambiguous_alone_not_enough(self):
        self.assertFalse(sig("Còn quy chế người học thì sao?", 0, amb=True).on)          # mem4 #43

    def test_rule_resolved_no_llm(self):
        self.assertFalse(sig("còn năm 2023 thì sao?", 0, resolved=True).on)

    def test_no_context_never(self):
        self.assertFalse(sig("tại sao vậy?", 0, ctx=False).on)
        self.assertFalse(sig("như em hỏi lúc nãy", 0, ctx=False).on)

    def test_accent_trap(self):
        # "co" không dấu không được khớp cụm có dấu
        self.assertFalse(sig("Diem chuan nganh Marketing 2024", 1).on)


class TestValidate(unittest.TestCase):
    def v(self, rq, q="so với năm ngoái thì sao?"):
        return L.validate(rq, q, STATE, CFG, match, ALLOWED)

    def test_ok_relative_year(self):
        ok, why, ents, _ = self.v("So sánh điểm chuẩn ngành Marketing năm 2024 với năm 2023")
        self.assertTrue(ok, why)
        self.assertEqual(ents, [("nganh", "7340115")])

    def test_unknown_year_number_entity_doc(self):
        self.assertFalse(self.v("Điểm chuẩn ngành Marketing năm 2019", "còn thì sao?")[0])
        self.assertFalse(self.v("Ngành Marketing có điểm 29.5 không")[0])
        self.assertFalse(self.v("Điểm chuẩn ngành Kế toán năm 2024")[0])           # Kế toán chưa từng nhắc
        self.assertFalse(self.v("Theo QĐ 756/QĐ-ĐHKTQD thì sao")[0])
        ok, _, _, doc = self.v("Xử lý vi phạm lần hai theo QĐ 1786/QĐ-ĐHKTQD", "vi phạm lần hai thì sao?")
        self.assertTrue(ok)
        self.assertEqual(doc, "1786/QĐ-ĐHKTQD")

    def test_entity_in_question_allowed(self):
        ok, why, _, _ = L.validate("So sánh ngành Marketing và Kế toán năm 2024", "so với ngành Kế toán thì sao?",
                                   STATE, CFG, match, ALLOWED | {("nganh", "7340301", "Kế toán")})
        self.assertTrue(ok, why)

    def test_same_name_different_pk(self):
        def m2(_):
            return {("gv", "a@neu", "Nguyễn Quang Huy"), ("gv", "b@neu", "Nguyễn Quang Huy")}
        ok, _, ents, _ = L.validate("email thầy Nguyễn Quang Huy", "email thầy lúc nãy", {"recent": []}, CFG, m2,
                                    {("gv", "a@neu", "Nguyễn Quang Huy")})
        self.assertTrue(ok)
        self.assertEqual(ents, [("gv", "a@neu")])                                  # chỉ giữ người đã nhắc


class TestRewrite(unittest.TestCase):
    def run_llm(self, out, q="ngành nào cao hơn?", state=STATE):
        return L.rewrite(q, state, CFG, lambda p: out if not callable(out) else out(p), match, ALLOWED)

    def test_rewrite_ok(self):
        r = self.run_llm(json.dumps({"kind": "rewrite", "question": "So sánh điểm chuẩn ngành Kiểm toán và Marketing năm 2024"}))
        self.assertTrue(r.ok)
        self.assertEqual(r.kind, "rewrite")

    def test_bad_outputs_fall_back(self):
        self.assertFalse(self.run_llm("không phải json").ok)
        r = self.run_llm(json.dumps({"kind": "rewrite", "question": "Điểm chuẩn ngành Kế toán năm 2030"}))
        self.assertEqual((r.ok, r.kind), (False, "standalone"))

        def boom(_):
            raise TimeoutError()
        r = self.run_llm(boom)
        self.assertFalse(r.ok)
        self.assertIn("TimeoutError", r.reason)

    def test_about_previous_needs_answer(self):
        out = json.dumps({"kind": "about_previous_answer", "question": "Tóm tắt lại"})
        self.assertTrue(self.run_llm(out, "tóm tắt lại").ok)
        self.assertFalse(self.run_llm(out, "tóm tắt lại", {"recent": STATE["recent"]}).ok)

    def test_same_as_question_is_standalone(self):
        r = self.run_llm(json.dumps({"kind": "rewrite", "question": "ngành nào cao hơn?"}))
        self.assertEqual(r.kind, "standalone")

    def test_prompt_contains_context_not_previous_numbers_beyond_last_two(self):
        seen = {}

        def cap(p):
            seen["p"] = p
            return '{"kind":"standalone","question":"x"}'
        st = {"recent": [{"q": f"câu {i}", "a": f"đáp {i} 1{i}.5"} for i in range(10)]}
        L.rewrite("so với năm ngoái?", st, CFG, cap, match, set())
        self.assertIn("câu 9", seen["p"])
        self.assertNotIn("câu 0", seen["p"])                 # chỉ 8 lượt gần nhất
        self.assertNotIn("đáp 6", seen["p"])                 # câu trả lời chỉ của 2 lượt cuối
        self.assertIn("đáp 9", seen["p"])

    def test_summarize(self):
        s = L.summarize(STATE, CFG, lambda p: '{"summary": "Đã hỏi Kiểm toán, Marketing 2024; liêm chính học thuật."}')
        self.assertIn("Kiểm toán", s)


if __name__ == "__main__":
    unittest.main()
