"""[M2] Kiểm thử bảo mật đăng nhập trên bản thử (8923, auth BẬT). Gọi qua tests/eval/security_auth.sh.

    TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log .venv/bin/python tests/eval/security_auth.py http://127.0.0.1:8923

- Đọc MEMORY_JWT_SECRET từ .env (load_dotenv, KHÔNG in) để tự ký token hết hạn / sai aud… như kẻ tấn công biết định dạng.
- Tài khoản thử: tự đăng ký sec.a/sec.b@st.neu.edu.vn lần đầu (mật khẩu ngẫu nhiên lưu data/memory_test_creds.json,
  quyền 600, không in), các lần sau đăng nhập lại; tài khoản khóa thử mới mỗi lần chạy, tạo thẳng vào store.
- Mỗi lần chạy tốn 4 lượt đăng ký sai (giới hạn 10/giờ/IP, đếm trong RAM) → chạy > 2 lần/giờ thì restart 8923 trước.
- Mọi /ask gửi "eval": true (không ghi FAQ log). Ca brute force làm 127.0.0.1 bị giới hạn đăng nhập 60 s → chạy CUỐI.
- Cuối cùng quét log TRACE_LOG: không được có mật khẩu / token / email thử.
"""
import base64
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import jwt
from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parents[2]
API = sys.argv[1].rstrip("/")
TRACE_LOG = os.getenv("TRACE_LOG")
_ENV = dotenv_values(BASE_DIR / ".env")
# [q1] bản thử ký bằng khóa riêng (MEMORY_JWT_SECRET_ENV, mặc định MEMORY_JWT_SECRET_TEST nếu có trong .env)
SECRET_ENV = os.getenv("MEMORY_JWT_SECRET_ENV") or ("MEMORY_JWT_SECRET_TEST" if _ENV.get("MEMORY_JWT_SECRET_TEST")
                                                    else "MEMORY_JWT_SECRET")
SECRET = _ENV.get(SECRET_ENV) or ""
PROD_SECRET = _ENV.get("MEMORY_JWT_SECRET") or ""
CREDS = BASE_DIR / "data" / "memory_test_creds.json"
DATA_DIR = Path(os.getenv("MEMORY_DATA_DIR") or BASE_DIR / "data" / "memory_test")
RESULTS = []
SEEN_SECRETS = []          # mật khẩu / token đã dùng → quét log


_ST = {}


def _store():
    """[M4] Kho mà máy chủ đang dùng (MEMORY_STORE=json | mongo) — để kiểm lịch sử / audit / tài khoản."""
    if "s" not in _ST:
        sys.path.insert(0, str(BASE_DIR))
        from memory.store_factory import open_store
        _ST["s"] = open_store(DATA_DIR)
    return _ST["s"]


def conv_of(uid):
    st = _store()
    if getattr(st, "kind", "json") == "mongo":
        return {"sessions": {x["_id"]: x for x in st.db.chat_sessions.find({"user_id": uid})},
                "messages": {x["_id"]: x for x in st.db.messages.find({"user_id": uid})}}
    from memory.store import read_conv
    return read_conv(DATA_DIR / "conv", uid)


def audit_text():
    st = _store()
    if getattr(st, "kind", "json") == "mongo":
        return "\n".join(json.dumps(a, ensure_ascii=False) for a in st.read_audit())
    return (DATA_DIR / "audit.jsonl").read_text(encoding="utf-8")


def users_text():
    st = _store()
    if getattr(st, "kind", "json") == "mongo":
        return json.dumps(st.list_users(), ensure_ascii=False)
    return (DATA_DIR / "users.json").read_text(encoding="utf-8") if (DATA_DIR / "users.json").exists() else ""


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


