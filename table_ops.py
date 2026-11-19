"""[GĐ-B5] Phép tính TỔNG QUÁT trên bảng bằng CODE (không LLM) cho câu đếm/so sánh/
cao nhất-thấp nhất/trung bình — trước khi giao pandas agent (agent không ổn định:
cùng câu ra kết quả khác nhau, trộn điểm nhân hệ số, in Series thô).

Chống overfit: KHÔNG có tên bảng/cột cụ thể. Mọi thứ lấy từ registry:
  - column_labels, name_columns, primary_key, entity_nouns;
  - comparison_defaults (tùy chọn, theo bảng):
      group_column        cột "phương thức": chỉ so sánh trong CÙNG giá trị
      default_group_value giá trị mặc định khi câu hỏi không nêu (vd "Chuẩn")
      default_group_note  câu ghi chú kèm khi dùng mặc định
      group_aliases       {cụm từ: giá trị | "TIỀN_TỐ*"} (vd "xét tuyển kết hợp": "XTKH*")
      cross_entity_exclude_nonnull  [cột]: khi so GIỮA các thực thể, bỏ dòng có giá
                          trị ở cột này (vd điểm đã nhân hệ số môn)
      cross_entity_exclude_note     câu ghi chú khi đã bỏ các dòng đó
KHÔNG chắc cách hiểu câu hỏi -> trả None để caller giao agent như cũ.

Module thuần (pandas + normalize_vn) để unit test không cần Ollama/FAISS.
"""
from __future__ import annotations

import re
from typing import Optional

import pandas as pd

import patterns
from multi_entity_matcher import normalize_vn, _contains_word, DEFAULT_WEAK_KEY_STOPWORDS
from direct_answer import requested_columns, _label_phrases, _fmt, _is_empty

YEAR_COL_DEFAULT = "Nam"
MAX_KW = ("cao nhat", "lon nhat", "nhieu nhat", "dung dau")
MIN_KW = ("thap nhat", "nho nhat", "it nhat")
CMP_KW = ("cao hon", "thap hon", "nhieu hon", "it hon", "lon hon", "nho hon",
          "so sanh", "chenh lech")
AVG_KW = ("trung binh",)
# "nhiều nhóm XTKH nhất": tính từ và "nhất" tách rời (tối đa 4 từ ở giữa)
_MAX_SPLIT_RE = re.compile(r"\b(?:cao|lon|nhieu)\b(?:\s+\w+){1,4}?\s+nhat\b")
_MIN_SPLIT_RE = re.compile(r"\b(?:thap|nho|it)\b(?:\s+\w+){1,4}?\s+nhat\b")
_COUNT_RE = re.compile(r"\b(?:co\s+)?(?:bao nhieu|may)\s+(\w+(?:\s+\w+)?)")
_THRESH_RE = re.compile(
    r"\b(tren|duoi|tu|lon hon|nho hon|cao hon|thap hon|it nhat|toi thieu|khong qua)\s+"
    r"(\d+(?:[.,]\d+)?)\s*(?:diem\s*)?(tro len|tro xuong)?")
# Từ ngữ pháp/hỏi được phép còn lại trong câu (ngoài từ vựng bảng). Bổ sung qua
# general_config.json: matcher.table_ops_stopwords.
# [G2c] Chỉ từ ngữ pháp / từ hỏi CHUNG ở đây; từ của miền dữ liệu cụ thể (vd "điểm", "thpt", "xét tuyển") nằm trong
# general_config.json -> matcher.table_ops_stopwords (thêm bảng mới không phải sửa code).
_OPS_STOPWORDS = set(DEFAULT_WEAK_KEY_STOPWORDS) | set(
    "nao co cao thap nhat hon lon nho nhieu it so sanh chenh lech trung binh bao may "
    "theo trong nhom tat ca cac giua hai 2 ca deu dat tren duoi tu tro len xuong muc "
    "nguoi bang khi luc dung dau toi thieu khong qua tong so luong dem tang giam thuoc ve".split())
DEFAULT_MAX_COMPARE_ENTITIES = 6
# [dinhtuyen-T1] xu hướng nhiều năm của 1 thực thể ("biến động thế nào từ 2022 đến 2026")
TREND_KW = ("bien dong", "xu huong", "dien bien", "thay doi", "qua cac nam", "qua tung nam", "nhung nam gan day",
            "may nam gan day", "cac nam gan day", "vi sao", "tai sao", "nam nao cao nhat", "nam nao thap nhat")
_TREND_OK = set("bien dong xu huong dien thay doi qua nam gan day vi sao tai han den toi".split())
# [p1p4] năm tương đối: "3 năm gần nhất (có dữ liệu)", "ba năm qua"; "những năm gần đây", "qua các năm" (= mọi năm có dữ liệu)
_NUM_WORDS = {"hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}
_REL_N_RE = re.compile(r"\b(\d{1,2}|hai|ba|bon|nam|sau|bay|tam|chin|muoi) nam (?:gan (?:nhat|day)|qua|vua qua|cuoi)"
                       r"(?: co du lieu)?\b")
_REL_ALL_RE = re.compile(r"\b(?:qua cac nam|qua tung nam|(?:nhung|cac|may) nam gan day)(?: co du lieu)?\b")
_TREND_OK_P1P4 = set("hay hoac doan giai".split())      # "tăng HAY giảm", "GIAI ĐOẠN 2018 đến 2022"
_TREND_OK_P1P4 |= {"chenh", "nhau"}                     # [adtq] "… thấp nhất, CHÊNH NHAU bao nhiêu"


# [adtq] "năm nào (điểm chuẩn) cao nhất / thấp nhất": hỏi theo NĂM của 1 thực thể (cho phép chen ≤ 3 từ, vd nhãn cột)
_YEAR_EXTREME_RE = re.compile(r"\bnam nao(?: \w+){0,3} (?:cao|thap|lon|nho) nhat\b")


def has_trend_intent(question: str) -> bool:
    q = _norm_q(question)
    return _has_any(q, TREND_KW) or bool(_YEAR_EXTREME_RE.search(q))


def _norm_q(question: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalize_vn(question))).strip()


def _has_any(q: str, kws) -> bool:
    return any(_contains_word(q, k) for k in kws)


def _label(labels: dict, c: str) -> str:
    return labels.get(c, c)


def _strip_phrases(q: str, phrases) -> str:
    for p in sorted({p for p in phrases if p}, key=len, reverse=True):
        q = re.sub(r"\b" + re.escape(p) + r"\b", " ", q)
    return re.sub(r"\s+", " ", q).strip()


def detect_group_values(question: str, df: pd.DataFrame, cfg: dict) -> Optional[list]:
    """Giá trị của group_column mà câu hỏi nêu (vd ['XTKH1'], mọi XTKH*, ['Chuẩn']),
    None nếu không nêu. Bỏ nhãn cột khỏi câu trước khi dò (để 'điểm chuẩn' không bị
    hiểu là phương thức 'Chuẩn')."""
    comp = cfg.get("comparison_defaults") or {}
    gcol = comp.get("group_column")
    if not gcol or gcol not in df.columns:
        return None
    labels = cfg.get("column_labels") or {}
    label_phrases = [p for c in labels for p in _label_phrases(labels[c])]
    q = " " + _strip_phrases(_norm_q(question), label_phrases) + " "
    values = [str(v) for v in df[gcol].dropna().unique()]

    def expand(spec: str) -> list:
        if spec.endswith("*"):
            pre = normalize_vn(spec[:-1])
            return [v for v in values if normalize_vn(v).startswith(pre)]
        return [v for v in values if normalize_vn(v) == normalize_vn(spec)]

    found: list = []
    for alias, spec in sorted((comp.get("group_aliases") or {}).items(), key=lambda x: -len(x[0])):
        a = normalize_vn(alias)
        if a and _contains_word(q, a):
            found += [v for v in expand(spec) if v not in found]
            q = q.replace(f" {a} ", " ")
    for v in sorted(values, key=len, reverse=True):
        nv = normalize_vn(v)
        if nv and _contains_word(q, nv) and v not in found:
            found.append(v)
    # tiền tố chung của >= 2 giá trị (vd "xtkh" -> XTKH1..XTKH6)
    for w in q.split():
        if len(w) >= 3 and not any(_contains_word(normalize_vn(f), w) for f in found):
            pref = [v for v in values if normalize_vn(v).startswith(w) and normalize_vn(v) != w]
            if len(pref) >= 2:
                found += [v for v in pref if v not in found]
    return sorted(found, key=lambda v: (len(v), v)) or None


