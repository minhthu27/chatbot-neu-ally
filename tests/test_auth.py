"""[M2] Xác thực: scrypt (định dạng NEUAI), JWT (hết hạn / sửa / alg:none / sai aud-iss / tv), refresh xoay vòng
+ dùng lại → thu hồi cả họ, khóa sau 5 lần sai, rate limit, miền email, đồng ý, cờ tắt → 404, thiếu secret → 503,
nhánh cookie (HttpOnly/Secure/SameSite=Strict/Path=/auth, CORS theo danh sách). Flask app tối thiểu, không gọi LLM."""
import base64
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import jwt  # noqa: E402
from flask import Flask  # noqa: E402

import auth_api  # noqa: E402
from memory import auth as MA  # noqa: E402
from memory.store import JsonMemoryStore  # noqa: E402

SECRET = "s" * 48
GOOD = "matkhau-thu-123"


def _b64(d: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")


class TestPassword(unittest.TestCase):
    def test_format_and_verify(self):
        h = MA.hash_password(GOOD)
        algo, n, r, p, salt, dk = h.split("$")
        self.assertEqual((algo, n, r, p), ("scrypt", "16384", "8", "1"))
        self.assertEqual((len(salt), len(dk)), (32, 128))           # salt 16 B, khóa 64 B
        self.assertTrue(MA.verify_password(GOOD, h))
        self.assertFalse(MA.verify_password(GOOD + "x", h))
        self.assertFalse(MA.verify_password(GOOD, "bcrypt$..."))
        self.assertFalse(MA.verify_password(GOOD, "scrypt$1048576$8$1$00$00"))   # tham số phình bộ nhớ

    def test_neuai_compatible(self):
        """NEUAI lưu saltHex:hashHex (Node scrypt N=16384,r=8,p=1,keylen 64) → đổi định dạng là dùng được."""
        salt = os.urandom(16)
        dk = hashlib.scrypt(GOOD.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
        neuai = f"{salt.hex()}:{dk.hex()}"
        s_hex, h_hex = neuai.split(":")
        self.assertTrue(MA.verify_password(GOOD, f"scrypt$16384$8$1${s_hex}${h_hex}"))


class _Base(unittest.TestCase):
    cfg_extra: dict = {}
    env_extra: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = {"memory": {"enable_auth": True}, "auth": dict(self.cfg_extra)}
        env = {"MEMORY_JWT_SECRET": SECRET, "MEMORY_DATA_DIR": self.tmp.name, "MEMORY_AUTH_ENABLE": "",
               "MEMORY_REFRESH_COOKIE": ""}
        env.update(self.env_extra)
        self.envp = mock.patch.dict(os.environ, env)
        self.envp.start()
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        auth_api.init(lambda: self.cfg)
        app = Flask(__name__)
        app.register_blueprint(auth_api.bp)
        self.c = app.test_client()

    def tearDown(self):
        self.envp.stop()
        auth_api._svc.update(service=None, provider=None, writer=None, err=None)
        self.tmp.cleanup()

    def reg(self, email="sv.mot@st.neu.edu.vn", pw=GOOD, ip="10.0.0.1", **kw):
        body = {"email": email, "password": pw, "accept_terms": True, "accept_data_policy": True}
        body.update(kw)
        return self.c.post("/auth/register", json=body, environ_base={"REMOTE_ADDR": ip})

    def login(self, email="sv.mot@st.neu.edu.vn", pw=GOOD, ip="10.0.0.1"):
        return self.c.post("/auth/login", json={"email": email, "password": pw}, environ_base={"REMOTE_ADDR": ip})

    def me(self, tok):
        return self.c.get("/me", headers={"Authorization": f"Bearer {tok}"})


class TestFlags(_Base):
    def test_disabled_404(self):
        self.cfg["memory"]["enable_auth"] = False
        for path in ("/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"):
            self.assertEqual(self.c.post(path, json={}).status_code, 404)
        self.assertEqual(self.c.get("/me").status_code, 404)
        self.assertEqual(auth_api.principal_from_request.__name__, "principal_from_request")
        self.assertIsNone(auth_api._svc["service"])                   # không tạo store khi tắt

    def test_env_enables(self):
        self.cfg["memory"]["enable_auth"] = False
        with mock.patch.dict(os.environ, {"MEMORY_AUTH_ENABLE": "1"}):
            self.assertEqual(self.reg().status_code, 201)

    def test_missing_secret_fail_closed(self):
        with mock.patch.dict(os.environ, {"MEMORY_JWT_SECRET": "ngan"}):
            r = self.login()
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.get_json()["code"], "auth_unavailable")

    def test_secret_env_selects_key(self):
        # [q1] bản thử: MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST → token ký bằng khóa production bị từ chối
        other = "t" * 48
        with mock.patch.dict(os.environ, {"MEMORY_JWT_SECRET_ENV": "MEMORY_JWT_SECRET_TEST",
                                          "MEMORY_JWT_SECRET_TEST": other}):
            tok = self.reg().get_json()["access_token"]
            self.assertEqual(self.me(tok).status_code, 200)
            claims = jwt.decode(tok, other, algorithms=["HS256"], audience="neually-chat")
            self.assertEqual(self.me(jwt.encode(claims, SECRET, algorithm="HS256")).status_code, 401)

    def test_secret_env_invalid_name_fail_closed(self):
        for bad in ("LLM_SECKEY", "API_AUTH_TOKEN", "MEMORY_JWT_SECRET_TEST;x"):
            auth_api._svc.update(service=None, provider=None, writer=None, err=None)
            with mock.patch.dict(os.environ, {"MEMORY_JWT_SECRET_ENV": bad, "LLM_SECKEY": "x" * 64,
                                              "API_AUTH_TOKEN": "y" * 64}):
                self.assertEqual(self.login().status_code, 503, bad)


class TestRegisterLogin(_Base):
    def test_register_ok(self):
        r = self.reg(display_name="<b>Minh</b>")
        self.assertEqual(r.status_code, 201)
        j = r.get_json()
        self.assertIn("access_token", j)
        self.assertIn("refresh_token", j)
        self.assertNotIn("password_hash", j["user"])
        self.assertFalse(j["user"]["email_verified"])
        self.assertEqual(j["user"]["consent"]["personalization"]["granted"], False)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertEqual(self.me(j["access_token"]).get_json()["user"]["email"], "sv.mot@st.neu.edu.vn")
        # dữ liệu chỉ nằm trong MEMORY_DATA_DIR; mật khẩu không ở dạng rõ
        raw = (Path(self.tmp.name) / "users.json").read_text(encoding="utf-8")
        self.assertNotIn(GOOD, raw)

    def test_domains(self):
        for e in ("x@gmail.com", "x@neu.edu.vn.evil.com", "x@evilst.neu.edu.vn", "x@ST.NEU.EDU.VN@gmail.com",
                  "a b@st.neu.edu.vn", "x@sub.st.neu.edu.vn"):
            self.assertEqual(self.reg(email=e).get_json().get("code"), "email_domain", e)
        self.assertEqual(self.reg(email="gv.hai@neu.edu.vn").status_code, 201)

    def test_consent_required(self):
        self.assertEqual(self.reg(accept_terms=False).get_json()["code"], "consent_required")
        self.assertEqual(self.reg(accept_data_policy="true").get_json()["code"], "consent_required")

    def test_weak_password_and_dup(self):
        self.assertEqual(self.reg(pw="123456789").get_json()["code"], "weak_password")
        self.assertEqual(self.reg().status_code, 201)
        self.assertEqual(self.reg().status_code, 409)

    def test_self_register_off(self):
        self.cfg["auth"]["self_register"] = False
        self.assertEqual(self.reg().status_code, 403)

    def test_login_generic_error(self):
        self.reg()
        a = self.login(pw="sai-mat-khau-1")
        b = self.login(email="khong.co@st.neu.edu.vn")
        self.assertEqual((a.status_code, b.status_code), (401, 401))
        self.assertEqual(a.get_json(), b.get_json())                 # không lộ email có tồn tại
        self.assertEqual(self.login().status_code, 200)

    def test_lock_after_5(self):
        self.reg()
        codes = [self.login(pw=f"sai-{i}-xxxxxx", ip=f"10.1.0.{i}").get_json()["code"] for i in range(5)]
        self.assertEqual(codes[:4], ["bad_credentials"] * 4)
        self.assertEqual(codes[4], "locked")
        r = self.login(ip="10.1.0.99")                                # đúng mật khẩu vẫn bị khóa
        self.assertEqual((r.status_code, r.get_json()["code"]), (429, "locked"))
        self.assertIn("Retry-After", r.headers)
        # email không tồn tại: cũng khóa y hệt (không lộ tồn tại)
        g = [self.login(email="ma@st.neu.edu.vn", ip=f"10.2.0.{i}").get_json()["code"] for i in range(5)]
        self.assertEqual(g, codes)
        # hết khóa → đăng nhập được
        svc, _ = auth_api.service()
        u = svc.store.find_user_by_email("sv.mot@st.neu.edu.vn")
        svc.store.update_user(u["_id"], locked_until=time.time() - 1)
        self.assertEqual(self.login(ip="10.1.0.98").status_code, 200)
        acts = [a["action"] for a in svc.store.read_audit()]
        self.assertIn("lock", acts)

    def test_rate_limit_ip_and_account(self):
        self.reg()
        r = [self.login(email=f"x{i}@st.neu.edu.vn", ip="10.9.9.9").status_code for i in range(11)]
        self.assertEqual(r[-1], 429)                                   # 10/phút/IP
        r = [self.login(pw=f"sai{i}-xxxxxxx" if i % 2 else GOOD, ip=f"10.8.{i}.1").status_code for i in range(11)]
        self.assertEqual(r[-1], 429)                                   # 10/phút/tài khoản (nhiều IP)


class TestTokens(_Base):
    def setUp(self):
        super().setUp()
        j = self.reg().get_json()
        self.acc, self.ref, self.uid = j["access_token"], j["refresh_token"], j["user"]["_id"]

    def _claims(self, **over):
        now = int(time.time())
        c = {"sub": self.uid, "role": "student", "tv": 0, "jti": "x", "iat": now, "exp": now + 600,
             "iss": "neually", "aud": "neually-chat"}
        c.update(over)
        return {k: v for k, v in c.items() if v is not None}

    def test_good(self):
        self.assertEqual(self.me(self.acc).status_code, 200)

    def test_bad_tokens(self):
        h, p, s = self.acc.split(".")
        cases = {
            "sửa payload": f"{h}.{_b64(self._claims(role='admin'))}.{s}",
            "sửa chữ ký": f"{h}.{p}.{s[:-2]}AA",
            "alg none": f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(self._claims())}.",
            "hết hạn": jwt.encode(self._claims(exp=int(time.time()) - 60), SECRET, algorithm="HS256"),
            "sai aud": jwt.encode(self._claims(aud="neuai"), SECRET, algorithm="HS256"),
            "sai iss": jwt.encode(self._claims(iss="khac"), SECRET, algorithm="HS256"),
            "thiếu tv": jwt.encode(self._claims(tv=None), SECRET, algorithm="HS256"),
            "sai khóa": jwt.encode(self._claims(), "k" * 48, algorithm="HS256"),
            "HS512": jwt.encode(self._claims(), SECRET, algorithm="HS512"),
            "user lạ": jwt.encode(self._claims(sub="0" * 24), SECRET, algorithm="HS256"),
            "rác": "abc.def",
        }
        for name, tok in cases.items():
            r = self.me(tok)
            self.assertEqual(r.status_code, 401, name)
            self.assertEqual(r.get_json()["code"], "token_expired", name)

    def test_refresh_rotation_and_reuse(self):
        r1 = self.c.post("/auth/refresh", json={"refresh_token": self.ref}).get_json()
        self.assertNotEqual(r1["refresh_token"], self.ref)
        self.assertEqual(self.me(r1["access_token"]).status_code, 200)
        r2 = self.c.post("/auth/refresh", json={"refresh_token": r1["refresh_token"]}).get_json()
        # dùng lại token CŨ → 401 + thu hồi cả họ (r2 cũng chết)
        bad = self.c.post("/auth/refresh", json={"refresh_token": self.ref})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": r2["refresh_token"]}).status_code, 401)
        svc, _ = auth_api.service()
        self.assertIn("refresh_reuse", [a["action"] for a in svc.store.read_audit()])
        # refresh lưu băm, không lưu token rõ
        raw = (Path(self.tmp.name) / "refresh_tokens.json").read_text(encoding="utf-8")
        self.assertNotIn(r2["refresh_token"], raw)

    def test_logout_revokes(self):
        self.assertEqual(self.c.post("/auth/logout", json={"refresh_token": self.ref}).status_code, 200)
        self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": self.ref}).status_code, 401)

    def test_logout_all_bumps_tv(self):
        other = self.login().get_json()
        r = self.c.post("/auth/logout-all", headers={"Authorization": f"Bearer {self.acc}"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.me(self.acc).status_code, 401)            # access cũ chết ngay (tv)
        self.assertEqual(self.me(other["access_token"]).status_code, 401)
        self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": other["refresh_token"]}).status_code, 401)

    def test_principal_from_request(self):
        app = Flask("p")
        with app.test_request_context(headers={"Authorization": f"Bearer {self.acc}"}):
            p, e = auth_api.principal_from_request()
            self.assertEqual((p["user_id"], e), (self.uid, None))
        with app.test_request_context():
            self.assertEqual(auth_api.principal_from_request(), (None, None))       # khách
        with app.test_request_context(headers={"Authorization": "Bearer xxx"}):
            p, e = auth_api.principal_from_request()
            self.assertEqual((p, e.code, e.status), (None, "token_expired", 401))
        self.cfg["memory"]["enable_auth"] = False
        with app.test_request_context(headers={"Authorization": "Bearer xxx"}):
            self.assertEqual(auth_api.principal_from_request(), (None, None))       # auth tắt: bỏ qua header


class TestChangePassword(_Base):
    """[q1] POST /auth/change-password."""
    NEW = "matkhau-moi-456"

    def setUp(self):
        super().setUp()
        j = self.reg().get_json()
        self.acc, self.rt, self.uid = j["access_token"], j["refresh_token"], j["user"]["_id"]

    def chpw(self, old, new, tok=None, ip="10.0.0.1"):
        return self.c.post("/auth/change-password", json={"old_password": old, "new_password": new},
                           headers={"Authorization": f"Bearer {tok or self.acc}"}, environ_base={"REMOTE_ADDR": ip})

    def test_ok_rotates_everything(self):
        other = self.login().get_json()
        r = self.chpw(GOOD, self.NEW)
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(self.me(j["access_token"]).status_code, 200)          # thiết bị đang dùng: token mới
        self.assertEqual(self.me(self.acc).status_code, 401)                   # access cũ chết (tv+1)
        self.assertEqual(self.me(other["access_token"]).status_code, 401)
        for rt in (self.rt, other["refresh_token"]):                           # mọi refresh cũ bị thu hồi
            self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": rt}).status_code, 401)
        self.assertEqual(self.c.post("/auth/refresh", json={"refresh_token": j["refresh_token"]}).status_code, 200)
        self.assertEqual(self.login(pw=GOOD).status_code, 401)                 # mật khẩu cũ hết dùng
        self.assertEqual(self.login(pw=self.NEW).status_code, 200)
        acts = [a["action"] for a in auth_api.service()[0].store.read_audit()]
        self.assertIn("change_password", acts)
        u = auth_api.service()[0].store.get_user(self.uid)
        self.assertNotIn(self.NEW, json.dumps(u))

    def test_rejects(self):
        self.assertEqual(self.c.post("/auth/change-password", json={"old_password": GOOD,
                                                                    "new_password": self.NEW}).status_code, 401)
        self.assertEqual(self.chpw(GOOD, self.NEW, tok="xxx").status_code, 401)
        r = self.chpw("sai-mat-khau-1", self.NEW)
        self.assertEqual((r.status_code, r.get_json()["code"]), (400, "bad_old_password"))
        self.assertEqual(self.chpw(GOOD, "ngan").get_json()["code"], "weak_password")
        self.assertEqual(self.chpw(GOOD, GOOD).get_json()["code"], "same_password")
        self.assertEqual(self.chpw(GOOD, {"x": 1}).get_json()["code"], "weak_password")
        self.assertEqual(self.me(self.acc).status_code, 200)                   # thất bại → không đổi gì

    def test_wrong_old_password_locks(self):
        for i in range(5):
            r = self.chpw(f"sai-mat-khau-{i}", self.NEW, ip=f"10.0.1.{i}")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.get_json()["code"], "locked")
        self.assertEqual(self.chpw(GOOD, self.NEW, ip="10.0.2.1").status_code, 429)  # khóa cả khi đúng
        self.assertEqual(self.login(ip="10.0.2.2").status_code, 429)

    def test_rate_limited(self):
        self.cfg["auth"]["change_password_rate_per_hour"] = 2
        self.chpw("sai-1-xxxxxx", self.NEW)
        self.chpw("sai-2-xxxxxx", self.NEW)
        self.assertEqual(self.chpw(GOOD, self.NEW).status_code, 429)


