"""[GĐ2-B2 / K1] Unit test cho nguồn đã duyệt (source_checksum + admin_api).

Chạy:  python -m pytest tests/test_k1_source.py -v
       (hoặc python -m unittest tests.test_k1_source -v)

KHÔNG phụ thuộc dữ liệu thật: tự tạo registry + CSV nhỏ trong thư mục tạm.
Ca 11-12 import admin_api với API_AUTH_TOKEN giả (đặt trước khi import,
load_dotenv không ghi đè biến đã có) và trỏ BASE/APPROVALS_PATH sang thư
mục tạm — KHÔNG đụng approvals.json / registry.json thật.
"""
import ast
import copy
import json
import os
import re
import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import source_checksum as sc  # noqa: E402


GV_CFG = {
    "path": "tables/giangvien.csv",
    "primary_key": "email",
    "name_columns": ["name"],
    "display_columns": ["name", "position", "department", "mobile"],
    "pii_columns": ["mobile", "email"],
    "hidden_columns": ["department_level"],
    "column_value_aliases": {"position": {"hiệu trưởng": "Giám đốc Đại học"}},
    "extra_instructions": "Trả lời ngắn gọn.",
}
NG_CFG = {
    "path": "tables/nganh.csv",
    "primary_key": "Manganh",
    "name_columns": ["TenNganh"],
    "display_columns": ["Manganh", "TenNganh", "Nam", "DiemChuan", "PhuongThuc"],
    "pii_columns": [],
    "hidden_columns": [],
    "column_value_aliases": {},
    "extra_instructions": "",
}


def gv_df():
    return pd.DataFrame([
        {"email": "thobd@neu.edu.vn", "name": "Bùi Đức Thọ",
         "position": "Bí thư Đảng ủy - Giám đốc Đại học", "department": "Ban Giám đốc",
         "mobile": "0986426633", "department_level": r"C:\x\y", "Unnamed: 9": ""},
        {"email": "a@neu.edu.vn", "name": "Nguyễn Văn A", "position": "Giảng viên",
         "department": "Khoa Toán", "mobile": "0912345678",
         "department_level": "", "Unnamed: 9": ""},
    ])


def ng_df():
    rows = []
    for nam, diem in [(2023, "26.5"), (2024, "27.1"), (2025, "27.4")]:
        for pt in ("Chuẩn", "Đánh giá năng lực"):
            rows.append({"Manganh": "7480201", "TenNganh": "Công nghệ thông tin",
                         "Nam": nam, "DiemChuan": diem, "PhuongThuc": pt})
    rows.append({"Manganh": "7340101", "TenNganh": "Quản trị kinh doanh",
                 "Nam": 2025, "DiemChuan": "26.0", "PhuongThuc": "Chuẩn"})
    return pd.DataFrame(rows)


def load_hash_pii_from_api8018():
    """Lấy _hash_pii + 2 regex từ api8018.py bằng AST (không import api8018 —
    import sẽ nạp FAISS/Ollama)."""
    src = (ROOT / "api8018.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    wanted = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in ("_PII_TRACE_RE_EMAIL", "_PII_TRACE_RE_PHONE")
                for t in node.targets):
            wanted.append(node)
        if isinstance(node, ast.FunctionDef) and node.name == "_hash_pii":
            wanted.append(node)
    mod = ast.Module(body=wanted, type_ignores=[])
    ns = {"re": re, "hashlib": hashlib}
    exec(compile(mod, "api8018_hash_pii", "exec"), ns)
    return ns["_hash_pii"]