def _target_column(q: str, df: pd.DataFrame, cfg: dict, year_col: str) -> Optional[str]:
    """Cột đối tượng của câu "X nào" (vd "ngành nào" -> tên ngành, "năm nào" -> năm)."""
    labels = cfg.get("column_labels") or {}
    name_cols = [c for c in (cfg.get("name_columns") or []) if c in df.columns]
    nouns = [normalize_vn(n) for n in (cfg.get("entity_nouns") or [])]
    comp = cfg.get("comparison_defaults") or {}
    gcol = comp.get("group_column") if comp.get("group_column") in df.columns else None
    gnouns = [normalize_vn(n) for n in (comp.get("group_nouns") or [])]
    for m in re.finditer(r"\b(\w+(?:\s+\w+)?)\s+nao\b", q):
        phrase = m.group(1)
        last = phrase.split()[-1]
        for n in sorted(nouns, key=len, reverse=True):
            if phrase.endswith(n) and name_cols:
                return name_cols[0]
        for n in sorted(gnouns, key=len, reverse=True):     # "nhóm nào" -> cột phương thức
            if gcol and (phrase == n or phrase.endswith(" " + n)):
                return gcol
        for c in df.columns:
            for p in _label_phrases(labels.get(c, c)):
                if p and (phrase.endswith(p) or last == p):
                    return c
        if last == normalize_vn(year_col):
            return year_col
    return None


def _leftover_ok(q: str, cfg: dict, vocab: set, extra_ok: set, extra_stop=None) -> bool:
    """Mọi token nội dung còn lại đều thuộc từ vựng bảng/từ hỏi -> hiểu được câu hỏi.
    Còn token lạ (vd 'học phí', 'việc làm') -> tiêu chí ngoài bảng -> không tự tính."""
    stop = _OPS_STOPWORDS | {normalize_vn(w) for w in (extra_stop or []) if isinstance(w, str)}
    for w in q.split():
        if w.isdigit() or w in stop or w in vocab or w in extra_ok:
            continue
        return False
    return True


def _single_word_measure(q: str, numeric: list, labels: dict) -> list:
    """[GĐ-B8 A1] Từ ĐẦU của nhãn cột số (>= 4 ký tự, vd "điểm" của "Điểm chuẩn") được nhận
    là cột đó KHI chỉ khớp đúng 1 cột số. Mơ hồ (khớp >= 2 cột) -> [] (không đoán)."""
    hits = []
    for c in numeric:
        words = normalize_vn(labels.get(c, c)).split()
        if words and len(words[0]) >= 4 and _contains_word(q, words[0]):
            hits.append(c)
    return hits if len(hits) == 1 else []


_bigram_cache: dict = {}


def _table_bigrams(df: pd.DataFrame, cfg: dict) -> set:
    """Cặp từ liền nhau (đã normalize) có trong tên cột, nhãn, giá trị danh mục, danh từ
    thực thể, alias nhóm của bảng."""
    key = (id(df), len(df), id(cfg))
    if key in _bigram_cache:
        return _bigram_cache[key]
    texts = list(df.columns) + list((cfg.get("column_labels") or {}).values())
    texts += list(cfg.get("entity_nouns") or [])
    texts += list(((cfg.get("comparison_defaults") or {}).get("group_aliases") or {}).keys())
    for c in df.columns:
        try:
            if df[c].nunique(dropna=True) <= 300:
                texts += [str(v) for v in df[c].dropna().unique()]
        except Exception:
            pass
    out = set()
    for t in texts:
        w = _norm_q(str(t)).split()
        out |= {f"{a} {b}" for a, b in zip(w, w[1:])}
    _bigram_cache[key] = out
    return out


def _has_unknown_phrase(q: str, df: pd.DataFrame, cfg: dict, extra_stop=None) -> bool:
    """[GĐ-B8] Có cụm 2 từ (liền nhau, không phải từ hỏi) KHÔNG thuộc từ vựng bảng -> câu hỏi
    nói về thứ bảng không có (vd "học phí", "tỷ lệ việc làm") -> không dùng cột mặc định.
    Kiểm theo CẶP từ vì từng từ lẻ ("học", "phí") hay trùng tên ngành."""
    # tên trường bỏ theo CỤM (không coi "học" là từ hỏi — "học phí" phải giữ nguyên cặp)
    for org in ("truong dai hoc kinh te quoc dan", "dai hoc kinh te quoc dan", "truong dai hoc",
                "dai hoc", "kinh te quoc dan"):
        q = re.sub(r"\b" + org + r"\b", " . ", q)
    stop = (_OPS_STOPWORDS - {"truong", "dai", "hoc"}) | {
        normalize_vn(w) for w in (extra_stop or []) if isinstance(w, str)}
    # danh từ thực thể ("ngành") là chỗ ngắt THEO CỤM: "ngành Kinh tế" không tạo cặp "ngành
    # kinh"; nhưng "học" (của "ngành học") không được tách lẻ ra khỏi "học phí"
    for n in sorted((_norm_q(x) for x in (cfg.get("entity_nouns") or [])), key=len, reverse=True):
        if n:
            q = re.sub(r"\b" + re.escape(n) + r"\b", " . ", q)
    bigrams = _table_bigrams(df, cfg)
    run: list = []
    for w in q.split() + ["."]:
        if w.isdigit() or w in stop or w == ".":
            if any(f"{a} {b}" not in bigrams for a, b in zip(run, run[1:])):
                return True
            run = []
        else:
            run.append(w)
    return False


def _default_measure(comp: dict, numeric: list) -> Optional[str]:
    dm = (comp or {}).get("default_measure")
    return dm if dm in numeric else None


def _fmt_list(xs: list) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " và " + xs[-1]


