"""[C3] Dọn câu TEST khỏi FAQ log production qua API admin (/admin/faq/delete).

Mỗi câu xóa được admin_api ghi nguyên bản vào faq_log_deleted.jsonl (khôi phục tay được).
Câu có câu trả lời ĐÃ DUYỆT (K2) -> API trả 409 -> script BỎ QUA (không gửi confirm).

    .venv/bin/python scripts/c3_delete_faq.py                      # xem trước (không xóa)
    .venv/bin/python scripts/c3_delete_faq.py --groups A,B,C,D --apply

Nhóm (file data/staging/c3/faq_groups_20261006.json, xem docs/C3_don_faq.md):
  A trùng bộ câu test tự động · B rác/test rõ ràng · C câu kiểm thử UI 06/10 · D script verify cũ
  E còn lại (KHÔNG xóa mặc định) · K đã duyệt K2 (luôn bỏ qua)
Thêm câu lẻ: --extra-keys "khóa 1|khóa 2" (khóa = cột key trong file nhóm).
"""
import argparse
import json
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS = ROOT / "data/staging/c3/faq_groups_20261006.json"
FAQ = ROOT / "data/processed/conflict/faq_log.json"

ap = argparse.ArgumentParser()
ap.add_argument("--groups", default="A,B,C,D")
ap.add_argument("--extra-keys", default="")
ap.add_argument("--new-since", default="",
                help="thêm câu KHÔNG có trong file nhóm 06/10 (xuất hiện sau đó) và hỏi lần cuối từ mốc này, vd 2026-10-07T04:40")
ap.add_argument("--apply", action="store_true")
ap.add_argument("--admin", default="http://127.0.0.1:8019")
args = ap.parse_args()

token = ""
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    if line.startswith("API_AUTH_TOKEN="):
        token = line.split("=", 1)[1].strip().strip("'\"")
if not token:
    sys.exit("Không đọc được API_AUTH_TOKEN trong .env")

groups = json.loads(GROUPS.read_text(encoding="utf-8"))
wanted = [g.strip() for g in args.groups.split(",") if g.strip() and g.strip() != "K"]
items = [r for g in wanted for r in groups.get(g, [])]
known = {r["key"]: r for rs in groups.values() for r in rs}
for k in [x for x in args.extra_keys.split("|") if x.strip()]:
    if k in known and known[k] not in items and k not in {r["key"] for r in groups.get("K", [])}:
        items.append(known[k])

current = json.loads(FAQ.read_text(encoding="utf-8"))
items = [r for r in items if r["key"] in current]       # đã bị xóa/đổi -> bỏ qua
if args.new_since:
    k2keys = {r["key"] for r in groups.get("K", [])}
    for k, v in current.items():
        if k not in known and k not in k2keys and (v.get("last_asked_at") or "") >= args.new_since:
            items.append({"key": k, "question": v.get("question_display") or k,
                          "count": v.get("count"), "last_asked": (v.get("last_asked_at") or "")[:19]})
print(f"Nhóm {wanted}: {len(items)} câu còn trong FAQ log (tổng hiện có {len(current)}).")
for r in items:
    print(f"  [{r['last_asked']}] x{r['count']} {r['question'][:90]}")
if not args.apply:
    print("\nXEM TRƯỚC — chưa xóa gì. Thêm --apply để xóa.")
    sys.exit(0)

ts = datetime.now().strftime("%Y%m%d_%H%M%S")
backup = FAQ.with_name(f"faq_log.json.before_c3_{ts}")
shutil.copy2(FAQ, backup)
print(f"\nĐã sao lưu {backup.name}")

ok = skipped = failed = 0
for r in items:
    body = json.dumps({"key": r["key"], "approved_by": "c3-cleanup"}).encode("utf-8")
    req = urllib.request.Request(f"{args.admin}/admin/faq/delete", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-API-Key": token})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            json.loads(resp.read().decode("utf-8"))
        ok += 1
    except urllib.error.HTTPError as e:
        if e.code == 409:
            skipped += 1
            print(f"  BỎ QUA (đã duyệt K2): {r['question'][:80]}")
        elif e.code == 404:
            skipped += 1
        else:
            failed += 1
            print(f"  LỖI {e.code}: {r['question'][:80]}")
    except Exception as e:
        failed += 1
        print(f"  LỖI {e}: {r['question'][:80]}")
after = json.loads(FAQ.read_text(encoding="utf-8"))
print(f"\nXóa {ok}, bỏ qua {skipped}, lỗi {failed}. FAQ log còn {len(after)} câu.")
print(f"Khôi phục toàn bộ nếu cần: cp {backup} {FAQ}  (không cần restart; admin đọc file mỗi lần)")
