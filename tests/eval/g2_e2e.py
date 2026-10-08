"""[G2] Kiểm end-to-end /admin/table-readiness + chặn Áp dụng trên 8924 (bản thử). KHÔNG Áp dụng / Lưu thật:
chỉ gọi apply/update ở các trường hợp CHẮC CHẮN bị chặn (409, trước mọi thao tác ghi). Token đọc từ .env, không in ra."""
import json, os, sys, urllib.request, urllib.error
from dotenv import load_dotenv
load_dotenv()
ADMIN = os.getenv("G2_ADMIN", "http://127.0.0.1:8924").rstrip("/")
TOK = os.getenv("API_AUTH_TOKEN", "")

def post(path, body):
    r = urllib.request.Request(ADMIN + path, method="POST", data=json.dumps(body, ensure_ascii=False).encode(),
                               headers={"Content-Type": "application/json", "X-API-Key": TOK})
    try:
        with urllib.request.urlopen(r, timeout=900) as f: return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

PB = {"description": "Danh sách trung tâm/phòng phục vụ sinh viên (bảng thử G2)", "table_kind": "thuc_the",
      "name_columns": ["ten_phong"], "entity_nouns": ["trung tâm", "phòng"], "pii_columns": [], "hidden_columns": [],
      "column_labels": {"ma_phong": "Mã phòng", "ten_phong": "Tên phòng", "vi_tri": "Vị trí", "gioLamViec": "Giờ làm việc",
                        "so_nhan_su": "Số nhân sự", "chuc_nang_chinh": "Chức năng chính"}, "pii_confirmed": True}
CB = {"description": "Danh sách cán bộ (bảng thử G2)", "table_kind": "nguoi", "name_columns": ["ho_ten"],
      "pii_columns": ["email"], "hidden_columns": [],
      "column_labels": {"ma_cb": "Mã cán bộ", "ho_ten": "Họ tên", "don_vi": "Đơn vị", "chuc_vu": "Chức vụ",
                        "nam_cong_tac": "Năm bắt đầu công tác"}, "pii_confirmed": True}
res, ok = [], True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond); res.append(("PASS" if cond else "FAIL", name, info)); print(res[-1])

c, j = post("/admin/table-readiness", {"mode": "suggest", "table_name": "g2test_phongban", "staging_token": "g2test_phongban.csv", "key_cols": ["ma_phong"]})
check("suggest phongban -> thuc_the + nhãn tách tên cột", c == 200 and j.get("table_kind") == "thuc_the"
      and j["column_labels_suggest"].get("gioLamViec") == "Gio Lam Viec", j.get("column_labels_suggest"))
c, j = post("/admin/table-readiness", {"mode": "suggest", "table_name": "g2test_canbo", "staging_token": "g2test_canbo.csv", "key_cols": ["ma_cb"]})
check("suggest canbo -> nguoi (có cột email)", c == 200 and j.get("table_kind") == "nguoi", j.get("table_kind"))

thin = {**PB, "column_labels": {"ten_phong": "Tên phòng"}, "pii_confirmed": False}
c, j = post("/admin/table-readiness", {"mode": "upload", "table_name": "g2test_phongban", "staging_token": "g2test_phongban.csv", "key_cols": ["ma_phong"], "metadata": thin})
check("thiếu nhãn/PII -> bảng kiểm trượt, không chạy thử", c == 200 and not j["pass"] and "readiness" not in j,
      [i["id"] for i in j.get("checklist", []) if not i["ok"]])
c, j = post("/admin/apply-structured-decisions", {"table_name": "g2test_phongban", "decisions": {"staging_token": "g2test_phongban.csv", "key_cols": ["ma_phong"], "metadata": thin}})
check("Áp dụng khi chưa đạt -> 409", c == 409 and j.get("need_readiness"), j.get("error"))

for tname, meta, pk in (("g2test_phongban", PB, "ma_phong"), ("g2test_canbo", CB, "ma_cb")):
    c, j = post("/admin/table-readiness", {"mode": "upload", "table_name": tname, "staging_token": tname + ".csv", "key_cols": [pk], "metadata": meta})
    rd = j.get("readiness") or {}
    check(f"{tname}: đủ metadata -> ĐẠT ≥ ngưỡng", c == 200 and j.get("pass"),
          {"score": rd.get("score"), "total": rd.get("total"), "fail": (rd.get("failures") or [])[:3], "warn": j.get("warnings")})
    # đổi metadata sau khi ĐẠT -> dấu vân tay khác -> vẫn chặn (không ghi gì)
    c2, j2 = post("/admin/apply-structured-decisions", {"table_name": tname, "decisions": {"staging_token": tname + ".csv", "key_cols": [pk], "metadata": {**meta, "description": meta["description"] + " (sửa)"}}})
    check(f"{tname}: sửa metadata sau khi đạt -> 409", c2 == 409, j2.get("error"))

for t in ("nganh", "giangvien"):
    c, j = post("/admin/table-readiness", {"mode": "existing", "table_name": t})
    rd = j.get("readiness") or {}
    print("INFO existing", t, c, "pass=", j.get("pass"), "thiếu=", [i["msg"] for i in j.get("checklist", []) if not i["ok"]],
          "score=", rd.get("score"), "total=", rd.get("total"), "fail=", (rd.get("failures") or [])[:5])
c, j = post("/admin/update-table-config", {"name": "giangvien", "metadata": {"description": "x"}})
check("Lưu metadata bảng có sẵn khi chưa đạt -> 409", c == 409, j.get("error"))
print("\nTỔNG:", "PASS" if ok else "FAIL", f"{sum(r[0]=='PASS' for r in res)}/{len(res)}")
sys.exit(0 if ok else 1)
