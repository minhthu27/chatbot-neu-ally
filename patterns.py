"""
Các regex "tổng quát" không gắn với 1 bảng cụ thể - trích thông tin phụ trợ
(năm, mã có định dạng chuẩn...) để lọc thêm SAU KHI đã xác định được bảng/
entity nào qua registry + dictionary match. Thêm pattern mới ở đây khi có
loại dữ liệu mới cần nhận diện dạng mã/số.
"""

import re

# Năm tuyển sinh / năm học - 2015 đến 2029 (chỉnh lại khi cần)
YEAR = re.compile(r"\b(20[12]\d)\b")

# Khoảng năm dạng "2018-2022", "2018 - 2022", "2018 đến 2022", "giai đoạn 2018 tới 2022"
# [G2b] thêm "từ năm 2021 đến năm 2024", "2021 đến hết năm 2024", "2021 - 2024"
YEAR_RANGE = re.compile(r"\b(20[12]\d)\s*(?:-|–|—|đến|tới|den|toi)\s*(?:(?:hết\s+)?năm\s+)?(20[12]\d)\b", re.IGNORECASE)

# Mã ngành kiểu NEU: 7 chữ số, có thể kèm hậu tố "_1","_2" (nhóm xét tuyển)
MANGANH_CODE = re.compile(r"\b7\d{6}(_\d+)?\b")

# Email nội bộ trường (dùng để nhận diện câu hỏi trỏ thẳng email giảng viên)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def extract_years(text: str) -> list[str]:
    """Trả về TOÀN BỘ năm liên quan trong câu hỏi - nếu phát hiện dạng
    KHOẢNG (vd "2018-2022", "giai đoạn 2018 đến 2022"), trả về ĐỦ mọi năm
    trong khoảng đó (bao gồm cả năm ở giữa), KHÔNG chỉ 2 mốc đầu-cuối.
    Nếu không phải khoảng, trả về danh sách các năm đơn lẻ được nhắc tới
    (dùng như bộ lọc OR - câu hỏi nhắc năm nào giữ đúng năm đó)."""
    range_match = YEAR_RANGE.search(text)
    if range_match:
        start, end = int(range_match.group(1)), int(range_match.group(2))
        if start > end:
            start, end = end, start
        return [str(y) for y in range(start, end + 1)]
    return YEAR.findall(text)


def extract_manganh_codes(text: str) -> list[str]:
    return [m.group(0) for m in MANGANH_CODE.finditer(text)]


def extract_emails(text: str) -> list[str]:
    return EMAIL.findall(text)


# [N1/V3.2] Mở rộng viết tắt (CNTT -> Công nghệ thông tin) TRƯỚC khi matcher/
# router/RAG xử lý. Từ điển do admin khai báo trong general_config.json khóa
# "abbreviations" — 1 chỗ dùng chung cho MỌI bảng + RAG. KHÔNG tự sinh viết tắt
# từ chữ đầu (KT = Kinh tế/Kế toán/Kiểm toán -> khớp sai).
ABBR_MIN_LEN = 3


_ABBR_PATTERN_CACHE: dict = {}


def _compiled_abbr_patterns(abbr_patterns) -> list:
    """[L0b-P4] general_config.json khóa "abbreviation_patterns": [{"pattern": regex, "replace": chuỗi
    thay (có \\1…), "flags": "i"}]. Mẫu lỗi bị BỎ QUA (in cảnh báo 1 lần), không làm hỏng /ask."""
    out = []
    for p in abbr_patterns or []:
        if not isinstance(p, dict) or not isinstance(p.get("pattern"), str) \
                or not isinstance(p.get("replace"), str):
            continue
        key = (p["pattern"], p.get("flags", ""))
        if key not in _ABBR_PATTERN_CACHE:
            try:
                fl = re.IGNORECASE if "i" in str(p.get("flags", "")) else 0
                _ABBR_PATTERN_CACHE[key] = re.compile(p["pattern"], fl)
            except re.error as e:
                print(f"⚠️  abbreviation_patterns: mẫu lỗi {p['pattern']!r} ({e}) — bỏ qua")
                _ABBR_PATTERN_CACHE[key] = None
        if _ABBR_PATTERN_CACHE[key] is not None:
            out.append((_ABBR_PATTERN_CACHE[key], p["replace"]))
    return out


def apply_abbreviation_patterns(text: str, abbr_patterns) -> str:
    """[L0b-P4] Thay theo mẫu (vd "k68" -> "khóa 68"). Dùng CHUNG cho /ask và khóa K2."""
    if not text or not abbr_patterns:
        return text
    for rx, rep in _compiled_abbr_patterns(abbr_patterns):
        try:
            text = rx.sub(rep, text)
        except (re.error, IndexError) as e:
            print(f"⚠️  abbreviation_patterns: thay lỗi ({e}) — bỏ qua mẫu {rx.pattern!r}")
    return text


def expand_abbreviations(text: str, abbr_map, abbr_patterns=None) -> str:
    """Thay viết tắt (đúng ranh giới từ, không phân biệt hoa thường) bằng
    "Tên đầy đủ (VIẾT_TẮT)" — giữ lại viết tắt để BM25/acronym-boost của RAG
    vẫn dùng được. Bỏ qua nếu câu đã có tên đầy đủ, hoặc khóa < 3 ký tự.
    [L0b-P4] abbr_patterns (tùy chọn): mẫu regex áp TRƯỚC từ điển."""
    from multi_entity_matcher import normalize_vn, _contains_word
    text = apply_abbreviation_patterns(text, abbr_patterns)
    if not text or not isinstance(abbr_map, dict) or not abbr_map:
        return text
    items = [(a.strip(), f.strip()) for a, f in abbr_map.items()
             if isinstance(a, str) and isinstance(f, str) and a.strip() and f.strip()]
    items.sort(key=lambda x: len(x[0]), reverse=True)   # HTTTQL trước HTTT
    for abbr, full in items:
        if len(normalize_vn(abbr)) < ABBR_MIN_LEN:
            continue
        if _contains_word(normalize_vn(text), normalize_vn(full)):
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(abbr) + r"(?!\w)", re.IGNORECASE)
        text = pattern.sub(lambda m: f"{full} ({m.group(0)})", text)
    return text
