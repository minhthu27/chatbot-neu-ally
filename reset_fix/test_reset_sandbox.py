#!/usr/bin/env python3
"""Kiểm tra lỗi Reset test trong THƯ MỤC TẠM với dữ liệu GIẢ.

    python test_reset_sandbox.py                       # test conflict_detection.py ở thư mục hiện tại
    python test_reset_sandbox.py /đường/dẫn/conflict_detection.py

KHÔNG đụng dữ liệu thật: file được copy sang /tmp, BASE của nó = thư mục tạm, nên mọi
snapshot/restore chỉ tác động lên dữ liệu giả. Không gọi LLM, không gọi api8018
(xóa API_AUTH_TOKEN, trỏ API8018_BASE_URL sang cổng chết). Xong tự xóa thư mục tạm.

Kịch bản (mô phỏng đúng thao tác của bạn):
  1. Chụp snapshot 'before_test' khi dữ liệu SẠCH.
  2. Test lượt 1 làm bẩn dữ liệu -> bấm Reset lần 1        -> mong đợi: về SẠCH.
  3. Test lượt 2 làm bẩn dữ liệu (chưa chụp lại snapshot) -> bấm Reset lần 2 -> mong đợi: về SẠCH.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

src = Path(sys.argv[1] if len(sys.argv) > 1 else "conflict_detection.py").resolve()
if not src.exists():
    sys.exit(f"Không thấy {src}")

tmp = Path(tempfile.mkdtemp(prefix="reset_sandbox_"))
shutil.copy2(src, tmp / "conflict_detection.py")

chunks = tmp / "data/processed/chunks"
conflict = tmp / "data/processed/conflict"
tables = tmp / "data/processed/tables"
for d in (chunks, conflict, tables):
    d.mkdir(parents=True, exist_ok=True)

CHUNK = chunks / "docA.json"
TABLE = tables / "t.csv"
MANIFEST = conflict / "manifest.json"


def write_state(tag):
    CHUNK.write_text(json.dumps([{"content": f"noi dung {tag}", "metadata": {"trang_thai": "active"}}]), encoding="utf-8")
    TABLE.write_text(f"a,b\n{tag},1\n", encoding="utf-8")
    MANIFEST.write_text(json.dumps({"docA": {"trang_thai_van_ban": "active", "ghi_chu": tag}}), encoding="utf-8")
    (tmp / "registry.json").write_text(json.dumps({"t": {"path": "data/processed/tables/t.csv"}}), encoding="utf-8")


def read_state():
    return json.loads(CHUNK.read_text(encoding="utf-8"))[0]["content"].replace("noi dung ", "")


env = dict(os.environ)
env.pop("API_AUTH_TOKEN", None)
env["API8018_BASE_URL"] = "http://127.0.0.1:9"   # cổng chết: không thể chạm api8018 thật
env["PYTHONIOENCODING"] = "utf-8"


def cd(*args):
    r = subprocess.run([sys.executable, "conflict_detection.py", *args], cwd=tmp, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(f"   [lệnh lỗi] {' '.join(args)}\n{r.stdout[-600:]}\n{r.stderr[-1200:]}")
    return r


def last_line(r):
    lines = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
    return lines[-1] if lines else ""


def reset(label):
    """Mô phỏng _run_reset_test_job: latest-snapshot -> restore-snapshot."""
    latest = last_line(cd("latest-snapshot"))
    print(f"   {label}: latest-snapshot = {latest or '(rỗng)'}")
    if latest:
        cd("restore-snapshot", latest)
    return latest


ok = True
try:
    print(f"Sandbox: {tmp}\nFile test: {src}\n")
    write_state("SACH")
    cd("snapshot", "before_test")
    time.sleep(1.1)

    write_state("BAN_LUOT_1")
    l1 = reset("Reset #1")
    s1 = read_state()
    print(f"   -> dữ liệu sau Reset #1: {s1}")
    p1 = s1 == "SACH"
    ok &= p1
    print(f"   [{'PASS' if p1 else 'FAIL'}] Reset #1 về SACH\n")
    time.sleep(1.1)

    write_state("BAN_LUOT_2")          # test lượt 2, KHÔNG chụp lại snapshot
    l2 = reset("Reset #2")
    s2 = read_state()
    print(f"   -> dữ liệu sau Reset #2: {s2}")
    p2 = s2 == "SACH"
    ok &= p2
    print(f"   [{'PASS' if p2 else 'FAIL'}] Reset #2 về SACH")
    if not p2:
        print("   => LỖI TÁI HIỆN: Reset #2 khôi phục nhầm snapshot tự chụp (trạng thái đã nhiễm test).")

    print("\nDanh sách snapshot trong sandbox:")
    print(cd("list-snapshots").stdout)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("KẾT QUẢ:", "TẤT CẢ PASS" if ok else "CÓ LỖI")
sys.exit(0 if ok else 1)
