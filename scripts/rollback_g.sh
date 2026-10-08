#!/usr/bin/env bash
# ============================================================================
# [Đợt G] ROLLBACK production về L0b: code từ release_l0b/ (bản L0b đang chạy trước đợt G),
# structured_data_pipeline.py từ *.before_g2, registry.json + frontend/*.html từ bản sao lưu lúc deploy_g.sh chạy
# (mốc trong .deploy_g_last), tắt memory.enable_memory; restart 8018 + 8019.
#   bash scripts/rollback_g.sh
# general_config.json KHÔNG khôi phục toàn bộ (giữ chỉnh sửa của admin); code L0b bỏ qua các khóa mới
# (memory, single_person, table_readiness, matcher.table_ops_stopwords).
# Code đợt G hiện tại được giữ lại thành *.g_<thời điểm> để deploy lại sau (hoặc dùng release_g/).
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
LAST=$(cat .deploy_g_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_g_last (deploy_g.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_l0b/MANIFEST.sha256 ] || { echo "THIẾU release_l0b -> dừng"; exit 1; }

JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }

restore() {  # $1=đích $2=nguồn
  if [ -f "$2" ]; then cp -p "$1" "$1.g_${TS}"; cp -p "$2" "$1"; echo "  $1 <- $2"
  else echo "  (bỏ qua $1: không có $2)"; fi
}
echo "=== 1. Khôi phục code L0b"
for f in $(awk '{print $2}' release_l0b/MANIFEST.sha256); do restore "$f" "release_l0b/$f"; done
restore structured_data_pipeline.py structured_data_pipeline.py.before_g2
$PY -m py_compile $(awk '{print $2}' release_l0b/MANIFEST.sha256) structured_data_pipeline.py
echo "=== 2. Khôi phục registry + giao diện (mốc $LAST)"
restore registry.json "registry.json.before_g_${LAST}"
for f in admin.html chat.html; do restore "frontend/$f" "frontend/$f.before_g_${LAST}"; done
$PY - <<'EOF'
import json
p = "general_config.json"; c = json.load(open(p, encoding="utf-8"))
if (c.get("memory") or {}).get("enable_memory"):
    c["memory"]["enable_memory"] = False
    json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("  memory.enable_memory = false")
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
echo "ĐÃ ROLLBACK về L0b. Code đợt G vẫn ở release_g/ và *.g_${TS}."
