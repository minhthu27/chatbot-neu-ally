"""[M4] MongoMemoryStore — cùng interface công khai với JsonMemoryStore (memory/store.py), lưu trong MongoDB.

Chọn bằng env MEMORY_STORE=mongo (mặc định json); URI ở env MONGODB_URI (.env, KHÔNG in / log), DB ở env MONGO_DB
(mặc định neually_test — production chưa dùng Mongo). Collection theo thiết kế mục 6.1:
  users · refresh_tokens · audit · chat_sessions · messages
Khác thiết kế (có chủ đích, để chuyển 1-1 từ JSON và API không đổi): `_id` là chuỗi 24 hex (không phải ObjectId);
`expires_at` giữ kiểu số epoch như code hiện tại, thêm trường ngày `_ttl` cho index TTL (Mongo chỉ TTL theo kiểu Date).

Độ trễ (Atlas ~28 ms/lượt đi-về): đường /ask KHÔNG được chờ DB —
  - user: cache RAM ghi xuyên. Mới hơn `MEMORY_MONGO_USER_CACHE_S` (5 s) → dùng luôn; cũ hơn nhưng < `..._MAX_S`
    (300 s) → trả bản cache NGAY và nạp lại ở NỀN (stale-while-revalidate: /ask không chờ DB); cũ hơn nữa → đọc DB.
    Thay đổi qua chính tiến trình này (đăng xuất mọi nơi, đổi mật khẩu, admin khóa / đổi vai trò) có hiệu lực ngay;
    thay đổi từ tiến trình khác (scripts/mem_set_role.py) có hiệu lực từ request thứ 2 sau ≥ 5 s;
  - phiên: nạp 1 lần / người (lười), ensure_session chỉ RAM; lượt hỏi–đáp do bộ ghi nền (memory/writer.py) gọi
    append_turn — upsert idempotent theo `_id` (turn_id:u / :a), gửi lại không nhân đôi.
Khóa `_lock` (RLock trong tiến trình) chỉ bao thao tác RAM + các thao tác đọc–kiểm–ghi của memory/auth.py
(admin_update, change_password) — 1 tiến trình ghi (8018/8923) như JSON store. I/O DB của lượt ghi nền chạy NGOÀI khóa.
Lỗi DB → ném PyMongoError (auth_api trả 503; /ask của khách không đụng store).
"""
from __future__ import annotations

import copy
import os
import threading
from concurrent.futures import ThreadPoolExecutor
import time
from datetime import datetime, timezone
from pathlib import Path

from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

from memory.store import _DAY, is_object_id, new_object_id, now_iso

DEFAULT_DB = "neually_test"
_HIDE = {"_ttl": 0}


def _dt(ts: float) -> datetime:
    return datetime.fromtimestamp(float(ts), timezone.utc)


def _clean(d):
    if d is None:
        return None
    d = dict(d)
    d.pop("_ttl", None)
    return d


def mongo_client(uri: str = None, timeout_ms: int = 5000) -> MongoClient:
    uri = uri or os.getenv("MONGODB_URI") or ""
    if not uri:                     # script / test không nạp .env vào môi trường → đọc thẳng (không in)
        try:
            from dotenv import dotenv_values
            uri = dotenv_values(Path(__file__).resolve().parent.parent / ".env").get("MONGODB_URI") or ""
        except Exception:
            uri = ""
    if not uri:
        raise RuntimeError("thiếu MONGODB_URI")
    return MongoClient(uri, serverSelectionTimeoutMS=timeout_ms, connectTimeoutMS=timeout_ms, appname="neually")


def ping(uri: str = None) -> bool:
    """Kiểm kết nối — chỉ trả được / không (KHÔNG in URI)."""
    try:
        mongo_client(uri, 5000).admin.command("ping")
        return True
    except Exception:
        return False


