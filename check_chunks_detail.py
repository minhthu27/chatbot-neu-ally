# save as: check_chunks_detail.py
"""
Liệt kê chi tiết trạng thái chunk của mọi văn bản trong manifest.
Chạy: python check_chunks_detail.py
"""
import json
from pathlib import Path
import hashlib
import re

BASE = Path(__file__).resolve().parent
CHUNK_FOLDER = BASE / "data" / "processed" / "chunks"
MD_FOLDER = BASE / "data" / "processed" / "markdown"
MANIFEST_PATH = BASE / "data" / "processed" / "conflict" / "manifest.json"

_BAK_SUFFIX_RE = re.compile(r"\.bak_\d{8}_\d{6}(_[a-z_]+)?$")


def normalize_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def compute_checksum(text: str) -> str:
    return hashlib.sha256(normalize_markdown(text).encode("utf-8")).hexdigest()


def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}

    rows = []
    for base_name in sorted(manifest.keys()):
        info = manifest[base_name]
        chunk_path = CHUNK_FOLDER / f"{base_name}.json"
        md_path = MD_FOLDER / f"{base_name}.md"

        n_total = n_active = n_other = 0
        thieu_metadata = 0
        chunk_id_format_sai = 0
        if chunk_path.exists():
            try:
                chunks = json.loads(chunk_path.read_text(encoding="utf-8"))
                for c in chunks:
                    md = c.get("metadata", {})
                    n_total += 1
                    tt = md.get("trang_thai")
                    if tt == "active":
                        n_active += 1
                    elif tt in ("bi_bo_qua", "vo_hieu_hoa", "thay_the"):
                        n_other += 1
                    else:
                        thieu_metadata += 1
                    cid = md.get("chunk_id", "")
                    # Chunk_id phải có dạng "<base_name>::NNNN"
                    if not cid.startswith(f"{base_name}::"):
                        chunk_id_format_sai += 1
            except Exception as e:
                rows.append({"base_name": base_name, "err": str(e)})
                continue

        # Checksum .md hiện tại vs manifest
        checksum_ok = None
        if md_path.exists():
            try:
                cur = compute_checksum(md_path.read_text(encoding="utf-8"))
                checksum_ok = (cur == info.get("checksum"))
            except Exception:
                checksum_ok = "ERR"

        rows.append({
            "base_name": base_name,
            "trang_thai_van_ban": info.get("trang_thai_van_ban"),
            "n_total": n_total,
            "n_active": n_active,
            "n_other": n_other,
            "thieu_metadata": thieu_metadata,
            "chunk_id_format_sai": chunk_id_format_sai,
            "checksum_ok": checksum_ok,
        })

    # In bảng
    print(f"{'BASE_NAME':42} {'TTVB':10} {'TỔNG':>5} {'ACTIVE':>7} {'KHÁC':>5} "
          f"{'THIẾU_META':>11} {'ID_SAI':>7} {'CKSUM':>6}")
    print("-" * 108)
    for r in rows:
        if "err" in r:
            print(f"{r['base_name']:42} LỖI ĐỌC FILE: {r['err']}")
            continue
        ck = "OK" if r["checksum_ok"] is True else ("KHÁC" if r["checksum_ok"] is False else "—")
        warn = ""
        if r["thieu_metadata"]:
            warn += " ⚠META"
        if r["chunk_id_format_sai"]:
            warn += " ⚠ID"
        if r["checksum_ok"] is False:
            warn += " ⚠CKSUM"
        print(f"{r['base_name']:42} {str(r['trang_thai_van_ban'] or '?'):10} "
              f"{r['n_total']:>5} {r['n_active']:>7} {r['n_other']:>5} "
              f"{r['thieu_metadata']:>11} {r['chunk_id_format_sai']:>7} {ck:>6}{warn}")

    # Tổng kết
    tot_total = sum(r.get("n_total", 0) for r in rows)
    tot_active = sum(r.get("n_active", 0) for r in rows)
    tot_other = sum(r.get("n_other", 0) for r in rows)
    tot_thieu = sum(r.get("thieu_metadata", 0) for r in rows)
    tot_id_sai = sum(r.get("chunk_id_format_sai", 0) for r in rows)
    n_ck_khac = sum(1 for r in rows if r.get("checksum_ok") is False)

    print("-" * 108)
    print(f"TỔNG: {len(rows)} văn bản | {tot_total} chunks | "
          f"{tot_active} active | {tot_other} khác | {tot_thieu} thiếu metadata | "
          f"{tot_id_sai} chunk_id sai format")
    print(f"Văn bản có checksum .md KHÁC manifest: {n_ck_khac}")

    # Cảnh báo nghiêm trọng
    if tot_thieu:
        print(f"\n⚠️  CÓ {tot_thieu} chunk THIẾU metadata.trang_thai → đây là dấu hiệu bug #0a "
              f"đã từng xảy ra. Chạy 'python conflict_detection.py rebuild-index' để backfill.")
    if tot_id_sai:
        print(f"\n⚠️  CÓ {tot_id_sai} chunk có chunk_id KHÔNG khớp format 'base_name::NNNN' "
              f"→ có thể do backfill sinh lại chunk_id. Cần kiểm tra decision_log.jsonl "
              f"nếu có tham chiếu chunk_id của các file này.")

    # Văn bản có chunk .json nhưng KHÔNG trong manifest
    on_disk = {p.stem for p in CHUNK_FOLDER.glob("*.json") if not _BAK_SUFFIX_RE.search(p.stem)}
    not_in_manifest = on_disk - set(manifest.keys())
    if not_in_manifest:
        print(f"\n⚠️  {len(not_in_manifest)} file .json có trên đĩa nhưng CHƯA trong manifest:")
        for b in sorted(not_in_manifest):
            print(f"   - {b}")

    # Văn bản trong manifest nhưng KHÔNG có chunk .json
    not_on_disk = set(manifest.keys()) - on_disk
    if not_on_disk:
        print(f"\n⚠️  {len(not_on_disk)} văn bản trong manifest nhưng THIẾU file .json:")
        for b in sorted(not_on_disk):
            print(f"   - {b}")


if __name__ == "__main__":
    main()