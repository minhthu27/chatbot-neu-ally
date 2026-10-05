#!/usr/bin/env python3
"""Patch lỗi "Reset test khôi phục nhầm snapshot tự chụp".

Chạy tại thư mục dự án (nơi có conflict_detection.py, admin_api.py, frontend/admin.html):

    python apply_reset_patch.py --dry-run     # chỉ kiểm tra, KHÔNG ghi gì
    python apply_reset_patch.py               # áp dụng (tự backup *.bak_resetfix_<time>)
    python apply_reset_patch.py --html path/to/admin.html   # nếu admin.html ở chỗ khác

An toàn:
- Mọi chỗ cần sửa phải khớp ĐÚNG 1 lần, nếu không thì dừng và KHÔNG ghi file nào.
- File .py sau khi sửa được biên dịch thử; lỗi cú pháp thì KHÔNG ghi file nào.
- Chạy lại lần 2 là an toàn (bỏ qua file đã patch).
- Giữ nguyên kiểu xuống dòng (CRLF/LF) của từng file.
"""
import argparse
import py_compile
import shutil
import sys
import tempfile
import time
from pathlib import Path

# ----------------------------------------------------------------------------
# conflict_detection.py
# ----------------------------------------------------------------------------
CD_EDITS = [
    (
        'REGISTRY_PATH_FOR_SNAPSHOT = BASE / "registry.json"\n',
        'REGISTRY_PATH_FOR_SNAPSHOT = BASE / "registry.json"\n'
        '\n'
        '# [FIX RESET] restore_snapshot() TỰ chụp 1 snapshot "phòng bấm nhầm" (trạng thái\n'
        '# TRƯỚC khi khôi phục - tức là trạng thái ĐÃ NHIỄM test) với hậu tố này. Snapshot đó\n'
        '# KHÔNG được coi là "snapshot gần nhất" của Reset test, nếu không lần Reset thứ 2\n'
        '# sẽ khôi phục ngược về trạng thái nhiễm test.\n'
        'SNAPSHOT_SAFETY_TAG = "truoc_khi_restore"\n',
    ),
    (
        '    snapshot_production(nhan="truoc_khi_restore")\n',
        '    snapshot_production(nhan=SNAPSHOT_SAFETY_TAG)\n',
    ),
    (
        'def latest_snapshot_name() -> Optional[str]:\n',
        'def _is_safety_snapshot(name: str) -> bool:\n'
        '    """True nếu là snapshot do restore_snapshot() tự chụp (không phải Admin chụp tay)."""\n'
        '    return name.endswith("_" + SNAPSHOT_SAFETY_TAG)\n'
        '\n'
        '\n'
        'def latest_snapshot_name(include_safety: bool = False) -> Optional[str]:\n',
    ),
    (
        '    ds = sorted((d.name for d in SNAPSHOTS_FOLDER.iterdir() if d.is_dir()))\n'
        '    return ds[-1] if ds else None\n',
        '    # [FIX RESET] Mặc định BỎ QUA snapshot tự chụp trước khi restore. Nếu chỉ còn\n'
        '    # snapshot loại đó thì trả None -> Reset rơi về nhánh "không có snapshot"\n'
        '    # (chỉ dọn test_*), an toàn hơn là khôi phục nhầm trạng thái đã nhiễm test.\n'
        '    ds = sorted(\n'
        '        d.name for d in SNAPSHOTS_FOLDER.iterdir()\n'
        '        if d.is_dir() and (include_safety or not _is_safety_snapshot(d.name))\n'
        '    )\n'
        '    return ds[-1] if ds else None\n',
    ),
    (
        '        name = latest_snapshot_name()\n'
        '        print(name if name else "")\n',
        '        name = latest_snapshot_name(include_safety="--all" in sys.argv[2:])\n'
        '        print(name if name else "")\n',
    ),
    (
        '        print(f"   - {d.name}")\n',
        '        _tag = "   (tự chụp trước khi restore - Reset test bỏ qua)" if _is_safety_snapshot(d.name) else ""\n'
        '        print(f"   - {d.name}{_tag}")\n',
    ),
]
CD_MARKER = "SNAPSHOT_SAFETY_TAG"

# ----------------------------------------------------------------------------
# admin_api.py
# ----------------------------------------------------------------------------
API_EDITS = [
    (
        '    latest = (latest_r.get("stdout") or "").strip()\n',
        '    latest = _parse_snapshot_name(latest_r.get("stdout"))\n',
    ),
    (
        '@app.route("/admin/snapshot", methods=["POST"])\n',
        'def _parse_snapshot_name(stdout):\n'
        '    """Lấy tên snapshot từ stdout của \'conflict_detection.py latest-snapshot\'.\n'
        '    Chỉ nhận dòng đúng dạng YYYYMMDD_HHMMSS[_nhan]; bỏ qua cảnh báo/log lạc vào stdout."""\n'
        '    import re as _re\n'
        '    for ln in reversed((stdout or "").splitlines()):\n'
        '        ln = ln.strip()\n'
        '        if _re.match(r"^\\d{8}_\\d{6}(_\\S+)?$", ln):\n'
        '            return ln\n'
        '    return ""\n'
        '\n'
        '\n'
        '@app.route("/admin/latest-snapshot", methods=["GET"])\n'
        'def latest_snapshot_info():\n'
        '    """[FIX RESET] Cho UI biết Reset test SẼ khôi phục snapshot nào (chỉ đọc, không đổi gì)."""\n'
        '    err = _check_auth()\n'
        '    if err: return err\n'
        '    r = run_cmd([sys.executable, "conflict_detection.py", "latest-snapshot"], timeout=30)\n'
        '    name = _parse_snapshot_name(r.get("stdout")) if r["ok"] else ""\n'
        '    created = None\n'
        '    if name:\n'
        '        try:\n'
        '            created = datetime.strptime(name[:15], "%Y%m%d_%H%M%S").isoformat()\n'
        '        except ValueError:\n'
        '            created = None\n'
        '    return jsonify({"ok": r["ok"], "name": name or None, "created": created})\n'
        '\n'
        '\n'
        '@app.route("/admin/snapshot", methods=["POST"])\n',
    ),
]
API_MARKER = "/admin/latest-snapshot"

