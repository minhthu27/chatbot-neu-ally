#!/usr/bin/env python3
"""[Dọn dẹp 13/10/2026] Gom bản sao lưu / release / log cũ vào _archive/, chuyển chỗ tài liệu & thử nghiệm, xóa file chết.
Kế hoạch đã duyệt: ~/.claude/plans/c-t-t-c-c-c-shimmering-nest.md.

  .venv/bin/python scripts/don_dep_20261013.py            # XEM TRƯỚC (không đổi gì) + kiểm tĩnh tham chiếu
  .venv/bin/python scripts/don_dep_20261013.py --apply    # thực hiện

Thứ tự khi --apply: B gom (hoàn tác được, _archive/hoan_tac_20261013.sh) → D git mv → C git rm → A xóa hẳn.
File đang mở bởi tiến trình 8018/8019/8923/8924 → bỏ qua. Bất kỳ file nào bị code đang chạy tham chiếu theo tên → DỪNG.
"""
import glob
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
APPLY = "--apply" in sys.argv
ARCH = "_archive"
STAMP = "20261013"


def _last(name):
    try:
        return open(f"deploy/state/{name}_last").read().strip()   # [13/10] mốc deploy chuyển vào deploy/state/
    except OSError:
        return ""


# ---------- E. GIỮ (script rollback hiện hành đọc theo đường dẫn) ----------
Y, C = _last("y2030"), _last("cq1m5")
KEEP = {f"frontend/admin.html.before_y2030_{Y}", f"frontend/chat.html.before_y2030_{Y}",
        f"frontend/chat.html.before_cq1m5_{C}", f"frontend/chinh-sach-du-lieu.html.before_cq1m5_{C}",
        f"frontend/css/chat.css.before_cq1m5_{C}", f"general_config.json.deploy_cq1m5_{C}"}
KEEP |= set(glob.glob("frontend/admin.html.before_banner_*"))
KEEP |= {"data/processed/conflict/faq_log.json.before_c3_20261013_025503"}

# ---------- B1. bản sao lưu ----------
BK_RE = re.compile(r"(\.before_|\.bak|_bak$|\.wip_|\.v1$|\.deploy_[a-z0-9]+_\d{8}|\.cq1m5_\d|\.y2030_\d|\.l0b_wip|\.g_20)")
B1_DIRS = [".", "frontend", "frontend_dev", "docs", "scripts", "tests", "memory"]


def b1_files():
    out = []
    for d in B1_DIRS:
        for r, ds, fs in os.walk(d):
            if d == ".":
                ds[:] = []                       # gốc: chỉ cấp 1
            ds[:] = [x for x in ds if x not in ("__pycache__",)]
            for f in fs:
                p = os.path.normpath(os.path.join(r, f))
                if f.startswith(".deploy_") and f.endswith("_last"):
                    continue
                if BK_RE.search(f) and p not in KEEP:
                    out.append(p)
    return sorted(set(out))


# release_m4, release_q1 GIỮ: deploy_cq1m5.sh / rollback_cq1m5.sh còn đọc (kiểm tĩnh bắt được 13/10)
B2 = ["release_g", "release_l0", "release_l0b", "release_m3", "release_mem4", "release_int1", "release_cq1m5.deployed_1047"]
B3 = sorted(glob.glob("deploy_*_unit_*.log")) + ["api8923.log", "api8923_dev.log", "admin8924_dev.log"]

# ---------- D. chuyển chỗ trong git ----------
D = [(p, "docs/lich_su/" + p) for p in ("PROMPT_GIAI_DOAN_BC.md", "PROMPT_M2_M3_THUC_HIEN.md",
                                        "PROMPT_MODULE_MEMORY_THUC_HIEN.md", "PROMPT_TIEP_THEO_20261009.md")]
D += [("Lich_su_NEU.md", "docs/tham_khao/Lich_su_NEU.md")]
D += [("test_ocr", "thu_nghiem/ocr/test_ocr")]
D += [(p, "thu_nghiem/ocr/" + p) for p in ("test_ocr_all_models.py", "test_paddleocr.py", "test_tesseract.py",
                                            "test_openai_ocr.py", "debug_markitdown_ocr.py")]
D += [(p, "thu_nghiem/du_lieu_thay_doi/" + p) for p in ("test_nganh_change.csv", "test_giangvien_change.csv")]
OLD_WAVES = ("b", "b8", "g", "l0", "l0b", "m3", "mem4", "int1", "q1", "m4")
D += [(f"scripts/{k}_{w}.sh", f"scripts/_cu/{k}_{w}.sh") for w in OLD_WAVES for k in ("deploy", "rollback")]
D += [("scripts/deploy_g_registry.py", "scripts/_cu/deploy_g_registry.py")]

