"""[M3] /me/* (lịch sử phía server, xuất, xóa tài khoản) + thống kê admin: IDOR → 404, xóa hội thoại gọi hook bỏ trạng thái
RAM, xuất không có băm mật khẩu / token, xóa tài khoản phải đúng mật khẩu, thống kê chỉ có số. Không gọi LLM."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from flask import Flask  # noqa: E402

import auth_api  # noqa: E402
from memory.stats import compute_stats  # noqa: E402

SECRET = "s" * 48
PW = "matkhau-thu-123"


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = {"memory": {"enable_auth": True}, "auth": {}}
        self.envp = mock.patch.dict(os.environ, {"MEMORY_JWT_SECRET": SECRET, "MEMORY_DATA_DIR": self.tmp.name,
                                                 "MEMORY_AUTH_ENABLE": "", "MEMORY_REFRESH_COOKIE": ""})
        self.envp.start()
        self.forgotten = []
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        auth_api.init(lambda: self.cfg, lambda uid, sid=None: self.forgotten.append((uid, sid)))
        app = Flask(__name__)
        app.register_blueprint(auth_api.bp)
        self.c = app.test_client()
        self.a = self.user("a@st.neu.edu.vn", ip="10.0.0.1")
        self.b = self.user("b@st.neu.edu.vn", ip="10.0.0.2")
        self.svc, _ = auth_api.service()
        self.sa = self.turns(self.a, ["Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", "còn năm 2023 thì sao?"])

    def tearDown(self):
        self.envp.stop()
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        self.tmp.cleanup()

    def user(self, email, ip):
        j = self.c.post("/auth/register", json={"email": email, "password": PW, "display_name": "<img src=x onerror=1>",
                                                "accept_terms": True, "accept_data_policy": True},
                        environ_base={"REMOTE_ADDR": ip}).get_json()
        return {"tok": j["access_token"], "uid": j["user"]["_id"], "rt": j["refresh_token"]}

    def turns(self, u, qs):
        st = self.svc.store if hasattr(self, "svc") else auth_api.service()[0].store
        s = st.ensure_session(u["uid"], None, qs[0])
        for i, q in enumerate(qs):
            st.append_turn(u["uid"], s["_id"], f"t{i}{u['uid'][-4:]}", {"content": q, "resolved_question": None if i == 0
                                                                       else "Điểm chuẩn ngành Ngôn ngữ Anh năm 2023"},
                           {"content": f"đáp {i}", "path": "table", "latency_ms": 10 + i, "references": []})
        return s["_id"]

    def h(self, u):
        return {"Authorization": f"Bearer {u['tok']}"}


class TestConversations(_Base):
    def test_list_and_open(self):
        j = self.c.get("/me/conversations", headers=self.h(self.a)).get_json()
        self.assertEqual([x["id"] for x in j["conversations"]], [self.sa])
        self.assertEqual(self.c.get("/me/conversations", headers=self.h(self.b)).get_json()["conversations"], [])
        m = self.c.get(f"/me/conversations/{self.sa}", headers=self.h(self.a)).get_json()["messages"]
        self.assertEqual([x["role"] for x in m], ["user", "assistant"] * 2)
        self.assertIn("2023", m[2]["resolved_question"])
        self.assertNotIn("user_id", m[0])                      # không lộ trường nội bộ
        self.assertNotIn("path", m[1])

    def test_idor_404(self):
        u = f"/me/conversations/{self.sa}"
        self.assertEqual(self.c.get(u, headers=self.h(self.b)).status_code, 404)
        self.assertEqual(self.c.patch(u, json={"title": "x"}, headers=self.h(self.b)).status_code, 404)
        self.assertEqual(self.c.delete(u, headers=self.h(self.b)).status_code, 404)
        self.assertEqual(self.c.get("/me/conversations/khong-ton-tai", headers=self.h(self.a)).status_code, 404)
        self.assertEqual(self.c.get("/me/conversations/../users.json", headers=self.h(self.a)).status_code, 404)
        # vẫn còn nguyên của A
        self.assertEqual(self.c.get(u, headers=self.h(self.a)).status_code, 200)
        self.assertEqual(self.c.get(u).status_code, 401)        # không token

    def test_rename_xss_stored_as_data(self):
        u = f"/me/conversations/{self.sa}"
        r = self.c.patch(u, json={"title": "<script>alert(1)</script>" + "x" * 100}, headers=self.h(self.a))
        self.assertEqual(r.status_code, 200)
        t = r.get_json()["conversation"]["title"]
        self.assertEqual(len(t), 60)
        self.assertTrue(t.startswith("<script>"))                  # lưu nguyên văn — giao diện escHtml khi hiển thị
        self.assertEqual(r.headers["Content-Type"], "application/json")
        self.assertEqual(self.c.patch(u, json={"title": "  "}, headers=self.h(self.a)).status_code, 400)

    def test_delete_one_and_all_forget_state(self):
        s2 = self.turns(self.a, ["Học phí ngành Kế toán"])
        self.assertEqual(self.c.delete(f"/me/conversations/{self.sa}", headers=self.h(self.a)).status_code, 200)
        self.assertIn((self.a["uid"], self.sa), self.forgotten)
        self.assertEqual(self.c.get(f"/me/conversations/{self.sa}", headers=self.h(self.a)).status_code, 404)
        j = self.c.delete("/me/conversations", headers=self.h(self.a)).get_json()
        self.assertEqual(j["deleted"], 1)
        self.assertIn((self.a["uid"], None), self.forgotten)
        self.assertEqual(self.svc.store.list_messages(self.a["uid"], s2), [])
        self.assertIn("delete_all", [a["action"] for a in self.svc.store.read_audit()])
        # lượt ghi nền tới muộn cho phiên đã xóa → không tái tạo
        self.assertFalse(self.svc.store.append_turn(self.a["uid"], s2, "late", {"content": "q"}, {"content": "a"}))

    def test_pagination(self):
        for i in range(3):
            time.sleep(0.01)
            self.turns(self.a, [f"câu {i}"])
        j = self.c.get("/me/conversations?limit=2", headers=self.h(self.a)).get_json()
        self.assertEqual(len(j["conversations"]), 2)
        j2 = self.c.get(f"/me/conversations?limit=2&before={j['next_before']}", headers=self.h(self.a)).get_json()
        self.assertEqual(len(j2["conversations"]), 2)
        self.assertFalse({x["id"] for x in j["conversations"]} & {x["id"] for x in j2["conversations"]})
        self.assertEqual(self.c.get("/me/conversations?limit=abc", headers=self.h(self.a)).status_code, 400)

    def test_feedback_only_own_message(self):
        mid = f"t1{self.a['uid'][-4:]}:a"
        self.assertFalse(auth_api.record_feedback({"user_id": self.b["uid"]}, mid, -1, "x"))
        self.assertTrue(auth_api.record_feedback({"user_id": self.a["uid"]}, mid, -1, "thiếu số liệu"))
        m = self.c.get(f"/me/conversations/{self.sa}", headers=self.h(self.a)).get_json()["messages"]
        self.assertEqual(m[3]["feedback_value"], -1)
        self.assertFalse(auth_api.record_feedback({"user_id": self.a["uid"]}, f"t1{self.a['uid'][-4:]}:u", -1, ""))

    def test_rate_limit_me(self):
        with mock.patch.object(auth_api, "ME_RATE_PER_MIN", 3):
            codes = [self.c.get("/me/conversations", headers=self.h(self.a)).status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


class TestExportDelete(_Base):
    def test_export(self):
        r = self.c.get("/me/export", headers=self.h(self.a))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["Content-Disposition"])
        raw = r.get_data(as_text=True)
        j = json.loads(raw)
        self.assertEqual(j["account"]["email"], "a@st.neu.edu.vn")
        self.assertEqual(len(j["conversations"]), 1)
        self.assertEqual(len(j["conversations"][0]["messages"]), 4)
        for bad in ("password_hash", "scrypt$", "token_version", "token_hash", "b@st.neu.edu.vn", self.a["rt"], "ip_hash"):
            self.assertNotIn(bad, raw)
        self.assertIn("export", [a["action"] for a in self.svc.store.read_audit()])

    def test_delete_account(self):
        r = self.c.delete("/me", json={"password": "sai-mat-khau-x"}, headers=self.h(self.a))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.c.delete("/me", json={}, headers=self.h(self.a)).status_code, 403)
        r = self.c.delete("/me", json={"password": PW}, headers=self.h(self.a))
        self.assertEqual(r.status_code, 200)
        self.assertIn((self.a["uid"], None), self.forgotten)
        self.assertIsNone(self.svc.store.find_user_by_email("a@st.neu.edu.vn"))
        self.assertEqual(list((Path(self.tmp.name) / "conv").glob(f"{self.a['uid']}*")), [])
        self.assertEqual(self.c.get("/me", headers=self.h(self.a)).status_code, 401)        # token chết
        self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": self.a["rt"]}).status_code, 401)
        raw = (Path(self.tmp.name) / "users.json").read_text(encoding="utf-8") + \
            (Path(self.tmp.name) / "audit.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("a@st.neu.edu.vn", raw)
        self.assertEqual(self.c.get("/me", headers=self.h(self.b)).status_code, 200)       # B không ảnh hưởng
        # đăng ký lại cùng email được
        self.assertEqual(self.c.post("/auth/register", json={"email": "a@st.neu.edu.vn", "password": PW,
                                                             "accept_terms": True, "accept_data_policy": True},
                                     environ_base={"REMOTE_ADDR": "10.0.0.9"}).status_code, 201)

    def test_delete_account_attempts_limited(self):
        codes = [self.c.delete("/me", json={"password": f"sai-{i}-xxxxxx"}, headers=self.h(self.a)).status_code
                 for i in range(6)]
        self.assertEqual(codes, [403] * 5 + [429])


class TestStats(_Base):
    def test_numbers_only(self):
        self.c.post("/auth/login", json={"email": "a@st.neu.edu.vn", "password": "sai-xxxxxxxx"})
        s = compute_stats(self.tmp.name)
        self.assertTrue(s["available"])
        self.assertEqual((s["accounts"], s["sessions_total"], s["user_turns"]), (2, 1, 2))
        self.assertEqual(s["followup_resolved_pct"], 50.0)
        self.assertEqual(s["latency_ms_by_path"]["table"]["n"], 2)
        self.assertEqual(s["security_events"]["login_fail"], 1)
        raw = json.dumps(s, ensure_ascii=False)
        for bad in ("@st.neu.edu.vn", "Ngôn ngữ Anh", "đáp 0", self.a["uid"], self.sa):
            self.assertNotIn(bad, raw)

    def test_no_dir(self):
        self.assertFalse(compute_stats(Path(self.tmp.name) / "khong-co")["available"])


class TestAdminEndpoint(unittest.TestCase):
    def test_requires_key(self):
        import admin_api
        c = admin_api.app.test_client()
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"MEMORY_DATA_DIR": d}):
            self.assertEqual(c.get("/admin/memory/stats").status_code, 401)
            self.assertEqual(c.get("/admin/memory/stats", headers={"X-API-Key": "sai"}).status_code, 401)
            with mock.patch.object(admin_api, "ADMIN_TOKEN", ""):
                self.assertEqual(c.get("/admin/memory/stats", headers={"X-API-Key": ""}).status_code, 503)
            with mock.patch.object(admin_api, "ADMIN_TOKEN", "k" * 40):
                r = c.get("/admin/memory/stats", headers={"X-API-Key": "k" * 40})
                self.assertEqual(r.status_code, 200)
                self.assertIn("accounts", r.get_json())


if __name__ == "__main__":
    unittest.main()


class TestSetRole(unittest.TestCase):
    """[M3] scripts/mem_set_role.py: đổi vai trò → thu hồi phiên cũ (token_version + refresh), /me trả vai trò mới."""
    def test_set_role(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            from memory.auth import hash_password
            from memory.store import JsonMemoryStore
            st = JsonMemoryStore(d)
            u = st.create_user("x@st.neu.edu.vn", hash_password(PW))
            st.add_refresh(u["_id"], "h" * 64, "fam", 3600, 0)
            env = dict(os.environ, MEMORY_DATA_DIR=d)
            r = subprocess.run([sys.executable, str(BASE / "scripts/mem_set_role.py"), "--email", "x@st.neu.edu.vn",
                                "--role", "admin"], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            st2 = JsonMemoryStore(d)
            u2 = st2.get_user(u["_id"])
            self.assertEqual((u2["role"], u2["token_version"]), ("admin", 1))
            self.assertIsNotNone(st2.find_refresh_by_hash("h" * 64)["revoked_at"])
            r = subprocess.run([sys.executable, str(BASE / "scripts/mem_set_role.py"), "--email", "x@st.neu.edu.vn",
                                "--role", "root"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)


class TestAdminUsers(_Base):
    """[M3] /admin/users: cần CẢ X-API-Key VÀ Bearer của tài khoản admin; đổi vai trò / khóa; bảo vệ admin cuối cùng."""
    KEY = "k" * 40

    def setUp(self):
        super().setUp()
        self.kp = mock.patch.dict(os.environ, {"API_AUTH_TOKEN": self.KEY})
        self.kp.start()
        self.svc.store.update_user(self.a["uid"], role="admin")      # sửa thẳng store: tv không đổi → token A còn dùng được

    def tearDown(self):
        self.kp.stop()
        super().tearDown()

    def hk(self, u, key=True):
        h = self.h(u)
        if key:
            h["X-API-Key"] = self.KEY
        return h

    def test_access_control(self):
        self.assertEqual(self.c.get("/admin/users", headers=self.hk(self.a)).status_code, 200)
        self.assertEqual(self.c.get("/admin/users", headers=self.hk(self.a, key=False)).status_code, 401)  # thiếu key
        self.assertEqual(self.c.get("/admin/users", headers={"X-API-Key": self.KEY}).status_code, 401)     # thiếu Bearer
        self.assertEqual(self.c.get("/admin/users", headers=self.hk(self.b)).status_code, 403)             # không phải admin
        h = self.hk(self.a); h["X-API-Key"] = "sai"
        self.assertEqual(self.c.get("/admin/users", headers=h).status_code, 401)
        with mock.patch.dict(os.environ, {"API_AUTH_TOKEN": ""}):
            self.assertEqual(self.c.get("/admin/users", headers=self.hk(self.a)).status_code, 503)
        self.assertEqual(self.c.patch(f"/admin/users/{self.a['uid']}", json={"role": "admin"},
                                      headers=self.hk(self.b)).status_code, 403)               # B tự nâng quyền: không được

    def test_list_no_secrets(self):
        j = self.c.get("/admin/users?size=10", headers=self.hk(self.a)).get_json()
        self.assertEqual((j["total"], j["counts"]["admin"], j["counts"]["active"]), (2, 1, 2))
        raw = json.dumps(j)
        for bad in ("password_hash", "scrypt$", "token_version", "consent", "Ngôn ngữ Anh"):
            self.assertNotIn(bad, raw)
        j = self.c.get("/admin/users?q=b%40st&role=student", headers=self.hk(self.a)).get_json()
        self.assertEqual([x["email"] for x in j["items"]], ["b@st.neu.edu.vn"])
        self.assertEqual(self.c.get("/admin/users?page=x", headers=self.hk(self.a)).status_code, 400)

    def test_set_role_and_suspend(self):
        u = f"/admin/users/{self.b['uid']}"
        r = self.c.patch(u, json={"role": "teacher"}, headers=self.hk(self.a))
        self.assertEqual((r.status_code, r.get_json()["user"]["role"]), (200, "teacher"))
        self.assertEqual(self.c.get("/me", headers=self.h(self.b)).status_code, 401)        # phiên cũ bị thu hồi
        self.assertEqual(self.c.patch(u, json={"role": "root"}, headers=self.hk(self.a)).status_code, 400)
        r = self.c.patch(u, json={"status": "suspended"}, headers=self.hk(self.a))
        self.assertEqual(r.get_json()["user"]["status"], "suspended")
        self.assertIn((self.b["uid"], None), self.forgotten)
        lg = self.c.post("/auth/login", json={"email": "b@st.neu.edu.vn", "password": PW},
                         environ_base={"REMOTE_ADDR": "10.0.0.5"})
        self.assertEqual((lg.status_code, lg.get_json()["code"]), (403, "suspended"))
        lg = self.c.post("/auth/login", json={"email": "b@st.neu.edu.vn", "password": "sai-xxxxxxxxx"},
                         environ_base={"REMOTE_ADDR": "10.0.0.5"})
        self.assertEqual(lg.get_json()["code"], "bad_credentials")                       # sai mật khẩu: không lộ "bị khóa"
        self.c.patch(u, json={"status": "active"}, headers=self.hk(self.a))
        lg = self.c.post("/auth/login", json={"email": "b@st.neu.edu.vn", "password": PW},
                         environ_base={"REMOTE_ADDR": "10.0.0.5"})
        self.assertEqual(lg.status_code, 200)
        acts = [a["action"] for a in self.svc.store.read_audit()]
        for a in ("set_role", "suspend", "unsuspend"):
            self.assertIn(a, acts)

    def test_self_and_last_admin(self):
        me = f"/admin/users/{self.a['uid']}"
        self.assertEqual(self.c.patch(me, json={"role": "student"}, headers=self.hk(self.a)).get_json()["code"],
                         "self_change")
        self.assertEqual(self.c.patch(me, json={"status": "suspended"}, headers=self.hk(self.a)).get_json()["code"],
                         "self_change")
        # B lên admin, rồi B hạ A được (vẫn còn B); A không còn là admin → mất quyền ngay
        self.c.patch(f"/admin/users/{self.b['uid']}", json={"role": "admin"}, headers=self.hk(self.a))
        tb = self.c.post("/auth/login", json={"email": "b@st.neu.edu.vn", "password": PW},
                         environ_base={"REMOTE_ADDR": "10.0.0.6"}).get_json()["access_token"]
        hb = {"Authorization": f"Bearer {tb}", "X-API-Key": self.KEY}
        self.assertEqual(self.c.patch(me, json={"role": "student"}, headers=hb).status_code, 200)
        self.assertEqual(self.c.get("/admin/users", headers=self.hk(self.a)).status_code, 401)   # token A bị thu hồi
        # B là admin cuối cùng: không ai hạ được (kể cả chính B)
        self.assertEqual(self.c.patch(f"/admin/users/{self.b['uid']}", json={"role": "student"},
                                      headers=hb).get_json()["code"], "self_change")
        with self.assertRaises(Exception) as cm:
            self.svc.admin_update(self.a["uid"], self.b["uid"], role="student")
        self.assertEqual(cm.exception.code, "last_admin")

    def test_bulk(self):
        c = self.user("c@st.neu.edu.vn", ip="10.0.0.3")
        r = self.c.post("/admin/users/bulk", json={"ids": [self.b["uid"], c["uid"], self.a["uid"], "x"],
                                                   "status": "suspended"}, headers=self.hk(self.a)).get_json()
        self.assertEqual(r["updated"], 2)
        self.assertEqual(len(r["skipped"]), 2)                                    # chính mình + id lạ
        self.assertEqual(self.c.post("/admin/users/bulk", json={"ids": []}, headers=self.hk(self.a)).status_code, 400)
