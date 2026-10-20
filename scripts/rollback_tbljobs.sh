#!/usr/bin/env bash
# [Đợt tbljobs] ROLLBACK: khôi phục các file đã chụp lúc deploy (deploy/snapshots/before_tbljobs_<TS>/), restart CHỈ 8019.
#   DRY_RUN=1 bash scripts/rollback_tbljobs.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
TS=$(date +%Y%m%d_%H%M%S)
P_ADM="${TBLJOBS_PORT_ADM:-8019}"
LAST=$(cat deploy/state/tbljobs_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/tbljobs_last (deploy_tbljobs.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_tbljobs_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: đủ file để quay lui ($SNAP). KHÔNG đổi gì."; exit 0; }
OUT=deploy/snapshots/tbljobs_rolled_back_$TS; mkdir -p "$OUT"
while read -r f; do
  [ "$f" = FILES.txt ] && continue
  [ -f "$f" ] && { mkdir -p "$OUT/$(dirname "$f")"; cp -p "$f" "$OUT/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
# file mới của đợt (tests/test_vabang.py không có trong bản chụp): cất đi vì nó import hàm mới (doc_staging_df...)
if [ -f tests/test_vabang.py ] && ! grep -qx "tests/test_vabang.py" "$SNAP/FILES.txt"; then mv -f tests/test_vabang.py "$OUT/test_vabang.py"; fi
pid=$(ss -ltnp | grep ":$P_ADM " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_ADM " || break; sleep 1; done; fi
if [ -n "${TBLJOBS_START_CMD:-}" ]; then bash -c "$TBLJOBS_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
ss -ltn | grep -q ":$P_ADM " || { echo "8019 KHÔNG lên -> xem logs/admin_api.log"; exit 1; }
echo "ĐÃ ROLLBACK tbljobs, 8019 chạy lại."
