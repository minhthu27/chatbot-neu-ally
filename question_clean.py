"""[qclean] Làm sạch câu hỏi TRƯỚC khi vào matcher/router/RAG: dấu ngoặc kép / ngoặc thừa ở hai đầu, ký tự vô hình, khoảng trắng,
gạch đầu dòng / số thứ tự dán từ danh sách, biểu tượng cảm xúc ở hai đầu. Lý do: router là một lời gọi LLM nhỏ, chỉ cần prompt lệch
một ký tự (vd `"Đại học KTQD có những trường nào` dán thừa dấu `"`) là có thể đổi quyết định; làm sạch giữ prompt ổn định cho mọi câu.

Quy tắc bảo thủ (không phá câu hợp lệ): ngoặc/dấu nháy chỉ bị bỏ khi THỪA (không có cặp ở trong câu) hoặc bao trọn cả câu; giữ "?" "!" "."
cuối câu, "(ĐHCQ)" ở cuối ngành, "C+", "C++"; không bao giờ trả chuỗi rỗng. Idempotent. Module thuần (chỉ thư viện chuẩn)."""
from __future__ import annotations

import re
import unicodedata

_QUOTES_OPEN = "“‘«„‚‹"
_QUOTES_CLOSE = "”’»‟‛›"
_STRAIGHT = "\"'`"
_PAIRS = {"(": ")", "[": "]", "{": "}"}
_CLOSERS = {v: k for k, v in _PAIRS.items()}
_LEAD_LIST_RE = re.compile(r"^(?:[\-\*•·●▪>#]+\s+|\d{1,2}[\.\)]\s+(?=[^\W\d_]))")
_INVISIBLE_RE = re.compile("[​-‏⁠﻿­‪-‮]")


def _strip_symbols(s: str) -> str:
    """Bỏ biểu tượng cảm xúc / ký hiệu hình (loại So, Sk) ở hai đầu; giữ '+', '%', '#'... (Sm/Po)."""
    while s and unicodedata.category(s[0]) in ("So", "Sk", "Cc", "Cf", "Co"):
        s = s[1:].lstrip()
    while s and unicodedata.category(s[-1]) in ("So", "Sk", "Cc", "Cf", "Co"):
        s = s[:-1].rstrip()
    return s


def _pass(s: str) -> str:
    # dấu nháy thẳng: bao trọn câu (cặp) -> bỏ cả hai; số lượng lẻ -> bỏ dấu nằm ở mép
    for q in _STRAIGHT:
        n = s.count(q)
        if n and s[0] == q and s[-1] == q and len(s) > 1 and n == 2:
            return s[1:-1].strip()
        if n % 2 == 1:
            if s[0] == q:
                return s[1:].lstrip()
            if s[-1] == q:
                return s[:-1].rstrip()
    # dấu nháy cong / «»: ở mép là bỏ (mở ở đầu, đóng ở cuối; thừa một bên cũng bỏ)
    if s[0] in _QUOTES_OPEN + _QUOTES_CLOSE:
        return s[1:].lstrip()
    if s[-1] in _QUOTES_OPEN + _QUOTES_CLOSE:
        return s[:-1].rstrip()
    # ngoặc: bao trọn câu -> bỏ cả hai; mở thừa ở đầu / đóng thừa ở cuối -> bỏ
    if s[0] in _PAIRS:
        if s[-1] == _PAIRS[s[0]] and s.count(s[0]) == 1 and s.count(s[-1]) == 1:
            return s[1:-1].strip()
        if s.count(_PAIRS[s[0]]) < s.count(s[0]):
            return s[1:].lstrip()
    if s[-1] in _CLOSERS and s.count(s[-1]) > s.count(_CLOSERS[s[-1]]):
        return s[:-1].rstrip()
    # gạch đầu dòng / số thứ tự dán từ danh sách
    m = _LEAD_LIST_RE.match(s)
    if m and len(s) > m.end():
        return s[m.end():].lstrip()
    # dấu phân cách thừa ở cuối (không đụng ? ! .)
    if s[-1] in ",;:":
        return s[:-1].rstrip()
    t = _strip_symbols(s)
    return t if t != s else s


def clean_question(q) -> str:
    raw = str(q or "")
    s = unicodedata.normalize("NFC", raw)
    s = _INVISIBLE_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return raw.strip()
    for _ in range(12):
        t = _pass(s) if s else s
        if t == s or not t:
            break
        s = t
    return s or re.sub(r"\s+", " ", raw).strip()
