#!/usr/bin/env bash
# [Đợt docfix] ROLLBACK: khôi phục các file đã chụp lúc deploy (deploy/snapshots/before_docfix_<TS>/), restart CHỈ 8019.
#   DRY_RUN=1 bash scripts/rollback_docfix.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
TS=$(date +%Y%m%d_%H%M%S)
P_ADM="${DOCFIX_PORT_ADM:-8019}"
LAST=$(cat deploy/state/docfix_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/docfix_last (deploy_docfix.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_docfix_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: đủ file để quay lui ($SNAP). KHÔNG đổi gì."; exit 0; }
OUT=deploy/snapshots/docfix_rolled_back_$TS; mkdir -p "$OUT"
while read -r f; do
  [ "$f" = FILES.txt ] && continue
  [ -f "$f" ] && { mkdir -p "$OUT/$(dirname "$f")"; cp -p "$f" "$OUT/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
# file mới của đợt (tests/test_docfix.py không có trong bản chụp): cất đi vì nó import hàm mới
if [ -f tests/test_docfix.py ] && ! grep -qx "tests/test_docfix.py" "$SNAP/FILES.txt"; then mv -f tests/test_docfix.py "$OUT/test_docfix.py"; fi
pid=$(ss -ltnp | grep ":$P_ADM " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_ADM " || break; sleep 1; done; fi
if [ -n "${DOCFIX_START_CMD:-}" ]; then bash -c "$DOCFIX_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
ss -ltn | grep -q ":$P_ADM " || { echo "8019 KHÔNG lên -> xem logs/admin_api.log"; exit 1; }
echo "ĐÃ ROLLBACK docfix, 8019 chạy lại."
