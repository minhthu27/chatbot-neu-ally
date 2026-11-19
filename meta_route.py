"""[meta2] Nhận diện câu hỏi về CHÍNH trợ lý / kho dữ liệu bằng ROUTER SẴN CÓ (route_with_agent) — không thêm lời gọi LLM.

LLM (router) chỉ XÁC ĐỊNH loại yêu cầu: table | rag | catalog | capability | overview. Code quyết định dữ liệu và trình bày:
  - catalog / capability → danh mục kho (corpus_catalog), 0 LLM.
  - overview → định danh văn bản từ catalog (số hiệu + tên, trọng số IDF, không cần bí danh viết tay):
        nhiều văn bản khớp → hỏi lại; câu nhắc PHẦN có thật trong văn bản (Chương/Điều/Mục/Phụ lục N) → RAG trong văn bản;
        "văn bản này" mà không có văn bản nào đang bàn → hỏi lại; một văn bản → tổng quan có căn cứ; không định danh → chủ đề.
Hàm trong file này là hàm thuần (kiểm thử không cần LLM).
"""
import json
import math
import re
import unicodedata
from collections import Counter

META_TOOLS = ("catalog", "capability", "overview")


def strip_vn(s: str) -> str:
    """chữ thường, bỏ dấu, đ→d, bỏ dấu câu (giữ chữ/số/khoảng trắng/"/" "-"), gộp khoảng trắng."""
    s = unicodedata.normalize("NFD", (s or "").lower()).replace("đ", "d")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^\w\s/\-]", " ", s)
    return " ".join(s.split())

# XỬ LÝ CÂU HỎI TỔNG HỢP B1: định nghĩa trong router
# ------------------------------------------------------------------ router: prompt + parse
_ROUTER_BASE = """Câu hỏi: "{q}"

Các bảng dữ liệu có sẵn (CHỈ dùng khi câu hỏi cần tra cứu số liệu/danh sách cụ thể từ bảng):
{tables}

QUY TẮC: Nếu câu hỏi hỏi về NỘI DUNG VĂN BẢN (quy chế, quyết định, quy định, điều khoản,
thủ tục, quy trình...), PHẢI chọn "rag" - dù câu hỏi có chứa số (số hiệu văn bản, số điều,
số khoản...) thì đó KHÔNG đồng nghĩa với việc cần tra bảng dữ liệu.
"""

_ROUTER_OLD_TAIL = """
Trả lời DUY NHẤT 1 dòng JSON, không thêm chữ nào khác, đúng định dạng:
{{"tool": "table" hoặc "rag", "table": "<tên bảng nếu tool=table, hoặc null>"}}"""

_ROUTER_META = """Câu hỏi: "{q}"

Trợ lý trả lời từ một KHO DỮ LIỆU gồm: các bảng dữ liệu dưới đây + các văn bản của trường (quy chế, quy định, quyết định,
thông báo, hướng dẫn, tài liệu tuyển sinh, giới thiệu trường/khoa).
Các bảng dữ liệu:
{tables}

Phân loại câu hỏi theo 3 BƯỚC, dừng ở bước đầu tiên đúng:
BƯỚC 1 — Đối tượng của câu hỏi là CHÍNH trợ lý hoặc kho dữ liệu của nó? Chỉ trả lời "có" khi câu hỏi nói rõ chủ thể là
  trợ lý / "bạn" / hệ thống / kho dữ liệu / "trong này". Câu hỏi về MỘT CHỦ ĐỀ của trường (kênh, nguồn, tài liệu, danh sách
  nằm trong nội dung một quy định, thủ tục, tuyển sinh, khóa luận…) KHÔNG phải catalog dù có chữ nguồn / tài liệu / danh sách → sang bước sau.
  - hỏi trợ lý/kho CÓ NHỮNG dữ liệu, tài liệu, nguồn nào, bao nhiêu, danh mục/danh sách tài liệu đang có → "catalog"
  - hỏi trợ lý LÀM ĐƯỢC GÌ, hỏi được gì, hỗ trợ gì, phạm vi, giới hạn, trợ lý là ai → "capability"
BƯỚC 2 — Người hỏi muốn nắm TỔNG THỂ CẢ MỘT văn bản, hoặc CẢ MỘT NHÓM văn bản/dữ liệu theo chủ đề (tóm tắt cả văn bản,
  văn bản gồm những nội dung/chương/phần gì, nói về gì, trình bày gì; có những quy định/văn bản nào về một chủ đề;
  tổng hợp các văn bản về một chủ đề)? → "overview". Đây KHÔNG phải câu hỏi một nội dung cụ thể.
BƯỚC 3 — Còn lại là câu hỏi nghiệp vụ. Áp dụng ĐÚNG quy tắc cũ của trợ lý (kiểm tra theo thứ tự):
  a) Câu hỏi về NỘI DUNG VĂN BẢN (quy chế, quyết định, quy định, điều khoản, thủ tục, quy trình; một chương/điều/mục/
     phụ lục cụ thể, con số trong văn bản) → "rag". Câu có số hiệu văn bản, số điều KHÔNG có nghĩa là cần tra bảng.
  b) Câu cần SỐ LIỆU hoặc DANH SÁCH cụ thể từ một bảng ở trên (đếm, liệt kê, lọc, so sánh, tra cứu theo ngành, năm,
     giảng viên, học hàm, học vị, đơn vị…) → "table" (ghi tên bảng). Một người/ngành cụ thể có trong bảng vẫn → "table".
  c) Còn lại (giới thiệu khoa/trường, hệ thống nghiệp vụ như "hệ thống tín chỉ", một chatbot/phần mềm khác được nhắc
     trong văn bản, thông tin không nằm trong bảng) → "rag".
  - câu nối tiếp lượt trước ("tóm tắt câu trên", "còn năm 2024 thì sao") → "rag".
Ví dụ đối chứng:"""

