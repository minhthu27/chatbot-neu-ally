"""A/B 08/10: bảng có cấu trúc (A) vs "gộp bảng ngành vào RAG" (B) vs A′ (A + vá tách dấu câu — MÔ PHỎNG).

Chạy trong TIẾN TRÌNH RIÊNG (import api8018, Flask test client, eval:true) — KHÔNG đụng server đang chạy, KHÔNG ghi
FAQ/registry/FAISS/dữ liệu trên đĩa. Mọi thay đổi (chunk gộp, monkeypatch) chỉ nằm trong RAM của tiến trình này.
Đáp án chuẩn tính bằng pandas từ CSV; chấm tự động (không LLM).

    REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json .venv/bin/python tests/eval/ab_table_vs_rag.py OUT.json [--runs 2]
"""
import json, os, random, re, statistics, sys, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
os.environ.setdefault("REGISTRY_PATH", os.path.join(ROOT, "data/staging/gdB/registry_gdB.json"))
os.environ.pop("MEMORY_ENABLE", None)

import pandas as pd
import multi_entity_matcher as MEM

OUT = sys.argv[1]
RUNS = int(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else 2
CASES_PATH = os.path.join(ROOT, "tests/eval/ab_nganh_cases.json")

# ---------------------------------------------------------------- dữ liệu + đáp án chuẩn
REG = json.load(open(os.environ["REGISTRY_PATH"], encoding="utf-8"))["nganh"]
DF = pd.read_csv(REG["path"])
DF["Manganh"] = DF["Manganh"].astype(str).str.strip()
DF["Nam"] = DF["Nam"].astype(int)
KEEP = ["Manganh", "Tennganh", "Nam", "LoaiXetTuyen", "Diemchuan", "GhiChuHeSo"]


def rows(pk=None, years=None, methods=None, std_only=False, nocoef=False):
    d = DF
    if pk is not None:
        d = d[d.Manganh == pk]
    if years is not None:
        d = d[d.Nam.isin(years)]
    if std_only:
        d = d[d.LoaiXetTuyen == "Chuẩn"]
    if methods:
        d = d[d.LoaiXetTuyen.str.startswith(methods)]
    if nocoef:
        d = d[d.GhiChuHeSo.isna()]
    return d


def recs(d):
    return [{k: (None if pd.isna(r[k]) else (float(r[k]) if k == "Diemchuan" else (int(r[k]) if k == "Nam" else r[k])))
             for k in KEEP} for _, r in d.iterrows()]


def latest_name(pk, year=None):
    d = rows(pk, [year] if year else None)
    if not len(d):
        d = rows(pk)
    return d.sort_values("Nam").Tennganh.iloc[-1]


SIMPLE_RE = re.compile(r"^[\wÀ-ỹ ]+$")


def build_cases(seed=11):
    rng = random.Random(seed)
    cases = []
    # danh sách ngành tên "dễ" (không dấu câu), có dữ liệu Chuẩn
    # ngành "dễ" cho nhóm 1–5: MỌI tên của mã đều không có dấu câu và không mã nào khác dùng chung tên đó
    owners = DF.groupby(DF.Tennganh.map(MEM.normalize_vn)).Manganh.nunique()
    simple = sorted(pk for pk, g in DF.groupby("Manganh")
                    if all(SIMPLE_RE.match(str(n)) and owners[MEM.normalize_vn(n)] == 1 for n in set(g.Tennganh)))
    # 1. tra 1 điểm — (ngành, năm) chỉ có dòng Chuẩn (không mơ hồ phương thức)
    pool = [(pk, y) for (pk, y), g in DF.groupby(["Manganh", "Nam"]) if pk in simple
            and set(g.LoaiXetTuyen) == {"Chuẩn"} and g.GhiChuHeSo.isna().all() and len(g) == 1]
    for pk, y in rng.sample(pool, 6):
        n = latest_name(pk, y)
        cases.append({"group": "1_tra_1_diem", "q": f"Điểm chuẩn ngành {n} năm {y} là bao nhiêu?",
                      "kind": "set", "pks": [pk], "expected": recs(rows(pk, [y]))})
    # 2. nhiều năm — phương thức Chuẩn
    pool = [pk for pk in simple if len(rows(pk, range(2021, 2025), std_only=True)) >= 4]
    for pk in rng.sample(pool, 6):
        y0 = rng.choice([2019, 2020, 2021])
        ys = list(range(y0, y0 + 4))
        n = latest_name(pk)
        cases.append({"group": "2_nhieu_nam", "q": f"Điểm chuẩn phương thức Chuẩn của ngành {n} từ năm {ys[0]} đến năm {ys[-1]}?",
                      "kind": "set", "pks": [pk], "expected": recs(rows(pk, ys, std_only=True))})
    # 3. nhiều phương thức — 1 năm có ≥ 3 phương thức
    pool = [(pk, y) for (pk, y), g in DF.groupby(["Manganh", "Nam"]) if pk in simple and len(g) >= 3]
    for pk, y in rng.sample(pool, 6):
        n = latest_name(pk, y)
        cases.append({"group": "3_nhieu_phuong_thuc", "q": f"Điểm chuẩn tất cả các phương thức xét tuyển của ngành {n} năm {y}?",
                      "kind": "set", "pks": [pk], "expected": recs(rows(pk, [y]))})
    # 4. so sánh 2–3 ngành, 1 năm, Chuẩn
    for i in range(6):
        y = rng.choice([2022, 2023, 2024, 2025])
        cand = [pk for pk in simple if len(rows(pk, [y], std_only=True)) == 1]
        pks = rng.sample(cand, 2 if i % 2 == 0 else 3)
        names = [latest_name(p, y) for p in pks]
        q = f"So sánh điểm chuẩn phương thức Chuẩn năm {y} của các ngành {', '.join(names[:-1])} và {names[-1]}"
        cases.append({"group": "4_so_sanh", "q": q, "kind": "set", "pks": pks,
                      "expected": recs(pd.concat([rows(p, [y], std_only=True) for p in pks]))})
    # 5. max/min — Chuẩn, bỏ dòng nhân hệ số
    for y, fn in [(2023, "max"), (2024, "max"), (2025, "max"), (2023, "min"), (2024, "min"), (2025, "min")]:
        d = rows(years=[y], std_only=True, nocoef=True)
        v = d.Diemchuan.max() if fn == "max" else d.Diemchuan.min()
        word = "cao nhất" if fn == "max" else "thấp nhất"
        cases.append({"group": "5_max_min", "q": f"Năm {y}, ngành nào có điểm chuẩn phương thức Chuẩn {word} (không tính điểm nhân hệ số)?",
                      "kind": fn, "pks": sorted(set(d[d.Diemchuan == v].Manganh)), "expected": recs(d[d.Diemchuan == v]),
                      "pool": sorted({float(x) for x in d.Diemchuan})})
    # 6. tên khó (bắt buộc theo yêu cầu người dùng 08/10)
    # câu không nêu phương thức -> đáp án = MỌI dòng của năm đó (2025/2026 chỉ có dòng Chuẩn)
    hard = [
        ("Quản trị điều hành thông minh (E-SOM) điểm chuẩn 2026", "EP07", [2026], False),
        ("Định phí Bảo hiểm & Quản trị rủi ro (Actuary) điểm chuẩn 2025", "EP02", [2025], False),
        ("Định phí Bảo hiểm & Quản trị rủi ro (Actuary) EP02 điểm chuẩn 2025", "EP02", [2025], False),
        ("Khởi nghiệp và phát triển kinh doanh (BBAE) điểm chuẩn 2025", "EP01", [2025], False),
        ("Kinh tế học (ngành Kinh tế) điểm chuẩn 2026", "7310101P1", [2026], False),
        ("Điểm chuẩn mã ngành EP02 năm 2026", "EP02", [2026], False),
        ("Khoa học tính toán trong Tài chính và Bảo hiểm điểm chuẩn 2026", "EP02", [2026], False),
        ("điểm chuẩn Quản trị điều hành thông minh 2026", "EP07", [2026], False),
        ("điểm chuẩn E-SOM 2025", "EP07", [2025], False),
        ("điểm chuẩn BBAE 2026", "EP01", [2026], False),
        ("Khoa học dữ liệu trong Kinh tế & Kinh doanh (DSEB) điểm chuẩn 2024", "EP03", [2024], False),
        ("Điểm chuẩn ngành Bảo hiểm năm 2025", "7340204", [2025], False),
    ]
    for q, pk, ys, std in hard:
        cases.append({"group": "6_ten_kho", "q": q, "kind": "set", "pks": [pk],
                      "expected": recs(rows(pk, ys, std_only=std))})
    return cases


# ---------------------------------------------------------------- chấm điểm
NUM_RE = re.compile(r"(?<![\w.,])(\d{1,2})(?:[.,](\d{1,2}))?(?![\d]|[.,]\d)")
# số KHÔNG phải điểm: chỉ tiêu / số sinh viên / hệ số / %…
_UNIT_AFTER = re.compile(r"^\**\s*(?:%|tín|triệu|đồng|người|sinh viên|SV|chỉ tiêu)", re.I)
_CTX_BEFORE = re.compile(r"(?i)(chỉ tiêu|chi tieu|hệ số|khóa|khoá)[^\n|.]{0,25}$")


NODATA_RE = re.compile(r"(?i)chưa có (?:dữ liệu|thông tin)|không (?:tìm thấy|có dữ liệu|có thông tin)|chưa (?:được )?công bố")
LEAK_RE = re.compile(r"\bnan\b|Empty DataFrame|dtype|\bManganh\b|\bTennganh\b|\bLoaiXetTuyen\b|\[20\d\d 20\d\d|Columns:")


def nums(text):
    out = []
    text = text or ""
    for m in NUM_RE.finditer(text):
        if _UNIT_AFTER.match(text[m.end():]) or _CTX_BEFORE.search(text[max(0, m.start() - 40):m.start()]):
            continue
        v = float(m.group(1) + ("." + m.group(2) if m.group(2) else ""))
        if 10 <= v <= 40:
            out.append(round(v, 2))
    return out


def name_forms(pk):
    fs = {MEM.normalize_vn(pk)}
    for n in set(DF[DF.Manganh == pk].Tennganh):
        n0 = re.sub(r"\s+", " ", re.sub(r"[()\[\]&/,;:+]", " ", MEM.normalize_vn(n))).strip()
        fs.add(n0)
        for inner in re.findall(r"\(([^)]+)\)", n):
            fs.add(MEM.normalize_vn(inner))
        base = re.sub(r"\s*\([^)]*\).*$", "", n).strip()
        if base:
            fs.add(MEM.normalize_vn(base))
    return {f for f in fs if len(f) >= 2}


def grade(case, answer):
    a = answer or ""
    an = re.sub(r"\s+", " ", re.sub(r"[()\[\]&/,;:+*|]", " ", MEM.normalize_vn(a)))
    got = nums(a)
    exp_vals = sorted(r["Diemchuan"] for r in case["expected"])
    modes = []
    if LEAK_RE.search(a):
        modes.append("lo_log")
    if a.startswith("__ERROR__"):
        modes.append("loi")
    ent_ok = all(any(f in an for f in name_forms(pk)) for pk in case["pks"])
    if case["kind"] == "set":
        missing = [v for v in exp_vals if v not in got]
        extra = sorted({v for v in got if v not in exp_vals})
        csv_vals = set(DF.Diemchuan.round(2))
        if missing:
            modes.append("thieu_dong")
        if extra:
            in_csv = [v for v in extra if v in csv_vals]
            if in_csv:
                modes.append("thua_dong_hoac_sai_thuc_the")
            if len(in_csv) < len(extra):
                modes.append("so_la")
        ok = not missing and not extra and ent_ok
    else:  # max / min
        v = exp_vals[0]
        pool = set(case.get("pool") or [])
        bad = [x for x in got if x in pool and ((x > v) if case["kind"] == "max" else (x < v))]
        missing = [] if v in got else [v]
        extra = sorted(set(bad))
        if missing:
            modes.append("thieu_dong")
        if bad:
            modes.append("sai_cuc_tri")
        ok = not missing and not bad and ent_ok
    if not ent_ok:
        modes.append("sai_hoac_thieu_thuc_the")
    if missing and NODATA_RE.search(a):
        modes.append("noi_chua_co_du_lieu")
    return {"pass": bool(ok and "lo_log" not in modes and "loi" not in modes), "modes": sorted(set(modes)),
            "expected_values": exp_vals, "got_values": got, "missing": missing, "extra": extra, "entity_ok": ent_ok}


# ---------------------------------------------------------------- dựng hệ thống trong tiến trình
import api8018 as a                                                        # noqa: E402
from langchain_core.documents import Document                              # noqa: E402
from langchain_community.retrievers import BM25Retriever                   # noqa: E402
from langchain_openai.chat_models.base import BaseChatOpenAI               # noqa: E402

LLM_CALLS = [0]
for _name in ("_generate", "_stream", "_agenerate", "_astream"):
    _orig = getattr(BaseChatOpenAI, _name, None)
    if _orig is None:
        continue

    def _wrap(orig):
        def w(self, *args, **kw):
            LLM_CALLS[0] += 1
            return orig(self, *args, **kw)
        return w
    setattr(BaseChatOpenAI, _name, _wrap(_orig))

# --- B: chunk "gộp" bảng ngành vào RAG (cách gộp thông thường: mỗi ngành 1 bảng markdown, ≤ 14 dòng/chunk)
B_SOURCE = "Bảng điểm chuẩn các ngành (gộp thử A-B)"


def build_merged_chunks():
    docs = []
    for pk, g in DF.sort_values(["Manganh", "Nam", "LoaiXetTuyen"]).groupby("Manganh", sort=True):
        names = list(dict.fromkeys(g.Tennganh))
        head = f"Điểm chuẩn ngành {names[-1]} (mã {pk})" + (f" — tên các năm: {'; '.join(names)}" if len(names) > 1 else "")
        lines = [r for _, r in g.iterrows()]
        for i in range(0, len(lines), 14):
            part = lines[i:i + 14]
            body = ["| Năm | Tên ngành | Phương thức | Điểm chuẩn | Ghi chú hệ số | Chỉ tiêu |", "|---|---|---|---|---|---|"]
            for r in part:
                body.append(f"| {r.Nam} | {r.Tennganh} | {r.LoaiXetTuyen} | {r.Diemchuan:g} | "
                            f"{'' if pd.isna(r.GhiChuHeSo) else r.GhiChuHeSo} | {'' if pd.isna(r.Chitieu) else int(r.Chitieu)} |")
            cid = f"{B_SOURCE}::{pk}::{i // 14:02d}"
            docs.append(Document(page_content=head + "\n" + "\n".join(body), metadata={
                "source_file": B_SOURCE, "loai_van_ban": "Khác", "tieu_de": "Điểm chuẩn các ngành đào tạo",
                "chuong_hoac_muc": names[-1], "dieu": head, "content_type": "table", "trang": 1,
                "chunk_id": cid, "trang_thai": "active", "do_tin_cay": "cao"}))
    return docs


MERGED = build_merged_chunks()
print(f"[AB] chunk gộp: {len(MERGED)} (từ {DF.Manganh.nunique()} mã ngành, {len(DF)} dòng)", flush=True)
a.vector_store.add_documents(MERGED)        # chỉ trong RAM — KHÔNG save_local
_all = list(a.vector_store.docstore._dict.values())
_bm = BM25Retriever.from_documents(_all)
_bm.k = a.RAG_TOP_K
_BM_WITH, _BM_ORIG = _bm, a.bm25_retriever
a._doc_order_cache["vs"] = None
_MERGED_IDS = [i for i, d in a.vector_store.docstore._dict.items() if d.metadata.get("source_file") == B_SOURCE]

# --- A′: matcher với tách dấu câu (MÔ PHỎNG)
_orig_norm = MEM.normalize_vn
_PATCH = [False]


def _norm(t):
    s = _orig_norm(t)
    if _PATCH[0]:
        s = re.sub(r"\s+", " ", re.sub(r"[()\[\]&/,;:+.]", " ", s)).strip()
    return s


MEM.normalize_vn = _norm
_MATCHER_A = a.matcher
_PATCH[0] = True
_MATCHER_A2 = MEM.MultiEntityMatcher(os.environ["REGISTRY_PATH"], base_dir=ROOT)
_PATCH[0] = False
_orig_route = a.route_with_agent


class _NoMatch:
    """B: không nhận ra thực thể bảng nào (ép đi RAG)."""
    def __init__(self, m):
        self._m = m

    def match(self, q):
        return []

    def __getattr__(self, k):
        return getattr(self._m, k)


def set_mode(mode):
    """A: hiện trạng (index KHÔNG có chunk gộp); B: RAG + chunk gộp, ép rag; A2: A + vá dấu câu."""
    _PATCH[0] = (mode == "A2")
    if mode == "B":
        a.matcher = _NoMatch(_MATCHER_A)
        a.route_with_agent = lambda q: {"tool": "rag", "table": None}
        a.bm25_retriever = _BM_WITH
        _toggle_merged(True)
    else:
        a.matcher = _MATCHER_A2 if mode == "A2" else _MATCHER_A
        a.route_with_agent = _orig_route
        a.bm25_retriever = _BM_ORIG
        _toggle_merged(False)
    a._doc_order_cache["vs"] = None


_HIDDEN = {}


def _toggle_merged(on):
    """Ẩn/hiện chunk gộp trong docstore + FAISS (A/A′ không được thấy chunk gộp)."""
    ds = a.vector_store.docstore._dict
    if on:
        ds.update(_HIDDEN)
        _HIDDEN.clear()
    else:
        for i in _MERGED_IDS:
            if i in ds:
                _HIDDEN[i] = ds.pop(i)


# FAISS vẫn chứa vector chunk gộp khi chạy A/A′ (docstore đã ẩn) -> tra theo vector bỏ qua id đã ẩn
def _by_vec(embedding, k=4, filter=None, fetch_k=20, **kw):
    import numpy as np
    vs = a.vector_store
    vec = np.array([embedding], dtype=np.float32)
    if vs._normalize_L2:
        import faiss
        faiss.normalize_L2(vec)
    scores, idx = vs.index.search(vec, max(k, fetch_k) + 80)
    out = []
    for j, i in enumerate(idx[0]):
        if i == -1:
            continue
        _id = vs.index_to_docstore_id[i]
        doc = vs.docstore._dict.get(_id)
        if doc is None:
            continue
        if filter and not all(doc.metadata.get(fk) == fv for fk, fv in filter.items()):
            continue
        out.append((doc, float(scores[0][j])))
        if len(out) >= k:
            break
    return out


a.vector_store.similarity_search_with_score_by_vector = _by_vec

# ---------------------------------------------------------------- chạy
cases = build_cases()
if os.getenv("AB_LIMIT"):
    _lim = int(os.environ["AB_LIMIT"]); cases = cases[:2] + [c for c in cases if c["group"] == "6_ten_kho"][:_lim]
json.dump(cases, open(CASES_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"[AB] {len(cases)} câu -> {CASES_PATH}", flush=True)
client = a.app.test_client()
results = []
MODES = [m for m in os.getenv("AB_MODES", "A,B,A2").split(",") if m]
for run in range(RUNS):
    for ci, case in enumerate(cases):
        order = MODES if (ci + run) % 2 == 0 else list(reversed(MODES))
        for mode in order:
            set_mode(mode)
            LLM_CALLS[0] = 0
            t = time.time()
            try:
                d = client.post("/ask", json={"prompt": case["q"], "eval": True,
                                              "session_id": "ab-" + uuid.uuid4().hex}).get_json() or {}
                ans = d.get("content_markdown") or ""
            except Exception as e:
                ans = f"__ERROR__ {e}"
            sec = time.time() - t
            tr = a._get_trace() or {}
            g = grade(case, ans)
            results.append({"run": run + 1, "mode": mode, "i": ci, "group": case["group"], "q": case["q"],
                            "sec": round(sec, 2), "llm_calls": LLM_CALLS[0], "path": tr.get("path"),
                            "direct": bool(tr.get("direct_answer")), "agent_answer": tr.get("agent_answer"),
                            "entities": tr.get("entities"), "answer": ans, **g,
                            "expected_rows": case["expected"]})
            print(f"run{run + 1} #{ci:02d} {mode:2} {'PASS' if g['pass'] else 'FAIL'} {sec:5.1f}s llm={LLM_CALLS[0]} "
                  f"path={tr.get('path')} {g['modes']}", flush=True)
            json.dump(results, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
set_mode("A")

# ---------------------------------------------------------------- tổng hợp
def pct(xs):
    return f"{100 * sum(xs) / len(xs):.0f}% ({sum(xs)}/{len(xs)})" if xs else "-"


groups = sorted({r["group"] for r in results})
print("\n== ĐỘ ĐÚNG theo nhóm (tất cả lượt)")
for gname in groups + ["TỔNG"]:
    line = [gname.ljust(22)]
    for mode in MODES:
        xs = [r["pass"] for r in results if r["mode"] == mode and (gname == "TỔNG" or r["group"] == gname)]
        line.append(f"{mode}: {pct(xs):>12}")
    print("  ".join(line))
print("\n== ĐỘ TRỄ / LLM")
for mode in MODES:
    s = sorted(r["sec"] for r in results if r["mode"] == mode)
    llm = [r["llm_calls"] for r in results if r["mode"] == mode]
    print(f"{mode}: p50={statistics.median(s):.2f}s p95={s[int(0.95 * (len(s) - 1))]:.2f}s "
          f"LLM/câu TB={statistics.mean(llm):.2f} câu 0-LLM={sum(1 for x in llm if x == 0)}/{len(llm)}")
print("\n== KIỂU LỖI")
from collections import Counter
for mode in MODES:
    c = Counter(m for r in results if r["mode"] == mode for m in r["modes"])
    print(mode, dict(c))
