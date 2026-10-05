"""Batch 1 v3-final — idempotent patch.

Mỗi block chỉ thêm/sửa nếu CHƯA có. An toàn trên mọi trạng thái file:
gốc, v2, v3-partial, v3-full.

Nhiệm vụ:
  1. Đảm bảo helper _contains_word + _has_truong_cu_the có.
  2. Đảm bảo __init__ có 4 attr: _alias_lookup, _alias_keys,
     _truong_thanh_vien_pks, _pho_pks.
  3. Đảm bảo _load_all:
     - áp alias cho role_columns,
     - track _truong_thanh_vien_pks (position chứa "(truong thanh vien)"),
     - track _pho_pks (position bắt đầu bằng "pho ").
  4. Đảm bảo match() cuối hàm có logic:
     - Loại _pho_pks nếu câu hỏi KHÔNG có "pho".
     - Nếu KHÔNG có "trường X"/"trường thành viên":
         * loại _truong_thanh_vien_pks.
         * áp alias.
  5. registry.json: thêm column_value_aliases cho giangvien.
  6. api8018.py: SYNTH_PROMPT rule 11 + raw return.
"""
import json
import re
import sys
from pathlib import Path

BASE = Path(".")


def read(p):
    return p.read_text(encoding="utf-8") if p.exists() else None


def write(p, s):
    p.write_text(s, encoding="utf-8")


# ═════════════════════════════════════════════════════════════════════════
# FILE 1 — multi_entity_matcher.py
# ═════════════════════════════════════════════════════════════════════════
MEM = BASE / "multi_entity_matcher.py"
src = read(MEM)
if src is None:
    sys.exit("Không tìm thấy multi_entity_matcher.py")

changed = []

# 1.1 — Helper _contains_word (idempotent — chèn sau clean_cell)
if "def _contains_word" not in src:
    old = '''def clean_cell(v) -> str:
    return "" if pd.isna(v) else str(v).strip()
'''
    new = '''def clean_cell(v) -> str:
    return "" if pd.isna(v) else str(v).strip()


def _contains_word(s: str, sub: str) -> bool:
    """[GĐ2-B1] True nếu 'sub' là 1 CỤM TỪ nguyên vẹn trong 's' (ranh giới từ).
    Cả 2 PHẢI đã normalize. Ngăn bug cắt ngang từ khi dùng `sub in s`."""
    if not s or not sub:
        return False
    return re.search(r"\\b" + re.escape(sub) + r"\\b", s) is not None
'''
    if old not in src:
        sys.exit("[FAIL] Không tìm thấy block clean_cell — file quá khác.")
    src = src.replace(old, new, 1)
    changed.append("_contains_word")

# 1.2 — __init__ attributes (kiểm tra cả 4 attr)
need_init = []
for attr in ["_alias_lookup", "_alias_keys", "_truong_thanh_vien_pks", "_pho_pks"]:
    if f"self.{attr}" not in src:
        need_init.append(attr)

if need_init:
    # Chèn sau dòng `self._keys_sorted: list[str] = []`
    anchor = "self._keys_sorted: list[str] = []"
    if anchor not in src:
        sys.exit("[FAIL] Không tìm thấy self._keys_sorted trong __init__")
    init_lines = []
    if "_alias_lookup" in need_init:
        init_lines.append("        self._alias_lookup: dict = {}  # {alias_key: [(table, pk)]}")
    if "_alias_keys" in need_init:
        init_lines.append("        self._alias_keys: list = []")
    if "_truong_thanh_vien_pks" in need_init:
        init_lines.append("        self._truong_thanh_vien_pks: set = set()")
    if "_pho_pks" in need_init:
        init_lines.append("        self._pho_pks: set = set()")
    src = src.replace(anchor, anchor + "\n" + "\n".join(init_lines), 1)
    changed.append(f"__init__: {need_init}")

