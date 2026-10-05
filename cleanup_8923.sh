#!/usr/bin/env bash
# ============================================================================
# [GĐ2-B2 / K1] Dọn dữ liệu do test_8923.sh tạo ra. Idempotent.
#
# Dọn ĐÚNG các dấu của test, không đụng dữ liệu thật:
#   1. CSV: chỉ khôi phục nếu backup của test còn (test bị ngắt giữa chừng)
#      VÀ file CSV hiện tại còn chuỗi "(K1TEST)".
#   2. approvals.json: bản ghi approved_by == "__k1_test__" -> khôi phục bản
#      duyệt thật gần nhất trong history (nếu có), không có thì xóa bản ghi.
#      Bản ghi của admin thật giữ nguyên.
#   3. feedback_log.json: xóa mục có reason bắt đầu "K1TEST-" hoặc id nằm
#      trong _k1_test_run/feedback_ids.txt.
#   4. Xóa thư mục _k1_test_run/.
# KHÔNG xóa approvals.json / faq_log.json / feedback_log.json thật.
# (test gửi "eval": true từ loopback nên faq_log.json không bị ghi.)
# ============================================================================
set -u
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"

"$PY" - <<'PY'
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, ".")
from json_store import update_json, JsonCorruptError

RUN = Path("_k1_test_run")
MARK = "__k1_test__"
CONFLICT = Path("data/processed/conflict")
done = []

# 1. CSV
state = RUN / "csv_state.json"
if state.exists():
    try:
        st = json.loads(state.read_text(encoding="utf-8"))
        csv, bak = Path(st["csv"]), Path(st["backup"])
        if bak.exists() and csv.exists() and "(K1TEST)" in csv.read_text(encoding="utf-8"):
            shutil.copy2(bak, csv)
            done.append(f"Khôi phục CSV {csv} từ {bak}")
        elif bak.exists():
            done.append(f"CSV {csv} không còn dấu (K1TEST) — KHÔNG ghi đè, chỉ xóa backup")
        bak.unlink(missing_ok=True)
        state.unlink(missing_ok=True)
    except Exception as e:
        print(f"  ⚠ Không xử lý được csv_state.json: {e}")

# 2. approvals.json
ap = CONFLICT / "approvals.json"
if ap.exists():
    changed = []
    def _fix(data):
        for key in list(data.keys()):
            rec = data[key]
            if not isinstance(rec, dict) or rec.get("approved_by") != MARK:
                continue
            real = [h for h in (rec.get("history") or []) if h.get("approved_by") != MARK]
            if real:
                last = real[-1]
                data[key] = {**last, "history": real[:-1]}
                changed.append(f"approvals: {key} -> khôi phục bản duyệt thật lúc {last.get('approved_at')}")
            else:
                del data[key]
                changed.append(f"approvals: xóa {key} (chỉ do test tạo)")
        return data
    try:
        update_json(ap, dict, _fix)
        done += changed
    except JsonCorruptError as e:
        print(f"  ⚠ approvals.json hỏng, KHÔNG đụng vào: {e}")

# 3. feedback_log.json
fb = CONFLICT / "feedback_log.json"
ids = set()
if (RUN / "feedback_ids.txt").exists():
    ids = {x.strip() for x in (RUN / "feedback_ids.txt").read_text().splitlines() if x.strip()}
if fb.exists():
    removed = []
    def _fb(items):
        keep = []
        for it in items:
            if isinstance(it, dict) and (it.get("id") in ids
                                         or str(it.get("reason") or "").startswith("K1TEST-")):
                removed.append(it.get("id"))
            else:
                keep.append(it)
        return keep
    try:
        update_json(fb, list, _fb)
        done += [f"feedback_log: xóa mục {i}" for i in removed]
    except JsonCorruptError as e:
        print(f"  ⚠ feedback_log.json hỏng, KHÔNG đụng vào: {e}")

# 4. thư mục chạy test
if RUN.exists():
    shutil.rmtree(RUN)
    done.append(f"Xóa thư mục {RUN}/")

print("=== cleanup_8923: đã dọn ===")
for d in done:
    print("  -", d)
if not done:
    print("  (không có gì cần dọn)")
PY