_ROUTER_META_TAIL = """
"Bạn có những tài liệu nào?" → catalog | "Khoa CNTT có những tài liệu học tập nào?" → rag
"Bạn giúp được gì cho tôi?" → capability | "Phòng đào tạo giúp sinh viên những việc gì?" → rag
"What can you do?" → capability | "What can students do to register for courses?" → rag
"Quy định về ký túc xá gồm những nội dung gì?" → overview | "Quy định về ký túc xá cho phép nấu ăn không?" → rag
"Các văn bản về nghiên cứu khoa học nói về những gì?" → overview | "Sinh viên nghiên cứu khoa học được cộng mấy điểm?" → rag
"Chương II của quy định ký túc xá trình bày gì?" → rag | "Giới thiệu Khoa Kế toán" → rag
"Nguồn kinh phí của quỹ học bổng gồm những gì?" → rag | "Danh sách giấy tờ cần nộp khi làm thủ tục thôi học?" → rag
"Các kênh liên hệ chính thức của Phòng Công tác sinh viên gồm những kênh nào?" → rag | "Bạn có những kênh hỗ trợ nào?" → capability

Nếu tool là catalog/capability/overview: "tables" = danh sách tên bảng (trong các bảng trên) có liên quan tới câu hỏi
(có thể rỗng), "table" = null.
Trả lời DUY NHẤT 1 dòng JSON, không thêm chữ nào khác:
{{"tool": "table|rag|catalog|capability|overview", "table": "<tên bảng hoặc null>", "tables": [], "why": "<tối đa 12 từ>"}}"""


def build_router_prompt(question: str, table_descriptions: str, meta: bool) -> str:
    """meta=False → ĐÚNG prompt cũ (table/rag) — tắt cờ thì hành vi y như trước. meta=True → quy trình 3 bước theo đối tượng."""
    if not meta:
        return _ROUTER_BASE.format(q=question, tables=table_descriptions) + _ROUTER_OLD_TAIL.format()
    return _ROUTER_META.format(q=question, tables=table_descriptions) + _ROUTER_META_TAIL.format()


def parse_router_output(raw: str, table_names, meta: bool) -> dict:
    """{"tool", "table", "tables", "why"}; mọi thứ lạ / hỏng → rag (an toàn như cũ)."""
    out = {"tool": "rag", "table": None, "tables": [], "why": ""}
    try:
        m = re.search(r"\{.*\}", raw or "", re.S)
        data = json.loads(m.group(0)) if m else {}
    except (ValueError, TypeError):
        return out
    tool = data.get("tool")
    out["why"] = str(data.get("why") or "")[:120]
    if tool == "table" and data.get("table") in table_names:
        out.update(tool="table", table=data["table"])
    elif meta and tool in META_TOOLS:
        out["tool"] = tool
        tb = data.get("tables") or []
        out["tables"] = [t for t in tb if isinstance(t, str) and t in table_names] if isinstance(tb, list) else []
    return out


# ------------------------------------------------------------------ định danh văn bản (tự động từ catalog)
_SOHIEU_NUM = re.compile(r"\b(?:qd|quyet dinh|thong bao|tb|quy che|quy dinh|van ban|so|cong van|ke hoach|quy trinh)\s*"
                         r"(?:so\s*)?(\d{2,5})\b|\b(\d{2,5})/(?:qd|tb)")


