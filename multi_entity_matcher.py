"""
TẦNG 0 tổng quát 
Đọc registry.json, tự build dictionary tra cứu cho MỌI bảng đã đăng ký.
Thêm bảng mới (phòng ban, chương trình đào tạo...) = thêm 1 mục JSON,
KHÔNG sửa file này.

Khóa chính khai báo trong registry ("primary_key") dùng CHUNG cho 2 việc:
  1. Ở đây: định danh chính xác 1 bản ghi sau khi regex/dictionary match được
     tên -> tránh mọi nhầm lẫn khi có tên trùng/gần giống.
  2. Sau này (sơ đồ "Phát hiện xung đột - dữ liệu có cấu trúc"): CHÍNH bảng
     khóa này là cột dùng để so khớp production vs staging khi phát hiện
     dữ liệu mới/trùng lặp/thay đổi.
  -> Không cần thiết kế 2 hệ khóa khác nhau cho 2 mục đích.

Cách dùng:
    from multi_entity_matcher import MultiEntityMatcher
    matcher = MultiEntityMatcher("registry.json")
    result = matcher.match("Bùi Cẩm Vân giữ chức vụ gì")
    # result = [TableMatch(table="giangvien", pk="vanbc@neu.edu.vn", row={...})]
"""

import json
import re
import sys
import unicodedata
import difflib
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

# chuẩn hóa dữ liệu
# Đưa chữ về cùng dạng để so sánh, ví dụ "Kế Toán" -> "ke toan".
def normalize_vn(text: str) -> str:
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("đ", "d").replace("Đ", "D")
    return re.sub(r"\s+", " ", text).strip().lower()


# [G2b] Dạng chuẩn để KHỚP TÊN: bỏ dấu câu tách từ ( ) [ ] & / , ; : + – … (trước đây tên kết thúc bằng ")" không bao
# giờ khớp vì ranh giới \b — 23/115 tên ngành). GIỮ "*" (có nghĩa, vd "Quản trị khách sạn**" là chương trình riêng) và
# "-" nối 2 chữ ("e-som"); "-" đứng riêng giữa 2 khoảng trắng coi như dấu câu.
_MATCH_PUNCT_RE = re.compile(r"[()\[\]{}&/,;:+|\"“”‘’–—…?!]")


# Khi khớp tên, bỏ thêm dấu câu: "Marketing (MKT)" -> "marketing mkt".
def match_norm(text: str) -> str:
    s = _MATCH_PUNCT_RE.sub(" ", normalize_vn(text))
    s = re.sub(r"(?:^|\s)-+(?=\s|$)", " ", s)
    s = re.sub(r"(?<=\w)\.(?=\s|$)", " ", s)          # dấu chấm cuối câu / sau từ
    return re.sub(r"\s+", " ", s).strip()


# Gán khóa chính SUY RA từ tên (tất định, ổn định qua các lần nạp lại): "~ten:<match_norm(tên ở cột name_columns[0])>".
SYNTH_PK_PREFIX = "~ten:"


def is_synth_pk(pk_val) -> bool:
    return isinstance(pk_val, str) and pk_val.startswith(SYNTH_PK_PREFIX)


def _blank_pk_mask(df: "pd.DataFrame", pk_col: str) -> "pd.Series":
    """Mask các dòng có pk trống/rỗng/NaN."""
    s = df[pk_col]
    return s.isna() | (s.astype(str).str.strip().isin(["", "nan", "None"]))

# lấy khóa từ bảng
def row_pk(row, cfg: dict) -> str:
    """Khóa chính của 1 dòng: giá trị thật, hoặc khóa suy ra từ tên khi trống (xem SYNTH_PK_PREFIX)."""
    pk_val = clean_cell(row.get(cfg["primary_key"]))
    if pk_val or cfg.get("index_rows_without_pk", True) is False:
        return pk_val
    for col in cfg.get("name_columns") or []:
        raw = row.get(col)
        if isinstance(raw, str) and raw.strip():
            k = match_norm(raw)
            return SYNTH_PK_PREFIX + k if k else ""
        break   # chỉ dùng cột tên đầu tiên (tên chính) để khóa không phụ thuộc thứ tự cột phụ
    return ""


def select_rows_by_pk(df: "pd.DataFrame", cfg: dict, pk_val) -> "pd.DataFrame":
    """Mọi dòng của 1 khóa chính (thật hoặc suy ra). Dùng chung cho matcher.rows_by_pk và source_checksum."""
    pk_col = cfg["primary_key"]
    if df is None or pk_col not in df.columns:
        return df.iloc[0:0] if df is not None else pd.DataFrame()
    pk_val = str(pk_val).strip()
    if is_synth_pk(pk_val):
        names = (cfg.get("name_columns") or [None])[0]
        if not names or names not in df.columns:
            return df.iloc[0:0]
        key = pk_val[len(SYNTH_PK_PREFIX):]
        m = _blank_pk_mask(df, pk_col) & (df[names].fillna("").astype(str).map(match_norm) == key)
        return df[m]
    return df[df[pk_col].astype(str).str.strip() == pk_val]

# SINH BIẾN THỂ TÊN (để khớp linh hoạt)
def name_key_variants(raw: str) -> set:
    """Các dạng khóa của 1 tên: chuẩn khớp; "&" -> "và"; "e-som" -> "e som" / "esom"."""
    base = match_norm(raw)
    out = {base, match_norm(str(raw).replace("&", " và "))}
    for s in list(out):
        if re.search(r"\w-\w", s):
            out.add(re.sub(r"(?<=\w)-(?=\w)", " ", s))
            out.add(re.sub(r"(?<=\w)-(?=\w)", "", s))
    return {s for s in out if s}


def _key_spans(q: str, key: str) -> list:
    """Vị trí khớp NGUYÊN CỤM (không cắt ngang từ). Khác \\b: khóa được phép bắt đầu/kết thúc bằng ký tự không phải chữ."""
    return [m.span() for m in re.finditer(r"(?<!\w)" + re.escape(key) + r"(?!\w)", q)]


def auto_alias_candidates(raw: str) -> set:
    """Sinh bí danh từ CẤU TRÚC tên:
    - Lấy nội dung trong ngoặc: "QTKD (BBAE)" -> "BBAE"
    - Bỏ phần ngoặc: "Quản trị (BBAE)" -> "Quản trị"
    - Bỏ đuôi sau "/": "A/B" -> "A"
    """    
    raw = str(raw or "")
    cands = set(re.findall(r"\(([^()]+)\)", raw))
    no_suffix = re.sub(r"\s*/[^/()]*$", "", raw).strip()
    cands.add(no_suffix)
    cands.add(re.sub(r"\s*\([^()]*\)", " ", no_suffix).strip())
    out = set()
    for c in cands:
        out |= name_key_variants(c)
    return {c for c in out if c and c not in name_key_variants(raw)}


# ---------------------------------------------------------------------------
# [FIX-1] Ngưỡng chống match quá rộng. Đọc từ general_config.json (khóa
# "matcher"), thiếu -> default an toàn. Không phụ thuộc file config tồn tại.
# ---------------------------------------------------------------------------
DEFAULT_MAX_REASONABLE_HITS = 50     # > ngưỡng này (không phải group) -> coi như KHÔNG match entity
DEFAULT_SINGLE_ROLE_SMALL_HITS = 10  # nhánh role đơn lẻ: > ngưỡng này thì kiểm tra role quá chung

# Role QUÁ CHUNG: không phân biệt được ai với ai (đã normalize_vn).
GENERIC_ROLE_PHRASES = frozenset({
    "giang vien", "giang vien chinh", "giang vien thinh giang",
    "giang vien co huu", "can bo", "nhan vien", "chuyen vien",
    "giao vien", "hang iii", "hang ii", "hang i",
})


def _matcher_cfg() -> dict:
    """Đọc cấu hình matcher từ general_config.json; lỗi/thiếu -> {} (dùng default)."""
    try:
        from general_config import get_config
        c = get_config().get("matcher") or {}
        return c if isinstance(c, dict) else {}
    except Exception:
        return {}


def _as_int(v, default: int) -> int:
    try:
        v = int(v)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default


def _is_generic_role_phrase(cand: str, extra: set = frozenset()) -> bool:
    """True nếu cụm role chỉ gồm từ chung (vd 'giang vien', 'giang vien chinh')."""
    c = (cand or "").strip()
    return c in GENERIC_ROLE_PHRASES or c in extra


# [faq70-pii] Phân loại giá trị PII dạng chữ theo ĐỘ CHI TIẾT (không theo số chữ).
# Lỗi cũ: home_adress = "Hà Nội" (hoặc ", Đồng Tâm, Hai Bà Trưng, Hà Nội" = phường của trường,
# ", , ,") được dùng làm chuỗi che -> mọi "Hà Nội"/địa chỉ trường trong câu trả lời bị ẩn.
# - Giá trị chỉ gồm đơn vị hành chính (<= 3 đoạn phường/quận/tỉnh, không số, không dấu hiệu
#   cấp nhỏ hơn phường) không xác định được 1 người -> không dùng để che theo chuỗi.
#   (Nhánh bảng vẫn bỏ cả cột PII khỏi dữ liệu đưa agent — dataframe_safe/rows_by_pk.)
# - Giá trị chi tiết: che bản đầy đủ + các phần đầu >= 2 đoạn có chữ số (chặn lộ địa chỉ bị cắt
#   ngắn, vd "Số 5, ngách 12, ngõ 82").
_PII_FINE_MARKER_RE = re.compile(
    r"(?<!\w)(?:số|so|sn|ngõ|ngo|ngách|ngach|hẻm|hem|kiệt|kiet|đường|duong|phố|pho|thôn|thon|xóm|xom|"
    r"ấp|ap|bản|tổ|to|tòa|toà|toa|nhà|nha|căn|can hộ|chung cư|cc|kđt|khu|tập thể|lô|lo|km|"
    r"phòng|biệt thự|villa|block|tầng|apartment|room|street|st\.)(?!\w)", re.I)