# ---------- C. xóa khỏi git (lịch sử giữ) ----------
C_FILES = ["api8018(1).py", "api8923.py", "apply_batch1_v3_final.py", "apply_batch1_v3_fix.py", "apply_batch1_v4.py",
           "test_batch3.py", "test_567.sh", "test_8923.sh", "ROLLBACK.sh", "cleanup_8923.sh", "test_k1_source.py",
           "run_test_suite.py", "ket_qua_test.xlsx", "verify_embed_norm.py", "dsgv.xlsx", "agent_data_clean.csv",
           ".env.tesseract", "_backup_before_b2", ".backup_verify_20260924_070351", "_k1_test_run", "reset_fix"]

# ---------- A. xóa hẳn ----------
A_FILES = ["pply_batch2_patch.py", "chatbot_test.tar.gz", "data.tar.gz", "data/processed/vectorstore.old",
           "data/processed/_safety_bak_20260921_093843", "data/processed/chunks_before_sync_status"]
A_PYCACHE = [p for p in ("__pycache__", "scripts/__pycache__", "tests/__pycache__", "memory/__pycache__",
                         "tests/eval/__pycache__") if os.path.isdir(p)]

# ---------- kiểm tĩnh ----------
ACTIVE_SRC = [p for p in glob.glob("*.py") + glob.glob("memory/*.py") + glob.glob("scripts/*.py") + glob.glob("scripts/*.sh")
              + glob.glob("tests/*.py") + glob.glob("tests/*.sh") + glob.glob("tests/eval/*.py") + glob.glob("tests/eval/*.sh")
              + ["scripts/verify_all.sh", "frontend/chat.html", "frontend/admin.html", "frontend_dev/chat.html", "frontend_dev/admin.html",
                 "general_config.json", "registry.json", "requirements.txt", ".env.example"]
              if os.path.isfile(p)]
MOVED_SET = set()
SELF = os.path.relpath(os.path.abspath(__file__), ROOT)
# Tham chiếu CHỈ nằm trong docstring / chú thích — đã đọc tay 13/10, không phải code chạy:
ALLOW = {("test_giangvien_change.csv", "conflict_detection.py"),   # docstring snapshot (ví dụ)
         ("dsgv.xlsx", "multi_entity_matcher.py"),                 # docstring hidden_columns
         ("scripts/deploy_l0.sh", "tests/test_l0b.py"),           # chú thích cuối dòng
         ("test_k1_source.py", "tests/test_k1_source.py")}        # docstring "Chạy: … tests/test_k1_source.py" (bản trong tests/)


def _size(p):
    if os.path.isdir(p):
        return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(p) for f in fs
                   if not os.path.islink(os.path.join(r, f)))
    return os.path.getsize(p) if os.path.exists(p) else 0


def open_by_servers():
    """File / thư mục đang mở bởi tiến trình nghe 8018/8019/8923/8924."""
    out = set()
    ss = subprocess.run(["ss", "-ltnp"], capture_output=True, text=True).stdout
    pids = {m for line in ss.splitlines() if re.search(r":(8018|8019|8923|8924)\s", line)
            for m in re.findall(r"pid=(\d+)", line)}
    for pid in pids:
        fd = f"/proc/{pid}/fd"
        for x in os.listdir(fd) if os.path.isdir(fd) else []:
            try:
                t = os.readlink(os.path.join(fd, x))
            except OSError:
                continue
            if t.startswith(ROOT + "/"):
                out.add(os.path.relpath(t, ROOT))
    return out


def static_refs(paths):
    """Tên file sắp chuyển/xóa mà code đang chạy còn nhắc tới (bỏ qua chú thích) → danh sách lỗi."""
    bad = []
    srcs = {}
    for f in ACTIVE_SRC:
        if f in MOVED_SET or f == SELF:
            continue
        lines = open(f, encoding="utf-8", errors="ignore").read().splitlines()
        srcs[f] = "\n".join(l for l in lines if not l.lstrip().startswith(("#", "//")))
    for p in paths:
        base = os.path.basename(p.rstrip("/"))
        stem = os.path.splitext(base)[0]
        pats = [re.escape(base)]
        if base.endswith(".py"):
            pats.append(rf"^\s*(?:import|from)\s+{re.escape(stem)}\b")
        rx = re.compile("|".join(pats), re.M)
        for f, s in srcs.items():
            if rx.search(s) and (p, f) not in ALLOW:
                bad.append((p, f))
    return bad