def _bigrams(s: str) -> set:
    t = strip_vn(s).split()
    return {f"{a} {b}" for a, b in zip(t, t[1:])}


class NameIndex:
    """Chỉ mục tên văn bản: cặp từ (bigram) trọng số IDF trên tên thật (tieu_de, tên hiển thị, bí danh nếu có, tên file).
    Cặp từ phổ biến ("dai hoc", "quy che", "kinh te") có IDF thấp → không đủ để định danh."""

    def __init__(self, docs: dict):
        self.grams = {sf: set().union(*[_bigrams(x) for x in (d.get("tieu_de"), d.get("ten"), sf, *(d.get("bi_danh") or []))
                                        if x]) for sf, d in docs.items()}
        n = max(1, len(self.grams))
        df = Counter(g for gs in self.grams.values() for g in gs)
        self.idf = {g: math.log((n + 1) / (c + 0.5)) for g, c in df.items()}
        self.min_score = 2 * math.log((n + 1) / 2.5)      # ≈ 2 cặp từ đặc trưng (mỗi cặp có trong ≤ 2 văn bản)

    def scores(self, question: str) -> list:
        q = _bigrams(question)
        sc = [(sum(self.idf[g] for g in q & gs), sf) for sf, gs in self.grams.items()]
        return sorted([x for x in sc if x[0] > 0], reverse=True)


def identify_doc(question: str, catalog) -> tuple:
    """("one", [sf]) | ("many", [sf…]) | ("none", []), cùng lý do. Số hiệu (kèm từ báo hiệu) ưu tiên; tên dùng IDF."""
    qs = strip_vn(question)
    nums = [m.group(1) or m.group(2) for m in _SOHIEU_NUM.finditer(qs)]
    by_num = []
    for n in nums:
        for sf in catalog.docs_by_number(n):
            if sf not in by_num:
                by_num.append(sf)
    sc = catalog.name_index.scores(question)
    by_name = []
    if sc and sc[0][0] >= catalog.name_index.min_score:
        top = sc[0][0]
        by_name = [sf for s, sf in sc if s >= top * 0.8]             # gần bằng nhau → coi là nhiều ứng viên
    if by_num:
        if len(by_num) == 1:
            return "one", by_num, "số hiệu"
        both = [sf for sf in by_num if sf in by_name]
        if len(both) == 1:
            return "one", both, "số hiệu + tên"
        return "many", by_num, f"số hiệu trùng {len(by_num)} văn bản"
    if len(by_name) == 1:
        return "one", by_name, "tên văn bản"
    if len(by_name) > 1:
        return "many", by_name[:5], "tên khớp nhiều văn bản"
    return "none", [], ""


# ------------------------------------------------------------------ nhãn PHẦN của văn bản (theo cấu trúc thật)
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
_PART_KINDS = r"(chuong|phan|phu luc|dieu|muc|khoan)"
_PART_RE = re.compile(r"\b" + _PART_KINDS + r"\s+(\d{1,3}|[ivxlc]{1,6})\b")


def _num(tok: str):
    if tok.isdigit():
        return int(tok)
    total, prev = 0, 0
    for ch in reversed(tok):
        v = _ROMAN.get(ch)
        if v is None:
            return None
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


def part_refs(text: str) -> set:
    """{(loại, số)} nhắc trong câu: "Chương II" → ("chuong", 2), "Điều 5" → ("dieu", 5), "Phụ lục 1" → ("phu luc", 1)."""
    out = set()
    for m in _PART_RE.finditer(strip_vn(text)):
        n = _num(m.group(2))
        if n:
            out.add((m.group(1), n))
    return out


def label_parts(label: str) -> set:
    """Nhãn PHẦN có thật lấy từ metadata/đề mục của văn bản ("Chương II", "Điều 5. …", "2. Lịch sử" → ("muc", 2))."""
    s = strip_vn(label)
    out = set()
    m = re.match(_PART_KINDS + r"\s+(\d{1,3}|[ivxlc]{1,6})\b", s)
    if m and _num(m.group(2)):
        out.add((m.group(1), _num(m.group(2))))
    m = re.match(r"(\d{1,2})\s", s)
    if m:
        out.add(("muc", int(m.group(1))))
    return out


# ------------------------------------------------------------------ chỉ định không có đối tượng ("văn bản này")
_DEICTIC_DOC = re.compile(r"\b(?:van ban|tai lieu|quy che|quy dinh|quyet dinh|quy trinh|thong bao|huong dan|file)\s+"
                          r"(?:nay|do|kia|tren|dang mo|dang xem|vua roi)\b")


