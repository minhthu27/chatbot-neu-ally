"""
Xóa HOÀN TOÀN 1 văn bản khỏi hệ thống: raw + txt + review + md + chunk + manifest,
rồi rebuild FAISS. Tự snapshot trước khi xóa để có đường lùi.

Chạy: python delete_file_clean.py <base_name>
Ví dụ: python delete_file_clean.py "ket_qua_openai_41-mini"
"""
import sys, json, shutil, subprocess
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent
RAW_FOLDERS = [
    BASE / "data" / "raw" / "pdf",
    BASE / "data" / "raw" / "docx",
    BASE / "data" / "raw" / "txt",
    BASE / "data" / "raw" / "md",
    BASE / "data" / "raw" / "_feedback_tmp",
]
TXT_FOLDER = BASE / "data" / "processed" / "txt"
MD_FOLDER = BASE / "data" / "processed" / "markdown"
CHUNK_FOLDER = BASE / "data" / "processed" / "chunks"
MANIFEST_PATH = BASE / "data" / "processed" / "conflict" / "manifest.json"


def find_raw_files(base_name):
    found = []
    for folder in RAW_FOLDERS:
        if not folder.exists():
            continue
        for ext in (".pdf", ".docx", ".doc", ".txt", ".md"):
            p = folder / f"{base_name}{ext}"
            if p.exists():
                found.append(p)
    return found


def main():
    if len(sys.argv) != 2:
        print("Dùng: python delete_file_clean.py <base_name>")
        sys.exit(1)
    base_name = sys.argv[1]

    # 1. Liệt kê các artifact sẽ xóa
    raw_files = find_raw_files(base_name)
    txt_path = TXT_FOLDER / f"{base_name}.txt"
    rv_path = MD_FOLDER / f"{base_name}_review.json"
    md_path = MD_FOLDER / f"{base_name}.md"
    chunk_path = CHUNK_FOLDER / f"{base_name}.json"

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}
    in_manifest = base_name in manifest

    n_chunks = 0
    if chunk_path.exists():
        try:
            n_chunks = len(json.loads(chunk_path.read_text(encoding="utf-8")))
        except Exception:
            pass

    # 2. In danh sách + xác nhận
    print(f"=== CHUẨN BỊ XÓA VĂN BẢN: {base_name} ===")
    print(f"\nRaw files ({len(raw_files)}):")
    for p in raw_files:
        print(f"  - {p.relative_to(BASE)}")
    print(f"\nProcessed artifacts:")
    for label, p in [("txt", txt_path), ("review.json", rv_path),
                     ("markdown", md_path), ("chunks", chunk_path)]:
        exists = "CÓ" if p.exists() else "không có"
        print(f"  - [{exists}] {p.relative_to(BASE)}")
    print(f"\nManifest: {'CÓ' if in_manifest else 'KHÔNG có'} entry")
    print(f"Số chunk sẽ xóa: {n_chunks}")
    print(f"\nSau xóa, FAISS kỳ vọng còn: 4784 - {n_chunks} = {4784 - n_chunks} chunks")

    if not raw_files and not txt_path.exists() and not chunk_path.exists() and not in_manifest:
        print("\n❌ Không tìm thấy artifact nào của văn bản này - tên base_name có thể sai.")
        sys.exit(1)

    ans = input(f"\nGÕ ĐÚNG CHỮ 'XOA' để xác nhận: ").strip()
    if ans != "XOA":
        print("Đã hủy.")
        sys.exit(0)

    # 3. Snapshot trước khi xóa
    print("\n→ Bước 1: Snapshot production trước khi xóa (đường lùi an toàn)...")
    snap_label = f"truoc_khi_xoa_{base_name[:30]}"
    r = subprocess.run([sys.executable, "conflict_detection.py", "snapshot", snap_label],
                       cwd=str(BASE), capture_output=True, text=True, timeout=300)
    print(r.stdout or "", r.stderr or "")

    # 4. Xóa file
    print("→ Bước 2: Xóa file...")
    removed = []
    for p in raw_files:
        p.unlink(); removed.append(str(p.relative_to(BASE)))
    for p in (txt_path, rv_path, md_path, chunk_path):
        if p.exists():
            p.unlink(); removed.append(str(p.relative_to(BASE)))

    # 5. Xóa khỏi manifest
    if in_manifest:
        del manifest[base_name]
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        removed.append(f"manifest entry '{base_name}'")

    for r_ in removed:
        print(f"   ✓ Đã xóa: {r_}")

    # 6. Rebuild FAISS
    print("\n→ Bước 3: Rebuild FAISS để loại chunks khỏi vector store...")
    r = subprocess.run([sys.executable, "conflict_detection.py", "rebuild-index"],
                       cwd=str(BASE), capture_output=True, text=True, timeout=3600)
    print(r.stdout or "", r.stderr or "")

    # 7. Verify
    print("\n→ Bước 4: Verify FAISS sau xóa...")
    verify_code = (
        "from langchain_community.vectorstores import FAISS;"
        "from langchain_ollama import OllamaEmbeddings;"
        "vs=FAISS.load_local('data/processed/vectorstore',"
        "OllamaEmbeddings(base_url='http://10.2.13.58:8037/ollama',"
        "model='qwen3-embedding:8b-ctx16k',"
        "client_kwargs={'headers':{'x-ollama-seckey':'research'}}),"
        "allow_dangerous_deserialization=True);"
        "print('Chunk trong FAISS:', len(vs.docstore._dict))"
    )
    r = subprocess.run([sys.executable, "-c", verify_code],
                       cwd=str(BASE), capture_output=True, text=True, timeout=60)
    print(r.stdout or "", r.stderr or "")

    print(f"\n✅ Hoàn tất xóa '{base_name}'.")


if __name__ == "__main__":
    main()