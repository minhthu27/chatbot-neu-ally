#!/usr/bin/env bash
# [Đợt cq1 + m5] ROLLBACK production về bản trước (m4 nếu đã deploy, không thì q1): code 8018 từ release tương ứng, giao diện từ bản
# sao lưu lúc deploy, cờ general_config (memory.enable_llm_rewrite / enable_async_summary, personalization.enabled) về như trước.
# Hồ sơ người dùng đã lưu (users.profile) giữ nguyên trong kho nhưng code cũ không dùng. Restart 8018.
#   bash scripts/rollback_cq1m5.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
LAST=$(cat .deploy_cq1m5_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_cq1m5_last (deploy_cq1m5.sh chưa chạy thật?) -> dừng"; exit 1; }
BASEREL=release_m4; [ -f .deploy_m4_last ] || BASEREL=release_q1
[ -f "$BASEREL/MANIFEST.sha256" ] || { echo "THIẾU $BASEREL -> dừng"; exit 1; }
echo "=== 1. Khôi phục code $BASEREL"
for f in $(awk '{print $2}' "$BASEREL/MANIFEST.sha256" | grep '\.py$'); do
  cmp -s "$BASEREL/$f" "$f" || { cp -p "$f" "$f.cq1m5_${TS}"; cp -p "$BASEREL/$f" "$f"; echo "  $f <- $BASEREL"; }
done
for f in chat.html css/chat.css chinh-sach-du-lieu.html; do
  [ -f "frontend/$f.before_cq1m5_${LAST}" ] && { cp -p "frontend/$f" "frontend/$f.cq1m5_${TS}"; cp -p "frontend/$f.before_cq1m5_${LAST}" "frontend/$f"; echo "  frontend/$f <- bản trước deploy"; }
done
LAST=$LAST $PY - <<'PYEOF'
import json, os
from json_store import atomic_write_json
old = json.load(open(f"general_config.json.deploy_cq1m5_{os.environ['LAST']}", encoding="utf-8"))
p = "general_config.json"; c = json.load(open(p, encoding="utf-8"))
for sec, k in (("memory", "enable_llm_rewrite"), ("memory", "enable_async_summary"), ("personalization", "enabled")):
    v = (old.get(sec) or {}).get(k, False)
    c.setdefault(sec, {})[k] = v
atomic_write_json(p, c)
print("  cờ về như trước deploy")
PYEOF
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH -u MEMORY_STORE -u MONGO_DB \
  -u MEMORY_LLM_REWRITE -u MEMORY_ASYNC_SUMMARY -u MEMORY_PERSONALIZATION $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về $BASEREL. Code cq1m5 vẫn ở release_cq1m5/ và *.cq1m5_${TS}."
