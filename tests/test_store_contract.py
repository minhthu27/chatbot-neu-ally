"""[M4] Hợp đồng chung JsonMemoryStore ↔ MongoMemoryStore: cùng interface, cùng hành vi mà auth_api / api8018 /
memory/auth.py dựa vào. JSON luôn chạy; Mongo chỉ chạy khi MEMORY_TEST_MONGO=1 (cần MONGODB_URI trong .env; dùng DB
RIÊNG `neually_unittest`, xóa các collection khi xong — tài khoản Mongo không có quyền dropDatabase) — tests/run_all.sh không phụ thuộc mạng."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from memory.store import JsonMemoryStore, is_object_id  # noqa: E402
from memory.auth import AuthService, LocalPasswordProvider, change_password, hash_password  # noqa: E402

PUBLIC = ("_id", "email", "display_name", "role", "status", "token_version", "retention_days", "created_at",
          "updated_at", "password_hash", "consent", "profile")


class _Contract:
    def make(self):
        raise NotImplementedError

    def setUp(self):
        self.s = self.make()
        self.a = self.s.create_user("a@st.neu.edu.vn", "scrypt$x", "A")
        self.b = self.s.create_user("b@st.neu.edu.vn", "scrypt$x", "B")

    def test_users(self):
        self.assertTrue(is_object_id(self.a["_id"]))
        self.assertTrue(set(PUBLIC) <= set(self.a))
        self.assertIsNone(self.s.create_user(" A@ST.neu.edu.vn", "h"))                 # unique, lowercase
        self.assertEqual(self.s.find_user_by_email("A@st.NEU.edu.vn ")["_id"], self.a["_id"])
        u = self.s.update_user(self.a["_id"], display_name="A2", role="teacher")
        self.assertEqual((u["display_name"], u["role"]), ("A2", "teacher"))
        self.assertEqual(self.s.get_user(self.a["_id"])["display_name"], "A2")
        self.assertEqual(self.s.bump_token_version(self.a["_id"])["token_version"], 1)
        self.assertEqual(self.s.get_user(self.a["_id"])["token_version"], 1)
        self.assertEqual(self.s.count_users(), 2)
        self.assertEqual({u["email"] for u in self.s.list_users()}, {"a@st.neu.edu.vn", "b@st.neu.edu.vn"})
        self.assertIsNone(self.s.get_user("0" * 24))
        self.assertIsNone(self.s.update_user("0" * 24, x=1))
        self.assertNotIn("_ttl", self.s.get_user(self.a["_id"]))

    def test_refresh(self):
        j = self.s.add_refresh(self.a["_id"], "h1", "fam", 3600, 0, "ua")
        r = self.s.find_refresh_by_hash("h1")
        self.assertEqual((r["_id"], r["user_id"], r["family_id"], r["tv"]), (j, self.a["_id"], "fam", 0))
        self.assertGreater(r["expires_at"], time.time())
        self.assertTrue(self.s.mark_refresh_replaced(j, "new"))
        self.assertFalse(self.s.mark_refresh_replaced(j, "new2"))                       # đua: chỉ 1 lần thắng
        self.s.add_refresh(self.a["_id"], "h2", "fam", 3600, 0)
        self.s.add_refresh(self.a["_id"], "h3", "fam2", 3600, 0)
        self.assertEqual(self.s.revoke_refresh_family("fam"), 1)
        self.assertEqual(self.s.revoke_refresh_user(self.a["_id"]), 1)
        self.assertIsNotNone(self.s.find_refresh_by_hash("h3")["revoked_at"])
        self.assertIsNone(self.s.find_refresh_by_hash("nope"))

    def test_audit(self):
        self.s.audit(f"user:{self.a['_id']}", "login", ip_hash="ab")
        self.s.audit("admin", "set_role", target=self.b["_id"], reason="x")
        acts = [a["action"] for a in self.s.read_audit()]
        self.assertEqual(acts[-2:], ["login", "set_role"])
        self.assertTrue(all("_ttl" not in a and "_id" not in a for a in self.s.read_audit()))

    def test_sessions_and_turns(self):
        A, B = self.a["_id"], self.b["_id"]
        sa = self.s.ensure_session(A, None, "Điểm chuẩn CNTT 2025")
        self.assertTrue(is_object_id(sa["_id"]))
        self.assertEqual(self.s.ensure_session(A, sa["_id"])["_id"], sa["_id"])
        self.assertIsNone(self.s.get_session(B, sa["_id"]))                              # IDOR
        sb = self.s.ensure_session(B, sa["_id"], "x")
        self.assertNotEqual(sb["_id"], sa["_id"])
        self.assertTrue(self.s.session_owner_other(B, sa["_id"]))
        self.assertFalse(self.s.session_owner_other(A, sa["_id"]))
        st = {"focus": {"table": "nganh", "pk": "7480201"}}
        for _ in range(2):                                                              # idempotent
            self.assertTrue(self.s.append_turn(A, sa["_id"], "t1", {"content": "q1"}, {"content": "a1", "path": "table"},
                                               st))
        self.assertFalse(self.s.append_turn(B, sa["_id"], "t9", {"content": "x"}, {"content": "y"}))   # không phải phiên của B
        self.s.append_turn(A, sa["_id"], "t2", {"content": "q2", "resolved_question": "Q2 đủ"}, {"content": "a2"})
        ms = self.s.list_messages(A, sa["_id"])
        self.assertEqual([m["role"] for m in ms], ["user", "assistant", "user", "assistant"])
        self.assertEqual([m["_id"] for m in ms], ["t1:u", "t1:a", "t2:u", "t2:a"])
        self.assertEqual(ms[2]["resolved_question"], "Q2 đủ")
        self.assertEqual(self.s.list_messages(B, sa["_id"]), [])
        g = self.s.get_session(A, sa["_id"])
        self.assertEqual((g["message_count"], g["state"]), (4, st))
        self.assertTrue(self.s.set_feedback(A, "t1:a", -1, "sai"))
        self.assertFalse(self.s.set_feedback(B, "t1:a", -1, "x"))
        self.assertFalse(self.s.set_feedback(A, "t1:u", -1, "x"))                       # chỉ tin trả lời
        self.assertEqual(self.s.list_messages(A, sa["_id"])[1]["feedback_value"], -1)
        self.assertTrue(self.s.rename_session(A, sa["_id"], "  Tên mới  "))
        self.assertFalse(self.s.rename_session(B, sa["_id"], "x"))
        ls = self.s.list_sessions(A)
        self.assertEqual(ls[0]["title"], "Tên mới")
        ex = self.s.export_user(A, lambda u: {"email": u["email"]})
        self.assertEqual(ex["account"], {"email": "a@st.neu.edu.vn"})
        self.assertEqual(len(ex["conversations"][0]["messages"]), 4)
        self.assertTrue(self.s.delete_session(A, sa["_id"]))
        self.assertFalse(self.s.delete_session(A, sa["_id"]))
        self.assertEqual(self.s.list_messages(A, sa["_id"]), [])
        self.assertFalse(self.s.append_turn(A, sa["_id"], "t3", {"content": "q"}, {"content": "a"}))  # không tái tạo

    def test_reopen_sees_persisted(self):
        A = self.a["_id"]
        sa = self.s.ensure_session(A, None, "x")
        self.s.append_turn(A, sa["_id"], "t1", {"content": "q"}, {"content": "a"}, {"k": 1})
        s2 = self.reopen()
        self.assertEqual(s2.get_session(A, sa["_id"])["state"], {"k": 1})
        self.assertEqual(len(s2.list_messages(A, sa["_id"])), 2)

    def test_delete_all_and_user(self):
        A = self.a["_id"]
        for i in range(2):
            s = self.s.ensure_session(A, None, f"s{i}")
            self.s.append_turn(A, s["_id"], f"t{i}", {"content": "q"}, {"content": "a"})
        self.assertEqual(self.s.delete_all_conv(A), 2)
        self.assertEqual(self.s.list_sessions(A), [])
        s = self.s.ensure_session(A, None, "x")
        self.s.append_turn(A, s["_id"], "tz", {"content": "q"}, {"content": "a"})
        self.s.add_refresh(A, "hz", "fz", 3600, 0)
        self.assertTrue(self.s.delete_user(A))
        self.assertIsNone(self.s.get_user(A))
        self.assertIsNone(self.s.find_refresh_by_hash("hz"))
        self.assertFalse(self.s.delete_user(A))
        self.assertIsNotNone(self.s.get_user(self.b["_id"]))

    def test_purge_expired(self):
        A = self.a["_id"]
        s = self.s.ensure_session(A, None, "x")
        self.s.append_turn(A, s["_id"], "t1", {"content": "q"}, {"content": "a"})
        self.s.update_user(A, retention_days=-1)
        self.s.get_user(A)
        s2 = self.s.ensure_session(A, None, "old")
        self.s.append_turn(A, s2["_id"], "t2", {"content": "q"}, {"content": "a"})      # hết hạn ngay
        self.s.add_refresh(A, "hx", "fx", -10, 0)
        out = self.s.purge_expired()
        self.assertGreaterEqual(out["sessions"], 1)
        self.assertGreaterEqual(out["refresh"], 1)
        self.assertIsNone(self.s.get_session(A, s2["_id"]))
        self.assertIsNotNone(self.s.get_session(A, s["_id"]))

    def test_change_password_and_admin_lock_path(self):
        """memory/auth.py dùng store._lock + update_user/revoke_refresh_user — chạy được trên cả 2 kho."""
        svc = AuthService(self.s, "k" * 40, lambda: {})
        prov = LocalPasswordProvider(svc)
        self.s.update_user(self.a["_id"], password_hash=hash_password("matkhau-cu-123"))
        pair = change_password(prov, self.a["_id"], "matkhau-cu-123", "matkhau-moi-456")
        self.assertIn("access_token", pair)
        self.assertEqual(self.s.get_user(self.a["_id"])["token_version"], 1)
        self.s.update_user(self.b["_id"], role="admin")
        svc.admin_update(self.b["_id"], self.a["_id"], role="teacher")
        self.assertEqual(self.s.get_user(self.a["_id"])["role"], "teacher")

    def test_concurrent_turns(self):
        A = self.a["_id"]
        s = self.s.ensure_session(A, None, "x")
        errs = []

        def run(i):
            try:
                self.s.append_turn(A, s["_id"], f"c{i}", {"content": f"q{i}"}, {"content": "a"})
            except Exception as e:      # pragma: no cover
                errs.append(e)
        ts = [threading.Thread(target=run, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errs, [])
        self.assertEqual(len(self.s.list_messages(A, s["_id"])), 16)
        self.assertEqual(self.s.get_session(A, s["_id"])["message_count"], 16)


class TestJsonContract(_Contract, unittest.TestCase):
    def make(self):
        self.tmp = tempfile.TemporaryDirectory()
        return JsonMemoryStore(self.tmp.name)

    def reopen(self):
        return JsonMemoryStore(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


@unittest.skipUnless(os.getenv("MEMORY_TEST_MONGO") == "1", "đặt MEMORY_TEST_MONGO=1 để chạy với Mongo thật")
class TestMongoContract(_Contract, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from memory.mongo_store import mongo_client
        cls.client = mongo_client()
        cls.dbname = "neually_unittest"

    @classmethod
    def tearDownClass(cls):
        db = cls.client[cls.dbname]
        for c in db.list_collection_names():
            db[c].drop()

    def make(self):
        from memory.mongo_store import MongoMemoryStore
        for c in self.client[self.dbname].list_collection_names():
            self.client[self.dbname][c].delete_many({})
        return MongoMemoryStore(None, client=self.client, db_name=self.dbname)

    def reopen(self):
        from memory.mongo_store import MongoMemoryStore
        return MongoMemoryStore(None, client=self.client, db_name=self.dbname, create_indexes=False)

    def test_user_cache_stale_while_revalidate(self):
        """Thay đổi từ tiến trình khác: request đầu sau ≥ TTL vẫn trả bản cache NGAY (không chờ DB), nạp lại nền."""
        A = self.a["_id"]
        self.s._user_ttl = 0.2
        self.s.get_user(A)
        other = self.reopen()
        other.update_user(A, role="teacher")                 # "script" ở tiến trình khác
        time.sleep(0.3)
        t = time.perf_counter()
        self.assertEqual(self.s.get_user(A)["role"], "student")           # bản cache, không chờ
        self.assertLess((time.perf_counter() - t) * 1000, 5)
        for _ in range(50):
            time.sleep(0.1)
            if self.s.get_user(A)["role"] == "teacher":
                break
        self.assertEqual(self.s.get_user(A)["role"], "teacher")


if __name__ == "__main__":
    unittest.main()
