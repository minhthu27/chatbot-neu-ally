#!/usr/bin/env bash
# [Đợt xdcheo] ROLLBACK: khôi phục các file đã chụp lúc deploy (deploy/snapshots/before_xdcheo_<TS>/), restart CHỈ 8019.
# File mới của đợt (tests/test_xdcheo_*.py, xdcheo_support.py, ui_xdcheo.js) không có trong bản chụp -> cất sang thư mục rollback.
# Dữ liệu cross_reminders.json (nếu đã tạo) được GIỮ NGUYÊN (vô hại với bản cũ; bản mới đọc lại khi deploy lại).
#   DRY_RUN=1 bash scripts/rollback_xdcheo.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
TS=$(date +%Y%m%d_%H%M%S)
P_ADM="${XDCHEO_PORT_ADM:-8019}"
REL=deploy/releases/release_xdcheo
LAST=$(cat deploy/state/xdcheo_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/xdcheo_last (deploy_xdcheo.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_xdcheo_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: đủ file để quay lui ($SNAP). KHÔNG đổi gì."; exit 0; }
OUT=deploy/snapshots/xdcheo_rolled_back_$TS; mkdir -p "$OUT"
while read -r f; do
  [ "$f" = FILES.txt ] && continue
  [ -f "$f" ] && { mkdir -p "$OUT/$(dirname "$f")"; cp -p "$f" "$OUT/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
for f in $(awk '{print $2}' "$REL/MANIFEST.sha256"); do
  if [ -f "$f" ] && ! grep -qx "$f" "$SNAP/FILES.txt"; then mkdir -p "$OUT/$(dirname "$f")"; mv -f "$f" "$OUT/$f"; echo "  (cất) $f"; fi
done
pid=$(ss -ltnp | grep ":$P_ADM " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_ADM " || break; sleep 1; done; fi
if [ -n "${XDCHEO_START_CMD:-}" ]; then bash -c "$XDCHEO_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
ss -ltn | grep -q ":$P_ADM " || { echo "8019 KHÔNG lên -> xem logs/admin_api.log"; exit 1; }
echo "ĐÃ ROLLBACK xdcheo, 8019 chạy lại."
