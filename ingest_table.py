"""
Công cụ tiền xử lý dữ liệu bảng - hiện thực đúng sơ đồ "Quy trình xử lý dữ liệu
có cấu trúc" (KHÔNG bao gồm bước phát hiện xung đột - làm sau riêng):

    Upload file -> hàng đợi -> tiền xử lý tự động -> xem chi tiết/sửa
    -> chọn khóa chính -> lưu staging -> ghi vào "database"
    (= data/processed/tables/*.csv + registry.json)

Cách dùng:
    # Bước 1 - đưa file vào hàng đợi (chỉ lưu, chưa xử lý gì)
    python ingest_table.py queue duong_dan_file.csv

    # Bước 2 - xem hàng đợi đang có gì
    python ingest_table.py list

    # Bước 3 - xử lý 1 file trong hàng đợi (tiền xử lý + tương tác chọn khóa,
    # PII, categorical_filters... + lưu vào database)
    python ingest_table.py process ten_file_trong_hang_doi.csv --table-name nganh

    # Chế độ nhanh - tự động gợi ý hết, KHÔNG hỏi gì (admin tự sửa registry.json
    # sau nếu cần) - dùng khi muốn xem trước gợi ý mà chưa cần chốt ngay:
    python ingest_table.py process ten_file.csv --table-name nganh --auto

Cài đặt: pip install pandas openpyxl (đã có sẵn nếu đã chạy được api8022.py)
"""

import argparse
import json
import re
import shutil
import unicodedata
from pathlib import Path

import pandas as pd
from pandas.api.types import is_string_dtype

BASE = Path(__file__).resolve().parent
QUEUE_DIR = BASE / "data" / "raw" / "queue"
TABLES_DIR = BASE / "data" / "processed" / "tables"
REGISTRY_PATH = BASE / "registry.json"

QUEUE_DIR.mkdir(parents=True, exist_ok=True)
TABLES_DIR.mkdir(parents=True, exist_ok=True)

PII_NAME_HINTS = ["sdt", "dien_thoai", "phone", "mobile", "dia_chi", "address",
                  "email", "cmnd", "cccd", "so_the", "tai_khoan", "bank"]
HIDDEN_NAME_HINTS = ["unnamed", "path", "duong_dan", "level", "_id_ne", "index"]
NAME_COL_HINTS = ["ten", "name", "hoten", "ho_ten", "title"]
ROLE_COL_HINTS = ["chuc_vu", "position", "chuc_danh", "vai_tro", "role"]


# ============================================================
# BƯỚC 1-2: HÀNG ĐỢI
# ============================================================
def cmd_queue(path: str):
    src = Path(path)
    if not src.exists():
        print(f"❌ Không thấy file: {src}")
        return
    if src.suffix.lower() not in (".csv", ".xlsx", ".xls"):
        print(f"❌ Chỉ nhận .csv/.xlsx/.xls, không nhận: {src.suffix}")
        return
    dest = QUEUE_DIR / src.name
    shutil.copy2(src, dest)
    print(f"✅ Đã đưa vào hàng đợi: {dest}")
    print(f"   Xem tiếp: python ingest_table.py list")


def cmd_list():
    files = sorted(QUEUE_DIR.glob("*"))
    if not files:
        print("Hàng đợi trống.")
        return
    print(f"Hàng đợi có {len(files)} file:")
    for f in files:
        print(f"  - {f.name}")


