"""[m5] Cá nhân hóa tối thiểu (Q4): hồ sơ 4 trường, đồng ý riêng, CHỈ dùng để điền slot + xưng hô.

  preferred_name  tên gọi (≤ 40 ký tự)            → xưng hô (1 dòng cuối prompt ở đường có LLM)
  entry_year      năm nhập học → khóa K = năm − cohort_base_year (2024 → K66)   → "học phí khóa em" → "học phí khóa 66"
  program_code    mã ngành có trong bảng ngành (registry)                        → "điểm chuẩn ngành em" → "… ngành Marketing"
  interests       danh mục cố định (general_config personalization.interests)   → gợi ý câu hỏi ở màn chào
KHÔNG lưu MSSV, ngày sinh, SĐT, địa chỉ. Hồ sơ không làm đổi số liệu / nguồn trả lời; câu đã điền luôn hiện "Hiểu câu hỏi là".
Module thuần (không Flask / matcher): danh sách ngành hợp lệ truyền vào dạng {code: name}.
"""
from __future__ import annotations

import re
import time

DEFAULTS = {
    "cohort_base_year": 1958,                 # K66 nhập học 2024; K68 = 2026 (học phí "khóa 68")
    "interests": {
        "tuyen_sinh": "Tuyển sinh, điểm chuẩn",
        "hoc_phi": "Học phí",
        "hoc_bong": "Học bổng",
        "quy_che": "Quy chế đào tạo",
        "tot_nghiep": "Tốt nghiệp",
        "ktx": "Ký túc xá",
        "giang_vien": "Giảng viên",
    },
    "interest_questions": {
        "tuyen_sinh": "Điểm chuẩn ngành {program} năm {last_year} là bao nhiêu?",
        "hoc_phi": "Học phí khóa {cohort} là bao nhiêu?",
        "hoc_bong": "Điều kiện xét học bổng khuyến khích học tập là gì?",
        "quy_che": "Điều kiện để được xét tốt nghiệp là gì?",
        "tot_nghiep": "Điều kiện để được xét tốt nghiệp là gì?",
        "ktx": "Trường có ký túc xá cho sinh viên không?",
        "giang_vien": "Danh sách giảng viên khoa của ngành {program}",
    },
    # cụm chỉ "của người hỏi" (so trên chữ CÓ DẤU, ranh giới từ)
    "self_words": ["em", "mình", "tôi", "con", "của em", "của mình", "của tôi", "em đang học", "mình đang học",
                   "tôi đang học"],
}

NAME_MAX = 40
_PARTICLES = {"nhé", "nha", "nhá", "nhe", "ạ", "đi", "với", "nhỉ"}
_CTRL = re.compile(r"[\x00-\x1f\x7f<>]")


def cfg_of(general: dict) -> dict:
    c = dict(DEFAULTS)
    c.update(((general or {}).get("personalization") or {}))
    return c


class ProfileError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def cohort_of(entry_year, cfg: dict):
    try:
        return int(entry_year) - int(cfg["cohort_base_year"])
    except (TypeError, ValueError):
        return None


