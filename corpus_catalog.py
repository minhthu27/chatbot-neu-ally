"""[meta1] Danh mục kho tri thức (tất định, 0 LLM) — nguồn trả lời câu hỏi về CHÍNH kho / chatbot.

Dựng từ docstore ĐANG NẠP (chỉ chunk active trong FAISS) + registry bảng + markdown (mục lục) + lớp phủ do người duyệt
(data/catalog/catalog_overlay.json: tên hiển thị, nhóm, bí danh). Admin thêm/thay văn bản → reload-index → danh mục tự đổi
(cache theo id(vector_store) + mtime overlay). Văn bản chưa có trong overlay vẫn hiện (nhóm "khác", tên = tieu_de).
"""
import hashlib
import json
import os
import re
from collections import OrderedDict

from meta_route import NameIndex, label_parts, strip_vn

STRUCT_MIN_SECTIONS = 3        # [meta2] cấu trúc "tốt": ≥ 3 mục có thật …
STRUCT_MIN_COVERAGE = 0.6      # … và ≥ 60% số đoạn thuộc một mục có nhãn (không tính quốc hiệu / điều khoản ban hành)

_BOILER = re.compile(r"^(?:bo giao duc|cong hoa|doc lap|hieu truong|giam doc|truong (?:dh|dai hoc)|dai hoc kinh te quoc dan|"
                     r"quyet dinh|quy dinh|quy che|ke hoach|thong bao|muc luc|can cu|theo de nghi)\b")
_PREAMBLE = re.compile(r"^dieu [1-4]\b.*(?:ban hanh kem theo|hieu luc|co hieu|chiu trach nhiem|thi hanh|thay the cac van ban)")
_CHAPTER = re.compile(r"^(?:chuong|phan) (?:[ivxlc]+|\d+)\b")
_APPENDIX = re.compile(r"^phu luc\b")
_NOT_TITLE = re.compile(r"^(?:dieu|muc|chuong|phan|phu luc|khoan)\b")
OTHER_GROUP = {"id": "khac", "ten": "Văn bản khác", "chu_de": []}


def _clean(h: str) -> str:
    h = re.sub(r"^#+\s*", "", h).strip()
    h = h.replace("**", "").strip().rstrip(":").strip()
    return h


