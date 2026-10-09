"""[M2] JsonMemoryStore — lưu tài khoản / phiên / tin nhắn / refresh token / audit bằng file JSON (M4 Mongo hoãn).

Schema theo docs/MEM_bao_cao_thiet_ke_20261006.md mục 6.1 (tên trường giữ nguyên để chuyển Mongo 1-1).
Bố cục trong MEMORY_DATA_DIR (bản thử: data/memory_test/, production: data/memory_prod/):
  users.json              {user_id: user}                     — ghi đồng bộ (đường đăng nhập, không phải /ask)
  refresh_tokens.json     {jti: refresh}                      — chỉ lưu BĂM sha256 của token
  audit.jsonl             mỗi dòng 1 sự kiện (không email / mật khẩu / token; IP chỉ lưu băm)
  conv/<user_id>.sessions.json   {sid: session} (kèm trạng thái slot) — file nhỏ, ghi nguyên tử
  conv/<user_id>.messages.jsonl  mỗi dòng 1 bản ghi tin nhắn; NỐI THÊM mỗi lượt (O(1), không ghi lại cả lịch sử);
                                 cùng _id → bản có "_v" lớn nhất thắng (phản hồi 👎 = nối bản ghi mới); xóa phiên → ghi lại
                                 file (hiếm). Khi nạp: bỏ tin của phiên không còn tồn tại.
  (dữ liệu dạng cũ M2 conv/<user_id>.json tự chuyển sang dạng mới lần nạp đầu)
[M3] Khóa chung CHỈ bao thao tác RAM (µs); ghi đĩa chạy NGOÀI khóa chung, theo "vé" thứ tự từng người (ghi đúng thứ tự
thay đổi, không chặn /ask của người khác hay của chính người đó). Đường /ask chỉ đụng RAM (ensure_session); lượt hỏi–đáp
do bộ ghi nền (memory/writer.py) gọi append_turn.
Ngày giờ lưu dạng ISO UTC; hạn (expires_at) lưu epoch giây để so sánh nhanh.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from json_store import atomic_write_json, read_json_safe

_DAY = 86400


def now_iso(ts: float = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).isoformat()


def new_object_id() -> str:
    """24 hex giống ObjectId (4 byte thời gian + 8 byte ngẫu nhiên) — để chuyển Mongo không đổi id."""
    return f"{int(time.time()):08x}" + secrets.token_hex(8)


def is_object_id(s) -> bool:
    return isinstance(s, str) and len(s) == 24 and all(c in "0123456789abcdef" for c in s)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _msg_v():
    return time.time_ns()


def read_conv(conv_dir, user_id: str) -> dict:
    """Đọc hội thoại 1 người từ đĩa (CHỈ ĐỌC — dùng chung cho store và memory/stats.py)."""
    conv_dir = Path(conv_dir)
    sp, mp, old = (conv_dir / f"{user_id}.sessions.json", conv_dir / f"{user_id}.messages.jsonl",
                   conv_dir / f"{user_id}.json")
    if not sp.exists() and not mp.exists() and old.exists():          # dạng cũ (M2)
        c = read_json_safe(old, lambda: {"sessions": {}, "messages": {}})
        return {"sessions": c.get("sessions") or {}, "messages": c.get("messages") or {}, "legacy": True}
    sessions = read_json_safe(sp, dict) if sp.exists() else {}
    msgs: dict = {}
    if mp.exists():
        with open(mp, encoding="utf-8") as f:
            for line in f:
                try:
                    m = json.loads(line)
                except ValueError:
                    continue                      # dòng dở dang khi máy tắt giữa chừng
                cur = msgs.get(m.get("_id"))
                if cur is None or m.get("_v", 0) >= cur.get("_v", 0):
                    msgs[m["_id"]] = m
    msgs = {k: m for k, m in msgs.items() if m.get("session_id") in sessions}
    return {"sessions": sessions, "messages": msgs}


def list_conv_users(conv_dir) -> list:
    out = set()
    for p in Path(conv_dir).glob("*"):
        uid = p.name.split(".", 1)[0]
        if is_object_id(uid):
            out.add(uid)
    return sorted(out)


class JsonMemoryStore:
    def __init__(self, data_dir, retention_days: int = 180, audit_retention_days: int = 180):
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "conv").mkdir(exist_ok=True)
        try:
            os.chmod(self.dir, 0o700)
        except OSError:
            pass
        self.retention_days = int(retention_days)
        self.audit_retention_days = int(audit_retention_days)
        self._lock = threading.RLock()
        self._users_mtime = None
        self._load_users()
        self._refresh: dict = read_json_safe(self.dir / "refresh_tokens.json", dict)
        self._rt_hash_idx = {r["token_hash"]: jti for jti, r in self._refresh.items()}
        self._conv: dict = {}          # user_id -> {"sessions":{}, "messages":{}} (nạp lười)
        self._io: dict = {}            # user_id -> {"cv", "next", "serving"} — vé ghi đĩa theo thứ tự

    # ---------------- users ----------------
    def _users_file_mtime(self):
        try:
            return os.stat(self.dir / "users.json").st_mtime_ns
        except FileNotFoundError:
            return None

    def _load_users(self):
        self._users: dict = read_json_safe(self.dir / "users.json", dict)
        self._email_idx = {u["email"]: uid for uid, u in self._users.items() if u.get("email")}
        self._users_mtime = self._users_file_mtime()

    def _sync_users(self):
        """users.json bị tiến trình khác ghi (vd scripts/mem_create_test_user.py khi 8923 đang chạy) → nạp lại,
        để lần ghi sau không đè mất tài khoản vừa tạo. Gọi khi ĐANG giữ lock."""
        if self._users_file_mtime() != self._users_mtime:
            self._load_users()

    def _save_users(self):
        atomic_write_json(self.dir / "users.json", self._users)
        self._users_mtime = self._users_file_mtime()

    def get_user(self, user_id: str):
        with self._lock:
            self._sync_users()
            u = self._users.get(user_id)
            return copy.deepcopy(u) if u else None

    def find_user_by_email(self, email: str):
        with self._lock:
            self._sync_users()
            uid = self._email_idx.get((email or "").strip().lower())
            return copy.deepcopy(self._users[uid]) if uid else None

    def create_user(self, email: str, password_hash: str, display_name: str = "", role: str = "student",
                    consent: dict = None, auth_provider: str = "local"):
        """None nếu email đã tồn tại."""
        email = email.strip().lower()
        with self._lock:
            self._sync_users()
            if email in self._email_idx:
                return None
            uid = new_object_id()
            ts = now_iso()
            u = {"_id": uid, "email": email, "email_verified": False, "display_name": display_name or "",
                 "password_hash": password_hash, "auth_provider": auth_provider, "external_id": None,
                 "role": role, "status": "active", "token_version": 0, "failed_logins": 0,
                 "failed_first_at": None, "locked_until": None, "consent": consent or {},
                 "retention_days": self.retention_days, "profile": {}, "neuai_user_id": None,
                 "created_at": ts, "updated_at": ts, "last_login_at": None}
            self._users[uid] = u
            self._email_idx[email] = uid
            self._save_users()
            return copy.deepcopy(u)

    def update_user(self, user_id: str, **fields):
        with self._lock:
            self._sync_users()
            u = self._users.get(user_id)
            if not u:
                return None
            u.update(fields)
            u["updated_at"] = now_iso()
            self._save_users()
            return copy.deepcopy(u)

    def bump_token_version(self, user_id: str):
        with self._lock:
            u = self._users.get(user_id)
            if not u:
                return None
            return self.update_user(user_id, token_version=int(u.get("token_version") or 0) + 1)

    def list_users(self) -> list:
        with self._lock:
            self._sync_users()
            return copy.deepcopy(list(self._users.values()))

    def count_users(self) -> int:
        with self._lock:
            self._sync_users()
            return len(self._users)

    # ---------------- refresh tokens ----------------
    def _save_refresh(self):
        atomic_write_json(self.dir / "refresh_tokens.json", self._refresh)

    def add_refresh(self, user_id: str, token_hash: str, family_id: str, ttl_s: float, tv: int, ua_hash: str = ""):
        jti = secrets.token_hex(16)
        now = time.time()
        with self._lock:
            self._refresh[jti] = {"_id": jti, "user_id": user_id, "family_id": family_id, "token_hash": token_hash,
                                  "tv": tv, "created_at": now_iso(now), "expires_at": now + ttl_s,
                                  "revoked_at": None, "replaced_by": None, "ua_hash": ua_hash}
            self._rt_hash_idx[token_hash] = jti
            self._save_refresh()
        return jti

    def find_refresh_by_hash(self, token_hash: str):
        with self._lock:
            jti = self._rt_hash_idx.get(token_hash)
            return copy.deepcopy(self._refresh[jti]) if jti else None

    def mark_refresh_replaced(self, jti: str, new_jti: str) -> bool:
        """Đánh dấu token đã dùng (xoay vòng). False nếu token đã bị dùng / thu hồi trước đó (đua 2 request)."""
        with self._lock:
            r = self._refresh.get(jti)
            if not r or r["revoked_at"] or r["replaced_by"]:
                return False
            r["replaced_by"] = new_jti
            r["revoked_at"] = now_iso()
            self._save_refresh()
            return True

    def revoke_refresh_family(self, family_id: str) -> int:
        n = 0
        with self._lock:
            for r in self._refresh.values():
                if r["family_id"] == family_id and not r["revoked_at"]:
                    r["revoked_at"] = now_iso()
                    n += 1
            self._save_refresh()
        return n

    def revoke_refresh_user(self, user_id: str) -> int:
        n = 0
        with self._lock:
            for r in self._refresh.values():
                if r["user_id"] == user_id and not r["revoked_at"]:
                    r["revoked_at"] = now_iso()
                    n += 1
            self._save_refresh()
        return n

    # ---------------- audit ----------------
    def audit(self, actor: str, action: str, target: str = "", reason: str = "", ip_hash: str = ""):
        rec = {"at": now_iso(), "ts": time.time(), "actor": actor, "action": action, "target": target,
               "reason": reason, "ip_hash": ip_hash}
        with self._lock:
            with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def read_audit(self) -> list:
        p = self.dir / "audit.jsonl"
        out = []
        with self._lock:
            if p.exists():
                for line in p.read_text(encoding="utf-8").splitlines():
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    # ---------------- conversations ----------------
    def _conv_path(self, user_id: str, kind: str = "sessions") -> Path:
        if not is_object_id(user_id):          # chặn ../ trong tên file
            raise ValueError("user_id không hợp lệ")
        return self.dir / "conv" / (f"{user_id}.sessions.json" if kind == "sessions" else
                                    f"{user_id}.messages.jsonl" if kind == "messages" else f"{user_id}.json")

    def _conv_of(self, user_id: str) -> dict:
        """Gọi khi ĐANG giữ khóa chung."""
        c = self._conv.get(user_id)
        if c is None:
            self._conv_path(user_id)            # kiểm user_id
            c = read_conv(self.dir / "conv", user_id)
            legacy = c.pop("legacy", False)
            self._conv[user_id] = c
            if legacy:                          # chuyển dạng cũ → mới (1 lần)
                self._io_now(user_id, self._job_full(user_id),
                             after=lambda: self._conv_path(user_id, "legacy").unlink(missing_ok=True))
        return c

    # ---- ghi đĩa ngoài khóa chung, đúng thứ tự từng người ----
    def _ticket(self, user_id: str):
        st = self._io.get(user_id)
        if st is None:
            st = self._io[user_id] = {"cv": threading.Condition(), "next": 0, "serving": 0}
        t = st["next"]
        st["next"] += 1
        return st, t

    @staticmethod
    def _io_run(st, t, fn):
        with st["cv"]:
            while st["serving"] != t:
                st["cv"].wait()
        try:
            fn()
        finally:
            with st["cv"]:
                st["serving"] += 1
                st["cv"].notify_all()

    def _io_now(self, user_id: str, fn, after=None):
        """Dùng khi đang giữ khóa chung mà cần ghi ngay (hiếm: chuyển dạng cũ)."""
        st, t = self._ticket(user_id)
        self._io_run(st, t, lambda: (fn(), after and after()))

    @staticmethod
    def _write_text_atomic(path: Path, text: str):
        tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def _job_sessions(self, user_id: str):
        text = json.dumps(self._conv_of(user_id)["sessions"], ensure_ascii=False)      # nhỏ: chỉ danh sách phiên
        path = self._conv_path(user_id, "sessions")
        return lambda: self._write_text_atomic(path, text)

    def _job_append(self, user_id: str, msgs: list):
        lines = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs)
        path = self._conv_path(user_id, "messages")

        def run():
            with open(path, "a", encoding="utf-8") as f:
                f.write(lines)
                f.flush()
                os.fsync(f.fileno())
        return run

    def _job_rewrite_messages(self, user_id: str):
        text = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in self._conv_of(user_id)["messages"].values())
        path = self._conv_path(user_id, "messages")
        return lambda: self._write_text_atomic(path, text)

    def _job_full(self, user_id: str):
        a, b = self._job_sessions(user_id), self._job_rewrite_messages(user_id)
        return lambda: (b(), a())

    def _submit_io(self, user_id: str, *jobs):
        """Gọi khi ĐANG giữ khóa chung: lấy vé. Trả hàm chạy I/O — người gọi chạy SAU khi nhả khóa chung."""
        st, t = self._ticket(user_id)

        def run():
            self._io_run(st, t, lambda: [j() for j in jobs])
        return run

    def persist_conv(self, user_id: str):
        with self._lock:
            run = self._submit_io(user_id, self._job_full(user_id))
        run()

    def _expires(self, user_id: str, now: float) -> float:
        u = self._users.get(user_id) or {}
        return now + int(u.get("retention_days") or self.retention_days) * _DAY

    def get_session(self, user_id: str, session_id: str):
        """Phiên CỦA user này (None nếu không có / của người khác / hết hạn) — chỉ RAM."""
        if not isinstance(session_id, str) or not is_object_id(session_id):
            return None
        with self._lock:
            s = self._conv_of(user_id)["sessions"].get(session_id)
            if not s or s["user_id"] != user_id or s.get("expires_at", 0) < time.time():
                return None
            return copy.deepcopy(s)

    def session_owner_other(self, user_id: str, session_id: str) -> bool:
        """session_id có phải của NGƯỜI KHÁC không (chỉ để audit IDOR; không trả ra API)."""
        with self._lock:
            for uid, c in self._conv.items():
                if uid != user_id and session_id in c["sessions"]:
                    return True
        return False

    def ensure_session(self, user_id: str, session_id: str = None, title: str = "") -> dict:
        """Phiên hiện có của user, hoặc tạo phiên MỚI (id do server sinh) — chỉ RAM, file lưu ở lượt ghi nền."""
        with self._lock:
            s = self.get_session(user_id, session_id) if session_id else None
            if s:
                return s
            now = time.time()
            sid = new_object_id()
            s = {"_id": sid, "user_id": user_id, "title": (title or "").strip()[:60], "chat_kind": "rag",
                 "state": None, "message_count": 0, "created_at": now_iso(now), "updated_at": now_iso(now),
                 "updated_ts": now, "expires_at": self._expires(user_id, now), "neuai_session_id": None}
            self._conv_of(user_id)["sessions"][sid] = s
            return copy.deepcopy(s)

    def append_turn(self, user_id: str, session_id: str, turn_id: str, user_msg: dict, assistant_msg: dict,
                    state: dict = None):
        """Ghi 1 lượt hỏi–đáp (idempotent theo turn_id: gửi lại không nhân đôi): RAM dưới khóa, đĩa (nối 2 dòng +
        file phiên nhỏ) ngoài khóa."""
        with self._lock:
            c = self._conv_of(user_id)
            s = c["sessions"].get(session_id)
            if not s or s["user_id"] != user_id:
                return False
            now = time.time()
            exp = self._expires(user_id, now)
            new = []
            for suffix, role, msg in ((":u", "user", user_msg), (":a", "assistant", assistant_msg)):
                mid = f"{turn_id}{suffix}"
                if mid in c["messages"]:
                    continue
                m = {"_id": mid, "session_id": session_id, "user_id": user_id, "role": role,
                     "created_at": now_iso(now), "created_ts": now + (0.000001 if role == "assistant" else 0),
                     "expires_at": exp}
                m.update(msg or {})
                m["_v"] = _msg_v()
                c["messages"][mid] = m
                new.append(m)
            if new:
                s["message_count"] = int(s.get("message_count") or 0) + len(new)
            if not s.get("title"):
                s["title"] = (user_msg or {}).get("content", "")[:60]
            if state is not None:
                s["state"] = state
            s["updated_at"], s["updated_ts"], s["expires_at"] = now_iso(now), now, exp
            run = self._submit_io(user_id, *([self._job_append(user_id, new)] if new else []),
                                  self._job_sessions(user_id))
        run()
        return True

    def list_sessions(self, user_id: str, limit: int = 50, before_ts: float = None) -> list:
        with self._lock:
            now = time.time()
            ss = [s for s in self._conv_of(user_id)["sessions"].values()
                  if s.get("expires_at", 0) >= now and (before_ts is None or s.get("updated_ts", 0) < before_ts)]
            ss.sort(key=lambda s: s.get("updated_ts", 0), reverse=True)
            return copy.deepcopy(ss[:limit])

    def list_messages(self, user_id: str, session_id: str) -> list:
        with self._lock:
            now = time.time()
            ms = [m for m in self._conv_of(user_id)["messages"].values()
                  if m["session_id"] == session_id and m.get("expires_at", 0) >= now]
            ms.sort(key=lambda m: m.get("created_ts", 0))
            return copy.deepcopy(ms)

    def delete_session(self, user_id: str, session_id: str) -> bool:
        with self._lock:
            c = self._conv_of(user_id)
            if session_id not in c["sessions"]:
                return False
            del c["sessions"][session_id]
            c["messages"] = {k: m for k, m in c["messages"].items() if m["session_id"] != session_id}
            run = self._submit_io(user_id, self._job_full(user_id))
        run()
        return True

    def delete_all_conv(self, user_id: str) -> int:
        with self._lock:
            c = self._conv_of(user_id)
            n = len(c["sessions"])
            c["sessions"], c["messages"] = {}, {}
            run = self._submit_io(user_id, self._job_full(user_id))
        run()
        return n

    # ---------------- [M3] đổi tên / phản hồi / xuất / xóa tài khoản ----------------
    def rename_session(self, user_id: str, session_id: str, title: str) -> bool:
        with self._lock:
            s = self._conv_of(user_id)["sessions"].get(session_id) if is_object_id(session_id or "") else None
            if not s or s["user_id"] != user_id:
                return False
            s["title"] = title.strip()[:60]
            run = self._submit_io(user_id, self._job_sessions(user_id))
        run()
        return True

    def set_feedback(self, user_id: str, message_id: str, value: int, reason: str = "") -> bool:
        """Ghi phản hồi vào tin trả lời CỦA user này (tin của người khác / không có → False)."""
        with self._lock:
            c = self._conv_of(user_id)
            m = c["messages"].get(message_id) if isinstance(message_id, str) else None
            if not m or m["user_id"] != user_id or m["role"] != "assistant":
                return False
            m["feedback_value"], m["feedback_reason"] = int(value), (reason or "")[:2000]
            m["_v"] = _msg_v()
            run = self._submit_io(user_id, self._job_append(user_id, [m]))
        run()
        return True

    def export_user(self, user_id: str, public_fields) -> dict:
        """Toàn bộ dữ liệu cá nhân của 1 người (Q6/Q7) — không có băm mật khẩu, token, bộ đếm nội bộ."""
        with self._lock:
            u = self.get_user(user_id)
            if not u:
                return {}
            convs = []
            for s in self.list_sessions(user_id, limit=10 ** 6):
                convs.append({"id": s["_id"], "title": s.get("title"), "created_at": s.get("created_at"),
                              "updated_at": s.get("updated_at"),
                              "messages": [{k: m.get(k) for k in ("role", "content", "resolved_question", "references",
                                                                  "feedback_value", "feedback_reason", "created_at")}
                                           for m in self.list_messages(user_id, s["_id"])]})
            mine = [{k: a.get(k) for k in ("at", "action", "reason")} for a in self.read_audit()
                    if a.get("actor") == f"user:{user_id}" or a.get("target") == user_id]
            return {"exported_at": now_iso(), "account": public_fields(u), "conversations": convs,
                    "security_events": mine}

    def delete_user(self, user_id: str) -> bool:
        """Xóa tài khoản + mọi hội thoại + refresh token. Audit giữ sự kiện (chỉ id, không email/nội dung)."""
        with self._lock:
            self._sync_users()
            u = self._users.pop(user_id, None)
            if not u:
                return False
            self._email_idx.pop(u.get("email"), None)
            self._save_users()
            for j in [j for j, r in self._refresh.items() if r["user_id"] == user_id]:
                self._rt_hash_idx.pop(self._refresh[j]["token_hash"], None)
                del self._refresh[j]
            self._save_refresh()
            self._conv[user_id] = {"sessions": {}, "messages": {}}     # lượt ghi nền tới muộn không tái tạo được

            def rm():
                for k in ("sessions", "messages", "legacy"):
                    self._conv_path(user_id, k).unlink(missing_ok=True)
            run = self._submit_io(user_id, rm)
        run()
        return True

    # ---------------- retention ----------------
    def purge_expired(self) -> dict:
        """Xóa tin / phiên / refresh / audit quá hạn (Q6: hội thoại 180 ngày, refresh 14 ngày, audit 180 ngày)."""
        now = time.time()
        out = {"sessions": 0, "messages": 0, "refresh": 0, "audit": 0}
        runs = []
        try:
            self._purge_locked(now, out, runs)
        finally:
            for run in runs:          # vé đã lấy thì PHẢI chạy (không thì lượt ghi sau của người đó chờ mãi)
                run()
        return out

    def _purge_locked(self, now, out, runs):
        with self._lock:
            for uid in list_conv_users(self.dir / "conv"):
                c = self._conv_of(uid)
                ns, nm = len(c["sessions"]), len(c["messages"])
                c["messages"] = {k: m for k, m in c["messages"].items() if m.get("expires_at", 0) >= now}
                c["sessions"] = {k: s for k, s in c["sessions"].items() if s.get("expires_at", 0) >= now}
                c["messages"] = {k: m for k, m in c["messages"].items() if m["session_id"] in c["sessions"]}
                if (ns, nm) != (len(c["sessions"]), len(c["messages"])):
                    out["sessions"] += ns - len(c["sessions"])
                    out["messages"] += nm - len(c["messages"])
                    runs.append(self._submit_io(uid, self._job_full(uid)))
            dead = [j for j, r in self._refresh.items() if r["expires_at"] < now]
            for j in dead:
                self._rt_hash_idx.pop(self._refresh[j]["token_hash"], None)
                del self._refresh[j]
            if dead:
                out["refresh"] = len(dead)
                self._save_refresh()
            p = self.dir / "audit.jsonl"
            if p.exists():
                keep = [a for a in self.read_audit() if a.get("ts", now) >= now - self.audit_retention_days * _DAY]
                lines = sum(1 for _ in p.open(encoding="utf-8"))
                if len(keep) != lines:
                    out["audit"] = lines - len(keep)
                    tmp = p.with_name(p.name + ".tmp")
                    tmp.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in keep), encoding="utf-8")
                    os.replace(tmp, p)
