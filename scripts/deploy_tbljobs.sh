#!/usr/bin/env bash
# ============================================================================
# [Đợt tbljobs — 20/10] Nạp bảng có cấu trúc (chỉ ảnh hưởng 8019, KHÔNG restart 8018):
#   1 giữ số 0 đầu khi Áp dụng bảng mới (đọc lại staging dạng chuỗi, ép theo column_dtypes)
#   2 đối chiếu chéo văn bản<->bảng: nâng trần token LLM 512->2048, KHÔNG nuốt lỗi LLM (trả canh_bao_he_thong, banner đỏ);
#     bảng mới nhận column_labels để map thuộc tính văn bản -> cột
#   3 phân tích / kiểm tra chéo chạy NỀN bền qua F5 và tab khác: khung "Tác vụ kiểm tra bảng", xong chỉ đổi trạng thái,
#     không tự mở kết quả (endpoint mới GET /admin/table-jobs, POST /admin/table-jobs/<id>/ack; hồ sơ ở data/processed/conflict/tbljobs/)
# Dữ liệu bảng/registry: KHÔNG đổi. File: admin_api.py, structured_data_pipeline.py, structured_conflict_detection.py,
#   frontend/admin.html (+ frontend_dev/admin.html), tests/test_vabang.py.
#   DRY_RUN=1 bash scripts/deploy_tbljobs.sh     # kiểm điều kiện + unit test trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_tbljobs.sh
#   Rollback: bash scripts/rollback_tbljobs.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_tbljobs
SNAP=deploy/snapshots/before_tbljobs_$TS
DLOG=deploy/logs
P_ADM="${TBLJOBS_PORT_ADM:-8019}"
ADM=http://127.0.0.1:$P_ADM
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
mkdir -p "$DLOG" deploy/state
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi đóng gói -> dừng"; exit 1; }
sha256sum -c --quiet "$REL/OLD_ROOT.sha256" \
  || { echo "File trên đĩa KHÁC bản lúc đóng gói (có sửa khác xen vào) -> dừng, không ghi đè"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
echo "Code trên đĩa = bản nền lúc đóng gói; sẽ cập nhật: $FILES"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
TMPD=$(mktemp -d "$ROOT/deploy/tmp_tbljobs_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_tbljobs_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_tbljobs_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_tbljobs_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/tbljobs_last

step "2. Chép file"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.tbljobs_tmp" && mv -f "$f.tbljobs_tmp" "$f"; done
$PY -m py_compile admin_api.py structured_conflict_detection.py structured_data_pipeline.py
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_tbljobs.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ 8019 (8018 giữ nguyên)"
pid=$(ss -ltnp | grep ":$P_ADM " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_ADM " || break; sleep 1; done; fi
if [ -n "${TBLJOBS_START_CMD:-}" ]; then bash -c "$TBLJOBS_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
ss -ltn | grep -q ":$P_ADM " || { echo "8019 KHÔNG lên -> xem logs/admin_api.log; bash scripts/rollback_tbljobs.sh"; exit 1; }
TJ=$(curl -s -o /dev/null -w "%{http_code}" -H "X-API-Key: $TOKEN" "$ADM/admin/table-jobs")
echo "8019 đã chạy · GET /admin/table-jobs = HTTP $TJ (mong đợi 200)"
[ "$TJ" = 200 ] || { echo "Endpoint mới không trả 200 -> bash scripts/rollback_tbljobs.sh"; exit 1; }
curl -s "$ADM/admin.html" | grep -q "tbl-jobs-panel" && echo "Giao diện: có khung 'Tác vụ kiểm tra bảng'" || echo "CẢNH BÁO: chưa thấy khung tác vụ (cache?)"
echo
echo "XONG. F5 trang quản trị (Ctrl+F5). Có lỗi: bash scripts/rollback_tbljobs.sh"
