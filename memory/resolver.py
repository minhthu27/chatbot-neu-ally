"""[M1] Nhận biết câu PHỤ THUỘC NGỮ CẢNH và viết lại thành câu ĐỘC LẬP bằng slot (0 LLM).

Không có từ khóa nghiệp vụ trong code: danh sách từ ở general_config.json khóa memory.followup, danh từ thực thể /
nhãn cột / giá trị phương thức lấy từ registry qua `env` (adapter do api8018 cung cấp).

Loại câu (kind):
  standalone — tự đứng được (đi pipeline như cũ)
  dependent  — phụ thuộc rõ: đại từ sau danh từ thực thể ("ngành đó", "thầy ấy"), tỉnh lược ("còn năm 2024 thì sao?",
               "2024?"), yêu cầu mở rộng ("kể thêm") — viết lại được bằng slot
  soft       — chỉ có thuộc tính, không có thực thể ("học phí bao nhiêu?") và vừa nói về 1 thực thể → gắn thực thể đó
  ambiguous  — có dấu hiệu phụ thuộc nhưng slot không đủ để viết lại chắc chắn (M1: đi pipeline như câu độc lập)
               [mem4] clarify="person": nhắc tới 1 người nhưng không xác định được ai (danh xưng trái, chưa có ai) → hỏi lại
[mem4 09/10] "Thế/Vậy" + slot ngắn là tỉnh lược; tỉnh lược không giải được thì thử tiếp các quy tắc sau; danh xưng số nhiều
("các thầy") không gắn 1 người; slot chủ đề văn bản (doc) cho câu nối tiếp sau lượt RAG.
"""
import re
import time
import unicodedata
from dataclasses import dataclass, field

YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")


def norm_aligned(s: str) -> str:
    """Bỏ dấu + chữ thường, GIỮ NGUYÊN độ dài (mỗi ký tự → 1 ký tự) để cắt lại câu gốc theo vị trí."""
    out = []
    for ch in s or "":
        d = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        d = d.replace("đ", "d").replace("Đ", "D").lower()
        out.append(d[:1] if d else " ")
    return "".join(out)


def _alt(words) -> str:
    ws = sorted({norm_aligned(w).strip() for w in words if isinstance(w, str) and w.strip()}, key=len, reverse=True)
    return "|".join(re.escape(w) for w in ws) if ws else r"(?!x)x"


@dataclass
class Resolution:
    kind: str = "standalone"
    question: str = ""                # câu dùng cho pipeline (đã viết lại nếu dependent/soft)
    mode: str = "none"                # none | slot
    focus: tuple = None               # (table, pk) thực thể phải giữ (lọc hit của matcher), hoặc None
    reason: str = ""
    slots_used: list = field(default_factory=list)
    clarify: str = None               # [mem4] "person" → hỏi lại "thầy/cô nào?" (0 LLM)
    doc: str = None                   # [mem4] số hiệu văn bản kế thừa → RAG lọc CHẶT theo văn bản này


def surface_signal(question: str, cfg: dict, env) -> bool:
    """Dấu hiệu bề mặt (KHÔNG cần matcher, < 1 ms) — dùng để quyết định có bỏ qua K2 với câu gốc hay không."""
    nq = norm_aligned(question)
    p = _patterns(cfg, env)
    return bool(_pron(p, question, nq) or p["expand"].search(nq) or _has_ellipsis(nq, cfg, env, p, ql=question.lower()))


def _entity_spans(nq, hits, env) -> list:
    """Vị trí tên thực thể (matcher khớp) + danh từ thực thể trong câu — không tính là "từ nội dung"."""
    out = []
    for h in hits or []:
        nm = norm_aligned(env.entity_name(h.table, h.pk)).strip()
        if nm:
            out += [m.span() for m in re.finditer(rf"\b{re.escape(nm)}\b", nq)]
        for w in env.entity_nouns(h.table):
            out += [m.span() for m in re.finditer(rf"\b{re.escape(norm_aligned(w).strip())}\b", nq)]
    return out


def _has_ellipsis(nq, cfg, env, p, hits=None, ql: str = None) -> bool:
    """Mở đầu "còn/thế còn…", câu CHỈ gồm slot, hoặc đuôi "thì sao…" khi câu ngắn (câu dài có đuôi đó vẫn là câu độc lập)."""
    if p["lead"].search(nq) or _is_pure_slot(nq, cfg, env, p):
        return True
    max_tail = int(((cfg or {}).get("followup") or {}).get("tail_max_content_words", 3))
    short = p["lead_short"].search(ql) if ql else None          # ql = câu gốc chữ thường CÓ DẤU
    if not (p["tail"].search(nq) or short):
        return False
    return len(_content_words(nq, p, _entity_spans(nq, hits, env) + ([short.span()] if short else []))) <= max_tail


def _pron(p: dict, question: str, nq: str):
    """[dinhtuyen-1] Như p["pronoun"].search(nq) nhưng bỏ qua khớp do VA CHẠM BỎ DẤU: nếu đoạn gốc người dùng có gõ dấu thì
    cả danh từ lẫn chỉ định phải đúng cách viết có dấu của cấu hình (kho 43 văn bản: 0 lần đúng nghĩa / 28 lần sai nghĩa nếu
    chỉ so dạng bỏ dấu, vd "có đỗ", "chỉ độ"). Đoạn không dấu: giữ hành vi cũ."""
    if not p.get("diacritic_guard", True) or len(question) != len(nq):
        return p["pronoun"].search(nq)
    for m in p["pronoun"].finditer(nq):
        ok = True
        for grp, key in ((1, "pron_noun_forms"), (2, "pron_dem_forms")):
            orig = unicodedata.normalize("NFC", question[m.start(grp):m.end(grp)].lower())
            if any(ord(c) > 127 for c in orig) and orig not in p[key]:
                ok = False
                break
        if ok:
            return m
    return None


_PCACHE = {}