def try_answer(df_full: pd.DataFrame, cfg: dict, question: str, entity_pks=(),
               vocab: Optional[set] = None, year_col: str = YEAR_COL_DEFAULT,
               extra_stopwords=None, max_rows: int = 20, relative_years: bool = False) -> Optional[dict]:
    """Trả {"op": ..., "text": markdown} hoặc None (giao agent như cũ). relative_years [p1p4]: hiểu năm tương đối của 1
    thực thể ("3 năm gần nhất", "qua các năm") + bỏ mô tả thang điểm; mặc định False = hành vi cũ."""
    if df_full is None or df_full.empty:
        return None
    q = _norm_q(question)
    labels = cfg.get("column_labels") or {}
    pk = cfg.get("primary_key")
    name_cols = [c for c in (cfg.get("name_columns") or []) if c in df_full.columns]
    if not name_cols or pk not in df_full.columns:
        return None
    name_col = name_cols[0]
    comp = cfg.get("comparison_defaults") or {}
    gcol = comp.get("group_column") if comp.get("group_column") in df_full.columns else None

    # Năm: số dạng năm mà bộ nhận diện không bắt được (vd 2030) -> không đoán.
    if re.findall(r"\b(?:19|20)\d{2}\b", question) and not patterns.extract_years(question):
        return None
    years = [int(y) for y in patterns.extract_years(question)]
    has_year = year_col in df_full.columns
    if years and (not has_year or not set(years) & set(df_full[year_col].dropna().astype(int))):
        return None

    numeric = [c for c in df_full.columns
               if c not in (year_col, pk) and pd.api.types.is_numeric_dtype(df_full[c])]
    measures = requested_columns(question, numeric, labels, cfg.get("column_synonyms"))
    if not measures:
        measures = _single_word_measure(q, numeric, labels)      # [GĐ-B8 A1] "điểm" -> Điểm chuẩn
    default_measure_used = False
    rel_trend = False
    if relative_years:
        # [p1p4] "thang 30 / thang điểm 40" chỉ là mô tả thang điểm (đã có cột ghi chú hệ số + loại trừ khi so) -> bỏ khỏi câu
        q, n_scale = re.subn(r"\bthang(?: diem)? \d{2,3}\b", " ", q)
        if n_scale and not measures and _default_measure(comp, numeric):
            measures = [_default_measure(comp, numeric)]          # "thang 30" = nói về điểm (cột số mặc định)
        # [p1p4] năm TƯƠNG ĐỐI của 1 thực thể: "3 năm gần nhất (có dữ liệu)", "những năm gần đây", "qua các năm" -> các năm
        # CÓ DỮ LIỆU của chính thực thể đó (cột số mặc định không rỗng, phương thức mặc định) — không đoán năm hiện tại
        pks1 = list(dict.fromkeys(str(p) for p in (entity_pks or [])))
        m = _REL_N_RE.search(q)
        m_all = None if m else _REL_ALL_RE.search(q)
        if (m or m_all) and not years and has_year and len(pks1) == 1:
            d0 = df_full[df_full[pk].astype(str) == pks1[0]]
            if gcol and comp.get("default_group_value") is not None and not detect_group_values(question, df_full, cfg):
                d0 = d0[d0[gcol].astype(str) == str(comp["default_group_value"])]
            mcol = (measures[0] if len(measures) == 1 else _default_measure(comp, numeric))
            if mcol in d0.columns:
                d0 = d0[d0[mcol].notna()]
            ys = sorted({int(y) for y in d0[year_col].dropna()}, reverse=True)
            n = (int(m.group(1)) if m.group(1).isdigit() else _NUM_WORDS.get(m.group(1), 0)) if m else len(ys)
            if n >= 2 and len(ys) >= 2:
                years = sorted(ys[:n])
                q = (q[:(m or m_all).start()] + " " + q[(m or m_all).end():]).strip()
                rel_trend = True
        # [adtq] "năm nào (điểm chuẩn) cao nhất, năm nào thấp nhất (, chênh bao nhiêu)" KHÔNG nêu năm = mọi năm có dữ liệu
        elif (not years and has_year and len(pks1) == 1 and _YEAR_EXTREME_RE.search(q)
              and _has_any(q, MAX_KW) and _has_any(q, MIN_KW)):
            d0 = df_full[df_full[pk].astype(str) == pks1[0]]
            if gcol and comp.get("default_group_value") is not None and not detect_group_values(question, df_full, cfg):
                d0 = d0[d0[gcol].astype(str) == str(comp["default_group_value"])]
            mcol = (measures[0] if len(measures) == 1 else _default_measure(comp, numeric))
            if mcol in d0.columns:
                d0 = d0[d0[mcol].notna()]
            ys = sorted({int(y) for y in d0[year_col].dropna()})
            if len(ys) >= 2:
                years, rel_trend = ys, True
    is_max = _has_any(q, MAX_KW) or bool(_MAX_SPLIT_RE.search(q))
    is_min = _has_any(q, MIN_KW) or bool(_MIN_SPLIT_RE.search(q))
    is_cmp, is_avg = _has_any(q, CMP_KW), _has_any(q, AVG_KW)
    count_m = _COUNT_RE.search(q)

    # Câu hiểu được? (token lạ -> agent)
    ent_tokens = set()
    entity_pks = [str(p) for p in (entity_pks or [])]
    ents = df_full[df_full[pk].astype(str).isin(entity_pks)] if entity_pks else df_full.iloc[0:0]
    for v in ents[name_cols].astype(str).values.ravel().tolist() + entity_pks:
        ent_tokens |= set(_norm_q(v).split())
    label_tokens = {w for c in df_full.columns for w in _norm_q(labels.get(c, c)).split()}
    noun_tokens = {w for n in (cfg.get("entity_nouns") or []) for w in _norm_q(n).split()}
    alias_tokens = {w for a in (comp.get("group_aliases") or {}) for w in _norm_q(a).split()}
    if gcol:   # tiền tố chung của giá trị nhóm (vd "xtkh" của XTKH1..6)
        gnorm = [normalize_vn(str(v)) for v in df_full[gcol].dropna().unique()]
        alias_tokens |= {w for w in q.split() if len(w) >= 3 and any(g.startswith(w) for g in gnorm)}
    is_trendw = _has_any(q, TREND_KW) or rel_trend or bool(_YEAR_EXTREME_RE.search(q))
    hilo_hint = bool(relative_years and is_max and is_min)       # [p1p4] "năm nào cao nhất … so với năm thấp nhất"
    trend_ok = (_TREND_OK | (_TREND_OK_P1P4 if relative_years else set())) if (is_trendw or hilo_hint) else set()
    if not _leftover_ok(q, cfg, vocab or set(),
                        ent_tokens | label_tokens | noun_tokens | alias_tokens | trend_ok,
                        extra_stopwords):
        return None

    group_vals = detect_group_values(question, df_full, cfg)
    notes: list = []
    excluded: list = []      # các dòng bị loại (để nêu rõ khi ít)

    def base_rows(cross_entity: bool, restrict_entities: bool = True,
                  apply_default_group: bool = True) -> pd.DataFrame:
        """cross_entity=True: các dòng sẽ được SO VỚI NHAU (giữa ngành hoặc giữa năm)
        -> bỏ dòng loại trừ (vd điểm nhân hệ số) và ghi chú."""
        d = df_full
        if restrict_entities and entity_pks:
            d = d[d[pk].astype(str).isin(entity_pks)]
        if years and has_year:
            d = d[d[year_col].astype("Int64").isin(years)]
        if gcol:
            if group_vals:
                d = d[d[gcol].astype(str).isin(group_vals)]
            elif apply_default_group and comp.get("default_group_value") is not None:
                d = d[d[gcol].astype(str) == str(comp["default_group_value"])]
                if comp.get("default_group_note"):
                    notes.append(comp["default_group_note"])
        if cross_entity:
            excl_cols = [c for c in (comp.get("cross_entity_exclude_nonnull") or []) if c in d.columns]
            # Câu hỏi nhắc đích danh cột đó (vd "hệ số") -> người dùng muốn xem, không bỏ
            asked_excl = [c for c in excl_cols
                          if any(_contains_word(q, p) for p in _label_phrases(labels.get(c, c)))]
            for c in excl_cols:
                if c in asked_excl:
                    continue
                mask = d[c].map(_is_empty)
                if (~mask).any():
                    excluded.append((c, d[~mask]))
                    d = d[mask]
                    if comp.get("cross_entity_exclude_note"):
                        notes.append(comp["cross_entity_exclude_note"])
        return d

    def finish(op: str, text: str) -> dict:
        uniq = []
        for n in notes:
            if n not in uniq:
                uniq.append(n)
        if uniq:
            text += "\n\n" + "\n".join(f"*Ghi chú: {n}*" for n in uniq)
        return {"op": op, "text": text}

    target = _target_column(q, df_full, cfg, year_col)
    if target is None:
        target = year_col if (len(entity_pks) == 1 and has_year) else name_col

    # ---------------- (1) So sánh 2..N thực thể ----------------
    n_ent = len(set(entity_pks))
    if 2 <= n_ent <= _max_compare(cfg) and is_cmp and not (is_max or is_min):
        if (not measures and _default_measure(comp, numeric)
                and not _has_unknown_phrase(q, df_full, cfg, extra_stopwords)):
            measures = [_default_measure(comp, numeric)]
            notes.append(f"Tính theo {_label(labels, measures[0]).lower()}.")
        if len(measures) != 1:
            return None
        meas = measures[0]
        cmp_fn = _compare_two if n_ent == 2 else _compare_many        # 2 thực thể: giữ NGUYÊN đầu ra cũ
        return cmp_fn(df_full, cfg, q, list(dict.fromkeys(entity_pks)), meas, years, group_vals, comp,
                      name_col, pk, gcol, year_col, labels, notes, finish, max_rows)

    # ---------------- (1b) [cq1] 1 thực thể, so 2 năm ("So sánh điểm chuẩn ngành X năm 2025 và năm 2024", "… tăng hay giảm …") ----
    is_trend = _has_any(q, ("tang hay giam", "tang hoac giam", "tang", "giam"))
    if n_ent == 1 and has_year and len(set(years)) == 2 and (is_cmp or is_trend) and not (is_max or is_min):
        r = _compare_years(df_full, cfg, q, entity_pks[0], measures, numeric, sorted(set(years)), group_vals, comp,
                           name_col, pk, gcol, year_col, labels, notes, finish, extra_stopwords)
        if r is not None:
            return r

    # ---------------- (1c) [dinhtuyen-T1] 1 thực thể, xu hướng nhiều năm ----------------
    # [p1p4] "năm nào cao nhất VÀ chênh lệch so với năm thấp nhất" (1 thực thể, nêu khoảng năm) -> bảng xu hướng + chênh lệch
    hilo = bool(relative_years and is_max and is_min and target == year_col)
    if n_ent == 1 and has_year and (is_trendw or hilo) and len(set(years)) >= 2 and (not (is_max or is_min) or hilo):
        r = _trend_years(df_full, cfg, q, entity_pks[0], measures, numeric, sorted(set(years)), group_vals, comp,
                         name_col, pk, gcol, year_col, labels, notes, finish, extra_stopwords, hilo_diff=hilo)
        if r is not None:
            return r

    # ---------------- (2) Cao nhất / thấp nhất ----------------
    if (is_max or is_min) and not (is_max and is_min):
        cross = target in (name_col, pk)
        if target == gcol and not group_vals:
            return None                # so giữa các phương thức (thang điểm khác nhau) -> agent
        if target == year_col and len(years) == 1:
            return None                # "năm nào" nhưng chỉ nêu 1 năm -> không hiểu được
        if cross and entity_pks:
            return None                # "ngành nào" nhưng đã nêu tên ngành -> mơ hồ
        if cross and not years:
            return None                # "ngành nào cao nhất" không nêu năm -> để agent
        d = base_rows(cross_entity=bool(measures))
        if d.empty:
            return None
        if measures:
            if len(measures) != 1:
                return None
            meas = measures[0]
            return _extreme(d, cfg, meas, target, is_max, years, gcol, group_vals, name_col,
                            year_col, labels, entity_pks, finish, value_mode="value")
        # Không nêu cột số: "nhiều nhóm XTKH nhất" -> đếm số giá trị của cột nhóm
        if gcol and group_vals and (is_max or is_min) and target != gcol:
            return _extreme(d, cfg, gcol, target, is_max, years, gcol, group_vals, name_col,
                            year_col, labels, entity_pks, finish, value_mode="count_distinct")
        # [GĐ-B8 A2] "ngành nào cao nhất" (không nêu cột) -> cột mặc định của registry, nói rõ
        dm = _default_measure(comp, numeric)
        if dm and not _has_unknown_phrase(q, df_full, cfg, extra_stopwords):
            notes.insert(0, f"Tính theo {_label(labels, dm).lower()}.")
            d = base_rows(cross_entity=True)
            if d.empty:
                return None
            return _extreme(d, cfg, dm, target, is_max, years, gcol, group_vals, name_col,
                            year_col, labels, entity_pks, finish, value_mode="value")
        return None

    # ---------------- (3) Đếm số thực thể ----------------
    if count_m and not is_cmp:
        noun = count_m.group(1)
        nouns = [normalize_vn(n) for n in (cfg.get("entity_nouns") or [])]
        if not any(noun == n or noun.startswith(n + " ") or noun.split()[0] == n for n in nouns):
            return None
        if entity_pks:
            return None
        d = base_rows(cross_entity=False, apply_default_group=False)
        th = _THRESH_RE.search(q)
        if th:
            if len(measures) != 1:
                return None
            meas = measures[0]
            d = base_rows(cross_entity=True)
            val = float(th.group(2).replace(",", "."))
            kw, tail = th.group(1), th.group(3) or ""
            if kw in ("tren", "lon hon", "cao hon"):
                d, cond = d[d[meas] > val], f"{_label(labels, meas).lower()} trên {_fmt(val)}"
            elif kw in ("duoi", "nho hon", "thap hon"):
                d, cond = d[d[meas] < val], f"{_label(labels, meas).lower()} dưới {_fmt(val)}"
            elif kw in ("tu", "it nhat", "toi thieu") and tail != "tro xuong":
                d, cond = d[d[meas] >= val], f"{_label(labels, meas).lower()} từ {_fmt(val)} trở lên"
            elif kw == "khong qua" or tail == "tro xuong":
                d, cond = d[d[meas] <= val], f"{_label(labels, meas).lower()} không quá {_fmt(val)}"
            else:
                return None
        elif measures or re.search(r"\d", re.sub(r"\b(?:19|20)\d{2}\b", "", q)):
            return None                # có tiêu chí số mà không hiểu -> agent
        else:
            cond = ""
        names = sorted(d[name_col].dropna().astype(str).unique())
        scope = []
        if years:
            scope.append(f"năm {_fmt_list(years)}")
        if gcol and (group_vals or (th and comp.get("default_group_value"))):
            scope.append(f"{_label(labels, gcol).lower()} {_fmt_list(group_vals or [comp['default_group_value']])}")
        head = (f"Có **{len(names)}** {(cfg.get('entity_nouns') or ['mục'])[0]}"
                + (f" có {cond}" if cond else "")
                + (f" ({'; '.join(scope)})" if scope else "") + ".")
        if 0 < len(names) <= max_rows:
            head += "\n\n" + "\n".join(f"- {n}" for n in names)
        return finish("count", head)

    # ---------------- (4) Trung bình ----------------
    if is_avg and len(measures) == 1 and not (is_max or is_min or is_cmp):
        meas = measures[0]
        d = base_rows(cross_entity=True)
        vals = d[meas].dropna()
        if vals.empty:
            return None
        who = (_fmt_list(sorted(d[name_col].dropna().astype(str).unique()))
               if entity_pks else f"các {(cfg.get('entity_nouns') or ['mục'])[0]}")
        scope = f" năm {_fmt_list(years)}" if years else (
            f" các năm {_fmt_list(sorted(d[year_col].dropna().astype(int).unique()))}" if has_year else "")
        grp = ""
        if gcol:
            gv = sorted(d[gcol].dropna().astype(str).unique())
            if len(gv) > 1:
                return None            # trung bình trộn nhiều phương thức -> vô nghĩa
            grp = f" ({_label(labels, gcol).lower()} {gv[0]})" if gv else ""
        text = (f"{_label(labels, meas)} trung bình của {who}{scope}{grp} là "
                f"**{_fmt(round(float(vals.mean()), 2))}** (tính trên {len(vals)} giá trị).")
        if entity_pks and has_year and len(d) <= max_rows:
            used = d.dropna(subset=[meas])
            text += "\n\nGiá trị đã dùng: " + "; ".join(
                f"{_fmt(r[year_col])}: {_fmt(r[meas])}" for _, r in used.iterrows()) + "."
            ex = [f"{_fmt(r[year_col])}: {_fmt(r[meas])} ({r[c]})"
                  for c, xd in excluded for _, r in xd.iterrows() if not _is_empty(r[meas])]
            if ex and len(ex) <= max_rows:
                text += "\nKhông tính: " + "; ".join(ex) + "."
        return finish("avg", text)
    return None

