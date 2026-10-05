"""Fix bug A — _pho_pks không được track + logic cuối match thiếu bước loại Phó."""
import re
import sys
from pathlib import Path

MEM = Path("multi_entity_matcher.py")
if not MEM.exists():
    sys.exit("Không tìm thấy multi_entity_matcher.py")
src = MEM.read_text(encoding="utf-8")
orig = src


# ───── 1. Thêm track _pho_pks trong _load_all ─────
# Tìm block:
#     if "truong thanh vien" in key:
#         self._truong_thanh_vien_pks.add((table_name, pk_val))
# Chèn thêm track pho NGAY SAU.

old_track = '''                        # [GĐ2-B1] Track "trường thành viên" + "phó"
                        if "truong thanh vien" in key:
                            self._truong_thanh_vien_pks.add((table_name, pk_val))'''

new_track = '''                        # [GĐ2-B1] Track "trường thành viên" + "phó"
                        if "truong thanh vien" in key:
                            self._truong_thanh_vien_pks.add((table_name, pk_val))
                        if key.startswith("pho ") or key.startswith("pho\\t"):
                            self._pho_pks.add((table_name, pk_val))'''

if old_track in src and "_pho_pks.add" not in src:
    src = src.replace(old_track, new_track, 1)
    print("[OK] _load_all: thêm track _pho_pks")
elif "_pho_pks.add" in src:
    print("[OK] _load_all: _pho_pks.add đã có")
else:
    # Fallback: tìm `self._truong_thanh_vien_pks.add((table_name, pk_val))`
    anchor = "self._truong_thanh_vien_pks.add((table_name, pk_val))"
    if anchor in src:
        src = src.replace(
            anchor,
            anchor + "\n                        if key.startswith(\"pho \") or key.startswith(\"pho\\t\"):\n                            self._pho_pks.add((table_name, pk_val))",
            1,
        )
        print("[OK] _load_all: thêm track _pho_pks (fallback)")
    else:
        sys.exit("[FAIL] Không tìm thấy anchor track truong_thanh_vien.")


# ───── 2. Thêm bước "loại Phó" vào đầu logic cuối match() ─────
# Tìm block bắt đầu bằng `has_truong = self._has_truong_cu_the(q_norm)`
# và chèn bước loại Phó NGAY TRƯỚC đó.

old_start = '''        has_truong = self._has_truong_cu_the(q_norm)'''

new_start = '''        # [GĐ2-B1-v3fix] Loại Phó nếu câu hỏi KHÔNG có "pho" (word).
        # Áp cho MỌI nhánh (kể cả có "trường X" hoặc "trường thành viên").
        q_words = q_norm.split()
        if "pho" not in q_words:
            hits = [h for h in hits if (h.table, h.pk) not in self._pho_pks]

        has_truong = self._has_truong_cu_the(q_norm)'''

if "q_words = q_norm.split" in src and "if \"pho\" not in q_words" in src:
    print("[OK] match() cuối: bước loại Phó đã có")
elif old_start in src:
    # Chỉ replace lần xuất hiện ĐẦU TIÊN (đảm bảo là trong match())
    n = src.count(old_start)
    if n != 1:
        sys.exit(f"[FAIL] Tìm thấy {n} chỗ `has_truong = ...` (cần 1).")
    src = src.replace(old_start, new_start, 1)
    print("[OK] match() cuối: thêm bước loại Phó")
else:
    sys.exit("[FAIL] Không tìm thấy anchor `has_truong = self._has_truong_cu_the`.")


if src == orig:
    sys.exit("[SKIP] Không có thay đổi.")

MEM.write_text(src, encoding="utf-8")
print(f"\n✅ Fix bug A xong. Backup: {MEM}.batch1v3fix_bak")
Path(f"{MEM}.batch1v3fix_bak").write_text(orig, encoding="utf-8")