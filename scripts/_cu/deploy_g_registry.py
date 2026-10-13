"""[Đợt G] Chép các khóa đã kiểm thử từ registry staging (release_g) sang registry.json production.

Chỉ THÊM / CẬP NHẬT đúng danh sách khóa dưới đây; khóa khác (do admin sửa trên production) giữ nguyên.
    G_APPLY=0 .venv/bin/python scripts/deploy_g_registry.py   # xem trước
    G_APPLY=1 .venv/bin/python scripts/deploy_g_registry.py   # ghi (deploy_g.sh đã sao lưu registry.json trước)
"""
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SRC = BASE / "release_g/data/staging/gdB/registry_gdB.json"
DST = BASE / "registry.json"
KEYS = {
    "giangvien": ["table_kind", "column_synonyms", "field_order", "field_patterns", "field_sentences", "honorific_rules",
                  "label_lower", "role_subject_column", "unit_suffix_rule", "yesno_fallback_column", "yesno_labels",
                  "yesno_targets"],
    "nganh": ["table_kind", "year_column"],
}
LABELS = {"giangvien": ["degree_year", "academic_title_year"]}     # chỉ thêm nhãn còn thiếu

src = json.loads(SRC.read_text(encoding="utf-8"))
dst = json.loads(DST.read_text(encoding="utf-8"))
changes = []
for t, keys in KEYS.items():
    if t not in dst or t not in src:
        sys.exit(f"Thiếu bảng '{t}' trong registry production hoặc staging -> dừng")
    for k in keys:
        if k in src[t] and dst[t].get(k) != src[t][k]:
            changes.append(f"{t}.{k}: {'thêm' if k not in dst[t] else 'cập nhật'}")
            dst[t][k] = src[t][k]
for t, cols in LABELS.items():
    lab = dst[t].setdefault("column_labels", {})
    for c in cols:
        v = (src[t].get("column_labels") or {}).get(c)
        if v and not lab.get(c):
            lab[c] = v
            changes.append(f"{t}.column_labels.{c} = {v}")
print("Registry production — thay đổi:" if changes else "Registry production đã có đủ khóa (không đổi).")
for c in changes:
    print("  ", c)
if os.getenv("G_APPLY") == "1" and changes:
    tmp = DST.with_suffix(".json.tmp_g")
    tmp.write_text(json.dumps(dst, ensure_ascii=False, indent=2), encoding="utf-8")
    json.loads(tmp.read_text(encoding="utf-8"))
    os.replace(tmp, DST)
    print("  -> đã ghi registry.json")