def ensure_indexes(db) -> None:
    db.users.create_index([("email", ASCENDING)], unique=True, name="email_unique")
    db.users.create_index([("auth_provider", ASCENDING), ("external_id", ASCENDING)], unique=True,
                          name="provider_external_unique",
                          partialFilterExpression={"external_id": {"$type": "string"}})
    db.chat_sessions.create_index([("user_id", ASCENDING), ("updated_ts", DESCENDING)], name="user_updated")
    db.chat_sessions.create_index([("_ttl", ASCENDING)], expireAfterSeconds=0, name="ttl")
    db.messages.create_index([("session_id", ASCENDING), ("created_ts", ASCENDING)], name="session_created")
    db.messages.create_index([("user_id", ASCENDING), ("created_ts", DESCENDING)], name="user_created")
    db.messages.create_index([("_ttl", ASCENDING)], expireAfterSeconds=0, name="ttl")
    db.refresh_tokens.create_index([("token_hash", ASCENDING)], unique=True, name="token_hash_unique")
    db.refresh_tokens.create_index([("user_id", ASCENDING)], name="user")
    db.refresh_tokens.create_index([("family_id", ASCENDING)], name="family")
    db.refresh_tokens.create_index([("_ttl", ASCENDING)], expireAfterSeconds=0, name="ttl")
    db.audit.create_index([("ts", ASCENDING)], name="ts")
    db.audit.create_index([("actor", ASCENDING)], name="actor")
    db.audit.create_index([("target", ASCENDING)], name="target")
    db.audit.create_index([("_ttl", ASCENDING)], expireAfterSeconds=0, name="ttl")