def _sentence_case(h: str) -> str:
    """CHỮ HOA TOÀN BỘ -> viết hoa chữ đầu (giữ nguyên chuỗi đã có chữ thường)."""
    letters = [c for c in h if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        return h[:1].upper() + h[1:].lower()
    return h


def outline_from_markdown(text: str, max_items: int = 12) -> tuple:
    """(danh sách đề mục, số mục bị cắt). Có Chương/Phần → chỉ Chương/Phần (+ tên ở cùng dòng hoặc dòng kế) và Phụ lục;
    không có → các đề mục còn lại sau khi bỏ quốc hiệu/tiêu ngữ/điều khoản ban hành."""
    lines = (text or "").splitlines()
    heads = []
    for i, ln in enumerate(lines):
        if not ln.lstrip().startswith("#"):
            continue
        h = _clean(ln)
        hs = strip_vn(h)
        if not h or len(h) > 160:
            continue
        nxt = ""
        for j in range(i + 1, min(i + 4, len(lines))):
            t = lines[j].strip()
            if t:
                nxt = _clean(t)
                if t.startswith("#") and _NOT_TITLE.match(strip_vn(nxt)):
                    nxt = ""                # "## Điều 1…" / "## Mục 1" không phải tên chương
                break
        heads.append((h, hs, nxt))
    chapters = [(h, hs, nxt) for h, hs, nxt in heads if _CHAPTER.match(hs)]
    out = []
    if chapters:
        for h, hs, nxt in chapters + [x for x in heads if _APPENDIX.match(x[1])]:
            if _CHAPTER.match(hs) and len(hs.split()) <= 2:
                h = h.title() if h.isupper() else h                     # "CHƯƠNG I" -> "Chương I"
                h = re.sub(r"\b(Chương|Phần) (\w+)", lambda m: f"{m.group(1)} {m.group(2).upper()}", h)
                if nxt and len(nxt) <= 120:
                    h = f"{h} – {_sentence_case(nxt)}"
            out.append(h)
    else:
        for h, hs, _ in heads:
            if _BOILER.match(hs) and len(hs.split()) <= 9:      # quốc hiệu, tiêu ngữ, "Hiệu trưởng Trường ĐH KTQD"…
                continue
            if _PREAMBLE.match(hs):
                continue
            out.append(_sentence_case(h))
    out = [_sentence_case(h) for h in out]
    seen, uniq = set(), []
    for h in out:
        k = strip_vn(h)
        if k not in seen:
            seen.add(k)
            uniq.append(h)
    return uniq[:max_items], max(0, len(uniq) - max_items)


def _section_label(m: dict) -> str:
    """Nhãn mục có nội dung của một đoạn (bỏ quốc hiệu, "QUYẾT ĐỊNH", "Điều 1. Ban hành kèm theo…")."""
    for lab in (m.get("dieu"), m.get("chuong_hoac_muc")):
        s = strip_vn(str(lab or ""))
        if s and not (_BOILER.match(s) and len(s.split()) <= 9) and not _PREAMBLE.match(s):
            return s
    return ""


def _quality(so_muc: int, co_nhan: int, n: int) -> dict:
    do_phu = round(co_nhan / n, 2) if n else 0.0
    return {"so_muc": so_muc, "do_phu": do_phu,
            "tot": so_muc >= STRUCT_MIN_SECTIONS and do_phu >= STRUCT_MIN_COVERAGE}


def representative_chunks(cat, sf: str, max_n: int = 8) -> list:
    """Đoạn đại diện của MỘT văn bản (theo thứ tự): cấu trúc tốt → đoạn đầu mỗi mục cấp 1 (tối đa max_n);
    không tốt → 3 đoạn nội dung đầu tiên (phần còn lại do truy xuất trong văn bản bổ sung)."""
    d = cat.docs[sf]
    picked, seen = [], set()
    if d["chat_luong"]["tot"]:
        # đoạn đầu của MỖI mục cấp cao nhất có ≥ 3 mục, theo thứ tự văn bản. [cautruc] văn bản chỉ có 1 tiêu đề H1 (vd GT Ngành:
        # "ĐẠI HỌC KINH TẾ QUỐC DÂN" › các Trường ở H2) -> xuống H2, rồi H3; văn bản có ≥ 3 mục H1 giữ nguyên như trước
        firsts = []
        for key in ("chuong_hoac_muc", "dieu", "muc_con"):
            firsts, seen = [], set()
            for c in d["chunks"]:
                m = c.metadata or {}
                top = strip_vn(str(m.get(key) or ""))
                if not top or (_BOILER.match(top) and len(top.split()) <= 9) or top in seen:
                    continue
                seen.add(top)
                firsts.append(c)
            if len(firsts) >= 3:
                break
        if len(firsts) > max_n:                      # văn bản dài (vd 271 mục) → lấy đều trên toàn văn bản
            step = (len(firsts) - 1) / (max_n - 1)
            firsts = [firsts[round(i * step)] for i in range(max_n)]
        picked = firsts
    if len(picked) < 3:
        picked = [c for c in d["chunks"] if _section_label(c.metadata or {})][:3] or d["chunks"][:3]
    return picked


class Catalog:
    def __init__(self, docs: "OrderedDict", groups: list, tables: list, kha_nang: dict):
        self.docs = docs                     # source_file -> dict
        self.groups = groups                 # [{"id","ten","chu_de":[...]}] (+ "khac" nếu cần)
        self.tables = tables                 # [{"name","mo_ta","rows","cot":[...],"nam":{label:(min,max)}, "so_thuc_the"}]
        self.kha_nang = kha_nang or {}
        self.name_index = NameIndex(docs)    # [meta2] định danh văn bản theo tên thật (IDF), không cần bí danh

    # ---- tra cứu ----
    def docs_by_number(self, n: str) -> list:
        n = str(n).strip()
        return [sf for sf, d in self.docs.items() if d.get("so_hieu") and d["so_hieu"].split("/")[0].strip() == n]

    def docs_in_group(self, gid: str) -> list:
        return sorted((sf for sf, d in self.docs.items() if d["nhom"] == gid), key=lambda s: strip_vn(self.docs[s]["ten"]))

    def group_name(self, gid: str) -> str:
        for g in self.groups:
            if g["id"] == gid:
                return g["ten"]
        return gid

    # ---- trích dẫn (cùng khóa với format_citations của RAG) ----
    def citation(self, sf: str) -> dict:
        d = self.docs[sf]
        return {"source_file": sf, "chunk_id": None, "loai_van_ban": d.get("loai_van_ban"), "so_hieu": d.get("so_hieu"),
                "dieu": None, "trang": None}


def build(docstore_docs, registry: dict, overlay: dict, md_dir: str, table_loader=None) -> Catalog:
    """docstore_docs: iterable Document (metadata có source_file…). table_loader(name) -> DataFrame | None."""
    overlay = overlay or {}
    ov_docs = overlay.get("docs") or {}
    groups = [dict(g) for g in overlay.get("groups") or []]
    gids = {g["id"] for g in groups}
    raw = OrderedDict()
    for d in docstore_docs:
        m = d.metadata or {}
        sf = m.get("source_file")
        if not sf or (m.get("trang_thai") or "active") != "active":
            continue
        e = raw.get(sf)
        if e is None:
            raw[sf] = e = {"m": m, "n": 0, "secs": OrderedDict(), "chunks": [], "parts": set(), "co_nhan": 0}
        e["n"] += 1
        e["chunks"].append(d)
        if m.get("chuong_hoac_muc"):
            e["secs"][m["chuong_hoac_muc"]] = 1
        for lab in (m.get("chuong_hoac_muc"), m.get("dieu"), m.get("muc_con")):
            if lab:
                e["parts"] |= label_parts(str(lab))
        if _section_label(m):
            e["co_nhan"] += 1
    docs = OrderedDict()
    for sf in sorted(raw, key=lambda s: str(s)):
        e, m, ov = raw[sf], raw[sf]["m"], ov_docs.get(sf) or {}
        md_path = os.path.join(md_dir, f"{sf}.md")
        md_text, sha = "", None
        try:
            with open(md_path, encoding="utf-8") as f:
                md_text = f.read()
            sha = hashlib.sha256(md_text.encode("utf-8")).hexdigest()[:16]
        except OSError:
            pass
        outline, more = outline_from_markdown(md_text) if md_text else ([], 0)
        if ov.get("chuong_muc"):                       # người duyệt ghi đè (vd tập hồ sơ nhiều giảng viên)
            outline, more = list(ov["chuong_muc"]), 0
        if not outline:
            outline = [s for s in e["secs"] if not _BOILER.match(strip_vn(s))][:12]
        nhom = ov.get("nhom") if ov.get("nhom") in gids else None
        if not nhom:
            lv = m.get("loai_van_ban")
            nhom = next((g["id"] for g in groups if g.get("theo_loai") and g["theo_loai"] == lv), OTHER_GROUP["id"])
        docs[sf] = {
            "ten": ov.get("ten") or m.get("tieu_de") or sf,
            "tieu_de": m.get("tieu_de"), "so_hieu": m.get("so_hieu"), "loai_van_ban": m.get("loai_van_ban"),
            "ngay_ban_hanh": m.get("ngay_ban_hanh"), "trang_thai": m.get("trang_thai") or "active",
            "so_chunk": e["n"], "nhom": nhom, "bi_danh": list(ov.get("bi_danh") or []),
            "chuong_muc": outline, "chuong_muc_them": more, "sha_noi_dung": sha, "co_overlay": bool(ov),
            # [meta2] nhãn PHẦN có thật (từ metadata đoạn + đề mục), chất lượng cấu trúc, đoạn theo thứ tự
            "parts": e["parts"] | {p for h in outline for p in label_parts(h)},
            "chat_luong": _quality(len(outline) + more, e["co_nhan"], e["n"]),
            "chunks": sorted(e["chunks"], key=lambda x: str((x.metadata or {}).get("chunk_id") or "")),
        }
    if any(d["nhom"] == OTHER_GROUP["id"] for d in docs.values()):
        groups.append(dict(OTHER_GROUP))
    tables = []
    for name, cfg in (registry or {}).items():
        labels = cfg.get("column_labels") or {}
        hidden = set(cfg.get("hidden_columns") or []) | set(cfg.get("pii_columns") or [])
        cols = [labels.get(c, c) for c in cfg.get("display_columns") or [] if c not in hidden]
        t = {"name": name, "mo_ta": cfg.get("description") or "", "cot": cols, "rows": None, "nam": {}, "so_thuc_the": None}
        df = table_loader(name) if table_loader else None
        if df is not None:
            t["rows"] = int(len(df))
            pk = cfg.get("primary_key")
            if pk in df.columns:
                t["so_thuc_the"] = int(df[pk].nunique())
            yc = cfg.get("year_column")
            if yc and yc in df.columns:
                from pandas.api.types import is_numeric_dtype
                for c in cfg.get("display_columns") or []:
                    if c in (yc, pk) or c in hidden or c not in df.columns or not is_numeric_dtype(df[c]):
                        continue                      # chỉ cột SỐ LIỆU (điểm chuẩn, chỉ tiêu…) — bỏ cột chữ
                    ys = df.loc[df[c].notna(), yc]
                    try:
                        if len(ys):
                            t["nam"][labels.get(c, c)] = (int(ys.min()), int(ys.max()))
                    except (TypeError, ValueError):
                        pass
        tables.append(t)
    return Catalog(docs, groups, tables, overlay.get("kha_nang") or {})


# ------------------------------------------------------------------ hiển thị (tất định)
def _fmt_date(s):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(s or ""))
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else None


