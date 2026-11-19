"""
tool bảng ko có thông tin -> tìm thêm ở tool Hybrid

[noinfo] Nhận diện câu trả lời của ĐƯỜNG BẢNG (agent) thuộc loại "dữ liệu KHÔNG chứa thông tin này" ("Không tìm thấy thông tin về các
trường con trong dữ liệu. Dữ liệu chỉ có cột Tennganh…"). Đường bảng do router LLM chọn có thể chọn nhầm bảng cho câu hỏi mà thông tin nằm
trong văn bản; khi bảng tự nhận không có thông tin thì thử RAG (chỉ dùng kết quả RAG nếu có căn cứ — cùng ngưỡng với dinhtuyen-2).

Bảo thủ: chỉ xét phần ĐẦU câu trả lời (câu mở), bỏ qua câu có bảng/danh sách dữ liệu; không có tên bảng/cột/giá trị cụ thể.
Mẫu bổ sung qua general_config.json -> rag.table_noinfo_patterns (regex, trên chữ thường đã bỏ dấu). Module thuần."""
from __future__ import annotations

import re
import unicodedata

_HEAD_CHARS = 170
_PATTERNS = (
    r"\bkhong (?:tim thay|thay) (?:bat ky |bat cu |du )?(?:thong tin|du lieu|noi dung)\b",
    r"\bkhong (?:co|chua|bao gom|de cap|ghi nhan) (?:bat ky |bat cu |du )?(?:thong tin|du lieu|noi dung|cot)\b",
    r"\b(?:du lieu|bang(?: du lieu)?)(?: hien (?:co|tai))?(?: trong du lieu)? (?:chi )?(?:khong|chua) (?:chua|co|bao gom|de cap|ghi nhan|luu)\b",
    r"\b(?:du lieu|bang(?: du lieu)?)(?: hien (?:co|tai))? chi (?:chua|co|bao gom|luu tru) (?:thong tin|du lieu)? ?(?:ve|cua)\b",
    r"\bkhong (?:du|co) (?:can cu|co so) (?:de|trong)\b",
    r"\bkhong the (?:tra loi|xac dinh|tim) (?:duoc )?(?:tu|dua tren|trong) (?:du lieu|bang)\b",
)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower().replace("đ", "d"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s|\-]", " ", s)).strip()


def says_no_info(text: str, extra_patterns=None) -> bool:
    """True nếu câu trả lời bảng MỞ ĐẦU bằng việc nói dữ liệu không có/không chứa thông tin được hỏi."""
    body = str(text or "").strip()
    if not body or "|" in body or len(re.findall(r"(?m)^\s*(?:[-*•]|\d+[.)])\s", body)) >= 2:
        return False                     # có bảng / danh sách dữ liệu -> đã trả được dữ liệu
    head = _norm(body)[:_HEAD_CHARS]
    pats = list(_PATTERNS) + [p for p in (extra_patterns or []) if isinstance(p, str)]
    for p in pats:
        try:
            m = re.search(p, head)
        except re.error:
            continue
        # câu mở phải là câu phủ định: đã có SỐ liệu trước chỗ phủ định ("…2025 · Chuẩn: 28.38 — … không có dữ liệu") = câu trả lời có dữ liệu
        if m and not re.search(r"\d", head[:m.start()]):
            return True
    return False