def pii_text_variants(val: str) -> set:
    """Chuỗi dùng để che theo giá trị cho 1 ô PII dạng chữ; rỗng = không đủ cụ thể để che."""
    v = re.sub(r"\s+", " ", str(val or "")).strip(" ,;:.-–")
    if not v:
        return set()
    segs = [s.strip() for s in re.split(r"[,;]", v) if s.strip()]
    # ô nhãn rỗng kiểu "Điện thọai: CQ: ; Mobile:" -> mọi đoạn kết thúc bằng ':'
    if not segs or all(s.endswith(":") or not re.search(r"[^\W\d_]", s) for s in segs):
        return set()
    if not re.search(r"\d", v) and not _PII_FINE_MARKER_RE.search(v) and len(segs) <= 3:
        return set()   # chỉ cấp hành chính (phường/quận/tỉnh) -> không định danh
    out = {v}
    for k in range(2, len(segs)):
        pre = ", ".join(segs[:k])
        if re.search(r"\d", pre) and len(pre) >= 10:
            out.add(pre)
    return out


def clean_cell(v) -> str:
    return "" if pd.isna(v) else str(v).strip()


def _candidate_o_vi_tri_chinh(role_key: str, cand: str, q_words: list) -> bool:
    """True nếu 'cand' ở VỊ TRÍ CHÍNH trong role_key (đầu / sau '-' / sau 'pho' nếu câu có 'pho').
    Ngăn candidate vị trí-only (vd 'truong thanh vien') match nhầm role phụ."""    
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


# [faq70-role] Định ngữ chức vụ mâu thuẫn. Nhánh chức vụ đơn lẻ khớp MẢNH ĐẦU của chức vụ dài hơn nên
# "Chủ tịch Công đoàn" khớp "chu tich" của "Chủ tịch Hội CCB khoa…", "Phó Bí thư Đảng ủy" khớp "Bí thư Đảng ủy…".
# Từ nối/hỏi sau cụm chức vụ trong câu không tính là định ngữ ("Giám đốc là ai" vẫn khớp "Giám đốc Đại học").
_ROLE_Q_FUNCTION_WORDS = frozenset(
    "la ai cua o tai nao gi hien nay duoc co va thi the hay cho toi minh biet voi ve nhung cac nguoi khong bao nhieu "
    "trong ngoai giu chuc vu ten email so dien thoai sdt cung hien_nay moi truoc sau nhiem ky vay a nhe "
    "dai hoc truong neu ktqd dhktqd kinh te quoc dan".split())

# Vế chức vụ còn định ngữ (ngoài tên trường) mà câu hỏi dừng ở cụm chức vụ -> người đó cụ thể hơn câu hỏi
# ("Phó Bí thư là ai" ≠ "Phó Bí thư Đoàn TN [bộ môn]"); "Giám đốc là ai" vẫn khớp "Giám đốc Đại học".
_ROLE_INSTITUTION_WORDS = frozenset("dai hoc truong neu ktqd dhktqd kinh te quoc dan".split())


def _role_qualifier_conflict(role_key: str, cand: str, words: list, pho_only: bool = False) -> bool:
    """True nếu MỌI vế chức vụ chứa `cand` trong role_key mâu thuẫn định ngữ với câu hỏi (xem chú thích trên)."""
    span = _word_span(words, cand)
    if not span:
        return False
    cw = cand.split()
    q_pho = span[0] > 0 and words[span[0] - 1] == "pho"
    qcont = words[span[1]:]
    found = False
    for seg in re.split(r"\s+[-–]\s+", re.sub(r"\([^)]*\)", " ", role_key)):
        sw = seg.split()
        for i in range(len(sw) - len(cw) + 1):
            if sw[i:i + len(cw)] != cw:
                continue
            found = True
            if q_pho and not (i > 0 and sw[i - 1] == "pho"):
                continue                                  # câu hỏi Phó, người này không phải Phó
            if pho_only:
                return False
            rcont = sw[i + len(cw):]
            k = 0
            while k < len(qcont) and k < len(rcont) and qcont[k] == rcont[k]:
                k += 1
            if k < len(qcont) and k < len(rcont) and qcont[k] not in _ROLE_Q_FUNCTION_WORDS:
                continue                                  # "chủ tịch | công đoàn" vs "chủ tịch | hội ccb"
            if (k < len(rcont) and rcont[k] not in _ROLE_INSTITUTION_WORDS
                    and (k >= len(qcont) or qcont[k] in _ROLE_Q_FUNCTION_WORDS)):
                continue      # câu dừng ở "chủ tịch công đoàn (là ai)", người này "… công đoàn | đơn vị" (cụ thể hơn)
            return False                                  # có ít nhất 1 vế không mâu thuẫn
    return found


# [s1fix 16/10] Từ của câu hỏi cho các cơ chế chức vụ / đơn vị / alias: bỏ dấu câu dính ở HAI ĐẦU từ ("marketing?" ->
# "marketing"; trước đây "Ai là Trưởng khoa của Khoa Marketing?" không khớp đơn vị "khoa marketing"). Dấu nối "-"/"–" đứng
# riêng và dấu bên trong tên ("ke toan - kiem toan") giữ nguyên vì khóa đơn vị/chức vụ chứa chúng.
_EDGE_PUNCT = "?!.,;:\"'“”‘’()[]{}…"


def _q_words(q_norm: str) -> list:
    return [w for w in (x.strip(_EDGE_PUNCT) for x in q_norm.split()) if w]


def _ordered_spans(words: list) -> list:
    """Cụm 2..6 từ liên tiếp, không trùng, sắp dài -> ngắn; cùng độ dài thì cụm ĐỨNG SAU trước (tiếng Việt: chức vụ
    đứng trước tên đơn vị — "phó giám đốc | trung tâm thư viện": "thu vien" là đơn vị, "giam doc" là chức vụ)."""
    first = {}
    for i in range(len(words)):
        for j in range(i + 2, min(i + 7, len(words) + 1)):
            first.setdefault(" ".join(words[i:j]), i)
    return sorted(first, key=lambda c: (-len(c), -first[c]))

def _word_span(words: list, cand: str):
    """[adtq] (i, j) của lần xuất hiện đầu tiên của cụm `cand` trong danh sách từ; None nếu không có."""
    cw = cand.split()
    for i in range(len(words) - len(cw) + 1):
        if words[i:i + len(cw)] == cw:
            return (i, i + len(cw))
    return None


def _expand_span(words: list, span, keys) -> tuple:
    """[adtq] Nới span cụm đơn vị sang hai bên theo các từ của khóa đơn vị đã khớp (cụm ứng viên giới hạn 6 từ nên "trung
    tâm ứng dụng công nghệ thông tin" chỉ khớp phần "ung dung … thong tin")."""
    best = span
    for k in keys:
        kw = k.split()
        n = span[1] - span[0]
        for o in range(len(kw) - n + 1):
            if kw[o:o + n] != words[span[0]:span[1]]:
                continue
            i, j, a, b = span[0], span[1], o, o + n
            while i > 0 and a > 0 and words[i - 1] == kw[a - 1]:
                i, a = i - 1, a - 1
            while j < len(words) and b < len(kw) and words[j] == kw[b]:
                j, b = j + 1, b + 1
            if j - i > best[1] - best[0]:
                best = (i, j)
    return best


def _spans_overlap(a, b) -> bool:
    return bool(a and b and a[0] < b[1] and b[0] < a[1])


def _role_complete(role_key: str, cand: str) -> bool:
    """[adtq] `cand` là TRỌN một chức vụ trong role_key (cả khóa / một vế quanh '-' / bỏ phần ngoặc, có thể kèm 'pho'),
    không phải mảnh đầu của chức vụ dài hơn ("giam doc trung tam" ⊂ "giam doc trung tam thu vien" là mảnh dở)."""
    for seg in re.split(r"\s+[-–]\s+", re.sub(r"\([^)]*\)", " ", role_key)):
        seg = " ".join(seg.split())
        if seg == cand or seg == "pho " + cand:
            return True
    return False


def _contains_word(s: str, sub: str) -> bool:
    """[GĐ2-B1] True nếu 'sub' xuất hiện trong 's' như 1 CỤM TỪ nguyên vẹn
    (ranh giới từ bằng \b). Cả 's' và 'sub' PHẢI đã normalize (bỏ dấu,
    lowercase, gộp space).

    Khắc phục bug cũ: `sub in s` cho phép cắt ngang từ, vd
      "abc xdefghi jkl" chứa "defghi jkl" (substring) → SAI.
    Với _contains_word: False vì 'x' và 'd' liền kề không có ranh giới từ.
    """
    if not s or not sub:
        return False
    return re.search(r"\b" + re.escape(sub) + r"\b", s) is not None


# [bgd] CỤM TÊN TRƯỜNG (phạm vi): "Đại học Kinh tế Quốc dân / KTQD / NEU" nêu trước hay sau tên đơn vị chỉ cho biết đơn vị
# thuộc trường, KHÔNG phân biệt đơn vị nào. Khớp đơn vị theo chuỗi con làm "…Đại học Kinh tế Quốc dân" khớp nhầm "Nhà xuất
# bản Trường Đại học Kinh tế quốc dân" thay vì "Ban Giám đốc [Đại học KTQD]". Mặc định dưới đây; thêm bằng
# general_config.json -> matcher.institution_phrases.
_DEFAULT_INSTITUTION_PHRASES = ("truong dai hoc kinh te quoc dan", "dai hoc kinh te quoc dan", "dhktqd", "ktqd", "neu")
_BARE_SCOPE_TAIL = ("dai hoc", "truong")      # chỉ là phương án SAU CÙNG khi cụm đầy đủ không khớp khóa nào