# 1.3 — Helper _has_truong_cu_the (idempotent)
if "def _has_truong_cu_the" not in src:
    anchor = "    # ------------------------------------------------------------------\n    def _load_all(self):"
    if anchor not in src:
        # thử anchor khác
        anchor = "    def _load_all(self):"
        if anchor not in src:
            sys.exit("[FAIL] Không tìm thấy _load_all")
    helper = '''    def _has_truong_cu_the(self, q_norm: str) -> bool:
        """True nếu câu hỏi nêu 'trường thành viên' HOẶC 'trường X' (X là tên
        thật của group trong registry — word boundary). Dùng để quyết định
        KHÔNG áp alias."""
        if "truong thanh vien" in q_norm:
            return True
        for gk in self._group_keys:
            if gk.startswith("truong ") and _contains_word(q_norm, gk):
                return True
        return False

'''
    if "    def _load_all(self):" in src and "def _has_truong_cu_the" not in src:
        src = src.replace("    def _load_all(self):",
                          helper + "    def _load_all(self):", 1)
        changed.append("_has_truong_cu_the")

# 1.4 — _load_all: áp alias + track truong_thanh_vien + track pho (idempotent)
if "self._alias_lookup.setdefault" not in src:
    old = '''                for col in cfg.get("role_columns", []):
                    raw = row.get(col)
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    key = normalize_vn(raw)
                    if key:
                        self._role_lookup.setdefault(key, []).append((table_name, pk_val))'''
    new = '''                for col in cfg.get("role_columns", []):
                    raw = row.get(col)
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    key = normalize_vn(raw)
                    if key:
                        self._role_lookup.setdefault(key, []).append((table_name, pk_val))

                        # [GĐ2-B1] Áp alias cho cột này (nếu có).
                        # Alias chỉ áp khi value thật KHÔNG bị prefix "pho ".
                        aliases_for_col = (cfg.get("column_value_aliases") or {}).get(col) or {}
                        for alias_kw, alias_val in aliases_for_col.items():
                            if not alias_kw or not alias_val:
                                continue
                            val_norm = normalize_vn(alias_val)
                            if not val_norm or not _contains_word(key, val_norm):
                                continue
                            idx = key.find(val_norm)
                            prefix_words = key[:idx].split()
                            if prefix_words and prefix_words[-1] == "pho":
                                continue
                            alias_key = normalize_vn(alias_kw)
                            if alias_key and alias_key != key:
                                self._alias_lookup.setdefault(alias_key, []).append((table_name, pk_val))

                        # [GĐ2-B1] Track "trường thành viên" + "phó"
                        if "truong thanh vien" in key:
                            self._truong_thanh_vien_pks.add((table_name, pk_val))
                        if key.startswith("pho "):
                            self._pho_pks.add((table_name, pk_val))'''
    if old not in src:
        sys.exit("[FAIL] Không tìm thấy block role_columns trong _load_all")
    src = src.replace(old, new, 1)
    changed.append("_load_all: alias + track")

# 1.5 — Sort _alias_keys sau _keys_sorted
if "self._alias_keys = sorted" not in src:
    anchor = "self._keys_sorted = sorted(self._lookup.keys(), key=len, reverse=True)"
    if anchor not in src:
        sys.exit("[FAIL] Không tìm thấy dòng sort _keys_sorted")
    src = src.replace(anchor, anchor + "\n        self._alias_keys = sorted(self._alias_lookup.keys(), key=len, reverse=True)", 1)
    changed.append("sort _alias_keys")