def _patterns(cfg: dict, env) -> dict:
    fu = (cfg or {}).get("followup") or {}
    key = (repr(sorted(fu.items())), env.cache_key())
    if key in _PCACHE:
        return _PCACHE[key]
    nouns = set(fu.get("person_words") or []) | set(fu.get("generic_nouns") or [])
    for t in env.tables():
        nouns |= set(env.entity_nouns(t))
    dem = _alt(fu.get("demonstratives") or [])
    _nf = lambda ws: {unicodedata.normalize("NFC", w.strip().lower()) for w in ws if isinstance(w, str) and w.strip()}
    p = {
        # [dinhtuyen-1] cách viết CÓ DẤU hợp lệ của danh từ / chỉ định: người dùng đã gõ dấu thì phải khớp ("có đỗ" ≠ "cô đó")
        "pron_noun_forms": _nf(nouns),
        "pron_dem_forms": _nf(fu.get("demonstratives") or []),
        "diacritic_guard": (fu.get("diacritic_guard") is not False),
        "pronoun": re.compile(rf"\b({_alt(nouns)})\s+({dem})\b"),
        "expand": re.compile(rf"\b({_alt(fu.get('expand_phrases') or [])})\b"),
        "lead": re.compile(rf"^\s*({_alt(fu.get('ellipsis_leads') or [])})\b"),
        # [mem4] "thế"/"vậy" đứng đầu: chỉ là tỉnh lược khi phần còn lại NGẮN (≤ tail_max_content_words từ nội dung).
        # So trên chữ CÓ DẤU (bỏ dấu thì "vậy" = "vay" như "vay vốn", "thế" = "thẻ").
        "lead_short": re.compile(r"^\s*(" + "|".join(re.escape(w.strip().lower()) for w in
                                 sorted(fu.get("short_ellipsis_leads") or [], key=len, reverse=True) if w.strip())
                                 + r")(?!\w)") if fu.get("short_ellipsis_leads") else re.compile(r"(?!x)x"),
        # [p1p4] hạt cuối câu sau đuôi ("thì sao ạ", "thì sao nhỉ") — cấu hình followup.tail_particles
        "tail": re.compile(rf"\b({_alt(fu.get('ellipsis_tails') or [])})(?:\s+(?:{_alt(fu.get('tail_particles') or [])}))?"
                           rf"\s*[?.!]*\s*$"),
        "filler": re.compile(rf"\b({_alt(fu.get('question_fillers') or [])})\b"),
        "attr": re.compile(rf"\b({_alt(list(fu.get('attribute_keywords') or []) + list(fu.get('person_attribute_keywords') or []) + env.all_attribute_labels())})\b"),
        "attr_kw_entity": {norm_aligned(w).strip() for w in fu.get("attribute_keywords") or []},
        "attr_kw_person": {norm_aligned(w).strip() for w in fu.get("person_attribute_keywords") or []},
        "drop_noun": {norm_aligned(w).strip() for w in fu.get("pronoun_replace_whole") or []},
        "slotword": re.compile(rf"\b({_alt(fu.get('slot_words') or [])})\b"),
        "person_words": {norm_aligned(w).strip() for w in fu.get("person_words") or []},
        # so trên chữ CÓ DẤU (bỏ dấu thì "có" = "cô") — xem HANDOFF bẫy [B]
        "bare_person": re.compile(r"(?<!\w)(" + "|".join(re.escape(w.strip().lower()) for w in
                                  sorted(fu.get("bare_person_words") or [], key=len, reverse=True) if w.strip())
                                  + r")(?!\w)") if fu.get("bare_person_words") else re.compile(r"(?!x)x"),
        # [mem4] từ chỉ số nhiều đứng NGAY TRƯỚC danh xưng ("các thầy", "những cô") — chữ có dấu
        "plural": [w.strip().lower() for w in fu.get("plural_markers") or [] if isinstance(w, str) and w.strip()],
        "generic_nouns": {norm_aligned(w).strip() for w in fu.get("generic_nouns") or []},
    }
    if len(_PCACHE) > 50:
        _PCACHE.clear()
    _PCACHE[key] = p
    return p


_PAREN_RE = re.compile(r"\([^()]{1,12}\)")     # "(cntt)" do expand_abbreviations thêm vào


def _content_words(nq: str, p: dict, extra_spans=()) -> list:
    s = list(nq)
    for a, b in extra_spans:
        s[a:b] = " " * (b - a)
    s = _PAREN_RE.sub(" ", "".join(s))
    for rx in (p["lead"], p["tail"], p["slotword"], p["filler"]):
        s = rx.sub(" ", s)
    return re.findall(r"[a-z0-9]+", s)


def _attr_fits(attr_n: str, table, env, p) -> bool:
    """Thuộc tính hợp loại thực thể: nhãn cột của chính bảng đó, hoặc từ khóa thuộc tính đúng loại (người / thực thể)."""
    if attr_n in {norm_aligned(x).strip() for x in env.attribute_labels(table)}:
        return True
    return attr_n in (p["attr_kw_person"] if env.is_person_table(table) else p["attr_kw_entity"])


def _method_spans(nq: str, env, table, p=None) -> list:
    vals = env.method_values(table) if table else []
    out = []
    blocked = [m.span() for m in p["attr"].finditer(nq)] if p else []
    for v in sorted(vals, key=len, reverse=True):
        nv = norm_aligned(v).strip()
        for m in re.finditer(rf"\b{re.escape(nv)}\b", nq):
            if not any(a <= m.start() < b for a, b, _ in out) and \
                    not any(a <= m.start() < b for a, b in blocked):
                out.append((m.start(), m.end(), v))
    return out


def _is_pure_slot(nq: str, cfg, env, p) -> bool:
    """Câu chỉ gồm năm / giá trị phương thức (+ từ đệm), vd "2024?", "năm 2023?", "XTKH1 thì sao"."""
    spans = [(m.start(), m.end()) for m in YEAR_RE.finditer(nq)]
    for t in env.tables():
        spans += [(a, b) for a, b, _ in _method_spans(nq, env, t, p)]
    if not spans:
        return False
    return not _content_words(nq, p, spans)


