"""[m5] Kiểm thử đầu-cuối cá nhân hóa trên bản thử (8923 chạy với MEMORY_PERSONALIZATION=1).

    TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log MEMORY_DATA_DIR=$PWD/data/memory_test \
        .venv/bin/python tests/eval/profile_e2e.py http://127.0.0.1:8923

Tài khoản pz.test@st.neu.edu.vn tạo thẳng vào kho (không tốn lượt đăng ký); mật khẩu ngẫu nhiên trong data/memory_test_creds.json.
Khóa NEUAI đọc từ .env (không in). Mọi /ask gửi eval:true.
"""
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from dotenv import dotenv_values

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))
API = sys.argv[1].rstrip("/")
TRACE_LOG = os.getenv("TRACE_LOG")
DATA_DIR = Path(os.getenv("MEMORY_DATA_DIR") or BASE / "data" / "memory_test")
CREDS = BASE / "data" / "memory_test_creds.json"
NAME = "Pz" + secrets.token_hex(3)          # tên gọi duy nhất → kiểm không lọt vào log
RES = []


def check(name, ok, detail=""):
    RES.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  — {detail}" if detail and not ok else ""))


def call(method, path, body=None, token=None, headers=None):
    h = {"Content-Type": "application/json", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def ask(q, token=None, sid=None, **kw):
    b = {"prompt": q, "eval": True, **kw}
    if sid:
        b["session_id"] = sid
    st, j = call("POST", "/ask", b, token, kw.pop("_headers", None))
    m = j.get("meta") or {}
    return j.get("content_markdown") or "", m, j


def main():
    from memory.store_factory import open_store
    from memory.auth import hash_password
    creds = json.loads(CREDS.read_text()) if CREDS.exists() else {}
    st = open_store(DATA_DIR)
    email = "pz.test@st.neu.edu.vn"
    creds["pz"] = secrets.token_urlsafe(18)
    u = st.find_user_by_email(email)
    if u:
        st.update_user(u["_id"], password_hash=hash_password(creds["pz"]), profile={},
                       consent=dict(u.get("consent") or {}, personalization={"granted": False}))
    else:
        st.create_user(email, hash_password(creds["pz"]), "Pz test")
    CREDS.write_text(json.dumps(creds))
    os.chmod(CREDS, 0o600)
    s, j = call("POST", "/auth/login", {"email": email, "password": creds["pz"]})
    if s != 200:
        sys.exit(f"Không đăng nhập được: {s} {j.get('code')}")
    tok = j["access_token"]

    # 1. chưa đồng ý → không dùng hồ sơ
    a, m, _ = ask("Học phí khóa em là bao nhiêu?", tok)
    check("chưa đồng ý: 'khóa em' → nhắc nêu rõ / điền hồ sơ (không đoán)", "Hồ sơ của tôi" in a and not m.get("resolved_question"), a[:120])
    s, j = call("PUT", "/me/profile", {"entry_year": 2026}, tok)
    check("chưa đồng ý: không lưu được hồ sơ (403)", s == 403, s)

    # 2. bật đồng ý + hồ sơ K68, Marketing
    call("POST", "/me/consent/personalization", {"granted": True}, tok)
    s, j = call("PUT", "/me/profile", {"entry_year": 2026, "program_code": "7340115", "preferred_name": NAME,
                                       "interests": ["tuyen_sinh", "hoc_phi"]}, tok)
    check("lưu hồ sơ: K68, Marketing, gợi ý theo sở thích", s == 200 and j.get("cohort") == 68
          and j.get("program_name") == "Marketing" and len(j.get("suggested_questions") or []) == 2, (s, j.get("cohort")))
    a, m, _ = ask("Học phí khóa em là bao nhiêu?", tok)
    check("'học phí khóa em' → khóa 68, 880.000, (theo hồ sơ)",
          "khóa 68" in (m.get("resolved_question") or "") and "880.000" in a and m.get("resolved_from_profile"),
          (m.get("resolved_question"), a[:80]))
    a, m, _ = ask("Điểm chuẩn ngành em năm 2024", tok)
    check("'điểm chuẩn ngành em năm 2024' → Marketing 27.78", "Marketing" in (m.get("resolved_question") or "")
          and "27.78" in a, (m.get("resolved_question"), a[:80]))

    # 3. đường 0-LLM / câu đã duyệt KHÔNG đổi khi có hồ sơ
    a1, m1, _ = ask("Điểm chuẩn ngành Marketing năm 2024", tok)
    a0, m0, _ = ask("Điểm chuẩn ngành Marketing năm 2024")
    check("câu 0-LLM: câu trả lời giống hệt khách (hồ sơ không đổi số liệu / chữ)", a1 == a0 and "27.78" in a1)
    a1, m1, _ = ask("Điểm chuẩn CNTT 2025", tok)
    a0, m0, _ = ask("Điểm chuẩn CNTT 2025")
    check("câu đã duyệt (K2): giống hệt nguyên văn", a1 == a0 and m1.get("source") == "approved")

    # 4. học từ hội thoại: chỉ ĐỀ XUẤT
    a, m, _ = ask("Em là sinh viên K66, cho em hỏi điều kiện xét học bổng khuyến khích học tập là gì?", tok)
    check("tự giới thiệu 'K66' → đề xuất lưu entry_year=2024 (chưa lưu)", (m.get("profile_suggestion") or {}).get("entry_year") == 2024)
    s, j = call("GET", "/me/profile", None, tok)
    check("đề xuất KHÔNG tự lưu", (j.get("profile") or {}).get("entry_year") == 2026)

    # 5. rút đồng ý → xóa hồ sơ → không dùng nữa
    s, j = call("POST", "/me/consent/personalization", {"granted": False}, tok)
    check("rút đồng ý → hồ sơ bị xóa", j.get("profile") == {} and not j.get("consent_personalization"))
    a, m, _ = ask("Học phí khóa em là bao nhiêu?", tok)
    check("sau khi rút: 'khóa em' không điền", not m.get("resolved_from_profile") and "880.000" not in a)

    # 6. khách
    a, m, _ = ask("Học phí khóa em là bao nhiêu?")
    check("khách: 'khóa em' → mời nêu rõ / đăng nhập", "đăng nhập" in a and not m.get("resolved_question"), a[:100])

    # 7. NEUAI gửi profile
    k = dotenv_values(BASE / ".env").get("NEUAI_CLIENT_KEY") or ""
    if k:
        a, m, _ = ask("Điểm chuẩn ngành em năm 2024", None, f"pz_{uuid.uuid4().hex[:6]}", user_id="pz_neuai",
                      profile={"entry_year": 2024, "program_code": "7340115"}, _headers={"X-Client-Key": k})
        check("NEUAI gửi profile → điền ngành Marketing", "Marketing" in (m.get("resolved_question") or "") and "27.78" in a,
              (m.get("resolved_question"), a[:80]))
        a, m, _ = ask("Điểm chuẩn ngành em năm 2024", None, f"pz_{uuid.uuid4().hex[:6]}", user_id="pz_neuai",
                      profile={"program_code": "khong-ton-tai"}, _headers={"X-Client-Key": k})
        check("NEUAI profile sai mã ngành → không điền (nhắc nêu rõ)", not m.get("resolved_from_profile"))

    # 8. tên gọi không lọt vào log
    if TRACE_LOG and Path(TRACE_LOG).exists():
        check("tên gọi trong hồ sơ KHÔNG xuất hiện trong log", NAME not in Path(TRACE_LOG).read_text(errors="replace"))
    print(f"== profile_e2e: {sum(RES)}/{len(RES)} PASS")
    sys.exit(0 if all(RES) else 1)


if __name__ == "__main__":
    main()