class TestChecksum(unittest.TestCase):
    PK = "thobd@neu.edu.vn"

    def cs(self, cfg=None, df=None):
        return sc.rows_checksum("giangvien", cfg or GV_CFG,
                                gv_df() if df is None else df, self.PK)["checksum"]

    # 1
    def test_01_checksum_on_dinh(self):
        a = sc.rows_checksum("giangvien", GV_CFG, gv_df(), self.PK)
        b = sc.rows_checksum("giangvien", copy.deepcopy(GV_CFG), gv_df(), self.PK)
        self.assertEqual(a, b)
        self.assertRegex(a["checksum"], r"^[0-9a-f]{64}$")
        self.assertEqual(a["rows_count"], 1)
        self.assertEqual(a["checksum_v"], sc.CHECKSUM_V)
        # Đảo thứ tự dòng trong CSV không đổi checksum
        self.assertEqual(a["checksum"], self.cs(df=gv_df().iloc[::-1]))

    # 2
    def test_02_khong_doi_khi_sua_hidden_hoac_unnamed(self):
        base = self.cs()
        df = gv_df(); df.loc[0, "department_level"] = "D:\\khac"
        self.assertEqual(base, self.cs(df=df))
        df = gv_df(); df.loc[0, "Unnamed: 9"] = "rác"
        self.assertEqual(base, self.cs(df=df))
        # Sửa dòng CỦA NGƯỜI KHÁC cũng không ảnh hưởng checksum của pk này
        df = gv_df(); df.loc[1, "position"] = "Trưởng khoa"
        self.assertEqual(base, self.cs(df=df))

    # 3
    def test_03_doi_khi_sua_cot_hien_thi(self):
        df = gv_df(); df.loc[0, "position"] = "Giám đốc Đại học"
        self.assertNotEqual(self.cs(), self.cs(df=df))

    # 4
    def test_04_doi_khi_sua_aliases(self):
        cfg = copy.deepcopy(GV_CFG)
        cfg["column_value_aliases"]["position"]["phó hiệu trưởng"] = "Phó Giám đốc"
        self.assertNotEqual(self.cs(), self.cs(cfg=cfg))

    # 5
    def test_05_doi_khi_sua_pii_columns_chi_ten_cot(self):
        cfg = copy.deepcopy(GV_CFG)
        cfg["pii_columns"] = ["email"]            # bỏ mobile khỏi PII
        self.assertNotEqual(self.cs(), self.cs(cfg=cfg))
        # Giá trị PII KHÔNG được băm: đổi SĐT (cột PII) -> checksum giữ nguyên
        df = gv_df(); df.loc[0, "mobile"] = "0900000000"
        self.assertEqual(self.cs(), self.cs(df=df))

    # 6
    def test_06_doi_khi_sua_extra_instructions(self):
        cfg = copy.deepcopy(GV_CFG)
        cfg["extra_instructions"] = "Trả lời chi tiết."
        self.assertNotEqual(self.cs(), self.cs(cfg=cfg))

    # 7
    def test_07_values_used_khong_chua_pii(self):
        rows = sc.select_pk_rows(gv_df(), GV_CFG, self.PK)   # bảng GỐC, còn cột PII
        mv = sc.masked_values(rows, GV_CFG, 20)
        blob = json.dumps(mv, ensure_ascii=False)
        self.assertNotIn("0986426633", blob)
        self.assertNotIn("thobd@neu.edu.vn", blob)
        self.assertNotIn("mobile", mv["columns"])
        self.assertNotIn("department_level", mv["columns"])
        self.assertEqual(mv["values"][0]["position"], "Bí thư Đảng ủy - Giám đốc Đại học")
        # list[dict] đầu vào cũng che như DataFrame
        mv2 = sc.masked_values(rows.to_dict("records"), GV_CFG, 20)
        self.assertEqual(mv["values"], mv2["values"])

    # 8
    def test_08_pk_ref_trung_hash_pii(self):
        _hash_pii = load_hash_pii_from_api8018()
        for v in ["thobd@neu.edu.vn", "0986426633", "986426633", "7480201",
                  "NNA", "", None, "abc@def", "x.y+z@neu.edu.vn"]:
            self.assertEqual(sc.pk_ref(v), _hash_pii(v), msg=repr(v))
        self.assertTrue(sc.pk_ref("thobd@neu.edu.vn").startswith("sha1:"))
        self.assertEqual(sc.resolve_pk_ref(gv_df(), GV_CFG, sc.pk_ref(self.PK)), self.PK)

    # 9
    def test_09_bang_nhieu_dong_moi_dong_cua_pk(self):
        df = ng_df()
        a = sc.rows_checksum("nganh", NG_CFG, df, "7480201")
        self.assertEqual(a["rows_count"], 6)
        # Sửa dòng CUỐI (năm 2025) của pk -> checksum đổi (không còn chỉ iloc[0])
        df2 = ng_df(); idx = df2[(df2.Manganh == "7480201") & (df2.Nam == 2025)].index[-1]
        df2.loc[idx, "DiemChuan"] = "28.0"
        self.assertNotEqual(a["checksum"], sc.rows_checksum("nganh", NG_CFG, df2, "7480201")["checksum"])
        # Sửa ngành KHÁC -> không đổi
        df3 = ng_df(); df3.loc[df3.Manganh == "7340101", "DiemChuan"] = "1"
        self.assertEqual(a["checksum"], sc.rows_checksum("nganh", NG_CFG, df3, "7480201")["checksum"])
        # values_used là list nhiều dict
        mv = sc.masked_values(sc.select_pk_rows(df, NG_CFG, "7480201"), NG_CFG, 20)
        self.assertEqual(len(mv["values"]), 6)
        self.assertTrue(all(isinstance(v, dict) for v in mv["values"]))

    # 10
    def test_10_masked_values_cat_theo_max_rows(self):
        rows = sc.select_pk_rows(ng_df(), NG_CFG, "7480201")
        mv = sc.masked_values(rows, NG_CFG, 4)
        self.assertEqual(len(mv["values"]), 4)
        self.assertTrue(mv["truncated"])
        mv = sc.masked_values(rows, NG_CFG, 6)
        self.assertEqual(len(mv["values"]), 6)
        self.assertFalse(mv["truncated"])
        # max_values_rows đọc từ general_config.json (k1.max_values_rows)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "general_config.json"
            p.write_text(json.dumps({"k1": {"max_values_rows": 7}}), encoding="utf-8")
            self.assertEqual(sc.get_max_values_rows(p), 7)
            p.write_text("{hỏng", encoding="utf-8")
            self.assertEqual(sc.get_max_values_rows(p), sc.DEFAULT_MAX_VALUES_ROWS)