def _institution_phrases() -> list:
    extra = _matcher_cfg().get("institution_phrases") or []
    ph = {normalize_vn(x) for x in extra if isinstance(x, str)} | set(_DEFAULT_INSTITUTION_PHRASES)
    return sorted((p for p in ph if p), key=len, reverse=True)


def _is_pure_scope(cand: str, phrases=None) -> bool:
    """[bgd] `cand` (>= 2 từ) chỉ là (một đoạn của) cụm tên trường -> không phân biệt đơn vị, không dùng để khớp."""
    return len(cand.split()) >= 2 and any(_contains_word(p, cand) for p in (phrases or _institution_phrases()))


def _strip_scope_tail(cand: str, bare: bool = False, phrases=None) -> str:
    """[bgd] Bỏ cụm tên trường ở ĐUÔI `cand` ("ban giam doc dai hoc ktqd" -> "ban giam doc"); bare=True bỏ thêm "đại học"/"trường"."""
    tails = list(phrases or _institution_phrases()) + (list(_BARE_SCOPE_TAIL) if bare else [])
    cur = cand
    while True:
        for t in tails:
            if cur.endswith(" " + t) and len(cur) > len(t) + 1:
                cur = cur[:-(len(t) + 1)].strip()
                break
        else:
            return cur


# [dinhtuyen-1] CHỐNG VA CHẠM BỎ DẤU ở khớp CHỨC VỤ / ĐƠN VỊ: khớp theo dạng bỏ dấu làm "công nhận" ≡ "công nhân" (ngạch
# "Công nhân viên chức"), "hiệu trưởng" ≡ "hiệu trường"... Quy tắc chung: người dùng ĐÃ GÕ DẤU thì dấu phải khớp một cách viết có
# thật trong dữ liệu; đoạn câu hoàn toàn không dấu thì vẫn khớp theo dạng bỏ dấu (không thể phân biệt). Cờ: matcher.diacritic_guard.
def _nfc_lower(s: str) -> str:
    return unicodedata.normalize("NFC", s or "").lower()


def _has_marks(s: str) -> bool:
    return any(ord(c) > 127 for c in s)


def _diac_pairs(question: str):
    """[(từ_bỏ_dấu, từ_gốc_chữ_thường)] cùng cách cắt với _q_words; None nếu không thẳng hàng (khi đó không áp bộ chặn)."""
    nw = [x for x in (t.strip(_EDGE_PUNCT) for t in normalize_vn(question).split()) if x]
    ow = [x for x in (t.strip(_EDGE_PUNCT) for t in _nfc_lower(question).split()) if x]
    return list(zip(nw, ow)) if len(nw) == len(ow) else None


def _diac_map(question: str) -> dict:
    pairs = _diac_pairs(question)
    if not pairs or not _matcher_cfg().get("diacritic_guard", True):
        return {}
    out = {}
    for i in range(len(pairs)):
        for j in range(i + 1, min(i + 8, len(pairs) + 1)):
            out.setdefault(" ".join(w for w, _ in pairs[i:j]), " ".join(o for _, o in pairs[i:j]))
    return out


# [GĐ-B4] Khóa tên "yếu": 1 từ thuần chữ (vd ngành "Luật", "Marketing") dễ trùng một
# âm tiết trong từ ghép ("kỷ luật", "pháp luật", "chiến lược marketing"). Khóa yếu chỉ
# được tính khi có ĐIỂM NEO trong câu hỏi:
#   (1) đứng ngay sau danh từ loại thực thể của bảng (registry "entity_nouns", vd "ngành");
#   (2) đứng ngay sau NHÃN CỘT của bảng (column_labels, vd "điểm chuẩn", "chỉ tiêu");
#   (3) là toàn bộ phần nội dung của câu (phần còn lại chỉ là nhãn cột/danh từ loại/
#       năm/số/từ hỏi), vd "Luật 2024", "Luật điểm chuẩn bao nhiêu".
# Từ hỏi/từ đệm cho (3) — bổ sung qua general_config.json: matcher.weak_key_stopwords.
DEFAULT_WEAK_KEY_STOPWORDS = (
    "la bao nhieu nam nao the nhu gi cua co khong cho minh toi em hoi xem nhe a vay ve "
    "va voi hay hoac duoc bi o tai trong cac nhung mot may nhat thong tin tra cuu biet "
    "hien nay hien tai ra sao"
).split()
_WEAK_KEY_RE = re.compile(r"[a-z]+")
_ANCHOR_SKIP_WORDS = {"cua", "ve", "cho"}   # "điểm chuẩn CỦA luật" vẫn tính là ngay sau

# Sau đoạn def clean_cell(v) và trước @dataclass TableMatch, thêm:

_PANDAS_DTYPE = {"string": "string", "int": "Int64",
                 "float": "Float64", "bool": "boolean"}


def read_csv_with_dtypes(path, cfg: dict) -> "pd.DataFrame":
    """Đọc CSV theo column_dtypes khai trong registry — QUAN TRỌNG để cột
    mobile/cccd/mã không bị pandas convert sang số (mất số 0 đầu, vd
    0917561985 -> 917561985.0). Nếu bảng chưa khai column_dtypes (bảng cũ
    chưa qua UI mới), fallback đọc bình thường nhưng ép các cột có tên
    giống SĐT/mã về string để phòng hờ."""
    dtype_map = cfg.get("column_dtypes") or {}
    pandas_dtype_arg = {c: _PANDAS_DTYPE[t] for c, t in dtype_map.items()
                        if t in _PANDAS_DTYPE}

    # Fallback phòng vệ cho bảng chưa khai column_dtypes — vẫn quét tên cột
    # để tránh bug SĐT/mã bị convert số, đây là lỗi điển hình đã gặp.
    if not pandas_dtype_arg:
        import re as _re
        phone_hint = _re.compile(r"phone|mobile|dien_thoai|điện_thoại|sdt|sđt|"
                                  r"so_dien_thoai|tel|\bđt\b", _re.I)
        id_hint = _re.compile(r"^(ma_|mã_|cccd|cmnd|bhxh|tax_code|mst|"
                               r"bank_acc|so_tk|email)", _re.I)
        try:
            header = pd.read_csv(path, nrows=0)
            for c in header.columns:
                if phone_hint.search(str(c)) or id_hint.search(str(c)):
                    pandas_dtype_arg[c] = "string"
        except Exception:
            pass

    return pd.read_csv(path, dtype=pandas_dtype_arg or None,
                       keep_default_na=False, na_values=[""])


@dataclass
class TableMatch:
    table: str          # tên bảng trong registry, vd "giangvien"
    pk: str              # giá trị khóa chính của bản ghi khớp
    rows: "pd.DataFrame" = None   # TOÀN BỘ dòng khớp khóa này (đã lọc PII), 1 hoặc nhiều dòng
    ten_khop: str = ""    # chuỗi thực sự khớp trong câu hỏi


