#!/usr/bin/env bash
# [Đợt phanhoi] ROLLBACK 8018 về bản trước deploy_phanhoi.sh (= bản adtq2): khôi phục ĐÚNG các file đã chụp
# (deploy/snapshots/before_phanhoi_<TS>/), cất các file MỚI của đợt (intro_answer.py, 3 test), restart CHỈ 8018. Cấu hình/dữ liệu không đổi.
#   DRY_RUN=1 bash scripts/rollback_phanhoi.sh    # chỉ kiểm, không đổi gì
#   bash scripts/rollback_phanhoi.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
P_API="${CT_PORT_API:-8018}"      # chỉ đổi khi thử script trong sandbox
API=http://127.0.0.1:$P_API
ADM=http://127.0.0.1:${CT_PORT_ADM:-8019}
export API8018_BASE_URL=$API
REL=deploy/releases/release_phanhoi
LAST=$(cat deploy/state/phanhoi_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/phanhoi_last (deploy_phanhoi.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_phanhoi_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa -> dừng"; exit 1; }
(cd "$SNAP" && sha256sum -c --quiet "$OLDPWD/$REL/OLD_ROOT.sha256") || echo "CẢNH BÁO: bản chụp khác OLD_ROOT.sha256 (vẫn khôi phục đúng bản chụp)"
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: đủ file để quay lui ($SNAP), KHÔNG đổi gì."; exit 0
fi
OUTSNAP=deploy/snapshots/phanhoi_rolled_back_$TS; mkdir -p "$OUTSNAP"
echo "=== 1. Khôi phục code từ $SNAP (bản phanhoi cất ở $OUTSNAP)"
while read -r f; do
  case "$f" in FILES.txt|general_config.json) continue;; esac
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; cp -p "$f" "$OUTSNAP/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
for f in $(cat "$REL/NEW_FILES.txt"); do
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; mv -f "$f" "$OUTSNAP/$f"; echo "  cất file mới: $f"; }
done
echo "=== 2. Restart CHỈ $P_API"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log"; exit 1; }
BAD=""; while read -r sum f; do [ "$f" = general_config.json ] && continue; echo "$sum  $f" | sha256sum -c --quiet - 2>/dev/null || BAD="$BAD $f"; done < "$REL/OLD_ROOT.sha256"
[ -z "$BAD" ] && echo "Code = bản trước deploy (khớp OLD_ROOT.sha256)" || echo "CẢNH BÁO còn khác bản trước:$BAD"
echo "=== 3. verify_all.sh"
API_BASE=$API ADM_BASE=http://127.0.0.1:${CT_PORT_ADM:-8019} bash scripts/verify_all.sh || true
echo "ĐÃ ROLLBACK phanhoi."