class TestAdminEndpoints(unittest.TestCase):
    """Ca 11-12: Flask test client trên admin_api, dữ liệu tạm."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("API_AUTH_TOKEN", "k1-unit-test-token")
        import admin_api  # noqa: E402
        cls.admin_api = admin_api
        cls.token = admin_api.ADMIN_TOKEN

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="k1test_"))
        (self.tmp / "tables").mkdir()
        gv_df().to_csv(self.tmp / "tables" / "giangvien.csv", index=False)
        ng_df().to_csv(self.tmp / "tables" / "nganh.csv", index=False)
        (self.tmp / "registry.json").write_text(
            json.dumps({"giangvien": GV_CFG, "nganh": NG_CFG}, ensure_ascii=False),
            encoding="utf-8")
        self._orig = (self.admin_api.BASE, self.admin_api.APPROVALS_PATH)
        self.admin_api.BASE = self.tmp
        self.admin_api.APPROVALS_PATH = self.tmp / "approvals.json"
        self.client = self.admin_api.app.test_client()
        self.h = {"X-API-Key": self.token}

    def tearDown(self):
        self.admin_api.BASE, self.admin_api.APPROVALS_PATH = self._orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _current(self, pk):
        cfg = GV_CFG
        df = sc.read_table_csv(self.tmp, cfg)
        return sc.rows_checksum("giangvien", cfg, df, pk)["checksum"]

    # 11
    def test_11_approve_409_khi_checksum_lech(self):
        ref = sc.pk_ref("thobd@neu.edu.vn")
        r = self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "giangvien", "pk": ref, "expected_checksum": "0" * 64})
        self.assertEqual(r.status_code, 409)
        body = r.get_json()
        self.assertEqual(body["current_checksum"], self._current("thobd@neu.edu.vn"))
        self.assertNotIn("0986426633", json.dumps(body, ensure_ascii=False))
        self.assertFalse((self.tmp / "approvals.json").exists())   # 409 không ghi gì

        # Đúng checksum -> 200, trạng thái da_duyet
        good = body["current_checksum"]
        r = self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "giangvien", "pk": ref, "expected_checksum": good,
            "approved_by": "unit-test"})
        self.assertEqual(r.status_code, 200, r.get_json())
        rec = json.loads((self.tmp / "approvals.json").read_text(encoding="utf-8"))[f"giangvien::{ref}"]
        self.assertEqual(rec["display_name"], "Bùi Đức Thọ")
        self.assertEqual(rec["approved_by"], "unit-test")
        r = self.client.post("/admin/source-status", headers=self.h, json={
            "sources": [{"table": "giangvien", "pk": ref, "checksum": good}]})
        it = r.get_json()["items"][0]
        self.assertEqual(it["state"], "da_duyet")
        self.assertFalse(it["answer_stale"])

        # Sửa CSV -> can_duyet_lai + answer_stale
        df = pd.read_csv(self.tmp / "tables" / "giangvien.csv", dtype=str, keep_default_na=False)
        df.loc[df.email == "thobd@neu.edu.vn", "position"] = "Giám đốc Đại học"
        df.to_csv(self.tmp / "tables" / "giangvien.csv", index=False)
        it = self.client.post("/admin/source-status", headers=self.h, json={
            "sources": [{"table": "giangvien", "pk": ref, "checksum": good}]}).get_json()["items"][0]
        self.assertEqual(it["state"], "can_duyet_lai")
        self.assertTrue(it["answer_stale"])

        # Các mã lỗi còn lại
        self.assertEqual(self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "khong_co", "pk": "x", "expected_checksum": good}).status_code, 404)
        self.assertEqual(self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "giangvien", "pk": "sha1:000000000000", "expected_checksum": good}).status_code, 404)
        self.assertEqual(self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "nganh", "pk": None, "scope": "table", "expected_checksum": good}).status_code, 400)
        self.assertEqual(self.client.post("/admin/approve-source", json={}).status_code, 401)

    # 12
    def test_12_approvals_hong_khong_bi_ghi_de(self):
        ap = self.tmp / "approvals.json"
        ap.write_text("{ rác không phải JSON", encoding="utf-8")
        ref = sc.pk_ref("thobd@neu.edu.vn")
        r = self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "giangvien", "pk": ref,
            "expected_checksum": self._current("thobd@neu.edu.vn")})
        self.assertEqual(r.status_code, 500)
        corrupt = list(self.tmp.glob("approvals.json.corrupt.*"))
        self.assertEqual(len(corrupt), 1)
        self.assertEqual(corrupt[0].read_text(encoding="utf-8"), "{ rác không phải JSON")
        self.assertFalse(ap.exists())          # KHÔNG bị ghi đè bằng {} / bản mới
        # Lần gọi sau vẫn từ chối (marker chờ phục hồi thủ công)
        r = self.client.post("/admin/approve-source", headers=self.h, json={
            "table": "giangvien", "pk": ref,
            "expected_checksum": self._current("thobd@neu.edu.vn")})
        self.assertEqual(r.status_code, 500)
        self.assertFalse(ap.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
