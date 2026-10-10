"""[M2] Xác thực email/mật khẩu cho NEU-Ally (thiết kế mục 6.4; quyết định Q8, Q9, Q13).

- Mật khẩu: hashlib.scrypt cùng tham số NEUAI (N=16384, r=8, p=1, khóa 64 byte, salt 16 byte), chuỗi
  "scrypt$16384$8$1$<salt_hex>$<hash_hex>"; so sánh hmac.compare_digest; email không tồn tại vẫn băm giả.
- Access JWT HS256 (PyJWT) 15 phút: sub, role, tv, jti, iat, exp, iss="neually", aud="neually-chat"; chỉ nhận HS256
  (chặn alg:none / RS↔HS), bắt buộc exp/iat/sub/tv/aud/iss; tv phải = users.token_version (thu hồi khi đăng xuất mọi nơi).
- Refresh: chuỗi ngẫu nhiên (không phải JWT), server chỉ lưu sha256; xoay vòng mỗi lần dùng; dùng lại token đã xoay →
  thu hồi CẢ HỌ (family_id) + audit.
- Khóa tạm: N lần sai trong cửa sổ → khóa M phút (theo email, kể cả email chưa có tài khoản → không lộ tồn tại).
- Rate limit riêng của auth (theo IP và theo tài khoản), tách khỏi rate limit /ask.
- AuthProvider: interface cho M6 (NeuOtpProvider, AzureAdProvider).
Không ghi email / mật khẩu / token vào log; audit chỉ ghi user_id hoặc băm email/IP.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque

import jwt

from memory.store import JsonMemoryStore, sha256_hex

SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN, SALT_BYTES = 16384, 8, 1, 64, 16
JWT_ALG, JWT_ISS, JWT_AUD = "HS256", "neually", "neually-chat"
MIN_SECRET_LEN = 32

DEFAULTS = {
    "allowed_email_domains": ["st.neu.edu.vn", "neu.edu.vn"],
    "self_register": True,
    "password_min_len": 10,
    "password_max_len": 128,
    "access_ttl_s": 900,
    "refresh_ttl_days": 14,
    "max_failed_logins": 5,
    "failed_window_minutes": 15,
    "lock_minutes": 15,
    "login_rate_ip_per_min": 10,
    "login_rate_account_per_min": 10,
    "register_rate_ip_per_hour": 10,
    "refresh_rate_ip_per_min": 30,
    "change_password_rate_per_hour": 10,
    "retention_days": 180,
    "audit_retention_days": 180,
    "consent_version": "v1-nhap",
    "cookie_allowed_origins": [],
}

# [M3] Vai trò (tương thích NEUAI: student / elevated_student / teacher / admin). Chỉ "admin" có quyền riêng (trang + API
# quản trị); các vai trò khác hiện là nhãn, dành cho cá nhân hóa / phân quyền sau (M5, M6). "staff" (M2) = "teacher".
ROLES = ("student", "elevated_student", "teacher", "admin")
ROLE_ALIASES = {"staff": "teacher"}
STATUSES = ("active", "suspended", "pending")


def norm_role(r) -> str:
    r = ROLE_ALIASES.get(r, r)
    return r if r in ROLES else "student"


_EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]{1,64}@([a-z0-9\-]+(\.[a-z0-9\-]+)+)$")


def merged_cfg(cfg: dict) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        out.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return out


# ---------------- mật khẩu ----------------
def hash_password(password: str, salt: bytes = None) -> str:
    salt = salt or secrets.token_bytes(SALT_BYTES)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, hash_hex = (stored or "").split("$")
        if algo != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        if n > 2 ** 17 or r > 16 or p > 4:          # chặn tham số phình bộ nhớ
            return False
        want = bytes.fromhex(hash_hex)
        dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=n, r=r, p=p,
                            dklen=len(want), maxmem=256 * 1024 * 1024)
        return hmac.compare_digest(dk, want)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# ---------------- rate limit riêng của auth ----------------
class SlidingLimiter:
    def __init__(self):
        self._d = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key, limit: int, window_s: float):
        """(được phép?, giây chờ). Mỗi lần gọi tính 1 lượt."""
        now = time.time()
        with self._lock:
            dq = self._d[key]
            while dq and now - dq[0] > window_s:
                dq.popleft()
            if len(dq) >= limit:
                return False, max(1, int(window_s - (now - dq[0])) + 1)
            dq.append(now)
            if len(self._d) > 50000:                 # chặn phình bộ nhớ
                for k in [k for k, v in self._d.items() if not v][:10000]:
                    del self._d[k]
            return True, 0


class AuthError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, retry_after: int = 0):
        super().__init__(code)
        self.code, self.message, self.status, self.retry_after = code, message, status, retry_after


GENERIC_LOGIN_ERR = "Email hoặc mật khẩu không đúng."


class AuthProvider:
    """Interface: M2 LocalPasswordProvider; M6 NeuOtpProvider / AzureAdProvider (chưa làm)."""
    name = "base"

    def authenticate(self, credentials: dict, ip: str) -> dict:   # -> user dict
        raise NotImplementedError


class AuthService:
    """Phần dùng chung mọi provider: JWT, refresh xoay vòng, đăng xuất, kiểm Bearer."""

    def __init__(self, store: JsonMemoryStore, secret: str, cfg_fn):
        if not secret or len(secret) < MIN_SECRET_LEN:
            raise ValueError("MEMORY_JWT_SECRET thiếu hoặc quá ngắn")
        self.store = store
        self._secret = secret
        self._cfg_fn = cfg_fn
        self.limiter = SlidingLimiter()
        self._fail_lock = threading.Lock()
        self._ghost_fail: dict = {}          # email_hash -> {"n", "first", "locked_until"} cho email chưa có tài khoản

    def cfg(self) -> dict:
        return merged_cfg(self._cfg_fn())

    @staticmethod
    def ip_hash(ip: str) -> str:
        return sha256_hex("ip:" + (ip or ""))[:16]

    @staticmethod
    def email_hash(email: str) -> str:
        return sha256_hex("email:" + (email or "").strip().lower())[:16]

    # ---------- access token ----------
    def issue_access(self, user: dict) -> str:
        now = int(time.time())
        claims = {"sub": user["_id"], "role": user.get("role", "student"), "tv": int(user.get("token_version") or 0),
                  "jti": secrets.token_hex(8), "iat": now, "exp": now + int(self.cfg()["access_ttl_s"]),
                  "iss": JWT_ISS, "aud": JWT_AUD}
        return jwt.encode(claims, self._secret, algorithm=JWT_ALG, headers={"typ": "JWT"})

    def verify_access(self, token: str) -> dict:
        """Principal {user_id, role} hoặc AuthError(token_expired | invalid_token)."""
        try:
            hdr = jwt.get_unverified_header(token)
            if hdr.get("alg") != JWT_ALG:
                raise AuthError("invalid_token", "Token không hợp lệ.", 401)
            claims = jwt.decode(token, self._secret, algorithms=[JWT_ALG], audience=JWT_AUD, issuer=JWT_ISS,
                                options={"require": ["exp", "iat", "sub", "aud", "iss", "tv"]}, leeway=5)
        except jwt.ExpiredSignatureError:
            raise AuthError("token_expired", "Phiên đăng nhập đã hết hạn.", 401)
        except AuthError:
            raise
        except Exception:
            raise AuthError("invalid_token", "Token không hợp lệ.", 401)
        u = self.store.get_user(str(claims.get("sub")))
        if not u or u.get("status") != "active" or int(u.get("token_version") or 0) != claims.get("tv"):
            raise AuthError("invalid_token", "Token không hợp lệ.", 401)
        return {"user_id": u["_id"], "role": u.get("role", "student")}

    # ---------- refresh ----------
    def _new_refresh(self, user: dict, family_id: str, ua: str = "") -> tuple:
        raw = secrets.token_urlsafe(48)
        jti = self.store.add_refresh(user["_id"], sha256_hex(raw), family_id,
                                     int(self.cfg()["refresh_ttl_days"]) * 86400,
                                     int(user.get("token_version") or 0), sha256_hex(ua or "")[:16])
        return raw, jti

    def issue_pair(self, user: dict, ua: str = "") -> dict:
        refresh, _ = self._new_refresh(user, secrets.token_hex(12), ua)
        return {"access_token": self.issue_access(user), "token_type": "Bearer",
                "expires_in": int(self.cfg()["access_ttl_s"]), "refresh_token": refresh,
                "refresh_expires_in": int(self.cfg()["refresh_ttl_days"]) * 86400}

    def refresh(self, raw: str, ip: str = "", ua: str = "") -> dict:
        c = self.cfg()
        ok, wait = self.limiter.hit(("refresh_ip", ip), int(c["refresh_rate_ip_per_min"]), 60)
        if not ok:
            raise AuthError("rate_limited", "Quá nhiều yêu cầu, vui lòng thử lại sau.", 429, wait)
        bad = AuthError("invalid_refresh", "Phiên đăng nhập không hợp lệ, vui lòng đăng nhập lại.", 401)
        if not isinstance(raw, str) or not (20 <= len(raw) <= 200):
            raise bad
        rec = self.store.find_refresh_by_hash(sha256_hex(raw))
        if not rec:
            raise bad
        if rec["replaced_by"] or rec["revoked_at"]:
            if rec["replaced_by"]:            # token đã xoay bị dùng lại → nghi bị đánh cắp → thu hồi cả họ
                n = self.store.revoke_refresh_family(rec["family_id"])
                self.store.audit(f"user:{rec['user_id']}", "refresh_reuse", target=rec["family_id"],
                                 reason=f"thu hồi {n} token", ip_hash=self.ip_hash(ip))
            raise bad
        if rec["expires_at"] < time.time():
            raise bad
        u = self.store.get_user(rec["user_id"])
        if not u or u.get("status") != "active" or int(u.get("token_version") or 0) != rec.get("tv"):
            self.store.revoke_refresh_family(rec["family_id"])
            raise bad
        new_raw, new_jti = self._new_refresh(u, rec["family_id"], ua)
        if not self.store.mark_refresh_replaced(rec["_id"], new_jti):
            # 2 request refresh cùng lúc với cùng token: request thua coi như dùng lại
            self.store.revoke_refresh_family(rec["family_id"])
            self.store.audit(f"user:{rec['user_id']}", "refresh_reuse", target=rec["family_id"],
                             reason="đua", ip_hash=self.ip_hash(ip))
            raise bad
        return {"access_token": self.issue_access(u), "token_type": "Bearer", "expires_in": int(c["access_ttl_s"]),
                "refresh_token": new_raw, "refresh_expires_in": int(c["refresh_ttl_days"]) * 86400}

    def logout(self, raw: str, ip: str = "") -> bool:
        if not isinstance(raw, str) or not raw:
            return False
        rec = self.store.find_refresh_by_hash(sha256_hex(raw))
        if not rec:
            return False
        self.store.revoke_refresh_family(rec["family_id"])
        self.store.audit(f"user:{rec['user_id']}", "logout", ip_hash=self.ip_hash(ip))
        return True

    def logout_all(self, user_id: str, ip: str = "") -> None:
        self.store.bump_token_version(user_id)
        self.store.revoke_refresh_user(user_id)
        self.store.audit(f"user:{user_id}", "logout_all", ip_hash=self.ip_hash(ip))

    # ---------- khóa tạm (chung mọi provider) ----------
    def _lock_state(self, email: str):
        u = self.store.find_user_by_email(email)
        if u:
            return u, u.get("failed_logins") or 0, u.get("failed_first_at"), u.get("locked_until")
        g = self._ghost_fail.get(self.email_hash(email)) or {}
        return None, g.get("n", 0), g.get("first"), g.get("locked_until")

    def check_locked(self, email: str):
        _, _, _, locked_until = self._lock_state(email)
        if locked_until and locked_until > time.time():
            mins = max(1, int((locked_until - time.time()) // 60) + 1)
            raise AuthError("locked", f"Đăng nhập tạm khóa do nhập sai nhiều lần. Vui lòng thử lại sau {mins} phút.",
                            429, int(locked_until - time.time()) + 1)

    def record_fail(self, email: str, ip: str):
        c = self.cfg()
        now = time.time()
        with self._fail_lock:
            u, n, first, _ = self._lock_state(email)
            if not first or now - first > int(c["failed_window_minutes"]) * 60:
                n, first = 0, now
            n += 1
            locked = now + int(c["lock_minutes"]) * 60 if n >= int(c["max_failed_logins"]) else None
            if u:
                self.store.update_user(u["_id"], failed_logins=0 if locked else n,
                                       failed_first_at=None if locked else first, locked_until=locked)
                target = u["_id"]
            else:
                self._ghost_fail[self.email_hash(email)] = {"n": 0 if locked else n, "first": None if locked else first,
                                                            "locked_until": locked}
                target = "email:" + self.email_hash(email)
        self.store.audit("anon", "login_fail", target=target, ip_hash=self.ip_hash(ip))
        if locked:
            self.store.audit("system", "lock", target=target, reason=f"{c['max_failed_logins']} lần sai",
                             ip_hash=self.ip_hash(ip))

    def record_success(self, user: dict, ip: str):
        self.store.update_user(user["_id"], failed_logins=0, failed_first_at=None, locked_until=None,
                               last_login_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self._ghost_fail.pop(self.email_hash(user["email"]), None)
        self.store.audit(f"user:{user['_id']}", "login", ip_hash=self.ip_hash(ip))


    # ---------- [M3] quản trị tài khoản (chỉ admin; kiểm quyền ở auth_api) ----------
    def admin_update(self, actor_id: str, target_id: str, role=None, status=None, ip: str = "") -> dict:
        """Đổi vai trò / trạng thái 1 tài khoản. Không tự hạ quyền / tự khóa chính mình; luôn còn ≥ 1 admin hoạt động.
        Có thay đổi → tăng token_version + thu hồi refresh (người đó đăng nhập lại để nhận quyền mới / bị đăng xuất)."""
        if role is not None and role not in ROLES:
            raise AuthError("bad_role", "Vai trò không hợp lệ.", 400)
        if status is not None and status not in ("active", "suspended"):
            raise AuthError("bad_status", "Trạng thái không hợp lệ.", 400)
        st = self.store
        with st._lock:                    # đọc–kiểm–ghi nguyên khối (2 admin thao tác cùng lúc)
            u = st.get_user(target_id) if isinstance(target_id, str) else None
            if not u:
                raise AuthError("not_found", "Không tìm thấy tài khoản.", 404)
            cur_role, cur_status = norm_role(u.get("role")), u.get("status") or "active"
            new_role = role if role is not None else cur_role
            new_status = status if status is not None else cur_status
            if (new_role, new_status) == (cur_role, cur_status):
                return u
            if target_id == actor_id and (new_role != "admin" or new_status != "active"):
                raise AuthError("self_change", "Không thể tự hạ quyền hoặc tự khóa tài khoản của chính mình.", 400)
            if cur_role == "admin" and cur_status == "active" and (new_role != "admin" or new_status != "active"):
                admins = [x for x in st.list_users() if norm_role(x.get("role")) == "admin"
                          and (x.get("status") or "active") == "active"]
                if len(admins) <= 1:
                    raise AuthError("last_admin", "Phải còn ít nhất 1 quản trị viên đang hoạt động.", 400)
            fields = {"role": new_role, "status": new_status,
                      "token_version": int(u.get("token_version") or 0) + 1}
            if new_status == "active" and cur_status != "active":
                fields.update(failed_logins=0, failed_first_at=None, locked_until=None)
            u2 = st.update_user(target_id, **fields)
            st.revoke_refresh_user(target_id)
        if new_role != cur_role:
            st.audit(f"user:{actor_id}", "set_role", target=target_id, reason=f"{cur_role} → {new_role}",
                     ip_hash=self.ip_hash(ip))
        if new_status != cur_status:
            st.audit(f"user:{actor_id}", "suspend" if new_status == "suspended" else "unsuspend", target=target_id,
                     ip_hash=self.ip_hash(ip))
        return u2


class LocalPasswordProvider(AuthProvider):
    name = "local"

    def __init__(self, svc: AuthService):
        self.svc = svc

    def normalize_email(self, email) -> str:
        return (email or "").strip().lower() if isinstance(email, str) else ""

    def email_allowed(self, email: str) -> bool:
        m = _EMAIL_RE.match(email)
        if not m:
            return False
        doms = [d.strip().lower().lstrip("@") for d in self.svc.cfg()["allowed_email_domains"] if isinstance(d, str)]
        return m.group(1) in doms

    def validate_password(self, pw) -> str:
        c = self.svc.cfg()
        if not isinstance(pw, str) or len(pw) < int(c["password_min_len"]):
            return f"Mật khẩu phải có ít nhất {c['password_min_len']} ký tự."
        if len(pw) > int(c["password_max_len"]):
            return f"Mật khẩu tối đa {c['password_max_len']} ký tự."
        return ""

    def register(self, email, password, display_name, accept_terms, accept_data_policy, ip: str) -> dict:
        svc, c = self.svc, self.svc.cfg()
        if not c["self_register"]:
            raise AuthError("register_closed", "Đăng ký đang đóng. Liên hệ quản trị viên để được cấp tài khoản thử.", 403)
        ok, wait = svc.limiter.hit(("register_ip", ip), int(c["register_rate_ip_per_hour"]), 3600)
        if not ok:
            raise AuthError("rate_limited", "Quá nhiều yêu cầu, vui lòng thử lại sau.", 429, wait)
        email = self.normalize_email(email)
        if not self.email_allowed(email):
            raise AuthError("email_domain", "Chỉ nhận email của trường ("
                            + ", ".join("@" + d for d in c["allowed_email_domains"]) + ").", 400)
        msg = self.validate_password(password)
        if msg:
            raise AuthError("weak_password", msg, 400)
        if accept_terms is not True or accept_data_policy is not True:
            raise AuthError("consent_required", "Bạn cần đồng ý Điều khoản sử dụng và Chính sách dữ liệu.", 400)
        name = display_name.strip()[:40] if isinstance(display_name, str) else ""
        return self.create_account(email, password, name, ip, actor="self")

    def create_account(self, email, password, display_name="", ip="", actor="admin", role="student") -> dict:
        svc = self.svc
        c = svc.cfg()
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        consent = {"terms": {"granted": True, "at": at, "version": c["consent_version"]},
                   "history": {"granted": True, "at": at, "version": c["consent_version"]},
                   "personalization": {"granted": False, "at": None, "version": None}}
        u = svc.store.create_user(email, hash_password(password), display_name, role=role, consent=consent)
        if not u:
            raise AuthError("email_taken", "Email này đã được đăng ký.", 409)
        svc.store.audit(actor if actor != "self" else f"user:{u['_id']}", "register", target=u["_id"],
                        ip_hash=svc.ip_hash(ip))
        return u

    def authenticate(self, credentials: dict, ip: str) -> dict:
        svc, c = self.svc, self.svc.cfg()
        email = self.normalize_email(credentials.get("email"))
        password = credentials.get("password")
        ok, wait = svc.limiter.hit(("login_ip", ip), int(c["login_rate_ip_per_min"]), 60)
        if ok:
            ok, wait = svc.limiter.hit(("login_acct", svc.email_hash(email)), int(c["login_rate_account_per_min"]), 60)
        if not ok:
            raise AuthError("rate_limited", "Quá nhiều lần đăng nhập, vui lòng thử lại sau.", 429, wait)
        if not email or not isinstance(password, str) or not password or len(password) > 1024:
            raise AuthError("bad_credentials", GENERIC_LOGIN_ERR, 401)
        svc.check_locked(email)
        u = svc.store.find_user_by_email(email)
        good = verify_password(password, u["password_hash"] if u and u.get("password_hash") else _DUMMY_HASH)
        if not u or not good:
            svc.record_fail(email, ip)
            svc.check_locked(email)          # lần sai thứ N → báo khóa ngay
            raise AuthError("bad_credentials", GENERIC_LOGIN_ERR, 401)
        if u.get("status") == "suspended":   # đúng mật khẩu (đã chứng minh là chủ tài khoản) mới báo lý do
            raise AuthError("suspended", "Tài khoản đã bị quản trị viên khóa. Liên hệ quản trị viên.", 403)
        if u.get("status") != "active":
            raise AuthError("pending", "Tài khoản đang chờ quản trị viên duyệt.", 403)
        svc.record_success(u, ip)
        return u


# ---------- [q1] đổi mật khẩu (người dùng đã đăng nhập) ----------
def change_password(prov: "LocalPasswordProvider", user_id: str, old_password, new_password, ip: str = "",
                    ua: str = "") -> dict:
    """Mật khẩu cũ đúng + mới hợp lệ → lưu băm mới, token_version+1 (mọi access token cũ hết hiệu lực), thu hồi MỌI
    refresh (thiết bị khác bị đăng xuất), audit; trả cặp token MỚI cho thiết bị đang dùng. Mật khẩu cũ sai tính vào
    bộ đếm khóa tạm như đăng nhập sai (chống dò mật khẩu bằng token bị đánh cắp)."""
    svc, c = prov.svc, prov.svc.cfg()
    ok, wait = svc.limiter.hit(("chpw_user", user_id), int(c["change_password_rate_per_hour"]), 3600)
    if ok:
        ok, wait = svc.limiter.hit(("chpw_ip", ip), int(c["login_rate_ip_per_min"]), 60)
    if not ok:
        raise AuthError("rate_limited", "Quá nhiều yêu cầu, vui lòng thử lại sau.", 429, wait)
    u = svc.store.get_user(user_id)
    if not u or u.get("status") != "active" or not u.get("password_hash"):
        raise AuthError("invalid_token", "Token không hợp lệ.", 401)
    svc.check_locked(u["email"])
    if not isinstance(old_password, str) or not old_password or len(old_password) > 1024 \
            or not verify_password(old_password, u["password_hash"]):
        svc.record_fail(u["email"], ip)
        svc.check_locked(u["email"])
        raise AuthError("bad_old_password", "Mật khẩu hiện tại không đúng.", 400)
    msg = prov.validate_password(new_password)
    if msg:
        raise AuthError("weak_password", msg, 400)
    if hmac.compare_digest(new_password.encode("utf-8"), old_password.encode("utf-8")):
        raise AuthError("same_password", "Mật khẩu mới phải khác mật khẩu hiện tại.", 400)
    new_hash = hash_password(new_password)                    # scrypt chậm → ngoài khóa store
    with svc.store._lock:
        cur = svc.store.get_user(user_id) or u
        u2 = svc.store.update_user(user_id, password_hash=new_hash,
                                   token_version=int(cur.get("token_version") or 0) + 1,
                                   failed_logins=0, failed_first_at=None, locked_until=None,
                                   password_changed_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        n = svc.store.revoke_refresh_user(user_id)
    svc.store.audit(f"user:{user_id}", "change_password", target=user_id, reason=f"thu hồi {n} refresh",
                    ip_hash=svc.ip_hash(ip))
    return svc.issue_pair(u2, ua)


def public_user(u: dict) -> dict:
    """Trường được trả ra API (/me) — không có password_hash, token_version, bộ đếm sai."""
    out = {k: u.get(k) for k in ("_id", "email", "email_verified", "display_name", "role", "status", "consent",
                                 "profile", "retention_days", "created_at", "last_login_at")}
    out["role"] = norm_role(out.get("role"))
    return out