# format kết quả trả về 1 dòng so sánh 2 năm khác nhau
def _compare_years(df_full, cfg, q, pk_val, measures, numeric, years, group_vals, comp, name_col, pk, gcol, year_col,
                   labels, notes, finish, extra_stopwords=None):
    """[cq1] 1 thực thể × 2 năm: giá trị từng năm + chênh lệch + tăng/giảm (0 LLM). Mỗi năm phải còn ĐÚNG 1 dòng sau khi lọc
    phương thức (mặc định / nêu trong câu) — nếu không → None (agent như cũ). Dòng có cột "không so trực tiếp được"
    (cross_entity_exclude_nonnull, vd điểm nhân hệ số) ở 1 trong 2 năm → nêu giá trị + ghi chú, KHÔNG tính chênh lệch."""
    if not measures:
        dm = _default_measure(comp, numeric)
        if not dm or _has_unknown_phrase(q, df_full, cfg, extra_stopwords):
            return None
        measures = [dm]
    if len(measures) != 1:
        return None
    meas = measures[0]
    d = df_full[df_full[pk].astype(str) == str(pk_val)]
    d = d[d[year_col].astype("Int64").isin(years)]
    if gcol:
        if group_vals:
            if len(group_vals) != 1:
                return None
            d = d[d[gcol].astype(str) == str(group_vals[0])]
        elif comp.get("default_group_value") is not None:
            d = d[d[gcol].astype(str) == str(comp["default_group_value"])]
            if comp.get("default_group_note"):
                notes.append(comp["default_group_note"])
    d = d.dropna(subset=[meas])
    per = {int(y): d[d[year_col].astype("Int64") == y] for y in years}
    if any(len(x) != 1 for x in per.values()):
        return None
    (y1, r1), (y2, r2) = [(y, per[y].iloc[0]) for y in years]
    v1, v2 = float(r1[meas]), float(r2[meas])
    name = str(r1[name_col])
    noun = (cfg.get("entity_nouns") or [""])[0]
    lab = _label(labels, meas)
    grp = f" ({_label(labels, gcol).lower()} {r1[gcol]})" if gcol else ""
    excl = [c for c in (comp.get("cross_entity_exclude_nonnull") or []) if c in d.columns]
    marks = {y: [str(r[c]) for c in excl if not _is_empty(r[c])] for y, r in ((y1, r1), (y2, r2))}

    def val(y, v):
        return f"năm {y}: **{_fmt(v)}**" + (f" ({'; '.join(marks[y])})" if marks[y] else "")
    text = f"{lab} của {noun} **{name}**{grp} — {val(y1, v1)}; {val(y2, v2)}."
    if marks[y1] or marks[y2]:
        text += (f"\n\nHai năm **không so trực tiếp được** vì cách tính khác nhau ("
                 + "; ".join(f"{_label(labels, c).lower()}" for c in excl) + ").")
    else:
        diff = round(abs(v2 - v1), 4)
        if diff == 0:
            text += f"\n\nHai năm **bằng nhau**."
        else:
            hi, lo = (y2, y1) if v2 > v1 else (y1, y2)
            text += f"\n\nNăm {hi} **cao hơn** năm {lo} **{_fmt(diff)}**; từ {y1} sang {y2} {'tăng' if v2 > v1 else 'giảm'}."
    return finish("compare_years", text)


