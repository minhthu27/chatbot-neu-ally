"""[phanhoi] Câu hỏi GIỚI THIỆU trường/khoa/ngành: trả lời gọn (giới hạn số từ) + chỉ giữ ngữ cảnh nói về đúng thực thể.

Vì sao: "giới thiệu trường công nghệ" sinh 600–800 token (15–27 s khi máy chủ LLM bận), ngữ cảnh kèm 4 đoạn "Quy chế công
tác văn thư" không liên quan. Thời gian tổng hợp tỉ lệ với số token đầu ra -> giới hạn độ dài là cách giảm mạnh nhất.

Chống overfit: không có tên đơn vị/ngành cụ thể. Nhận diện bằng từ khóa ý hỏi ("giới thiệu", "tổng quan"…) + danh từ loại
(trường/khoa/viện/ngành…); câu tra cứu/thống kê/liệt kê (bao nhiêu, những … nào, học phí, môn gì…) KHÔNG bị giới hạn.
Mọi danh sách từ khóa và số từ có thể ghi đè ở general_config.json -> rag.intro_length.

Module thuần (chỉ normalize_vn) để unit test không cần LLM/FAISS.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from multi_entity_matcher import normalize_vn

DEFAULT_WORDS = {"truong": 200, "khoa": 180, "nganh": 150}

_TRIGGER_RE = re.compile(
    r"\bgioi thieu\b|\btong quan\b|\bkhai quat\b|\bthong tin (?:chung |tong quan )?(?:ve|cua)\b|\btim hieu(?: them)? ve\b"
    r"|\bnoi (?:qua )?ve\b|\bmo ta ve\b|\bco (?:gi|diem gi) (?:noi bat|dac biet)\b|\bdiem noi bat\b")
# "ngành X là gì", "khoa Y là đơn vị như thế nào" — mô tả, chỉ khi câu nêu danh từ loại
_WHAT_IS_RE = re.compile(r"\bla (?:gi|nganh gi|(?:nganh|khoa|don vi|truong) (?:nhu the nao|ra sao))\s*\??$")

# loại thực thể -> danh từ (bỏ dấu). "đại học" trần KHÔNG tính (vd "quy chế đào tạo trình độ đại học").
_KIND_NOUNS = (
    ("truong", r"\btruong\b|\bneu\b|\bktqd\b|\bdhktqd\b|\bdai hoc kinh te quoc dan\b"),
    ("khoa", r"\bkhoa\b|\bvien\b|\btrung tam\b|\bphong\b|\bbo mon\b|\bdon vi\b"),
    ("nganh", r"\bnganh\b|\bchuong trinh\b|\bchuyen nganh\b"),
)

# câu tra cứu / thống kê / liệt kê / quy định: cần trả lời ĐẦY ĐỦ -> không giới hạn
_EXCLUDE_RE = re.compile(
    r"\bbao nhieu\b|\bliet ke\b|\bdanh sach\b|\bke ten\b|\bhoc phi\b|\bdiem (?:chuan|trung tuyen|xet tuyen|san)\b"
    r"|\bchi tieu\b|\bto hop\b|\bma (?:nganh|xet tuyen|tuyen sinh)\b|\bhoc (?:gi|nhung)\b|\bmon (?:gi|hoc)\b|\bhoc phan\b"
    r"|\blich (?:hoc|thi|trinh|tuyen sinh|nhap hoc|bao ve)\b|\bthoi gian\b|\bdieu kien\b|\bso dien thoai\b|\bsdt\b|\bemail\b|\bdia chi\b|\bo dau\b|\blien he\b"
    r"|\bai la\b|\bso sanh\b|\bkhac nhau\b|\bkhac gi\b|\bquy che\b|\bquy dinh\b|\bquyet dinh\b|\bthong bao\b|\bthu tuc\b"
    r"|\bhoc bong\b|\bphuong thuc\b|\bco hoi nghe nghiep\b|\bviec lam\b|(?<!the )\bnao\b")
_COUNT_DIA_RE = re.compile(r"\bmấy\b")          # "mấy" ≠ "máy" (học máy) -> xét trên chữ CÓ dấu


def _cfg(cfg: Optional[dict]) -> dict:
    c = (cfg or {}).get("intro_length") if isinstance(cfg, dict) else None
    return c if isinstance(c, dict) else {}


def classify(question: str, rag_cfg: Optional[dict] = None) -> Optional[tuple]:
    """(loại, số từ) nếu là câu GIỚI THIỆU chung về trường/khoa/ngành, ngược lại None. rag_cfg = general_config['rag']."""
    c = _cfg(rag_cfg)
    if c.get("enabled") is False or not question:
        return None
    q = normalize_vn(question).lower()
    q = re.sub(r"[^\w\s?]", " ", q)
    q = re.sub(r"\s+", " ", q).strip()
    raw = unicodedata.normalize("NFC", question).lower()
    extra_ex = [normalize_vn(x).lower() for x in (c.get("exclude") or []) if isinstance(x, str)]
    if _EXCLUDE_RE.search(q) or _COUNT_DIA_RE.search(raw) or any(re.search(rf"\b{re.escape(x)}\b", q) for x in extra_ex if x):
        return None
    extra_tr = [normalize_vn(x).lower() for x in (c.get("triggers") or []) if isinstance(x, str)]
    trig = _TRIGGER_RE.search(q) or next((m for x in extra_tr if x for m in [re.search(rf"\b{re.escape(x)}\b", q)] if m), None)
    # "ngành X là gì" = mô tả; "ngành X CÓ mã/tổ hợp… là gì" = hỏi một thuộc tính -> không phải giới thiệu
    # "Sứ mệnh CỦA khoa X là gì" cũng là thuộc tính -> dạng "là gì" chỉ nhận khi câu MỞ ĐẦU bằng danh từ loại
    what = (_WHAT_IS_RE.search(q) if re.match(r"(?:nganh|chuong trinh|chuyen nganh|khoa|truong|vien|trung tam)\b", q)
            and not re.search(r"\b(?:co|cua)\b", q) else None)
    if not trig and not what:
        return None
    start = trig.end() if trig else 0
    kind, best = None, None
    for k, pat in _KIND_NOUNS:                   # danh từ loại XUẤT HIỆN SỚM NHẤT sau từ khóa ý hỏi quyết định loại
        m = re.search(pat, q[start:]) or (re.search(pat, q) if not trig else None)
        if m and (best is None or m.start() < best):
            kind, best = k, m.start()
    if kind is None:
        return None                              # không nêu trường/khoa/ngành (vd "giới thiệu quy trình…") -> không giới hạn
    words = {**DEFAULT_WORDS, **{k: v for k, v in (c.get("words") or {}).items() if isinstance(v, int) and v > 0}}
    return kind, words[kind]


_FILLER = ("ve", "chung", "cua", "truong", "dai hoc", "dh", "tong quan", "khai quat", "thong tin", "gioi thieu", "tim hieu",
           "mot", "cho", "minh", "toi", "em", "xin", "hay", "nhe", "di", "a", "giup", "ban", "noi", "mo ta", "them", "duoc", "khong")


def whole_institution(question: str, phrases: list) -> bool:
    """[instov] Câu giới thiệu CHÍNH trường (Đại học) — nêu tên trường ("Đại học KTQD", "NEU", "Trường ĐH Kinh tế Quốc dân") và
    KHÔNG nêu thêm đơn vị/ngành nào khác ("giới thiệu về Đại học KTQD" có; "giới thiệu trường công nghệ" không). `phrases` =
    cụm tên trường đã bỏ dấu (multi_entity_matcher._institution_phrases)."""
    q = normalize_vn(question or "").lower()
    q = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", q)).strip()
    hit = False
    for p in sorted(phrases or (), key=len, reverse=True):
        q2 = re.sub(rf"\b{re.escape(p)}\b", " ", q)
        hit, q = hit or q2 != q, q2
    if not hit:
        return False
    for f in sorted(_FILLER, key=len, reverse=True):
        q = re.sub(rf"\b{re.escape(f)}\b", " ", q)
    return not q.strip()


DEFAULT_BARE_SUBJECTS = ("truong dai hoc nay", "truong dai hoc", "dai hoc nay", "dai hoc", "nha truong", "truong minh", "truong ta")
DEFAULT_UNIT_NOUNS = ("truong", "khoa", "vien", "trung tam", "phong ban", "phong", "bo mon", "don vi")
_ENUM = (r"(?:(?:co|gom|bao gom|gom co)\s+(?:nhung |cac |may |bao nhieu |tat ca |nhung ngoai )?{n}\b"
         r"|^(?:cac|nhung|danh sach(?: cac)?|ke ten(?: cac)?|liet ke(?: cac)?|tat ca(?: cac)?)\s+{n}\b)")


def unit_question(question: str, phrases: list, rag_cfg: Optional[dict] = None) -> Optional[str]:
    """[unitq] Câu LIỆT KÊ đơn vị của CHÍNH trường ("Đại học KTQD có những trường nào", "NEU có mấy viện", "các trường thành viên
    của Đại học KTQD") -> danh từ loại đơn vị (bỏ dấu: "truong", "vien"…); ngược lại None. Yêu cầu có tên trường (`phrases`)
    và danh từ loại ở ngay sau "có/gồm (những|các|mấy|bao nhiêu)" hoặc mở đầu câu; "Trường X có những khoa nào" (X ≠ tên
    trường) không tính. Danh từ loại cấu hình rag.institution_unit_nouns."""
    c = (rag_cfg or {}).get("institution_unit_nouns")
    nouns = [normalize_vn(x).lower() for x in c if isinstance(x, str)] if isinstance(c, list) and c else list(DEFAULT_UNIT_NOUNS)
    q = normalize_vn(question or "").lower()
    q = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", q)).strip()
    hit = False
    for p in sorted(phrases or (), key=len, reverse=True):
        q2 = re.sub(rf"\b{re.escape(p)}\b", " ", q)
        hit, q = hit or q2 != q, q2
    if not hit:
        # [bare] chủ ngữ "đại học"/"trường đại học" TRẦN = chính trường (hệ thống chỉ có dữ liệu của một trường): "đại học gồm những
        # trường nào", "các trường thành viên của đại học". Chỉ khi nó mở đầu hoặc đóng cuối câu ("Viện đào tạo sau đại học có…" không tính).
        bs = (rag_cfg or {}).get("institution_bare_subjects")
        bare = [normalize_vn(x).lower() for x in bs if isinstance(x, str)] if isinstance(bs, list) and bs else list(DEFAULT_BARE_SUBJECTS)
        alts = "|".join(re.escape(b) for b in sorted(bare, key=len, reverse=True))
        q2 = re.sub(rf"^(?:{alts})\s+(?=(?:co|gom|bao gom)\b)", "", q)
        q2 = re.sub(rf"\s+(?:cua|trong)\s+(?:{alts})$", "", q2)
        if q2 == q:
            return None
        hit, q = True, q2
    q = re.sub(r"\s+", " ", re.sub(r"\b(?:cua|dai hoc|dh)\b", " ", q)).strip()
    for n in sorted(nouns, key=len, reverse=True):
        if re.search(_ENUM.format(n=re.escape(n)), q):
            return n
    return None


_LABEL = {"truong": "trường/đơn vị lớn", "khoa": "khoa/viện/đơn vị", "nganh": "ngành/chương trình đào tạo"}


def length_instruction(kind: str, words: int) -> str:
    """Dòng yêu cầu độ dài nối vào CUỐI phần người dùng của prompt tổng hợp (không đổi tiền tố -> giữ KV cache)."""
    units = ("TÊN các đơn vị/ngành trực thuộc (mỗi đơn vị một dòng, tên ngành của đơn vị viết gọn trong ngoặc)"
             if kind in ("truong", "khoa") else "tên khoa/đơn vị quản lý và mã/tên khác của ngành (nếu có)")
    return (f"YÊU CẦU ĐỘ DÀI: đây là câu hỏi GIỚI THIỆU chung về {_LABEL[kind]}. Phần mô tả viết gọn khoảng {words} từ "
            f"(không quá {words + 40} từ), không tính danh sách tên. Vẫn giữ câu mở đầu nêu nguồn và câu kết. Ưu tiên giữ: "
            f"đơn vị/ngành là gì, thuộc đơn vị nào, đặc điểm/thế mạnh nổi bật nhất, và {units} — KHÔNG bỏ sót tên nào có "
            f"trong ngữ cảnh. Không kể chi tiết học phần, môn học, cơ hội nghề nghiệp, lịch sử dài dòng hay nội dung của "
            f"đơn vị khác. Không bịa thêm để đủ độ dài.")


def entity_keys(titles) -> list:
    """Cụm khóa (bỏ dấu) của tiêu đề mục: bỏ phần trong ngoặc ("KẾ TOÁN (ĐHCQ)" -> "ke toan"). Cần ≥ 2 từ, hoặc 1 từ dài
    ≥ 6 ký tự ("MARKETING (ĐHCQ)" -> "marketing"; không có khóa thì mọi đoạn ngoài mục bị bỏ — lọc quá mạnh)."""
    out = []
    for t in titles or ():
        k = normalize_vn(re.sub(r"\([^)]*\)", " ", str(t))).lower()
        k = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", k)).strip()
        if (len(k.split()) >= 2 or len(k) >= 6) and k not in out:
            out.append(k)
    return out


def mentions(text: str, keys: list) -> bool:
    t = normalize_vn(text or "").lower().replace("_", " ")
    t = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t))
    return any(re.search(rf"\b{re.escape(k)}\b", t) for k in keys)