class MultiEntityMatcher:
    # CÁCH ĐỌC NHANH: __init__ -> _load_all (nạp bảng) -> match (tìm) -> rows_by_pk (lấy dòng).
    def __init__(self, registry_path: str, base_dir: str = ".", fuzzy_cutoff: float = 0.88):
        self.fuzzy_cutoff = fuzzy_cutoff
        self.base_dir = Path(base_dir)
        self.registry: dict = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        self._tables: dict[str, pd.DataFrame] = {}
        self._lookup: dict[str, list[tuple[str, str]]] = {}   # normalized_name -> [(table, pk), ...]
        self._role_lookup: dict[str, list[tuple[str, str]]] = {}  # normalized_role_value -> [(table, pk), ...]
        self._group_lookup: dict[str, list[tuple[str, str]]] = {}  # normalized_group_value -> [(table, pk), ...] - vd department, dùng riêng cho câu hỏi "X gồm những ai"
        self._keys_sorted: list[str] = []
        self._pho_pks: set = set()
        # [GĐ2-B1-v3] Alias + loại trường thành viên
        self._alias_lookup: dict = {}              # {alias_key_norm: [(table, pk)]}
        self._alias_keys: list = []                # alias_key sorted by len desc
        self._truong_thanh_vien_pks: set = set()   # {(table, pk)} có position chứa "(truong thanh vien)"

        self._role_keys: list[str] = []
        self._diac_forms: dict[str, set] = {}      # [dinhtuyen-1] cụm bỏ dấu -> {cách viết có dấu có thật}
        self._name_aliases: dict = {}              # [G2b] (table, pk) -> [bí danh đã nhận]
        self._load_all()

    def _has_truong_cu_the(self, q_norm: str) -> bool:
        """True nếu câu hỏi nêu 'trường thành viên' HOẶC 'trường X' (X là tên
        thật của group trong registry — word boundary). Dùng để quyết định
        KHÔNG áp alias (giữ match gốc 7 người / người cụ thể)."""
        if "truong thanh vien" in q_norm:
            return True
        for gk in self._group_keys:
            if gk.startswith("truong ") and _contains_word(q_norm, gk):
                return True
        return False

    # ------------------------------------------------------------------
    # QUAN TRỌNG: đọc các CSV trong registry, lập từ điển tra theo tên, chức vụ và đơn vị.
    def _load_all(self):
        for table_name, cfg in self.registry.items():
            path = self.base_dir / cfg["path"]
            df = read_csv_with_dtypes(path, cfg)
            df.columns = df.columns.str.strip()
            # [bgd] "Ban Giám đốc\xa0" ≠ "Ban Giám đốc" với group-by/so sánh chuỗi của pandas (dữ liệu dán từ Excel/Word):
            # đổi khoảng trắng lạ -> khoảng trắng thường, cắt hai đầu. Chỉ bản trong bộ nhớ; CSV gốc và checksum không đổi.
            for _c in df.columns[df.dtypes.map(lambda t: t == object or str(t) == "string")]:
                df[_c] = df[_c].map(lambda v: re.sub(r"[  ​  ]+", " ", v).strip()
                                    if isinstance(v, str) else v)
            self._tables[table_name] = df

            pk_col = cfg["primary_key"]
            name_cols = cfg["name_columns"]
            alias_cands: dict = {}                 # [G2b] bí danh tự sinh -> {pk}

            for _, row in df.iterrows():
                pk_val = row_pk(row, cfg)            # [s1fix] khóa suy ra khi trống khóa chính
                if not pk_val:
                    continue
                for col in name_cols:
                    raw = row.get(col)
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    for key in name_key_variants(raw):
                        self._lookup.setdefault(key, []).append((table_name, pk_val))
                    for al in auto_alias_candidates(raw):
                        alias_cands.setdefault(al, set()).add(pk_val)
                # cho phép tra cứu thẳng bằng khóa chính (mã ngành, email...) — khóa suy ra thì không (đã có tên)
                if not is_synth_pk(pk_val):
                    pk_key = match_norm(pk_val)
                    self._lookup.setdefault(pk_key, []).append((table_name, pk_val))

                # role_columns: chức vụ/học hàm - dùng cho câu hỏi KHÔNG nêu tên
                # (vd "Giám đốc Đại học là ai", không phải "X giữ chức vụ gì").
                # Hướng khớp NGƯỢC với tên: ở đây kiểm tra xem cụm từ trong CÂU HỎI
                # có phải là 1 đoạn con nằm TRONG giá trị chức vụ hay không (vì câu
                # hỏi thường ngắn hơn, generic hơn giá trị đầy đủ trong dữ liệu,
                # vd hỏi "giám đốc đại học" nhưng dữ liệu ghi "Bí thư Đảng ủy -
                # Giám đốc Đại học") - nên lưu riêng, xử lý ở hàm match().
                for col in cfg.get("role_columns", []):
                    raw = row.get(col)
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    key = normalize_vn(raw)
                    if key:
                        self._register_forms(raw)
                        self._role_lookup.setdefault(key, []).append((table_name, pk_val))

                        # [GĐ2-B1-v3] Áp alias cho cột này (nếu có). Alias CHỈ áp
                        # khi value thật KHÔNG bị prefix "phó" — câu hỏi "phó..."
                        # sẽ match qua role gốc, không qua alias.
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
                                continue  # "phó ..." không thêm alias
                            alias_key = normalize_vn(alias_kw)
                            if alias_key and alias_key != key:
                                self._alias_lookup.setdefault(alias_key, []).append((table_name, pk_val))

                    # [GĐ2-B1-v3] Track "trường thành viên" để loại khi cần
                    if "truong thanh vien" in key:
                        self._truong_thanh_vien_pks.add((table_name, pk_val))
                        if key.startswith("pho ") or key.startswith("pho\t"):
                            self._pho_pks.add((table_name, pk_val))

                # group_columns (vd department) - TÁCH RIÊNG khỏi role_lookup,
                # vì 1 giá trị đơn vị có thể trỏ tới NHIỀU người (cả lãnh đạo
                # lẫn thư ký/nhân viên) - trộn chung với role (thường 1-2 người)
                # gây khớp tràn lan khi câu hỏi chỉ hỏi 1 chức vụ cụ thể. Chỉ
                # dùng group_lookup khi câu hỏi rõ ràng hỏi về CẢ NHÓM.
                for col in cfg.get("group_columns", []):
                    raw = row.get(col)
                    if not isinstance(raw, str) or not raw.strip():
                        continue
                    key = normalize_vn(raw)
                    if key:
                        self._register_forms(raw)
                        self._group_lookup.setdefault(key, []).append((table_name, pk_val))

            self._add_aliases(table_name, cfg, alias_cands)
            try:                                   # [s1fix] ánh xạ categorical_filters tới giá trị không có thật -> cảnh báo
                from table_readiness import categorical_filter_warnings
                for w in categorical_filter_warnings(cfg, df):
                    print(f"⚠️  [matcher] bảng '{table_name}': {w}", file=sys.stderr)
            except Exception:
                pass

        # mỗi khóa chỉ giữ 1 lần mỗi (bảng, pk) — tên giống nhau qua nhiều năm/nhiều dòng
        self._lookup = {k: list(dict.fromkeys(v)) for k, v in self._lookup.items()}
        self._keys_sorted = sorted(self._lookup.keys(), key=len, reverse=True)
        self._build_weak_keys()
        self._build_head_keys()
        # role keys giữ nguyên thứ tự - ở đây ta kiểm tra "candidate NGẮN từ
        # câu hỏi có nằm TRONG value DÀI hay không", không phụ thuộc thứ tự.
        self._role_keys = list(self._role_lookup.keys())
        self._group_keys = list(self._group_lookup.keys())
        self._alias_keys = sorted(self._alias_lookup.keys(), key=len, reverse=True)

    def _register_forms(self, raw: str):
        """[dinhtuyen-1] Cách viết CÓ DẤU thật của mọi cụm 1–6 từ liền nhau trong giá trị chức vụ/đơn vị."""
        ow = [x for x in (t.strip(_EDGE_PUNCT) for t in _nfc_lower(raw).split()) if x]
        nw = [normalize_vn(w) for w in ow]
        for i in range(len(ow)):
            for j in range(i + 1, min(i + 7, len(ow) + 1)):
                self._diac_forms.setdefault(" ".join(nw[i:j]), set()).add(" ".join(ow[i:j]))

    def _group_keys_for(self, cand: str):
        """[bgd] (các khóa đơn vị khớp `cand`, cụm thực sự đã khớp). Khớp nguyên cụm trước; không khớp mới bỏ cụm tên trường
        ở đuôi (câu "Ban giám đốc Đại học KTQD" với dữ liệu "Ban Giám đốc"); cụm CHỈ là tên trường thì không khớp gì."""
        phrases = _institution_phrases()
        if _is_pure_scope(cand, phrases):
            return [], cand
        found = [k for k in self._group_keys if _contains_word(k, cand)]
        if found:
            return found, cand
        for bare in (False, True):
            t = _strip_scope_tail(cand, bare, phrases)
            if t == cand or len(t) < 6 or len(t.split()) < 2 or _is_pure_scope(t, phrases):
                continue
            found = [k for k in self._group_keys if _contains_word(k, t)]
            if found:
                return found, t
        return [], cand

    def _diac_ok(self, cand: str, dmap: dict) -> bool:
        """Cụm bỏ dấu `cand` (từ câu hỏi) có được chấp nhận không: không dấu → có; có dấu → phải là cách viết có thật."""
        orig = dmap.get(cand) if dmap else None
        if orig is None or not _has_marks(orig):
            return True
        forms = self._diac_forms.get(cand)
        return True if not forms else orig in forms

    def _add_aliases(self, table_name: str, cfg: dict, alias_cands: dict):
        """[G2b] Bí danh: (1) registry `entity_aliases` {khóa_chính: [bí danh]} admin khai — luôn nhận;
        (2) tự sinh từ cấu trúc tên (cờ general_config matcher.auto_aliases, mặc định bật) — CHỈ nhận khi bí danh trỏ
        đúng 1 khóa chính và không trùng tên/khóa đã có của thực thể khác (nhập nhằng -> bỏ, không đoán)."""
        for pk_val, als in (cfg.get("entity_aliases") or {}).items():
            for al in als or []:
                for key in name_key_variants(str(al)):
                    self._lookup.setdefault(key, []).append((table_name, str(pk_val)))
                    self._name_aliases.setdefault((table_name, str(pk_val)), []).append(key)
        if _matcher_cfg().get("auto_aliases", True) is False:
            return
        min_len = _as_int(_matcher_cfg().get("auto_alias_min_len"), 3)
        for al, pks in alias_cands.items():
            if len(pks) != 1 or len(al) < min_len or al.isdigit():
                continue
            pk_val = next(iter(pks))
            if any(sig != (table_name, pk_val) for sig in self._lookup.get(al, [])):
                continue
            self._lookup.setdefault(al, []).append((table_name, pk_val))
            self._name_aliases.setdefault((table_name, pk_val), []).append(al)

    def name_aliases(self, table: str, pk_val: str) -> list:
        return sorted(set(self._name_aliases.get((table, pk_val), [])))

    def name_spans(self, question: str) -> list:
        """[G2b] Vùng (theo match_norm) của các tên thực thể có trong câu — để bộ chặn "trường khác" không chặn nhầm
        tên ngành (vd "Thương mại điện tử")."""
        q = match_norm(question)
        spans = []
        for key in self._keys_sorted:
            if len(key) >= 4 and key in q:
                spans += _key_spans(q, key)
        return spans

    # ------------------------------------------------------------------
    def _build_head_keys(self):
        """[adtq] Từ đầu tên dùng chung của 2–3 thực thể trong một bảng không phải bảng người: từ vay mượn KHÔNG dấu, ≥ 6 chữ
        cái, chưa là khóa nào, không phải từ dừng -> {khóa: [(bảng, khóa chính)]}."""
        self._head_keys = {}
        stop = set(DEFAULT_WEAK_KEY_STOPWORDS)
        for table_name, cfg in self.registry.items():
            df = self._tables.get(table_name)
            ncols = [c for c in (cfg.get("name_columns") or [])[:1] if df is not None and c in df.columns]
            pk = cfg.get("primary_key")
            if not ncols or pk not in df.columns or cfg.get("table_kind") == "nguoi":
                continue
            heads: dict = {}
            for name, pk_val in df[[ncols[0], pk]].dropna().astype(str).drop_duplicates().itertuples(index=False):
                w = unicodedata.normalize("NFC", str(name).strip().split()[0]) if str(name).strip() else ""
                if not (w.isascii() and w.isalpha() and len(w) >= 6):
                    continue
                k = match_norm(w)
                if k in stop or k in self._lookup:
                    continue
                heads.setdefault(k, set()).add(str(pk_val))
            for k, pks in heads.items():
                if 2 <= len(pks) <= 3:
                    self._head_keys[k] = [(table_name, p) for p in sorted(pks)]

    def _build_weak_keys(self):
        """[GĐ-B4] Khóa yếu = khóa từ name_columns, 1 từ thuần chữ, không đồng thời là
        khóa chính (mã ngành/email luôn là khóa mạnh). Kèm neo theo từng bảng."""
        pk_keys = set()
        for table_name, cfg in self.registry.items():
            df = self._tables.get(table_name)
            if df is None or cfg.get("primary_key") not in df.columns:
                continue
            pk_keys |= {match_norm(clean_cell(v)) for v in df[cfg["primary_key"]].dropna()}
        self._weak_keys: set = {k for k in self._lookup
                                if _WEAK_KEY_RE.fullmatch(k) and k not in pk_keys}
        self._anchor_phrases: dict = {}
        for table_name, cfg in self.registry.items():
            nouns = cfg.get("entity_nouns") or cfg.get("subject_nouns") or []
            labels = list((cfg.get("column_labels") or {}).values())
            phrases = {match_norm(str(x)) for x in list(nouns) + labels if str(x).strip()}
            self._anchor_phrases[table_name] = sorted((p for p in phrases if p),
                                                      key=len, reverse=True)
            weak_here = [k for k in self._weak_keys
                         if any(t == table_name for t, _ in self._lookup[k])]
            if weak_here and not nouns:
                print(f"⚠️  [matcher] bảng '{table_name}' có khóa tên 1 từ {weak_here[:5]} nhưng "
                      f"registry thiếu 'entity_nouns' -> câu 'ngành X' chỉ khớp nhờ nhãn cột",
                      file=sys.stderr)

    # Tên ngắn cần ngữ cảnh: tránh hiểu "luật" trong "kỷ luật" là ngành Luật.
    def _weak_key_anchored(self, q_norm: str, span: tuple, tables: set, taken: list = ()) -> bool:
        if not _matcher_cfg().get("weak_key_anchor", True):
            return True
        if q_norm[span[0]:span[1]].strip() in (getattr(self, "_upper_keys", None) or ()):
            return True                                   # [adtq] người dùng gõ VIẾT HOA tên viết tắt
        # [G2b] (4) phần tiếp của DANH SÁCH: "các ngành Kinh tế quốc tế và Marketing" — ngay trước là "và/hoặc/," nối
        # với 1 tên ĐÃ khớp của cùng bảng
        before_raw = q_norm[:span[0]].rstrip()
        stripped = re.sub(r"(?:\s|^)(?:va|hoac|voi|cung)$", "", before_raw).rstrip()
        if any(b == len(stripped) and t in tables for (a, b, t) in taken):     # dấu phẩy đã bị bỏ khi chuẩn hóa
            return True
        phrases = sorted({p for t in tables for p in self._anchor_phrases.get(t, [])},
                         key=len, reverse=True)
        # (1)(2) ngay sau danh từ loại / nhãn cột (bỏ qua "của", "về")
        before = q_norm[:span[0]].split()
        while before and before[-1] in _ANCHOR_SKIP_WORDS:
            before.pop()
        before_s = " ".join(before)
        for p in phrases:
            if before_s == p or before_s.endswith(" " + p):
                return True
        # [adtq] (5) mẫu tương phản ĐẦU CÂU "còn X …" / "thế còn X …": X là chủ thể mới của câu nối tiếp (vd "còn marketing năm
        # đó chỉ tiêu bao nhiêu") — trước đây bị bỏ vì còn từ nội dung, resolver giữ ngành cũ
        _cm = [normalize_vn(str(w)) for w in (_matcher_cfg().get("weak_key_contrast_markers") or ["còn"])]
        _lead = {normalize_vn(str(w)) for w in (_matcher_cfg().get("weak_key_contrast_lead") or ["thế", "vậy", "thì"])}
        if (_matcher_cfg().get("weak_key_contrast_anchor", True) is not False
                and before and before[-1] in _cm and all(w in _lead for w in before[:-1])):
            return True
        # (3) toàn bộ phần nội dung
        rest = " " + q_norm[:span[0]] + " " + q_norm[span[1]:] + " "
        for p in phrases:
            rest = re.sub(r"\b" + re.escape(p) + r"\b", " ", rest)
        stop = set(DEFAULT_WEAK_KEY_STOPWORDS) | {
            normalize_vn(str(w)) for w in (_matcher_cfg().get("weak_key_stopwords") or [])}
        content = [w for w in rest.split() if not w.isdigit() and w not in stop]
        return not content

    # ------------------------------------------------------------------
    # QUAN TRỌNG: lấy mọi dòng của một thực thể, bỏ cột cá nhân/cột ẩn đã khai báo.
    def rows_by_pk(self, table: str, pk_val: str) -> pd.DataFrame:
        """Trả về TOÀN BỘ các dòng khớp khóa chính - có thể là 1 dòng (bảng
        kiểu 'entity', vd giảng viên) hoặc NHIỀU dòng (bảng kiểu 'time-series/
        long', vd ngành lặp theo năm). KHÔNG tự ý chỉ lấy dòng đầu, để lớp
        gọi (api8018.py) tự quyết định cách xử lý theo đúng loại bảng.
        Đã lọc bỏ pii_columns (dữ liệu cá nhân) VÀ hidden_columns (nhiễu nội
        bộ, không phải PII nhưng không nên hiện ra, vd đường dẫn file windows
        trong cột 'department_level' của dsgv.xlsx).
        Public vì session follow-up (api8018.py) cần gọi lại theo (table, pk)
        đã lưu từ lượt hỏi trước, không qua match() lại."""
        cfg = self.registry[table]
        df = self._tables[table]
        matched = select_rows_by_pk(df, cfg, pk_val).copy()   # [s1fix] gồm cả khóa suy ra "~ten:"
        drop_cols = list(cfg.get("pii_columns", [])) + list(cfg.get("hidden_columns", []))
        matched = matched.drop(columns=[c for c in drop_cols if c in matched.columns])
        return matched

    def is_single_row_entity(self, table: str, pk_val: str) -> bool:
        """True nếu khóa chính này trỏ đúng 1 dòng (an toàn để trả lời trực
        tiếp không qua LLM). False nếu nhiều dòng (cần lọc + tính toán thêm,
        vd nhiều năm/nhiều phương thức xét tuyển cho cùng 1 ngành)."""
        return len(self.rows_by_pk(table, pk_val)) == 1

    # HÀM CHÍNH: câu hỏi -> danh sách thực thể tìm được; [] là chưa nhận diện được.
    # Thử tên/mã, nhóm, chức vụ + đơn vị, rồi chức vụ đơn lẻ; cuối cùng lọc kết quả.
    def match(self, question: str) -> list[TableMatch]:
        q_norm = normalize_vn(question)
        q_key = match_norm(question)                 # [G2b] khớp tên trên dạng bỏ dấu câu
        dmap = _diac_map(question)                   # [dinhtuyen-1]
        hits: list[TableMatch] = []
        seen = set()

        taken_spans: list = []   # [GĐ-B4] vùng đã khớp bởi khóa DÀI hơn
        taken_tabled: list = []  # [G2b] (đầu, cuối, bảng) — neo danh sách cho khóa yếu
        weak_retry: list = []    # [G2b] khóa yếu chưa có neo -> xét lại sau khi đã biết mọi tên khác trong câu
        # [adtq] từ người dùng gõ VIẾT HOA (≥ 3 ký tự, vd "LSIC", "IHME") là tên viết tắt có chủ ý -> điểm neo của khóa yếu
        self._upper_keys = ({match_norm(w) for w in re.findall(r"(?<!\w)[A-Z][A-Z0-9]{2,}(?!\w)", question or "")}
                            if _matcher_cfg().get("weak_key_upper_anchor", True) is not False else set())
        for key in self._keys_sorted:
            if len(key) < 4 or key not in q_key:
                continue
            spans = _key_spans(q_key, key)
            # Khóa ngắn nằm TRỌN trong khóa dài đã khớp ("luat" trong "luat kinh te") -> bỏ
            spans = [sp for sp in spans
                     if not any(a <= sp[0] and sp[1] <= b for a, b in taken_spans)]
            if not spans:
                continue
            if key in self._weak_keys:
                tables = {t for t, _ in self._lookup[key]}
                spans = [sp for sp in spans if self._weak_key_anchored(q_key, sp, tables, taken_tabled)]
                if not spans:
                    weak_retry.append(key)
                    continue
            taken_spans.extend(spans)
            taken_tabled.extend((a, b, t) for a, b in spans for t in {t for t, _ in self._lookup[key]})
            for table, pk_val in self._lookup[key]:
                sig = (table, pk_val)
                if sig in seen:
                    continue
                seen.add(sig)
                hits.append(TableMatch(table=table, pk=pk_val,
                                        rows=self.rows_by_pk(table, pk_val), ten_khop=key))

        changed = True
        while weak_retry and changed:
            changed = False
            for key in list(weak_retry):
                tables = {t for t, _ in self._lookup[key]}
                spans = [sp for sp in _key_spans(q_key, key)
                         if not any(a <= sp[0] and sp[1] <= b for a, b in taken_spans)
                         and self._weak_key_anchored(q_key, sp, tables, taken_tabled)]
                if not spans:
                    continue
                weak_retry.remove(key)
                changed = True
                taken_spans.extend(spans)
                taken_tabled.extend((a, b, t) for a, b in spans for t in tables)
                for table, pk_val in self._lookup[key]:
                    if (table, pk_val) not in seen:
                        seen.add((table, pk_val))
                        hits.append(TableMatch(table=table, pk=pk_val, rows=self.rows_by_pk(table, pk_val), ten_khop=key))
        for key in weak_retry:
            print(f"[matcher] khóa yếu '{key}' không có điểm neo -> bỏ")

        # [adtq] Câu chỉ gõ TỪ ĐẦU TÊN dùng chung của 2–3 thực thể ("điểm chuẩn logistics 2025": Logistics và QLCCU / … LSIC /
        # Công nghệ Logistics …), không khớp tên đầy đủ nào: trả CẢ các thực thể đó (bảng nêu từng thực thể) — không đoán 1.
        # Chỉ từ vay mượn không dấu ≥ 6 ký tự (từ tiếng Việt đơn âm như "thương" không tính), cần điểm neo như khóa yếu.
        if not hits and getattr(self, "_head_keys", None) and _matcher_cfg().get("enable_head_word_keys", True) is not False:
            for key, sigs in self._head_keys.items():
                spans = _key_spans(q_key, key)
                tables = {t for t, _ in sigs}
                spans = [sp for sp in spans if self._weak_key_anchored(q_key, sp, tables, taken_tabled)]
                if not spans:
                    continue
                for table, pk_val in sigs:
                    if (table, pk_val) not in seen:
                        seen.add((table, pk_val))
                        hits.append(TableMatch(table=table, pk=pk_val, rows=self.rows_by_pk(table, pk_val), ten_khop=key))

        # Cơ chế A: thu hẹp danh sách trùng tên bằng ngữ cảnh đơn vị đã nêu
        # trong câu hỏi - vd "Nguyễn Quang Huy Hiệu trưởng trường Công nghệ"
        # khớp tên ra 3 người, nhưng chỉ 1 người có department thật sự là
        # "Trường Công nghệ" - dùng đúng dữ liệu đó để chọn ra 1.
        if len(hits) > 1:
            refined = []
            for h in hits:
                row = h.rows.iloc[0]
                cfg = self.registry[h.table]
                matched_context = False
                for col in cfg.get("group_columns", []):
                    val = row.get(col)
                    if isinstance(val, str) and val.strip():
                        val_norm = normalize_vn(val)
                        if val_norm and val_norm in q_norm:
                            matched_context = True
                            break
                if matched_context:
                    refined.append(h)
            if len(refined) == 1:
                hits = refined

        # Câu hỏi rõ ràng đang hỏi về NGƯỜI (vd "trưởng khoa", "là ai") mà lại
        # khớp trúng 1 bảng KHÔNG PHẢI bảng người (không có role/group_columns,
        # vd bảng ngành đào tạo) - do tên đơn vị trùng tên ngành (vd "Công nghệ
        # thông tin" vừa là khoa vừa là ngành) - loại các khớp sai này để các
        # cơ chế khớp CHỨC VỤ + ĐƠN VỊ bên dưới có cơ hội tìm đúng người.
        PERSON_INTENT_KEYWORDS = ["la ai", "truong khoa", "giam doc", "hieu truong",
                                   "vien truong", "truong bo mon", "giang vien"]
        if hits and any(kw in q_norm for kw in PERSON_INTENT_KEYWORDS):
            hits = [h for h in hits
                    if self.registry[h.table].get("role_columns") or self.registry[h.table].get("group_columns")]

        # Khớp theo CHỨC VỤ trước fuzzy - vì đây là so khớp CHÍNH XÁC (substring),
        # đáng tin hơn fuzzy "đoán gần đúng" ở dưới. Dùng khi câu hỏi không nêu
        # tên ai (vd "Giám đốc Đại học là ai") mà hỏi về vai trò. Chỉ nhận cụm
        # đủ dài (>= 3 từ) để tránh khớp tràn lan quá chung chung.
        # Câu hỏi hỏi về CẢ NHÓM (vd "Ban Giám đốc gồm những ai") - dùng
        # group_lookup RIÊNG, TÁCH KHỎI role matching để không làm hỏng hành
        # vi an toàn "1 câu hỏi = 1 người" của role matching.
        GROUP_INTENT_KEYWORDS = ["gom nhung ai", "co nhung ai", "la nhung ai"]
        is_group_question = any(kw in q_norm for kw in GROUP_INTENT_KEYWORDS)

        if not hits and is_group_question and self._group_keys:
            words = _q_words(q_norm)
            # [faq70-role] thứ tự ỔN ĐỊNH: dài trước, cùng độ dài thì cụm đứng SAU trong câu trước (trước đây set +
            # sort theo len -> cụm cùng độ dài theo thứ tự hash, kết quả đổi theo PYTHONHASHSEED giữa các lần chạy).
            group_candidates = _ordered_spans(words)
            matched_group_cand = ""
            for cand in group_candidates:
                if len(cand) < 6 or not self._diac_ok(cand, dmap):
                    continue
                gkeys, gcand = self._group_keys_for(cand)
                for group_key in gkeys:
                    for table, pk_val in self._group_lookup[group_key]:
                        hits.append(TableMatch(table=table, pk=pk_val,
                                                rows=self.rows_by_pk(table, pk_val),
                                                ten_khop=f"[đơn vị] {gcand}"))
                    matched_group_cand = cand      # [bgd] độ dài theo cụm HỎI (kể cả đuôi tên trường) -> "giám đốc đại học" không thu hẹp nhóm
                if hits:
                    break

            # MỚI: nếu câu hỏi chứa CHỨC VỤ cụ thể DÀI HƠN cụm group đã khớp
            # (vd hỏi "Phó Giám đốc gồm những ai" - group khớp "giam doc" vì
            # "giam doc" là substring của "ban giam doc", nhưng câu hỏi thực
            # chất hỏi chức vụ "pho giam doc"), phải GIAO kết quả group với
            # kết quả role matching - tránh trả về cả Giám đốc khi người dùng
            # chỉ hỏi Phó Giám đốc.
            if hits:
                best_role_cand = ""
                for cand in group_candidates:
                    if len(cand) < 6 or len(cand) <= len(matched_group_cand) or not self._diac_ok(cand, dmap):
                        continue
                    for role_key in self._role_keys:
                        if not _contains_word(role_key, cand):
                            continue
                        if not _candidate_o_vi_tri_chinh(role_key, cand, _q_words(q_norm)):
                            continue
                        best_role_cand = cand
                        break
                    if best_role_cand:
                        break

                if best_role_cand:
                    role_pks = set()
                    for role_key in self._role_keys:
                        if not _contains_word(role_key, best_role_cand):
                            continue
                        if not _candidate_o_vi_tri_chinh(role_key, best_role_cand, _q_words(q_norm)):
                            continue
                        role_pks.update(self._role_lookup[role_key])
                    refined = [h for h in hits if (h.table, h.pk) in role_pks]
                    if refined:
                        hits = refined

        # Cơ chế B: kết hợp CHỨC VỤ + ĐƠN VỊ - dành cho câu hỏi không nêu tên
        # nhưng nêu cả chức vụ lẫn đơn vị (vd "Ai là Hiệu trưởng Trường Công
        # nghệ?"). Chạy TRƯỚC cơ chế chức vụ đơn lẻ dưới đây - có 2 tiêu chí
        # rõ ràng đặc thù hơn (chức vụ có thể trùng ở nhiều đơn vị khác nhau,
        # nhưng giao của "chức vụ + đơn vị" thường ra đúng 1 người) nên phải
        # được ưu tiên thử trước; nếu chạy SAU cơ chế chức vụ đơn lẻ, cơ chế
        # đơn lẻ sẽ "khớp" trước (hits không rỗng) và cơ chế kết hợp không
        # bao giờ có cơ hội chạy, dù câu hỏi đã cung cấp đủ thông tin đơn vị
        # để xác định chính xác 1 người.
        #
        # Bỏ qua các candidate chỉ gồm 1 từ đầu chung của tổ chức ("trung tam",
        # "khoa", "vien"...) mà không có từ phân biệt theo sau - tránh khớp
        # nhầm sang thực thể không liên quan. Bắt buộc candidate phải có thêm
        # ít nhất 1 từ riêng (vd "trung tam doi moi" mới tính, "trung tam"
        # đơn thuần thì không).
        GENERIC_ORG_PREFIXES = [p.split() for p in
                                 ("trung tam", "khoa", "vien", "phong", "ban", "truong", "bo mon")]

        def _la_tu_dau_chung_khong_phan_biet(cand_words: list) -> bool:
            for prefix_words in GENERIC_ORG_PREFIXES:
                n = len(prefix_words)
                if cand_words[:n] == prefix_words and len(cand_words) <= n:
                    return True
            return False

        dept_pks, dept_span, dept_span_typed = set(), None, None
        _overlap_fix = _matcher_cfg().get("enable_role_unit_overlap", True) is not False
        if not hits and self._group_keys and self._role_keys:
            words = _q_words(q_norm)
            all_candidates = _ordered_spans(words)   # [faq70-role] thứ tự ổn định (xem group_candidates)
            for cand in all_candidates:  # đã sắp XẾP GIẢM DẦN theo độ dài
                if len(cand) < 6 or _la_tu_dau_chung_khong_phan_biet(cand.split()) or not self._diac_ok(cand, dmap):
                    continue
                typed = cand
                found, cand = self._group_keys_for(cand)
                for group_key in found:
                    dept_pks.update(self._group_lookup[group_key])
                if found:
                    dept_span = _word_span(words, cand)
                    dept_span = dept_span and _expand_span(words, dept_span, found)
                    # [danhba] cụm NGƯỜI DÙNG GÕ (kể cả đuôi tên trường đã bỏ khi khớp: "ban giám đốc | đại học ktqd")
                    _ts = _word_span(words, typed)
                    dept_span_typed = (min(_ts[0], dept_span[0]), max(_ts[1], dept_span[1])) if (_ts and dept_span) else dept_span
                    break  # chỉ lấy cụm DÀI NHẤT khớp được - tránh cụm ngắn
                            # kiểu "thông tin" khớp nhầm nhiều đơn vị khác nhau

            _mcfg = _matcher_cfg()
            _extra_generic = {normalize_vn(x) for x in (_mcfg.get("generic_roles") or []) if isinstance(x, str)}

            _qual_check_c = _mcfg.get("role_qualifier_check", True) is not False

            def _role_pks_longest(skip_span=None):
                for cand in all_candidates:
                    if len(cand) < 8 or _la_tu_dau_chung_khong_phan_biet(cand.split()) or not self._diac_ok(cand, dmap):
                        continue
                    # [s1fix 16/10] Cụm chức vụ QUÁ CHUNG ("giảng viên", "giảng viên chính" — ngạch của ~700 người) không phải
                    # bằng chứng chức vụ: trước đây "Giảng viên nào nghiên cứu về X" giao "giảng viên" với đơn vị "Trung tâm
                    # Nghiên cứu…" (khớp chữ "nghiên cứu") -> trả 2 lãnh đạo trung tâm. Cùng bộ cụm chung với nhánh đơn lẻ (FIX-1b).
                    if _is_generic_role_phrase(cand, _extra_generic):
                        continue
                    if skip_span and _spans_overlap(_word_span(words, cand), skip_span):
                        continue
                    pks, complete = set(), False
                    for role_key in self._role_keys:
                        if not _contains_word(role_key, cand):
                            continue
                        if not _candidate_o_vi_tri_chinh(role_key, cand, words):
                            continue
                        if _qual_check_c and _role_qualifier_conflict(role_key, cand, words, pho_only=True):
                            continue          # [faq70-role] "phó giám đốc …" không lấy người là Giám đốc
                        pks.update(self._role_lookup[role_key])
                        complete = complete or _role_complete(role_key, cand)
                    if pks:
                        return pks, _word_span(words, cand), complete
                return set(), None, True

            role_pks, role_span, role_complete = _role_pks_longest()
            # [adtq] Cụm chức vụ DÀI NHẤT có thể lấn sang tên đơn vị ("giám đốc | trung tâm ứng dụng CNTT" -> "giam doc trung
            # tam" khớp chuỗi con của "Giám đốc Trung tâm thư viện") -> giao rỗng. Chỉ khi cụm đó là MẢNH DỞ của chức vụ (không
            # phải trọn "Giám đốc Đại học") và chồng lên cụm đơn vị: thử MỘT lần với cụm chức vụ dài nhất KHÔNG chồng lên cụm
            # đơn vị (không lùi tiếp: "phó giám đốc" không được rơi về "giám đốc").
            if (not (dept_pks & role_pks) and dept_span and _overlap_fix and not role_complete
                    and _spans_overlap(role_span, dept_span)):
                role_pks = _role_pks_longest(skip_span=dept_span)[0]

            # [danhba 20/11] Cụm chức vụ nằm TRỌN trong cụm đơn vị DÀI HƠN mà người dùng gõ ("BAN giám đốc đại học (KTQD)":
            # "giám đốc đại học" ⊂ tên đơn vị) và ngoài cụm đơn vị không còn chức vụ nào -> câu đang GỌI TÊN ĐƠN VỊ, không hỏi
            # chức vụ -> trả cả đơn vị như nhánh nhóm (trước: giao chức vụ = chỉ 1 người). "Giám đốc Đại học là ai" (cụm
            # đơn vị = cụm chức vụ) và "Giám đốc Trung tâm X" (chức vụ ngoài cụm đơn vị) không đổi. Cờ: matcher.role_inside_unit_as_group.
            _uspan = dept_span_typed
            # phần cụm đơn vị NGOÀI cụm chức vụ phải có từ riêng của đơn vị ("BAN"), không chỉ tên trường: "Giám đốc Đại học
            # Kinh tế Quốc dân là ai" (phần dư "kinh tế quốc dân") vẫn là câu hỏi CHỨC VỤ
            _scope_w = {w for p in _institution_phrases() for w in p.split()} | {w for p in _BARE_SCOPE_TAIL for w in p.split()}
            _extra_w = ([words[i] for i in range(_uspan[0], _uspan[1]) if not (role_span[0] <= i < role_span[1])]
                        if (_uspan and role_span) else [])
            if (dept_pks and _uspan and role_span and any(w not in _scope_w for w in _extra_w)
                    and _uspan[0] <= role_span[0] and role_span[1] <= _uspan[1]
                    and _mcfg.get("role_inside_unit_as_group", True) is not False
                    and not _role_pks_longest(skip_span=_uspan)[0]):
                _gname = " ".join(words[_uspan[0]:_uspan[1]])
                _gh = [TableMatch(table=table, pk=pk_val, rows=self.rows_by_pk(table, pk_val), ten_khop=f"[đơn vị] {_gname}")
                       for table, pk_val in dept_pks]
                # thứ tự như trong bảng (người đứng đầu đơn vị thường ở trước), không theo thứ tự tập hợp
                hits.extend(sorted(_gh, key=lambda h: (h.table, h.rows.index.min() if len(h.rows) else 0)))
                role_pks = set()

            # Dấu & lấy phần giao: người vừa thuộc đúng đơn vị, vừa có đúng chức vụ.
            combined_pks = dept_pks & role_pks
            for table, pk_val in combined_pks:
                hits.append(TableMatch(table=table, pk=pk_val,
                                        rows=self.rows_by_pk(table, pk_val),
                                        ten_khop="[chức vụ + đơn vị kết hợp]"))

        # Cơ chế chức vụ ĐƠN LẺ - dùng khi câu hỏi KHÔNG nêu đơn vị (hoặc cơ
        # chế kết hợp ở trên không tìm được gì), CHỈ nêu chức vụ (vd "Giám
        # đốc Đại học là ai?"). Chạy SAU cơ chế kết hợp để không "cướp" mất
        # cơ hội thu hẹp theo đơn vị khi câu hỏi thực ra có nêu đơn vị.
        single_role_cand = ""
        blocked_generic_role = False
        if not hits and self._role_keys:
            words = _q_words(q_norm)
            # [GĐ2-B1] min 2 từ (thay 3) — để match được role 2 từ (vd "hiệu trưởng").
            # An toàn nhờ word boundary: chỉ match nếu cụm là từ nguyên vẹn trong role_key.
            role_candidates = [" ".join(words[i:j]) for i in range(len(words))
                                for j in range(i + 2, min(i + 7, len(words) + 1))]
            role_candidates.sort(key=len, reverse=True)  # ưu tiên cụm dài, cụ thể hơn trước
            seen_role = set()
            # [faq70] cụm admin khai trong matcher.generic_roles KHÔNG BAO GIỜ là bằng chứng chức vụ ở nhánh đơn lẻ
            # (trước chỉ chặn khi > single_role_small_hits): "thư viện" ⊂ ngạch "Thư viện viên" (2 người) làm mọi câu
            # hỏi về Thư viện bị trả 2 bản ghi giảng viên. Cụm dài hơn ("thư viện viên") vẫn khớp bình thường.
            _cfg_generic = {normalize_vn(x) for x in (_matcher_cfg().get("generic_roles") or []) if isinstance(x, str)}
            _qual_check = _matcher_cfg().get("role_qualifier_check", True) is not False
            for cand in role_candidates:
                if len(cand) < 8 or not self._diac_ok(cand, dmap):
                    continue
                if cand in _cfg_generic:
                    continue
                # [adtq] Câu đã nêu một đơn vị có thật: cụm chức vụ chồng lên tên đơn vị mà không ai TRONG đơn vị đó giữ là
                # mảnh dở trùng tình cờ ("giam doc trung tam" ⊂ "Giám đốc Trung tâm thư viện") -> bỏ, thử cụm ngắn hơn.
                if _overlap_fix and dept_span and _spans_overlap(_word_span(words, cand), dept_span):
                    _rks = [rk for rk in self._role_keys
                            if _contains_word(rk, cand) and _candidate_o_vi_tri_chinh(rk, cand, words)]
                    if _rks and not any(_role_complete(rk, cand) for rk in _rks) and not any(
                            sig in dept_pks for rk in _rks for sig in self._role_lookup[rk]):
                        continue
                for role_key in self._role_keys:
                    if not _contains_word(role_key, cand):
                        continue
                    # [GĐ2-B1-v4] Chỉ match khi candidate ở vị trí chính
                    # (đầu / sau '-' / sau 'pho' nếu câu hỏi có 'pho').
                    if not _candidate_o_vi_tri_chinh(role_key, cand, _q_words(q_norm)):
                        continue
                    if _qual_check and _role_qualifier_conflict(role_key, cand, _q_words(q_norm)):
                        continue
                    for table, pk_val in self._role_lookup[role_key]:
                        sig = (table, pk_val)
                        if sig in seen_role:
                            continue
                        seen_role.add(sig)
                        hits.append(TableMatch(table=table, pk=pk_val,
                                                    rows=self.rows_by_pk(table, pk_val),
                                                    ten_khop=f"[chức vụ] {cand}"))
                if hits and _qual_check and not _is_generic_role_phrase(cand, _cfg_generic):
                    # [faq70-role] định ngữ còn lại sau cụm chức vụ ("phó giám đốc | trung tâm thư viện") phải có trong
                    # chức vụ/đơn vị của người được chọn; không ai khớp -> bỏ cả (để RAG trả lời) thay vì trả mọi Phó GĐ.
                    _w = _q_words(q_norm)
                    _sp = _word_span(_w, cand)
                    _qual = []
                    for _x in (_w[_sp[1]:] if _sp else []):
                        if _x in _ROLE_Q_FUNCTION_WORDS:
                            break
                        _qual.append(_x)
                    if _qual:
                        def _explains(h):
                            _rw = h.rows
                            _vals = (_rw.astype(str).values.ravel().tolist() if hasattr(_rw, "values")
                                     else [str(v) for r in (_rw or []) for v in (r.values() if isinstance(r, dict) else [r])])
                            txt = " ".join(normalize_vn(v) for v in _vals)
                            tw = set(re.findall(r"\w+", txt))
                            return all(x in tw for x in _qual)
                        kept = [h for h in hits if _explains(h)]
                        for h in hits:
                            if h not in kept:
                                seen_role.discard((h.table, h.pk))
                        hits = kept
                if hits:
                    single_role_cand = cand
                    break  # đã tìm được ở độ dài cụm này, không cần thử cụm ngắn hơn nữa

            # [FIX-1b] Role đơn lẻ mà quá chung + nhiều hit -> KHÔNG match.
            # Vd "giang vien" khớp mọi "Giảng viên (Hạng III)..." -> ~700 người.
            mcfg = _matcher_cfg()
            small_hits = _as_int(mcfg.get("single_role_small_hits"), DEFAULT_SINGLE_ROLE_SMALL_HITS)
            extra_generic = {normalize_vn(x) for x in (mcfg.get("generic_roles") or []) if isinstance(x, str)}
            if hits and len(hits) > small_hits and _is_generic_role_phrase(single_role_cand, extra_generic):
                print(f"[matcher] role quá chung '{single_role_cand}' -> {len(hits)} hit, bỏ "
                      f"(không phân biệt được entity)", file=sys.stderr)
                hits = []
                blocked_generic_role = True

        # [GĐ2-B1-v3] Conditional alias + loại trường thành viên.
        # - Câu hỏi KHÔNG có "trường X" / "trường thành viên" → chỉ trả Bùi (alias).
        # - Câu hỏi CÓ "trường X" / "trường thành viên" → giữ match gốc.
        # [GĐ2-B1-v3fix] Loại Phó nếu câu hỏi KHÔNG có "pho" (word).
        # Áp cho MỌI nhánh (kể cả có "trường X" hoặc "trường thành viên").
        q_words = _q_words(q_norm)

        # [FIX-V2] Có NAME-MATCH cụ thể (hit sinh từ tên/khóa chính, ten_khop KHÔNG
        # bắt đầu bằng "[") trên bảng có role_columns -> người dùng hỏi ĐÍCH DANH 1 tên
        # người -> KHÔNG áp bộ lọc Phó / trường thành viên và KHÔNG thêm alias.
        # Các bộ lọc đó chỉ đúng cho câu hỏi CHỨC VỤ chung ("hiệu trưởng").
        # Vd "Nguyễn Quang Huy" phải trả đủ 3 người, gồm cả Hiệu trưởng Trường Công nghệ.
        has_name_match = any(
            not h.ten_khop.startswith("[")
            and self.registry[h.table].get("role_columns")
            for h in hits
        )

        if "pho" not in q_words and not has_name_match:
            hits = [h for h in hits if (h.table, h.pk) not in self._pho_pks]

        has_truong = self._has_truong_cu_the(q_norm)

        if not has_truong and not blocked_generic_role and not has_name_match:
            # 1. Loại pk có position chứa "(trường thành viên)"
            hits = [h for h in hits
                    if (h.table, h.pk) not in self._truong_thanh_vien_pks]

            # 2. Áp alias (chỉ cho những candidate còn lại)
            if self._alias_lookup:
                seen_sig = {(h.table, h.pk) for h in hits}
                words = _q_words(q_norm)
                alias_candidates = [" ".join(words[i:j]) for i in range(len(words))
                                    for j in range(i + 2, min(i + 7, len(words) + 1))]
                alias_candidates.sort(key=len, reverse=True)
                for cand in alias_candidates:
                    if len(cand) < 6:
                        continue
                    for alias_key in self._alias_keys:
                        if not _contains_word(alias_key, cand):
                            continue
                        idx = alias_key.find(cand)
                        prefix_words = alias_key[:idx].split()
                        if (prefix_words and prefix_words[-1] == "pho"
                                and "pho" not in _q_words(q_norm)):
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
    
        # [FIX-1a] Chốt chặn CUỐI: sau MỌI cơ chế thu hẹp mà vẫn > ngưỡng và KHÔNG
        # phải câu hỏi cả nhóm hợp lệ (group_lookup, ten_khop "[đơn vị] ...") ->
        # coi như không match entity cụ thể, để rơi xuống RAG / pandas agent toàn bảng.
        max_hits = _as_int(_matcher_cfg().get("max_reasonable_hits"), DEFAULT_MAX_REASONABLE_HITS)
        if len(hits) > max_hits and not all(h.ten_khop.startswith("[đơn vị]") for h in hits):
            print(f"[matcher] WARNING match quá rộng: {len(hits)} hit > {max_hits} "
                  f"(câu hỏi: {question!r}) -> trả rỗng", file=sys.stderr)
            return []

        # Đã bỏ fuzzy fallback (difflib): fuzzy khớp nhầm chủ đề hoàn toàn
        # khác (vd "Kinh tế quốc dân" vs "Kinh tế quốc tế") dù đã đặt ngưỡng
        # cao. Đánh đổi lấy ưu tiên "thà không trả lời còn hơn khớp sai".

        return hits

    def table_description(self, table: str) -> str:
        return self.registry[table]["description"]

    def dataframe(self, table: str) -> pd.DataFrame:
        """Trả về df ĐẦY ĐỦ (bao gồm cả cột PII) - CHỈ dùng cho mục đích nội
        bộ (vd thống kê), TUYỆT ĐỐI không đưa thẳng cho pandas agent hay bất
        kỳ chỗ nào output có thể hiển thị ra người dùng cuối."""
        return self._tables[table]

    # Khi đưa cả bảng cho agent, dùng hàm này để bỏ cột cá nhân/cột ẩn đã khai báo.
    def dataframe_safe(self, table: str) -> pd.DataFrame:
        """Trả về df đã lọc bỏ pii_columns/hidden_columns - PHẢI dùng hàm này
        (không phải dataframe()) mỗi khi đưa dữ liệu cho pandas agent hoặc
        bất kỳ nơi nào có khả năng in ra cho người dùng thấy, kể cả khi câu
        hỏi không cố ý hỏi về PII - vì agent có thể tự ý print() nguyên cả
        df nếu cột đó có sẵn trong dữ liệu đưa vào."""
        cfg = self.registry[table]
        df = self._tables[table]
        drop_cols = list(cfg.get("pii_columns", [])) + list(cfg.get("hidden_columns", []))
        return df.drop(columns=[c for c in drop_cols if c in df.columns])

    def all_pii_values(self) -> dict:
        """Gom toàn bộ giá trị pii_columns của mọi bảng thành 1 danh sách
        tham chiếu duy nhất - dùng để chặn PII theo GIÁ TRỊ đã biết, bất kể
        nó lọt vào câu trả lời cuối qua kênh nào (bảng hay RAG). Lý do:
        rows_by_pk()/dataframe_safe() chỉ chặn PII qua nhánh bảng, còn nội
        dung RAG có policy riêng coi số điện thoại/email là thông tin công
        khai hợp lệ (xem redact_pii_from_text trong api8018.py).
        Thay vì phải đoán "kênh nào đáng tin", hàm này gom TOÀN BỘ giá trị
        pii_columns của MỌI bảng thành 1 danh sách tham chiếu DUY NHẤT, để
        api8018.py có thể chặn đúng GIÁ TRỊ đã biết là PII, bất kể nó lọt vào
        câu trả lời cuối qua kênh nào (bảng hay RAG) - nhất quán tuyệt đối,
        không phụ thuộc giả định "tài liệu này chắc là an toàn".

        Trả về 2 tập:
        - 'phone_digits': chuỗi chỉ-số đã chuẩn hoá (kèm bản có/không số 0
          đầu, vì cột numeric trong CSV thường bị pandas làm rớt số 0 đầu khi
          đọc dạng số, vd 0912345678 -> 912345678.0) - dùng so khớp số điện
          thoại linh hoạt.
        - 'text_values': chuỗi gốc (địa chỉ, email cá nhân...) - dùng so
          khớp trực tiếp (substring) trong text.
        """
        phone_digits = set()
        text_values = set()
        for table_name, cfg in self.registry.items():
            pii_cols = cfg.get("pii_columns") or []
            if not pii_cols:
                continue
            df = self._tables[table_name]
            for col in pii_cols:
                if col not in df.columns:
                    continue
                for raw in df[col]:
                    val = clean_cell(raw)
                    if not val:
                        continue
                    # Cột số điện thoại đọc bằng pandas thường thành float
                    # (vd 912345678.0) - str() thẳng ra "912345678.0", nếu
                    # chỉ strip ký tự không phải số sẽ biến ".0" thành thêm 1
                    # số "0" ở cuối, sai lệch số thật. Cắt đuôi ".0" trước
                    # khi tách chữ số.
                    if re.match(r"^\d+\.0$", val):
                        val = val[:-2]
                    digits = re.sub(r"\D", "", val)
                    # Coi là "dạng số điện thoại" khi phần số chiếm gần hết
                    # độ dài chuỗi gốc (tránh gom nhầm địa chỉ có vài chữ số
                    # lẻ, vd "Số 5, ngách 12..." vào nhóm phone_digits).
                    if len(digits) >= 8 and len(digits) >= len(val) - 2:
                        phone_digits.add(digits)
                        if not digits.startswith("0"):
                            phone_digits.add("0" + digits)
                        phone_digits.add(digits.lstrip("0"))
                    else:
                        text_values.update(pii_text_variants(val))
        return {"phone_digits": phone_digits, "text_values": text_values}


if __name__ == "__main__":
    matcher = MultiEntityMatcher("registry.json", base_dir=".")
    tests = [
        "diem chuan nganh kinh te va quan ly do thi nam 2025",
        "Bùi Cẩm Vân giữ chức vụ gì",
        "7220201 lay bao nhieu diem",
    ]
    for t in tests:
        print(f"\nCâu hỏi: {t}")
        for m in matcher.match(t):
            single = matcher.is_single_row_entity(m.table, m.pk)
            print(f"  -> bảng={m.table} pk={m.pk} khớp='{m.ten_khop}' "
                  f"({'1 dòng - trả lời trực tiếp' if single else f'{len(m.rows)} dòng - cần lọc + agent tính toán'})")
            if single:
                print(f"     row: {m.rows.iloc[0].to_dict()}")
