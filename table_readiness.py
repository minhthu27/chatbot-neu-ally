"""[G2] Admin "xác nhận đủ bước" khi đưa BẢNG vào chatbot — gợi ý metadata, bảng kiểm bắt buộc, dấu vân tay.

Không Flask, không LLM. Dùng bởi admin_api.py (bảng kiểm + chặn Áp dụng) và api8018.py (/admin/readiness-check sinh câu hỏi
từ dữ liệu và chạy thử bằng CHÍNH đường trả lời của chatbot).

Loại bảng (table_kind):
  nguoi           1 dòng / 1 người (giảng viên, cán bộ…) — trả lời theo cột, danh xưng
  thuc_the        1 dòng / 1 thực thể không phải người (phòng ban, học phần…)
  chuoi_thoi_gian nhiều dòng / 1 thực thể theo năm/phương thức (điểm chuẩn ngành theo năm)
"""
import hashlib
import json
import re

KINDS = ("nguoi", "thuc_the", "chuoi_thoi_gian")
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_PHONE_RE = re.compile(r"^\+?\d[\d .-]{7,14}$")


def suggest_label(col: str) -> str:
    """Nhãn gợi ý = tách tên cột (snake_case, camelCase, số) — KHÔNG LLM (quyết định người dùng 07/10). Admin sửa lại."""
    s = re.sub(r"[_\-.]+", " ", str(col))
    # khoảng À-Ỹ của Unicode lẫn cả chữ thường có dấu -> tách camelCase bằng islower/isupper
    s = "".join(" " + ch if i and ch.isupper() and s[i - 1].islower() else ch for i, ch in enumerate(s))
    s = re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:1].upper() + s[1:] if s else str(col)


def year_column(df) -> str:
    """Cột chứa năm (≥ 90% giá trị là số nguyên 1900–2100), hoặc ""."""
    import pandas as pd
    for c in df.columns:
        v = pd.to_numeric(df[c], errors="coerce")
        nn = v.dropna()
        if len(nn) >= 0.9 * max(1, len(df)) and len(nn) and nn.between(1900, 2100).all() and (nn % 1 == 0).all():
            return c
    return ""


def guess_kind(df, primary_key) -> str:
    pk = primary_key if isinstance(primary_key, list) else [primary_key]
    pk = [c for c in pk if c in df.columns]
    if pk and df.duplicated(subset=pk).any() and year_column(df):
        return "chuoi_thoi_gian"
    sample = df.head(200).astype(str)
    for c in df.columns:
        vals = [v for v in sample[c] if v and v.lower() != "nan"]
        if vals and sum(bool(_EMAIL_RE.match(v) or _PHONE_RE.match(v)) for v in vals) >= 0.6 * len(vals):
            return "nguoi"
    return "thuc_the"


def suggest_metadata(df, primary_key, existing: dict = None) -> dict:
    """Gợi ý cho form bảng MỚI (admin duyệt/sửa): loại bảng + nhãn cột còn thiếu."""
    existing = existing or {}
    labels = dict(existing.get("column_labels") or {})
    for c in df.columns:
        labels.setdefault(str(c), suggest_label(c))
    return {"table_kind": existing.get("table_kind") or guess_kind(df, primary_key),
            "column_labels_suggest": labels, "year_column": year_column(df)}