def _num(n) -> str:
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else "?"


def _years(t: dict) -> str:
    return ", ".join(f"{k.lower()} {a}–{b}" for k, (a, b) in t["nam"].items())


def _is_score_table(t: dict) -> bool:
    return bool(t["nam"])                # bảng có cột năm (registry year_column) = bảng số liệu tuyển sinh


def _table_line(t: dict) -> str:
    if _is_score_table(t):
        n = f"{t['so_thuc_the']} ngành/chương trình" if t["so_thuc_the"] else "các ngành"
        return (f"**Bảng ngành tuyển sinh** ({_num(t['rows'])} dòng): {n}, theo năm và phương thức xét tuyển — "
                f"{_years(t)}")
    cols = ", ".join(c.lower() for c in t["cot"] if c not in ("Email", "Họ tên", "Số điện thoại", "Giới tính"))
    return f"**Bảng giảng viên** ({_num(t['rows'])} người): họ tên, email, {cols}"


def render_catalog(cat: Catalog, deictic: bool = False) -> str:
    n = len(cat.docs)
    lines = [f"Kho dữ liệu mình đang dùng để trả lời gồm **{n} văn bản** và **{len(cat.tables)} bảng dữ liệu**:", "",
             "**Bảng dữ liệu**"]
    lines += [f"- {_table_line(t)}" for t in cat.tables]
    lines += ["", "**Văn bản (theo nhóm)**"]
    for g in cat.groups:
        sfs = cat.docs_in_group(g["id"])
        if not sfs:
            continue
        lines.append(f"- *{g['ten']}* ({len(sfs)}): " + "; ".join(cat.docs[s]["ten"] for s in sfs))
    lines += ["", "Bạn có thể hỏi về nội dung một văn bản (ví dụ \"QĐ 830 gồm những nội dung gì\") hoặc hỏi trực tiếp "
                  "một câu cụ thể, mình sẽ tra trong các nguồn trên."]
    return "\n".join(lines)


