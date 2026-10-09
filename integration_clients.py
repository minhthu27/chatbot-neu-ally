"""[int1] Client tích hợp tin cậy (vd hệ thống NEUAI của thầy gọi /ask từ máy chủ của họ).

Client gửi header `X-Client-Key`. Danh sách client ở general_config.json khóa `integration.clients`:
    {"name": "neuai", "key_env": "NEUAI_CLIENT_KEY", "enabled": true,
     "rate_per_user_per_min": 15, "rate_total_per_min": 300}
Khóa thật nằm trong .env (biến `key_env`, ≥ 32 ký tự) — KHÔNG ghi vào general_config / git / log.
Client chỉ hoạt động khi enabled VÀ có khóa trong env. Header có mà sai khóa → lỗi (401) để lộ cấu hình sai sớm.

Client đúng khóa: nhớ ngữ cảnh theo (session_id, user) do client gửi — namespace theo tên client và id người dùng ĐÃ BĂM —
không áp chính sách "mời đăng nhập", rate limit theo từng người dùng của client (thay cho theo IP, vì mọi người dùng của
client đi chung 1 IP máy chủ). NEU-Ally KHÔNG lưu văn bản hội thoại của client (client tự lưu), chỉ trạng thái slot trong RAM.
"""
from __future__ import annotations

import hashlib
import hmac
import os

MIN_KEY_LEN = 32
HEADER = "X-Client-Key"
DEFAULTS = {"rate_per_user_per_min": 15, "rate_total_per_min": 300}


class ClientError(Exception):
    def __init__(self, code: str, message: str, status: int = 401):
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


def _clients(cfg: dict) -> list:
    cl = ((cfg or {}).get("integration") or {}).get("clients") or []
    return [c for c in cl if isinstance(c, dict) and c.get("name") and c.get("key_env")]


def active_clients(cfg: dict) -> list:
    """Client đang bật VÀ có khóa hợp lệ trong env."""
    return [c for c in _clients(cfg) if c.get("enabled") is True
            and len(os.getenv(str(c["key_env"])) or "") >= MIN_KEY_LEN]


def client_from_headers(headers, cfg: dict):
    """(client dict | None). Không có header → None (như cũ). Header sai → ClientError."""
    key = headers.get(HEADER)
    if key is None:
        return None
    key = key.strip()
    for c in active_clients(cfg):
        if hmac.compare_digest(key.encode(), (os.getenv(str(c["key_env"])) or "").encode()):
            out = dict(DEFAULTS)
            out.update({k: v for k, v in c.items() if k != "key_env"})
            return out
    raise ClientError("invalid_client_key", "Khóa client tích hợp không hợp lệ.")


def user_ref(client: dict, body: dict) -> str:
    """Id người dùng của client, ĐÃ BĂM (không lưu id gốc). Nhận `user_id` hoặc `user` (NEUAI đang gửi `user`)."""
    uid = body.get("user_id") or body.get("user") or ""
    uid = str(uid).strip()[:200] if isinstance(uid, (str, int)) else ""
    if not uid:
        return "anon"
    return hashlib.sha256(f"{client['name']}:{uid}".encode()).hexdigest()[:16]


def session_key(client: dict, body: dict) -> str:
    sid = body.get("session_id")
    sid = str(sid).strip()[:200] if isinstance(sid, (str, int)) and str(sid).strip() else ""
    return f"{client['name']}:{sid}" if sid else ""