def main():
    b1 = b1_files()
    groups = [("B1 sao lưu → _archive/backups", [(p, f"{ARCH}/backups/{p}") for p in b1]),
              ("B2 release cũ → _archive/releases", [(p, f"{ARCH}/releases/{p}") for p in B2 if os.path.exists(p)]),
              ("B3 log cũ → _archive/logs", [(p, f"{ARCH}/logs/{p}") for p in B3 if os.path.exists(p)])]
    d = [(s, t) for s, t in D if os.path.exists(s)]
    c = [p for p in C_FILES if os.path.exists(p)]
    a = [p for p in A_FILES if os.path.exists(p)]
    MOVED_SET.update(p for _, g in groups for p, _ in g)
    MOVED_SET.update(s for s, _ in d)
    MOVED_SET.update(c)

    tot = 0
    for name, g in groups:
        sz = sum(_size(p) for p, _ in g)
        tot += sz
        print(f"\n== {name}: {len(g)} mục, {sz / 1e6:.1f} MB")
        for p, t in g:
            print(f"   {p}")
    print(f"\n== D git mv: {len(d)} mục")
    for s, t in d:
        print(f"   {s} → {t}")
    print(f"\n== C git rm (lịch sử git giữ): {len(c)} mục, {sum(_size(p) for p in c) / 1e6:.1f} MB")
    for p in c:
        print(f"   {p}")
    print(f"\n== A xóa hẳn: {len(a)} mục, {sum(_size(p) for p in a) / 1e6:.1f} MB (+ __pycache__: {A_PYCACHE})")
    for p in a:
        print(f"   {p}")

    # kiểm tĩnh: chỉ những thứ RỜI khỏi đường dẫn cũ mà code đang chạy có thể đọc (bỏ bản sao lưu/log: tên có dấu thời gian,
    # code chỉ đọc qua glob của thư mục data — không thuộc danh sách)
    check = [p for p, _ in groups[1][1]] + [s for s, _ in d] + c + a
    bad = static_refs(check)
    busy = open_by_servers() & ({p for p, _ in sum((g for _, g in groups), [])} | set(c) | set(a) | {s for s, _ in d})
    print("\n== KIỂM TĨNH: tham chiếu từ code đang chạy:", bad or "KHÔNG")
    print("== File đang mở bởi 8018/8019/8923/8924:", sorted(busy) or "KHÔNG")
    # thư mục data bị xóa: không tiến trình nào mở file bên trong
    opened = open_by_servers()
    inside = [o for o in opened for p in a if o == p or o.startswith(p.rstrip("/") + "/")]
    print("== File đang mở nằm trong mục xóa hẳn:", inside or "KHÔNG")
    if bad or busy or inside:
        print("\nDỪNG: có tham chiếu / file đang mở — xem lại danh sách.")
        sys.exit(2)
    if not APPLY:
        print("\nXEM TRƯỚC — chưa đổi gì. Chạy lại với --apply.")
        return

    # ---------- thực hiện ----------
    os.makedirs(ARCH, exist_ok=True)
    man = open(f"{ARCH}/MANIFEST_{STAMP}.tsv", "a", encoding="utf-8")
    undo = [f"#!/usr/bin/env bash\n# Hoàn tác phần GOM (B) của dọn dẹp {STAMP}: chuyển ngược _archive → chỗ cũ.\n"
            f"# Phần git mv (D) hoàn tác bằng: git checkout -- . / git mv ngược; phần git rm (C): git checkout HEAD -- <file>.\n"
            "set -e\ncd \"$(dirname \"$(readlink -f \"$0\")\")/..\"\n"]
    for _, g in groups:
        for p, t in g:
            os.makedirs(os.path.dirname(t), exist_ok=True)
            os.rename(p, t)                      # cùng ổ đĩa: giữ quyền (vd .env.before_* 600) + thời gian
            man.write(f"B\t{p}\t{t}\n")
            undo.append(f"mkdir -p \"$(dirname '{p}')\" && mv '{t}' '{p}'\n")
    for s, t in d:
        os.makedirs(os.path.dirname(t), exist_ok=True)
        r = subprocess.run(["git", "mv", s, t], capture_output=True, text=True)
        if r.returncode:                          # chưa theo dõi trong git → chuyển thường
            os.rename(s, t)
        man.write(f"D\t{s}\t{t}\n")
    for p in c:
        r = subprocess.run(["git", "rm", "-r", "-q", "--", p], capture_output=True, text=True)
        if r.returncode:                          # không theo dõi → xóa thường
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        if os.path.exists(p):                     # git rm để lại file không theo dõi trong thư mục
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        man.write(f"C\t{p}\t(git rm)\n")
    for p in a + A_PYCACHE:
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        man.write(f"A\t{p}\t(xóa hẳn)\n")
    man.close()
    with open(f"{ARCH}/hoan_tac_{STAMP}.sh", "w", encoding="utf-8") as f:
        f.writelines(undo)
    os.chmod(f"{ARCH}/hoan_tac_{STAMP}.sh", 0o755)
    print(f"\nXONG. Danh sách: {ARCH}/MANIFEST_{STAMP}.tsv · hoàn tác phần gom: bash {ARCH}/hoan_tac_{STAMP}.sh")


if __name__ == "__main__":
    main()
