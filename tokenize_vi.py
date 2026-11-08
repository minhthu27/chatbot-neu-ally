"""[s1fix 16/10] Tokenizer tiếng Việt cho BM25 của S1 — chép NGUYÊN từ S2 (EXP s2/tokenize_vi.py, đã đo ở Gđ 2–3).

S1 dùng BM25Retriever mặc định (`str.split`): phân biệt hoa thường, giữ dấu câu dính vào từ ("712/QĐ-ĐHKTQD,"), gõ không dấu thì
không khớp. Ở đây:
  - NFC, lowercase;
  - giữ nguyên token "mã" (chứa chữ số hoặc / - . giữa chữ/số: 712/qđ-đhktqd, 7480201, ep14, 2024) VÀ tách thêm các phần của nó;
  - mọi token chữ có dấu sinh THÊM bản không dấu (chỉ mục kép) → câu gõ không dấu vẫn khớp, câu có dấu khớp mạnh hơn
    (khớp cả 2 bản) — phân biệt được "cô"/"có"/"co" ở mức xếp hạng mà không mất recall.
"""
import re
import unicodedata

_CODE_RE = re.compile(r"[0-9a-zà-ỹđ]+(?:[/.\-_][0-9a-zà-ỹđ]+)+", re.IGNORECASE)
_WORD_RE = re.compile(r"[0-9a-zà-ỹđ]+", re.IGNORECASE)


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("đ", "d").replace("Đ", "D")


def tokenize(text: str, dual: bool = True) -> list:
    if not isinstance(text, str) or not text:
        return []
    t = unicodedata.normalize("NFC", text).lower()
    out = []
    for m in _CODE_RE.finditer(t):                     # token mã nguyên khối
        if re.search(r"\d", m.group(0)) or "/" in m.group(0):
            out.append(m.group(0))
            if dual:
                a = strip_accents(m.group(0))
                if a != m.group(0):
                    out.append(a)
    for w in _WORD_RE.findall(t):
        out.append(w)
        if dual:
            a = strip_accents(w)
            if a != w:
                out.append(a)
    return out


def default_split(text: str) -> list:
    """Đúng tokenizer mặc định của langchain BM25Retriever (S1) — dùng cho cấu hình R0."""
    return (text or "").split()


_ACCENTED = re.compile(r"[à-ỹđ]", re.IGNORECASE)


def tokenize_query(text: str) -> list:
    """[Gđ 3] Phía CÂU HỎI: có dấu → chỉ token có dấu (bản không dấu của câu có dấu gây trùng từ phổ biến: "thì"→"thi",
    "giá"→"gia" — đo được làm tụt chunk đúng TXT-024 từ hạng ~16 xuống 40). Không dấu → token không dấu (khớp bản không dấu
    của tài liệu nhờ chỉ mục kép). Phía TÀI LIỆU vẫn dùng tokenize() kép."""
    if not isinstance(text, str):
        return []
    return tokenize(text, dual=not _ACCENTED.search(text))