# 1.6 — Word boundary fixes (5 chỗ `cand in ...` → `_contains_word(...)`)
wb_pairs = [
    # name lookup
    ('''        for key in self._keys_sorted:
            if len(key) < 4 or key not in q_norm:
                continue''',
     '''        for key in self._keys_sorted:
            if len(key) < 4 or not _contains_word(q_norm, key):
                continue'''),
    # group lookup (nhánh group question)
    ('''                for group_key in self._group_keys:
                    if cand in group_key:
                        for table, pk_val in self._group_lookup[group_key]:''',
     '''                for group_key in self._group_keys:
                    if _contains_word(group_key, cand):
                        for table, pk_val in self._group_lookup[group_key]:'''),
    # best_role_cand vòng 1
    ('''                    for role_key in self._role_keys:
                        if cand not in role_key:
                            continue
                        idx = role_key.find(cand)
                        prefix_words = role_key[:idx].split()
                        if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                            continue
                        best_role_cand = cand''',
     '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, cand):
                            continue
                        idx = role_key.find(cand)
                        prefix_words = role_key[:idx].split()
                        if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                            continue
                        best_role_cand = cand'''),
    # best_role_cand vòng 2
    ('''                    for role_key in self._role_keys:
                        if best_role_cand not in role_key:
                            continue
                        idx = role_key.find(best_role_cand)''',
     '''                    for role_key in self._role_keys:
                        if not _contains_word(role_key, best_role_cand):
                            continue
                        idx = role_key.find(best_role_cand)'''),
    # combined group
    ('''                for group_key in self._group_keys:
                    if cand in group_key:
                        dept_pks.update(self._group_lookup[group_key])
                        found = True''',
     '''                for group_key in self._group_keys:
                    if _contains_word(group_key, cand):
                        dept_pks.update(self._group_lookup[group_key])
                        found = True'''),
    # combined role
    ('''                for role_key in self._role_keys:
                    if cand not in role_key:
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
                    idx = role_key.find(cand)
                    prefix_words = role_key[:idx].split()
                    if prefix_words and prefix_words[-1] == "pho" and "pho" not in q_norm.split():
                        continue
                    role_pks.update(self._role_lookup[role_key])
                    found = True'''),
    # single-role
    ('''                for role_key in self._role_keys:
                    if cand not in role_key:
                        continue
                    # QUAN TRỌNG: nếu giá trị THẬT có "phó" ngay trước đoạn khớp''',
     '''                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    # QUAN TRỌNG: nếu giá trị THẬT có "phó" ngay trước đoạn khớp'''),
]

wb_applied = 0
for old, new in wb_pairs:
    if old in src:
        src = src.replace(old, new, 1)
        wb_applied += 1
if wb_applied:
    changed.append(f"word boundary: {wb_applied}/7")
else:
    changed.append("word boundary: đã có")

# 1.7 — Single-role: min 2 từ
if "range(i + 3, min(i + 7" in src and "range(i + 2, min(i + 7" not in src:
    src = src.replace("range(i + 3, min(i + 7", "range(i + 2, min(i + 7")
    changed.append("single-role: min 2 từ")
elif "range(i + 2, min(i + 7" in src:
    changed.append("single-role: đã 2 từ")

