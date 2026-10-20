#!/usr/bin/env bash
# [Đợt t1] ROLLBACK production về release_s1fix: khôi phục ĐÚNG các file đã chụp lúc deploy (deploy/snapshots/before_t1_<TS>/,
# gồm code + registry.json); file mới của đợt (table_query.py, tests mới) được cất sang deploy/snapshots/t1_rolled_back_<TS>.
# Chỉ restart 8018.
#   DRY_RUN=1 bash scripts/rollback_t1.sh   # chỉ kiểm đủ file, không đổi gì
#   bash scripts/rollback_t1.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
TS=$(date +%Y%m%d_%H%M%S)
P_API="${T1_PORT_API:-8018}"
API=http://127.0.0.1:$P_API
LAST=$(cat deploy/state/t1_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/t1_last (deploy_t1.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_t1_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: đủ $(grep -vc FILES.txt "$SNAP/FILES.txt") file để quay lui ($SNAP). KHÔNG đổi gì."; exit 0
fi
OUTSNAP=deploy/snapshots/t1_rolled_back_$TS; mkdir -p "$OUTSNAP"
echo "=== 1. Khôi phục từ $SNAP (bản t1 cất ở $OUTSNAP)"
while read -r f; do
  [ "$f" = FILES.txt ] && continue
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; cp -p "$f" "$OUTSNAP/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
REL=deploy/releases/release_t1
for f in $(awk '{print $2}' "$REL/MANIFEST.sha256" | grep -v '^registry.json.new$'); do
  grep -qxF "$f" "$SNAP/FILES.txt" && continue
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; mv -f "$f" "$OUTSNAP/$f"; echo "  cất file mới: $f"; }
done
echo "=== 2. Restart 8018"
stop_port(){ local p="$1" pid; pid=$(ss -ltnp | grep ":$p " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
  if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$p " || break; sleep 1; done; fi; }
stop_port "$P_API"
if [ -n "${T1_START_CMD:-}" ]; then bash -c "$T1_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 60); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log"; exit 1; }
BASEREL=deploy/releases/release_s1fix
BAD=""; for f in api8018.py memory/resolver.py multi_entity_matcher.py table_ops.py; do cmp -s "$BASEREL/$f" "$f" || BAD="$BAD $f"; done
cmp -s "$BASEREL/registry.json.new" registry.json || BAD="$BAD registry.json"
[ -z "$BAD" ] && echo "Code = release_s1fix (khớp)" || echo "CẢNH BÁO còn khác s1fix:$BAD"
echo "=== 3. verify_all.sh"
bash scripts/verify_all.sh || true
echo "ĐÃ ROLLBACK về release_s1fix."