def _trend_years(df_full, cfg, q, pk_val, measures, numeric, years, group_vals, comp, name_col, pk, gcol, year_col,
                 labels, notes, finish, extra_stopwords=None, hilo_diff: bool = False):
    """[dinhtuyen-T1] 1 thực thể × nhiều năm: bảng giá trị từng năm (code), điểm đầu-cuối, năm cao/thấp nhất.
    Năm có cột "không so trực tiếp được" (vd điểm nhân hệ số) được nêu giá trị + ghi chú và KHÔNG vào phép so.
    Năm không có dữ liệu → nêu rõ. Mỗi năm phải còn ≤ 1 dòng sau khi lọc phương thức, nếu không → None (agent)."""
    if not measures:
        dm = _default_measure(comp, numeric)
        if not dm or _has_unknown_phrase(q, df_full, cfg, extra_stopwords):
            return None
        measures = [dm]
    if len(measures) != 1:
        return None
    meas = measures[0]
    d = df_full[df_full[pk].astype(str) == str(pk_val)]
    d = d[d[year_col].astype("Int64").isin(years)]
    if gcol:
        if group_vals:
            if len(group_vals) != 1:
                return None
            d = d[d[gcol].astype(str) == str(group_vals[0])]
        elif comp.get("default_group_value") is not None:
            d = d[d[gcol].astype(str) == str(comp["default_group_value"])]
            if comp.get("default_group_note"):
                notes.append(comp["default_group_note"])
    d = d.dropna(subset=[meas])
    if d.empty:
        return None
    per = {int(y): d[d[year_col].astype("Int64") == y] for y in years}
    if any(len(x) > 1 for x in per.values()):
        return None
    have = [y for y in years if len(per[y]) == 1]
    missing = [y for y in years if y not in have]
    if len(have) < 2:
        return None
    excl = [c for c in (comp.get("cross_entity_exclude_nonnull") or []) if c in d.columns]
    rows, comparable = [], []
    for y in have:
        r = per[y].iloc[0]
        mk = [str(r[c]) for c in excl if not _is_empty(r[c])]
        rows.append((y, float(r[meas]), mk))
        if not mk:
            comparable.append((y, float(r[meas])))
    name = str(per[have[0]].iloc[0][name_col])
    noun = (cfg.get("entity_nouns") or [""])[0]
    lab = _label(labels, meas)
    grp = f" ({_label(labels, gcol).lower()} {per[have[0]].iloc[0][gcol]})" if gcol else ""
    head = f"{lab} của {noun} **{name}**{grp} qua các năm {have[0]}–{have[-1]}:"
    table = ["| Năm | " + lab + " | Ghi chú |", "|---|---|---|"] + [
        f"| {y} | {_fmt(v)} | {'; '.join(mk)} |" for y, v, mk in rows]
    parts = [head + "\n\n" + "\n".join(table)]
    if missing:
        parts.append(f"Không có dữ liệu năm {_fmt_list(missing)}.")
    marked = [y for y, _v, mk in rows if mk]
    if marked:
        parts.append(f"Năm {_fmt_list(marked)} là {_label(labels, meas).lower()} **đã nhân hệ số** ("
                     + "; ".join(sorted({m for _y, _v, mk in rows for m in mk}))
                     + "), nên **không so trực tiếp** với các năm còn lại.")
    if len(comparable) >= 2:
        (ya, va), (yb, vb) = comparable[0], comparable[-1]
        hi = max(comparable, key=lambda x: x[1]); lo = min(comparable, key=lambda x: x[1])
        diff = round(vb - va, 4)
        trend = ("không đổi" if diff == 0 else f"{'tăng' if diff > 0 else 'giảm'} {_fmt(abs(diff))}")
        parts.append(f"Trong các năm so được: từ {ya} đến {yb} {trend}; cao nhất năm {hi[0]} ({_fmt(hi[1])}), "
                     f"thấp nhất năm {lo[0]} ({_fmt(lo[1])}).")
        if hilo_diff:
            parts.append(f"Chênh lệch giữa năm cao nhất và năm thấp nhất: **{_fmt(round(hi[1] - lo[1], 4))}**.")
    return finish("trend_years", "\n\n".join(parts))

# format kết quả trả về 1 dòng cho tính trung bình/max/min
# Ví dụ: "X trung bình của ... là ..."
def _extreme(d, cfg, meas, target, is_max, years, gcol, group_vals, name_col, year_col,
             labels, entity_pks, finish, value_mode):
    """Cao nhất/thấp nhất theo `target` (vd ngành / năm), TÁCH theo nhóm (phương thức)
    khi có nhiều nhóm — điểm các phương thức khác nhau không so trực tiếp."""
    word = ("cao nhất" if is_max else "thấp nhất") if value_mode == "value" else (
        "nhiều nhất" if is_max else "ít nhất")
    split_cols = []
    if gcol and value_mode == "value" and target != gcol and d[gcol].astype(str).nunique() > 1:
        split_cols.append(gcol)
    if years and len(years) > 1 and target != year_col and year_col in d.columns:
        split_cols.append(year_col)
    parts = []
    groups = [((), d)] if not split_cols else list(d.groupby(split_cols, sort=True))
    ent_name = ""
    if entity_pks:
        nm = d[name_col].dropna().astype(str).unique()
        ent_name = nm[0] if len(nm) == 1 else ""
    for key, g in groups:
        key = key if isinstance(key, tuple) else (key,)
        if value_mode == "value":
            agg = g.groupby(target)[meas].max() if is_max else g.groupby(target)[meas].min()
        else:
            agg = g.groupby(target)[meas].nunique()
        agg = agg.dropna()
        if agg.empty:
            continue
        best = agg.max() if is_max else agg.min()
        winners = [w for w, v in agg.items() if v == best]
        ctx = []
        for c, k in zip(split_cols, key):
            ctx.append(f"{_label(labels, c).lower()} {_fmt(k)}")
        if years and year_col not in split_cols and target != year_col:
            ctx.append(f"năm {_fmt_list(years)}")
        if value_mode == "value":
            if gcol and gcol not in split_cols and g[gcol].astype(str).nunique() == 1:
                ctx.append(f"{_label(labels, gcol).lower()} {g[gcol].astype(str).iloc[0]}")
            nouns = cfg.get("entity_nouns") or []
            subj = (nouns[0][:1].upper() + nouns[0][1:]) if (target == name_col and nouns) \
                else _label(labels, target)
            who = f" của **{ent_name}**" if ent_name and target != name_col else ""
            line = (f"{subj} có {_label(labels, meas).lower()}{who} {word}"
                    + (f" ({'; '.join(ctx)})" if ctx else "")
                    + f": **{_fmt_list([_fmt(w) for w in winners])}** — {_fmt(best)}")
            if target in (name_col, gcol) and len(agg) > 1:
                top = agg.sort_values(ascending=not is_max).head(5)
                line += "\n" + "\n".join(f"  - {_fmt(k)}: {_fmt(v)}" for k, v in top.items())
        else:
            vals = sorted(g[g[target].isin(winners)][meas].dropna().astype(str).unique())
            who = f", **{ent_name}**" if ent_name else ""
            more = "nhiều" if is_max else "ít"
            line = (f"{_label(labels, target)} {_fmt_list([f'**{_fmt(w)}**' for w in winners])}{who} có "
                    f"{more} {_label(labels, meas).lower()} nhất"
                    + (f" ({'; '.join(ctx)})" if ctx else "")
                    + f": **{int(best)}** ({_fmt_list(vals)}).")
            if len(agg) > 1:
                line += "\n" + "\n".join(f"  - {_fmt(k)}: {int(v)}" for k, v in agg.sort_index().items())
        parts.append(line)
    if not parts:
        return None
    text = parts[0] if len(parts) == 1 else "\n".join(f"- {p}" for p in parts)
    return finish("max" if is_max else "min", text)


