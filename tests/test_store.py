"""[M2] JsonMemoryStore + BackgroundWriter: ghi nguyên tử, idempotent theo turn_id, cách ly theo user, hạn lưu,
bộ ghi nền không chặn và không ném lỗi ra ngoài. Không gọi LLM, không import api8018."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from memory.store import JsonMemoryStore, is_object_id, new_object_id, read_conv  # noqa: E402
from memory.writer import BackgroundWriter  # noqa: E402


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = JsonMemoryStore(self.tmp.name)
        self.a = self.s.create_user("a@st.neu.edu.vn", "scrypt$x", "A")
        self.b = self.s.create_user("b@st.neu.edu.vn", "scrypt$x", "B")

    def tearDown(self):
        self.tmp.cleanup()

    def test_object_id(self):
        self.assertTrue(is_object_id(new_object_id()))
        self.assertFalse(is_object_id("../../etc/passwd"))
        self.assertTrue(is_object_id(self.a["_id"]))

    def test_email_unique_lowercase(self):
        self.assertIsNone(self.s.create_user("A@ST.neu.edu.vn ", "h"))
        self.assertEqual(self.s.find_user_by_email(" A@st.NEU.edu.vn")["_id"], self.a["_id"])

    def test_users_persist_atomic(self):
        s2 = JsonMemoryStore(self.tmp.name)
        self.assertEqual(s2.find_user_by_email("b@st.neu.edu.vn")["_id"], self.b["_id"])
        self.assertFalse(any(".tmp." in p.name for p in Path(self.tmp.name).iterdir()))

    def test_external_user_write_not_lost(self):
        """Script tạo tài khoản (tiến trình khác) ghi users.json → store đang chạy nạp lại, không đè mất."""
        other = JsonMemoryStore(self.tmp.name)
        time.sleep(0.01)
        other.create_user("c@st.neu.edu.vn", "h")
        self.s.update_user(self.a["_id"], display_name="A2")
        s3 = JsonMemoryStore(self.tmp.name)
        self.assertIsNotNone(s3.find_user_by_email("c@st.neu.edu.vn"))
        self.assertEqual(s3.get_user(self.a["_id"])["display_name"], "A2")

    def test_session_isolation(self):
        sa = self.s.ensure_session(self.a["_id"], None, "Điểm chuẩn ngành Ngôn ngữ Anh 2025")
        self.assertIsNotNone(self.s.get_session(self.a["_id"], sa["_id"]))
        self.assertIsNone(self.s.get_session(self.b["_id"], sa["_id"]))          # IDOR
        sb = self.s.ensure_session(self.b["_id"], sa["_id"], "x")                 # gắn id của người khác
        self.assertNotEqual(sb["_id"], sa["_id"])
        self.assertTrue(self.s.session_owner_other(self.b["_id"], sa["_id"]))
        self.assertIsNone(self.s.get_session(self.a["_id"], "not-an-id"))

    def test_append_turn_idempotent(self):
        sa = self.s.ensure_session(self.a["_id"], None, "q1")
        for _ in range(3):
            self.assertTrue(self.s.append_turn(self.a["_id"], sa["_id"], "t1", {"content": "q1"},
                                               {"content": "a1"}, {"focus": None, "turn": 1}))
        ms = self.s.list_messages(self.a["_id"], sa["_id"])
        self.assertEqual([m["role"] for m in ms], ["user", "assistant"])
        self.assertEqual(self.s.get_session(self.a["_id"], sa["_id"])["message_count"], 2)
        # turn của user khác vào phiên này bị từ chối
        self.assertFalse(self.s.append_turn(self.b["_id"], sa["_id"], "t2", {"content": "x"}, {"content": "y"}))
        # nạp lại từ đĩa
        s2 = JsonMemoryStore(self.tmp.name)
        self.assertEqual(len(s2.list_messages(self.a["_id"], sa["_id"])), 2)
        self.assertEqual(s2.get_session(self.a["_id"], sa["_id"])["state"]["turn"], 1)

    def test_list_delete(self):
        s1 = self.s.ensure_session(self.a["_id"], None, "q1")
        self.s.append_turn(self.a["_id"], s1["_id"], "t1", {"content": "q1"}, {"content": "a1"})
        time.sleep(0.01)
        s2 = self.s.ensure_session(self.a["_id"], None, "q2")
        self.s.append_turn(self.a["_id"], s2["_id"], "t2", {"content": "q2"}, {"content": "a2"})
        self.assertEqual([x["_id"] for x in self.s.list_sessions(self.a["_id"])], [s2["_id"], s1["_id"]])
        self.assertEqual(self.s.list_sessions(self.b["_id"]), [])
        self.assertFalse(self.s.delete_session(self.b["_id"], s1["_id"]))         # không xóa được của người khác
        self.assertTrue(self.s.delete_session(self.a["_id"], s1["_id"]))
        self.assertEqual(self.s.list_messages(self.a["_id"], s1["_id"]), [])
        self.assertEqual(self.s.delete_all_conv(self.a["_id"]), 1)

    def test_purge_expired(self):
        sa = self.s.ensure_session(self.a["_id"], None, "q")
        self.s.append_turn(self.a["_id"], sa["_id"], "t1", {"content": "q"}, {"content": "a"})
        c = self.s._conv[self.a["_id"]]
        c["sessions"][sa["_id"]]["expires_at"] = 1
        for m in c["messages"].values():
            m["expires_at"] = 1
        self.s.add_refresh(self.a["_id"], "h" * 64, "fam", -1, 0)
        out = self.s.purge_expired()
        self.assertEqual((out["sessions"], out["messages"], out["refresh"]), (1, 2, 1))
        self.assertIsNone(self.s.find_refresh_by_hash("h" * 64))

    def test_audit_no_secrets(self):
        self.s.audit("user:x", "login", ip_hash="abc")
        a = self.s.read_audit()
        self.assertEqual(a[-1]["action"], "login")
        raw = (Path(self.tmp.name) / "audit.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("@", raw)

    def test_concurrent_turns(self):
        sids = {u: self.s.ensure_session(u, None, "q")["_id"] for u in (self.a["_id"], self.b["_id"])}

        def work(u, k):
            for i in range(20):
                self.s.append_turn(u, sids[u], f"{u}-{k}-{i}", {"content": f"{u}"}, {"content": "a"})
        ts = [threading.Thread(target=work, args=(u, k)) for u in sids for k in range(3)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        for u, sid in sids.items():
            ms = self.s.list_messages(u, sid)
            self.assertEqual(len(ms), 120)
            self.assertTrue(all(m["user_id"] == u for m in ms))
        disk = read_conv(Path(self.tmp.name) / "conv", self.a["_id"])
        self.assertEqual(len(disk["messages"]), 120)


class TestM3Storage(unittest.TestCase):
    """[M3] Tin nhắn nối thêm (JSONL), ghi đĩa ngoài khóa chung, chuyển dạng cũ M2."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = JsonMemoryStore(self.tmp.name)
        self.u = self.s.create_user("a@st.neu.edu.vn", "h")["_id"]
        self.sid = self.s.ensure_session(self.u, None, "q")["_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_only(self):
        mp = Path(self.tmp.name) / "conv" / f"{self.u}.messages.jsonl"
        self.s.append_turn(self.u, self.sid, "t1", {"content": "q1"}, {"content": "a1"})
        n1 = mp.stat().st_size
        self.s.append_turn(self.u, self.sid, "t2", {"content": "q2"}, {"content": "a2"})
        self.assertEqual(len(mp.read_text(encoding="utf-8").splitlines()), 4)
        self.assertGreater(mp.stat().st_size, n1)
        self.s.append_turn(self.u, self.sid, "t2", {"content": "q2"}, {"content": "a2"})      # gửi lại: không thêm
        self.assertEqual(len(mp.read_text(encoding="utf-8").splitlines()), 4)

    def test_feedback_latest_wins_and_orphans_dropped(self):
        self.s.append_turn(self.u, self.sid, "t1", {"content": "q1"}, {"content": "a1"})
        self.assertTrue(self.s.set_feedback(self.u, "t1:a", -1, "sai"))
        s2 = self.s.ensure_session(self.u, None, "x")["_id"]
        self.s.append_turn(self.u, s2, "t9", {"content": "q"}, {"content": "a"})
        self.s.delete_session(self.u, s2)
        d = read_conv(Path(self.tmp.name) / "conv", self.u)
        self.assertEqual(d["messages"]["t1:a"]["feedback_value"], -1)
        self.assertNotIn("t9:u", d["messages"])
        # dòng dở dang cuối file (máy tắt giữa chừng) bị bỏ qua
        with open(Path(self.tmp.name) / "conv" / f"{self.u}.messages.jsonl", "a", encoding="utf-8") as f:
            f.write('{"_id": "t1:u", "sess')
        self.assertEqual(len(JsonMemoryStore(self.tmp.name).list_messages(self.u, self.sid)), 2)

    def test_legacy_migration(self):
        legacy = {"sessions": {self.sid: self.s.get_session(self.u, self.sid)},
                  "messages": {"old:u": {"_id": "old:u", "session_id": self.sid, "user_id": self.u, "role": "user",
                                         "content": "cũ", "created_ts": 1, "expires_at": time.time() + 999}}}
        conv = Path(self.tmp.name) / "conv"
        (conv / f"{self.u}.json").write_text(json.dumps(legacy), encoding="utf-8")
        s2 = JsonMemoryStore(self.tmp.name)
        self.assertEqual([m["content"] for m in s2.list_messages(self.u, self.sid)], ["cũ"])
        self.assertFalse((conv / f"{self.u}.json").exists())
        self.assertTrue((conv / f"{self.u}.sessions.json").exists())
        self.assertEqual(len(read_conv(conv, self.u)["messages"]), 1)

    def test_io_outside_global_lock(self):
        """Ghi đĩa chậm của người A không chặn thao tác RAM (ensure_session) — kể cả của chính A."""
        ev, started = threading.Event(), threading.Event()
        orig = self.s._job_append

        def slow(uid, msgs):
            j = orig(uid, msgs)

            def run():
                started.set()
                ev.wait(2)
                j()
            return run
        self.s._job_append = slow
        t = threading.Thread(target=self.s.append_turn, args=(self.u, self.sid, "t1", {"content": "q"},
                                                              {"content": "a"}))
        t.start()
        started.wait(2)
        t0 = time.time()
        self.s.ensure_session(self.u, self.sid, "q")
        self.s.ensure_session(self.u, None, "khác")
        self.assertLess(time.time() - t0, 0.1)
        ev.set()
        t.join()
        self.assertEqual(len(read_conv(Path(self.tmp.name) / "conv", self.u)["messages"]), 2)


class TestWriter(unittest.TestCase):
    def test_runs_and_dedups(self):
        w = BackgroundWriter(retries=(0.01,))
        out = []
        ev = threading.Event()
        w.submit("k0", lambda: ev.wait(2))
        self.assertTrue(w.submit("k1", lambda: out.append(1)))
        self.assertFalse(w.submit("k1", lambda: out.append(2)))      # trùng khóa đang chờ
        ev.set()
        self.assertTrue(w.flush(3))
        self.assertEqual(out, [1])

    def test_failure_does_not_raise(self):
        w = BackgroundWriter(retries=(0.01, 0.01))
        n = {"c": 0}

        def bad():
            n["c"] += 1
            raise OSError("đĩa đầy")
        w.submit("x", bad)
        self.assertTrue(w.flush(3))
        self.assertEqual(n["c"], 3)
        self.assertEqual(w.stats["failed"], 1)

    def test_full_queue_drops(self):
        w = BackgroundWriter(maxsize=1)
        ev = threading.Event()
        w.submit("a", lambda: ev.wait(2))
        time.sleep(0.05)
        w.submit("b", lambda: None)
        t0 = time.time()
        self.assertFalse(w.submit("c", lambda: None))
        self.assertLess(time.time() - t0, 0.05)                         # không chặn
        self.assertEqual(w.stats["dropped_full"], 1)
        ev.set()
        w.flush(3)


if __name__ == "__main__":
    unittest.main()