def _person_conflict(word_n: str, focus: dict, cfg) -> bool:
    """Danh xưng trái với danh xưng đang dùng cho thực thể (thầy ↔ cô…) -> có thể là người khác."""
    fn = norm_aligned(focus.get("noun") or "").strip()
    for pair in ((cfg or {}).get("followup") or {}).get("person_word_conflicts") or []:
        ns = {norm_aligned(x).strip() for x in pair}
        if word_n in ns and fn in ns and word_n != fn:
            return True
    return False


def _label(focus: dict, env) -> str:
    noun = focus.get("noun") or ""
    return f"{noun} {focus['name']}".strip()


def _find_norm(hay: str, needle: str):
    nh, nn = norm_aligned(hay), norm_aligned(needle).strip()
    if not nn:
        return None
    m = re.search(rf"\b{re.escape(nn)}\b", nh)
    return (m.start(), m.end()) if m else None


def _is_plural_person(question_lower: str, start: int, p: dict) -> bool:
    """[mem4] Danh xưng ở vị trí start có từ chỉ số nhiều ngay trước ("các thầy", "những cô") hoặc là "thầy cô"."""
    before = question_lower[:start].rstrip()
    if any(before.endswith(w) and (len(before) == len(w) or not before[-len(w) - 1].isalnum()) for w in p["plural"]):
        return True
    return bool(re.match(r"\s*(thầy|cô)\b", question_lower[start:]) and
                re.match(r"(thầy\s+cô|cô\s+thầy)\b", question_lower[start:]))


def _doc_followup(question: str, nq: str, hits, state: dict, env, cfg: dict, p: dict):
    """[mem4] Câu nối tiếp sau 1 lượt RAG có văn bản chủ đạo → kế thừa văn bản đó (RAG lọc CHẶT theo số hiệu).
    Chỉ khi: lượt trước là RAG có văn bản chủ đạo (state.last_kind == "doc"), câu KHÔNG có thực thể bảng, có dạng nối tiếp
    (còn / thế còn… / … thì sao / kể thêm / "quy định đó"), không nhắc tới người, và KHÔNG nêu văn bản khác."""
    doc = (state or {}).get("doc")
    if not doc or (state or {}).get("last_kind") != "doc" or hits:
        return None
    if not (((cfg or {}).get("doc_topic") or {}).get("enabled", True)):
        return None
    pm = _pron(p, question, nq)
    if pm and pm.group(1) in p["person_words"]:
        return None                                # "thầy ấy…" → quy tắc người
    if p["bare_person"].search(question.lower()):
        return None
    form = (p["lead"].search(nq) or p["tail"].search(nq) or p["expand"].search(nq)
            or (pm and pm.group(1) in p["generic_nouns"]) or _has_ellipsis(nq, cfg, env, p, hits, question.lower())
            or _is_pure_slot(nq, cfg, env, p))
    if not form or env.doc_other_mentioned(question, doc["so_hieu"]):
        return None
    label = " ".join(x for x in (doc.get("loai"), doc["so_hieu"]) if x)
    rq = f"{question.rstrip()} (theo {label})"
    return Resolution("dependent", rq, "slot", None, "chủ đề văn bản", ["doc"], doc=doc["so_hieu"])


_PLURAL = {"hai", "2", "ba", "3", "cac", "nhung", "may", "bon", "4"}     # đã bỏ dấu (norm_aligned)


