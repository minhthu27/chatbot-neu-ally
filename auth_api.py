"""[M2] Blueprint /auth/* + /me gắn vào api8018 (cùng tiến trình với /ask để dùng chung store).

Bật: general_config.json memory.enable_auth (mặc định false) hoặc env MEMORY_AUTH_ENABLE=1 (bản thử).
TẮT → mọi /auth/*, /me trả 404 và /ask chạy y hệt trước M2 (không tạo store, không đọc Bearer).
Bật mà thiếu MEMORY_JWT_SECRET (≥ 32 ký tự) → /auth/* trả 503 (fail-closed); /ask có Bearer → 401.
[q1] Bản thử dùng khóa RIÊNG: MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST (tên biến chứa khóa; chỉ nhận tên
MEMORY_JWT_SECRET*) — token ký ở 8923 không dùng được trên 8018 và ngược lại. Không đặt → MEMORY_JWT_SECRET (production).
Dữ liệu: MEMORY_DATA_DIR (bản thử data/memory_test; mặc định data/memory_prod).

Refresh token:
- mặc định (bản thử 8924 → 8923 khác origin): trả trong JSON; trang giữ trong sessionStorage, CORS không credentials.
- MEMORY_REFRESH_COOKIE=1 (chỉ khi production cùng origin sau HTTPS): cookie HttpOnly; Secure; SameSite=Strict;
  Path=/auth; JSON không chứa refresh; CORS /auth/* chỉ cho origin trong general_config auth.cookie_allowed_origins.
Không log email / mật khẩu / token.
"""
from __future__ import annotations

import hmac
import logging
import os
import re
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

from memory.auth import (AuthError, AuthService, LocalPasswordProvider, merged_cfg, public_user, MIN_SECRET_LEN,
                         ROLES, norm_role, verify_password, change_password)
from memory.store_factory import open_store, store_kind
from memory.writer import BackgroundWriter

log = logging.getLogger("auth_api")
BASE = Path(__file__).resolve().parent
COOKIE_NAME = "neually_rt"

bp = Blueprint("auth_api", __name__)
_get_config = lambda: {}          # noqa: E731 — api8018 gán qua init()
_init_lock = threading.Lock()
_svc = {"service": None, "provider": None, "writer": None, "err": None, "fail_at": 0.0}
STORE_RETRY_S = 30          # [M4] kho (Mongo) không kết nối được → thử lại sau chừng này giây (không chờ 5 s mỗi request)


_hooks = {"forget": None, "programs": None}     # [M3] api8018 gắn: xóa trạng thái slot trong RAM khi hội thoại / tài khoản bị xóa


def init(get_config_fn, forget_fn=None):
    global _get_config
    _get_config = get_config_fn
    _hooks["forget"] = forget_fn


def set_programs_fn(fn):
    """[m5] api8018 gắn: {mã ngành: tên} từ registry (để kiểm program_code và đưa danh sách lên form hồ sơ)."""
    _hooks["programs"] = fn


def _programs() -> dict:
    try:
        return dict(_hooks["programs"]() or {}) if _hooks["programs"] else {}
    except Exception:
        return {}


def _forget(user_id, session_id=None):
    try:
        if _hooks["forget"]:
            _hooks["forget"](user_id, session_id)
    except Exception as e:          # pragma: no cover
        log.warning(f"[M3] không xóa được trạng thái RAM: {type(e).__name__}")


def _mem_cfg() -> dict:
    c = (_get_config() or {}).get("memory")
    return c if isinstance(c, dict) else {}


def auth_cfg() -> dict:
    return merged_cfg((_get_config() or {}).get("auth"))


def auth_enabled() -> bool:
    if os.getenv("MEMORY_AUTH_ENABLE") == "1":
        return True
    return _mem_cfg().get("enable_auth") is True


def cookie_mode() -> bool:
    return os.getenv("MEMORY_REFRESH_COOKIE") == "1"


def data_dir() -> Path:
    d = os.getenv("MEMORY_DATA_DIR") or str(BASE / "data" / "memory_prod")
    return Path(d)


