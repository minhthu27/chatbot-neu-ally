"""Batch 1 v4 — chỉ match candidate ở "vị trí chính" trong role_key.

Fix bug: "Hiệu trưởng trường thành viên là ai" trả 6 (3 Hiệu + 3 Chánh văn phòng)
vì candidate "truong thanh vien" match mọi role_key chứa cụm đó.
"""
import sys
from pathlib import Path

MEM = Path("multi_entity_matcher.py")
if not MEM.exists():
    sys.exit("Không tìm thấy multi_entity_matcher.py")
src = MEM.read_text(encoding="utf-8")
orig = src


def replace_once(old, new, label):
    global src
    n = src.count(old)
    if n != 1:
        sys.exit(f"[FAIL] {label}: tìm thấy {n} chỗ (cần 1).")
    src = src.replace(old, new, 1)
    print(f"[OK] {label}")


# ───── 1. Thêm helper _candidate_o_vi_tri_chinh sau _contains_word ─────
replace_once(
    '''def _contains_word(s: str, sub: str) -> bool:
    """[GĐ2-B1] True nếu 'sub' xuất hiện trong 's' như 1 CỤM TỪ nguyên vẹn
    (ranh giới từ bằng \\b). Cả 's' và 'sub' PHẢI đã normalize (bỏ dấu,
    lowercase, gộp space).''',
    '''def _candidate_o_vi_tri_chinh(role_key: str, cand: str, q_words: list) -> bool:
    """[GĐ2-B1-v4] True nếu 'cand' xuất hiện trong 'role_key' ở VỊ TRÍ CHÍNH
    (đầu chuỗi / sau dấu '-' / sau 'pho' nếu câu hỏi có 'pho').

    Ngăn candidate vị trí-only (vd 'truong thanh vien') match role_key mà
    cand KHÔNG phải chức danh chính (vd 'chanh van phong (truong thanh vien)')."""
    idx = role_key.find(cand)
    if idx < 0:
        return False
    prefix = role_key[:idx].rstrip()
    if not prefix:
        return True
    if prefix.endswith("-") or prefix.endswith("–"):
        return True
    if prefix.endswith("pho") and "pho" in q_words:
        return True
    return False


def _contains_word(s: str, sub: str) -> bool:
    """[GĐ2-B1] True nếu 'sub' xuất hiện trong 's' như 1 CỤM TỪ nguyên vẹn
    (ranh giới từ bằng \\b). Cả 's' và 'sub' PHẢI đã normalize (bỏ dấu,
    lowercase, gộp space).''',
    "helper _candidate_o_vi_tri_chinh",
)

# ───── 2. best_role_cand vòng 1: thêm check vị trí chính ─────
replace_once(
    '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, cand):
                            continue
                        idx = role_key.find(cand)
                        prefix_words = role_key[:idx].split()
                        if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                            continue
                        best_role_cand = cand''',
    '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, cand):
                            continue
                        if not _candidate_o_vi_tri_chinh(role_key, cand, q_norm.split()):
                            continue
                        best_role_cand = cand''',
    "best_role_cand vòng 1: dùng helper",
)

# ───── 3. best_role_cand vòng 2: thêm check vị trí chính ─────
replace_once(
    '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, best_role_cand):
                            continue
                        idx = role_key.find(best_role_cand)
                        prefix_words = role_key[:idx].split()
                        if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                            continue
                        role_pks.update(self._role_lookup[role_key])''',
    '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, best_role_cand):
                            continue
                        if not _candidate_o_vi_tri_chinh(role_key, best_role_cand, q_norm.split()):
                            continue
                        role_pks.update(self._role_lookup[role_key])''',
    "best_role_cand vòng 2: dùng helper",
)

# ───── 4. combined role+group: dùng helper ─────
replace_once(
    '''                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    idx = role_key.find(cand)
                    prefix_words = role_key[:idx].split()
                    if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                        continue
                    role_pks.update(self._role_lookup[role_key])
                    found = True''',
    '''                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    if not _candidate_o_vi_tri_chinh(role_key, cand, q_norm.split()):
                        continue
                    role_pks.update(self._role_lookup[role_key])
                    found = True''',
    "combined role+group: dùng helper",
)

# ───── 5. single-role path: dùng helper ─────
replace_once(
    '''                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    # QUAN TRỌNG: nếu giá trị THẬT có "phó" ngay trước đoạn khớp
                    # (vd "pho giam doc..." chứa trọn "giam doc..." bên trong) mà
                    # câu hỏi KHÔNG hỏi "phó", đây là khớp SAI - "Giám đốc" và
                    # "Phó giám đốc" là 2 chức vụ khác nhau, không được lẫn.
                    idx = role_key.find(cand)
                    prefix_words = role_key[:idx].split()
                    if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                        continue
                    for table, pk_val in self._role_lookup[role_key]:''',
    '''                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    # [GĐ2-B1-v4] Chỉ match khi candidate ở vị trí chính
                    # (đầu / sau '-' / sau 'pho' nếu câu hỏi có 'pho').
                    if not _candidate_o_vi_tri_chinh(role_key, cand, q_norm.split()):
                        continue
                    for table, pk_val in self._role_lookup[role_key]:''',
    "single-role path: dùng helper",
)


if src == orig:
    sys.exit("[SKIP] Không có thay đổi.")

MEM.write_text(src, encoding="utf-8")
print(f"\n✅ Đã áp Batch 1 v4. Backup: {MEM}.batch1v4_bak")
Path(f"{MEM}.batch1v4_bak").write_text(orig, encoding="utf-8")