class MongoMemoryStore:
    kind = "mongo"

    def __init__(self, data_dir=None, retention_days: int = 180, audit_retention_days: int = 180,
                 uri: str = None, db_name: str = None, client: MongoClient = None, create_indexes: bool = True):
        self.dir = Path(data_dir) if data_dir else None          # không dùng để lưu — giữ cho tương thích
        self.retention_days = int(retention_days)
        self.audit_retention_days = int(audit_retention_days)
        self.client = client or mongo_client(uri)
        self.db = self.client[db_name or os.getenv("MONGO_DB") or DEFAULT_DB]
        self.db.command("ping")
        if create_indexes:
            ensure_indexes(self.db)
        self._lock = threading.RLock()
        self._user_ttl = float(os.getenv("MEMORY_MONGO_USER_CACHE_S") or 5)
        self._user_max = float(os.getenv("MEMORY_MONGO_USER_CACHE_MAX_S") or 300)
        self._bg = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mongo-user-refresh")
        self._inflight: set = set()
        self._users: dict = {}          # user_id -> (doc, t)
        self._sess: dict = {}           # user_id -> {sid: session} (nạp lười, gồm cả phiên mới chưa ghi)

    # ---------------- users ----------------
    def _cache_user(self, u):
        if u:
            u = _clean(u)
            self._users[u["_id"]] = (u, time.time())
        return u

    def get_user(self, user_id: str):
        if not isinstance(user_id, str):
            return None
        with self._lock:
            hit = self._users.get(user_id)
            age = time.time() - hit[1] if hit else None
            if hit and age < self._user_ttl:
                return copy.deepcopy(hit[0])
            if hit and age < self._user_max:
                if user_id not in self._inflight:
                    self._inflight.add(user_id)
                    self._bg.submit(self._refresh_user, user_id)
                return copy.deepcopy(hit[0])
        u = self._cache_user(self.db.users.find_one({"_id": user_id}))
        if u is None:
            self._users.pop(user_id, None)
        return copy.deepcopy(u)

    def _refresh_user(self, user_id: str):
        try:
            u = self.db.users.find_one({"_id": user_id})
            with self._lock:
                if u is None:
                    self._users.pop(user_id, None)
                else:
                    self._cache_user(u)
        except Exception:
            pass                       # giữ bản cache; lần sau thử lại
        finally:
            with self._lock:
                self._inflight.discard(user_id)

    def find_user_by_email(self, email: str):
        return copy.deepcopy(self._cache_user(self.db.users.find_one({"email": (email or "").strip().lower()})))

    def create_user(self, email: str, password_hash: str, display_name: str = "", role: str = "student",
                    consent: dict = None, auth_provider: str = "local"):
        email = email.strip().lower()
        ts = now_iso()
        u = {"_id": new_object_id(), "email": email, "email_verified": False, "display_name": display_name or "",
             "password_hash": password_hash, "auth_provider": auth_provider, "external_id": None,
             "role": role, "status": "active", "token_version": 0, "failed_logins": 0,
             "failed_first_at": None, "locked_until": None, "consent": consent or {},
             "retention_days": self.retention_days, "profile": {}, "neuai_user_id": None,
             "created_at": ts, "updated_at": ts, "last_login_at": None}
        try:
            self.db.users.insert_one(u)
        except DuplicateKeyError:
            return None
        return copy.deepcopy(self._cache_user(u))

    def update_user(self, user_id: str, **fields):
        fields = {k: v for k, v in fields.items() if k != "_id"}
        fields["updated_at"] = now_iso()
        u = self.db.users.find_one_and_update({"_id": user_id}, {"$set": fields}, return_document=ReturnDocument.AFTER)
        if u is None:
            self._users.pop(user_id, None)
        return copy.deepcopy(self._cache_user(u))

    def bump_token_version(self, user_id: str):
        u = self.db.users.find_one_and_update({"_id": user_id},
                                              {"$inc": {"token_version": 1}, "$set": {"updated_at": now_iso()}},
                                              return_document=ReturnDocument.AFTER)
        return copy.deepcopy(self._cache_user(u))

    def list_users(self) -> list:
        return [_clean(u) for u in self.db.users.find({})]

    def count_users(self) -> int:
        return self.db.users.count_documents({})

    # ---------------- refresh tokens ----------------
    def add_refresh(self, user_id: str, token_hash: str, family_id: str, ttl_s: float, tv: int, ua_hash: str = ""):
        jti = os.urandom(16).hex()
        now = time.time()
        self.db.refresh_tokens.insert_one({
            "_id": jti, "user_id": user_id, "family_id": family_id, "token_hash": token_hash, "tv": tv,
            "created_at": now_iso(now), "expires_at": now + ttl_s, "_ttl": _dt(now + ttl_s),
            "revoked_at": None, "replaced_by": None, "ua_hash": ua_hash})
        return jti

    def find_refresh_by_hash(self, token_hash: str):
        return _clean(self.db.refresh_tokens.find_one({"token_hash": token_hash}))

    def mark_refresh_replaced(self, jti: str, new_jti: str) -> bool:
        """Nguyên tử ở phía DB: chỉ 1 trong 2 request đua thắng."""
        r = self.db.refresh_tokens.update_one({"_id": jti, "revoked_at": None, "replaced_by": None},
                                              {"$set": {"replaced_by": new_jti, "revoked_at": now_iso()}})
        return r.modified_count == 1

    def revoke_refresh_family(self, family_id: str) -> int:
        return self.db.refresh_tokens.update_many({"family_id": family_id, "revoked_at": None},
                                                  {"$set": {"revoked_at": now_iso()}}).modified_count

    def revoke_refresh_user(self, user_id: str) -> int:
        return self.db.refresh_tokens.update_many({"user_id": user_id, "revoked_at": None},
                                                  {"$set": {"revoked_at": now_iso()}}).modified_count

    # ---------------- audit ----------------
    def audit(self, actor: str, action: str, target: str = "", reason: str = "", ip_hash: str = ""):
        now = time.time()
        self.db.audit.insert_one({"at": now_iso(now), "ts": now, "actor": actor, "action": action, "target": target,
                                  "reason": reason, "ip_hash": ip_hash,
                                  "_ttl": _dt(now + self.audit_retention_days * _DAY)})

    def read_audit(self, query: dict = None) -> list:
        return list(self.db.audit.find(query or {}, {"_id": 0, "_ttl": 0}).sort("ts", ASCENDING))

    # ---------------- conversations ----------------
    def _sessions_of(self, user_id: str) -> dict:
        """Gọi khi ĐANG giữ khóa. Nạp phiên của 1 người lần đầu (1 truy vấn)."""
        if not is_object_id(user_id):
            raise ValueError("user_id không hợp lệ")
        c = self._sess.get(user_id)
        if c is None:
            c = {s["_id"]: _clean(s) for s in self.db.chat_sessions.find({"user_id": user_id})}
            self._sess[user_id] = c
        return c

    def _expires(self, user_id: str, now: float) -> float:
        u = (self._users.get(user_id) or ({},))[0]
        return now + int(u.get("retention_days") or self.retention_days) * _DAY

    def persist_conv(self, user_id: str):
        """JSON store cần; Mongo ghi trực tiếp ở từng thao tác."""
        return None

    def get_session(self, user_id: str, session_id: str):
        if not isinstance(session_id, str) or not is_object_id(session_id):
            return None
        with self._lock:
            s = self._sessions_of(user_id).get(session_id)
            if not s or s["user_id"] != user_id or s.get("expires_at", 0) < time.time():
                return None
            return copy.deepcopy(s)

    def session_owner_other(self, user_id: str, session_id: str) -> bool:
        if not is_object_id(session_id or ""):
            return False
        with self._lock:                        # phiên mới chỉ ở RAM (chưa ghi) của người khác
            if any(uid != user_id and session_id in c for uid, c in self._sess.items()):
                return True
        return self.db.chat_sessions.count_documents({"_id": session_id, "user_id": {"$ne": user_id}}, limit=1) > 0

    def ensure_session(self, user_id: str, session_id: str = None, title: str = "") -> dict:
        with self._lock:
            s = self.get_session(user_id, session_id) if session_id else None
            if s:
                return s
            now = time.time()
            sid = new_object_id()
            s = {"_id": sid, "user_id": user_id, "title": (title or "").strip()[:60], "chat_kind": "rag",
                 "state": None, "message_count": 0, "created_at": now_iso(now), "updated_at": now_iso(now),
                 "updated_ts": now, "expires_at": self._expires(user_id, now), "neuai_session_id": None}
            self._sessions_of(user_id)[sid] = s          # chỉ RAM — ghi DB ở lượt ghi nền
            return copy.deepcopy(s)

    def append_turn(self, user_id: str, session_id: str, turn_id: str, user_msg: dict, assistant_msg: dict,
                    state: dict = None):
        with self._lock:
            s = self._sessions_of(user_id).get(session_id)
            if not s or s["user_id"] != user_id:
                return False
            now = time.time()
            exp = self._expires(user_id, now)
        ops = []
        for suffix, role, msg in ((":u", "user", user_msg), (":a", "assistant", assistant_msg)):
            m = {"_id": f"{turn_id}{suffix}", "session_id": session_id, "user_id": user_id, "role": role,
                 "created_at": now_iso(now), "created_ts": now + (0.000001 if role == "assistant" else 0),
                 "expires_at": exp, "_ttl": _dt(exp)}
            m.update(msg or {})
            ops.append(UpdateOne({"_id": m["_id"]}, {"$setOnInsert": m}, upsert=True))
        res = self.db.messages.bulk_write(ops, ordered=True)            # NGOÀI khóa
        n_new = res.upserted_count
        with self._lock:
            s = self._sessions_of(user_id).get(session_id)
            if not s:
                return False                   # phiên vừa bị xóa trong lúc ghi → không tái tạo
            s["message_count"] = int(s.get("message_count") or 0) + n_new
            if not s.get("title"):
                s["title"] = (user_msg or {}).get("content", "")[:60]
            if state is not None:
                s["state"] = state
            s["updated_at"], s["updated_ts"], s["expires_at"] = now_iso(now), now, exp
            doc = dict(copy.deepcopy(s), _ttl=_dt(exp))
        self.db.chat_sessions.replace_one({"_id": session_id, "user_id": user_id}, doc, upsert=True)
        return True

    def list_sessions(self, user_id: str, limit: int = 50, before_ts: float = None) -> list:
        with self._lock:
            now = time.time()
            ss = [s for s in self._sessions_of(user_id).values()
                  if s.get("expires_at", 0) >= now and (before_ts is None or s.get("updated_ts", 0) < before_ts)]
            ss.sort(key=lambda s: s.get("updated_ts", 0), reverse=True)
            return copy.deepcopy(ss[:limit])

    def list_messages(self, user_id: str, session_id: str) -> list:
        now = time.time()
        return [_clean(m) for m in self.db.messages.find(
            {"user_id": user_id, "session_id": session_id, "expires_at": {"$gte": now}}).sort("created_ts", ASCENDING)]

    def delete_session(self, user_id: str, session_id: str) -> bool:
        with self._lock:
            c = self._sessions_of(user_id)
            if session_id not in c:
                return False
            del c[session_id]
        self.db.chat_sessions.delete_one({"_id": session_id, "user_id": user_id})
        self.db.messages.delete_many({"user_id": user_id, "session_id": session_id})
        return True

    def delete_all_conv(self, user_id: str) -> int:
        with self._lock:
            c = self._sessions_of(user_id)
            n = len(c)
            c.clear()
        self.db.chat_sessions.delete_many({"user_id": user_id})
        self.db.messages.delete_many({"user_id": user_id})
        return n

    # ---------------- [M3] đổi tên / phản hồi / xuất / xóa tài khoản ----------------
    def rename_session(self, user_id: str, session_id: str, title: str) -> bool:
        with self._lock:
            s = self._sessions_of(user_id).get(session_id) if is_object_id(session_id or "") else None
            if not s or s["user_id"] != user_id:
                return False
            s["title"] = title.strip()[:60]
            t = s["title"]
        self.db.chat_sessions.update_one({"_id": session_id, "user_id": user_id}, {"$set": {"title": t}})
        return True

    def set_feedback(self, user_id: str, message_id: str, value: int, reason: str = "") -> bool:
        if not isinstance(message_id, str):
            return False
        r = self.db.messages.update_one({"_id": message_id, "user_id": user_id, "role": "assistant"},
                                        {"$set": {"feedback_value": int(value),
                                                  "feedback_reason": (reason or "")[:2000]}})
        return r.matched_count == 1

    def export_user(self, user_id: str, public_fields) -> dict:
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
        mine = [{k: a.get(k) for k in ("at", "action", "reason")}
                for a in self.read_audit({"$or": [{"actor": f"user:{user_id}"}, {"target": user_id}]})]
        return {"exported_at": now_iso(), "account": public_fields(u), "conversations": convs,
                "security_events": mine}

    def delete_user(self, user_id: str) -> bool:
        r = self.db.users.delete_one({"_id": user_id})
        with self._lock:
            self._users.pop(user_id, None)
            self._sess[user_id] = {}               # lượt ghi nền tới muộn không tái tạo được
        if r.deleted_count != 1:
            return False
        self.db.refresh_tokens.delete_many({"user_id": user_id})
        self.db.chat_sessions.delete_many({"user_id": user_id})
        self.db.messages.delete_many({"user_id": user_id})
        return True

    # ---------------- retention ----------------
    def purge_expired(self) -> dict:
        """Index TTL của Mongo tự xóa (~60 s/lần); hàm này dọn ngay (cùng tiêu chí) + làm sạch cache RAM."""
        now = time.time()
        out = {"sessions": self.db.chat_sessions.delete_many({"expires_at": {"$lt": now}}).deleted_count,
               "messages": self.db.messages.delete_many({"expires_at": {"$lt": now}}).deleted_count,
               "refresh": self.db.refresh_tokens.delete_many({"expires_at": {"$lt": now}}).deleted_count,
               "audit": self.db.audit.delete_many({"ts": {"$lt": now - self.audit_retention_days * _DAY}}).deleted_count}
        with self._lock:
            for c in self._sess.values():
                for sid in [k for k, s in c.items() if s.get("expires_at", 0) < now]:
                    del c[sid]
        return out