DEFAULT_SECRET_ENV = "MEMORY_JWT_SECRET"
_SECRET_ENV_RE = re.compile(r"MEMORY_JWT_SECRET[A-Z0-9_]*")


def secret_env_name():
    """Tên biến môi trường chứa khóa JWT (None nếu MEMORY_JWT_SECRET_ENV đặt tên không hợp lệ → fail-closed)."""
    name = (os.getenv("MEMORY_JWT_SECRET_ENV") or DEFAULT_SECRET_ENV).strip()
    if not _SECRET_ENV_RE.fullmatch(name):
        log.warning("[q1] MEMORY_JWT_SECRET_ENV không hợp lệ (chỉ nhận MEMORY_JWT_SECRET*) — tắt đăng nhập")
        return None
    return name


def service():
    """(AuthService, LocalPasswordProvider) hoặc (None, None) nếu thiếu secret — tạo lười, 1 lần."""
    if _svc["service"] is not None:
        return _svc["service"], _svc["provider"]
    with _init_lock:
        if _svc["service"] is None:
            name = secret_env_name()
            secret = (os.getenv(name) or "") if name else ""
            if len(secret) < MIN_SECRET_LEN:
                _svc["err"] = "missing_secret"
                return None, None
            if name == DEFAULT_SECRET_ENV and data_dir().resolve() != (BASE / "data" / "memory_prod").resolve():
                log.warning("[q1] kho dữ liệu KHÔNG phải memory_prod nhưng dùng khóa JWT production — "
                            "nên đặt MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST")
            c = auth_cfg()
            if _svc["err"] == "store_unavailable" and time.time() - _svc["fail_at"] < STORE_RETRY_S:
                return None, None
            try:
                store = open_store(data_dir(), c["retention_days"], c["audit_retention_days"])
            except Exception as e:           # [M4] Mongo không kết nối được: fail-closed, KHÔNG log URI
                _svc.update(err="store_unavailable", fail_at=time.time())
                log.warning(f"[M4] không mở được kho {store_kind()}: {type(e).__name__}")
                return None, None
            svc = AuthService(store, secret, lambda: (_get_config() or {}).get("auth"))
            _svc["writer"] = BackgroundWriter(periodic=store.purge_expired)
            _svc["provider"] = LocalPasswordProvider(svc)
            _svc["service"] = svc
            _svc["err"] = None
            log.warning(f"[M2] auth bật — store {store_kind()}"
                        + (f" tại {data_dir()}" if store_kind() == "json" else f" (DB {store.db.name})"))
    return _svc["service"], _svc["provider"]


def writer():
    return _svc["writer"]


def _client_ip() -> str:
    import client_ip                     # [y2030] IP thật sau proxy cục bộ (rate limit đăng nhập, audit)
    return client_ip.from_request(request)


def _err(e: AuthError):
    resp = jsonify({"error": e.message, "code": e.code})
    resp.status_code = e.status
    if e.retry_after:
        resp.headers["Retry-After"] = str(e.retry_after)
    return resp


def bearer_token():
    h = request.headers.get("Authorization") or ""
    if h[:7].lower() == "bearer ":
        return h[7:].strip()
    return None


def principal_from_request():
    """Cho /ask, /feedback: (principal|None, AuthError|None).
    Auth tắt → (None, None) bất kể header. Không có Bearer → khách. Bearer sai/hết hạn → lỗi 401 token_expired."""
    if not auth_enabled():
        return None, None
    tok = bearer_token()
    if tok is None:
        return None, None
    svc, _ = service()
    if svc is None:
        return None, AuthError("token_expired", "Đăng nhập chưa sẵn sàng.", 401)
    try:
        return svc.verify_access(tok), None
    except AuthError as e:
        # trang chỉ cần biết "hãy refresh rồi gửi lại" (yêu cầu 08/10: mọi token hỏng/hết hạn → token_expired)
        return None, AuthError("token_expired", e.message, 401)
    except Exception as e:            # [M4] kho lỗi (vd Mongo mất kết nối) — /ask không 500
        log.warning(f"[M4] kho lỗi khi kiểm Bearer: {type(e).__name__}")
        return None, AuthError("token_expired", "Đăng nhập tạm thời không khả dụng.", 401)