# ----------------------------------------------------------------------------
# admin.html
# ----------------------------------------------------------------------------
HTML_EDITS = [
    (
        "async function resetAllTest(){\n"
        "  if(!confirm('RESET TOÀN BỘ TEST?\\n\\n' +\n",
        "async function resetAllTest(){\n"
        "  // [FIX RESET] Hiện rõ snapshot SẼ được khôi phục trước khi hỏi xác nhận.\n"
        "  const _c0 = getCfg();\n"
        "  let _snapLine = '';\n"
        "  try{\n"
        "    const _rs = await fetch(_c0.adminUrl + '/admin/latest-snapshot', {headers:{'X-API-Key': _c0.apiKey}});\n"
        "    const _sd = _rs.ok ? await _rs.json() : null;\n"
        "    if(_sd && _sd.name){\n"
        "      _snapLine = 'SNAPSHOT SẼ KHÔI PHỤC: ' + _sd.name\n"
        "        + (_sd.created ? ' (chụp lúc ' + new Date(_sd.created).toLocaleString('vi-VN') + ')' : '')\n"
        "        + '\\nMọi thay đổi SAU thời điểm này (kể cả dữ liệu thật) sẽ bị ghi đè.\\n\\n';\n"
        "    }else if(_sd){\n"
        "      _snapLine = 'KHÔNG có snapshot nào do bạn chụp tay (snapshot tự chụp trước khi restore không được dùng).\\n\\n';\n"
        "    }\n"
        "  }catch(e){ /* không chặn Reset nếu không lấy được thông tin snapshot */ }\n"
        "  if(!confirm('RESET TOÀN BỘ TEST?\\n\\n' + _snapLine +\n",
    ),
]
HTML_MARKER = "SNAPSHOT SẼ KHÔI PHỤC"


def apply_edits(text, edits, name):
    for i, (old, new) in enumerate(edits, 1):
        n = text.count(old)
        if n != 1:
            raise SystemExit(f"❌ {name}: chỗ sửa #{i} khớp {n} lần (cần đúng 1). "
                             f"File có thể đã khác bản tôi đọc - KHÔNG ghi gì cả.\n   Đoạn cần tìm: {old[:90]!r}")
        text = text.replace(old, new)
    return text


def plan_file(path, edits, marker):
    raw = path.read_bytes()
    crlf = b"\r\n" in raw
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if marker in text:
        print(f"⏭  {path.name}: đã patch trước đó, bỏ qua.")
        return None
    new_text = apply_edits(text, edits, path.name)
    out = new_text.replace("\n", "\r\n") if crlf else new_text
    return out.encode("utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dir", default=".", help="thư mục dự án (mặc định: thư mục hiện tại)")
    ap.add_argument("--html", default=None, help="đường dẫn admin.html nếu không nằm ở frontend/admin.html")
    a = ap.parse_args()
    base = Path(a.dir).resolve()

    html_path = Path(a.html) if a.html else None
    if html_path is None:
        for cand in (base / "frontend" / "admin.html", base / "admin.html"):
            if cand.exists():
                html_path = cand
                break
    targets = [
        (base / "conflict_detection.py", CD_EDITS, CD_MARKER, True),
        (base / "admin_api.py", API_EDITS, API_MARKER, True),
    ]
    if html_path and html_path.exists():
        targets.append((html_path, HTML_EDITS, HTML_MARKER, False))
    else:
        print("⚠️  Không thấy admin.html (dùng --html <đường dẫn>). Bỏ qua phần hộp xác nhận, "
              "2 file .py vẫn sửa được lỗi chính.")

    planned = []
    for path, edits, marker, is_py in targets:
        if not path.exists():
            raise SystemExit(f"❌ Không thấy {path}")
        data = plan_file(path, edits, marker)
        if data is not None:
            planned.append((path, data, is_py))

    # Biên dịch thử các file .py TRƯỚC khi ghi bất cứ thứ gì.
    with tempfile.TemporaryDirectory() as td:
        for path, data, is_py in planned:
            if is_py:
                tmp = Path(td) / path.name
                tmp.write_bytes(data)
                try:
                    py_compile.compile(str(tmp), doraise=True)
                except py_compile.PyCompileError as e:
                    raise SystemExit(f"❌ {path.name} sau khi sửa bị lỗi cú pháp, KHÔNG ghi gì: {e}")

    if a.dry_run:
        for path, _, _ in planned:
            print(f"✅ (dry-run) {path}: các chỗ sửa đều khớp, biên dịch OK.")
        print("Dry-run xong - chưa ghi gì.")
        return

    ts = time.strftime("%Y%m%d_%H%M%S")
    for path, data, _ in planned:
        bak = path.with_name(f"{path.name}.bak_resetfix_{ts}")
        shutil.copy2(path, bak)
        path.write_bytes(data)
        print(f"✅ Đã patch {path.name}  (backup: {bak.name})")
    if planned:
        print("\nBước tiếp: khởi động lại admin_api (để có endpoint mới) và tải lại trang admin (Ctrl+F5).")
        print("Không cần khởi động lại api8018 - patch này không đụng tới nó.")


if __name__ == "__main__":
    main()
