#!/usr/bin/env python3
"""[M3] Admin đổi vai trò tài khoản (student | elevated_student | teacher | admin). Chỉ admin mới vào được trang quản trị khi đăng nhập bật.

    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python scripts/mem_set_role.py --email ten@st.neu.edu.vn --role admin

Đổi vai trò → tăng token_version (mọi phiên đăng nhập cũ của người đó hết hiệu lực, phải đăng nhập lại để nhận quyền mới).
Ghi audit (chỉ id). 8923 đang chạy cũng được (store tự nạp lại users.json).
"""
import argparse
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from memory.auth import ROLES, norm_role  # noqa: E402
from memory.store_factory import open_store  # noqa: E402  [M4] json | mongo theo MEMORY_STORE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--role", required=True, choices=ROLES)
    a = ap.parse_args()
    ddir = os.getenv("MEMORY_DATA_DIR")
    if not ddir and (os.getenv("MEMORY_STORE") or "json") == "json":
        sys.exit("Thiếu MEMORY_DATA_DIR (vd $PWD/data/memory_test).")
    st = open_store(ddir)
    u = st.find_user_by_email(a.email)
    if not u:
        sys.exit("Không có tài khoản với email này.")
    if norm_role(u.get("role")) == a.role:
        print(f"Tài khoản id={u['_id']} đã có vai trò {a.role}.")
        return
    st.update_user(u["_id"], role=a.role, token_version=int(u.get("token_version") or 0) + 1)
    st.revoke_refresh_user(u["_id"])
    st.audit("admin", "set_role", target=u["_id"], reason=f"{u.get('role')} → {a.role}")
    print(f"Đã đổi vai trò id={u['_id']}: {u.get('role')} → {a.role} (phiên cũ đã bị thu hồi, cần đăng nhập lại).")


if __name__ == "__main__":
    main()