ME_RATE_PER_MIN = 60


def _require_access():
    svc, _ = service()
    tok = bearer_token()
    if not tok:
        raise AuthError("unauthorized", "Cần đăng nhập.", 401)
    try:
        p = svc.verify_access(tok)
    except AuthError as e:
        raise AuthError("token_expired", e.message, 401)
    ok, wait = svc.limiter.hit(("me", p["user_id"]), ME_RATE_PER_MIN, 60)     # [M3] tách khỏi rate limit /ask
    if not ok:
        raise AuthError("rate_limited", "Quá nhiều yêu cầu, vui lòng thử lại sau.", 429, wait)
    return p


@bp.before_request
def _gate():
    if not auth_enabled():
        return jsonify({"error": "Not Found"}), 404
    if request.method == "OPTIONS":
        return None
    svc, _ = service()
    if svc is None:
        if _svc.get("err") == "store_unavailable":          # [M4] kho (Mongo) không kết nối được
            return jsonify({"error": "Dịch vụ tài khoản tạm thời gián đoạn, vui lòng thử lại sau.",
                            "code": "auth_unavailable"}), 503
        return jsonify({"error": "Đăng nhập chưa được cấu hình trên máy chủ.", "code": "auth_unavailable"}), 503
    return None


@bp.errorhandler(Exception)
def _store_error(e):
    """[M4] Lỗi kho (vd Mongo mất kết nối) trong /auth/*, /me*, /admin/users* → 503 JSON (không lộ chi tiết / URI).
    Lỗi HTTP của Flask (404, 405…) giữ nguyên."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    log.warning(f"[M4] lỗi kho/xử lý ở {request.path}: {type(e).__name__}")
    return jsonify({"error": "Dịch vụ tài khoản tạm thời gián đoạn, vui lòng thử lại sau.", "code": "store_unavailable"}), 503


@bp.after_request
def _headers(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Pragma"] = "no-cache"
    if cookie_mode() and request.path.startswith("/auth/"):
        origin = request.headers.get("Origin")
        allowed = [o for o in auth_cfg()["cookie_allowed_origins"] if isinstance(o, str) and o and o != "*"]
        if origin and origin in allowed:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
            resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
            resp.headers["Vary"] = "Origin"
        elif origin:
            # origin lạ: không có Allow-Credentials → trình duyệt chặn đọc phản hồi / không gửi cookie
            resp.headers.pop("Access-Control-Allow-Credentials", None)
    return resp


def _token_response(pair: dict, status: int = 200, extra: dict = None):
    body = dict(pair)
    body.update(extra or {})
    if cookie_mode():
        rt = body.pop("refresh_token", None)
        body.pop("refresh_expires_in", None)
        resp = jsonify(body)
        if rt:
            resp.set_cookie(COOKIE_NAME, rt, max_age=pair.get("refresh_expires_in"), httponly=True, secure=True,
                            samesite="Strict", path="/auth")
    else:
        resp = jsonify(body)
    resp.status_code = status
    return resp


def _refresh_from_request(body: dict):
    if cookie_mode():
        return request.cookies.get(COOKIE_NAME)
    v = body.get("refresh_token")
    return v if isinstance(v, str) else None


def _body() -> dict:
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}


@bp.route("/auth/register", methods=["POST"])
def register():
    svc, prov = service()
    b = _body()
    try:
        u = prov.register(b.get("email"), b.get("password"), b.get("display_name"),
                          b.get("accept_terms"), b.get("accept_data_policy"), _client_ip())
    except AuthError as e:
        return _err(e)
    return _token_response(svc.issue_pair(u, request.headers.get("User-Agent", "")), 201,
                           {"user": public_user(u)})


@bp.route("/auth/login", methods=["POST"])
def login():
    svc, prov = service()
    b = _body()
    try:
        u = prov.authenticate({"email": b.get("email"), "password": b.get("password")}, _client_ip())
    except AuthError as e:
        return _err(e)
    return _token_response(svc.issue_pair(u, request.headers.get("User-Agent", "")), 200,
                           {"user": public_user(u)})


@bp.route("/auth/refresh", methods=["POST"])
def refresh():
    svc, _ = service()
    try:
        pair = svc.refresh(_refresh_from_request(_body()), _client_ip(), request.headers.get("User-Agent", ""))
    except AuthError as e:
        resp = _err(e)
        if cookie_mode() and e.code == "invalid_refresh":
            resp.delete_cookie(COOKIE_NAME, path="/auth", secure=True, httponly=True, samesite="Strict")
        return resp
    return _token_response(pair)


@bp.route("/auth/logout", methods=["POST"])
def logout():
    svc, _ = service()
    svc.logout(_refresh_from_request(_body()), _client_ip())
    resp = jsonify({"ok": True})
    if cookie_mode():
        resp.delete_cookie(COOKIE_NAME, path="/auth", secure=True, httponly=True, samesite="Strict")
    return resp


@bp.route("/auth/logout-all", methods=["POST"])
def logout_all():
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    svc.logout_all(p["user_id"], _client_ip())
    resp = jsonify({"ok": True})
    if cookie_mode():
        resp.delete_cookie(COOKIE_NAME, path="/auth", secure=True, httponly=True, samesite="Strict")
    return resp


@bp.route("/auth/change-password", methods=["POST"])
def change_password_route():
    """[q1] Đổi mật khẩu: Bearer + {old_password, new_password} → cặp token mới; thiết bị khác bị đăng xuất."""
    svc, prov = service()
    try:
        p = _require_access()
        b = _body()
        pair = change_password(prov, p["user_id"], b.get("old_password"), b.get("new_password"), _client_ip(),
                               request.headers.get("User-Agent", ""))
    except AuthError as e:
        return _err(e)
    return _token_response(pair, 200, {"ok": True})


# ============================================================
# [m5] Hồ sơ cá nhân hóa (Q4) — chỉ của user trong JWT; cần đồng ý riêng consent.personalization.
# ============================================================
def _pz_view(u: dict) -> dict:
    from memory import profile as mp
    c = mp.cfg_of(_get_config() or {})
    prof = dict((u or {}).get("profile") or {})
    k = mp.cohort_of(prof.get("entry_year"), c)
    progs = _programs()
    last_year = int(c.get("last_data_year") or time.gmtime().tm_year)
    en = (os.getenv("MEMORY_PERSONALIZATION") == "1" if os.getenv("MEMORY_PERSONALIZATION") in ("0", "1")
          else ((_get_config() or {}).get("personalization") or {}).get("enabled") is True)
    return {"enabled": en, "profile": prof, "cohort": k, "program_name": progs.get(str(prof.get("program_code") or "")),
            "consent_personalization": mp.has_consent(u),
            "suggested_questions": mp.interest_questions(prof, progs, c, last_year) if mp.has_consent(u) else [],
            "options": {"programs": [{"code": a, "name": b} for a, b in sorted(progs.items(), key=lambda x: x[1])],
                        "interests": [{"key": a, "label": b} for a, b in c["interests"].items()],
                        "cohort_base_year": c["cohort_base_year"]}}


@bp.route("/me/profile", methods=["GET", "PUT", "DELETE"])
def me_profile():
    from memory import profile as mp
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    u = svc.store.get_user(p["user_id"])
    if request.method == "GET":
        return jsonify(_pz_view(u))
    if request.method == "DELETE":
        svc.store.update_user(p["user_id"], profile={})
        svc.store.audit(f"user:{p['user_id']}", "profile_delete", ip_hash=svc.ip_hash(_client_ip()))
        return jsonify(_pz_view(svc.store.get_user(p["user_id"])))
    if not mp.has_consent(u):
        return _err(AuthError("consent_required", "Bạn cần bật đồng ý cá nhân hóa trước khi lưu hồ sơ.", 403))
    b = _body()
    try:
        prof = mp.validate_profile(dict((u.get("profile") or {}), **{k: b[k] for k in
                                        ("preferred_name", "entry_year", "program_code", "interests") if k in b}),
                                   _programs(), mp.cfg_of(_get_config() or {}))
    except mp.ProfileError as e:
        return _err(AuthError(e.code, e.message, 400))
    svc.store.update_user(p["user_id"], profile=prof)
    svc.store.audit(f"user:{p['user_id']}", "profile_update", reason=",".join(sorted(k for k in prof if k != "updated_at")),
                    ip_hash=svc.ip_hash(_client_ip()))
    return jsonify(_pz_view(svc.store.get_user(p["user_id"])))


@bp.route("/me/consent/personalization", methods=["POST"])
def me_consent_personalization():
    """{granted: true|false}. Rút đồng ý → XÓA hồ sơ (Q4/Q7)."""
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    g = _body().get("granted")
    if not isinstance(g, bool):
        return _err(AuthError("bad_request", "Thiếu granted (true/false).", 400))
    u = svc.store.get_user(p["user_id"])
    consent = dict(u.get("consent") or {})
    consent["personalization"] = {"granted": g, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "version": auth_cfg()["consent_version"]}
    fields = {"consent": consent}
    if not g:
        fields["profile"] = {}
    svc.store.update_user(p["user_id"], **fields)
    svc.store.audit(f"user:{p['user_id']}", "consent_personalization_on" if g else "consent_personalization_off",
                    ip_hash=svc.ip_hash(_client_ip()))
    return jsonify(_pz_view(svc.store.get_user(p["user_id"])))


@bp.route("/me", methods=["GET"])
def me():
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    return jsonify({"user": public_user(svc.store.get_user(p["user_id"]))})


# ============================================================
# [M3] Lịch sử phía server — chỉ dữ liệu của user trong JWT (không nhận user_id từ request → chặn IDOR);
# id của người khác / không tồn tại → 404 (không lộ tồn tại).
# ============================================================
def _not_found():
    return jsonify({"error": "Không tìm thấy.", "code": "not_found"}), 404


def _conv_item(s: dict) -> dict:
    return {"id": s["_id"], "title": s.get("title") or "", "created_at": s.get("created_at"),
            "updated_at": s.get("updated_at"), "updated_ts": s.get("updated_ts"),
            "message_count": s.get("message_count", 0)}


def _msg_item(m: dict) -> dict:
    out = {"id": m["_id"], "role": m["role"], "content": m.get("content") or "", "created_at": m.get("created_at")}
    if m["role"] == "user":
        out["resolved_question"] = m.get("resolved_question")
    else:
        out["references"] = m.get("references") or []
        out["feedback_value"] = m.get("feedback_value")
        # [thoigian] thời gian trả lời + tên mô hình, để F5 / mở lại hội thoại vẫn hiện số giây (tin cũ không có → None)
        out["latency_ms"] = m.get("latency_ms")
        out["model"] = m.get("model")
    return out


@bp.route("/me/conversations", methods=["GET"])
def conv_list():
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    try:
        limit = max(1, min(100, int(request.args.get("limit", 50))))
        before = float(request.args["before"]) if request.args.get("before") else None
    except ValueError:
        return jsonify({"error": "Tham số không hợp lệ.", "code": "bad_request"}), 400
    items = [_conv_item(s) for s in svc.store.list_sessions(p["user_id"], limit=limit, before_ts=before)]
    return jsonify({"conversations": items, "next_before": items[-1]["updated_ts"] if len(items) == limit else None})


@bp.route("/me/conversations", methods=["DELETE"])
def conv_delete_all():
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    n = svc.store.delete_all_conv(p["user_id"])
    _forget(p["user_id"])
    svc.store.audit(f"user:{p['user_id']}", "delete_all", reason=f"{n} hội thoại", ip_hash=svc.ip_hash(_client_ip()))
    return jsonify({"ok": True, "deleted": n})


@bp.route("/me/conversations/<sid>", methods=["GET", "PATCH", "DELETE"])
def conv_one(sid):
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    uid = p["user_id"]
    s = svc.store.get_session(uid, sid)
    if not s:
        return _not_found()
    if request.method == "GET":
        return jsonify({"conversation": _conv_item(s),
                        "messages": [_msg_item(m) for m in svc.store.list_messages(uid, sid)]})
    if request.method == "PATCH":
        title = _body().get("title")
        if not isinstance(title, str) or not title.strip():
            return jsonify({"error": "Tiêu đề không hợp lệ.", "code": "bad_request"}), 400
        svc.store.rename_session(uid, sid, title)
        return jsonify({"ok": True, "conversation": _conv_item(svc.store.get_session(uid, sid))})
    svc.store.delete_session(uid, sid)
    _forget(uid, sid)
    return jsonify({"ok": True})


@bp.route("/me/export", methods=["GET"])
def export_me():
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    svc.store.audit(f"user:{p['user_id']}", "export", ip_hash=svc.ip_hash(_client_ip()))
    data = svc.store.export_user(p["user_id"], public_user)
    resp = jsonify(data)
    resp.headers["Content-Disposition"] = 'attachment; filename="neually_du_lieu_cua_toi.json"'
    return resp


@bp.route("/me", methods=["DELETE"])
def delete_me():
    """Xóa tài khoản + mọi dữ liệu. Phải nhập lại mật khẩu (giới hạn 5 lần / 15 phút)."""
    svc, _ = service()
    try:
        p = _require_access()
    except AuthError as e:
        return _err(e)
    ok, wait = svc.limiter.hit(("delete_me", p["user_id"]), 5, 900)
    if not ok:
        return _err(AuthError("rate_limited", "Quá nhiều lần thử, vui lòng thử lại sau.", 429, wait))
    u = svc.store.get_user(p["user_id"])
    pw = _body().get("password")
    if not u or not isinstance(pw, str) or not verify_password(pw, u.get("password_hash") or ""):
        return jsonify({"error": "Mật khẩu không đúng.", "code": "bad_password"}), 403
    svc.store.delete_user(p["user_id"])
    _forget(p["user_id"])
    svc.store.audit("system", "delete_account", target=p["user_id"], ip_hash=svc.ip_hash(_client_ip()))
    resp = jsonify({"ok": True})
    if cookie_mode():
        resp.delete_cookie(COOKIE_NAME, path="/auth", secure=True, httponly=True, samesite="Strict")
    return resp


def record_feedback(principal: dict, message_id, value: int, reason: str) -> bool:
    """[M3] /feedback của người đăng nhập → ghi vào tin trả lời của chính họ (lỗi chỉ log)."""
    try:
        svc, _ = service()
        return bool(svc and svc.store.set_feedback(principal["user_id"], message_id, value, reason))
    except Exception as e:
        log.warning(f"[M3] không ghi được phản hồi vào lịch sử: {type(e).__name__}")
        return False


# ============================================================
# [M3] Quản trị tài khoản (trang admin → tab "Người dùng"). Mỗi request PHẢI có CẢ X-API-Key admin (API_AUTH_TOKEN) VÀ
# Bearer của tài khoản đang có vai trò admin (đọc lại từ kho mỗi lần — vai trò trong JWT có thể cũ). Không trả băm mật khẩu,
# token, nội dung hội thoại. Auth tắt → 404 như mọi route của blueprint.
# ============================================================
ADMIN_RATE_PER_MIN = 120


def _require_admin():
    key = os.getenv("API_AUTH_TOKEN") or ""
    if not key:
        raise AuthError("admin_unavailable", "API_AUTH_TOKEN chưa được set — chức năng quản trị bị khóa.", 503)
    if not hmac.compare_digest((request.headers.get("X-API-Key") or "").encode(), key.encode()):
        raise AuthError("unauthorized", "Unauthorized", 401)
    svc, _ = service()
    tok = bearer_token()
    if not tok:
        raise AuthError("unauthorized", "Cần đăng nhập bằng tài khoản quản trị.", 401)
    try:
        p = svc.verify_access(tok)
    except AuthError as e:
        raise AuthError("token_expired", e.message, 401)
    u = svc.store.get_user(p["user_id"])
    if not u or norm_role(u.get("role")) != "admin" or u.get("status") != "active":
        raise AuthError("forbidden", "Chỉ quản trị viên mới dùng được chức năng này.", 403)
    ok, wait = svc.limiter.hit(("admin", u["_id"]), ADMIN_RATE_PER_MIN, 60)
    if not ok:
        raise AuthError("rate_limited", "Quá nhiều yêu cầu, vui lòng thử lại sau.", 429, wait)
    return u


def _admin_item(u: dict, now: float) -> dict:
    return {"id": u["_id"], "email": u.get("email"), "display_name": u.get("display_name") or "",
            "role": norm_role(u.get("role")), "status": u.get("status") or "active",
            "created_at": u.get("created_at"), "last_login_at": u.get("last_login_at"),
            "locked_now": bool(u.get("locked_until") and u["locked_until"] > now)}


@bp.route("/admin/users", methods=["GET"])
def admin_users():
    svc, _ = service()
    try:
        _require_admin()
    except AuthError as e:
        return _err(e)
    now = time.time()
    users = [_admin_item(u, now) for u in svc.store.list_users()]
    counts = {"total": len(users), "active": sum(u["status"] == "active" for u in users),
              "suspended": sum(u["status"] == "suspended" for u in users),
              "pending": sum(u["status"] == "pending" for u in users),
              "admin": sum(u["role"] == "admin" for u in users), "locked_now": sum(u["locked_now"] for u in users),
              "by_role": {r: sum(u["role"] == r for u in users) for r in ROLES}}
    q = (request.args.get("q") or "").strip().lower()[:100]
    role, status = request.args.get("role") or "", request.args.get("status") or ""
    if q:
        users = [u for u in users if q in (u["email"] or "").lower() or q in u["display_name"].lower()]
    if role in ROLES:
        users = [u for u in users if u["role"] == role]
    if status in ("active", "suspended", "pending"):
        users = [u for u in users if u["status"] == status]
    users.sort(key=lambda u: u.get("created_at") or "", reverse=True)
    try:
        size = int(request.args.get("size", 10))
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        return jsonify({"error": "Tham số không hợp lệ.", "code": "bad_request"}), 400
    size = size if size in (10, 20, 50, 100) else 10
    pages = max(1, -(-len(users) // size))
    page = min(page, pages)
    return jsonify({"items": users[(page - 1) * size: page * size], "total": len(users), "page": page, "size": size,
                    "pages": pages, "counts": counts, "roles": list(ROLES)})


def _admin_apply(actor, target_id, body):
    svc, _ = service()
    role = body.get("role") if "role" in body else None
    status = body.get("status") if "status" in body else None
    if role is None and status is None:
        raise AuthError("bad_request", "Thiếu role hoặc status.", 400)
    u = svc.admin_update(actor["_id"], target_id, role=role, status=status, ip=_client_ip())
    if status == "suspended":
        _forget(target_id)            # bị khóa → bỏ luôn trạng thái hội thoại trong RAM
    return _admin_item(u, time.time())


@bp.route("/admin/users/<uid>", methods=["PATCH"])
def admin_user_patch(uid):
    try:
        actor = _require_admin()
        return jsonify({"ok": True, "user": _admin_apply(actor, uid, _body())})
    except AuthError as e:
        return _err(e)


@bp.route("/admin/users/bulk", methods=["POST"])
def admin_users_bulk():
    try:
        actor = _require_admin()
    except AuthError as e:
        return _err(e)
    b = _body()
    ids = b.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 500 or not all(isinstance(x, str) for x in ids):
        return jsonify({"error": "Danh sách tài khoản không hợp lệ.", "code": "bad_request"}), 400
    done, skipped = [], []
    for uid in dict.fromkeys(ids):
        try:
            done.append(_admin_apply(actor, uid, {k: b[k] for k in ("role", "status") if k in b}))
        except AuthError as e:
            skipped.append({"id": uid, "reason": e.message})
    return jsonify({"ok": True, "updated": len(done), "skipped": skipped})