def _topic_followup(question: str, nq: str, hits, state: dict, env, cfg: dict, p: dict):
    """[gioithieu2] Câu nối tiếp sau 1 lượt RAG có TÀI LIỆU CHỦ ĐẠO KHÔNG CÓ SỐ HIỆU (state.last_kind == "topic", vd
    "Giới thiệu khoa Công nghệ thông tin"): câu dùng danh từ LOẠI trơn ("giới thiệu về khoa", "khoa có những ngành nào")
    mà danh từ đó có trong TÊN tài liệu -> thay danh từ bằng phần tên tài liệu từ danh từ đó ("khoa Công nghệ thông tin").
    Viết lại MỀM (không lọc RAG theo tài liệu). Không áp khi: câu có thực thể bảng; danh từ đứng sau từ số nhiều/định lượng
    ("các khoa", "bao nhiêu khoa"); sau danh từ là "nào/khác" hoặc tên riêng viết hoa ("Khoa Bảo hiểm")."""
    tp = (state or {}).get("topic")
    # chủ đề còn hiệu lực: lượt trước là RAG về tài liệu đó, HOẶC lượt trước đã dùng/nêu chủ đề (vd "Trưởng khoa là ai?" trả
    # 1 người — focus thành người nhưng câu sau "website của khoa đó" vẫn nói về khoa) [gioithieu3]
    active = (state or {}).get("last_kind") == "topic" or (
        tp and (state or {}).get("topic_turn") is not None and (state or {}).get("topic_turn") == (state or {}).get("turn"))
    # hit CHỈ qua chức vụ / bí danh chức vụ ("trưởng khoa", "ban lãnh đạo khoa", "hiệu trưởng") không nêu đơn vị nào -> vẫn
    # là câu nối tiếp về đơn vị đang nói
    if not tp or not active or any(
            not str(getattr(h, "ten_khop", "")).startswith(("[chức vụ", "[alias]")) for h in hits or []):
        return None
    ucfg = ((cfg or {}).get("doc_topic") or {}).get("untitled") or {}
    if not ucfg.get("enabled", True):
        return None
    title = str(tp.get("title") or "").strip()
    tn = norm_aligned(title)
    nouns = set(p["generic_nouns"])
    for t in env.tables():
        nouns |= {norm_aligned(x).strip() for x in env.entity_nouns(t)}
    # [p1p4] danh từ đơn vị (phòng / viện / trung tâm) chỉ dùng trong quy tắc chủ đề; cụm thuộc tính đơn vị ("văn phòng",
    # "phòng làm việc") không phải danh từ đơn vị
    unit_nouns = {norm_aligned(x).strip() for x in ucfg.get("unit_nouns") or []} if ucfg.get("unit_followup") else set()
    nouns |= unit_nouns
    unit_forms = ({unicodedata.normalize("NFC", w.strip().lower()) for w in ucfg.get("unit_nouns") or [] if isinstance(w, str)}
                  if unit_nouns else set())
    attr_spans = ([m.span() for m in re.finditer(rf"\b({_alt(ucfg.get('unit_attribute_phrases') or [])})\b", nq)]
                  if ucfg.get("unit_followup") else [])
    # [gioithieu3] câu ĐÃ nêu một đơn vị (tên đơn vị có trong dữ liệu, hoặc danh từ loại + tên viết hoa: "Còn khoa Thống kê
    # thì…") -> nói về đơn vị đó, KHÔNG kế thừa
    nq_s = " " + re.sub(r"[^\w\s]", " ", nq) + " "
    nq_s = re.sub(r"\s+", " ", nq_s)
    if any(" " + u + " " in nq_s for u in (env.unit_names() if hasattr(env, "unit_names") else [])):
        return None
    for n in nouns:
        for m in re.finditer(rf"\b{re.escape(n)}\b", nq):
            nxt = question[m.end():].split()
            if nxt and nxt[0][:1].isupper() and m.start() > 0:
                return None
    blocked_prev = {norm_aligned(w).strip() for w in ucfg.get("plural_prev") or []} | _PLURAL
    blocked_next = {norm_aligned(w).strip() for w in ucfg.get("blocked_next") or []}
    # [p1p4] sau danh từ đơn vị chỉ được là từ khung câu ("phòng đó ở đâu", "trưởng phòng là ai"), không phải phần tên viết
    # thường ("trưởng phòng đào tạo" -> không thay)
    unit_next = ({norm_aligned(w).strip() for w in ((cfg or {}).get("followup") or {}).get("question_fillers") or []}
                 | {norm_aligned(w).strip() for w in ucfg.get("unit_noun_next") or []})
    dem = re.compile(rf"\s+({_alt(((cfg or {}).get('followup') or {}).get('demonstratives') or [])})\b")
    # "ở đó / tại đó …" (không có danh từ loại) -> "ở <tên đơn vị trong tên tài liệu>" [gioithieu3]
    place = [unicodedata.normalize("NFC", w).lower() for w in ucfg.get("place_deixis") or [] if isinstance(w, str)]
    q_low = unicodedata.normalize("NFC", question).lower()
    for ph in sorted(place, key=len, reverse=True):
        k = q_low.find(ph)
        if k >= 0 and not re.search(r"\w", q_low[k + len(ph):k + len(ph) + 1] or " "):
            first = min((mm.start() for n in nouns for mm in [re.search(rf"\b{re.escape(n)}\b", tn)] if mm), default=None)
            if first is None:
                break
            prep = question[k:k + len(ph)].split()[0]
            rq = question[:k] + f"{prep} {title[first:].strip()}" + question[k + len(ph):]
            return Resolution("dependent", rq, "slot", None, "chủ đề tài liệu (không số hiệu)", ["topic"])
    for n in sorted((x for x in nouns if x), key=len, reverse=True):
        tm = re.search(rf"\b{re.escape(n)}\b", tn)
        if not tm:
            continue
        for m in re.finditer(rf"\b{re.escape(n)}\b", nq):
            if any(a <= m.start() < b for a, b in attr_spans):
                continue
            # [dinhtuyen-1] đã gõ dấu thì dấu phải khớp: "hiệu TRƯỞNG" không phải danh từ "trường"
            word_o = unicodedata.normalize("NFC", question[m.start():m.end()].lower())
            if (p["diacritic_guard"] and any(ord(ch) > 127 for ch in word_o)
                    and word_o not in p["pron_noun_forms"] and word_o not in unit_forms):
                continue
            before = nq[:m.start()].split()
            if before and before[-1] in blocked_prev:
                continue
            end = m.end()
            dm = dem.match(nq, end)
            if dm:
                end = dm.end()                     # "khoa đó/này" -> thay cả cụm (không để "… Khoa Khoa học cơ sở đó")
            rest_n = nq[end:].split()
            rest_o = question[end:].split()
            if rest_n and (re.sub(r"\W", "", rest_n[0]) in blocked_next
                           or (rest_o and rest_o[0][:1].isupper())):
                continue
            nxt_w = next((re.sub(r"\W", "", x) for x in rest_n if re.sub(r"\W", "", x)), "")    # bỏ qua dấu câu
            if n in unit_nouns and nxt_w and nxt_w not in unit_next:
                # "viện trưởng / phó viện trưởng là ai": chức danh = danh từ đơn vị + hậu tố (cấu hình unit_role_suffixes)
                # -> giữ chức danh, thêm tên đơn vị sau nó ("viện trưởng Viện X là ai")
                suf = [unicodedata.normalize("NFC", w).lower() for w in ucfg.get("unit_role_suffixes") or []]
                if (rest_o and unicodedata.normalize("NFC", rest_o[0]).lower() in suf and len(rest_n) >= 1
                        and not re.search(rf"\b{re.escape(n)}\b", nq[end + 1:])):   # còn "của viện"/"viện đó" phía sau
                    k2 = end + len(question[end:]) - len(question[end:].lstrip()) + len(rest_o[0])
                    rq = question[:k2] + " " + title[tm.start():].strip() + question[k2:]
                    return Resolution("dependent", rq, "slot", None, "chủ đề tài liệu (không số hiệu)", ["topic"])
                continue
            rq = question[:m.start()] + title[tm.start():].strip() + question[end:]
            return Resolution("dependent", rq, "slot", None, "chủ đề tài liệu (không số hiệu)", ["topic"])
    return _unit_attribute_followup(question, nq, state, env, ucfg, p, nouns, attr_spans, title, tn)


