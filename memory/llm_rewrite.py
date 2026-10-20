"""[cq1] Tầng 1 — LLM viết lại câu nối tiếp "khó" mà luật (memory/resolver.py) không phủ được.

Nguyên tắc (kế thừa NEU-Research nhưng đặt lại vị trí):
  - Buffer (các lượt gần nhất) + tóm tắt nền + danh sách lượt cũ (truy hồi "lúc nãy / đầu tiên") CHỈ là đầu vào cho bước VIẾT
    LẠI CÂU, KHÔNG đưa vào prompt trả lời → câu viết lại đi lại pipeline cũ (K2 → bảng → RAG), số liệu luôn từ nguồn.
  - Chỉ gọi LLM khi CỔNG (hard_signal, 0 LLM, < 1 ms) bật: có ngữ cảnh + có dấu hiệu câu khó. Câu thường không chờ LLM.
  - Kết quả bị KIỂM BẰNG CODE (validate): thực thể / năm / số / văn bản trong câu viết lại phải có trong câu hỏi hoặc lịch sử.
    Không đạt / quá hạn 3 s → giữ hành vi cũ (câu độc lập hoặc kết quả của luật).
Module thuần: LLM và hàm khớp thực thể được truyền vào (unit test không cần mạng / FAISS).
Mọi danh sách từ: general_config.json → memory.hard_followup (mặc định ở DEFAULTS).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

KINDS = ("rewrite", "about_previous_answer", "clarify", "standalone")

DEFAULTS = {
    # nhắc tới lượt / câu trả lời TRƯỚC — luật không xử lý thời gian hội thoại → được ƯU TIÊN hơn kết quả của luật
    "refer_earlier": ["lúc nãy", "hồi nãy", "ban nãy", "khi nãy", "vừa nãy", "lúc trước", "trước đó", "đầu tiên",
                      "vừa nhắc", "vừa hỏi", "đã hỏi", "hỏi trước", "như em nói", "như mình nói", "như tôi nói",
                      "như đã nói"],
    "refer_earlier_no_entity": ["quay lại"],
    # hỏi về CHÍNH câu trả lời trước (tóm tắt / giải thích / ý thứ N)
    "about_answer": ["tóm tắt", "ý thứ", "ý số", "ở trên", "câu trên", "phía trên", "bên trên", "nghĩa là gì",
                     "nghĩa là sao", "giải thích", "nói rõ hơn", "diễn giải", "dịch sang", "liệt kê lại"],
    "about_answer_anchor": ["ở trên", "câu trên", "phía trên", "bên trên", "vừa rồi", "vừa trả lời", "ý thứ", "ý số"],
    # so sánh tương đối / lý do — chỉ khi câu CHƯA tự đủ (thiếu thực thể hoặc thiếu năm)
    "relative": ["tại sao", "vì sao", "sao lại", "so với", "so sánh với", "tăng hay giảm", "cao hơn", "thấp hơn",
                 "hơn hay kém", "chênh", "năm ngoái", "năm trước", "năm sau", "năm tới", "năm kia", "nào cao hơn",
                 "nào thấp hơn", "cái nào"],
    # chỉ định mơ hồ không kèm danh từ
    "vague": ["cái kia", "cái này", "cái đó", "điều đó", "điều này", "việc đó", "vụ đó", "trường hợp đó",
              "như vậy thì", "vậy thì", "thế thì"],
    "relative_year": {"năm ngoái": -1, "năm trước": -1, "năm kia": -2, "năm sau": 1, "năm tới": 1},
    "max_recent": 8,
    # luật trả "mơ hồ" thường vì câu nêu chủ đề / văn bản KHÁC (mem4 #43) → mặc định KHÔNG gọi LLM chỉ vì lý do này
    "use_rule_ambiguous": False,
    "answer_chars": 300,
}

YEAR_RE = re.compile(r"\b(?:19|20)\d\d\b")
# [cq1-fix] "hai ngành đó", "các thầy vừa rồi", "cả hai ngành" → nhiều thực thể đã nhắc (luật chỉ giữ 1 tiêu điểm)
_PLURAL_REF = re.compile(r"(?<!\w)(?:hai|2|ba|3|các|những|mấy|cả hai)\s+(?:ngành|thầy|cô|người|giảng viên|văn bản|quy định)"
                         r"\s+(?:đó|này|ấy|kia|trên|vừa rồi|vừa hỏi|vừa nhắc)(?!\w)|(?<!\w)cả hai(?!\w)")
NUM_RE = re.compile(r"\b\d+[.,]\d+\b")
DOC_RE = re.compile(r"\b\d{1,5}/(?:QĐ|QD|TB|NQ|KH|CV|HD|HĐ)[\w\-ĐđÐ]*", re.I)


def cfg_of(mem_cfg: dict) -> dict:
    c = dict(DEFAULTS)
    c.update(((mem_cfg or {}).get("hard_followup") or {}))
    return c


def _has(ql: str, phrases) -> str:
    """Cụm có dấu (so trên chữ CÓ DẤU, ranh giới từ) — tránh bẫy bỏ dấu "có"="cô"."""
    for p in phrases:
        if re.search(r"(?<!\w)" + re.escape(p.lower()) + r"(?!\w)", ql):
            return p
    return ""


@dataclass
class Signal:
    on: bool = False
    override: bool = False        # True → gọi LLM kể cả khi luật đã viết lại (luật không hiểu "lúc nãy / ở trên")
    why: str = ""


def hard_signal(question: str, *, n_entities: int, has_year: bool, rule_resolved: bool, rule_ambiguous: bool,
                has_context: bool, cfg: dict) -> Signal:
    """Cổng Tầng 1 (0 LLM). has_context = phiên có lượt trước (buffer) — phiên mới / khách → không bao giờ bật."""
    if not has_context:
        return Signal()
    ql = " ".join((question or "").lower().split())
    p = _has(ql, cfg["refer_earlier"])
    if p:
        return Signal(True, True, f"nhắc lượt trước: {p}")
    m = _PLURAL_REF.search(ql)
    if m:
        return Signal(True, True, f"nhiều đối tượng đã nhắc: {m.group(0)}")
    if n_entities == 0:
        p = _has(ql, cfg["refer_earlier_no_entity"])
        if p:
            return Signal(True, True, f"nhắc lượt trước: {p}")
    p = _has(ql, cfg["about_answer"])
    if p and (n_entities == 0 or _has(ql, cfg["about_answer_anchor"])):
        return Signal(True, True, f"hỏi về câu trả lời trước: {p}")
    if rule_resolved:
        return Signal()                       # luật đã giải được → không tốn LLM
    self_contained = n_entities >= 2 or (n_entities >= 1 and has_year)
    p = _has(ql, cfg["relative"])
    if p and not self_contained:
        return Signal(True, False, f"so sánh / lý do: {p}")
    p = _has(ql, cfg["vague"])
    if p and n_entities == 0:
        return Signal(True, False, f"chỉ định mơ hồ: {p}")
    if rule_ambiguous and cfg.get("use_rule_ambiguous"):
        return Signal(True, False, "luật: mơ hồ")
    return Signal()


# ---------------- ngữ cảnh ----------------
def build_context(state: dict, cfg: dict, profile_line: str = "") -> str:
    recent = list((state or {}).get("recent") or [])[-int(cfg["max_recent"]):]
    lines = []
    n = len(recent)
    for i, t in enumerate(recent, 1):
        s = f"Lượt {i}: hỏi \"{t.get('rq') or t.get('q')}\""
        if t.get("ent"):
            s += f" | đối tượng: {t['ent']}"
        if t.get("doc"):
            s += f" | văn bản: {t['doc']}"
        if i > n - 2 and t.get("a"):
            s += f" | trả lời (rút gọn): {t['a'][: int(cfg['answer_chars'])]}"
        lines.append(s)
    out = "Các lượt trước (cũ → mới):\n" + ("\n".join(lines) if lines else "(không có)")
    if (state or {}).get("summary"):
        out += f"\nTóm tắt hội thoại: {state['summary']}"
    if profile_line:
        out += f"\nHồ sơ người hỏi (người dùng đã đồng ý): {profile_line}"
    return out


PROMPT = """Bạn là bộ VIẾT LẠI CÂU HỎI cho chatbot tư vấn của Đại học Kinh tế Quốc dân. KHÔNG trả lời câu hỏi.
Dựa vào các lượt trước, viết lại "Câu mới" thành MỘT câu hỏi ĐỘC LẬP, đầy đủ (nêu rõ tên ngành / giảng viên / năm / văn bản),
giữ nguyên ý người hỏi. Chỉ dùng tên, năm, văn bản CÓ trong các lượt trước hoặc câu mới; "năm ngoái/năm trước" = năm đang bàn − 1.
Quy tắc: KHÔNG chép số liệu (điểm, tiền…) từ câu trả lời vào câu viết lại. So sánh giữa các năm / các ngành viết theo dạng
"So sánh <thuộc tính> ngành X năm A và năm B" hoặc "So sánh <thuộc tính> ngành X và ngành Y năm A". KHÔNG tự từ chối hay hỏi lại
vì câu hỏi nhạy cảm — chỉ viết lại, hệ thống sẽ tự kiểm duyệt. Hỏi "tại sao / vì sao" một số liệu (điểm chuẩn, chỉ tiêu…) năm này
cao / thấp hơn năm khác hoặc ngành khác → kind "rewrite" thành câu "So sánh …" (hệ thống tự nêu khác biệt về cách tính nếu có);
"tại sao" về NỘI DUNG câu trả lời trước (quy định, điều kiện…) → about_previous_answer. Câu mới nêu chủ đề / văn bản / ngành / người KHÁC với các lượt trước → KHÔNG ghép chủ đề cũ vào
(kind "standalone" nếu câu đã đủ nghĩa).
Trả JSON: {"kind": "...", "question": "..."} với kind:
- "rewrite": câu mới phụ thuộc ngữ cảnh → question = câu độc lập đã viết lại;
- "about_previous_answer": người hỏi muốn tóm tắt / giải thích / làm rõ CHÍNH câu trả lời trước (vd "ý thứ 2 nghĩa là gì",
  "tóm tắt lại", "ghi chú ở trên là sao") → question = yêu cầu đó viết rõ. CHỈ khi đối tượng là câu trả lời trước: câu có
  đối tượng RIÊNG (chính trợ lý / hệ thống / kho dữ liệu, hoặc một tài liệu / chủ đề khác) là "standalone" dù có chữ "tóm tắt";