# ============================================================
# TIỀN XỬ LÝ TỰ ĐỘNG (đúng 5 gạch đầu dòng trong sơ đồ)
# ============================================================
def preprocess_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Trả về (df đã chuẩn hoá, report các vấn đề phát hiện được để hiện cho
    admin xem - KHÔNG tự ý sửa những gì không chắc chắn (vd không tự đoán
    giá trị thiếu, chỉ chuẩn hoá format)."""
    report = {"cot_toan_rong": [], "cot_da_chuan_hoa_so": [], "so_o_thieu_du_lieu": {}}

    # 1. Chuẩn hoá tên cột: strip khoảng trắng thừa
    df.columns = [str(c).strip() for c in df.columns]

    # 2. Strip khoảng trắng thừa + chuẩn hoá Unicode (NFC) cho MỌI ô kiểu chuỗi
    for col in df.columns:
        if is_string_dtype(df[col]):
            df[col] = df[col].apply(
                lambda v: unicodedata.normalize("NFC", v.strip()) if isinstance(v, str) else v
            )
            # ô rỗng sau khi strip ("", "  ") coi là thiếu dữ liệu thật sự
            df[col] = df[col].replace(r"^\s*$", pd.NA, regex=True)
            # các placeholder thường gặp cho giá trị thiếu -> NaN thống nhất
            df[col] = df[col].replace(
                {"NA": pd.NA, "N/A": pd.NA, "null": pd.NA, "None": pd.NA, "-": pd.NA, "?": pd.NA}
            )

    # 3. Chuẩn hoá số thập phân dạng chuỗi có dấu phẩy ("30,75" -> 30.75) -
    # CHỈ áp dụng cho cột mà >=80% giá trị không rỗng khớp định dạng số có
    # dấu phẩy/chấm, để không phá hỏng cột chuỗi thường chứa dấu phẩy khác
    # nghĩa (vd "A01, D01" là tổ hợp môn, KHÔNG phải số).
    NUM_COMMA_RE = re.compile(r"^-?\d+,\d+$")
    for col in df.columns:
        if not is_string_dtype(df[col]):
            continue
        non_null = df[col].dropna().astype(str)
        if len(non_null) == 0:
            continue
        match_ratio = non_null.str.match(NUM_COMMA_RE).mean()
        if match_ratio >= 0.8:
            df[col] = df[col].apply(
                lambda v: float(v.replace(",", ".")) if isinstance(v, str) and NUM_COMMA_RE.match(v) else v
            )
            report["cot_da_chuan_hoa_so"].append(col)

    # 4. Phát hiện cột toàn rỗng (cảnh báo, không tự xoá - để admin quyết định)
    for col in df.columns:
        if df[col].isna().all():
            report["cot_toan_rong"].append(col)

    # 5. Đếm số ô thiếu dữ liệu mỗi cột (để admin biết trước khi chốt, tương
    # đương "danh sách ô lỗi" trong sơ đồ)
    for col in df.columns:
        n_missing = int(df[col].isna().sum())
        if n_missing > 0:
            report["so_o_thieu_du_lieu"][col] = n_missing

    return df, report


def print_preview(df: pd.DataFrame, report: dict):
    print(f"\n=== XEM TRƯỚC DỮ LIỆU ĐÃ CHUẨN HOÁ ===")
    print(f"Số dòng: {len(df)}, số cột: {len(df.columns)}")
    print(f"Các cột: {list(df.columns)}")
    print(f"\n5 dòng đầu:\n{df.head().to_string()}")
    if report["cot_da_chuan_hoa_so"]:
        print(f"\n🔧 Đã tự chuẩn hoá số thập phân (dấu phẩy -> chấm) ở cột: {report['cot_da_chuan_hoa_so']}")
    if report["cot_toan_rong"]:
        print(f"\n⚠️  Cột TOÀN RỖNG (cân nhắc xoá khỏi bảng): {report['cot_toan_rong']}")
    if report["so_o_thieu_du_lieu"]:
        print(f"\n⚠️  Số ô thiếu dữ liệu theo cột (không nhất thiết là lỗi, có thể NaN có ý nghĩa):")
        for col, n in report["so_o_thieu_du_lieu"].items():
            print(f"     {col}: {n}/{len(df)} ô thiếu")


# ============================================================
# GỢI Ý TỰ ĐỘNG CHO TỪNG PHẦN CẤU HÌNH registry.json
# ============================================================
def suggest_primary_key(df: pd.DataFrame) -> list[str]:
    """Gợi ý cột làm khóa chính: ưu tiên cột có tên chứa 'id'/'ma'/'code' và
    không rỗng; nếu không có, gợi ý cột có độ duy nhất cao nhất."""
    candidates = []
    for col in df.columns:
        name_l = col.lower()
        if any(k in name_l for k in ("id", "ma", "code", "email")) and df[col].notna().all():
            candidates.append(col)
    if candidates:
        return candidates
    # fallback: cột duy nhất nhất (nhưng KHÔNG ép nếu không cột nào đủ tốt)
    best_col = max(df.columns, key=lambda c: df[c].nunique())
    return [best_col]


def suggest_name_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if any(h in c.lower() for h in NAME_COL_HINTS)]


def suggest_role_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if any(h in c.lower() for h in ROLE_COL_HINTS)]


def suggest_pii_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if any(h in c.lower() for h in PII_NAME_HINTS)]


def suggest_hidden_columns(df: pd.DataFrame) -> list[str]:
    hidden = [c for c in df.columns if any(h in c.lower() for h in HIDDEN_NAME_HINTS)]
    # cột toàn rỗng cũng nên ẩn mặc định (vẫn giữ trong file, chỉ ẩn khi hiển thị)
    hidden += [c for c in df.columns if df[c].isna().all() and c not in hidden]
    return hidden


def suggest_categorical_columns(df: pd.DataFrame, max_unique: int = 15) -> dict:
    """Trả về {ten_cot: [danh_sach_gia_tri_duy_nhat]} cho các cột có ít giá
    trị khác nhau - đây là ứng viên cho categorical_filters, admin cần điền
    thêm từ khoá tiếng Việt tự nhiên tương ứng mỗi giá trị. Xét CẢ cột chuỗi
    lẫn cột số ít giá trị (vd ThangDiem chỉ có 30/40 - vẫn là 1 chiều phân
    loại quan trọng dù là số, không chỉ riêng cột chuỗi)."""
    result = {}
    for col in df.columns:
        if is_string_dtype(df[col]) or pd.api.types.is_integer_dtype(df[col]):
            n_unique = df[col].nunique(dropna=True)
            if 1 < n_unique <= max_unique:
                result[col] = sorted(df[col].dropna().unique().tolist())
    return result


def suggest_disambiguating_columns(df: pd.DataFrame, primary_key: list[str],
                                    categorical_cols: dict) -> list[str]:
    """Nếu khóa chính KHÔNG duy nhất (nhiều dòng cùng khóa), gợi ý cột phân
    loại nào (trong số categorical_cols phát hiện được) giúp phân biệt các
    dòng trùng khóa đó - đúng bài học từ LoaiXetTuyen/ThangDiem hôm nay."""
    if df.duplicated(subset=primary_key).sum() == 0:
        return []  # khóa đã duy nhất, không cần
    return list(categorical_cols.keys())


# ============================================================
# TƯƠNG TÁC VỚI ADMIN (tương ứng "Xem chi tiết" + "Chọn khóa chính" trong sơ đồ)
# ============================================================
def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    val = input(f"{prompt}{suffix}: ").strip()
    return val if val else default


def ask_list(prompt: str, default: list[str]) -> list[str]:
    default_str = ",".join(default)
    val = ask(f"{prompt} (phân cách bởi dấu phẩy)", default_str)
    return [v.strip() for v in val.split(",") if v.strip()]


def ask_yes_no(prompt: str, default: bool) -> bool:
    default_str = "y" if default else "n"
    val = ask(f"{prompt} (y/n)", default_str).lower()
    return val.startswith("y")


def build_categorical_filters_interactive(categorical_cols: dict, auto: bool) -> dict:
    filters = {}
    for col, values in categorical_cols.items():
        print(f"\nCột '{col}' có {len(values)} giá trị: {values}")
        if auto or not ask_yes_no(f"Có muốn khai báo từ khoá tự nhiên cho cột '{col}'?", False):
            continue
        keyword_map = {}
        for v in values:
            kw_raw = ask(f"  Từ khoá người dùng hay gọi giá trị '{v}' là gì? "
                         f"(có thể gõ nhiều từ đồng nghĩa, phân cách bởi dấu phẩy; Enter để bỏ qua giá trị này)")
            for kw in kw_raw.split(","):
                kw = kw.strip().lower()
                if kw:
                    keyword_map[kw] = v
        if keyword_map:
            filters[col] = keyword_map
    return filters


# ============================================================
# BƯỚC CHÍNH: process 1 file trong hàng đợi
# ============================================================
def cmd_process(filename: str, table_name: str, auto: bool):
    src = QUEUE_DIR / filename
    if not src.exists():
        print(f"❌ Không thấy '{filename}' trong hàng đợi. Chạy 'python ingest_table.py list' để xem.")
        return

    print(f"▶ Đang tiền xử lý: {src}")
    if src.suffix.lower() == ".csv":
        df = pd.read_csv(src)
    else:
        df = pd.read_excel(src)

    df, report = preprocess_dataframe(df)
    print_preview(df, report)

    # --- Chọn khóa chính ---
    suggested_pk = suggest_primary_key(df)
    if auto:
        primary_key_cols = suggested_pk
    else:
        primary_key_cols = ask_list("\nChọn khóa chính", suggested_pk)
    primary_key = primary_key_cols[0] if len(primary_key_cols) == 1 else primary_key_cols
    is_unique = not df.duplicated(subset=primary_key_cols).any()
    print(f"   -> Khóa chính {'DUY NHẤT' if is_unique else 'KHÔNG duy nhất (bảng dạng long/time-series)'} theo {primary_key_cols}")

    # --- Các gợi ý còn lại ---
    name_columns = suggest_name_columns(df)
    role_columns = suggest_role_columns(df)
    pii_columns = suggest_pii_columns(df)
    hidden_columns = suggest_hidden_columns(df)
    categorical_cols = suggest_categorical_columns(df)
    disambiguating_columns = suggest_disambiguating_columns(df, primary_key_cols, categorical_cols)

    if not auto:
        print(f"\n--- Xác nhận từng phần cấu hình (Enter để giữ gợi ý) ---")
        name_columns = ask_list("Cột chứa TÊN/ĐỊNH DANH để tra cứu", name_columns)
        role_columns = ask_list("Cột chứa CHỨC VỤ/VAI TRÒ (bỏ trống nếu không có)", role_columns)
        pii_columns = ask_list("Cột PII cần CHẶN (địa chỉ, SĐT...)", pii_columns)
        hidden_columns = ask_list("Cột ẨN (nhiễu nội bộ, không phải PII)", hidden_columns)
        disambiguating_columns = ask_list(
            "Cột PHẢI đi kèm khi trả lời số liệu (nếu khóa không duy nhất)", disambiguating_columns
        )

    categorical_filters = build_categorical_filters_interactive(categorical_cols, auto)

    has_related_text_corpus = False if auto else ask_yes_no(
        "Bảng này có văn bản/tài liệu liên quan cần bổ sung qua RAG không?", False
    )
    description = "" if auto else ask(f"Mô tả ngắn gọn bảng '{table_name}'")
    extra_instructions = "" if auto else ask(
        "Ghi chú thêm cho agent (vd giải thích cột dễ nhầm, để trống nếu không có)"
    )

    # --- Lưu vào "database" (data/processed/tables/*.csv) ---
    out_path = TABLES_DIR / f"{table_name}.csv"
    df.to_csv(out_path, index=False)
    print(f"\n✅ Đã lưu bảng vào: {out_path}")

    # --- Cập nhật registry.json (merge, không ghi đè các bảng khác) ---
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8")) if REGISTRY_PATH.exists() else {}
    registry[table_name] = {
        "path": f"data/processed/tables/{table_name}.csv",
        "primary_key": primary_key,
        "name_columns": name_columns,
        "role_columns": role_columns,
        "pii_columns": pii_columns,
        "hidden_columns": hidden_columns,
        "disambiguating_columns": disambiguating_columns,
        "categorical_filters": categorical_filters,
        "display_columns": [c for c in df.columns if c not in pii_columns and c not in hidden_columns],
        "has_related_text_corpus": has_related_text_corpus,
        "description": description,
        "extra_instructions": extra_instructions,
    }
    REGISTRY_PATH.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✅ Đã cập nhật registry.json (bảng '{table_name}')")

    if categorical_cols and not categorical_filters:
        print(f"\n💡 Gợi ý: phát hiện {len(categorical_cols)} cột có thể cần categorical_filters "
              f"({list(categorical_cols.keys())}) nhưng chưa khai báo từ khoá nào - "
              f"chạy lại KHÔNG dùng --auto nếu muốn khai báo, hoặc tự sửa registry.json.")

    # dọn khỏi hàng đợi sau khi xử lý xong
    src.unlink()
    print(f"✅ Đã xử lý xong, xoá khỏi hàng đợi.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    p_queue = sub.add_parser("queue", help="Đưa 1 file vào hàng đợi chờ xử lý")
    p_queue.add_argument("path")

    sub.add_parser("list", help="Xem hàng đợi")

    p_process = sub.add_parser("process", help="Tiền xử lý + lưu 1 file trong hàng đợi")
    p_process.add_argument("filename", help="Tên file trong hàng đợi (xem bằng lệnh 'list')")
    p_process.add_argument("--table-name", required=True, help="Tên bảng, dùng làm key trong registry.json")
    p_process.add_argument("--auto", action="store_true", help="Tự động dùng hết gợi ý, không hỏi gì")

    args = ap.parse_args()
    if args.command == "queue":
        cmd_queue(args.path)
    elif args.command == "list":
        cmd_list()
    elif args.command == "process":
        cmd_process(args.filename, args.table_name, args.auto)


if __name__ == "__main__":
    main()