def _unit_attribute_followup(question, nq, state, env, ucfg, p, nouns, attr_spans, title, tn):
    """[p1p4] Câu CHỈ hỏi thuộc tính của đơn vị, không có danh từ đơn vị ("văn phòng ở đâu", "phòng làm việc ở đâu", "website
    là gì") khi đang nói về một đơn vị -> chèn "của <đơn vị>" sau cụm thuộc tính. Chỉ khi ngoài cụm thuộc tính / từ khung câu
    không còn từ nội dung nào ("thư viện ở đâu" vẫn là câu độc lập). Vừa trả lời về 1 NGƯỜI thì thuộc tính kiểu người (email,
    số điện thoại) để quy tắc người xử lý."""
    if not attr_spans:
        return None
    a, b = attr_spans[0]
    f = (state or {}).get("focus")
    if (f and (state or {}).get("last_kind") == "entity" and env.is_person_table(f["table"])
            and nq[a:b] in p["attr_kw_person"]):
        return None
    frame = [m.span() for m in re.finditer(rf"\b({_alt(ucfg.get('unit_frame_words') or [])})\b", nq)]
    if _content_words(nq, p, attr_spans + frame):
        return None
    first = min((mm.start() for n in nouns for mm in [re.search(rf"\b{re.escape(n)}\b", tn)] if mm), default=None)
    if first is None:
        return None
    rq = question[:b] + f" của {title[first:].strip()}" + question[b:]
    return Resolution("dependent", rq, "slot", None, "thuộc tính đơn vị đang nói", ["topic"])


def resolve(question: str, hits: list, state: dict, env, cfg: dict, now: float = None) -> Resolution:
    """[gioithieu3] "năm đó / năm ấy" (cụm cấu hình followup.year_deixis, so CÓ DẤU — "năm nay", "năm kia" khác nghĩa) ->
    năm DUY NHẤT của câu trước, rồi giải phần còn lại như thường ("Ngành đó năm đó chỉ tiêu bao nhiêu?" -> "Ngành X năm
    2023 chỉ tiêu bao nhiêu?"; "Điểm chuẩn năm đó?" -> câu mềm gắn thực thể đang nói)."""
    q2 = _fill_year_deixis(question, state, cfg)
    if q2 == question:
        return _resolve_core(question, hits, state, env, cfg, now)
    r = _resolve_core(q2, hits, state, env, cfg, now)
    if r.kind in ("standalone", "ambiguous") and not r.clarify:
        focus = (state or {}).get("focus")
        window = float(((cfg or {}).get("soft_followup_window_s")) or 600)
        now_ = time.time() if now is None else now
        if (focus and not hits and not re.search(r"\bnao\b", norm_aligned(q2))
                and now_ - float(focus.get("ts") or 0) <= window):
            rq = re.sub(r"\s*([?.!]*)\s*$", lambda mm: f" của {_label(focus, env)}{mm.group(1)}", q2, count=1)
            return Resolution("dependent", rq, "slot", (focus["table"], focus["pk"]), "năm của câu trước", ["year", "focus"])
        return Resolution("dependent", q2, "slot", None, "năm của câu trước", ["year"])
    if "year" not in (r.slots_used or []):
        r.slots_used = list(r.slots_used or []) + ["year"]
    return r


def _fill_year_deixis(question: str, state: dict, cfg: dict) -> str:
    forms = [unicodedata.normalize("NFC", w).lower().strip()
             for w in (((cfg or {}).get("followup") or {}).get("year_deixis") or []) if isinstance(w, str) and w.strip()]
    if not forms:
        return question
    years = list(dict.fromkeys(YEAR_RE.findall(norm_aligned((state or {}).get("last_resolved") or ""))))
    if len(years) != 1:
        return question
    q = unicodedata.normalize("NFC", question)
    pat = re.compile(r"(?<!\w)(" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + r")(?!\w)", re.I)
    return pat.sub(f"năm {years[0]}", q)


_UNIT_DEICTIC_RE = re.compile(r"\b(?:phong|khoa|vien|trung tam|truong|ban|bo mon|don vi)\s+(?:do|nay|ay|kia)\b")


def _role_unit_followup(question: str, nq: str, hits, state: dict, env, cfg: dict, p: dict):
    """[adtq] Câu nối tiếp sau lượt trả lời MỘT NGƯỜI tìm qua CHỨC VỤ (câu trước có chức vụ, vd "ai là giám đốc trung tâm X"):
    - đổi chức vụ, giữ đơn vị: "còn phó giám đốc thì sao", "phó trưởng phòng đó là ai" -> "<chức vụ mới> <đơn vị của người
      vừa trả lời> là ai" (đơn vị lấy từ DỮ LIỆU của người đó, không từ cụm rút gọn người dùng gõ);
    - đổi đơn vị, giữ chức vụ: "còn Luật", "còn khoa Luật" -> "<chức vụ cũ> <loại đơn vị cũ + X> là ai" — chỉ khi cụm đó là
      TÊN ĐƠN VỊ có trong dữ liệu.
    Câu nêu tên người / không có dạng nối tiếp -> None (các quy tắc khác xét). Cờ memory.followup.role_unit_followup."""
    if ((cfg or {}).get("followup") or {}).get("role_unit_followup", True) is False:
        return None
    focus, last = (state or {}).get("focus"), (state or {}).get("last_resolved") or ""
    if not focus or not last or not env.is_person_table(focus["table"]):
        return None
    if not hasattr(env, "role_names") or not hasattr(env, "person_unit"):
        return None
    if any(env.is_person_table(h.table) and not str(getattr(h, "ten_khop", "")).startswith("[") for h in hits or []):
        return None                                   # câu nêu tên người -> không phải đổi chức vụ / đơn vị
    roles = env.role_names()

    def find_role(s):
        for r in roles:
            m = re.search(rf"(?<!\w){re.escape(r)}(?!\w)", s)
            if m:
                return r, m.span()
        return None, None

    nl = norm_aligned(last)
    old_role, old_sp = find_role(nl)
    unit = env.person_unit(focus["table"], focus["pk"])
    if not old_role or not unit:
        return None
    lead = p["lead"].search(nq)
    units = env.unit_names()
    if any(re.search(rf"(?<!\w){re.escape(u)}(?!\w)", nq) for u in units):
        return None                                   # câu đã nêu trọn tên đơn vị -> matcher tự xử lý
    new_role, nsp = find_role(nq)
    if new_role and new_role != old_role and (lead or _UNIT_DEICTIC_RE.search(nq)):
        rq = f"{_join_role_unit(question[nsp[0]:nsp[1]], unit)} là ai"
        return Resolution("dependent", rq, "slot", None, "đổi chức vụ, giữ đơn vị", ["focus"])
    if lead and not new_role:
        rest = nq[lead.end():]
        tm = p["tail"].search(rest)
        if tm:
            rest = rest[:tm.start()]
        x = " ".join(w for w in re.sub(r"[^\w\s]", " ", rest).split()
                     if w not in {"a", "nhi", "nhe", "the", "vay", "thi", "sao", "nua"})
        if not x or len(x.split()) > 6:
            return None
        uw = table_norm_words(unit)
        for cand in (x, " ".join(uw[:1] + [x]), " ".join(uw[:2] + [x])):
            if cand in units and cand != " ".join(uw):
                rq = (f"{_join_role_unit(last[old_sp[0]:old_sp[1]], env.unit_display(cand) if hasattr(env, 'unit_display') else cand)}"
                      " là ai")
                return Resolution("dependent", rq, "slot", None, "đổi đơn vị, giữ chức vụ", ["focus"])
    return None


