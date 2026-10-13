#!/usr/bin/env bash
# [Đợt y2030] ROLLBACK production về cq1m5: code 8018 từ deploy/releases/release_cq1m5, admin.html/chat.html từ bản sao lưu lúc deploy
# (deploy/snapshots/frontend/). Restart 8018.
#   DRY_RUN=1 bash scripts/rollback_y2030.sh    # chỉ kiểm đủ file, không đổi gì
#   bash scripts/rollback_y2030.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
BASEREL=deploy/releases/release_cq1m5
REL=deploy/releases/release_y2030
SNAP=deploy/snapshots
LAST=$(cat deploy/state/y2030_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/y2030_last (deploy_y2030.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f "$BASEREL/MANIFEST.sha256" ] || { echo "THIẾU $BASEREL -> dừng"; exit 1; }
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL -> dừng"; exit 1; }
for f in admin.html chat.html; do
  [ -f "$SNAP/frontend/$f.before_y2030_${LAST}" ] || { echo "THIẾU $SNAP/frontend/$f.before_y2030_${LAST} -> dừng"; exit 1; }
done
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: đủ file để quay lui về cq1m5 ($BASEREL, $SNAP/frontend/*.before_y2030_${LAST}). KHÔNG đổi gì."; exit 0
fi
mkdir -p "$SNAP/frontend"
echo "=== 1. Khôi phục code $BASEREL"
for f in $(awk '{print $2}' "$REL/MANIFEST.sha256" | grep '\.py$'); do
  [ -f "$BASEREL/$f" ] || continue
  cmp -s "$BASEREL/$f" "$f" || { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f.y2030_${TS}"; cp -p "$BASEREL/$f" "$f"; echo "  $f <- $BASEREL"; }
done
for f in admin.html chat.html; do
  cp -p "frontend/$f" "$SNAP/frontend/$f.y2030_${TS}"; cp -p "$SNAP/frontend/$f.before_y2030_${LAST}" "frontend/$f"; echo "  frontend/$f <- bản trước deploy"
done
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH -u MEMORY_STORE -u MONGO_DB \
  -u MEMORY_LLM_REWRITE -u MEMORY_ASYNC_SUMMARY -u MEMORY_PERSONALIZATION $PY api8018.py > logs/api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash scripts/verify_all.sh || true
echo "ĐÃ ROLLBACK về cq1m5. Code y2030 vẫn ở $REL/ và $SNAP/*.y2030_${TS}."
