"""[GĐ2-B2 / K1] Checksum nguồn bảng + che PII cho citation — module DÙNG CHUNG.

Vì sao là module riêng:
    api8018.py tính checksum LÚC TRẢ LỜI (ghi vào citation), admin_api.py tính
    lại checksum HIỆN TẠI (lúc duyệt / kiểm tra stale). Hai bên PHẢI ra cùng
    một chuỗi cho cùng dữ liệu, nên chỉ có MỘT bản cài đặt, ở đây.

Phụ thuộc: pandas, hashlib, json (+ read_csv_with_dtypes của
multi_entity_matcher nếu import được, để đọc CSV GIỐNG HỆT matcher; không
import được thì fallback pd.read_csv với cùng tham số NA).

GIẢ ĐỊNH VỀ SCHEMA registry.json (không đọc được bản thật khi viết module):
    {
      "giangvien": {"path": "data/processed/tables/giangvien.csv",
                     "primary_key": "email",          # 1 dòng / pk
                     "name_columns": [...], "display_columns": [...],
                     "pii_columns": [...], "hidden_columns": [...],
                     "column_value_aliases": {col: {kw: value}},
                     "extra_instructions": "..."},
      "nganh":     {"primary_key": "Manganh", ...}   # NHIỀU dòng / pk (theo năm)
    }
    Mọi key trừ "primary_key" đều tùy chọn — thiếu thì dùng giá trị rỗng.

ĐỊNH NGHĨA CHECKSUM (checksum_v = 1) — đổi công thức thì TĂNG checksum_v:
    sha256 của JSON chuẩn tắc (sort_keys, không khoảng trắng) gồm:
      - table, scope ("rows" | "table")
      - cfg: display_columns (giữ thứ tự), pii_columns (sort, CHỈ TÊN CỘT),
             column_value_aliases, extra_instructions
      - cols: display_columns (hoặc mọi cột nếu chưa khai) TRỪ hidden_columns,
              TRỪ pii_columns (không băm GIÁ TRỊ PII), TRỪ cột rác "Unnamed: N"
      - rows: giá trị các cột trên, chuẩn hóa chuỗi, SẮP XẾP (đổi thứ tự dòng
              trong CSV không làm mất hiệu lực bản duyệt)
    scope "rows": mọi dòng của 1 pk (bảng nhiều dòng/pk như nganh: TẤT CẢ dòng).
    scope "table": toàn bảng (câu tổng hợp) — B2 chỉ hiển thị, không duyệt.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional

import pandas as pd

CHECKSUM_V = 1
DEFAULT_MAX_VALUES_ROWS = 20

_BASE = Path(__file__).resolve().parent
_GENERAL_CONFIG_PATH = _BASE / "general_config.json"

_JUNK_COL_RE = re.compile(r"^Unnamed:\s*\d+")

# --- pk_ref: PHẢI trùng hệt _hash_pii trong api8018.py (test số 8 kiểm tra) ---
_PK_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PK_RE_PHONE = re.compile(r"^0?\d{8,12}$")


def pk_ref(pk) -> Optional[str]:
    """Định danh công khai của khóa chính: email/SĐT -> "sha1:<12 hex>",
    giá trị khác (mã ngành...) giữ nguyên. None -> None (giống _hash_pii)."""
    if pk is None:
        return None
    s = str(pk)
    if _PK_RE_EMAIL.fullmatch(s) or _PK_RE_PHONE.fullmatch(s):
        return "sha1:" + hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]
    return s


# ---------------------------------------------------------------------------
# Cấu hình k1.max_values_rows — đọc thẳng general_config.json, cache theo mtime
# (admin_api không có reload-index nên không dựa vào cache của general_config.py)
# ---------------------------------------------------------------------------
_cfg_cache = {"mtime": None, "value": DEFAULT_MAX_VALUES_ROWS}


def get_max_values_rows(config_path: Optional[Path] = None) -> int:
    path = Path(config_path) if config_path else _GENERAL_CONFIG_PATH
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return DEFAULT_MAX_VALUES_ROWS
    if config_path is None and _cfg_cache["mtime"] == mtime:
        return _cfg_cache["value"]
    value = DEFAULT_MAX_VALUES_ROWS
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        v = int(((data.get("k1") or {}).get("max_values_rows")))
        if v > 0:
            value = v
    except Exception:
        value = DEFAULT_MAX_VALUES_ROWS   # file hỏng/thiếu key -> default, không crash
    if config_path is None:
        _cfg_cache["mtime"], _cfg_cache["value"] = mtime, value
    return value


# ---------------------------------------------------------------------------
# Chuẩn hóa
# ---------------------------------------------------------------------------
def _canon(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _is_junk(col) -> bool:
    return bool(_JUNK_COL_RE.match(str(col)))


def cfg_signature(cfg: dict) -> dict:
    """Phần cấu hình ảnh hưởng đầu ra (theo thiết kế K2 đã chốt)."""
    disp = cfg.get("display_columns")
    return {
        "display_columns": list(disp) if disp else None,
        "pii_columns": sorted(str(c) for c in (cfg.get("pii_columns") or [])),
        "column_value_aliases": cfg.get("column_value_aliases") or {},
        "extra_instructions": cfg.get("extra_instructions") or "",
    }


def hashed_columns(cfg: dict, df_columns: Iterable) -> list:
    """Cột được băm giá trị: display (hoặc mọi cột) − hidden − pii − rác."""
    present = [str(c) for c in df_columns]
    base = [c for c in (cfg.get("display_columns") or present) if c in present]
    drop = set(cfg.get("hidden_columns") or []) | set(cfg.get("pii_columns") or [])
    return [c for c in base if c not in drop and not _is_junk(c)]


def visible_columns(cfg: dict, df_columns: Iterable) -> list:
    """Cột được HIỂN THỊ trong values_used — cùng tập với hashed_columns."""
    return hashed_columns(cfg, df_columns)


def _digest(payload: dict) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _rows_matrix(df: pd.DataFrame, cols: list) -> list:
    if df is None or len(df) == 0:
        return []
    mat = [[_canon(v) for v in rec] for rec in df[cols].itertuples(index=False, name=None)] \
        if cols else [[] for _ in range(len(df))]
    mat.sort(key=lambda r: json.dumps(r, ensure_ascii=False))
    return mat


def select_pk_rows(df_raw: pd.DataFrame, cfg: dict, pk_value) -> pd.DataFrame:
    """Mọi dòng của pk — so khớp giống matcher.rows_by_pk (astype(str).strip())."""
    pk_col = cfg["primary_key"]
    if df_raw is None or pk_col not in df_raw.columns:
        return df_raw.iloc[0:0] if df_raw is not None else pd.DataFrame()
    return df_raw[df_raw[pk_col].astype(str).str.strip() == str(pk_value).strip()]


def rows_checksum(table: str, cfg: dict, df_raw: pd.DataFrame, pk_value) -> dict:
    """Checksum các dòng của 1 pk. df_raw là bảng ĐẦY ĐỦ (chưa bỏ cột PII),
    vd matcher.dataframe(table) hoặc read_table_csv()."""
    sub = select_pk_rows(df_raw, cfg, pk_value)
    cols = hashed_columns(cfg, df_raw.columns if df_raw is not None else [])
    payload = {"v": CHECKSUM_V, "table": table, "scope": "rows",
               "cfg": cfg_signature(cfg), "cols": cols,
               "rows": _rows_matrix(sub, cols)}
    return {"checksum": _digest(payload), "checksum_v": CHECKSUM_V,
            "rows_count": int(len(sub))}


# Cache table_checksum: giữ THAM CHIẾU df (so bằng `is`) nên id không bị tái
# dùng; matcher reload tạo df mới -> tự tính lại.
_table_cache: dict = {}


def table_checksum(table: str, cfg: dict, df_raw: pd.DataFrame) -> dict:
    cfg_sig = _digest(cfg_signature(cfg))
    hit = _table_cache.get(table)
    if hit is not None and hit[0] is df_raw and hit[1] == cfg_sig:
        return dict(hit[2])
    cols = hashed_columns(cfg, df_raw.columns if df_raw is not None else [])
    payload = {"v": CHECKSUM_V, "table": table, "scope": "table",
               "cfg": cfg_signature(cfg), "cols": cols,
               "rows": _rows_matrix(df_raw, cols)}
    result = {"checksum": _digest(payload), "checksum_v": CHECKSUM_V,
              "rows_count": int(len(df_raw)) if df_raw is not None else 0}
    _table_cache[table] = (df_raw, cfg_sig, result)
    return dict(result)


def masked_values(rows, cfg: dict, max_rows: Optional[int] = None) -> dict:
    """Giá trị đã che PII để hiển thị cho admin.

    rows: DataFrame hoặc list[dict]. Luôn loại pii_columns/hidden/cột rác kể
    cả khi rows đã được lọc trước (phòng thủ 2 lớp). Ô rỗng bị bỏ.
    Trả {"values": [ {col: val}, ... ], "truncated": bool, "columns": [...]}.
    """
    if max_rows is None:
        max_rows = get_max_values_rows()
    if isinstance(rows, pd.DataFrame):
        records = rows.to_dict("records")
        all_cols = [str(c) for c in rows.columns]
    else:
        records = list(rows or [])
        all_cols = []
        for r in records:
            for c in r.keys():
                if str(c) not in all_cols:
                    all_cols.append(str(c))
    cols = visible_columns(cfg, all_cols)
    out, used = [], []
    for rec in records[:max_rows]:
        d = {}
        for c in cols:
            val = _canon(rec.get(c))
            if val:
                d[c] = val
                if c not in used:
                    used.append(c)
        out.append(d)
    return {"values": out, "truncated": len(records) > max_rows, "columns": used}


def display_name(rows, cfg: dict) -> str:
    """Tên hiển thị (name_columns, bỏ cột PII) để admin nhận ra bản ghi."""
    pii = set(cfg.get("pii_columns") or [])
    records = rows.to_dict("records") if isinstance(rows, pd.DataFrame) else list(rows or [])
    for rec in records:
        for c in cfg.get("name_columns") or []:
            if c in pii:
                continue
            v = _canon(rec.get(c))
            if v:
                return v
    return ""


# ---------------------------------------------------------------------------
# Dùng ở admin_api: đọc CSV giống matcher + dò ngược pk_ref -> pk thật
# ---------------------------------------------------------------------------
def read_table_csv(base_dir, cfg: dict) -> pd.DataFrame:
    path = Path(base_dir) / cfg["path"]
    try:
        from multi_entity_matcher import read_csv_with_dtypes
        df = read_csv_with_dtypes(path, cfg)
    except ImportError:
        df = pd.read_csv(path, keep_default_na=False, na_values=[""])
    df.columns = df.columns.str.strip()
    return df


def resolve_pk_ref(df_raw: pd.DataFrame, cfg: dict, ref: str) -> Optional[str]:
    """pk_ref (hash hoặc giá trị thô) -> pk thật trong bảng; None nếu không có."""
    pk_col = cfg.get("primary_key")
    if ref is None or df_raw is None or pk_col not in df_raw.columns:
        return None
    ref = str(ref)
    for v in df_raw[pk_col].tolist():
        p = _canon(v)
        if p and (pk_ref(p) == ref):
            return p
    return None