def _unit_swap_followup(question: str, nq: str, hits, state: dict, env, cfg: dict, p: dict):
    """[adtq] "còn <đơn vị khác>" sau câu hỏi về MỘT đơn vị ("khoa toán kinh tế ở phòng nào" -> "còn khoa công nghệ thông
    tin"): thay tên đơn vị trong câu trước (giữ ý hỏi). Chỉ khi cả hai là TÊN ĐƠN VỊ có trong dữ liệu (cột nhóm). Cờ
    memory.followup.unit_swap_followup."""
    if ((cfg or {}).get("followup") or {}).get("unit_swap_followup", True) is False:
        return None
    last = (state or {}).get("last_resolved") or ""
    lead = p["lead"].search(nq)
    if not last or not lead or not hasattr(env, "unit_names"):
        return None
    units = env.unit_names()
    nl = " ".join(table_norm_words(last))
    old = next((u for u in units if re.search(rf"(?<!\w){re.escape(u)}(?!\w)", nl)), None)
    if not old:
        return None
    rest = nq[lead.end():]
    tm = p["tail"].search(rest)
    if tm:
        rest = rest[:tm.start()]
    x = " ".join(w for w in re.sub(r"[^\w\s]", " ", rest).split()
                 if w not in {"a", "nhi", "nhe", "the", "vay", "thi", "sao", "nua"})
    if not x or len(x.split()) > 8:
        return None
    ow = old.split()
    new = next((c for c in (x, " ".join(ow[:1] + [x]), " ".join(ow[:2] + [x])) if c in units and c != old), None)
    if not new:
        return None
    # vị trí tên đơn vị cũ trong câu gốc (norm_aligned giữ độ dài -> cắt đúng trên câu có dấu)
    nla = norm_aligned(last)
    m = re.search(r"\s+".join(re.escape(w) for w in ow), nla)
    if not m:
        return None
    disp = env.unit_display(new) if hasattr(env, "unit_display") else new
    rq = last[:m.start()] + disp + last[m.end():]
    return Resolution("dependent", rq, "slot", None, "đổi đơn vị, giữ ý hỏi", ["topic"])


def _join_role_unit(role: str, unit: str) -> str:
    """"trưởng khoa" + "Khoa Luật" -> "trưởng khoa Luật" (chức vụ đã kết thúc bằng loại đơn vị thì không lặp)."""
    rw, uw = table_norm_words(role), unit.split()
    if rw and uw and table_norm_words(uw[0]) == rw[-1:]:
        return f"{role} {' '.join(uw[1:])}"
    if rw and len(uw) > 1 and table_norm_words(" ".join(uw[:2])) == rw[-2:]:
        return f"{role} {' '.join(uw[2:])}"
    return f"{role} {unit}"


def table_norm_words(s: str) -> list:
    return re.sub(r"[^\w\s]", " ", norm_aligned(s)).split()


