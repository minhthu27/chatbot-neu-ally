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
YEAR_RANGE = re.compile(r"\b(20[12]\d)\s*(?:-|–|đến|tới)\s*(20[12]\d)\b")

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


def expand_abbreviations(text: str, abbr_map) -> str:
    """Thay viết tắt (đúng ranh giới từ, không phân biệt hoa thường) bằng
    "Tên đầy đủ (VIẾT_TẮT)" — giữ lại viết tắt để BM25/acronym-boost của RAG
    vẫn dùng được. Bỏ qua nếu câu đã có tên đầy đủ, hoặc khóa < 3 ký tự."""
    from multi_entity_matcher import normalize_vn, _contains_word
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
