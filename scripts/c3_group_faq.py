"""[C3] Phân nhóm câu trong FAQ log để dọn dữ liệu test (chỉ ĐỌC faq_log.json).

    .venv/bin/python scripts/c3_group_faq.py [--ui-tests docs/C1_checklist_UI.md,docs/C2_kich_ban_demo.md]

Ghi data/staging/c3/faq_groups_20261006.json (dùng bởi c3_delete_faq.py). Nhóm:
  A trùng bộ câu test tự động · B rác/test rõ ràng · C câu kiểm thử UI (câu trong backtick `...` của
  các file --ui-tests + danh sách đã kiểm 06/10) · D script verify cũ · K đã duyệt K2 · E còn lại
"""
import argparse
import collections
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from multi_entity_matcher import normalize_vn  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--ui-tests", default="docs/C1_checklist_UI.md,docs/C2_kich_ban_demo.md")
args = ap.parse_args()


def nk(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", normalize_vn(s or ""))).strip()


faq = json.loads((ROOT / "data/processed/conflict/faq_log.json").read_text(encoding="utf-8"))
auto = {nk(r["Cau_hoi"]) for f in ("tests/eval/test_questions.csv", "tests/eval/subset_bang.csv")
        for r in csv.DictReader(open(ROOT / f, encoding="utf-8"))}
junk = {"test", "hi", "/", "?"}
old_verify = {nk("học phí k65 năm 2026"), nk("giảng viên nguyễn quang huy")}
ui = {nk(x) for x in [
    "ngành nào cao nhất năm 2024", "Các môn thầy Nguyễn Trung Tuấn giảng dạy",
    "Có bao nhiêu ngành có điểm chuẩn trên 28 năm 2025?", "Công bố khoa học của thầy Nguyễn Trung Tuấn",
    "Kinh nghiệm làm việc của Trần Thị Bích", "Quá trình đào tạo của thầy Nguyễn Trung Tuấn",
    "Điểm chuẩn CNTT 2025 (có nhãn đã duyệt)", "Điểm chuẩn CNTT 2030", "Điểm chuẩn CNTT 2030, cùng các câu từ chối",
    "Điểm chuẩn ngành Luật 2024 / điểm chuẩn luật 2024 / Khoa Luật có những ai",
    "Kinh nghiệm làm việc của TS. Nguyễn Quang Huy trường Công nghệ",
    "Năm nào ngành Ngôn ngữ Anh có nhiều nhóm XTKH nhất?",
    "Số điện thoại của TS. Nguyễn Quang Huy trường Công nghệ", "ngành nào có điểm cao nhất năm 2024",
    "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024", "CÁC BÀI VIẾT TRONG NƯỚC VÀ NGOÀI NƯỚC của thầy Nguyễn Trung Tuấn",
    "Ngành nào có điểm chuẩn cao nhất năm 2024?"]}
for f in [x for x in args.ui_tests.split(",") if x.strip()]:
    p = ROOT / f.strip()
    if p.exists():
        ui |= {nk(m) for m in re.findall(r"`([^`\n]{6,200})`", p.read_text(encoding="utf-8"))
               if not m.startswith(("<", "http", ".venv", "bash", "cd ", "#"))}

groups = collections.defaultdict(list)
for key, v in faq.items():
    q = v.get("question_display") or key
    n = nk(q)
    rec = {"key": key, "question": q, "count": v.get("count"),
           "last_asked": (v.get("last_asked_at") or "")[:10], "status": v.get("status")}
    if v.get("k2_key"):
        g = "K"
    elif n in old_verify:
        g = "D"
    elif q.strip().lower() in junk or q.lstrip().startswith("(.venv)"):
        g = "B"
    elif n in auto:
        g = "A"
    elif n in ui:
        g = "C"
    else:
        g = "E"
    groups[g].append(rec)
for g in groups:
    groups[g].sort(key=lambda r: (r["last_asked"], r["question"]))
out = ROOT / "data/staging/c3/faq_groups_20261006.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(groups, ensure_ascii=False, indent=1), encoding="utf-8")
for g in sorted(groups):
    print(f"{g}: {len(groups[g])} câu")
print("Nhóm C (SẼ XÓA nếu chọn C — kiểm tra kỹ, câu có số lần hỏi cao có thể là người dùng thật):")
for r in groups.get("C", []):
    print(f"  [{r['last_asked']}] x{r['count']} {r['question'][:90]}")
print("Nhóm E gần nhất (giữ — kiểm tra bằng mắt):")
for r in sorted(groups.get("E", []), key=lambda r: r["last_asked"], reverse=True)[:25]:
    print(f"  [{r['last_asked']}] x{r['count']} {r['question'][:90]}")
print(f"-> {out.relative_to(ROOT)}")
