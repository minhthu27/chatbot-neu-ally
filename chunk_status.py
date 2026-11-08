"""Quy ước trạng thái + định danh chunk — dùng chung cho pipeline_pdf.py
(finalize), conflict_detection.py và admin_api.py.

Tách module riêng (không import pipeline_pdf.py) để conflict_detection.py /
admin_api.py không phải kéo theo pdf2image, langchain_ollama...

NGUYÊN TẮC: chỉ hành động xác nhận TƯỜNG MINH của admin (Xác nhận & áp dụng
trong luồng kiểm tra xung đột, hoặc nút "Xác nhận không có xung đột") mới được
chuyển chunk sang 'active'. Mọi chunk mới/đổi nội dung mặc định 'cho_duyet'.

[cautruc] NGOẠI LỆ kế thừa duyệt (cờ môi trường CHUNK_INHERIT_APPROVAL, mặc định bật; "0" = như cũ): chunk mới chỉ do CHIA
LẠI văn bản (đổi cách cắt đoạn, không đổi chữ) mà MỌI dòng của nó đều nằm trong các chunk cũ ĐANG 'active' (và không dòng nào
thuộc chunk cũ bị loại/vô hiệu) -> kế thừa 'active' + valid_from/valid_to của các chunk nguồn (khi chúng thống nhất), đánh dấu
metadata 'ke_thua_duyet'. Chữ admin đã duyệt vẫn là chữ đó; dòng nào mới/sửa -> cả chunk 'cho_duyet' như trước.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Union

from json_store import update_json

TRANG_THAI_ACTIVE = "active"
TRANG_THAI_CHO_DUYET = "cho_duyet"
TRANG_THAI_HOP_LE = (TRANG_THAI_ACTIVE, TRANG_THAI_CHO_DUYET,
                     "bi_bo_qua", "vo_hieu_hoa", "thay_the")

# Metadata do luồng xung đột/admin gán — phải giữ lại khi finalize chunk lại
# mà nội dung đoạn không đổi.
PRESERVED_META_FIELDS = ("chunk_id", "trang_thai", "valid_from", "valid_to",
                         "nhan_phan_biet", "source_file", "duong_dan_goc",
                         "da_sua_tay_luc")


def content_hash(content: str) -> str:
    return hashlib.sha1((content or "").strip().encode("utf-8")).hexdigest()


def stable_chunk_id(base_name: str, content: str, used_ids: set) -> str:
    """ID ổn định theo nội dung (không theo vị trí) — chunk lại file sau khi
    sửa .md không làm lệch ID của các đoạn không đổi. Trùng nội dung trong
    cùng file thì thêm hậu tố -2, -3..."""
    base_id = f"{base_name}::h{content_hash(content)[:10]}"
    cid, n = base_id, 1
    while cid in used_ids:
        n += 1
        cid = f"{base_id}-{n}"
    used_ids.add(cid)
    return cid


def merge_with_previous(base_name: str, new_chunks: list, old_chunks: list) -> tuple:
    """Gắn metadata cũ cho chunk mới có nội dung trùng chunk cũ; chunk mới/đổi
    nội dung -> 'cho_duyet' + ID ổn định. Trả về (chunks, so_giu, so_cho_duyet,
    so_bi_loai)."""
    old_by_hash: dict = {}
    for c in old_chunks or []:
        old_by_hash.setdefault(content_hash(c.get("content", "")), []).append(c)

    used_ids: set = set()
    kept = pending = 0
    inherit = os.getenv("CHUNK_INHERIT_APPROVAL", "1") != "0"
    line_src = _approved_lines(old_chunks) if inherit else {}
    for c in new_chunks:
        md = c.setdefault("metadata", {})
        bucket = old_by_hash.get(content_hash(c.get("content", "")))
        old = bucket.pop(0) if bucket else None
        old_md = (old or {}).get("metadata", {})
        if old is not None and old_md.get("chunk_id") and old_md["chunk_id"] not in used_ids:
            for k in PRESERVED_META_FIELDS:
                if k in old_md:
                    md[k] = old_md[k]
            md.setdefault("trang_thai", TRANG_THAI_CHO_DUYET)
            used_ids.add(md["chunk_id"])
            kept += 1
        else:
            md["chunk_id"] = stable_chunk_id(base_name, c.get("content", ""), used_ids)
            md["trang_thai"] = TRANG_THAI_CHO_DUYET
            got = _inherited_meta(c.get("content", ""), line_src) if inherit else None
            if got is not None:
                md.update(got)
                md["trang_thai"] = TRANG_THAI_ACTIVE
                md["ke_thua_duyet"] = True
                kept += 1
            else:
                pending += 1
        md["source_file"] = base_name
    removed = sum(len(v) for v in old_by_hash.values())
    return new_chunks, kept, pending, removed


_INHERIT_FIELDS = ("valid_from", "valid_to", "nhan_phan_biet")


def _norm_line(line: str) -> str:
    return re.sub(r"\s+", " ", line or "").strip()


def _approved_lines(old_chunks: list) -> dict:
    """{dòng chuẩn hóa: tuple giá trị _INHERIT_FIELDS} của các chunk cũ ACTIVE; dòng xuất hiện ở chunk cũ KHÔNG active
    (bị loại/vô hiệu/chờ duyệt) hoặc ở các chunk active có thời hiệu khác nhau -> None (không được dùng để kế thừa)."""
    out: dict = {}
    for c in old_chunks or []:
        md = c.get("metadata", {}) or {}
        ok = md.get("trang_thai") == TRANG_THAI_ACTIVE
        val = tuple(md.get(k) for k in _INHERIT_FIELDS) if ok else None
        for ln in (c.get("content") or "").splitlines():
            n = _norm_line(ln)
            if not n:
                continue
            if n not in out:
                out[n] = val
            elif out[n] != val:
                out[n] = None
    return out


def _inherited_meta(content: str, line_src: dict):
    """Metadata kế thừa nếu MỌI dòng của chunk mới thuộc chunk cũ active cùng thời hiệu; ngược lại None."""
    vals = set()
    lines = [_norm_line(ln) for ln in (content or "").splitlines() if _norm_line(ln)]
    if not lines:
        return None
    for n in lines:
        v = line_src.get(n)
        if v is None:
            return None
        vals.add(v)
    if len(vals) != 1:
        return None
    return {k: x for k, x in zip(_INHERIT_FIELDS, vals.pop()) if x is not None}


def update_chunk_file(path: Union[str, Path], updater, must_exist: bool = True):
    """Đọc-sửa-ghi file chunk với flock + ghi nguyên tử (json_store) — tránh
    mất cập nhật khi admin_api và subprocess conflict_detection cùng ghi.
    must_exist=True: file chưa có -> FileNotFoundError (KHÔNG tự tạo file rỗng)."""
    if must_exist and not Path(path).exists():
        raise FileNotFoundError(str(path))
    return update_json(path, list, updater)


def count_status(chunks: list) -> dict:
    out: dict = {}
    for c in chunks:
        st = c.get("metadata", {}).get("trang_thai") or "?"
        out[st] = out.get(st, 0) + 1
    return out
