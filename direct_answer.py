"""[N1.5] Trả lời TRỰC TIẾP từ dữ liệu bảng (không qua LLM) cho câu hỏi tra
cứu đơn giản khi matcher đã khớp đúng thực thể.

Lý do: nhánh pandas agent trả về giá trị trần (vd "25.89") -> nhánh "câu ngắn"
đưa LLM diễn đạt lại CHỈ với con số, không nhãn cột -> LLM trả lời "không có
thông tin" (tái hiện 8/8 với "Điểm chuẩn Ngành Công nghệ thông tin 2025").

Chống overfit: KHÔNG có tên bảng/cột cụ thể. Chỉ dựa vào cấu hình registry
(column_labels, display_columns, disambiguating_columns, name_columns,
primary_key) + từ khóa ngôn ngữ chung (ý định tính toán). Bảng mới tự hưởng.

Module thuần (pandas + normalize_vn) để unit test không cần Ollama/FAISS.
"""
from __future__ import annotations

import re

import pandas as pd

import patterns
from multi_entity_matcher import normalize_vn, _contains_word

# Từ khóa (đã normalize) cho thấy câu hỏi cần TÍNH TOÁN/SO SÁNH/LỌC -> để pandas
# agent xử lý như cũ. Bổ sung qua general_config.json khóa
# matcher.compute_intent_keywords (cộng thêm, không thay thế).
COMPUTE_INTENT_DEFAULT = (
    "cao nhat", "thap nhat", "lon nhat", "nho nhat", "nhieu nhat", "it nhat",
    "so sanh", "chenh lech", "tang hay giam", "bien dong", "xu huong",
    "trung binh", "tong", "tong cong", "xep hang", "top", "dung dau",
    "cao hon", "thap hon", "nhieu hon", "it hon", "lon hon", "nho hon",
    "tang", "giam", "tro len", "tro xuong", "vuot", "dat tren", "duoi muc",
    "bao nhieu nganh", "bao nhieu nguoi", "may nganh", "dem", "so luong",
    "khac nhau", "khac biet", "thay doi",
)

DEFAULT_MAX_DIRECT_ROWS = 20


# Dạng câu (không phải từ khóa đơn) cần suy luận/tính toán -> để agent:
# đếm ("có bao nhiêu X", "có mấy"), so sánh nhất ("... nhất", trừ "cập nhật",
# "tiếng/ngôn ngữ/người/văn hóa Nhật", "Nhật Bản"), câu có/không ("có ... không").
_COUNT_RE = re.compile(r"\bco (bao nhieu|may)\b")
_SUPERLATIVE_RE = re.compile(
    r"(?<!\bcap )(?<!\btieng )(?<!\bngu )(?<!\bnguoi )(?<!\bvan hoa )\bnhat\b(?! ban\b)")
_YESNO_RE = re.compile(r"\bco\b.*\bkhong\b|\bkhong\s*$")


def has_compute_intent(question: str, extra=None, yesno_vocab=None) -> bool:
    """yesno_vocab [p1p4]: tập CỤM (bỏ dấu, thường: nhãn cột, synonym, giá trị facet) của bảng. Có thì câu "có … không" chỉ
    tính là lọc/tính toán khi phần giữa "có" và "không" chứa trọn một cụm của bảng ("có chỉ tiêu không", "có XTKH1 không") —
    "có học về AI không", "có chứng chỉ quốc tế không" là câu mô tả. None = hành vi cũ."""
    q = normalize_vn(question)
    q_clean = re.sub(r"[^\w\s]", " ", q)
    kws = list(COMPUTE_INTENT_DEFAULT)
    if isinstance(extra, (list, tuple)):
        kws += [normalize_vn(k) for k in extra if isinstance(k, str) and k.strip()]
    if any(_contains_word(q, k) for k in kws):
        return True
    if _COUNT_RE.search(q_clean) or _SUPERLATIVE_RE.search(q_clean):
        return True
    m = _YESNO_RE.search(q_clean.strip())
    if not m or yesno_vocab is None:
        return bool(m)
    ql = q_clean.lower()
    mid = re.search(r"\bco\b(.*)\bkhong\b", ql) or re.search(r"^(.*)\bkhong\s*$", ql.strip())   # "… X không" (không có "có")
    mid_s = " " + " ".join(mid.group(1).split()) + " " if mid else ""
    return any(p and " " + p + " " in mid_s for p in yesno_vocab)