- "clarify": không xác định được đang nói về cái gì → question = "";
- "standalone": câu mới đã tự đủ nghĩa, không cần ngữ cảnh → question = câu mới.
Ví dụ:
Lượt 1: hỏi "Điểm chuẩn ngành Marketing năm 2024" | đối tượng: ngành Marketing. Câu mới: "so với năm ngoái thì sao?"
→ {"kind": "rewrite", "question": "So sánh điểm chuẩn ngành Marketing năm 2024 và năm 2023"}
Lượt 1: hỏi "Điểm chuẩn ngành Kiểm toán năm 2025". Câu mới: "chênh bao nhiêu so với năm trước?"
→ {"kind": "rewrite", "question": "So sánh điểm chuẩn ngành Kiểm toán năm 2025 và năm 2024"}
Lượt 1: hỏi "Điểm chuẩn ngành Kiểm toán năm 2024"; Lượt 2: hỏi "Điểm chuẩn ngành Marketing năm 2024". Câu mới: "ngành nào cao hơn?"
→ {"kind": "rewrite", "question": "So sánh điểm chuẩn ngành Kiểm toán và ngành Marketing năm 2024, ngành nào cao hơn?"}
Lượt 1: hỏi "Điểm chuẩn ngành Kiểm toán năm 2024"; Lượt 2: hỏi "Thầy Nguyễn Trung Tuấn dạy môn gì?". Câu mới: "quay lại ngành lúc nãy, chỉ tiêu bao nhiêu?"
→ {"kind": "rewrite", "question": "Chỉ tiêu ngành Kiểm toán năm 2024 là bao nhiêu?"}
Lượt 1: hỏi "Thầy Nguyễn Trung Tuấn là ai?"; Lượt 2: hỏi "Email của thầy Phạm Thảo". Câu mới: "học vị của thầy hỏi trước đó?"
→ {"kind": "rewrite", "question": "Học vị của thầy Nguyễn Trung Tuấn là gì?"}
Lượt 1: hỏi "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024"; Lượt 2: hỏi "Điểm chuẩn ngành Ngôn ngữ Anh năm 2025". Câu mới: "sao năm nay thấp hơn hẳn vậy?"
→ {"kind": "rewrite", "question": "So sánh điểm chuẩn ngành Ngôn ngữ Anh năm 2025 và năm 2024"}
Lượt 1: hỏi "Thầy Phạm Thảo là ai?"; Lượt 2: hỏi "Học phí khóa 68 là bao nhiêu?". Câu mới: "số điện thoại nhà riêng của thầy lúc nãy"
→ {"kind": "rewrite", "question": "Số điện thoại nhà riêng của thầy Phạm Thảo"}
Lượt 1: hỏi "Điều kiện xét học bổng khuyến khích học tập là gì?" | văn bản: QĐ 110/QĐ-ĐHKTQD. Câu mới: "tóm tắt lại giúp em"
→ {"kind": "about_previous_answer", "question": "Tóm tắt lại câu trả lời về điều kiện xét học bổng khuyến khích học tập"}
Lượt 1: hỏi "Học phí khóa 68 là bao nhiêu?". Câu mới: "Điểm chuẩn ngành Luật năm 2025 là bao nhiêu?"
→ {"kind": "standalone", "question": "Điểm chuẩn ngành Luật năm 2025 là bao nhiêu?"}
Lượt 1: hỏi "Quy định liêm chính học thuật" | văn bản: 1786/QĐ-ĐHKTQD. Câu mới: "còn quy chế công tác người học thì sao?"
→ {"kind": "standalone", "question": "Quy chế công tác người học quy định những gì?"}
Lượt 1: hỏi "Kho dữ liệu của bạn có những tài liệu nào?". Câu mới: "tóm tắt những gì bạn có thể trả lời"
→ {"kind": "standalone", "question": "Tóm tắt những gì trợ lý có thể trả lời"}
Lượt 1: hỏi "Học phí khóa 68 là bao nhiêu?". Câu mới: "thế còn cái kia?"
→ {"kind": "clarify", "question": ""}

