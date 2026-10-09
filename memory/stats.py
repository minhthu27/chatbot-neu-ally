"""[M3] Thống kê tổng hợp cho admin (/admin/memory/stats, Q15) — CHỈ ĐỌC file trong MEMORY_DATA_DIR, chỉ trả SỐ.

Không trả nội dung chat, câu hỏi, tiêu đề, email, id người dùng. Tiến trình admin (8924/8019) gọi hàm này; không dùng
JsonMemoryStore (để không bao giờ ghi vào dữ liệu của tiến trình chatbot).
"""
from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from memory.store import list_conv_users, read_conv

_DAY = 86400


def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def _pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def compute_stats(data_dir, days: int = 14) -> dict:
    d = Path(data_dir)
    now = time.time()
    if not d.is_dir():
        return {"available": False, "reason": "chưa có dữ liệu (MEMORY_DATA_DIR chưa tạo — auth chưa từng bật)"}
    users = _read_json(d / "users.json", {})
    sessions_total = active_7d = 0
    per_day = Counter()
    users_with_conv = 0
    n_user_msgs = n_resolved = 0
    lat = defaultdict(list)
    for uid in list_conv_users(d / "conv") if (d / "conv").is_dir() else []:
        c = read_conv(d / "conv", uid)
        ss = [s for s in (c.get("sessions") or {}).values() if s.get("expires_at", 0) >= now]
        ms = [m for m in (c.get("messages") or {}).values() if m.get("expires_at", 0) >= now]
        if ss:
            users_with_conv += 1
        sessions_total += len(ss)
        active_7d += sum(1 for s in ss if now - s.get("updated_ts", 0) <= 7 * _DAY)
        for m in ms:
            ts = m.get("created_ts", 0)
            if now - ts <= days * _DAY:
                per_day[datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")] += 1
            if m.get("role") == "user":
                n_user_msgs += 1
                if m.get("resolved_question"):
                    n_resolved += 1
            elif m.get("latency_ms") is not None:
                lat[m.get("path") or "?"].append(float(m["latency_ms"]))
    audit = Counter()
    p = d / "audit.jsonl"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            if now - a.get("ts", 0) <= days * _DAY:
                audit[a.get("action", "?")] += 1
    refresh = _read_json(d / "refresh_tokens.json", {})
    return {
        "available": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "accounts": len(users),
        "accounts_locked_now": sum(1 for u in users.values() if (u.get("locked_until") or 0) > now),
        "accounts_with_history": users_with_conv,
        "sessions_total": sessions_total,
        "sessions_active_7d": active_7d,
        "messages_per_day": dict(sorted(per_day.items())),
        "user_turns": n_user_msgs,
        "followup_resolved_pct": round(100 * n_resolved / n_user_msgs, 1) if n_user_msgs else None,
        "latency_ms_by_path": {k: {"n": len(v), "p50": round(statistics.median(v)), "p95": round(_pct(v, 95))}
                               for k, v in sorted(lat.items())},
        "refresh_tokens_active": sum(1 for r in refresh.values() if not r.get("revoked_at")
                                     and r.get("expires_at", 0) >= now),
        "security_events": {k: audit.get(k, 0) for k in ("login", "login_fail", "lock", "refresh_reuse", "idor_session",
                                                         "logout_all", "export", "delete_all", "delete_account")},
    }
