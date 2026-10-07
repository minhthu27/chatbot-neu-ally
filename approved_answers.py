"""[K2] Câu trả lời ĐÃ DUYỆT — admin duyệt 1 lần, chatbot trả ngay (<1s, không
LLM) cho đúng câu hỏi đó, và TỰ NGỪNG dùng khi nguồn đổi.

Thiết kế (đã chốt trong plan 05/10):
- Khớp CHÍNH XÁC sau chuẩn hóa (mở rộng viết tắt + bỏ dấu + bỏ dấu câu) với câu
  gốc hoặc biến thể admin khai báo. KHÔNG dùng embedding (calibration: "2025" và
  "2026" đạt 0.895 -> trả nhầm năm).
- Chống stale KIỂU LƯỜI, kiểm tra mỗi lần phục vụ (không cần hook):
  * nguồn bảng: checksum dòng/bảng hiện tại == checksum lúc duyệt;
  * nguồn RAG : chunk còn tồn tại, nội dung không đổi, VÀ fingerprint index
    (vectorstore/fingerprint.txt) không đổi -> mọi lần rebuild index đều buộc
    admin "duyệt lại" câu dựa trên RAG (bảo thủ: không đoán "cùng chủ đề").
- Stale -> không dùng, rơi về pipeline bình thường; admin thấy "cần duyệt lại".

Module thuần: không import api8018/admin_api. Hai bên tự cung cấp hàm đọc
checksum/chunk hiện tại (provider) theo nguồn dữ liệu của mình.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import patterns
from json_store import read_json_safe, update_json
from multi_entity_matcher import normalize_vn

BASE = Path(__file__).resolve().parent
APPROVED_PATH = BASE / "data" / "processed" / "conflict" / "approved_answers.json"
FINGERPRINT_PATH = BASE / "data" / "processed" / "vectorstore" / "fingerprint.txt"

MAX_ANSWER_CHARS = 5000
MAX_VARIANTS = 20
MAX_HISTORY = 20

STATE_OK = "da_duyet"
STATE_STALE = "can_duyet_lai"
STATE_REVOKED = "da_huy"


# Từ đệm KHÔNG mang nghĩa phân biệt (đã normalize), bỏ khi so khớp — giữ nguyên
# năm/số/tên thực thể nên "2025" và "2026" vẫn là 2 khóa khác nhau. Cụm dài trước.
FILLER_PHRASES = ("cho minh hoi", "cho toi hoi", "cho em hoi", "la bao nhieu", "bao nhieu",
                  "nhu the nao", "the nao", "la gi", "nganh", "nam", "cua", "vay", "nhe", "a", "gi")


def question_key(question: str, abbr_map=None, abbr_patterns=None) -> str:
    """Chuẩn hóa câu hỏi để khớp chính xác: mở rộng viết tắt -> bỏ dấu, chữ
    thường -> bỏ dấu câu -> bỏ từ đệm -> gộp khoảng trắng. 'Điểm chuẩn CNTT
    2025?' và 'điểm chuẩn ngành công nghệ thông tin năm 2025 là bao nhiêu' cho
    cùng khóa."""
    # [L0b-P4] abbr_patterns (vd "k68" -> "khóa 68") áp cả khi không có từ điển — CÙNG hàm với /ask
    q = patterns.expand_abbreviations(question or "", abbr_map, abbr_patterns) \
        if (abbr_map or abbr_patterns) else (question or "")
    # Bỏ phần "(VIẾT TẮT)" do expand thêm vào để 2 cách viết cho cùng khóa.
    q = re.sub(r"\s*\([^()]{1,12}\)", " ", q)
    q = normalize_vn(q)
    q = re.sub(r"[^\w\s]", " ", q)
    q = " " + re.sub(r"\s+", " ", q).strip() + " "
    for f in FILLER_PHRASES:
        q = q.replace(f" {f} ", " ")
        q = q.replace(f" {f} ", " ")   # lần 2: cụm lặp liền nhau
    return re.sub(r"\s+", " ", q).strip()


def content_sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def read_index_fingerprint(path: Optional[Path] = None) -> Optional[str]:
    path = path or FINGERPRINT_PATH
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except Exception:
        return None


# ---------------------------------------------------------------- đọc / cache
_cache = {"mtime": None, "data": {}, "index": {}}


def _build_index(data: dict) -> dict:
    """{variant_key: record_key} — chỉ bản ghi chưa hủy. Trùng khóa -> bản duyệt mới nhất."""
    idx, when = {}, {}
    for rk, rec in data.items():
        if rec.get("revoked"):
            continue
        for k in [rec.get("key")] + list(rec.get("variant_keys") or []):
            if not k:
                continue
            at = rec.get("approved_at") or ""
            if k not in idx or at > when[k]:
                idx[k], when[k] = rk, at
    return idx


def load(path: Optional[Path] = None) -> dict:
    """Đọc có cache theo mtime: admin duyệt xong là có hiệu lực ở lần hỏi kế tiếp."""
    path = path or APPROVED_PATH
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        _cache.update(mtime=None, data={}, index={})
        return _cache
    if (path, mtime) != _cache["mtime"]:
        data = read_json_safe(path, dict)
        _cache.update(mtime=(path, mtime), data=data, index=_build_index(data))
    return _cache


def find(qkey: str, cache: dict) -> Optional[dict]:
    rk = cache["index"].get(qkey)
    return cache["data"].get(rk) if rk else None


# ---------------------------------------------------------------- stale check
def stale_reasons(rec: dict,
                  table_checksum: Callable[[str, str, str], Optional[str]],
                  chunk_sha: Callable[[str], Optional[str]],
                  index_fp: Optional[str]) -> list:
    """Danh sách lý do câu đã duyệt KHÔNG còn dùng được (rỗng = còn hiệu lực).
    table_checksum(table, pk_ref, scope) -> checksum hiện tại hoặc None.
    chunk_sha(chunk_id) -> sha nội dung chunk hiện tại hoặc None."""
    reasons = []
    if rec.get("revoked"):
        return ["Đã hủy duyệt"]
    src = rec.get("sources") or {}
    for t in src.get("tables") or []:
        try:
            cur = table_checksum(t.get("table"), t.get("pk"), t.get("scope") or "rows")
        except Exception as e:
            cur = None
            reasons.append(f"Không kiểm tra được bảng {t.get('table')}: {e}")
            continue
        if cur is None:
            reasons.append(f"Bản ghi nguồn không còn trong bảng {t.get('table')}")
        elif cur != t.get("checksum"):
            reasons.append(f"Dữ liệu bảng {t.get('table')} đã thay đổi")
    chunks = src.get("chunks") or []
    for ch in chunks:
        cur = chunk_sha(ch.get("chunk_id"))
        if cur is None:
            reasons.append(f"Đoạn tài liệu {ch.get('chunk_id')} không còn trong kho")
        elif cur != ch.get("sha"):
            reasons.append(f"Đoạn tài liệu {ch.get('chunk_id')} đã bị sửa")
    if chunks and rec.get("index_fp") != index_fp:
        reasons.append("Kho tài liệu RAG đã được cập nhật (rebuild) sau khi duyệt")
    return reasons


# ---------------------------------------------------------------- ghi
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_approval(record: dict, path: Optional[Path] = None, lock=None) -> dict:
    """Ghi/ghi đè bản ghi theo record['key'], giữ lịch sử phiên bản."""
    path = path or APPROVED_PATH
    def _apply(data: dict) -> dict:
        prev = data.get(record["key"])
        history = []
        version = 1
        if prev:
            history = list(prev.get("history") or [])
            history.append({k: v for k, v in prev.items() if k != "history"})
            history = history[-MAX_HISTORY:]
            version = int(prev.get("version") or 0) + 1
        data[record["key"]] = {**record, "version": version, "history": history}
        return data
    data = update_json(path, dict, _apply, thread_lock=lock)
    return data[record["key"]]


def revoke(key: str, by: str, path: Optional[Path] = None, lock=None) -> bool:
    path = path or APPROVED_PATH
    found = {"ok": False}

    def _apply(data: dict) -> dict:
        rec = data.get(key)
        if rec and not rec.get("revoked"):
            rec["revoked"] = True
            rec["revoked_at"] = _now()
            rec["revoked_by"] = by
            found["ok"] = True
        return data
    update_json(path, dict, _apply, thread_lock=lock)
    return found["ok"]


_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*[\w-]")
_PHONE_RE = re.compile(r"(?<!\d)0\d{8,10}(?!\d)")


def content_warnings(answer: str) -> list:
    """Cảnh báo trước khi duyệt/đẩy nội dung ra công khai (admin vẫn quyết)."""
    w = []
    if len(answer or "") > MAX_ANSWER_CHARS:
        w.append(f"Nội dung dài {len(answer)} ký tự (tối đa {MAX_ANSWER_CHARS}).")
    n_mail = len(set(_EMAIL_RE.findall(answer or "")))
    n_phone = len(set(_PHONE_RE.findall(answer or "")))
    if n_mail > 3 or n_phone > 3:
        w.append(f"Nội dung chứa {n_mail} email và {n_phone} số điện thoại — kiểm tra lại "
                 f"có phải danh sách cá nhân không.")
    return w


# ---------------------------------------------------------------- chunk provider
CHUNK_DIR = BASE / "data" / "processed" / "chunks"
_BAK_RE = re.compile(r"\.bak_\d{8}_\d{6}")
_chunk_cache: dict = {}   # path -> (mtime, {chunk_id: sha})


def chunk_sha_lookup(chunk_dir: Optional[Path] = None) -> Callable[[str], Optional[str]]:
    """Hàm chunk_id -> sha nội dung, CHỈ chunk đang 'active', đọc từ file chunk
    (cùng nguồn cho admin_api lẫn api8018). Cache theo mtime từng file. Chunk bị
    tắt/thay thế/xóa -> None -> câu đã duyệt dựa trên nó thành 'cần duyệt lại'."""
    import json
    chunk_dir = chunk_dir or CHUNK_DIR
    merged: dict = {}
    for p in sorted(chunk_dir.glob("*.json")):
        if _BAK_RE.search(p.name):
            continue
        try:
            mtime = p.stat().st_mtime
        except FileNotFoundError:
            continue
        hit = _chunk_cache.get(p)
        if not hit or hit[0] != mtime:
            try:
                chunks = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            m = {}
            for c in chunks:
                md = c.get("metadata") or {}
                if md.get("chunk_id") and md.get("trang_thai") == "active":
                    m[md["chunk_id"]] = content_sha(c.get("content", ""))
            hit = (mtime, m)
            _chunk_cache[p] = hit
        merged.update(hit[1])
    return merged.get
