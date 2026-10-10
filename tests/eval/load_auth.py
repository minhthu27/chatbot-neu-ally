"""[M2] Tải: N người dùng ĐĂNG NHẬP hỏi song song, mỗi người 1 ngành khác nhau, rồi hỏi câu nối tiếp.
Kiểm: câu nối tiếp của mỗi người giải đúng ngành CỦA MÌNH (không lẫn slot), lịch sử ghi nền đúng người, đủ tin.

    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python tests/eval/load_auth.py http://127.0.0.1:8923 [N=10]

Tài khoản load.u<i>@st.neu.edu.vn tạo thẳng vào store (không qua /auth/register để khỏi vướng giới hạn 10/giờ/IP;
8923 tự nạp lại users.json). Mật khẩu ngẫu nhiên lưu data/memory_test_creds.json (600), không in.
"""
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))
from memory.auth import hash_password  # noqa: E402
from memory.store_factory import open_store  # noqa: E402  [M4]

API = sys.argv[1].rstrip("/")
N = int(sys.argv[2]) if len(sys.argv) > 2 else 10
DATA_DIR = Path(os.getenv("MEMORY_DATA_DIR") or BASE / "data" / "memory_test")
CREDS = BASE / "data" / "memory_test_creds.json"
NGANH = ["Ngôn ngữ Anh", "Kế toán", "Marketing", "Kiểm toán", "Luật", "Thống kê kinh tế", "Bất động sản",
         "Kinh tế quốc tế", "Quản trị nhân lực", "Bảo hiểm", "Kinh tế đầu tư", "Thương mại điện tử"]


def call(path, body, token=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def ensure_users():
    creds = json.loads(CREDS.read_text()) if CREDS.exists() else {}
    st = open_store(DATA_DIR)
    for i in range(N):
        tag = f"load{i}"
        email = f"load.u{i}@st.neu.edu.vn"
        if tag not in creds or not st.find_user_by_email(email):
            creds[tag] = secrets.token_urlsafe(18)
            if st.find_user_by_email(email):
                st.update_user(st.find_user_by_email(email)["_id"], password_hash=hash_password(creds[tag]))
            else:
                st.create_user(email, hash_password(creds[tag]), f"Load {i}")
    CREDS.write_text(json.dumps(creds))
    os.chmod(CREDS, 0o600)
    return creds


def main():
    creds = ensure_users()
    time.sleep(0.2)
    res = {}

    def user(i):
        email, pw = f"load.u{i}@st.neu.edu.vn", creds[f"load{i}"]
        s, j = call("/auth/login", {"email": email, "password": pw})
        if s != 200:
            res[i] = {"ok": False, "why": f"login {s} {j.get('code')}"}
            return
        tok, ng = j["access_token"], NGANH[i % len(NGANH)]
        t0 = time.time()
        s1, a1 = call("/ask", {"prompt": f"Điểm chuẩn ngành {ng} năm 2024", "eval": True}, tok)
        sid = a1.get("session_id")
        s2, a2 = call("/ask", {"prompt": "còn năm 2023 thì sao?", "eval": True, "session_id": sid}, tok)
        rq = (a2.get("meta") or {}).get("resolved_question") or ""
        others = [x for k, x in enumerate(NGANH[:N]) if k != i % len(NGANH) and x.lower() in rq.lower()]
        res[i] = {"ok": s1 == 200 and s2 == 200 and a2.get("session_id") == sid and ng.lower() in rq.lower()
                  and "2023" in rq and not others,
                  "uid": j["user"]["_id"], "sid": sid, "rq": rq, "sec": round(time.time() - t0, 2)}

    ts = [threading.Thread(target=user, args=(i,)) for i in range(N)]
    t0 = time.time()
    [t.start() for t in ts]
    [t.join() for t in ts]
    wall = time.time() - t0
    st = open_store(DATA_DIR)                        # [M4] đọc đúng kho máy chủ đang dùng (json | mongo)

    def hist(r):
        ms = st.list_messages(r["uid"], r["sid"])
        return len(ms) == 4 and all(m["user_id"] == r["uid"] for m in ms)
    for _ in range(30):                              # chờ bộ ghi nền (Mongo từ xa: vài giây)
        time.sleep(1)
        if all(hist(r) for r in res.values() if r.get("uid")):
            break
    bad = 0
    for i in range(N):
        r = res.get(i) or {"ok": False, "why": "không chạy"}
        if r.get("uid"):
            r["hist_ok"] = hist(r)
            r["ok"] = r["ok"] and r["hist_ok"]
        bad += not r["ok"]
        print(f"{'PASS' if r['ok'] else 'FAIL'} user{i}: {NGANH[i % len(NGANH)]} → {r.get('rq')!r} "
              f"hist={r.get('hist_ok')} {r.get('sec')}s {r.get('why', '')}")
    print(f"== load_auth: {N - bad}/{N} PASS · {N} người song song, {wall:.1f}s")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