def _max_compare(cfg: dict) -> int:
    v = (cfg.get("comparison_defaults") or {}).get("max_compare_entities", DEFAULT_MAX_COMPARE_ENTITIES)
    try:
        return max(2, int(v))
    except (TypeError, ValueError):
        return DEFAULT_MAX_COMPARE_ENTITIES


def _compare_many(df_full, cfg, q, entity_pks, meas, years, group_vals, comp, name_col, pk,
                  gcol, year_col, labels, notes, finish, max_rows):
    """[G2c] So sánh >= 3 thực thể — cùng quy tắc với _compare_two (đọc registry: cột đo, cột năm, group_column,
    cross_entity_exclude_nonnull), không có gì riêng của 1 bảng. Mỗi (năm, nhóm): liệt kê giá trị NGUYÊN VĂN từng
    thực thể, nêu cao nhất / thấp nhất + chênh lệch; dòng bị loại trừ ghi rõ lý do và không xếp hạng; thiếu dữ liệu
    nói rõ. Không chắc -> None (caller dùng đường cũ)."""
    d = df_full[df_full[pk].astype(str).isin(entity_pks)]
    if years and year_col in d.columns:
        d = d[d[year_col].astype("Int64").isin(years)]
    if gcol and group_vals:
        d = d[d[gcol].astype(str).isin(group_vals)]
    if d.empty:
        return None
    names = {}
    for p in entity_pks:
        nm = d[d[pk].astype(str) == p][name_col].dropna().astype(str)
        if not len(nm):      # [G2c] không có dòng trong năm/nhóm được hỏi -> lấy tên từ toàn bảng (không hiện mã trần)
            nm = df_full[df_full[pk].astype(str) == p][name_col].dropna().astype(str).iloc[::-1]
        names[p] = nm.iloc[0] if len(nm) else p
    dup = {n for n in names.values() if list(names.values()).count(n) > 1}
    names = {p: (f"{n} (mã {p})" if n in dup else n) for p, n in names.items()}   # trùng tên hiển thị -> kèm mã
    keys = [c for c in (year_col, gcol) if c and c in d.columns]
    excl_cols = [c for c in (comp.get("cross_entity_exclude_nonnull") or []) if c in d.columns
                 and not any(_contains_word(q, p) for p in _label_phrases(labels.get(c, c)))]
    pairs = list(d.groupby(keys, sort=True)) if keys else [((), d)]
    if len(pairs) > max_rows:
        return None
    lines, tops, skipped = [], [], False
    for key, g in pairs:
        key = key if isinstance(key, tuple) else (key,)
        ctx = " · ".join(_fmt(k) for k in key)
        vals, parts = {}, []
        for p in entity_pks:
            rows = g[g[pk].astype(str) == p]
            ok = rows
            for c in excl_cols:
                if len(ok):          # [G2c] DataFrame rỗng + mask rỗng -> pandas hiểu là chọn cột -> KeyError
                    ok = ok[ok[c].map(_is_empty).astype(bool)]
            if not ok[meas].dropna().empty:
                vals[p] = float(ok[meas].dropna().iloc[0])
                parts.append(f"{names[p]} {_fmt(vals[p])}")
            elif not rows[meas].dropna().empty:
                r = rows.dropna(subset=[meas]).iloc[0]
                why = "; ".join(str(r[c]) for c in excl_cols if not _is_empty(r[c]))
                parts.append(f"{names[p]} {_fmt(r[meas])}" + (f" ({why} — không so trực tiếp)" if why else ""))
                skipped = True
            else:
                parts.append(f"{names[p]} không có dữ liệu")
        if not vals:
            continue
        verdict = ""
        if len(vals) >= 2:
            hi_v, lo_v = max(vals.values()), min(vals.values())
            his = [names[p] for p in entity_pks if vals.get(p) == hi_v]
            los = [names[p] for p in entity_pks if vals.get(p) == lo_v]
            if hi_v == lo_v:
                verdict = " → bằng nhau"
            else:
                verdict = (f" → cao nhất **{', '.join(his)}**, thấp nhất **{', '.join(los)}** "
                           f"(chênh {_fmt(round(hi_v - lo_v, 2))})")
                tops.append(tuple(his))
        lines.append(f"- {ctx + ': ' if ctx else ''}{' — '.join(parts)}{verdict}")
    if not lines:
        return None
    lab = _label(labels, meas).lower()
    if tops and len(set(tops)) == 1 and len(tops[0]) == 1:
        head = f"**{tops[0][0]}** có {lab} cao nhất" + (" ở mọi mục so được" if len(tops) > 1 else "")
    elif tops:
        head = f"Kết quả so sánh {lab} khác nhau theo từng " + (" và ".join(_label(labels, k).lower() for k in keys) or "mục")
    else:
        head = f"Không có mục nào so sánh trực tiếp được {lab}"
    if keys:
        head += " (ghép cùng " + " và ".join(_label(labels, k).lower() for k in keys) + ")"
    head += ":"
    if skipped and comp.get("cross_entity_exclude_note"):
        notes.append(comp["cross_entity_exclude_note"])
    return finish("compare", head + "\n\n" + "\n".join(lines))


def _compare_two(df_full, cfg, q, entity_pks, meas, years, group_vals, comp, name_col, pk,
                 gcol, year_col, labels, notes, finish, max_rows):
    """So sánh 2 thực thể: ghép cặp CÙNG năm, CÙNG nhóm (phương thức); bỏ dòng loại trừ
    (vd nhân hệ số) và nói rõ cặp nào không so được."""
    d = df_full[df_full[pk].astype(str).isin(entity_pks)]
    if years and year_col in d.columns:
        d = d[d[year_col].astype("Int64").isin(years)]
    if gcol and group_vals:
        d = d[d[gcol].astype(str).isin(group_vals)]
    if d.empty:
        return None
    names = {}
    for p in entity_pks:
        nm = d[d[pk].astype(str) == p][name_col].dropna().astype(str)
        if not len(nm):      # [G2c] không có dòng trong năm/nhóm được hỏi -> lấy tên từ toàn bảng (không hiện mã trần)
            nm = df_full[df_full[pk].astype(str) == p][name_col].dropna().astype(str).iloc[::-1]
        names[p] = nm.iloc[0] if len(nm) else p
    keys = [c for c in (year_col, gcol) if c and c in d.columns]
    excl_cols = [c for c in (comp.get("cross_entity_exclude_nonnull") or []) if c in d.columns
                 and not any(_contains_word(q, p) for p in _label_phrases(labels.get(c, c)))]
    lines, wins, skipped = [], {p: 0 for p in entity_pks}, False
    pairs = list(d.groupby(keys, sort=True)) if keys else [((), d)]
    if len(pairs) > max_rows:
        return None
    for key, g in pairs:
        key = key if isinstance(key, tuple) else (key,)
        ctx = " · ".join(_fmt(k) for k in key)
        vals, reasons = {}, {}
        for p in entity_pks:
            rows = g[g[pk].astype(str) == p]
            ok = rows
            for c in excl_cols:
                if len(ok):          # [G2c] DataFrame rỗng + mask rỗng -> pandas hiểu là chọn cột -> KeyError
                    ok = ok[ok[c].map(_is_empty).astype(bool)]
            if not ok[meas].dropna().empty:
                vals[p] = float(ok[meas].dropna().iloc[0])
            elif not rows[meas].dropna().empty:
                r = rows.dropna(subset=[meas]).iloc[0]
                why = "; ".join(str(r[c]) for c in excl_cols if not _is_empty(r[c]))
                reasons[p] = f"{_fmt(r[meas])} ({why})" if why else _fmt(r[meas])
        if len(vals) == 2:
            a, b = entity_pks
            if vals[a] == vals[b]:
                verdict = "bằng nhau"
            else:
                hi = a if vals[a] > vals[b] else b
                wins[hi] += 1
                verdict = (f"**{names[hi]}** cao hơn "
                           f"{_fmt(round(abs(vals[a] - vals[b]), 2))}")
            lines.append(f"- {ctx}: {names[a]} {_fmt(vals[a])} — {names[b]} {_fmt(vals[b])} → {verdict}")
        elif reasons and (vals or len(reasons) == 2):
            skipped = True
            parts = [f"{names[p]} {_fmt(vals[p])}" for p in entity_pks if p in vals]
            parts += [f"{names[p]} {reasons[p]}" for p in entity_pks if p in reasons]
            lines.append(f"- {ctx}: {' — '.join(parts)} → không so trực tiếp (điểm đã nhân hệ số)")
        elif len(vals) == 1:
            p = next(iter(vals))
            other = [x for x in entity_pks if x != p][0]
            lines.append(f"- {ctx}: {names[p]} {_fmt(vals[p])} — {names[other]} không có dữ liệu")
    if not lines:
        return None
    a, b = entity_pks
    if wins[a] and not wins[b]:
        head = f"**{names[a]}** có {_label(labels, meas).lower()} cao hơn **{names[b]}** ở mọi cặp so được"
    elif wins[b] and not wins[a]:
        head = f"**{names[b]}** có {_label(labels, meas).lower()} cao hơn **{names[a]}** ở mọi cặp so được"
    elif wins[a] or wins[b]:
        head = f"Kết quả so sánh {_label(labels, meas).lower()} khác nhau theo từng cặp"
    else:
        head = f"Không có cặp nào so sánh trực tiếp được {_label(labels, meas).lower()}"
    head += " (ghép cặp cùng " + " và ".join(_label(labels, k).lower() for k in keys) + "):"
    if skipped and comp.get("cross_entity_exclude_note"):
        notes.append(comp["cross_entity_exclude_note"])
    return finish("compare", head + "\n\n" + "\n".join(lines))