def checklist(meta: dict, df, primary_key) -> list:
    """Mục BẮT BUỘC trước khi Áp dụng. Mỗi mục {id, ok, msg}. Thiếu 1 mục -> chặn."""
    cols = [str(c) for c in df.columns]
    pii, hidden = set(meta.get("pii_columns") or []), set(meta.get("hidden_columns") or [])
    display = [c for c in (meta.get("display_columns") or cols) if c in cols and c not in pii | hidden]
    labels = meta.get("column_labels") or {}
    kind = meta.get("table_kind")
    pk = primary_key if isinstance(primary_key, list) else [primary_key]
    pk = [c for c in pk if c in cols]
    out = []

    def add(i, ok, msg):
        out.append({"id": i, "ok": bool(ok), "msg": msg})

    desc = (meta.get("description") or "").strip()
    add("description", desc and not desc.startswith("(TODO"), "Có mô tả bảng (chatbot dùng để biết khi nào tra bảng này)")
    add("table_kind", kind in KINDS, "Đã chọn loại bảng (người / thực thể / chuỗi theo thời gian)")
    add("name_columns", [c for c in meta.get("name_columns") or [] if c in cols], "Có ít nhất 1 cột tên đối tượng")
    miss = [c for c in display if not str(labels.get(c) or "").strip()]
    add("labels", not miss, "Mọi cột hiển thị có nhãn tiếng Việt" + (f" — còn thiếu: {', '.join(miss[:8])}" if miss else ""))
    if kind == "chuoi_thoi_gian":
        dis = [c for c in meta.get("disambiguating_columns") or [] if c in cols]
        add("disambiguating", dis, "Bảng theo thời gian có cột phân biệt bản ghi (vd năm, phương thức)")
    elif pk:
        filled = df.dropna(subset=pk)        # khóa trống không phải trùng (vd giảng viên chưa có email) -> chỉ cảnh báo
        dup = int(filled.duplicated(subset=pk).sum())
        add("pk_unique", dup == 0, "Khóa chính không trùng" + (f" — {dup} dòng trùng" if dup else ""))
    if kind in ("thuc_the", "chuoi_thoi_gian"):
        add("entity_nouns", [x for x in meta.get("entity_nouns") or [] if str(x).strip()],
            "Có danh từ chỉ loại thực thể (vd 'ngành', 'phòng') — để hiểu 'ngành đó', 'còn ngành X'")
    add("pii_confirmed", meta.get("pii_confirmed") is True, "Đã xác nhận đánh dấu cột dữ liệu cá nhân (PII) / cột ẩn")
    return out


def warnings(meta: dict, registry: dict, table_name: str, df=None, primary_key=None) -> list:
    """Cảnh báo KHÔNG chặn: nhãn trùng nhau, danh từ thực thể trùng bảng khác, dòng để trống khóa chính."""
    out = []
    if df is not None and primary_key and meta.get("table_kind") != "chuoi_thoi_gian":
        pk = [c for c in (primary_key if isinstance(primary_key, list) else [primary_key]) if c in df.columns]
        n = int(df[pk].isna().any(axis=1).sum()) if pk else 0
        if n:
            out.append(f"{n} dòng để trống khóa chính ({', '.join(pk)}) — vẫn tra theo tên được, nhưng không cập nhật theo khóa")
    if df is not None:
        out += categorical_filter_warnings(meta, df)
    labels = {k: str(v).strip().lower() for k, v in (meta.get("column_labels") or {}).items() if str(v).strip()}
    seen = {}
    for c, l in labels.items():
        if l in seen:
            out.append(f"Cột '{c}' và '{seen[l]}' cùng nhãn '{l}' — chatbot khó phân biệt khi hỏi theo nhãn")
        seen.setdefault(l, c)
    mine = {str(x).strip().lower() for x in meta.get("entity_nouns") or []}
    for t, cfg in (registry or {}).items():
        if t == table_name:
            continue
        both = mine & {str(x).strip().lower() for x in cfg.get("entity_nouns") or []}
        if both:
            out.append(f"Danh từ thực thể {sorted(both)} trùng với bảng '{t}'")
    return out


def _fold(s) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(s).lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(ch for ch in s if unicodedata.category(ch) != "Mn")).strip()


def categorical_filter_warnings(meta: dict, df) -> list:
    """[s1fix 16/10] categorical_filters phải trỏ tới giá trị CÓ THẬT trong cột (so không dấu; hoặc là tiền tố của giá trị
    thật, vd 'XTKH' -> XTKH1..6). Trước đây 'thpt' -> 'THPT' (không tồn tại) làm bộ lọc rỗng và bị bỏ qua lặng lẽ."""
    out = []
    for col, kw_map in (meta.get("categorical_filters") or {}).items():
        if col not in getattr(df, "columns", []):
            out.append(f"categorical_filters: cột '{col}' không có trong bảng")
            continue
        vals = {_fold(v) for v in df[col].dropna().astype(str)}
        for kw, v in (kw_map or {}).items():
            fv = _fold(v)
            if fv and fv not in vals and not any(x.startswith(fv) for x in vals):
                out.append(f"categorical_filters: '{kw}' -> '{v}' không có giá trị nào ở cột '{col}' (bộ lọc sẽ bị bỏ qua)")
    return out


def fingerprint(table_name: str, csv_bytes: bytes, meta: dict) -> str:
    """Gắn kết quả kiểm tra với ĐÚNG file + metadata: đổi bất kỳ gì -> phải kiểm tra lại mới được Áp dụng."""
    keep = {k: v for k, v in (meta or {}).items() if k not in ("readiness",)}
    h = hashlib.sha256()
    h.update(table_name.encode("utf-8"))
    h.update(hashlib.sha256(csv_bytes or b"").digest())
    h.update(json.dumps(keep, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()[:24]
