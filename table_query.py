"""[dinhtuyen-T1] Truy vấn bảng TẤT ĐỊNH theo registry (không LLM): đếm / liệt kê / xếp hạng theo nhóm.


hỏi một con số hoặc một đáp án thì trả 1 dòng. Hỏi danh sách hoặc so sánh thì trả nhiều dòng. Mọi chữ và số đều do code ghép từ bảng.


Vì sao có module này: agent pandas (LLM tự viết code) trả "không chắc" / sai cho câu lọc-đếm-liệt kê theo
học hàm, học vị, chức vụ, đơn vị… ("Khoa Marketing có bao nhiêu phó giáo sư", "khoa nào có nhiều PGS nhất").
Ở đây CODE làm phép lọc/đếm/xếp hạng; mọi số và tên trong câu trả lời lấy từ kết quả code; LLM không tham gia.

Chống overfit: KHÔNG có tên bảng/cột/giá trị cụ thể. Mọi thứ suy ra từ dữ liệu + registry:
  - cột "facet" (lọc được) = cột chuỗi lặp giá trị (≥2 dòng/giá trị, ≤150 giá trị khác nhau), không phải tên/khóa/PII;
    registry `query_facets` (tùy chọn) ghi đè danh sách này;
  - viết tắt giá trị: registry `value_abbreviations` {cột: {viết tắt: giá trị}} (không tự đoán chữ viết tắt);
  - cột nhóm để xếp hạng "X nào có nhiều … nhất": registry `group_columns` (có sẵn);
  - danh từ thực thể: registry `entity_nouns` (mặc định "người" cho bảng kiểu người, "mục" còn lại).
KHÔNG chắc cách hiểu câu hỏi (còn từ lạ, giá trị mơ hồ, bí danh cấu hình) -> trả None để caller dùng đường cũ.

Module thuần (pandas + normalize_vn) để unit test không cần LLM/FAISS.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

import pandas as pd

import patterns
from multi_entity_matcher import normalize_vn, DEFAULT_WEAK_KEY_STOPWORDS, _institution_phrases, _strip_scope_tail
from direct_answer import _label_phrases, _fmt, _is_empty

MAX_FACET_VALUES = 150
MIN_AVG_REPEAT = 2.0
DEFAULT_MAX_ROWS = 40

COUNT_WORDS = ("bao nhieu", "may", "so luong", "tong so", "dem")
LIST_WORDS = ("liet ke", "danh sach", "ke ten", "nhung ai", "nhung nguoi", "la nhung ai", "gom nhung ai",
              "gom ai", "co ai", "nhung ai la", "ke ra", "cho biet cac")
# "nhiều giảng viên nhất": tính từ và "nhất" tách rời (tối đa 5 từ ở giữa)
_RANK_MAX_RE = re.compile(r"\b(?:nhieu|dong|lon|cao)\b(?:\s+\w+){0,5}?\s+nhat\b")
_RANK_MIN_RE = re.compile(r"\b(?:it|thap|nho)\b(?:\s+\w+){0,5}?\s+nhat\b")
_EXCL_RE = re.compile(r"\bkhong (?:tinh|ke|bao gom)\b|\btru\b")
# Từ ngữ pháp/hỏi chung (không thuộc miền dữ liệu nào) được phép còn lại.
_GRAMMAR = set(DEFAULT_WEAK_KEY_STOPWORDS) | set(
    "nao co khong nhat hon bao may so luong tong dem liet ke danh sach ten ra ai la gom gồm "
    "toan truong tat ca moi theo trong cac nhung mot tung moi cung deu nguoi ban minh cho biet "
    "nhieu it dong thuoc ve duoc dang hien dau tien thay co giup oi a ha nhe voi cua tu den "
    "va hoac nhu the nao sao vi sao nua thi ma chi chinh thuc giu chuc mang".split())

# [faq70] Từ ngữ pháp không dấu -> các dạng CÓ DẤU thật sự là ngữ pháp (khi người dùng gõ dấu; gõ không dấu giữ như cũ).
_GRAMMAR_DIACRITIC = {"co": {"có", "cô", "co"}, "so": {"số", "so"}}


def _norm_q(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalize_vn(text))).strip()


def _lower_nfc(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFC", str(text)).lower())).strip()


def _typed_diacritics(text: str) -> bool:
    """Người dùng đã gõ dấu tiếng Việt ở đâu đó trong câu?"""
    t = unicodedata.normalize("NFC", str(text)).lower()
    return any(ch.isalpha() and ord(ch) > 127 for ch in t)


# ---------------------------------------------------------------- metadata theo bảng
class Facet:
    def __init__(self, col: str, values: list, abbrev: dict):
        self.col = col
        self.values = values                    # giá trị gốc (chuỗi)
        self.forms: list = []                   # (tuple token đã normalize, giá trị gốc, chuỗi có dấu, là_viết_tắt)
        seen = set()
        for v in values:
            base = re.sub(r"\s*\(.*?\)\s*", " ", v).strip()
            for txt in dict.fromkeys([v, base]):
                nt = tuple(_norm_q(txt).split())
                if nt and (nt, v) not in seen:
                    seen.add((nt, v))
                    self.forms.append((nt, v, _lower_nfc(txt), False))
        for ab, val in (abbrev or {}).items():
            nt = tuple(_norm_q(ab).split())
            if nt and val in values:
                self.forms.append((nt, val, "", True))
        # [bgd] Giá trị kết thúc bằng cụm tên trường ("Ban Giám đốc Đại học Kinh tế Quốc dân") cũng được gọi bằng phần tên đơn
        # vị ("Ban giám đốc") hoặc kèm cách viết khác của tên trường ("… đại học", "… ktqd", "… đại học ktqd"). Cùng quy tắc cho
        # mọi bảng/giá trị; cụm tên trường lấy từ matcher.institution_phrases (+ mặc định), không hardcode đơn vị.
        phrases = _institution_phrases()
        singles = [p for p in phrases if " " not in p]
        tails = list(dict.fromkeys(["", "dai hoc"] + phrases + ["dai hoc " + s for s in singles]))
        for v in values:
            nv = _norm_q(v)
            base = _strip_scope_tail(nv, phrases=phrases)
            if base == nv or len(base.split()) < 2:
                continue
            for t in tails:
                nt = tuple((base + " " + t).split())
                if (nt, v) not in seen:
                    seen.add((nt, v))
                    self.forms.append((nt, v, "", True))


class Meta:
    def __init__(self, df: pd.DataFrame, cfg: dict, year_col: Optional[str]):
        self.cfg = cfg
        self.labels = cfg.get("column_labels") or {}
        self.pk = cfg.get("primary_key") if cfg.get("primary_key") in df.columns else None
        self.name_cols = [c for c in (cfg.get("name_columns") or []) if c in df.columns]
        self.year_col = year_col if year_col in df.columns else None
        self.kind = cfg.get("table_kind")
        hidden = set(cfg.get("hidden_columns") or []) | set(cfg.get("pii_columns") or [])
        skip = set(self.name_cols) | hidden | ({self.pk} if self.pk else set()) | ({self.year_col} if self.year_col else set())
        abbr_cfg = cfg.get("value_abbreviations") or {}
        declared = cfg.get("query_facets")
        self.facets: dict = {}
        for c in df.columns:
            if c in skip or pd.api.types.is_numeric_dtype(df[c]):
                continue
            if declared is not None and c not in declared:
                continue
            ser = df[c].dropna().astype(str).str.strip()
            ser = ser[ser != ""]
            if ser.empty:
                continue
            vals = sorted(ser.unique().tolist())
            if declared is None:
                if not (2 <= len(vals) <= MAX_FACET_VALUES) or len(ser) / len(vals) < MIN_AVG_REPEAT:
                    continue
                if ser.str.contains(";").mean() > 0.1 or ser.str.len().median() > 60:
                    continue
            self.facets[c] = Facet(c, vals, abbr_cfg.get(c) or {})
        comp = cfg.get("comparison_defaults") or {}
        groups = [c for c in (cfg.get("group_columns") or []) if c in df.columns]
        if comp.get("group_column") in df.columns:
            groups.append(comp["group_column"])
        self.group_cols = groups
        nouns = list(cfg.get("query_nouns") or cfg.get("entity_nouns") or [])
        if not nouns:
            nouns = ["người"] if self.kind == "nguoi" else []
        self.nouns = nouns
        # tiền tố loại đơn vị của cột nhóm (khoa/viện/phòng…): từ đầu chung của ≥2 giá trị.
        # unit_prefixes[g][p] = các dạng CÓ DẤU của từ đầu (để so khớp "viện nào" khác "viên nào"); prefix_values = giá trị.
        self.unit_prefixes: dict = {}
        self.prefix_values: dict = {}
        for g in groups:
            if g in self.facets:
                firsts, dias = {}, {}
                for v in self.facets[g].values:
                    w = _norm_q(v).split()
                    if w:
                        firsts.setdefault(w[0], []).append(v)
                        dias.setdefault(w[0], set()).add(_lower_nfc(v).split()[0])
                self.prefix_values[g] = {k: vs for k, vs in firsts.items() if len(vs) >= 2}
                self.unit_prefixes[g] = {k: sorted(dias[k]) for k in self.prefix_values[g]}
        self.aliased = {c: {_norm_q(k) for k in (m or {})} for c, m in (cfg.get("column_value_aliases") or {}).items()}
        self.vocab = set()
        for c in df.columns:
            for w in _norm_q(c).split() + _norm_q(self.labels.get(c, "")).split():
                self.vocab.add(w)
        self.label_phr = {c: _label_phrases(self.labels.get(c, c)) for c in df.columns}


def facet_values(df: pd.DataFrame, cfg: dict, year_col: Optional[str] = None) -> list:
    """Mọi giá trị của các cột facet (đơn vị, chức vụ, học vị…) — dùng để biết một cụm trong câu là TÊN THẬT trong bảng."""
    meta = Meta(df, cfg, year_col)
    return [v for fc in meta.facets.values() for v in fc.values]


def get_meta(df: pd.DataFrame, cfg: dict, year_col: Optional[str] = None) -> Meta:
    """Không cache: matcher.dataframe_safe() trả DataFrame mới mỗi lần và dữ liệu có thể nạp lại (admin reload);
    dựng Meta trên ~1.000 dòng chỉ vài ms."""
    return Meta(df, cfg, year_col)


# ---------------------------------------------------------------- phân tích câu hỏi
def _find_sub(tokens: list, sub: tuple, used: list) -> list:
    n, out = len(sub), []
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i:i + n]) == sub and not any(used[i:i + n]):
            out.append(i)
    return out


class Cond:
    """Một điều kiện lọc: dòng thỏa nếu BẤT KỲ cột trong `cols` có giá trị thuộc `values` (cùng một cụm từ có thể là
    giá trị của nhiều cột, vd chức vụ nằm cả ở cột chức vụ lẫn cột ngạch). Các Cond khác nhau là AND."""
    def __init__(self, cols, values, disp: Optional[str] = None):
        self.cols = tuple(cols)
        self.values: list = list(values)
        self.disp = disp                # nhãn hiển thị khi `values` là nhiều cách viết của CÙNG một vai trò

    def one(self) -> bool:
        """Một nghĩa duy nhất (một giá trị, hoặc nhiều giá trị cùng vai trò `disp`)."""
        return len(self.values) == 1 or bool(self.disp)


class Spec:
    def __init__(self):
        self.conds: list = []
        self.ops: set = set()           # count / list / rank_max / rank_min
        self.group_col: Optional[str] = None
        self.unit_prefix: Optional[tuple] = None
        self.exclude_prefixes: list = []
        self.implicit_list = False       # "những phó giáo sư nào" (không có từ liệt kê rõ)
        self.plural = False              # [p1p4] câu hỏi dạng số nhiều ("có những / các … nào")
        self.noun_seen = False           # [unitq] câu có danh từ thực thể của bảng ("giảng viên", "người")
        self.stop_used = False           # [unitq] có từ dừng cấu hình ("neu", "trường") bị bỏ qua khi hiểu câu
        self.name_words: list = []       # "giảng viên TÊN Huy": từ (không dấu) phải có trong cột tên
        self.name_disp: list = []        # dạng người dùng gõ (để nêu lại)
        self.reason = ""
        self.place_desc = False          # [adtq] câu hỏi vị trí / mô tả ("ở đâu", "ở chỗ nào", "như thế nào", "là gì")

    def add(self, cols, val):
        key = tuple(sorted(cols))
        for c in self.conds:
            if tuple(sorted(c.cols)) == key:
                if val not in c.values:
                    c.values.append(val)
                return
        self.conds.append(Cond(key, [val]))


_COUNT_ACC = ("bao nhiêu", "mấy", "số lượng", "tổng số", "đếm")
PLURAL_LIST_MARKERS = ("những", "các")        # [p1p4] từ số nhiều của câu liệt kê ngầm
# [adtq] "nào" của cụm hỏi nơi chốn / cách thức / thời điểm KHÔNG phải hỏi "những ai/những … nào" -> không bật liệt kê ngầm
_NON_LIST_WH_ACC = ("chỗ nào", "thế nào", "nơi nào", "lúc nào", "khi nào", "hồi nào")
_PLACE_DESC_ACC = _NON_LIST_WH_ACC[:3] + ("ở đâu", "là gì")
_LIST_ACC = ("liệt kê", "danh sách", "kể tên", "những ai", "những người", "gồm ai", "có ai", "kể ra")
_MAX_ADJ = ("nhiều", "đông", "lớn", "cao")
_MIN_ADJ = ("ít", "thấp", "nhỏ")
_DEICTIC_ACC = ("trong số đó", "trong số này", "những người đó", "những người này", "những người ấy", "ở trên",
                "như trên", "vừa rồi", "trước đó", "họ")


LAST_REASON = ""


def global_reason(r: str) -> None:
    """Lý do parse() từ chối (chỉ để gỡ lỗi/log)."""
    global LAST_REASON
    LAST_REASON = r


def _words(question: str, abbreviations: Optional[dict]) -> list:
    """Các từ của câu hỏi (giữ dấu, bỏ dấu câu), viết tắt cấu hình (cntt) được khai triển."""
    ws = [re.sub(r"[^\w]", "", w) for w in unicodedata.normalize("NFC", str(question)).split()]
    ws = [w for w in ws if w]
    ab = {_norm_q(k): str(v) for k, v in (abbreviations or {}).items() if _norm_q(k)}
    if ab:
        ws = [x for w in ws for x in (ab[normalize_vn(w)].split() if normalize_vn(w) in ab else [w])]
    return ws


class _Toks:
    """Từ của câu theo hai dạng song song: không dấu (so khớp) và có dấu (kiểm "đã gõ dấu thì dấu phải khớp")."""
    def __init__(self, words: list):
        self.d = [w.lower() for w in words]
        self.n = [normalize_vn(w) for w in self.d]
        self.typed = any(ch.isalpha() and ord(ch) > 127 for w in self.d for ch in w)

    def seq_at(self, acc_phrase: str, i: int) -> bool:
        p = acc_phrase.split()
        if i + len(p) > len(self.n):
            return False
        if self.typed:
            return self.d[i:i + len(p)] == p
        return self.n[i:i + len(p)] == [normalize_vn(x) for x in p]

    def has(self, phrases) -> list:
        return [i for i in range(len(self.n)) for ph in phrases if self.seq_at(ph, i)]

    def has_one(self, word: str) -> list:
        return [i for i in range(len(self.n)) if self.seq_at(word, i)]


def parse(question: str, meta: Meta, abbreviations: Optional[dict] = None,
          extra_stopwords=None) -> Optional[Spec]:
    """Trả Spec nếu HIỂU TRỌN câu hỏi (mọi từ đều được giải thích), ngược lại None."""
    words = _words(question, abbreviations)
    if not words:
        return None
    T = _Toks(words)
    words_orig = words
    toks = T.n
    if T.has(_DEICTIC_ACC):
        return None                                           # "trong số đó…": câu nối tiếp, không tự hiểu
    used = [False] * len(toks)
    fused = [False] * len(toks)                              # token thuộc cụm giá trị facet
    fspans: list = []                                        # (đầu, cuối) của các cụm facet
    spec = Spec()
    years = patterns.extract_years(question)
    for i, t in enumerate(toks):
        if re.fullmatch(r"(?:19|20)\d{2}", t) and meta.year_col:
            used[i] = True
    if years and not meta.year_col:
        return None

    # 1) ứng viên cụm từ: danh từ thực thể / giá trị facet / nhãn cột (mỗi cụm phải ĐỦ cụm liền nhau).
    #    Cụm dài trước; cùng độ dài: danh từ > giá trị facet > nhãn. Một cụm chỉ dùng cho một chỗ trong câu.
    by_nt: dict = {}                                          # tuple token -> [(ưu tiên, cột, giá trị, dạng có dấu, viết tắt)]
    def put(nt, item):
        if nt:
            by_nt.setdefault(nt, []).append(item)
    for n in meta.nouns:
        put(tuple(_norm_q(n).split()), (0, None, n, "", True))
    for col, fc in meta.facets.items():
        for nt, val, dia, is_ab in fc.forms:
            put(nt, (1, col, val, dia, is_ab))
    for c, phs in meta.label_phr.items():
        for ph in phs:
            put(tuple(ph.split()), (2, "__label__", ph, "", True))
    for c, syn in (meta.cfg.get("column_synonyms") or {}).items():
        for s_ in syn or []:
            put(tuple(_norm_q(s_).split()), (2, "__label__", s_, "", True))
    for nt in sorted(by_nt, key=lambda x: (-len(x), min(i[0] for i in by_nt[x]))):
        ln = len(nt)
        for i in _find_sub(toks, nt, used):
            facet_items = []
            noun_hit = any(it[1] is None for it in by_nt[nt])      # trùng danh từ thực thể ("giảng viên"): coi là danh từ
            for pri, col, val, dia, is_ab in by_nt[nt]:
                if noun_hit and col not in (None, "__label__"):
                    continue
                if col is None or col == "__label__":
                    facet_items.append((col, val))
                    continue
                if not is_ab:
                    # đã gõ dấu thì dấu phải khớp (tránh "năm" ≈ "nam", "công nhận" ≈ "công nhân")
                    if T.typed and dia and T.d[i:i + ln] != dia.split():
                        continue
                    if not T.typed and ln == 1 and len(nt[0]) <= 4:
                        continue                              # từ ngắn không dấu quá mơ hồ ("nam")
                facet_items.append((col, val))
            if not facet_items:
                continue
            if any(c is None for c, _v in facet_items):
                spec.noun_seen = True
            cols_vals = [(c, v) for c, v in facet_items if c not in (None, "__label__")]
            for c, v in cols_vals:
                if _norm_q(v) in meta.aliased.get(c, set()) or nt in {tuple(a.split()) for a in meta.aliased.get(c, set())}:
                    return None                               # có bí danh cấu hình cho cụm này -> giữ đường cũ
            for j in range(i, i + ln):
                used[j] = True
                if cols_vals:
                    fused[j] = True
            if cols_vals:
                fspans.append((i, i + ln))
                by_val: dict = {}
                for c, v in cols_vals:
                    by_val.setdefault(v, []).append(c)
                for v, cs in by_val.items():
                    spec.add(cs, v)
    for col, als in meta.aliased.items():                      # bí danh chưa dùng (vd "hiệu trưởng" -> "Giám đốc Đại học")
        for a in als:
            if a and _find_sub(toks, tuple(a.split()), used):
                return None

    # 2) tiền tố loại đơn vị ("các khoa", "khoa nào", "(không tính viện)") — so khớp CÓ dấu khi người dùng đã gõ dấu
    for g, pre in meta.unit_prefixes.items():
        for p, dia_forms in pre.items():
            forms = {w for w in dia_forms if w} if T.typed else {p}
            for i in range(len(toks)):
                if used[i]:
                    continue
                for f in forms:
                    if not T.seq_at(f, i):
                        continue
                    nxt = i + 1
                    if nxt < len(toks) and not used[nxt] and T.seq_at("nào", nxt):
                        spec.unit_prefix, spec.group_col = (g, p), g
                        used[i] = used[nxt] = True
                        if i > 0 and not used[i - 1] and (T.seq_at("các", i - 1) or T.seq_at("những", i - 1)):
                            used[i - 1] = True
                    elif i > 0 and not used[i - 1] and (T.seq_at("các", i - 1) or T.seq_at("những", i - 1)):
                        spec.unit_prefix, spec.group_col = (g, p), g
                        used[i] = used[i - 1] = True
                    elif i >= 2 and not used[i - 1] and not used[i - 2] and T.seq_at("không", i - 2) and \
                            (T.seq_at("tính", i - 1) or T.seq_at("kể", i - 1) or T.seq_at("tr\u1eeb", i - 1)):
                        spec.exclude_prefixes.append((g, p))
                        used[i] = used[i - 1] = used[i - 2] = True
                    elif i >= 1 and not used[i - 1] and T.seq_at("trừ", i - 1):
                        spec.exclude_prefixes.append((g, p))
                        used[i] = used[i - 1] = True
    # 2b) "tên <X>": X (1–3 từ chưa giải thích) là từ của cột tên (vd "giảng viên tên Huy")
    if meta.name_cols:
        for i in range(len(toks) - 1):
            if toks[i] == "ten" and not used[i] and (not T.typed or T.d[i] == "tên") and not (i > 0 and toks[i - 1] == "ke"):
                j = i + 1
                words = []
                while j < len(toks) and len(words) < 3 and not used[j] and not toks[j].isdigit() and \
                        toks[j] not in _GRAMMAR and not T.seq_at("là", j) and not T.seq_at("có", j):
                    words.append(toks[j])
                    j += 1
                if words:
                    spec.name_words = words
                    spec.name_disp = [words_orig[k] for k in range(i + 1, i + 1 + len(words))]
                    for k in range(i, j):
                        used[k] = True
                break
    # 3) phép toán
    if T.has(_COUNT_ACC):
        spec.ops.add("count")
    if T.has(_LIST_ACC):
        spec.ops.add("list")
    if "count" in spec.ops and T.has_one("ai"):
        spec.ops.add("list")                     # [p1p4] "có mấy giáo sư, là ai" -> đếm + nêu tên
    for k in T.has_one("nhất"):
        if any(T.seq_at(a, j) for j in range(max(0, k - 6), k) for a in _MAX_ADJ):
            spec.ops.add("rank_max")
        if any(T.seq_at(a, j) for j in range(max(0, k - 6), k) for a in _MIN_ADJ):
            spec.ops.add("rank_min")
    _nao = [k for k in T.has_one("nào") if not (k > 0 and any(T.seq_at(p, k - 1) for p in _NON_LIST_WH_ACC))]
    spec.place_desc = bool(T.has(_PLACE_DESC_ACC))
    if not (spec.ops & {"count", "rank_max", "rank_min"}) and (_nao or T.has_one("ai")):
        spec.ops.add("list")
        spec.implicit_list = True
        # số nhiều ("có những … nào") hoặc hỏi tồn tại ("có … nào không"): 0–1 người vẫn là câu trả lời đầy đủ
        spec.plural = bool(T.has(PLURAL_LIST_MARKERS) or (_nao and T.has_one("không")))
    elif not spec.ops and T.has(PLURAL_LIST_MARKERS):
        # [p1p4] "Các phó giáo sư của Khoa Du lịch và Khách sạn" (không từ hỏi): liệt kê ngầm số nhiều — chỉ thành câu trả lời
        # khi mọi từ còn lại đều giải thích được (bước 4) và có điều kiện lọc (try_answer)
        spec.ops.add("list")
        spec.implicit_list = spec.plural = True
    # 3b) từ chưa giải thích ghép với giá trị facet đã khớp thành MỘT vai trò cụ thể hơn có trong dữ liệu
    #     ("đại học có mấy giám đốc": "giám đốc" + "đại học" = vai trò "Giám đốc Đại học" trong giá trị
    #     "Bí thư Đảng ủy - Giám đốc Đại học") -> thu hẹp điều kiện, không để từ dừng nuốt mất bổ ngữ.
    _refine_roles(spec, meta, T, used)
    _merge_case_variants(spec)
    # 4) còn từ nào chưa giải thích? (chỉ từ ngữ pháp/hỏi chung + từ dừng cấu hình; số lạ -> không tự hiểu)
    gram = set(_GRAMMAR)
    extra = {normalize_vn(w) for w in (extra_stopwords or []) if isinstance(w, str)}
    ftok_n, ftok_d, fforms = set(), set(), set()  # từ nằm trong giá trị facet: bỏ rơi chúng = bỏ mất ngữ nghĩa
    for fc in meta.facets.values():
        for nt, _v, dia, _a in fc.forms:
            ftok_n |= set(nt)
            ftok_d |= set(dia.split())
            fforms.add(nt)

    def overlaps_form(i: int) -> bool:
        """Từ thừa `i` + phần đầu/cuối của cụm facet SÁT nó tạo thành MỘT giá trị facet đầy đủ khác
        (vd "trưởng" + "khoa Marketing": "trưởng khoa" là chức vụ) -> hai giá trị chồng nhau ở từ chung."""
        for a, b in fspans:
            if b == i:                                    # cụm ngay trước từ thừa
                seqs = [tuple(toks[x:b]) + (toks[i],) for x in range(a, b)]
            elif a == i + 1:                              # cụm ngay sau từ thừa
                seqs = [(toks[i],) + tuple(toks[a:y]) for y in range(a + 1, b + 1)]
            else:
                continue
            if any(sq in fforms for sq in seqs):
                return True
        return False
    for i, t in enumerate(toks):
        if used[i] or t.isdigit():
            if t.isdigit() and not used[i]:
                spec.reason = f"số lạ: {t}"
                global_reason(spec.reason)
                return None
            continue
        # từ của giá trị facet đứng SÁT một cụm facet đã khớp = giá trị bị khớp chồng ("trưởng" + "khoa Marketing" → chức
        # vụ + đơn vị dùng chung chữ "khoa"): bỏ rơi nó là mất ngữ nghĩa -> không tự hiểu
        if t in ftok_n and overlaps_form(i) and not (T.typed and T.d[i] not in ftok_d):
            spec.reason = f"khớp chồng: {t}"
            global_reason(spec.reason)
            return None
        if t in gram or t in extra:
            # [faq70] từ ngữ pháp trùng chữ không dấu với từ nội dung: người dùng đã gõ dấu thì so dạng có dấu
            # ("Trường có mấy cơ sở": "cơ sở" -> "co so" trùng "có"/"số" -> trước đây đếm cả bảng = "1057 giảng viên").
            if (T.typed and t in _GRAMMAR_DIACRITIC and t not in extra
                    and T.d[i] not in _GRAMMAR_DIACRITIC[t]):
                spec.reason = f"từ lạ: {T.d[i]}"
                global_reason(spec.reason)
                return None
            if t in extra and t not in gram:
                spec.stop_used = True
            continue
        spec.reason = f"từ lạ: {t}"
        global_reason(spec.reason)
        return None
    return spec


_ROLE_SPLIT_RE = re.compile(r"\s+[-\u2013\u2014]\s+|[;,/]")


def _roles(value: str) -> list:
    """Các vai trò trong một giá trị ghép ("Bí thư Đảng ủy - Giám đốc Đại học" -> 2 vai trò)."""
    return [r.strip() for r in _ROLE_SPLIT_RE.split(str(value)) if r.strip()]


def _refine_roles(spec: Spec, meta: Meta, T: _Toks, used: list) -> None:
    free = [i for i in range(len(T.n)) if not used[i] and not T.n[i].isdigit()]
    if not free:
        return
    for cond in spec.conds:
        if not cond.one():
            continue
        base = tuple(_norm_q(cond.values[0]).split())
        hits: dict = {}                      # chỉ số từ dùng -> (giá trị khớp, vai trò hiển thị)
        for c in cond.cols:
            fc = meta.facets.get(c)
            for val in (fc.values if fc else []):
                for role in _roles(val):
                    rt = tuple(_norm_q(role).split())
                    rd = _lower_nfc(role).split()
                    if len(rt) <= len(base) or len(rd) != len(rt):
                        continue
                    if rt[:len(base)] == base:
                        aff, aff_d = rt[len(base):], rd[len(base):]
                    elif rt[-len(base):] == base:
                        aff, aff_d = rt[:-len(base)], rd[:-len(base)]
                    else:
                        continue
                    for i in free:
                        idx = tuple(range(i, i + len(aff)))
                        if idx[-1] >= len(T.n) or any(used[k] for k in idx) or tuple(T.n[k] for k in idx) != aff:
                            continue
                        if T.typed and [T.d[k] for k in idx] != aff_d:
                            continue
                        e = hits.setdefault(idx, ([], role))
                        if val not in e[0]:
                            e[0].append(val)
        if not hits:
            continue
        idx = max(hits, key=len)
        vals, role = hits[idx]
        if len({k for k in hits if len(k) == len(idx)}) > 1:
            continue                         # hai cách ghép khác nhau -> không đoán
        for k in idx:
            used[k] = True
        cond.values, cond.disp = vals, role


def _merge_case_variants(spec: Spec) -> None:
    """"Phó giám đốc Đại học" / "Phó Giám đốc Đại học": một vai trò, chỉ khác hoa/thường -> không tách thành 2 nhóm."""
    for cond in spec.conds:
        if len(cond.values) > 1 and not cond.disp and len({_lower_nfc(v) for v in cond.values}) == 1:
            cond.disp = cond.values[0]


# ---------------------------------------------------------------- thực thi + diễn đạt
def _entity_key(df: pd.DataFrame, meta: Meta) -> pd.Series:
    """Khóa thực thể để đếm không trùng. Dòng thiếu khóa chính (vd không có email) vẫn là một thực thể: lấy theo tên,
    không để nunique() bỏ NaN làm đếm thiếu (đếm 6 nhưng liệt kê 7)."""
    def norm(col):
        s = df[col].where(df[col].notna(), "").astype(str).str.strip().str.lower()
        return s.where(~s.isin(["", "nan", "none"]), "")
    if meta.pk:
        k = norm(meta.pk)
        if meta.name_cols:
            k = k.where(k != "", "__ten__:" + norm(meta.name_cols[0]))
        return k.where(k != "__ten__:", "__dong__:" + pd.Series(df.index.astype(str), index=df.index))
    return norm(meta.name_cols[0])


def _mask(df: pd.DataFrame, cond: Cond) -> pd.Series:
    m = pd.Series(False, index=df.index)
    for c in cond.cols:
        m |= df[c].astype(str).str.strip().isin(cond.values)
    return m


def _apply_conds(df: pd.DataFrame, conds: list, meta: Optional[Meta] = None, name_words=()) -> pd.DataFrame:
    for c in conds:
        df = df[_mask(df, c)]
    if name_words and meta is not None and meta.name_cols:
        nm = pd.Series(False, index=df.index)
        for col in meta.name_cols[:1]:
            toksets = df[col].astype(str).map(lambda v: set(_norm_q(v).split()))
            nm |= toksets.map(lambda ts: all(w in ts for w in name_words))
        df = df[nm]
    return df


def _label(meta: Meta, c: str) -> str:
    return meta.labels.get(c, c)


def _lc(s: str) -> str:
    return s[:1].lower() + s[1:] if s else s


def _fmt_list(xs: list) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " và " + xs[-1]


def _cond_label(meta: Meta, df: pd.DataFrame, cond: Cond) -> str:
    """Nhãn cột để nêu điều kiện: nếu cụm nằm ở nhiều cột, lấy cột có nhiều dòng khớp nhất."""
    if len(cond.cols) == 1:
        return _label(meta, cond.cols[0])
    best = max(cond.cols, key=lambda c: int(df[c].astype(str).str.strip().isin(cond.values).sum()))
    return _label(meta, best)


def _scope_text(meta: Meta, df: pd.DataFrame, conds: list) -> str:
    return ", ".join(f"{_lc(_cond_label(meta, df, c))} " + (f"**{c.disp}**" if c.disp else
                     _fmt_list([f"**{v}**" for v in c.values])) for c in conds)


def _person_line(row: pd.Series, meta: Meta, conds: list) -> str:
    name = _fmt(row[meta.name_cols[0]]) if meta.name_cols else _fmt(row.get(meta.pk, ""))
    fixed = {c for cd in conds if len(cd.values) == 1 for c in cd.cols}   # vai trò thu hẹp: vẫn hiện giá trị gốc đầy đủ
    cols = meta.cfg.get("list_columns") or (list(meta.cfg.get("role_columns") or []) + list(meta.group_cols))
    extras = [_fmt(row[col]) for col in cols if col in row.index and col not in fixed
              and not pd.isna(row.get(col)) and not _is_empty(row.get(col))]
    return f"- {name}" + (f" — {'; '.join(dict.fromkeys(extras))}" if extras else "")


def execute(df: pd.DataFrame, meta: Meta, spec: Spec, max_rows: int = DEFAULT_MAX_ROWS) -> Optional[dict]:
    noun = (meta.nouns or ["bản ghi"])[0]
    key = _entity_key(df, meta)
    ops = spec.ops
    scope = _scope_text(meta, df, spec.conds)
    if spec.name_words:
        nw = f"tên **{' '.join(spec.name_disp or spec.name_words)}**"
        scope = f"{scope}, {nw}" if scope else nw
    # ---- xếp hạng theo nhóm: "khoa nào có nhiều … nhất"
    if ("rank_max" in ops or "rank_min" in ops) and not ({"count", "list"} & ops):
        g = spec.group_col or (meta.group_cols[0] if meta.group_cols else None)
        if g is None or g not in meta.facets:
            return None
        d = _apply_conds(df, spec.conds, meta, spec.name_words)
        pool = None
        if spec.unit_prefix:
            pool = set(meta.prefix_values[spec.unit_prefix[0]][spec.unit_prefix[1]])
            d = d[d[g].astype(str).str.strip().isin(pool)]
        for eg, ep in spec.exclude_prefixes:
            if eg == g:
                d = d[~d[g].astype(str).str.strip().isin(set(meta.prefix_values[eg][ep]))]
        if d.empty:
            return None
        cnt = d.assign(_k=key.loc[d.index]).groupby(g)["_k"].nunique().sort_values(ascending=False)
        if pool is not None and "rank_min" in ops:                # "ít nhất" tính cả nhóm 0
            cnt = cnt.reindex(sorted(pool), fill_value=0).sort_values(ascending=False)
        best = cnt.max() if "rank_max" in ops else cnt.min()
        tops = [k for k, v in cnt.items() if v == best]
        what = f"{noun}" + (f" với {scope}" if scope else "")
        head = (f"{_label(meta, g)} có nhiều {what} nhất: **{_fmt_list(tops)}** — **{int(best)}**."
                if "rank_max" in ops else
                f"{_label(meta, g)} có ít {what} nhất: **{_fmt_list(tops[:5])}** — **{int(best)}**.")
        lines = [f"  - {k}: {int(v)}" for k, v in cnt.head(5).items()]
        return {"op": "rank_group", "text": head + "\n" + "\n".join(lines), "n": int(best)}
    # ---- đếm / liệt kê
    if not (ops & {"count", "list"}):
        return None
    if "list" in ops and not spec.conds and not spec.name_words:
        return None                                               # liệt kê cả bảng -> không
    d = _apply_conds(df, spec.conds, meta, spec.name_words)
    multi = [c for c in spec.conds if not c.one()]
    n_total = key.loc[d.index].nunique()
    out = []
    if "count" in ops and len(multi) == 1 and "list" not in ops:
        mc = multi[0]
        base = [c for c in spec.conds if c is not mc]
        rest_scope = _scope_text(meta, df, base)
        lines = []
        for v in mc.values:
            dv = _apply_conds(df, base + [Cond(mc.cols, [v])], meta, spec.name_words)
            lines.append(f"- {v}: **{key.loc[dv.index].nunique()}**")
        head = f"Số {noun}" + (f" ({rest_scope})" if rest_scope else "") + f" theo {_lc(_cond_label(meta, df, mc))}:"
        out.append(head + "\n" + "\n".join(lines))
    elif "count" in ops:
        if len(multi) > 1:
            return None
        out.append(f"Có **{n_total}** {noun}" + (f" với {scope}" if scope else "") + "."
                   if n_total else f"Không có {noun} nào" + (f" với {scope}" if scope else "") + " trong dữ liệu.")
    if "list" in ops:
        dd = d.assign(_k=key.loc[d.index]).drop_duplicates("_k")
        if spec.implicit_list and len(dd) <= 1 and not spec.plural:
            return None                          # "ai là trưởng khoa X": tra 1 người -> đường thẻ người cũ
        # [p1p4] "Khoa X có những phó giáo sư nào?" ra 0–1 người: vẫn trả lời bằng code (trước: giao agent 15–40 s)
        if "count" not in ops:
            out.append(f"Có **{len(dd)}** {noun}" + (f" với {scope}" if scope else "") + ":" if len(dd) else
                       f"Không có {noun} nào" + (f" với {scope}" if scope else "") + " trong dữ liệu.")
        if len(dd):
            if "count" in ops:
                out.append("Danh sách:")
            if meta.name_cols:
                dd = dd.sort_values(meta.name_cols[0], key=lambda s: s.astype(str).map(normalize_vn))
            lines = [_person_line(r, meta, spec.conds) for _, r in dd.head(max_rows).iterrows()]
            if len(dd) > max_rows:
                lines.append(f"- … và {len(dd) - max_rows} {noun} khác")
            out.append("\n".join(lines))
    text = "\n\n".join(out)
    if len(d) != n_total and meta.pk:
        text += f"\n\n*Ghi chú: đếm theo {_lc(_label(meta, meta.pk))} khác nhau (đã bỏ dòng trùng).*"
    return {"op": "list" if "list" in ops else "count", "text": text, "n": int(n_total)}


def try_answer(df: pd.DataFrame, cfg: dict, question: str, year_col: Optional[str] = None,
               abbreviations: Optional[dict] = None, extra_stopwords=None,
               max_rows: int = DEFAULT_MAX_ROWS, implicit_plural: bool = False) -> Optional[dict]:
    """{"op", "text"} hoặc None (giao đường cũ). Chỉ xử lý bảng KHÔNG phải chuỗi thời gian (bảng chuỗi thời gian đi
    qua table_ops) và chỉ khi câu hỏi được hiểu trọn. implicit_plural [p1p4]: câu liệt kê ngầm số nhiều ra 0–1 người vẫn
    trả lời (mặc định False = hành vi cũ)."""
    if df is None or df.empty or cfg.get("table_kind") == "chuoi_thoi_gian":
        return None
    meta = get_meta(df, cfg, year_col)
    if not meta.facets or not (meta.name_cols or meta.pk):
        return None
    spec = parse(question, meta, abbreviations, extra_stopwords)
    if spec is not None and not spec.ops and spec.place_desc and any(
            c in meta.group_cols for cd in spec.conds for c in cd.cols):
        # [adtq] "Phòng X ở chỗ nào", "Viện Y là đơn vị như thế nào": hỏi vị trí / mô tả ĐƠN VỊ, bảng (mỗi dòng 1 người)
        # không có -> cùng đường "đơn vị con / vị trí của đơn vị" (RAG), không liệt kê người
        global_reason("subunit_of_unit")
        return None
    if spec is None or not spec.ops:
        return None
    spec.plural = spec.plural and implicit_plural
    # [gioithieu3] "Trường X gồm những khoa nào", "Khoa Y nằm ở phòng nào": vừa LỌC theo một đơn vị vừa hỏi "<loại đơn vị>
    # nào" trên CÙNG cột đơn vị -> hỏi đơn vị CON / vị trí của đơn vị, bảng (mỗi dòng 1 người) không có -> giao đường khác.
    # Vẫn giữ câu xếp hạng theo đơn vị ("khoa nào nhiều phó giáo sư nhất").
    if (spec.group_col and not ({"rank_max", "rank_min"} & spec.ops)
            and any(spec.group_col in c.cols for c in spec.conds)):
        global_reason("subunit_of_unit")
        return None
    if not spec.conds and not spec.name_words and not spec.unit_prefix and not ({"rank_max", "rank_min"} & spec.ops) \
            and "count" not in spec.ops:
        return None
    # [unitq] "NEU có mấy trường": đếm KHÔNG điều kiện, không nêu danh từ thực thể, mà từ mang nghĩa ("trường") bị coi là từ dừng
    # -> không phải "có bao nhiêu giảng viên" (đếm cả bảng) -> giao đường khác
    if (not spec.conds and not spec.name_words and not spec.unit_prefix and not ({"rank_max", "rank_min"} & spec.ops)
            and spec.stop_used and not spec.noun_seen):
        global_reason("count_stopword_only")
        return None
    return execute(df, meta, spec, max_rows)


# ---------------------------------------------------------------- thực thể được nêu tên nhưng KHÔNG có trong bảng
_NAME_BOUNDARY = set(
    "nam la bao co khong the nao cua o tai duoc voi va hay hoac gi bang cho nhu khi neu de thi trong so tu den "
    "toi nhung cac mot ve vay a nhe oi ha nua da dang se".split())
_BOUNDARY_DIA = set(
    "năm là bao có không thế nào của ở tại được với và hay hoặc gì bằng cho như khi nếu để thì trong số từ đến tới "
    "những các một về vậy à nhé ơi hả nữa đã đang sẽ".split())
_HONORIFICS = ("thay", "co", "ong", "ba", "anh", "chi")
_UPPER_RE = re.compile(r"[A-ZÀ-Ỹ]")


def _candidate_after(raw_toks: list, norm_toks: list, start: int, typed: bool, comma: list) -> list:
    """Cụm từ liền sau `start` cho tới từ ranh giới CỨNG (từ hỏi/giới từ, số, dấu phẩy). Đã gõ dấu thì ranh giới phải
    đúng dấu ("Dược" ≠ "được", "Nhật" ≠ "nhất")."""
    out = []
    for j in range(start, min(len(norm_toks), start + 7)):
        w = norm_toks[j]
        if w.isdigit():
            break
        if w in _NAME_BOUNDARY and (not typed or raw_toks[j] in _BOUNDARY_DIA or raw_toks[j] == w):
            break
        out.append(j)
        if comma[j]:
            break
    return out


def absent_entity(df: pd.DataFrame, cfg: dict, question: str, year_col: Optional[str] = None,
                  abbreviations: Optional[dict] = None, extra_stopwords=None) -> Optional[dict]:
    """Câu nêu TÊN riêng (viết hoa) của thực thể ("ngành Dược học", "TS Phan Thị X") mà KHÔNG có dòng nào trong bảng
    mang tên đó -> câu trả lời "không có" tất định (không gợi ý tên rác, không trả dữ liệu không liên quan).
    Thận trọng (ưu tiên chính xác hơn độ phủ): chỉ khi tên viết hoa chữ đầu; câu viết thường hoàn toàn -> None.
    Chỉ gọi khi tầng khớp thực thể (matcher) đã KHÔNG khớp gì."""
    if df is None or df.empty:
        return None
    meta = get_meta(df, cfg, year_col)
    if not meta.name_cols:
        return None
    typed = _typed_diacritics(question)
    words = [w for w in unicodedata.normalize("NFC", str(question)).split()]
    orig, comma = [], []
    for w in words:
        c = bool(re.search(r"[,;:!?()]$", w))
        t = re.sub(r"[^\w]", "", w)
        if t:
            orig.append(t)
            comma.append(c)
    for ab, full in (abbreviations or {}).items():            # cntt -> công nghệ thông tin (cấu hình chung)
        a = _norm_q(ab)
        if a:
            o2, c2 = [], []
            for t, c in zip(orig, comma):
                if normalize_vn(t) == a:
                    ex = str(full).split()
                    o2 += ex
                    c2 += [False] * (len(ex) - 1) + [c]
                else:
                    o2.append(t)
                    c2.append(c)
            orig, comma = o2, c2
    raw = [t.lower() for t in orig]
    norm = [normalize_vn(t) for t in raw]
    # từ "thuộc tính/ngữ pháp" có thể đứng ngay sau tên ("Marketing xét tuyển kết hợp") -> cắt đuôi khi so khớp
    trim = set()
    for c in df.columns:
        for ph in meta.label_phr.get(c, []):
            trim |= set(ph.split())
    for c, syn in (cfg.get("column_synonyms") or {}).items():
        for s_ in syn or []:
            trim |= set(_norm_q(s_).split())
    for a in ((cfg.get("comparison_defaults") or {}).get("group_aliases") or {}):
        trim |= set(_norm_q(a).split())
    trim |= {normalize_vn(w) for w in (extra_stopwords or []) if isinstance(w, str)}
    all_name_tokens = []
    for c in meta.name_cols:
        for v in df[c].dropna().astype(str).unique():
            all_name_tokens.append(set(_norm_q(v).split()))

    def exists(cn: list) -> bool:
        cs = set(cn)
        return any(cs <= nt for nt in all_name_tokens)

    def exists_trimmed(cn: list) -> bool:
        while cn:
            if exists(cn):
                return True
            if cn[-1] in trim and len(cn) > 1:
                cn = cn[:-1]
            else:
                return False
        return False

    def display(idx: list) -> str:
        return " ".join(orig[j] for j in idx)

    # (A) danh từ thực thể + tên ("ngành Dược học")
    for n in meta.nouns:
        nt = _norm_q(n).split()
        if not nt or n == "người":
            continue
        L = len(nt)
        for i in range(len(norm) - L):
            if norm[i:i + L] == nt:
                idx = _candidate_after(raw, norm, i + L, typed, comma)
                if not idx or not orig[idx[0]][:1].isupper():
                    continue
                if not exists_trimmed([norm[j] for j in idx]):
                    return {"op": "absent_entity",
                            "text": f"Không tìm thấy {n} **{display(idx)}** trong dữ liệu.", "entity": display(idx)}
    # (B) người: danh xưng/viết tắt học hàm-học vị + họ tên viết hoa
    if meta.kind == "nguoi":
        prefixes = set(_HONORIFICS)
        for ab_map in (cfg.get("value_abbreviations") or {}).values():
            prefixes |= {_norm_q(k) for k in ab_map}
        for col in set(cfg.get("name_prefix_columns") or []) | set((cfg.get("value_abbreviations") or {}).keys()):
            if col in meta.facets:
                for nt_, _v, _d, _a in meta.facets[col].forms:
                    prefixes.add(" ".join(nt_))
        i = 0
        while i < len(norm):
            hit = next((L for L in (3, 2, 1) if i + L <= len(norm) and " ".join(norm[i:i + L]) in prefixes), None)
            if hit:
                j0 = i + hit
                run = []
                for j in range(j0, len(orig)):
                    if orig[j][:1].isupper() and not (norm[j] in _NAME_BOUNDARY and typed and raw[j] in _BOUNDARY_DIA):
                        run.append(j)
                        if comma[j]:
                            break
                    else:
                        break
                if len(run) >= 2 and not exists([norm[j] for j in run]):
                    return {"op": "absent_entity",
                            "text": f"Không tìm thấy {(meta.nouns or ['người'])[0]} tên **{display(run)}** trong dữ liệu.",
                            "entity": display(run)}
                i = j0
            else:
                i += 1
    return None


def unexplained(df: pd.DataFrame, cfg: dict, question: str, known_text: str = "", year_col: Optional[str] = None,
                abbreviations: Optional[dict] = None, extra_stopwords=None) -> list:
    """Các từ nội dung của câu hỏi KHÔNG được giải thích bởi bảng (giá trị facet, nhãn cột, danh từ thực thể, từ ngữ
    pháp, phần tên đã khớp `known_text`). Dùng để biết câu hỏi hỏi thứ bảng không có (vd "mật khẩu wifi")."""
    meta = get_meta(df, cfg, year_col)
    q = _norm_q(question)
    toks = q.split()
    for ab, full in (abbreviations or {}).items():
        a = _norm_q(ab)
        if a and a in toks:
            exp = _norm_q(full).split()
            toks = [x for t in toks for x in (exp if t == a else [t])]
    used = [False] * len(toks)
    for col, fc in meta.facets.items():
        for nt, _v, _d, _a in sorted(fc.forms, key=lambda f: -len(f[0])):
            for i in _find_sub(toks, nt, used):
                for j in range(i, i + len(nt)):
                    used[j] = True
    allowed = set(_GRAMMAR) | set(_norm_q(known_text).split())
    allowed |= {normalize_vn(w) for w in (extra_stopwords or []) if isinstance(w, str)}
    for n in meta.nouns:
        allowed |= set(_norm_q(n).split())
    for c in meta.label_phr:
        for ph in meta.label_phr[c]:
            allowed |= set(ph.split())
    for c, syn in (cfg.get("column_synonyms") or {}).items():
        for s_ in syn or []:
            allowed |= set(_norm_q(s_).split())
    for fc in meta.facets.values():                           # từ của giá trị facet (chức vụ/đơn vị…) được thừa nhận
        for nt, _v, _d, _a in fc.forms:
            allowed |= set(nt)
    return [t for i, t in enumerate(toks) if not used[i] and t not in allowed and not t.isdigit() and len(t) >= 2]


_MEASURE_TAIL = set("a a ha vay the nhi nhe oi la co khong nua ah".split())
_MEASURE_VERBS = set("lay thu duoc thi bi phai can mat dat tuyen xet hoc nop dong tra bang".split())
_MEASURE_VERBS |= set("sau truoc nay do kia chac khoang tam le nua toi ngoai".split())    # thời gian / phỏng đoán


def _split_camel(c: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(c))


def unknown_measure(df: pd.DataFrame, cfg: dict, question: str, year_col: Optional[str] = None,
                    abbreviations: Optional[dict] = None) -> Optional[str]:
    """[adtq] Đại lượng được hỏi ngay sau "bao nhiêu" / "mấy" (1–2 từ) mà KHÔNG là cụm nào của bảng (nhãn cột, tên cột,
    đồng nghĩa cột, danh từ thực thể) -> trả cụm đó (vd "tin chi" trên bảng ngành chỉ có điểm chuẩn/chỉ tiêu); ngược lại
    None. So theo CỤM liền nhau, không theo từng từ rời ("tín" của "Công nghệ thông tin" + "chỉ" của "Chỉ tiêu" không
    giải thích "tín chỉ"). Giá trị facet không tính: đại lượng là thuộc tính, không phải giá trị."""
    words = _words(question, abbreviations)
    if not words:
        return None
    T = _Toks(words)
    q_at = [(i, 2) for i in T.has(("bao nhiêu",))] + [(i, 1) for i in T.has_one("mấy")]
    starts = [i + n for i, n in q_at]
    obj_at = [i for i in T.has(PLURAL_LIST_MARKERS)]
    if not starts and not obj_at:
        return None
    meta = get_meta(df, cfg, year_col)
    # "học mấy năm" / "học bao nhiêu năm": THỜI GIAN học, không phải cột Năm của bảng
    for i, n in q_at:
        if i > 0 and T.n[i - 1] == "hoc" and T.n[i + n:i + n + 1] == ["nam"]:
            return "nam hoc"
    phrases = []
    for c in df.columns:
        phrases.append(_norm_q(_split_camel(c)).split())
        phrases.append(_norm_q(c).split())
        phrases += [ph.split() for ph in meta.label_phr.get(c, [])]
    for _c, syn in (cfg.get("column_synonyms") or {}).items():
        phrases += [_norm_q(x).split() for x in (syn or []) if isinstance(x, str)]
    phrases += [_norm_q(n).split() for n in meta.nouns]
    phrases = [p for p in phrases if p]

    def in_table(seq):
        n = len(seq)
        return any(p[k:k + n] == seq for p in phrases for k in range(len(p) - n + 1))

    def named_with_table_phrase(w, at):
        # từ đo lường đã được người hỏi gắn với một cụm của bảng ở CHỖ KHÁC trong câu ("nhiều NHÓM xét tuyển XTKH nhất và có
        # bao nhiêu nhóm": "nhóm" = nhóm xét tuyển) -> thuộc bảng
        return any(k != at and T.n[k] == w and (in_table(T.n[k + 1:k + 3]) or in_table(T.n[k + 1:k + 2]))
                   for k in range(len(T.n) - 1))

    for st in sorted(set(starts)):
        m = [t for t in T.n[st:st + 2]]
        while m and m[-1] in _MEASURE_TAIL:
            m.pop()
        if not m or m[0] in _MEASURE_TAIL or m[0].isdigit() or (meta.year_col and m[0] == "nam"):
            continue
        if in_table(m) or in_table(m[:1]) or named_with_table_phrase(m[0], st):
            continue
        return " ".join(m)
    # đại lượng ĐỨNG TRƯỚC "(là / có / được) bao nhiêu" ở cuối câu ("ngành X tổng số tín chỉ bao nhiêu"): 2 từ ngay trước,
    # không phải phần của tên thực thể / giá trị facet (vd "điểm chuẩn ngành kế toán là bao nhiêu": "kế toán" là tên -> bỏ qua)
    names = [_norm_q(str(v)).split() for c in meta.name_cols for v in df[c].dropna().astype(str).unique()]
    names += [list(nt) for fc in meta.facets.values() for nt, _v, _d, _a in fc.forms]

    def in_names(seq):
        n = len(seq)
        return any(p[k:k + n] == seq for p in names for k in range(len(p) - n + 1))

    for i, n in q_at:
        if any(t not in _MEASURE_TAIL for t in T.n[i + n:]):
            continue                                            # sau từ hỏi còn nội dung -> đã xét ở trên
        j = i
        while j > 0 and T.n[j - 1] in ("la", "co", "duoc", "khoang", "tong", "so"):
            j -= 1
        m = [t for t in T.n[max(0, j - 2):j]]
        if len(m) < 2 or any(t.isdigit() for t in m) or (meta.year_col and "nam" in m):
            continue
        if any(t in _MEASURE_TAIL or t in _MEASURE_VERBS for t in m):
            continue                         # "… lấy bao nhiêu", "… thì được bao nhiêu": động từ / hư từ, không phải đại lượng
        if in_table(m) or in_names(m):
            continue
        return " ".join(m)
    # ĐỐI TƯỢNG được hỏi "(những / các) X gì / nào" ("IHME học những MÔN gì"): X phải là ĐẦU một cụm của bảng ("phương thức",
    # "điểm", "tổ hợp"); X chỉ là từ giữa/cuối của nhãn ("môn" trong "Tổ hợp môn xét tuyển") thì chỉ thuộc bảng khi câu có phần
    # còn lại của cụm ("tổ hợp", "xét tuyển") hoặc động từ tuyển sinh ngay trước ("thi / xét những môn gì")
    def head_of_table(seq):
        return any(p[:len(seq)] == seq for p in phrases)

    def rest_of_phrase_in_q(seq, at):
        for p in phrases:
            for k in range(len(p) - len(seq) + 1):
                if p[k:k + len(seq)] == seq:
                    others = [w for w in p[:k] + p[k + len(seq):] if w not in _MEASURE_TAIL]
                    if others and any(w in T.n[:at] + T.n[at + len(seq):] for w in others):
                        return True
        return False

    ent_names = [_norm_q(str(v)).split() for c in meta.name_cols for v in df[c].dropna().astype(str).unique()]
    facet_vals = [list(nt) for fc in meta.facets.values() for nt, _v, _d, _a in fc.forms]

    def facet_named(seq, at):            # giá trị facet ("Môn Toán hệ số 2") chỉ tính khi câu nêu tiếp phần sau LIỀN SAU ("môn toán")
        n = len(seq)
        return any(len(p) > n and p[:n] == seq and T.n[at:at + n + 1] == p[:n + 1] for p in facet_vals)

    for i in obj_at:
        j = i + 1
        k = j
        while k < len(T.n) and k - j < 2 and T.n[k] not in ("gi", "nao"):
            k += 1
        if k >= len(T.n) or T.n[k] not in ("gi", "nao") or k == j:
            continue
        x = T.n[j:k]
        if (any(t.isdigit() for t in x) or any(p[:len(x)] == x for p in ent_names) or head_of_table(x)
                or head_of_table(x[:1]) or facet_named(x, j)):
            continue
        if i > 0 and T.n[i - 1] in ("thi", "xet", "tuyen", "khoi"):
            continue
        if not in_table(x) or rest_of_phrase_in_q(x, j):
            continue                                  # X không phải từ của bảng -> các cổng khác xét; hoặc đã nêu đủ cụm
        return " ".join(x)
    return None


def asked_columns(df: pd.DataFrame, cfg: dict, question: str, year_col: Optional[str] = None,
                  abbreviations: Optional[dict] = None) -> list:
    """[gioithieu] Các cột mà câu hỏi NHẮC tới (nhãn cột kể cả "mã/tên …", `column_synonyms`, giá trị facet; bản thân
    tên thực thể không phải là nhãn cột nên không tính). Rỗng = câu không hỏi thuộc tính nào bảng có."""
    meta = get_meta(df, cfg, year_col)
    toks = _norm_q(" ".join(_words(question, abbreviations))).split()
    skip = set()
    found = []

    def _has(phrase: str) -> bool:
        sub = tuple(_norm_q(phrase).split())
        return bool(sub) and bool(_find_sub(toks, sub, [False] * len(toks)))

    for c in df.columns:
        if c in skip:
            continue
        phr = list(meta.label_phr.get(c) or []) + list((cfg.get("column_synonyms") or {}).get(c) or [])
        if any(_has(p) for p in phr):
            found.append(c)
    for c, fc in meta.facets.items():
        if c not in found and c not in skip and any(_find_sub(toks, nt, [False] * len(toks)) for nt, _v, _d, _a in fc.forms):
            found.append(c)
    return found
