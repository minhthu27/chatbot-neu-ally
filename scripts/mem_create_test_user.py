#!/usr/bin/env python3
"""[M2] Admin tạo tài khoản thử nội bộ (Q8) — không cần mở đăng ký.

    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python scripts/mem_create_test_user.py \
        --email ten.thu@st.neu.edu.vn [--name "Tên hiển thị"] [--role student|elevated_student|teacher]

Mật khẩu nhập từ stdin (getpass; hoặc 1 dòng qua pipe), KHÔNG in ra. Email phải thuộc miền trong
general_config.json auth.allowed_email_domains. Chạy khi 8923 ĐANG chạy cũng được: store của 8923 thấy users.json
đổi (mtime) thì tự nạp lại, không đè mất tài khoản vừa tạo. Không in mật khẩu / băm.
"""
import argparse
import getpass
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from general_config import get_config  # noqa: E402
from memory.auth import AuthError, AuthService, LocalPasswordProvider, merged_cfg  # noqa: E402
from memory.store_factory import open_store  # noqa: E402  [M4] json | mongo theo MEMORY_STORE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--role", default="student", choices=["student", "elevated_student", "teacher"])   # admin: dùng mem_set_role.py
    a = ap.parse_args()
    ddir = os.getenv("MEMORY_DATA_DIR")
    if not ddir and (os.getenv("MEMORY_STORE") or "json") == "json":
        sys.exit("Thiếu MEMORY_DATA_DIR (vd $PWD/data/memory_test).")
    cfg = merged_cfg(get_config().get("auth"))
    store = open_store(ddir, cfg["retention_days"], cfg["audit_retention_days"])
    # secret giả chỉ để dựng service (script không phát token)
    prov = LocalPasswordProvider(AuthService(store, "x" * 32, lambda: get_config().get("auth")))
    email = prov.normalize_email(a.email)
    if not prov.email_allowed(email):
        sys.exit("Email không thuộc miền cho phép: " + ", ".join(cfg["allowed_email_domains"]))
    if sys.stdin.isatty():
        pw = getpass.getpass("Mật khẩu: ")
        if pw != getpass.getpass("Nhập lại: "):
            sys.exit("Hai lần nhập không khớp.")
    else:
        pw = sys.stdin.readline().rstrip("\n")
    msg = prov.validate_password(pw)
    if msg:
        sys.exit(msg)
    try:
        u = prov.create_account(email, pw, a.name.strip()[:40], actor="admin", role=a.role)
    except AuthError as e:
        sys.exit(e.message)
    print(f"Đã tạo tài khoản id={u['_id']} trong {ddir}")


if __name__ == "__main__":
    main()