def deictic_doc(question: str) -> bool:
    """"văn bản này / tài liệu đang mở / quy chế đó" — chỉ một tài liệu cụ thể nhưng không nêu tên."""
    return bool(_DEICTIC_DOC.search(strip_vn(question)))


# ------------------------------------------------------------------ [meta2-Lai] cụm "tổng quan CẢ văn bản" (cố định, cấu trúc)
# Vai trò rõ ràng và KHÔNG mở rộng theo từng câu: cụm yêu cầu tổng quan đứng ĐẦU câu (trước tên văn bản: "tóm tắt …",
# "nội dung chính của …") hoặc kết thúc câu (sau tên văn bản: "… gồm những nội dung gì", "… nói về gì", "… trình bày gì").
# Chỉ dùng CÙNG với định danh đúng MỘT văn bản từ catalog và không nhắc PHẦN văn bản (đo trên dev: router LLM không vạch
# ổn định ranh giới "tổng quan cả văn bản ↔ hỏi nội dung" — docs/MEM_ket_qua_meta2_V1.md).
_FILL = r"(?:\s+(?:vay|the|a|ha|nhi|nhe|khong|duoc khong|ban|nhu the nao))*"
_DOC_PRE = re.compile(r"^(?:hay |cho (?:toi|minh|em) )?(?:tom tat|tom luoc|noi dung chinh(?: cua)?|"
                      r"gioi thieu (?:noi dung|tong quan)(?: cua)?)(?: noi dung)?(?: cua)? ")
_DOC_POST = re.compile(r"(?:trinh bay (?:(?:nhung|cac) )?(?:gi|noi dung gi|van de gi)|gom (?:(?:nhung|cac) )?(?:gi|noi dung (?:gi|nao)|"
                       r"phan nao|chuong nao|muc nao)|co (?:nhung )?(?:chuong|phan|muc) nao|co may chuong|noi ve (?:gi|nhung gi|cai gi)|"
                       r"de cap (?:den )?(?:nhung )?(?:gi|van de gi)|quy dinh (?:nhung )?(?:gi|noi dung gi|van de gi)|"
                       r"noi dung (?:chinh )?(?:la )?gi|co noi dung gi)" + _FILL + r"$")


def whole_doc_cue(question: str) -> bool:
    qs = strip_vn(question)
    return bool(_DOC_PRE.search(qs) or _DOC_POST.search(qs))


def doc_decision(question: str, catalog, session_doc_number: str = None) -> dict:
    """[meta2-Lai] Quyết định tổng quan MỘT văn bản (thuần, không LLM) — dùng chung cho api, unit test và chấm held-out.
    Trả {"action": ..., "docs": [...], "why": ..., "parts": set}:
      "none"          → không phải tổng quan văn bản → luồng cũ (RAG/bảng);
      "rag_part"      → hỏi một PHẦN (không bao giờ tổng quan); docs = [văn bản] nếu phần có thật trong văn bản định danh;
      "doc"           → tổng quan có căn cứ của docs[0];
      "clarify_many"  → số hiệu / tên khớp nhiều văn bản → hỏi lại;
      "clarify_deictic" → "văn bản này" mà không rõ văn bản nào (và phiên không có văn bản đang bàn) → hỏi lại."""
    refs = part_refs(question)
    if not refs and not whole_doc_cue(question):
        return {"action": "none", "docs": [], "why": "", "parts": refs}
    status, sfs, why = identify_doc(question, catalog)
    if status != "one" and deictic_doc(question):
        cand = catalog.docs_by_number(str(session_doc_number)) if session_doc_number else []
        if len(cand) == 1:
            status, sfs, why = "one", cand, "văn bản đang bàn trong phiên"
        elif not refs:
            return {"action": "clarify_deictic", "docs": [], "why": "chỉ định không rõ văn bản", "parts": refs}
    if refs:
        ok = status == "one" and bool(refs & catalog.docs[sfs[0]]["parts"])
        return {"action": "rag_part", "docs": sfs[:1] if ok else [], "why": "hỏi một phần" + (" có thật" if ok else ""),
                "parts": refs}
    if status == "many":
        return {"action": "clarify_many", "docs": sfs, "why": why, "parts": refs}
    if status == "one":
        return {"action": "doc", "docs": sfs, "why": why, "parts": refs}
    return {"action": "none", "docs": [], "why": "", "parts": refs}