def _resolve_core(question: str, hits: list, state: dict, env, cfg: dict, now: float = None) -> Resolution:
    now = time.time() if now is None else now
    p = _patterns(cfg, env)
    nq = norm_aligned(question)
    focus = (state or {}).get("focus")
    last = (state or {}).get("last_resolved") or ""
    res = Resolution(question=question)

    # 0) [mem4] câu nối tiếp sau lượt RAG có văn bản chủ đạo → kế thừa văn bản
    r = _doc_followup(question, nq, hits, state, env, cfg, p) or _topic_followup(question, nq, hits, state, env, cfg, p)
    if r:
        return r
    r = (_role_unit_followup(question, nq, hits, state, env, cfg, p)      # [adtq] đổi chức vụ / đơn vị sau câu về 1 người
         or _unit_swap_followup(question, nq, hits, state, env, cfg, p))  # [adtq] "còn <đơn vị khác>" giữ ý hỏi
    if r:
        return r

    # 1) Đại từ sau danh từ: "ngành đó", "thầy ấy", "người này"
    m = _pron(p, question, nq)
    if m:
        noun_n = m.group(1)
        # [mem4] nhắc tới 1 người mà không xác định được là ai → hỏi lại; câu ĐÃ nêu tên người (matcher khớp bảng người)
        # thì đại từ trỏ tới người đó → đi pipeline như cũ (vd "địa chỉ của Bùi Cẩm Vân … người nhà của cô ấy" → từ chối PII)
        person_hit = any(env.is_person_table(h.table) for h in hits or [])
        who = "person" if noun_n in p["person_words"] and not person_hit else None
        if who is None and not hits and noun_n not in p["person_words"]:
            who = "entity"                 # [cq1-fix] "ngành đó" mà câu không nêu ngành nào → hỏi lại (không chạy agent cả bảng)
        before = nq[:m.start()].split()
        if before and before[-1] in _PLURAL:
            # [cq1-fix] "hai / các ngành đó" ≠ 1 thực thể đang nói → KHÔNG gán focus (trước: "So sánh hai ngành Kiểm toán").
            # Người đăng nhập: Tầng 1 LLM (cổng plural_ref) chọn đúng các thực thể từ lịch sử; không được → hỏi lại.
            return Resolution("ambiguous", question, reason="đại từ số nhiều", clarify="entity" if who != "person" else who)
        if not focus:
            return Resolution("ambiguous", question, reason="đại từ nhưng chưa có thực thể trước đó", clarify=who)
        ok_nouns = {norm_aligned(x).strip() for x in env.entity_nouns(focus["table"])}
        if env.is_person_table(focus["table"]):
            ok_nouns |= p["person_words"]
        if noun_n not in ok_nouns:
            return Resolution("ambiguous", question, reason=f"'{noun_n}' không chỉ loại thực thể đang nói", clarify=who)
        if _person_conflict(noun_n, focus, cfg):
            return Resolution("ambiguous", question, reason=f"danh xưng '{noun_n}' khác với câu trước", clarify=who)
        a, b = m.span()
        noun_orig = question[a:a + len(noun_n)]
        repl = focus["name"] if noun_n in p["drop_noun"] else f"{noun_orig} {focus['name']}"
        rq = question[:a] + repl + question[b:]
        return Resolution("dependent", rq, "slot", (focus["table"], focus["pk"]), "đại từ", ["focus"])

    # 2) Yêu cầu mở rộng: "kể thêm đi", "chi tiết hơn"
    m = p["expand"].search(nq)
    if m and len(_content_words(nq, p, [m.span()])) <= 1:
        if not focus:
            return Resolution("ambiguous", question, reason="mở rộng nhưng chưa có thực thể")
        phrase = question[m.start():m.end()]
        return Resolution("dependent", f"{phrase} về {_label(focus, env)}", "slot",
                          (focus["table"], focus["pk"]), "mở rộng", ["focus"])

    ell_amb = None
    if _has_ellipsis(nq, cfg, env, p, hits, question.lower()):
        r = _resolve_ellipsis(question, nq, hits, focus, last, env, cfg, p)
        sm = p["lead_short"].search(question.lower())
        if r.kind == "ambiguous" and sm:      # [mem4] "Thế năm 2023?": bỏ qua từ mở đầu ngắn rồi giải lại
            r2 = _resolve_ellipsis(question, nq, hits, focus, last, env, cfg, p, [sm.span()])
            r = r2 if r2.kind != "ambiguous" else r
        if r.kind != "ambiguous":
            return r
        ell_amb = r            # [mem4] tỉnh lược không giải được → thử tiếp các quy tắc sau (vd "Còn học vị của thầy?")

    # 3b) Danh xưng TRẦN không kèm tên ("thầy bao nhiêu tuổi", "kinh nghiệm làm việc của thầy") khi đang nói về 1 người
    window = float(((cfg or {}).get("soft_followup_window_s")) or 600)
    if (not hits and focus and env.is_person_table(focus["table"])
            and now - float(focus.get("ts") or 0) <= window):
        bm = p["bare_person"].search(question.lower())
        if bm and _is_plural_person(question.lower(), bm.start(), p):
            bm = None                      # [mem4] "các thầy", "thầy cô" → nói chung, không phải 1 người
        if bm:
            word_n = norm_aligned(bm.group(1)).strip()
            if _person_conflict(word_n, focus, cfg):
                return Resolution("ambiguous", question, reason=f"danh xưng '{bm.group(1)}' khác với câu trước",
                                  clarify="person")
            spans = [bm.span()] + [m.span() for m in p["attr"].finditer(nq)]
            mx = int(((cfg or {}).get("followup") or {}).get("bare_person_max_content_words", 4))
            if len(_content_words(nq, p, spans)) <= mx:
                a, b = bm.span()
                rq = question[:a] + f"{question[a:b]} {focus['name']}" + question[b:]
                return Resolution("dependent", rq, "slot", (focus["table"], focus["pk"]), "danh xưng không kèm tên",
                                  ["focus"])

    # 4) Câu mềm: chỉ có thuộc tính (+ từ đệm), không thực thể, vừa nói về 1 thực thể
    am = p["attr"].search(nq)
    ok_left = set(p["person_words"]) | ({norm_aligned(x).strip() for x in env.entity_nouns(focus["table"])}
                                        if focus else set())
    if (not hits and focus and am and _attr_fits(am.group(1), focus["table"], env, p)
            and now - float(focus.get("ts") or 0) <= window
            and all(w in ok_left for w in _content_words(
                nq, p, [am.span()] + [m.span() for m in YEAR_RE.finditer(nq)]
                + [(x, y) for x, y, _ in _method_spans(nq, env, focus["table"], p)]))):
        a, b = am.span()
        nm = re.search(rf"\b({_alt(ok_left)})\b", nq[b:]) if ok_left else None
        if nm and _person_conflict(nm.group(1), focus, cfg):
            return Resolution("ambiguous", question, reason=f"danh xưng '{nm.group(1)}' khác với câu trước")
        if nm:            # "email của thầy" -> thay "thầy" bằng nhãn đầy đủ (không nhân đôi)
            x, y = b + nm.start(), b + nm.end()
            rq = question[:x] + _label(focus, env) + question[y:]
        else:
            rq = question[:b] + f" của {_label(focus, env)}" + question[b:]
        used = ["focus"]
        # mang theo NĂM của câu trước (đúng 1 năm) nếu câu này không nêu năm: "chỉ tiêu bao nhiêu?" sau "… năm 2024"
        old_years = YEAR_RE.findall(norm_aligned(last))
        is_col = am.group(1) in {norm_aligned(x).strip() for x in env.attribute_labels(focus["table"])}
        if (is_col and not YEAR_RE.search(nq) and len(set(old_years)) == 1
                and env.has_year_column(focus["table"])):
            rq = re.sub(r"\s*([?.!]*)\s*$", lambda mm: f" năm {old_years[0]}{mm.group(1)}", rq, count=1)
            used.append("year")
        return Resolution("soft", rq, "slot", (focus["table"], focus["pk"]), "chỉ có thuộc tính", used)
    return ell_amb or res


