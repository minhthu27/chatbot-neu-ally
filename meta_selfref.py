"""[faq70-d3] Dấu hiệu TỰ CHỈ cho nhãn catalog của router meta2 (0 LLM, không đổi prompt/parse của meta_route).

Router đôi lúc gắn "catalog" (danh mục kho của trợ lý) cho câu hỏi về MỘT CHỦ ĐỀ của trường có chữ thư viện / tài liệu /
cơ sở dữ liệu ("Thư viện có những cơ sở dữ liệu điện tử nào?", "FIBAA"), và dao động giữa các lần gọi. Quy tắc BƯỚC 1 của
chính prompt: chỉ là catalog khi câu nói rõ chủ thể là trợ lý / "bạn" / hệ thống / kho / "trong này". Hàm dưới kiểm đúng
điều đó bằng code; câu không có dấu hiệu -> coi như nhãn rag (đường RAG có sẵn cổng "chưa đủ căn cứ").

Chỉ THU HẸP nhãn catalog: câu có dấu hiệu giữ nguyên hành vi cũ; nhãn capability không đụng tới.
Từ tiếng Việt so CÓ DẤU khi câu gõ có dấu ("bạn" khác "văn bản", "Ban Giám đốc"); câu gõ không dấu thì so không dấu.
Bổ sung từ: general_config.json -> meta.self_ref_terms (danh sách chuỗi)."""
import re
import unicodedata

SELF_REF_TERMS = (
    "bạn", "trợ lý", "chatbot", "bot", "hệ thống", "kho", "trong này", "ở đây", "tại đây", "phần mềm này", "ứng dụng này",
    "you", "your", "u", "ur", "assistant", "this system", "in here",
)


def _strip_marks(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _words(s: str) -> str:
    return " " + " ".join(re.sub(r"[^\w]+", " ", s, flags=re.UNICODE).split()) + " "


def self_ref_terms_in(question: str, extra=None) -> list:
    """Các dấu hiệu tự chỉ có trong câu (khớp nguyên từ). Rỗng = câu không nói tới trợ lý / kho của nó."""
    q = unicodedata.normalize("NFC", str(question or "")).lower()
    plain = _strip_marks(q)
    accented = plain != unicodedata.normalize("NFD", q.replace("đ", "d")) or "đ" in q
    hay = _words(q if accented else plain)
    out = []
    for t in list(SELF_REF_TERMS) + [x for x in (extra or []) if isinstance(x, str) and x.strip()]:
        t = unicodedata.normalize("NFC", t).lower().strip()
        needle = t if accented else _strip_marks(t)
        if _words(needle) in hay and t not in out:
            out.append(t)
    return out


# Câu KHÔNG nêu chủ đề nào: chỉ gồm từ chỉ tập tài liệu + hư từ ("danh mục văn bản hiện có", "có những tài liệu nào") ->
# đối tượng mặc nhiên là kho của trợ lý. Câu còn dù một từ nội dung ("thư viện", "FIBAA", "tuyển sinh") -> không phải.
_COLLECTION_WORDS = frozenset((
    "danh mục danh sách liệt kê kê tổng hợp thống kê văn bản tài liệu dữ liệu nguồn thông tin bảng tệp file kho "
    "hiện có đang có được gồm bao gồm những các nào gì bao nhiêu mấy tất cả toàn bộ mọi là và hay hoặc về của thì "
    "cho xem xin hãy vui lòng giúp với nhé ạ vậy thế không à hả ơi tôi mình em tớ biết hỏi muốn cần số lượng loại nhóm "
    "list all the what which documents document data sources source files tables are there is available show me how many of"
).split())


def bare_collection_question(question: str) -> bool:
    """True khi câu có từ chỉ tập tài liệu và KHÔNG còn từ nội dung nào khác (so không dấu, nguyên từ)."""
    toks = _strip_marks(unicodedata.normalize("NFC", str(question or "")).lower())
    toks = re.sub(r"[^\w]+", " ", toks, flags=re.UNICODE).split()
    generic = {_strip_marks(w) for w in _COLLECTION_WORDS}
    core = {"van", "tai", "du", "nguon", "danh", "documents", "document", "data", "sources", "files", "tables", "kho"}
    return bool(toks) and all(t in generic for t in toks) and any(t in core for t in toks)


def catalog_label_ok(question: str, extra=None) -> bool:
    """Nhãn catalog của router được dùng khi câu tự chỉ trợ lý/kho, hoặc chỉ hỏi về tập tài liệu mà không nêu chủ đề."""
    return bool(self_ref_terms_in(question, extra)) or bare_collection_question(question)
