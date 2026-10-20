#!/usr/bin/env bash
# ============================================================================
# [Đợt xdcheo — 20/10] Trang quản trị + kiểm tra xung đột (chỉ ảnh hưởng 8019, KHÔNG restart 8018):
#   1 TẦNG 4 (xung đột chéo văn bản<->bảng) tự chạy sau "Xác nhận & áp dụng" (mọi nhánh), cảnh báo có mã băm ổn định
#   2 Tab RAG: Giữ đoạn / Loại đoạn / Sửa đoạn / "Sang tab Bảng" -> LỜI NHẮC bền vững (data/processed/conflict/cross_reminders.json)
#     hiện ở tab Dữ liệu bảng; "Admin đã sửa" -> đối chiếu lại (hết xung đột => đã giải quyết, còn => mở lại)
#   3 Loại/Sửa đoạn ở cảnh báo chéo dựng lại FAISS (trước đây chỉ báo reload nên chỉ mục lệch)
#   4 Đường cũ (check/start-check): trả "n"/không có stdin KHÔNG còn tự kích hoạt đoạn ("giữ cả hai"/"lưu độc lập" phải xác nhận tường minh)
#   5 Cấp đoạn: 1 đoạn mới ghép nhiều đoạn cũ không còn làm nút "Xác nhận & áp dụng" kẹt; hiển thị/sửa valid_from/valid_to
# Dữ liệu: KHÔNG đổi lúc deploy (chỉ file mã + giao diện). Đã kiểm: unit 581 test, E2E thật 36/36, giao diện thật (trình duyệt) 63/63.
#   DRY_RUN=1 bash scripts/deploy_xdcheo.sh      # kiểm điều kiện + unit test trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_xdcheo.sh
#   Rollback: bash scripts/rollback_xdcheo.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_xdcheo
SNAP=deploy/snapshots/before_xdcheo_$TS
DLOG=deploy/logs
P_ADM="${XDCHEO_PORT_ADM:-8019}"
ADM=http://127.0.0.1:$P_ADM
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
mkdir -p "$DLOG" deploy/state
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi đóng gói -> dừng"; exit 1; }
sha256sum -c --quiet "$REL/OLD_ROOT.sha256" \
  || { echo "File trên đĩa KHÁC bản lúc đóng gói (có người sửa/deploy xen vào) -> dừng, không ghi đè. Báo lại để gộp lại bản mới."; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
echo "Code trên đĩa = bản nền lúc đóng gói; sẽ cập nhật: $FILES"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
TMPD=$(mktemp -d "$ROOT/deploy/tmp_xdcheo_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_xdcheo_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_xdcheo_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_xdcheo_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/xdcheo_last

step "2. Chép file"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.xdcheo_tmp" && mv -f "$f.xdcheo_tmp" "$f"; done
$PY -m py_compile admin_api.py conflict_detection.py
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_xdcheo.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ 8019 (8018 giữ nguyên)"
pid=$(ss -ltnp | grep ":$P_ADM " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_ADM " || break; sleep 1; done; fi
if [ -n "${XDCHEO_START_CMD:-}" ]; then bash -c "$XDCHEO_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
ss -ltn | grep -q ":$P_ADM " || { echo "8019 KHÔNG lên -> xem logs/admin_api.log; bash scripts/rollback_xdcheo.sh"; exit 1; }
N=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/files" | $PY -c "import json,sys; print(len(json.load(sys.stdin)['files']))")
echo "8019 đã chạy · /admin/files = $N mục"
R=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/cross-reminders" | $PY -c "import json,sys; j=json.load(sys.stdin); print('ok' if j.get('ok') else 'LỖI')" 2>/dev/null || echo "LỖI")
[ "$R" = ok ] && echo "/admin/cross-reminders: ok" || { echo "/admin/cross-reminders LỖI -> bash scripts/rollback_xdcheo.sh"; exit 1; }
NC=$(curl -s "$ADM/admin.html" | grep -c 'id="cross-reminder-card"' || true)   # (không dùng grep -q: pipefail báo nhầm khi curl bị cắt sớm)
[ "${NC:-0}" -ge 1 ] && echo "Giao diện mới: có thẻ lời nhắc" || echo "CẢNH BÁO: giao diện chưa thấy thẻ lời nhắc (cache/FRONTEND_DIR?)"
echo
echo "XONG. F5 trang quản trị (Ctrl+F5). Có lỗi: bash scripts/rollback_xdcheo.sh"
echo "Xem hướng dẫn thử: staging/xdcheo/huong_dan_xdcheo/HUONG_DAN_KIEM_THU_XDCHEO.md (cùng kịch bản, chạy ở cổng thử)."