def validate_profile(data: dict, programs: dict, cfg: dict, now_year: int = None) -> dict:
    """Hồ sơ sạch từ dữ liệu người dùng gửi (trường thiếu = bỏ trống). Sai → ProfileError."""
    now_year = now_year or time.gmtime().tm_year
    if not isinstance(data, dict):
        raise ProfileError("bad_profile", "Dữ liệu hồ sơ không hợp lệ.")
    out = {}
    name = data.get("preferred_name")
    if name not in (None, ""):
        if not isinstance(name, str):
            raise ProfileError("bad_name", "Tên gọi không hợp lệ.")
        name = " ".join(_CTRL.sub("", name).split())[:NAME_MAX]
        if name:
            out["preferred_name"] = name
    y = data.get("entry_year")
    if y not in (None, ""):
        try:
            y = int(y)
        except (TypeError, ValueError):
            raise ProfileError("bad_year", "Năm nhập học không hợp lệ.")
        if not (2000 <= y <= now_year + 1):
            raise ProfileError("bad_year", f"Năm nhập học phải trong 2000–{now_year + 1}.")
        out["entry_year"] = y
    code = data.get("program_code")
    if code not in (None, ""):
        if str(code) not in programs:
            raise ProfileError("bad_program", "Mã ngành không có trong danh sách ngành của trường.")
        out["program_code"] = str(code)
    ints = data.get("interests")
    if ints not in (None, ""):
        if not isinstance(ints, list) or any(not isinstance(i, str) for i in ints):
            raise ProfileError("bad_interests", "Sở thích không hợp lệ.")
        allowed = set(cfg["interests"])
        bad = [i for i in ints if i not in allowed]
        if bad:
            raise ProfileError("bad_interests", "Sở thích không thuộc danh mục cho phép.")
        out["interests"] = list(dict.fromkeys(ints))
    if out:
        out["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return out


def has_consent(user: dict) -> bool:
    return bool((((user or {}).get("consent") or {}).get("personalization") or {}).get("granted"))


# ---------------- điền slot (0 LLM) ----------------
# "ngành em HỎI lúc nãy", "ngành em MUỐN học" → không phải "ngành của em" (cq1 #106) → không điền từ hồ sơ
_NOT_POSSESSIVE = r"(?!\s+(?:vừa|đã|hỏi|nói|nhắc|muốn|thích|định|quan tâm|tìm|chọn|sắp|sẽ|tính|đang hỏi|đang tìm|đang phân vân))"


def _self_alt(cfg) -> str:
    words = sorted(cfg["self_words"], key=len, reverse=True)
    return "|".join(re.escape(w) for w in words)


def self_reference(question: str, cfg: dict) -> list:
    """Các slot người hỏi nói tới "của mình": ['cohort', 'program', 'entry_year'] (theo thứ tự xuất hiện)."""
    q = " ".join((question or "").lower().split())
    a = _self_alt(cfg)
    found = []
    if re.search(rf"(?<!\w)(?:khóa|khoá|k)\s+(?:{a})(?!\w){_NOT_POSSESSIVE}", q):
        found.append("cohort")
    if re.search(rf"(?<!\w)ngành\s+(?:{a})(?!\w){_NOT_POSSESSIVE}", q):
        found.append("program")
    if re.search(rf"(?<!\w)năm\s+(?:{a})\s+(?:nhập học|vào trường|vào học)(?!\w)", q):
        found.append("entry_year")
    return found


def fill_slots(question: str, profile: dict, programs: dict, cfg: dict):
    """(câu đã điền, [trường đã dùng], [trường thiếu]). Không có gì để điền → (question, [], [])."""
    need = self_reference(question, cfg)
    if not need:
        return question, [], []
    a = _self_alt(cfg)
    q, used, missing = question, [], []
    p = profile or {}
    if "cohort" in need:
        k = cohort_of(p.get("entry_year"), cfg)
        if k:
            q = re.sub(rf"(?i)(?<!\w)(khóa|khoá|k)\s+(?:{a})(?!\w){_NOT_POSSESSIVE}", f"khóa {k}", q)
            used.append("entry_year")
        else:
            missing.append("entry_year")
    if "program" in need:
        name = programs.get(str(p.get("program_code") or ""))
        if name:
            q = re.sub(rf"(?i)(?<!\w)ngành\s+(?:{a})(?!\w){_NOT_POSSESSIVE}", f"ngành {name}", q)
            used.append("program_code")
        else:
            missing.append("program_code")
    if "entry_year" in need:
        y = p.get("entry_year")
        if y:
            q = re.sub(rf"(?i)(?<!\w)năm\s+(?:{a})\s+(nhập học|vào trường|vào học)(?!\w)", f"năm {y}", q)
            used.append("entry_year")
        else:
            missing.append("entry_year")
    return q, list(dict.fromkeys(used)), list(dict.fromkeys(missing))


def prompt_line(profile: dict, programs: dict, cfg: dict) -> str:
    """1 dòng ngắn cho xưng hô (đường có LLM) — rỗng nếu không có gì."""
    p = profile or {}
    parts = []
    if p.get("preferred_name"):
        parts.append(f"bạn {p['preferred_name']}")
    k = cohort_of(p.get("entry_year"), cfg)
    if k:
        parts.append(f"sinh viên K{k} (nhập học {p['entry_year']})")
    if programs.get(str(p.get("program_code") or "")):
        parts.append(f"ngành {programs[str(p['program_code'])]}")
    return ", ".join(parts)


# ---------------- học từ hội thoại (CHỈ đề xuất — người dùng bấm "Lưu" mới lưu) ----------------
def extract_self_intro(question: str, profile: dict, programs: dict, cfg: dict) -> dict:
    """{field: value} người hỏi tự nói về mình mà KHÁC hồ sơ hiện có. Chỉ khi có đại từ ngôi 1 + động từ giới thiệu."""
    q = " ".join((question or "").split())
    ql = q.lower()
    p = profile or {}
    out = {}
    me = r"(?:em|mình|tôi|con)"
    m = re.search(rf"(?<!\w){me}\s+(?:là\s+)?(?:sinh viên\s+|sv\s+)?(?:khóa|khoá|k)\s*(\d{{2}})(?!\d)", ql)
    if m:
        y = int(m.group(1)) + int(cfg["cohort_base_year"])
        if y != p.get("entry_year") and 2000 <= y <= time.gmtime().tm_year + 1:
            out["entry_year"] = y
    m = re.search(rf"(?<!\w){me}\s+(?:vào trường|nhập học|vào học)\s+(?:năm\s+)?((?:19|20)\d\d)(?!\d)", ql)
    if m and int(m.group(1)) != p.get("entry_year"):
        out["entry_year"] = int(m.group(1))
    if re.search(rf"(?<!\w){me}\s+(?:đang\s+)?học\s+(?:ở\s+)?(?:ngành\s+)", ql) or re.search(
            rf"(?<!\w){me}\s+là\s+sinh viên\s+ngành\s+", ql):
        best = None
        for code, name in programs.items():
            n = name.lower()
            if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", ql) and (best is None or len(n) > len(best[1])):
                best = (code, n)
        if best and best[0] != str(p.get("program_code") or ""):
            out["program_code"] = best[0]
    m = re.search(rf"(?:gọi|xưng)\s+{me}\s+là\s+([^\s,.!?]+(?:\s+[^\s,.!?]+)?)", q, re.I) or re.search(
        rf"(?<!\w)tên\s+{me}\s+là\s+([^\s,.!?]+(?:\s+[^\s,.!?]+)?)", q, re.I)
    if m:
        ws = _CTRL.sub("", m.group(1)).split()
        ws = ws[:1] + [w for w in ws[1:2] if w[:1].isupper() and w.lower() not in _PARTICLES]   # "Minh nhé" → "Minh"
        nm = " ".join(w for w in ws if w.lower() not in _PARTICLES)[:NAME_MAX]
        if nm and nm != p.get("preferred_name"):
            out["preferred_name"] = nm
    return out


def interest_questions(profile: dict, programs: dict, cfg: dict, last_year: int) -> list:
    p = profile or {}
    prog = programs.get(str(p.get("program_code") or ""))
    k = cohort_of(p.get("entry_year"), cfg)
    out = []
    for i in p.get("interests") or []:
        t = (cfg.get("interest_questions") or {}).get(i)
        if not t or ("{program}" in t and not prog) or ("{cohort}" in t and not k):
            continue
        out.append(t.format(program=prog or "", cohort=k or "", last_year=last_year))
    return list(dict.fromkeys(out))[:4]
