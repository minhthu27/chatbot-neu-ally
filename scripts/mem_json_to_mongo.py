#!/usr/bin/env python3
"""[M4] Chuyển kho JSON (MEMORY_DATA_DIR) → MongoDB (MONGODB_URI trong .env, DB = MONGO_DB, mặc định neually_test).

    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python scripts/mem_json_to_mongo.py            # XEM TRƯỚC (chỉ đọc)
    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python scripts/mem_json_to_mongo.py --apply    # ghi (upsert theo _id)

- Idempotent: chạy lại không nhân đôi (users / refresh / phiên / tin theo `_id`; audit theo băm nội dung).
- Không xóa gì ở JSON lẫn Mongo. Email trùng mà `_id` khác → BỎ QUA bản ghi đó và báo (không ghi đè tài khoản khác).
- Không in URI, email, mật khẩu, token — chỉ in số lượng.
- KHÔNG chạy với DB production khi 8018 đang dùng JSON — chỉ phục vụ chuyển thử / chuyển hẳn khi người dùng quyết.
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from pymongo import ReplaceOne, UpdateOne  # noqa: E402

from memory.mongo_store import DEFAULT_DB, _dt, ensure_indexes, mongo_client  # noqa: E402
from memory.store import list_conv_users, read_conv  # noqa: E402

_DAY = 86400


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--db", default=os.getenv("MONGO_DB") or DEFAULT_DB)
    a = ap.parse_args()
    ddir = os.getenv("MEMORY_DATA_DIR")
    if not ddir:
        sys.exit("Thiếu MEMORY_DATA_DIR (vd $PWD/data/memory_test).")
    d = Path(ddir)
    users = json.loads((d / "users.json").read_text(encoding="utf-8")) if (d / "users.json").exists() else {}
    refresh = (json.loads((d / "refresh_tokens.json").read_text(encoding="utf-8"))
               if (d / "refresh_tokens.json").exists() else {})
    audit = []
    if (d / "audit.jsonl").exists():
        for line in (d / "audit.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                audit.append(json.loads(line))
            except ValueError:
                pass
    sessions, messages = [], []
    for uid in list_conv_users(d / "conv") if (d / "conv").is_dir() else []:
        c = read_conv(d / "conv", uid)
        sessions += list((c.get("sessions") or {}).values())
        messages += list((c.get("messages") or {}).values())
    print(f"Nguồn JSON: users {len(users)} · refresh {len(refresh)} · audit {len(audit)} · phiên {len(sessions)} · "
          f"tin {len(messages)}")

    db = mongo_client()[a.db]
    db.command("ping")
    existing = {u["email"]: u["_id"] for u in db.users.find({}, {"email": 1})}
    conflict = [u for u in users.values() if existing.get(u.get("email")) not in (None, u["_id"])]
    print(f"Đích: DB {a.db} · đã có {len(existing)} tài khoản · trùng email khác _id (bỏ qua): {len(conflict)}")
    skip_uid = {u["_id"] for u in conflict}
    if not a.apply:
        print("XEM TRƯỚC — chưa ghi gì. Thêm --apply để ghi.")
        return
    ensure_indexes(db)
    audit_days = 180
    n = {}
    ops = [ReplaceOne({"_id": u["_id"]}, u, upsert=True) for u in users.values() if u["_id"] not in skip_uid]
    n["users"] = db.users.bulk_write(ops).upserted_count if ops else 0
    ops = [ReplaceOne({"_id": r["_id"]}, dict(r, _ttl=_dt(r["expires_at"])), upsert=True)
           for r in refresh.values() if r.get("user_id") not in skip_uid]
    n["refresh"] = db.refresh_tokens.bulk_write(ops).upserted_count if ops else 0
    ops = []
    for r in audit:
        hid = hashlib.sha256(json.dumps(r, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
        ops.append(UpdateOne({"_id": hid}, {"$setOnInsert": dict(r, _id=hid, _ttl=_dt(r.get("ts", 0) + audit_days * _DAY))},
                             upsert=True))
    n["audit"] = db.audit.bulk_write(ops).upserted_count if ops else 0
    ops = [ReplaceOne({"_id": s["_id"]}, dict(s, _ttl=_dt(s.get("expires_at", 0))), upsert=True)
           for s in sessions if s.get("user_id") not in skip_uid]
    n["sessions"] = db.chat_sessions.bulk_write(ops).upserted_count if ops else 0
    ops = []
    for m in messages:
        if m.get("user_id") in skip_uid:
            continue
        m = {k: v for k, v in m.items() if k != "_v"}
        ops.append(ReplaceOne({"_id": m["_id"]}, dict(m, _ttl=_dt(m.get("expires_at", 0))), upsert=True))
    n["messages"] = 0
    for i in range(0, len(ops), 1000):
        n["messages"] += db.messages.bulk_write(ops[i:i + 1000]).upserted_count
    print("Đã ghi (bản ghi MỚI; bản đã có được cập nhật):", n)
    print("Sau chuyển:", {c: db[c].count_documents({}) for c in ("users", "refresh_tokens", "audit", "chat_sessions",
                                                                 "messages")})


if __name__ == "__main__":
    main()