# [q1] Câu CÓ/KHÔNG về một giá trị nhóm (vd "có xét tuyển bằng phương thức Đánh giá năng lực không") mà các dòng của
# ĐÚNG thực thể/năm đã lọc không có giá trị đó → trả lời 0-LLM: liệt kê giá trị nhóm thật có + dòng dữ liệu (trước:
# agent tự suy luận, eval #21 dao động "chưa có dữ liệu" / đúng). Chỉ dùng group_nouns ≥ 2 từ ("phương thức", "nhóm
# xét tuyển") — "nhóm" đơn quá chung ("nhóm ngành …"). Không chắc → None (caller giao agent như cũ).
_GROUP_PHRASE_STOP = set("khong ko hay hoac neu thi va voi cua nam la de duoc khi o tai cho nhu ma".split())
_GROUP_PHRASE_BAD = set("nao gi nhung cac may bao nhieu khac".split())
_YESNO_Q_RE = re.compile(r"\bco\b.*\bkhong\b|\bkhong\s*$")


def _orig_span(question: str, norm_tokens: list) -> str:
    words = re.findall(r"\w+", question)
    nw = [normalize_vn(w) for w in words]
    n = len(norm_tokens)
    for i in range(len(nw) - n + 1):
        if nw[i:i + n] == norm_tokens:
            return " ".join(words[i:i + n])
    return " ".join(norm_tokens)


def absent_group_value_answer(question: str, df: pd.DataFrame, cfg: dict,
                              year_col: str = YEAR_COL_DEFAULT) -> Optional[str]:
    comp = cfg.get("comparison_defaults") or {}
    gcol = comp.get("group_column")
    if df is None or df.empty or not gcol or gcol not in df.columns:
        return None
    q = _norm_q(question)
    if not _YESNO_Q_RE.search(q):
        return None
    pk = cfg.get("primary_key")
    if pk in df.columns and df[pk].astype(str).nunique() != 1:
        return None
    gnouns = sorted({normalize_vn(n) for n in (comp.get("group_nouns") or []) if len(normalize_vn(n).split()) >= 2},
                    key=len, reverse=True)
    labels = cfg.get("column_labels") or {}
    label_words = [normalize_vn(labels[gcol])] if labels.get(gcol) else []
    phrase, used_gn = None, None
    for gn in gnouns:
        m = re.search(r"\b" + re.escape(gn) + r"\b((?:\s+\w+){1,8})", q)
        if not m:
            continue
        rest = m.group(1).split()
        while rest and rest[0] in ("bang", "theo", "la"):
            rest = rest[1:]
        raw = []
        for w in rest:
            if w in _GROUP_PHRASE_STOP or w.isdigit():
                break
            raw.append(w)
        toks = raw
        # bỏ phần đuôi của nhãn cột ("phương thức XÉT TUYỂN Đánh giá…") — trừ khi cả cụm là bí danh đã khai báo
        # ("xét tuyển kết hợp")
        known = {normalize_vn(a) for a in (comp.get("group_aliases") or {})}
        known |= {normalize_vn(k) for k in ((cfg.get("categorical_filters") or {}).get(gcol) or {})}
        if " ".join(raw) not in known:
            for lw in label_words:
                tail = lw[len(gn):].split() if lw.startswith(gn) else []
                if tail and raw[:len(tail)] == tail:
                    toks = raw[len(tail):]
            while toks and toks[0] in ("bang", "theo", "la"):
                toks = toks[1:]
        if toks:
            phrase, used_gn = toks, gn
            break
    if not phrase or any(w in _GROUP_PHRASE_BAD for w in phrase) or len(" ".join(phrase)) < 3:
        return None
    if detect_group_values(" ".join(phrase), df, cfg):
        return None                                   # giá trị có trong các dòng → để đường thường trả lời
    vals = [str(v) for v in dict.fromkeys(df[gcol].dropna().astype(str)) if not _is_empty(v)]
    if not vals:
        return None
    name_cols = [c for c in (cfg.get("name_columns") or []) if c in df.columns]
    name = str(df[name_cols[0]].iloc[0]) if name_cols else ""
    noun = (cfg.get("entity_nouns") or [""])[0]
    gnoun = _orig_span(question, used_gn.split()).lower()
    years = sorted({_fmt(v) for v in df[year_col].dropna()}) if year_col in df.columns else []
    where = (f"{noun} **{name}**" if name else "dữ liệu này").strip()
    yr = f" năm {', '.join(years)}" if years else ""
    return (f"Dữ liệu của {where}{yr} không có {gnoun} **{_orig_span(question, phrase)}**. "
            f"{gnoun[:1].upper() + gnoun[1:]} có trong dữ liệu: {_fmt_list(vals)}.")


def _year_span_text(years: list) -> str:
    """[y2030] '2018–2026' khi liên tục, ngược lại liệt kê."""
    ys = sorted({int(y) for y in years})
    if len(ys) >= 3 and ys[-1] - ys[0] + 1 == len(ys):
        return f"{ys[0]}–{ys[-1]}"
    return _fmt_list([str(y) for y in ys])


def missing_years_answer(question: str, df: pd.DataFrame, cfg: dict, asked_years: list,
                         year_col: str = YEAR_COL_DEFAULT) -> Optional[str]:
    """[y2030] Câu hỏi nêu năm mà các dòng của (các) thực thể đã khớp KHÔNG có năm nào trong số đó → trả lời bằng
    code (0 LLM): chưa có dữ liệu năm đó + các năm hiện có. Trước: bỏ lọc năm, đưa cả bảng của thực thể cho agent →
    mỗi lần một kiểu, 5–15 s, có lần lộ bản in gỡ lỗi ("Kết quả lọc năm 2030 … False")."""
    if df is None or df.empty or not asked_years or year_col not in df.columns:
        return None
    have = sorted({_fmt(v) for v in df[year_col].dropna()})
    if not have or set(map(str, asked_years)) & set(have):
        return None
    name_cols = [c for c in (cfg.get("name_columns") or []) if c in df.columns]
    names = list(dict.fromkeys(df[name_cols[0]].dropna().astype(str))) if name_cols else []
    noun = (cfg.get("entity_nouns") or [""])[0]
    who = (f"{noun} " if noun else "") + _fmt_list([f"**{n}**" for n in names]) if names else "đối tượng này"
    labels = cfg.get("column_labels") or {}
    cols = requested_columns(question, [c for c in labels if c in df.columns and c != year_col], labels,
                             cfg.get("column_synonyms"))
    what = labels.get(cols[0], "") if len(cols) == 1 else ""
    what = what[:1].lower() + what[1:]
    asked = _fmt_list([f"**{y}**" for y in sorted(set(map(str, asked_years)))])
    head = f"Hiện chưa có dữ liệu {what + ' ' if what else ''}của {who} năm {asked}."
    return (f"{head} Dữ liệu hiện có các năm {_year_span_text(have)} (gần nhất: **{have[-1]}**) — "
            f"bạn có thể hỏi một trong các năm này.")


