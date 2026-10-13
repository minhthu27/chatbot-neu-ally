#!/usr/bin/env bash
# [Đợt y2030] ROLLBACK production về cq1m5: code 8018 từ release_cq1m5, admin.html/chat.html từ bản sao lưu lúc deploy. Restart 8018.
#   bash scripts/rollback_y2030.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
BASEREL=release_cq1m5
LAST=$(cat .deploy_y2030_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_y2030_last (deploy_y2030.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f "$BASEREL/MANIFEST.sha256" ] || { echo "THIẾU $BASEREL -> dừng"; exit 1; }
echo "=== 1. Khôi phục code $BASEREL"
for f in $(awk '{print $2}' release_y2030/MANIFEST.sha256 | grep '\.py$'); do
  [ -f "$BASEREL/$f" ] || continue
  cmp -s "$BASEREL/$f" "$f" || { cp -p "$f" "$f.y2030_${TS}"; cp -p "$BASEREL/$f" "$f"; echo "  $f <- $BASEREL"; }
done
for f in admin.html chat.html; do
  [ -f "frontend/$f.before_y2030_${LAST}" ] && { cp -p "frontend/$f" "frontend/$f.y2030_${TS}"; cp -p "frontend/$f.before_y2030_${LAST}" "frontend/$f"; echo "  frontend/$f <- bản trước deploy"; }
done
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH -u MEMORY_STORE -u MONGO_DB \
  -u MEMORY_LLM_REWRITE -u MEMORY_ASYNC_SUMMARY -u MEMORY_PERSONALIZATION $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về $BASEREL. Code y2030 vẫn ở release_y2030/ và *.y2030_${TS}."
