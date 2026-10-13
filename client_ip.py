"""[y2030] IP thật của người dùng khi 8018 đứng sau reverse proxy CỤC BỘ (nginx chatts.neu.edu.vn → 127.0.0.1:8018).

Trước: mọi request qua nginx có remote_addr = 127.0.0.1 → (1) bị coi là "nội bộ": eval:true từ Internet được miễn rate limit,
không ghi FAQ, được tắt cờ A/B / bộ nhớ; (2) mọi người dùng qua proxy chung 1 hạn mức /ask và đăng nhập.
Chỉ tin header khi KẾT NỐI TRỰC TIẾP đến từ proxy tin cậy (mặc định loopback; env TRUSTED_PROXIES="127.0.0.1,::1") —
client gọi thẳng cổng 8018 không giả được IP. CHỈ đọc X-Real-IP (nginx ghi đè bằng $remote_addr, client không giả được);
KHÔNG đọc X-Forwarded-For (client tự thêm được — security_auth "XFF không lách được rate limit")."""
import ipaddress
import os

_DEFAULT_TRUSTED = "127.0.0.1,::1"


def trusted_proxies() -> set:
    return {x.strip() for x in (os.getenv("TRUSTED_PROXIES") or _DEFAULT_TRUSTED).split(",") if x.strip()}


def _valid_ip(s: str) -> str:
    try:
        return str(ipaddress.ip_address((s or "").strip()))
    except ValueError:
        return ""


def resolve(peer: str, headers) -> str:
    """peer = request.remote_addr; headers = request.headers (hoặc dict)."""
    peer = peer or ""
    if peer not in trusted_proxies():
        return peer
    return _valid_ip(headers.get("X-Real-IP") or "") or peer


def from_request(request) -> str:
    return resolve(request.remote_addr or "", request.headers)