# ------------------------------------------------------------------ [faq70-d4] TỔNG một cột số trên cả bảng theo năm
# "Tổng chỉ tiêu năm 2025", "Năm 2025 trường tuyển bao nhiêu sinh viên" (không nêu thực thể): trước đây giao Pandas agent ->
# cộng thẳng theo dòng (cột lặp ở mỗi phương thức xét tuyển => gấp 3–7 lần ở các năm có nhiều phương thức), chậm, và gọi
# tổng chỉ tiêu là "số sinh viên tuyển". Ở đây tính bằng code, nêu đúng phạm vi dữ liệu.
# Khai báo theo BẢNG trong registry (không có tên bảng/cột/số nào trong code):
#   "total_defaults": {"columns": [cột được phép cộng], "phrases": {cụm hỏi: cột}, "allowed_words": [từ đệm được phép],
#                      "note": {cột: câu ghi chú ý nghĩa}}
_ORG_PHRASES = ("truong dai hoc kinh te quoc dan", "dai hoc kinh te quoc dan", "truong dai hoc", "dai hoc",
                "kinh te quoc dan")
_TOTAL_KW = ("tong", "tong cong", "tong so", "bao nhieu", "how many", "total")
_TOTAL_BLOCK_KW = (MAX_KW + MIN_KW + CMP_KW + AVG_KW + TREND_KW
                   + ("tang", "giam", "nao", "xep hang", "top", "moi", "tung", "ti le", "ty le", "phan tram"))


def try_total(df_full: pd.DataFrame, cfg: dict, question: str, year_col: str = YEAR_COL_DEFAULT,
              extra_stopwords=None) -> Optional[dict]:
    """{"op": "total", "text": …} hoặc None (không chắc -> caller làm như cũ). Chỉ khi: bảng có khai total_defaults; câu KHÔNG
    nêu thực thể/phương thức/so sánh; nêu ≥ 1 năm có trong bảng; mọi từ còn lại là từ hỏi/nhãn cột/từ đệm đã khai."""
    td = cfg.get("total_defaults") or {}
    pk = cfg.get("primary_key")
    if not td or df_full is None or df_full.empty or pk not in df_full.columns or year_col not in df_full.columns:
        return None
    labels = cfg.get("column_labels") or {}
    cols = [c for c in (td.get("columns") or []) if c in df_full.columns and pd.api.types.is_numeric_dtype(df_full[c])]
    if not cols:
        return None
    if re.findall(r"\b(?:19|20)\d{2}\b", question) and not patterns.extract_years(question):
        return None
    years = sorted({int(y) for y in patterns.extract_years(question)})
    have_years = {int(y) for y in df_full[year_col].dropna()}
    if not years or not set(years) <= have_years:
        return None                               # không nêu năm / năm ngoài bảng -> nhánh sẵn có (agent, "chưa có dữ liệu năm …")
    q = _norm_q(question)
    if _has_any(q, _TOTAL_BLOCK_KW):
        return None
    # Câu nêu một phương thức/nhóm ("tổng chỉ tiêu XTKH năm 2024"): chỉ trả lời khi DỮ LIỆU cho thấy cột này không tách theo
    # nhóm (cùng một mã, mọi nhóm cùng giá trị) -> nêu tổng chung + nói rõ bảng không ghi riêng theo nhóm; ngược lại -> None.
    comp = cfg.get("comparison_defaults") or {}
    gcol = comp.get("group_column") if comp.get("group_column") in df_full.columns else None
    group_vals = detect_group_values(question, df_full, cfg)
    # cột đích: cụm hỏi đã khai (dài trước) rồi tới nhãn/đồng nghĩa cột
    col, rest = None, q
    for ph, c in sorted(((_norm_q(str(k)), v) for k, v in (td.get("phrases") or {}).items()), key=lambda x: -len(x[0])):
        if ph and c in cols and _contains_word(rest, ph):
            col = col or c
            if c != col:
                return None
            rest = _strip_phrases(rest, [ph])
    asked = requested_columns(question, cols, labels, cfg.get("column_synonyms"))
    if len(asked) > 1 or (asked and col and asked[0] != col):
        return None
    if asked:
        col = asked[0]
        if not _has_any(q, _TOTAL_KW):
            return None                           # nhắc cột nhưng không hỏi tổng/bao nhiêu
    if not col:
        return None
    other_num = [c for c in df_full.columns if c not in (year_col, pk, col) and pd.api.types.is_numeric_dtype(df_full[c])]
    if requested_columns(question, other_num, labels, cfg.get("column_synonyms")):
        return None                               # còn hỏi thêm cột số khác
    # mọi từ còn lại phải là từ hỏi / nhãn cột đích / danh từ thực thể / từ đệm đã khai — KHÔNG dùng từ vựng giá trị của bảng
    # (tên ngành nằm trong đó: "chỉ tiêu ngành Kế toán 2025" phải rơi ra ngoài)
    if group_vals:
        gnorm = [normalize_vn(str(v)) for v in df_full[gcol].dropna().unique()]
        galias = [_norm_q(a) for a in (comp.get("group_aliases") or {})] + [_norm_q(labels.get(gcol, gcol))] + gnorm
        rest = _strip_phrases(rest, galias)
        rest = " ".join(w for w in rest.split() if not (len(w) >= 3 and any(g.startswith(w) for g in gnorm)))
    # Bỏ theo CỤM nguyên vẹn (không tách từ: "kế hoạch" không được làm "kế" của "Kế toán" thành từ đệm).
    rest = _strip_phrases(rest, _ORG_PHRASES + _TOTAL_KW)
    rest = _strip_phrases(rest, [_norm_q(str(x)) for x in
                                 [labels.get(col, col), labels.get(year_col, year_col)]
                                 + list((cfg.get("column_synonyms") or {}).get(col, []))
                                 + list(cfg.get("entity_nouns") or []) + list(td.get("allowed_words") or [])])
    if not _leftover_ok(rest, cfg, set(), set(), None):
        return None

    noun = _label(labels, pk).lower()
    name = _label(labels, col).lower()
    lines, any_data = [], False
    for y in years:
        d = df_full[(df_full[year_col].astype("Int64") == y) & df_full[col].notna()]
        if d.empty:
            lines.append(f"- Năm {y}: bảng chưa có dữ liệu {name}.")
            continue
        per = d.groupby(d[pk].astype(str))[col].nunique()
        if (per > 1).any():
            return None                           # cùng một mã có nhiều giá trị khác nhau -> không tự cộng
        if group_vals and not (d.groupby(d[pk].astype(str))[gcol].nunique() > 1).any():
            return None                           # mỗi mã chỉ có 1 nhóm -> không kết luận được cột có tách theo nhóm hay không
        total = float(d.drop_duplicates(subset=[pk])[col].sum())
        any_data = True
        lines.append(f"- Năm {y}: tổng {name} của **{len(per)}** {noun} có trong bảng là **{_fmt(total)}**.")
    if not any_data:
        ys = sorted({int(v) for v in df_full.loc[df_full[col].notna(), year_col].dropna()})
        text = (f"Bảng dữ liệu hiện chưa có {name} của năm {_fmt_list(years)}"
                + (f" (đang có các năm {_fmt_list(ys)})." if ys else "."))
        return {"op": "total_no_data", "text": text}
    if len(lines) == 1:
        text = "Theo bảng dữ liệu hiện có, " + lines[0][2:].replace("Năm", "năm", 1).replace(": tổng", ", tổng", 1)
    else:
        text = "Theo bảng dữ liệu hiện có:\n\n" + "\n".join(lines)
    if group_vals:
        text += (f"\n\nBảng không ghi {name} riêng cho từng {_label(labels, gcol).lower()}: mỗi mã có một {name} chung cho mọi "
                 f"{_label(labels, gcol).lower()}, nên không tách được con số theo {_label(labels, gcol).lower()} đã hỏi.")
    note = (td.get("note") or {}).get(col)
    if note:
        text += "\n\n" + str(note).strip()
    return {"op": "total", "text": text}
