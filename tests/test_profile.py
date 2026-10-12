"""[m5] Cá nhân hóa: hồ sơ 4 trường, đồng ý riêng, điền slot "khóa em / ngành em", trích câu tự giới thiệu, API /me/profile."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from flask import Flask  # noqa: E402

import auth_api  # noqa: E402
from memory import profile as P  # noqa: E402

CFG = P.cfg_of({})
PROG = {"7340115": "Marketing", "7480201": "Công nghệ thông tin", "7340301": "Kế toán"}


class TestPure(unittest.TestCase):
    def test_validate(self):
        p = P.validate_profile({"preferred_name": "  <b>Minh</b>\x00 ", "entry_year": "2024", "program_code": "7340115",
                                "interests": ["hoc_phi", "hoc_phi", "tuyen_sinh"]}, PROG, CFG, now_year=2026)
        self.assertEqual(p["preferred_name"], "bMinh/b")                 # bỏ ký tự điều khiển / < >
        self.assertEqual((p["entry_year"], p["program_code"], p["interests"]), (2024, "7340115", ["hoc_phi", "tuyen_sinh"]))
        for bad in ({"entry_year": 1990}, {"entry_year": "x"}, {"program_code": "999"}, {"interests": ["mssv"]},
                    {"interests": "hoc_phi"}, {"preferred_name": 5}):
            with self.assertRaises(P.ProfileError, msg=str(bad)):
                P.validate_profile(bad, PROG, CFG, now_year=2026)
        self.assertEqual(P.validate_profile({}, PROG, CFG), {})
        self.assertEqual(len(P.validate_profile({"preferred_name": "x" * 99}, PROG, CFG)["preferred_name"]), 40)

    def test_cohort(self):
        self.assertEqual(P.cohort_of(2024, CFG), 66)
        self.assertEqual(P.cohort_of(2026, CFG), 68)
        self.assertIsNone(P.cohort_of(None, CFG))

    def test_fill(self):
        prof = {"entry_year": 2024, "program_code": "7340115"}
        q, used, miss = P.fill_slots("Học phí khóa em là bao nhiêu?", prof, PROG, CFG)
        self.assertEqual((q, used, miss), ("Học phí khóa 66 là bao nhiêu?", ["entry_year"], []))
        q, used, _ = P.fill_slots("Điểm chuẩn ngành của em năm 2024", prof, PROG, CFG)
        self.assertEqual(q, "Điểm chuẩn ngành Marketing năm 2024")
        q, _, _ = P.fill_slots("chỉ tiêu ngành mình đang học năm 2025", prof, PROG, CFG)
        self.assertEqual(q, "chỉ tiêu ngành Marketing năm 2025")
        q, _, _ = P.fill_slots("năm em nhập học thì học phí bao nhiêu", prof, PROG, CFG)
        self.assertTrue(q.startswith("năm 2024"))
        self.assertEqual(P.fill_slots("Học phí khóa em?", {}, PROG, CFG)[2], ["entry_year"])
        self.assertEqual(P.fill_slots("Điểm chuẩn ngành em", {"entry_year": 2024}, PROG, CFG)[2], ["program_code"])

    def test_no_false_fill(self):
        for q in ("Điểm chuẩn ngành Marketing năm 2024", "Học phí khóa 68 là bao nhiêu?", "cho em hỏi thêm về học bổng",
                  "Em muốn biết điều kiện tốt nghiệp", "Thầy Nguyễn Trung Tuấn dạy môn gì?",
                  "ngành Ngôn ngữ Anh có môn tiếng Anh hệ số 2 không",
                  "quay lại ngành em hỏi lúc nãy, năm 2025 thì sao?", "ngành em muốn học là Marketing",
                  "khóa em vừa hỏi học phí bao nhiêu"):
            self.assertEqual(P.self_reference(q, CFG), [], q)

    def test_prompt_line(self):
        self.assertEqual(P.prompt_line({"preferred_name": "Minh", "entry_year": 2024, "program_code": "7340115"}, PROG, CFG),
                         "bạn Minh, sinh viên K66 (nhập học 2024), ngành Marketing")
        self.assertEqual(P.prompt_line({}, PROG, CFG), "")

    def test_extract(self):
        f = lambda q, p=None: P.extract_self_intro(q, p or {}, PROG, CFG)          # noqa: E731
        self.assertEqual(f("Em là sinh viên K66, cho em hỏi học phí"), {"entry_year": 2024})
        self.assertEqual(f("mình đang học ngành Công nghệ thông tin, điểm chuẩn năm 2025?"), {"program_code": "7480201"})
        self.assertEqual(f("Em vào trường năm 2023"), {"entry_year": 2023})
        self.assertEqual(f("Gọi em là Minh nhé"), {"preferred_name": "Minh"})
        self.assertEqual(f("Em là sinh viên K66", {"entry_year": 2024}), {})          # đã có → không đề xuất
        for q in ("Điểm chuẩn ngành Marketing năm 2024", "Học phí khóa 68 là bao nhiêu?", "cho em hỏi thêm về học bổng",
                  "Ngành Kế toán học những môn gì?"):
            self.assertEqual(f(q), {}, q)

    def test_interest_questions(self):
        qs = P.interest_questions({"interests": ["tuyen_sinh", "hoc_phi"], "entry_year": 2024, "program_code": "7340115"},
                                  PROG, CFG, 2025)
        self.assertEqual(qs, ["Điểm chuẩn ngành Marketing năm 2025 là bao nhiêu?", "Học phí khóa 66 là bao nhiêu?"])
        self.assertEqual(P.interest_questions({"interests": ["tuyen_sinh"]}, PROG, CFG, 2025), [])


class TestProfileApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = {"memory": {"enable_auth": True}, "auth": {}}
        self.envp = mock.patch.dict(os.environ, {"MEMORY_JWT_SECRET": "s" * 48, "MEMORY_DATA_DIR": self.tmp.name,
                                                 "MEMORY_AUTH_ENABLE": "", "MEMORY_REFRESH_COOKIE": "",
                                                 "MEMORY_JWT_SECRET_ENV": "", "MEMORY_STORE": ""})
        self.envp.start()
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        auth_api.init(lambda: self.cfg)
        auth_api.set_programs_fn(lambda: PROG)
        app = Flask(__name__)
        app.register_blueprint(auth_api.bp)
        self.c = app.test_client()
        r = self.c.post("/auth/register", json={"email": "sv.p@st.neu.edu.vn", "password": "matkhau-thu-123",
                                                "accept_terms": True, "accept_data_policy": True})
        self.h = {"Authorization": "Bearer " + r.get_json()["access_token"]}

    def tearDown(self):
        self.envp.stop()
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        auth_api.set_programs_fn(None)
        self.tmp.cleanup()

    def test_flow(self):
        g = self.c.get("/me/profile", headers=self.h).get_json()
        self.assertFalse(g["consent_personalization"])                     # mặc định KHÔNG đồng ý
        self.assertEqual(len(g["options"]["programs"]), 3)
        r = self.c.put("/me/profile", json={"entry_year": 2024}, headers=self.h)
        self.assertEqual((r.status_code, r.get_json()["code"]), (403, "consent_required"))
        self.assertTrue(self.c.post("/me/consent/personalization", json={"granted": True}, headers=self.h)
                        .get_json()["consent_personalization"])
        r = self.c.put("/me/profile", json={"entry_year": 2024, "program_code": "7340115", "preferred_name": "Minh"},
                       headers=self.h)
        j = r.get_json()
        self.assertEqual((r.status_code, j["cohort"], j["program_name"]), (200, 66, "Marketing"))
        r = self.c.put("/me/profile", json={"interests": ["hoc_phi"]}, headers=self.h)        # cập nhật từng phần
        self.assertEqual(r.get_json()["profile"]["entry_year"], 2024)
        self.assertEqual(self.c.put("/me/profile", json={"program_code": "x"}, headers=self.h).status_code, 400)
        me = self.c.get("/me", headers=self.h).get_json()["user"]
        self.assertEqual(me["profile"]["program_code"], "7340115")
        j = self.c.post("/me/consent/personalization", json={"granted": False}, headers=self.h).get_json()
        self.assertEqual((j["consent_personalization"], j["profile"]), (False, {}))           # rút đồng ý → xóa hồ sơ
        acts = [a["action"] for a in auth_api.service()[0].store.read_audit()]
        self.assertTrue({"consent_personalization_on", "profile_update", "consent_personalization_off"} <= set(acts))

    def test_auth_required(self):
        self.assertEqual(self.c.get("/me/profile").status_code, 401)
        self.assertEqual(self.c.post("/me/consent/personalization", json={"granted": "yes"}, headers=self.h).status_code, 400)


if __name__ == "__main__":
    unittest.main()
