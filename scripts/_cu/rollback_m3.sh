#!/usr/bin/env bash
# ============================================================================
# [Đợt M3] ROLLBACK production về bản G: code từ release_g/ (bản đang chạy trước M3), giao diện frontend/*.html + css từ bản
# sao lưu lúc deploy_m3.sh chạy (mốc trong .deploy_m3_last), cờ memory.enable_auth / enable_memory về giá trị trước deploy;
# restart 8018 + 8019.
#   bash scripts/rollback_m3.sh
# Dữ liệu đăng nhập (data/memory_prod) GIỮ NGUYÊN (bản G không đọc). File mới của M2/M3 (auth_api.py, memory/auth.py…) để
# nguyên — bản G không import. Code M3 hiện tại được giữ lại thành *.m3_<thời điểm> (hoặc dùng release_m3/).
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
LAST=$(cat .deploy_m3_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_m3_last (deploy_m3.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_g/MANIFEST.sha256 ] || { echo "THIẾU release_g -> dừng"; exit 1; }

JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }

restore() {  # $1=đích $2=nguồn
  if [ -f "$2" ]; then [ -f "$1" ] && cp -p "$1" "$1.m3_${TS}"; cp -p "$2" "$1"; echo "  $1 <- $2"
  else echo "  (bỏ qua $1: không có $2)"; fi
}
echo "=== 1. Khôi phục code bản G"
for f in $(awk '{print $2}' release_g/MANIFEST.sha256 | grep -v '^data/'); do restore "$f" "release_g/$f"; done
$PY -m py_compile $(awk '{print $2}' release_g/MANIFEST.sha256 | grep '\.py$')
echo "=== 2. Khôi phục giao diện (mốc $LAST)"
for f in chat.html admin.html css/common.css css/chat.css css/admin.css; do restore "frontend/$f" "frontend/$f.before_m3_${LAST}"; done
LAST=$LAST $PY - <<'EOF'
import json, os
from json_store import atomic_write_json
old = json.load(open(f"general_config.json.deploy_m3_{os.environ['LAST']}", encoding="utf-8")).get("memory") or {}
p = "general_config.json"; c = json.load(open(p, encoding="utf-8"))
m = c.setdefault("memory", {})
m["enable_auth"] = bool(old.get("enable_auth", False))
m["enable_memory"] = bool(old.get("enable_memory", False))
atomic_write_json(p, c)
print("  memory.enable_auth =", m["enable_auth"], "· memory.enable_memory =", m["enable_memory"])
EOF

restart() {
  local PID
  PID=$(ss -ltnp | grep ":$1 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
  if [ -n "$PID" ]; then
    kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":$1 " || break; sleep 1; done
  fi
  nohup $PY "$2" > "$3" 2>&1 &
}
echo "=== 3. Restart 8018"
restart 8018 api8018.py api8018.log
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 4. Restart 8019"
restart 8019 admin_api.py admin_api.log
for i in $(seq 1 60); do curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && break; sleep 2; done
echo "=== 5. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về bản G. Code M3 vẫn ở release_m3/ và *.m3_${TS}."