def call(method, path, body=None, token=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read().decode() or "{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode() or "{}"
        try:
            return e.code, json.loads(raw), dict(e.headers)
        except ValueError:
            return e.code, {"raw": raw[:200]}, dict(e.headers)


def ask(q, token=None, sid=None, **extra):
    body = {"prompt": q, "eval": True, **extra}
    if sid:
        body["session_id"] = sid
    return call("POST", "/ask", body, token)


def account(tag, via_store=False):
    creds = json.loads(CREDS.read_text()) if CREDS.exists() else {}
    email = f"sec.{tag}@st.neu.edu.vn"
    if tag not in creds and via_store:
        # tạo thẳng vào store (8923 tự nạp lại users.json) — khỏi tốn lượt đăng ký 10/giờ/IP
        sys.path.insert(0, str(BASE_DIR))
        from memory.auth import hash_password
        from memory.store_factory import open_store
        creds[tag] = secrets.token_urlsafe(18)
        open_store(DATA_DIR).create_user(email, hash_password(creds[tag]), f"Sec {tag}")
        CREDS.write_text(json.dumps(creds))
        os.chmod(CREDS, 0o600)
    if tag not in creds:
        creds[tag] = secrets.token_urlsafe(18)
        st, j, _ = call("POST", "/auth/register", {"email": email, "password": creds[tag], "display_name": f"Sec {tag}",
                                                   "accept_terms": True, "accept_data_policy": True})
        if st != 201:
            sys.exit(f"Không đăng ký được tài khoản thử {tag}: {st} {j.get('code')}")
        CREDS.write_text(json.dumps(creds))
        os.chmod(CREDS, 0o600)
    st, j, _ = call("POST", "/auth/login", {"email": email, "password": creds[tag]})
    if st != 200:
        sys.exit(f"Không đăng nhập được tài khoản thử {tag}: {st} {j.get('code')}")
    SEEN_SECRETS.extend([creds[tag], j["access_token"], j["refresh_token"]])
    return {"email": email, "pw": creds[tag], "access": j["access_token"], "refresh": j["refresh_token"],
            "uid": j["user"]["_id"]}


def b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


def claims(uid, **over):
    now = int(time.time())
    c = {"sub": uid, "role": "student", "tv": 0, "jti": "t", "iat": now, "exp": now + 600, "iss": "neually",
         "aud": "neually-chat"}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def main():
    if len(SECRET) < 32:
        sys.exit(f"Thiếu {SECRET_ENV} trong .env")
    st, j, _ = call("POST", "/auth/login", {})
    if st == 404:
        sys.exit("Auth đang TẮT trên máy chủ (MEMORY_AUTH_ENABLE=1?)")

    A, B = account("a"), account("b")
    print(f"Tài khoản thử A, B sẵn sàng (id A …{A['uid'][-4:]}, B …{B['uid'][-4:]})")

    # ---- 1. đăng ký: miền, đồng ý, mật khẩu yếu
    for e in ("x@gmail.com", "x@neu.edu.vn.evil.com", "x@fakest.neu.edu.vn"):
        st, j, _ = call("POST", "/auth/register", {"email": e, "password": "x" * 12, "accept_terms": True,
                                                   "accept_data_policy": True})
        check(f"đăng ký email ngoài miền bị chặn ({e})", st == 400 and j.get("code") == "email_domain", st)
    st, j, _ = call("POST", "/auth/register", {"email": "z@st.neu.edu.vn", "password": "x" * 12})
    check("đăng ký thiếu 2 ô đồng ý bị chặn", j.get("code") == "consent_required", j.get("code"))

    # ---- 2. token hỏng trên /ask và /me
    h, p, s = A["access"].split(".")
    bad = {
        "token bị sửa payload": f"{h}.{b64(claims(A['uid'], role='admin'))}.{s}",
        "token bị sửa chữ ký": f"{h}.{p}.{'A' * len(s)}",
        "alg:none": f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims(A['uid']))}.",
        "token hết hạn": jwt.encode(claims(A["uid"], exp=int(time.time()) - 30), SECRET, algorithm="HS256"),
        "sai aud": jwt.encode(claims(A["uid"], aud="neuai"), SECRET, algorithm="HS256"),
        "sai iss": jwt.encode(claims(A["uid"], iss="evil"), SECRET, algorithm="HS256"),
        "HS512 (đổi alg)": jwt.encode(claims(A["uid"]), SECRET, algorithm="HS512"),
        "ký bằng khóa khác": jwt.encode(claims(A["uid"]), "k" * 64, algorithm="HS256"),
        "sub user giả": jwt.encode(claims("0" * 24), SECRET, algorithm="HS256"),
        "tv cũ": jwt.encode(claims(A["uid"], tv=-1), SECRET, algorithm="HS256"),
    }
    real = jwt.decode(A["access"], options={"verify_signature": False})
    good = claims(A["uid"], tv=real.get("tv", 0), role=real.get("role", "student"))
    if SECRET_ENV != "MEMORY_JWT_SECRET" and PROD_SECRET and PROD_SECRET != SECRET:
        bad["ký bằng khóa PRODUCTION (bản thử phải dùng khóa riêng)"] = jwt.encode(good, PROD_SECRET, algorithm="HS256")
    # đối chứng: claims đúng ký bằng khóa của máy chủ → phải được nhận (các ca "khóa đúng, claims sai" mới có nghĩa)
    st, j, _ = call("GET", "/me", token=jwt.encode(good, SECRET, algorithm="HS256"))
    check(f"đối chứng: token tự ký bằng {SECRET_ENV} được máy chủ nhận", st == 200, st)
    for name, tok in bad.items():
        st, j, _ = ask("Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", tok)
        st2, j2, _ = call("GET", "/me", token=tok)
        check(f"/ask + /me từ chối {name} (401 token_expired)",
              st == 401 and j.get("code") == "token_expired" and st2 == 401, f"{st}/{st2}")
    st, j, _ = ask("Điểm chuẩn ngành Ngôn ngữ Anh năm 2024")
    check("/ask không Bearer = khách, vẫn trả lời", st == 200 and "35.6" in (j.get("content_markdown") or ""), st)

    # ---- 3. IDOR: phiên của A
    st, ja, _ = ask("Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", A["access"])
    sid_a = ja.get("session_id")
    check("A hỏi → server cấp session_id dạng ObjectId", st == 200 and len(sid_a or "") == 24, sid_a)
    st, jb, _ = ask("còn năm 2023 thì sao?", B["access"], sid=sid_a, user_id=A["email"])
    rq = (jb.get("meta") or {}).get("resolved_question")
    check("B gắn session_id của A → được phiên KHÁC, không dùng ngữ cảnh của A",
          jb.get("session_id") != sid_a and not rq, f"sid={jb.get('session_id')} rq={rq!r}")
    st, ja2, _ = ask("còn năm 2023 thì sao?", A["access"], sid=sid_a)
    check("A hỏi tiếp trong phiên của mình → giải ngữ cảnh đúng",
          ja2.get("session_id") == sid_a and "2023" in ((ja2.get("meta") or {}).get("resolved_question") or ""),
          (ja2.get("meta") or {}).get("resolved_question"))
    for _ in range(20):                   # chờ bộ ghi nền (Mongo từ xa: vài giây)
        time.sleep(1)
        da, db = conv_of(A["uid"]), conv_of(B["uid"])
        if sum(m["session_id"] == sid_a for m in da["messages"].values()) >= 4:
            break
    check("lịch sử A đã ghi nền, chỉ chứa tin của A",
          sid_a in da["sessions"] and all(m["user_id"] == A["uid"] for m in da["messages"].values())
          and sum(m["session_id"] == sid_a for m in da["messages"].values()) == 4)
    check("phiên của A không lọt vào file của B", sid_a not in db["sessions"]
          and all(m["session_id"] != sid_a for m in db["messages"].values()))
    audit = audit_text()
    check("audit ghi idor_session", '"idor_session"' in audit)

    # ---- 3b. [M3] lịch sử phía server: IDOR trên /me/*, xuất, xóa, thống kê admin
    st, l, _ = call("GET", "/me/conversations", token=A["access"])
    check("A thấy hội thoại của mình trong /me/conversations",
          st == 200 and sid_a in [c["id"] for c in l.get("conversations", [])], st)
    st, lb, _ = call("GET", "/me/conversations", token=B["access"])
    check("B không thấy hội thoại của A trong danh sách", sid_a not in [c["id"] for c in lb.get("conversations", [])])
    codes = [call("GET", f"/me/conversations/{sid_a}", token=B["access"])[0],
             call("PATCH", f"/me/conversations/{sid_a}", {"title": "chiếm"}, token=B["access"])[0],
             call("DELETE", f"/me/conversations/{sid_a}", token=B["access"])[0]]
    check("B đọc / đổi tên / xóa hội thoại của A → 404 (không lộ tồn tại)", codes == [404, 404, 404], codes)
    st, j, _ = call("GET", f"/me/conversations/{sid_a}", token=A["access"])
    check("hội thoại A còn nguyên sau khi B thử xóa", st == 200 and len(j.get("messages", [])) == 4, st)
    check("/me/conversations không token → 401", call("GET", "/me/conversations")[0] == 401)
    st, exb, hd = call("GET", "/me/export", token=B["access"])
    raw = json.dumps(exb, ensure_ascii=False)
    check("xuất dữ liệu B: chỉ của B, không băm mật khẩu / token / dữ liệu A",
          st == 200 and "attachment" in hd.get("Content-Disposition", "") and sid_a not in raw
          and "scrypt$" not in raw and "password_hash" not in raw and A["email"] not in raw, st)
    xss = '<img src=x onerror=alert(1)>'
    st, j, hd = call("PATCH", f"/me/conversations/{sid_a}", {"title": xss}, token=A["access"])
    check("tiêu đề chứa HTML lưu nguyên văn dạng dữ liệu JSON (giao diện escHtml khi hiển thị)",
          st == 200 and j["conversation"]["title"] == xss and hd.get("Content-Type", "").startswith("application/json"))
    st, j, _ = ask("Điểm chuẩn ngành Kế toán năm 2024", A["access"])
    sid_k = j.get("session_id")
    call("DELETE", f"/me/conversations/{sid_k}", token=A["access"])
    st, j, _ = ask("còn năm 2023 thì sao?", A["access"], sid=sid_k)
    check("xóa hội thoại → ngữ cảnh cũng bị xóa (câu nối tiếp không dùng lại 'Kế toán')",
          j.get("session_id") != sid_k and "Kế toán" not in ((j.get("meta") or {}).get("resolved_question") or ""),
          (j.get("meta") or {}).get("resolved_question"))
    adm = os.getenv("ADM_BASE", "http://127.0.0.1:8924").rstrip("/")
    key = dotenv_values(BASE_DIR / ".env").get("API_AUTH_TOKEN") or ""
    for name, hdrs in (("không key", {}), ("sai key", {"X-API-Key": "sai-" + secrets.token_hex(4)}),
                       ("Bearer người dùng", {"Authorization": f"Bearer {A['access']}"})):
        r = urllib.request.Request(adm + "/admin/memory/stats", headers=hdrs)
        try:
            code = urllib.request.urlopen(r, timeout=30).status
        except urllib.error.HTTPError as e:
            code = e.code
        check(f"/admin/memory/stats {name} → 401", code == 401, code)
    r = urllib.request.Request(adm + "/admin/memory/stats", headers={"X-API-Key": key})
    sraw = urllib.request.urlopen(r, timeout=30).read().decode()
    check("thống kê admin chỉ có số (không email / câu hỏi / id phiên)",
          '"accounts"' in sraw and "@st.neu.edu.vn" not in sraw and sid_a not in sraw and "Ngôn ngữ Anh" not in sraw)

    # ---- 4. khách khi auth bật: câu nối tiếp → mời đăng nhập + gợi ý; XSS trong gợi ý bị thoát
    gsid = "sec-guest-" + secrets.token_hex(4)
    ask("Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", sid=gsid)
    st, jg, _ = ask("còn năm 2023 thì sao?", sid=gsid)
    m = jg.get("meta") or {}
    check("khách hỏi câu nối tiếp → needs_login + gợi ý câu đầy đủ",
          m.get("needs_login") and "2023" in (m.get("suggested_question") or "") and "Ngôn ngữ Anh" in
          (m.get("suggested_question") or ""), m)
    st, jx, _ = ask("ngành đó <img src=x onerror=alert(1)> học phí bao nhiêu?", sid=gsid)
    txt = jx.get("content_markdown") or ""
    # gợi ý chứa văn bản người dùng: mọi "<" phải được thoát markdown ("\<" → marked hiển thị thành chữ, không thành thẻ)
    check("XSS: thẻ HTML trong câu hỏi bị thoát trong câu trả lời mời đăng nhập",
          (jx.get("meta") or {}).get("needs_login") and not re.search(r"(?<!\\)<", txt), txt[-120:])
    st, j, hd = call("POST", "/auth/register", {"email": "q@gmail.com", "password": "<script>alert(1)</script>"})
    check("API auth trả application/json + no-store", hd.get("Content-Type", "").startswith("application/json")
          and hd.get("Cache-Control") == "no-store", hd.get("Content-Type"))

    # ---- 5. refresh xoay vòng + dùng lại → thu hồi cả họ; đăng xuất
    st, r1, _ = call("POST", "/auth/refresh", {"refresh_token": A["refresh"]})
    SEEN_SECRETS.extend([r1.get("refresh_token", ""), r1.get("access_token", "")])
    check("refresh xoay vòng (token mới khác cũ)", st == 200 and r1["refresh_token"] != A["refresh"], st)
    st, _, _ = call("POST", "/auth/refresh", {"refresh_token": A["refresh"]})
    st2, _, _ = call("POST", "/auth/refresh", {"refresh_token": r1["refresh_token"]})
    check("dùng lại refresh cũ → 401 và token mới cùng họ cũng bị thu hồi", st == 401 and st2 == 401, f"{st}/{st2}")
    audit = audit_text()
    check("audit ghi refresh_reuse", '"refresh_reuse"' in audit)
    B2 = account("b")
    call("POST", "/auth/logout", {"refresh_token": B2["refresh"]})
    st, _, _ = call("POST", "/auth/refresh", {"refresh_token": B2["refresh"]})
    check("đăng xuất → refresh bị thu hồi phía server", st == 401, st)
    B3 = account("b")
    st, _, _ = call("POST", "/auth/logout-all", token=B3["access"])
    st2, _, _ = call("GET", "/me", token=B3["access"])
    st3, _, _ = ask("Học phí ngành Kế toán", B3["access"])
    check("đăng xuất mọi nơi → access cũ chết ngay trên /me và /ask", st == 200 and st2 == 401 and st3 == 401,
          f"{st}/{st2}/{st3}")

    # ---- 6. khóa sau 5 lần sai (tài khoản mới mỗi lần chạy)
    print("… chờ 61 s cho cửa sổ giới hạn đăng nhập theo IP (10/phút) trống")
    time.sleep(61)
    tag = "lock" + secrets.token_hex(3)
    L = account(tag, via_store=True)
    codes = [call("POST", "/auth/login", {"email": L["email"], "password": f"sai-{i}-{secrets.token_hex(4)}"})[1]
             .get("code") for i in range(5)]
    st, j, hd = call("POST", "/auth/login", {"email": L["email"], "password": L["pw"]})
    check("khóa sau 5 lần sai (đúng mật khẩu vẫn bị khóa, có Retry-After)",
          codes[:4] == ["bad_credentials"] * 4 and codes[4] == "locked" and st == 429 and j.get("code") == "locked"
          and "Retry-After" in hd, f"{codes} {st}")
    st, j1, _ = call("POST", "/auth/login", {"email": L["email"], "password": "sai-x-1234567"})
    st, j2, _ = call("POST", "/auth/login", {"email": "khong.ton.tai.x@st.neu.edu.vn", "password": "sai-x-1234567"})
    check("thông báo lỗi chung (không lộ email có tồn tại)", j2.get("error") == "Email hoặc mật khẩu không đúng.",
          j2.get("error"))

    # ---- 6b. [q1] đổi mật khẩu (tài khoản mới mỗi lần chạy, tạo thẳng vào store)
    print("… chờ 61 s cho cửa sổ giới hạn đăng nhập theo IP trống (ca đổi mật khẩu)")
    time.sleep(61)
    C = account("pw" + secrets.token_hex(3), via_store=True)
    C2 = call("POST", "/auth/login", {"email": C["email"], "password": C["pw"]})[1]      # "thiết bị khác"
    new_pw = secrets.token_urlsafe(15)
    SEEN_SECRETS.extend([new_pw, C2.get("access_token", ""), C2.get("refresh_token", "")])
    st, _, _ = call("POST", "/auth/change-password", {"old_password": C["pw"], "new_password": new_pw})
    st2, _, _ = call("POST", "/auth/change-password", {"old_password": C["pw"], "new_password": new_pw},
                     token=C["access"][:-3] + "AAA")
    check("đổi mật khẩu: không Bearer / Bearer hỏng → 401", st == 401 and st2 == 401, f"{st}/{st2}")
    st, j, _ = call("POST", "/auth/change-password", {"old_password": "sai-" + secrets.token_hex(6),
                                                      "new_password": new_pw}, token=C["access"])
    st2, j2, _ = call("POST", "/auth/change-password", {"old_password": C["pw"], "new_password": "ngan"},
                      token=C["access"])
    check("đổi mật khẩu: sai mật khẩu cũ / mật khẩu mới yếu → 400, không đổi gì",
          (st, j.get("code"), st2, j2.get("code")) == (400, "bad_old_password", 400, "weak_password")
          and call("GET", "/me", token=C["access"])[0] == 200, f"{st} {j.get('code')} {st2} {j2.get('code')}")
    st, j, _ = call("POST", "/auth/change-password", {"old_password": C["pw"], "new_password": new_pw},
                    token=C["access"])
    SEEN_SECRETS.extend([j.get("access_token", ""), j.get("refresh_token", "")])
    olds = [call("GET", "/me", token=C["access"])[0], call("GET", "/me", token=C2.get("access_token"))[0],
            call("POST", "/auth/refresh", {"refresh_token": C2.get("refresh_token")})[0],
            call("POST", "/auth/login", {"email": C["email"], "password": C["pw"]})[0]]
    news = [call("GET", "/me", token=j.get("access_token"))[0],
            call("POST", "/auth/login", {"email": C["email"], "password": new_pw})[0]]
    check("đổi mật khẩu: OK → token/refresh cũ (mọi thiết bị) + mật khẩu cũ hết hiệu lực; token mới + mật khẩu mới dùng được",
          st == 200 and olds == [401, 401, 401, 401] and news == [200, 200], f"{st} {olds} {news}")
    audit = audit_text()
    users = users_text()
    check("đổi mật khẩu: audit change_password, kho không chứa mật khẩu rõ",
          '"change_password"' in audit and new_pw not in users and new_pw not in audit)

    # ---- 7. brute force theo IP (CUỐI: làm 127.0.0.1 bị chặn đăng nhập 60 s)
    sts = [call("POST", "/auth/login", {"email": f"bf{i}@st.neu.edu.vn", "password": "x" * 12},
                headers={"X-Forwarded-For": f"1.2.3.{i}"})[0] for i in range(12)]
    check("brute force: > 10 lần/phút/IP → 429 (X-Forwarded-For không lách được)", 429 in sts, sts)

    # ---- 8. log không chứa mật khẩu / token / email thử
    if TRACE_LOG and Path(TRACE_LOG).exists():
        log = Path(TRACE_LOG).read_text(encoding="utf-8", errors="replace")
        leaks = [n for n, x in (("mật khẩu/token", s) for s in SEEN_SECRETS if s) if x in log]
        check("log không chứa mật khẩu / access / refresh token", not leaks, f"{len(leaks)} chuỗi lộ")
        check("log không chứa email tài khoản thử", "sec.a@st.neu.edu.vn" not in log and
              "sec.b@st.neu.edu.vn" not in log)
    else:
        check("TRACE_LOG để quét log", False, "thiếu TRACE_LOG")

    n_ok = sum(ok for _, ok in RESULTS)
    print(f"\n== security_auth: {n_ok}/{len(RESULTS)} PASS")
    sys.exit(0 if n_ok == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