# 1.8 — Logic cuối match(): loại _pho_pks + conditional alias
MARKER = "# [GĐ2-B1-v3] Conditional alias + loại trường thành viên"
if MARKER not in src:
    # Tìm dòng `return hits` CUỐI CÙNG trong hàm match (dòng cuối match, trước class kế)
    # Match kết thúc bằng: `        return hits\n`
    # Cần tìm đúng `return hits` của match(), không phải chỗ khác.
    # Nếu file đã có v3 (dù partial), có thể có block gần giống.
    # Kiểm tra xem đã có logic nào tương tự chưa:
    if "has_truong = self._has_truong_cu_the" in src:
        # Có v3 partial rồi — cần nâng cấp logic
        print("[INFO] Đã có logic has_truong — sẽ thay bằng bản final.")
        # Xoá block cũ (từ has_truong đến trước return hits)
        pattern = re.compile(
            r"\n\s*# \[GĐ2-B1-v3\].*?return hits",
            re.DOTALL,
        )
        # Cần chính xác hơn — tìm block
        idx = src.find("has_truong = self._has_truong_cu_the")
        if idx >= 0:
            # Tìm "return hits" SAU idx
            ridx = src.find("        return hits", idx)
            if ridx >= 0:
                # Xoá từ dòng trước has_truong đến hết return hits
                # Lấy start = dòng bắt đầu (tìm \n trước has_truong)
                start = src.rfind("\n", 0, idx) + 1
                end = ridx + len("        return hits")
                # Chèn block final
                block = '''# [GĐ2-B1-v3-final] Loại Phó (nếu câu hỏi không có "pho") +
# conditional alias "hiệu trưởng" ↔ "Giám đốc Đại học".
q_words = q_norm.split()
if "pho" not in q_words:
    hits = [h for h in hits if (h.table, h.pk) not in self._pho_pks]

has_truong = self._has_truong_cu_the(q_norm)
if not has_truong:
    hits = [h for h in hits if (h.table, h.pk) not in self._truong_thanh_vien_pks]

    if self._alias_lookup:
        seen_sig = {(h.table, h.pk) for h in hits}
        words = q_norm.split()
        alias_cands = [" ".join(words[i:j]) for i in range(len(words))
                       for j in range(i + 2, min(i + 7, len(words) + 1))]
        alias_cands.sort(key=len, reverse=True)
        for cand in alias_cands:
            if len(cand) < 6:
                continue
            for alias_key in self._alias_keys:
                if not _contains_word(alias_key, cand):
                    continue
                idx2 = alias_key.find(cand)
                prefix_words = alias_key[:idx2].split()
                if (prefix_words and prefix_words[-1] == "pho"
                        and "pho" not in words):
                    continue
                for table, pk_val in self._alias_lookup[alias_key]:
                    sig = (table, pk_val)
                    if sig in seen_sig:
                        continue
                    seen_sig.add(sig)
                    hits.append(TableMatch(table=table, pk=pk_val,
                                            rows=self.rows_by_pk(table, pk_val),
                                            ten_khop=f"[alias] {cand}"))
            if hits:
                break

        return hits'''
                src = src[:start] + block + src[end:]
                changed.append("logic match() cuối: upgrade final")
    else:
        # Chưa có gì — thêm mới trước `        return hits` cuối của match()
        # Tìm `        return hits\n` CUỐI CÙNG
        matches = [m.start() for m in re.finditer(r"        return hits\n", src)]
        if not matches:
            sys.exit("[FAIL] Không tìm thấy `        return hits` nào")
        last = matches[-1]
        block = '''# [GĐ2-B1-v3-final] Loại Phó (nếu câu hỏi không có "pho") +
# conditional alias "hiệu trưởng" ↔ "Giám đốc Đại học".
q_words = q_norm.split()
if "pho" not in q_words:
    hits = [h for h in hits if (h.table, h.pk) not in self._pho_pks]

has_truong = self._has_truong_cu_the(q_norm)
if not has_truong:
    hits = [h for h in hits if (h.table, h.pk) not in self._truong_thanh_vien_pks]

    if self._alias_lookup:
        seen_sig = {(h.table, h.pk) for h in hits}
        words = q_norm.split()
        alias_cands = [" ".join(words[i:j]) for i in range(len(words))
                       for j in range(i + 2, min(i + 7, len(words) + 1))]
        alias_cands.sort(key=len, reverse=True)
        for cand in alias_cands:
            if len(cand) < 6:
                continue
            for alias_key in self._alias_keys:
                if not _contains_word(alias_key, cand):
                    continue
                idx2 = alias_key.find(cand)
                prefix_words = alias_key[:idx2].split()
                if (prefix_words and prefix_words[-1] == "pho"
                        and "pho" not in words):
                    continue
                for table, pk_val in self._alias_lookup[alias_key]:
                    sig = (table, pk_val)
                    if sig in seen_sig:
                        continue
                    seen_sig.add(sig)
                    hits.append(TableMatch(table=table, pk=pk_val,
                                            rows=self.rows_by_pk(table, pk_val),
                                            ten_khop=f"[alias] {cand}"))
            if hits:
                break

        return hits'''
        src = src[:last] + block + "\n" + src[last + len("        return hits\n"):]
        changed.append("logic match() cuối: thêm mới")

write(MEM, src)
print(f"[OK] multi_entity_matcher.py — {changed}")