def render_capability(cat: Catalog, samples=None) -> str:
    kn = cat.kha_nang
    lines = ["Mình là trợ lý hỏi đáp của Đại học Kinh tế Quốc dân (NEU), trả lời **dựa trên dữ liệu đã được nạp** "
             "(kèm trích nguồn). Bạn có thể hỏi:", ""]
    for t in cat.tables:
        if _is_score_table(t):
            lines.append(f"- **Điểm chuẩn, chỉ tiêu tuyển sinh** theo ngành, năm, phương thức xét tuyển ({_years(t)}); "
                         "so sánh giữa các năm / các ngành.")
        else:
            lines.append("- **Thông tin giảng viên**: học hàm, học vị, chức vụ, đơn vị công tác, lĩnh vực chuyên sâu, "
                         "email công vụ.")
    for g in cat.groups:
        sfs = cat.docs_in_group(g["id"])
        if not sfs:
            continue
        ex = "; ".join(cat.docs[s]["ten"] for s in sfs[:3]) + ("…" if len(sfs) > 3 else "")
        lines.append(f"- **{g['ten']}** ({len(sfs)} văn bản, ví dụ: {ex})")
    if kn.get("ghi_chu_nho_ngu_canh"):
        lines += ["", kn["ghi_chu_nho_ngu_canh"]]
    if kn.get("ngoai_pham_vi"):
        lines += ["", kn["ngoai_pham_vi"]]
    if samples:
        lines += ["", "Ví dụ câu hỏi: " + " · ".join(f"\"{s}\"" for s in samples[:4])]
    lines += ["", f"Muốn xem đủ danh sách {len(cat.docs)} văn bản, bạn hỏi \"kho dữ liệu của bạn gồm những gì\"."]
    return "\n".join(lines)


def doc_header(cat: Catalog, sf: str) -> str:
    return f"**{cat.docs[sf]['ten']}**"


def doc_facts(cat: Catalog, sf: str) -> str:
    d = cat.docs[sf]
    bits = [f"Loại: {d['loai_van_ban']}" if d.get("loai_van_ban") else None,
            f"Số hiệu: {d['so_hieu']}" if d.get("so_hieu") else None,
            f"Ngày ban hành: {_fmt_date(d.get('ngay_ban_hanh'))}" if _fmt_date(d.get("ngay_ban_hanh")) else None,
            "Trạng thái trong kho: hiện hành"]
    return " · ".join(b for b in bits if b)


