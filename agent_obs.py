"""[faq70-d3] Làm sạch Observation dạng bảng markdown của Pandas agent TRƯỚC bộ lọc "đầu ra debug".

D2-15 ("Liệt kê điểm chuẩn ngành X trong 3 năm"): agent in đúng bảng đã lọc theo thực thể, nhưng bảng kèm một cột KHÔNG có
dữ liệu ở mọi dòng (vd GhiChuHeSo toàn NaN) -> mẫu "| nan |" của bộ lọc debug chặn cả câu trả lời đúng. Cột rỗng ở MỌI dòng
không mang thông tin nên bỏ khỏi bảng; bộ lọc debug GIỮ NGUYÊN (NaN lẻ tẻ, tra một ô ra NaN vẫn bị chặn như cũ).

Chỉ bỏ cột khi: bảng có ≥ 2 dòng dữ liệu, cột rỗng ở mọi dòng, câu hỏi KHÔNG hỏi chính cột đó (tên cột / nhãn cột không có
trong câu), và sau khi bỏ còn ≥ 2 cột. Không phụ thuộc tên bảng, tên cột hay câu hỏi cụ thể."""
import re
import unicodedata

_EMPTY_CELLS = {"", "nan", "none", "nat", "<na>", "null", "-"}
_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _nd(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower().replace("đ", "d"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).split())


def _cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def drop_empty_md_columns(text: str, question: str = "", column_labels: dict = None) -> str:
    """Trả lại text với các cột rỗng-toàn-bộ đã bỏ khỏi từng bảng markdown (bảng không đạt điều kiện giữ nguyên)."""
    if not text or "|" not in text:
        return text
    lines = text.split("\n")
    nq = " " + _nd(question) + " "
    labels = {str(k): str(v) for k, v in (column_labels or {}).items()}
    out, i = [], 0
    while i < len(lines):
        if (lines[i].lstrip().startswith("|") and i + 1 < len(lines) and _SEP_RE.match(lines[i + 1])
                and "|" in lines[i + 1]):
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            out.extend(_clean_block(lines[i:j], nq, labels))
            i = j
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def _clean_block(block: list, nq: str, labels: dict) -> list:
    head, sep, body = _cells(block[0]), _cells(block[1]), [_cells(l) for l in block[2:]]
    n = len(head)
    if len(body) < 2 or len(sep) != n or any(len(r) != n for r in body):
        return block
    def asked(col):
        names = [col, labels.get(col, "")]
        return any(x and " " + x + " " in nq for x in (_nd(nm) for nm in names))
    drop = [k for k in range(n) if all(r[k].lower() in _EMPTY_CELLS for r in body) and not asked(head[k])]
    keep = [k for k in range(n) if k not in drop]
    if not drop or len(keep) < 2:
        return block
    fmt = lambda row: "| " + " | ".join(row[k] for k in keep) + " |"
    return [fmt(head), fmt(sep)] + [fmt(r) for r in body]