# ═════════════════════════════════════════════════════════════════════════
# FILE 2 — registry.json
# ═════════════════════════════════════════════════════════════════════════
reg_p = BASE / "registry.json"
reg = json.loads(read(reg_p))
if "giangvien" in reg:
    if "column_value_aliases" not in reg["giangvien"]:
        reg["giangvien"]["column_value_aliases"] = {
            "position": {"hiệu trưởng": "Giám Đốc Đại học"}
        }
        write(reg_p, json.dumps(reg, ensure_ascii=False, indent=2))
        print("[OK] registry.json: thêm column_value_aliases")
    else:
        print("[OK] registry.json: đã có column_value_aliases")


# ═════════════════════════════════════════════════════════════════════════
# FILE 3 — api8018.py
# ═════════════════════════════════════════════════════════════════════════
api_p = BASE / "api8018.py"
api = read(api_p)

# 3.1 — SYNTH_PROMPT rule 11
if "TUYỆT ĐỐI KHÔNG được thêm ngữ cảnh" not in api:
    anchor = '''Bảng dữ liệu (chức vụ, điểm chuẩn...) không tự nói
    lên được nó "còn hiệu lực" hay "mới cập nhật" - đây là suy diễn không có căn cứ, TUYỆT ĐỐI
    cấm thêm vào câu trả lời."""),'''
    new_rule = '''Bảng dữ liệu (chức vụ, điểm chuẩn...) không tự nói
    lên được nó "còn hiệu lực" hay "mới cập nhật" - đây là suy diễn không có căn cứ, TUYỆT ĐỐI
    cấm thêm vào câu trả lời.
11. TUYỆT ĐỐI KHÔNG được thêm ngữ cảnh (tên tổ chức, vị trí, chức danh khác,
    vai trò cụ thể) vào bất kỳ giá trị nào trong "Dữ liệu có cấu trúc". Ví dụ
    CẤM: data ghi `Chức vụ: Hiệu trưởng (trường thành viên)` nhưng trả lời
    "Hiệu trưởng của Đại học Kinh tế Quốc dân" — phải giữ NGUYÊN VĂN
    "Hiệu trưởng (trường thành viên)"."""),'''
    if anchor not in api:
        print("[WARN] api8018: không tìm thấy anchor SYNTH_PROMPT — bỏ qua rule 11")
    else:
        api = api.replace(anchor, new_rule, 1)
        print("[OK] api8018: SYNTH_PROMPT rule 11")
else:
    print("[OK] api8018: rule 11 đã có")

# 3.2 — finalize_answer raw return cho single-person bullet
if "is_single_person_bullet" not in api:
    anchor = '''def finalize_answer(structured_answer: str, rag_hits: list, question: str) -> str:
    """Quyết định có cần LLM diễn đạt hay không, và kiểm tra chéo số liệu.
    ...
    """'''
    new = '''def finalize_answer(structured_answer: str, rag_hits: list, question: str) -> str:
    """Quyết định có cần LLM diễn đạt hay không, và kiểm tra chéo số liệu.
    ...
    """
    # [GĐ2-B1-v3] Nếu structured_answer là output bullet của 1 người
    # (không phải bảng markdown, không phải multi-record) → trả raw, KHÔNG
    # qua LLM (LLM hay thêm ngữ cảnh không có trong data).
    if structured_answer and "__MULTI_RECORD__" not in structured_answer:
        is_single_person_bullet = (
            "- **" in structured_answer
            and "Bản ghi" not in structured_answer
            and "|" not in structured_answer
        )
        if is_single_person_bullet:
            cleaned = clean_structured_for_display(structured_answer)
            return _guard_synthesized_answer(cleaned, structured_answer, rag_hits, question)
'''
    if anchor not in api:
        print("[WARN] api8018: không tìm thấy anchor finalize_answer")
    else:
        api = api.replace(anchor, new, 1)
        print("[OK] api8018: finalize_answer raw return")
else:
    print("[OK] api8018: raw return đã có")

write(api_p, api)


print("\n✅ Done. Chạy `python -m py_compile multi_entity_matcher.py api8018.py` để verify.")