class TestCookieMode(_Base):
    env_extra = {"MEMORY_REFRESH_COOKIE": "1"}
    cfg_extra = {"cookie_allowed_origins": ["https://chat.neu.edu.vn"]}

    def test_cookie_flags_and_cors(self):
        r = self.c.post("/auth/register", json={"email": "c@st.neu.edu.vn", "password": GOOD, "accept_terms": True,
                                                "accept_data_policy": True},
                        headers={"Origin": "https://chat.neu.edu.vn"})
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("refresh_token", r.get_json())
        sc = r.headers["Set-Cookie"]
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/auth"):
            self.assertIn(flag, sc)
        self.assertEqual(r.headers["Access-Control-Allow-Origin"], "https://chat.neu.edu.vn")
        self.assertEqual(r.headers["Access-Control-Allow-Credentials"], "true")
        rt = sc.split(";")[0].split("=", 1)[1]
        r2 = self.c.post("/auth/refresh", json={}, headers={"Cookie": f"{auth_api.COOKIE_NAME}={rt}",
                                                            "Origin": "https://evil.example"})
        self.assertEqual(r2.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Credentials", r2.headers)              # origin lạ
        self.assertNotEqual(r2.headers.get("Access-Control-Allow-Origin"), "https://evil.example")

    def test_wildcard_ignored(self):
        self.cfg["auth"]["cookie_allowed_origins"] = ["*"]
        r = self.c.post("/auth/login", json={}, headers={"Origin": "https://x.example"})
        self.assertNotIn("Access-Control-Allow-Credentials", r.headers)


if __name__ == "__main__":
    unittest.main()