def _resolve_ellipsis(question, nq, hits, focus, last, env, cfg, p, skip_spans=()) -> Resolution:
    if not last:
        return Resolution("ambiguous", question, reason="tỉnh lược nhưng không có câu trước")
    table = focus["table"] if focus else None
    rq, used, spans = last, [], list(skip_spans)
    # chỉ giữ thực thể cũ khi câu trước THẬT SỰ nói về nó (vd "Ngành nào cao nhất năm 2024?" -> "còn năm 2025?" là câu
    # cả bảng, KHÔNG được ép thực thể còn sót từ lượt trước nữa — lỗi người dùng gặp 07/10)
    new_focus = (focus["table"], focus["pk"]) if focus and _find_norm(last, focus["name"]) else None

    # thực thể mới cùng bảng ("còn ngành Marketing?") → thay tên trong câu trước
    ent_hits = [h for h in hits or [] if h.table == table] if table else []
    if hits and not ent_hits:
        return Resolution("ambiguous", question, reason="thực thể khác loại với câu trước")
    if ent_hits:
        # [adtq] nhiều mã cùng MỘT tên ("Kế toán" 7340301 và TT1) = 1 thực thể đang hỏi (thay tên trong câu trước là đủ)
        same_name = ((cfg or {}).get("followup") or {}).get("same_name_one_entity", True) is not False and len(
            {re.sub(r"\*+|\([^)]*\)", " ", norm_aligned(env.entity_name(h.table, h.pk) or "")).split().__str__()
             for h in ent_hits}) == 1
        if (len({h.pk for h in ent_hits}) != 1 and not same_name) or not focus:
            return Resolution("ambiguous", question, reason="nhiều thực thể")
        h = ent_hits[0]
        new_name = env.entity_name(h.table, h.pk)
        sp = _find_norm(rq, focus["name"])
        if not sp and (cfg or {}).get("followup", {}).get("ellipsis_surface_name"):
            # [p1p4] tên trong dữ liệu kèm dấu "*" / phần trong ngoặc ("An toàn thông tin*") -> so phần tên chính
            sp = _find_norm(rq, re.sub(r"\*+|\([^)]*\)", " ", focus["name"] or "").strip())
        if not sp or not new_name:
            return Resolution("ambiguous", question, reason="câu trước không chứa tên thực thể")
        ns = _find_norm(question, new_name)
        if not ns and (cfg or {}).get("followup", {}).get("ellipsis_surface_name"):
            # [p1p4] tên trong dữ liệu có phần phụ ("Công nghệ Marketing/ngành Marketing", "… (Actuary)") -> dùng đúng cụm
            # người dùng gõ (matcher khớp) để thay tên và để không bị coi là "từ không hiểu"
            ns = _find_norm(question, str(getattr(h, "ten_khop", "") or ""))
            if ns:
                # danh từ loại ngay trước cụm ("chương trình Actuary") đi kèm khi câu trước chưa có danh từ loại trước tên cũ
                # (tên 1 từ cần danh từ loại để matcher nhận)
                nouns_t = sorted((norm_aligned(w).strip() for w in env.entity_nouns(table)), key=len, reverse=True)
                pre_q, pre_l = nq[:ns[0]].rstrip(), norm_aligned(rq[:sp[0]]).rstrip()
                nw = next((w for w in nouns_t if w and re.search(rf"\b{re.escape(w)}$", pre_q)), None)
                if nw and not any(w and re.search(rf"\b{re.escape(w)}$", pre_l) for w in nouns_t):
                    ns = (len(pre_q) - len(nw), ns[1])
                new_name = question[ns[0]:ns[1]]
        rq = rq[:sp[0]] + new_name + rq[sp[1]:]
        new_focus = (h.table, h.pk)
        used.append("focus")
        spans += [ns] if ns else []
        for w in env.entity_nouns(table):
            spans += [m.span() for m in re.finditer(rf"\b{re.escape(norm_aligned(w).strip())}\b", nq)]

    years = YEAR_RE.findall(nq)
    if years:
        spans += [m.span() for m in YEAR_RE.finditer(nq)]
        old = YEAR_RE.findall(norm_aligned(rq))
        new = " và ".join(dict.fromkeys(years))
        if len(old) > 1:
            return Resolution("ambiguous", question, reason="câu trước có nhiều năm")
        rq = YEAR_RE.sub(new, rq, count=1) if old else f"{rq.rstrip(' ?.')} năm {new}"
        used.append("year")

    ms = _method_spans(nq, env, table, p)
    if not ms and not table:                       # câu trước không có 1 thực thể (vd "ngành nào cao nhất")
        for t in env.tables():
            ms = _method_spans(nq, env, t, p)
            if ms:
                table = t
                break
    if ms:
        spans += [(a, b) for a, b, _ in ms]
        new_m = ms[0][2]
        old_ms = _method_spans(norm_aligned(rq), env, table, p)
        if old_ms:
            a, b, _ = old_ms[0]
            rq = rq[:a] + new_m + rq[b:]
        else:
            rq = f"{rq.rstrip(' ?.')} phương thức {new_m}"
        used.append("method")

    am = list(p["attr"].finditer(nq))
    if am:
        spans += [m.span() for m in am]
        old = list(p["attr"].finditer(norm_aligned(rq)))
        if not old:
            return Resolution("ambiguous", question, reason="câu trước không có thuộc tính để thay")
        a, b = old[0].span()
        rq = rq[:a] + question[am[0].start():am[0].end()] + rq[b:]
        used.append("attribute")

    rest = _content_words(nq, p, spans)
    if not used or rest:
        return Resolution("ambiguous", question, reason=f"tỉnh lược còn từ không hiểu: {' '.join(rest)[:40]}")
    return Resolution("dependent", rq, "slot", new_focus, "tỉnh lược", used)
