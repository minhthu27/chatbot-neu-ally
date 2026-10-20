#!/usr/bin/env bash
# [Đợt meta2] ROLLBACK về release_t1: khôi phục các file đã chụp lúc deploy (deploy/snapshots/before_meta2_<TS>/),
# cất file MỚI của đợt (meta_route.py, corpus_catalog.py, tests meta2) và lớp phủ (nếu do deploy tạo) sang
# deploy/snapshots/meta2_rolled_back_<TS>; GỠ khóa "meta" khỏi general_config.json đang chạy (giữ nguyên các cấu hình khác). Restart 8018.
#   DRY_RUN=1 bash scripts/rollback_meta2.sh   # chỉ kiểm đủ file, không đổi gì
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
P_API="${META2_PORT_API:-8018}"
API=http://127.0.0.1:$P_API
OVL=data/catalog/catalog_overlay.json
LAST=$(cat deploy/state/meta2_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/meta2_last (deploy_meta2.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_meta2_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ "$f" = OVERLAY_STATE ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: đủ $(grep -vc -e FILES.txt -e OVERLAY_STATE "$SNAP/FILES.txt") file để quay lui ($SNAP). KHÔNG đổi gì."; exit 0
fi
OUTSNAP=deploy/snapshots/meta2_rolled_back_$TS; mkdir -p "$OUTSNAP"
echo "=== 1. Khôi phục file (bản meta2 cất ở $OUTSNAP)"
while read -r f; do
  { [ "$f" = FILES.txt ] || [ "$f" = OVERLAY_STATE ] || [ "$f" = general_config.json ]; } && continue
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; cp -p "$f" "$OUTSNAP/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
REL=deploy/releases/release_meta2
for f in $(awk '{print $2}' "$REL/MANIFEST.sha256" | grep -v '^data_catalog/' | grep -v '^general_config.meta.json$'); do
  grep -qxF "$f" "$SNAP/FILES.txt" && continue
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; mv -f "$f" "$OUTSNAP/$f"; echo "  cất file mới: $f"; }
done
if [ "$(cat "$SNAP/OVERLAY_STATE" 2>/dev/null)" = overlay_new ] && [ -f "$OVL" ]; then
  mkdir -p "$OUTSNAP/data/catalog"; mv -f "$OVL" "$OUTSNAP/$OVL"; echo "  cất lớp phủ: $OVL"
fi
echo "=== 2. Gỡ khóa meta khỏi general_config.json (giữ cấu hình khác)"
$PY - <<'PYE'
import json, os
p = "general_config.json"
g = json.load(open(p, encoding="utf-8"))
had = g.pop("meta", None) is not None
tmp = p + ".rb_tmp"
json.dump(g, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
os.replace(tmp, p)
print("đã gỡ khóa meta" if had else "không có khóa meta")
PYE
echo "=== 3. Restart 8018"
stop_port(){ local p="$1" pid; pid=$(ss -ltnp | grep ":$p " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
  if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$p " || break; sleep 1; done; fi; }
stop_port "$P_API"
if [ -n "${META2_START_CMD:-}" ]; then bash -c "$META2_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 60); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log"; exit 1; }
BAD=""; for f in api8018.py table_query.py; do cmp -s "deploy/releases/release_t1/$f" "$f" || BAD="$BAD $f"; done
[ -z "$BAD" ] && echo "Code = release_t1 (khớp)" || echo "CẢNH BÁO còn khác release_t1:$BAD"
echo "=== 4. verify_all.sh"
bash scripts/verify_all.sh || true
echo "ĐÃ ROLLBACK về release_t1."