{context}
Câu mới: "{question}"
JSON:"""


@dataclass
class Rewrite:
    kind: str = "standalone"
    question: str = ""
    ok: bool = False
    reason: str = ""
    ms: float = 0.0
    entities: list = field(default_factory=list)      # [(table, pk)] của câu viết lại (đã kiểm)
    doc: str = None                                    # số hiệu văn bản nêu trong câu viết lại (có trong lịch sử)


def parse(raw: str) -> dict:
    raw = (raw or "").strip()
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group(0) if m else raw)
    except (ValueError, AttributeError):
        return {}
    return d if isinstance(d, dict) else {}


def _years_allowed(texts, question: str, cfg: dict) -> set:
    ys = set()
    for t in texts:
        ys |= set(YEAR_RE.findall(t or ""))
    ql = (question or "").lower()
    shifts = [d for k, d in (cfg.get("relative_year") or {}).items() if k in ql]
    for y in list(ys):
        for d in shifts:
            ys.add(str(int(y) + int(d)))
    return ys


def _nm(s) -> str:
    return " ".join(str(s or "").lower().split())


def validate(rw_question: str, question: str, state: dict, cfg: dict, match_entities, allowed_entities: set,
             extra_texts=()) -> tuple:
    """(ok, lý do, [(table, pk)], doc). match_entities(text) -> iterable[(table, pk, name)]; allowed_entities:
    set[(table, pk, name)] — thực thể trong câu hỏi / lịch sử / tiêu điểm. Trùng tên (nhiều pk cùng tên) → chấp nhận theo
    tên, nhưng chỉ giữ pk ĐÃ có trong lịch sử."""
    rq = (rw_question or "").strip()
    if not rq:
        return False, "rỗng", [], None
    if len(rq) > 3 * len(question or "") + 160:
        return False, "quá dài", [], None
    recent = list((state or {}).get("recent") or [])
    texts = [question] + [str(t.get("rq") or t.get("q") or "") for t in recent] \
        + [str(t.get("a") or "") for t in recent] + [str(t.get("ent") or "") for t in recent] \
        + [str((state or {}).get("summary") or "")] + list(extra_texts)
    pool = " ".join(texts)
    bad_y = set(YEAR_RE.findall(rq)) - _years_allowed(texts, question, cfg)
    if bad_y:
        return False, f"năm lạ {sorted(bad_y)}", [], None
    bad_n = {n for n in NUM_RE.findall(rq) if n not in pool and n.replace(",", ".") not in pool}
    if bad_n:
        return False, f"số lạ {sorted(bad_n)}", [], None
    docs = DOC_RE.findall(rq)
    docs_hist = {str(t.get("doc") or "") for t in recent}
    for d in docs:
        if not any(d.lower() in h.lower() for h in docs_hist if h) and d.lower() not in pool.lower():
            return False, f"văn bản lạ {d}", [], None
    allowed_keys = {(t, str(pk)) for t, pk, _ in allowed_entities}
    allowed_names = {_nm(n) for _, _, n in allowed_entities if n}
    ents = [(t, str(pk), n) for t, pk, n in match_entities(rq)]
    bad_e = [(t, pk) for t, pk, n in ents if (t, pk) not in allowed_keys and _nm(n) not in allowed_names]
    if bad_e:
        return False, f"thực thể lạ {sorted(bad_e)[:3]}", [], None
    keep = [(t, pk) for t, pk, _ in ents if (t, pk) in allowed_keys]
    doc = None
    if docs:
        doc = next((h for h in docs_hist if h and docs[0].lower() in h.lower()), None)
    return True, "", sorted(set(keep)), doc


def rewrite(question: str, state: dict, cfg: dict, llm, match_entities, allowed_entities: set,
            profile_line: str = "", extra_texts=()) -> Rewrite:
    t0 = time.perf_counter()
    try:
        prompt = PROMPT.replace("{context}", build_context(state, cfg, profile_line)).replace("{question}", question)
        d = parse(llm(prompt))
    except Exception as e:                    # timeout / lỗi mạng → hành vi cũ
        return Rewrite(reason=f"lỗi LLM: {type(e).__name__}", ms=(time.perf_counter() - t0) * 1000)
    ms = (time.perf_counter() - t0) * 1000
    kind = d.get("kind") if d.get("kind") in KINDS else None
    q2 = str(d.get("question") or "").strip()
    if not kind:
        return Rewrite(reason="JSON không hợp lệ", ms=ms)
    if kind in ("standalone", "clarify"):
        return Rewrite(kind=kind, question=q2, ok=True, ms=ms)
    if kind == "rewrite" and " ".join(q2.lower().split()) == " ".join(question.lower().split()):
        return Rewrite(kind="standalone", question=question, ok=True, ms=ms)
    if kind == "about_previous_answer":
        if not (state or {}).get("last_answer"):
            return Rewrite(reason="không có câu trả lời trước", ms=ms)
        return Rewrite(kind=kind, question=q2 or question, ok=True, ms=ms)
    q2 = re.sub(r"\s*\([^()]*\d[.,]\d[^()]*\)", "", q2).strip()        # bỏ "(26.51)", "(cao nhất 35.6)" LLM chép vào
    ok, why, ents, doc = validate(q2, question, state, cfg, match_entities, allowed_entities, extra_texts)
    return Rewrite(kind=kind if ok else "standalone", question=q2 if ok else question, ok=ok, reason=why, ms=ms,
                   entities=ents, doc=doc)


SUMMARY_PROMPT = """Tóm tắt NGẮN (≤ 60 từ, tiếng Việt) hội thoại tư vấn dưới đây để làm ngữ cảnh: các chủ đề / ngành / giảng viên /
văn bản đã bàn theo thứ tự, và điều người hỏi tự nói về mình (nếu có). Không thêm số liệu. Trả JSON {"summary": "..."}.
{context}
JSON:"""


def summarize(state: dict, cfg: dict, llm) -> str:
    d = parse(llm(SUMMARY_PROMPT.replace("{context}", build_context({"recent": (state or {}).get("recent")}, cfg))))
    s = str(d.get("summary") or "").strip()
    return s[:400]
