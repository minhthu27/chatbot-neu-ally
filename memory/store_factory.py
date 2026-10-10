"""[M4] Chọn kho lưu tài khoản / lịch sử: env MEMORY_STORE=json (mặc định) | mongo.
json  → JsonMemoryStore(MEMORY_DATA_DIR)  (production hiện tại)
mongo → MongoMemoryStore(MONGODB_URI, MONGO_DB — mặc định neually_test)
Dùng chung cho auth_api, scripts/mem_*.py, tests/eval/* — để mọi nơi mở ĐÚNG kho mà máy chủ đang dùng."""
from __future__ import annotations

import os


def store_kind() -> str:
    k = (os.getenv("MEMORY_STORE") or "json").strip().lower()
    if k not in ("json", "mongo"):
        raise ValueError("MEMORY_STORE chỉ nhận json | mongo")
    return k


def open_store(data_dir, retention_days: int = 180, audit_retention_days: int = 180, **kw):
    if store_kind() == "mongo":
        from memory.mongo_store import MongoMemoryStore
        return MongoMemoryStore(data_dir, retention_days, audit_retention_days, **kw)
    from memory.store import JsonMemoryStore
    return JsonMemoryStore(data_dir, retention_days, audit_retention_days)