def _is_empty(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and pd.isna(v):
        return True
    return str(v).strip() in ("", "nan", "None", "—")


def _fmt(v) -> str:
    """140.0 -> '140', 25.89 -> '25.89', chuỗi giữ nguyên."""
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{round(v, 4):g}"
    return str(v).strip()


def _label_phrases(label: str) -> list:
    """Nhãn đầy đủ + các TIỀN TỐ >= 2 từ của nhãn (đã normalize) — vd 'Tổ hợp
    môn xét tuyển' khớp 'tổ hợp môn' nhưng KHÔNG khớp 'xét tuyển' (đuôi nhãn
    quá chung, đã gây chọn nhầm cột). Nhãn 1 từ dùng nguyên nhãn."""
    words = normalize_vn(label).split()
    if len(words) <= 1:
        return [" ".join(words)] if words else []
    return [" ".join(words[:j]) for j in range(2, len(words) + 1)]


def requested_columns(question: str, cols: list, labels: dict, synonyms: dict = None) -> list:
    """Cột mà câu hỏi nhắc tới (qua nhãn tiếng Việt, tên cột gốc, hoặc [gioithieu3] từ đồng nghĩa registry
    column_synonyms — vd "mã xét tuyển" cho cột mã)."""
    q = normalize_vn(question)
    out = []
    for c in cols:
        phrases = _label_phrases(labels.get(c, c)) + [normalize_vn(c)] + [
            normalize_vn(x) for x in ((synonyms or {}).get(c) or []) if isinstance(x, str)]
        if any(p and _contains_word(q, p) for p in phrases):
            out.append(c)
    return out


def render_direct(df: pd.DataFrame, cfg: dict, question: str,
                  year_col: str = "Nam", max_rows: int = DEFAULT_MAX_DIRECT_ROWS):
    """Trả markdown trả lời trực tiếp, hoặc None nếu không đủ điều kiện (để
    caller rơi về pandas agent như cũ). Caller tự kiểm tra ý định tính toán."""
    # Giới hạn áp cho số dòng HIỂN THỊ (sau gộp trùng); df gốc chỉ chặn khi quá lớn.
    if df is None or df.empty or len(df) > max_rows * 10:
        return None
    # Câu có số dạng năm (19xx/20xx) mà bộ nhận diện năm không bắt được (vd 2030)
    # -> không biết lọc thế nào -> không đoán, để agent xử lý.
    if re.findall(r"\b(?:19|20)\d{2}\b", question) and not patterns.extract_years(question):
        return None
    # [s1fix 16/10] extract_years nay nhận cả năm 2030+ / 200x: câu nêu năm mà KHÔNG năm nào có trong các dòng đưa vào
    # (vd "CNTT 2030") -> không đoán, để caller xử lý (nhánh y2030 trả "chưa có dữ liệu năm …"); trước đây chốt ở dòng trên.
    _yrs = set(patterns.extract_years(question))
    if _yrs and year_col and year_col in df.columns:
        _have = {str(v).strip().split(".")[0] for v in df[year_col].dropna()}
        if not (_yrs & _have):
            return None
    labels = cfg.get("column_labels") or {}
    name_cols = [c for c in (cfg.get("name_columns") or []) if c in df.columns]
    pk = cfg.get("primary_key")
    display = [c for c in (cfg.get("display_columns") or []) if c in df.columns]
    # Cột ứng viên: display_columns + cột có nhãn (vd tổ hợp môn có nhãn nhưng
    # không nằm trong display_columns). df đã bỏ pii/hidden từ matcher.
    candidates = display + [c for c in labels if c in df.columns and c not in display]
    if not candidates:
        return None

    context = [c for c in ([year_col] + list(cfg.get("disambiguating_columns") or []))
               if c in df.columns]
    identity = set(name_cols) | ({pk} if pk else set())
    # Cột NGỮ CẢNH cũng có thể được hỏi đích danh (vd "phương thức nào"), trừ cột năm.
    asked = [c for c in requested_columns(question, candidates, labels, cfg.get("column_synonyms"))
             if c != year_col and c not in identity - {pk}]
    if not asked:
        # Câu không nêu rõ cột nào (vd "kỷ luật... học bổng" khớp nhầm ngành Luật,
        # "mã tuyển sinh") -> KHÔNG đoán, để agent/LLM xử lý như cũ.
        return None
    # Hỏi đích danh mã/khóa chính (vd "mã ngành") -> giữ pk trong asked.
    n_entities = df[pk].astype(str).nunique() if pk in df.columns else 1

    def is_const(c):
        return df[c].map(_fmt).nunique() <= 1

    if len(df[asked].map(_fmt).drop_duplicates()) == 1:
        if len(df) == 1:
            # 1 dòng: nêu đủ ngữ cảnh (năm/phương thức/thang điểm) ở câu mở đầu.
            shown = [c for c in context if c not in asked] + asked
        else:
            # Giá trị không đổi qua nhiều dòng (vd mã ngành mọi năm): chỉ giữ năm
            # nếu câu hỏi có nêu năm — ngữ cảnh khác không liên quan.
            years_asked = bool(patterns.extract_years(question))
            shown = ([year_col] if years_asked and year_col in df.columns and is_const(year_col)
                     else []) + asked
    else:
        shown = [c for c in context if c not in asked] + asked
    if n_entities > 1:
        shown = name_cols[:1] + [c for c in shown if c not in name_cols]

    view = df[shown].copy()
    view = view.loc[:, [c for c in view.columns if not view[c].map(_is_empty).all()]]
    if view.empty or view.shape[1] == 0:
        return None
    view = view.drop_duplicates()
    if len(view) > max_rows:
        return None
    if asked and not any(c in view.columns for c in asked):
        return None   # cột được hỏi rỗng hết -> để agent/LLM xử lý như cũ

    # Cột NGỮ CẢNH (năm/phương thức/thang điểm...) có 1 giá trị duy nhất -> nêu ở
    # câu mở đầu thay vì lặp trong bảng.
    const_cols = [c for c in view.columns
                  if c in context and c not in asked and view[c].map(_fmt).nunique() == 1]
    entity_name = ""
    if n_entities == 1 and name_cols:
        vals = [v for v in df[name_cols[0]].tolist() if not _is_empty(v)]
        entity_name = _fmt(vals[0]) if vals else ""

    def label(c):
        return labels.get(c, c)

    # [GĐ-B6] Câu mẫu tự nhiên (không LLM): "Điểm chuẩn của ngành **X** năm 2020
    # (phương thức xét tuyển Chuẩn) là **35.6**." — số liệu giữ nguyên văn.
    year_val = ""
    ctx_parts = []
    for c in const_cols:
        v = view[c].iloc[0]
        if _is_empty(v):
            continue
        if c == year_col:
            year_val = _fmt(v)
        else:
            ctx_parts.append(f"{label(c)[:1].lower() + label(c)[1:]} {_fmt(v)}")
    body_cols = [c for c in view.columns if c not in const_cols]
    nouns = cfg.get("entity_nouns") or []
    if entity_name:
        who = f"{nouns[0]} **{entity_name}**" if nouns else f"**{entity_name}**"
    else:
        who = ""
    scope = (f" năm {year_val}" if year_val else "") + (f" ({'; '.join(ctx_parts)})" if ctx_parts else "")

    if len(view) == 1:
        row = view.iloc[0]
        cols = [c for c in body_cols if not _is_empty(row[c])]
        if not cols:
            return None
        if len(cols) == 1:
            c = cols[0]
            w = who
            if nouns and entity_name and _contains_word(normalize_vn(label(c)), normalize_vn(nouns[0])):
                w = f"**{entity_name}**"          # "Mã ngành của ngành X" -> "Mã ngành của X"
            subj = f"{label(c)} của {w}" if w else label(c)
            return f"{subj}{scope} là **{_fmt(row[c])}**."
        head = (f"Thông tin của {who}{scope}:" if who else f"Dữ liệu tra cứu được{scope}:")
        return head + "\n" + "\n".join(f"- {label(c)}: **{_fmt(row[c])}**" for c in cols)

    asked_shown = [c for c in asked if c in body_cols]
    by_cols = [c for c in body_cols if c not in asked_shown and c not in name_cols
               and not view[c].map(_is_empty).any()]      # cột ghi chú (có ô trống) không phải "theo từng"
    what = ", ".join(label(c)[:1].lower() + label(c)[1:] for c in asked_shown) or "dữ liệu"
    what = what[:1].upper() + what[1:]
    head = f"{what} của {who}{scope}" if who else f"{what}{scope}"
    if by_cols:
        names = [label(c).lower() for c in by_cols]
        head += " theo từng " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " và " + names[-1])
    head += ":"
    header = "| " + " | ".join(label(c) for c in body_cols) + " |"
    sep = "|" + "|".join("---" for _ in body_cols) + "|"
    rows = ["| " + " | ".join("" if _is_empty(r[c]) else _fmt(r[c]) for c in body_cols) + " |"
            for _, r in view.iterrows()]
    return head + "\n\n" + "\n".join([header, sep] + rows)


_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def numbers_dropped(answer_text: str, source_text: str, ignore: set) -> bool:
    """[N1.5] Lưới an toàn: nguồn có số liệu quan trọng mà câu trả lời KHÔNG
    chứa số nào trong đó -> LLM đã đánh rơi dữ liệu (vd "không có thông tin").
    `ignore`: số nghiệp vụ không tính (năm, thang điểm...)."""
    def norm(s):
        s = s.replace(",", ".")
        try:
            f = float(s)
            return str(int(f)) if f.is_integer() else f"{f:g}"
        except ValueError:
            return s
    # Bỏ chuỗi số >= 8 chữ số (SĐT, mã định danh) — không phải "số liệu" cần giữ.
    src = {norm(n) for n in _NUM_RE.findall(source_text or "")
           if len(re.sub(r"\D", "", n)) < 8}
    src = {n for n in src if n not in ignore and ("." in n or float(n) >= 100)}
    if not src:
        return False
    ans = {norm(n) for n in _NUM_RE.findall(answer_text or "")}
    return not (src & ans)