def render_doc(cat: Catalog, sf: str) -> str:
    d = cat.docs[sf]
    tk = strip_vn(d["ten"])
    heads = [h for h in d["chuong_muc"] if strip_vn(h) not in tk]        # bỏ đề mục trùng chính tên văn bản
    lines = [f"Trong kho dữ liệu: {doc_header(cat, sf)}", f"_{doc_facts(cat, sf)}_", "", "**Các phần chính:**"]
    if heads:
        lines += [f"- {h}" for h in heads]
        if d["chuong_muc_them"]:
            lines.append(f"- … và {d['chuong_muc_them']} mục khác")
    else:
        lines.append("- (văn bản ngắn, không chia chương mục)")
    lines += ["", "Đây là mục lục lấy từ chính văn bản. Bạn muốn biết chi tiết phần nào thì hỏi tiếp"
                  + _example_followup(d) + " để mình trích đúng nội dung."]
    return "\n".join(lines)


def _example_followup(d: dict) -> str:
    sh = d.get("so_hieu") or ""
    first = next((h for h in d["chuong_muc"] if re.match(r"^Chương \S+ – ", h)), None)
    if first and "/QĐ" in sh:
        return f" (ví dụ \"{first.split('–')[0].strip()} của QĐ {sh.split('/')[0]} quy định gì\")"
    return ""


def _source_lines(cat: Catalog, sfs: list, max_docs: int = 10) -> list:
    lines = []
    for sf in sfs[:max_docs]:
        d = cat.docs[sf]
        extra = ", ".join(x for x in (d.get("so_hieu"), _fmt_date(d.get("ngay_ban_hanh"))) if x and x.split("/")[0] not in d["ten"])
        lines.append(f"- {doc_header(cat, sf)}" + (f" ({extra})" if extra else ""))
    if len(sfs) > max_docs:
        lines.append(f"- … và {len(sfs) - max_docs} văn bản khác")
    return lines


def overlay_key_report(overlay: dict, source_files) -> dict:
    """[meta2-S0] Đối chiếu khóa lớp phủ với source_file THẬT đang nạp (chỉ báo cáo, KHÔNG sửa dữ liệu).

    - khoa_khong_khop: khóa lớp phủ không ứng với văn bản nào → mục đó bị bỏ qua lặng lẽ (tên/nhóm/bí danh mất tác dụng);
    - van_ban_chua_co_lop_phu: văn bản đang nạp chưa có mục trong lớp phủ (vẫn hiện, nhóm "khác", tên = tieu_de);
    - goi_y: khóa lệch → source_file gần nhất chưa có lớp phủ (difflib, chỉ để người duyệt tham khảo)."""
    import difflib
    keys = list(((overlay or {}).get("docs") or {}).keys())
    sfs = [s for s in source_files if s]
    sset = set(sfs)
    bad = [k for k in keys if k not in sset]
    missing = [s for s in sfs if s not in set(keys)]
    goi_y = {}
    for k in bad:
        m = difflib.get_close_matches(k, missing or sfs, n=1, cutoff=0.6)
        if m:
            goi_y[k] = m[0]
    return {"khoa_khong_khop": bad, "van_ban_chua_co_lop_phu": missing, "goi_y": goi_y}


def load_overlay(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ [meta2] hỏi lại
def render_clarify_many(cat: Catalog, sfs: list, why: str = "") -> str:
    lines = ["Mình thấy có nhiều văn bản khớp với câu hỏi" + (f" ({why})" if why else "") + ":", ""]
    lines += _source_lines(cat, sfs, max_docs=8)
    lines += ["", "Bạn muốn hỏi văn bản nào? Hãy nêu rõ tên hoặc số hiệu kèm ngày ban hành."]
    return "\n".join(lines)


def render_clarify_deictic(cat: Catalog) -> str:
    ex = next((d for d in cat.docs.values() if d.get("so_hieu") and d["chat_luong"]["tot"]), None)
    eg = (f" (ví dụ \"QĐ {ex['so_hieu'].split('/')[0]} gồm những nội dung gì\")") if ex else ""
    return ("Mình chưa biết bạn đang nói tới văn bản nào — mình không xem được tài liệu bạn đang mở. "
            f"Bạn hãy nêu tên hoặc số hiệu văn bản{eg}. "
            f"Muốn xem danh sách {len(cat.docs)} văn bản và {len(cat.tables)} bảng dữ liệu mình đang có, "
            "bạn hỏi \"kho dữ liệu của bạn gồm những gì\".")
