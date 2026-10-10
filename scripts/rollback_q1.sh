#!/usr/bin/env bash
# [Đợt q1] ROLLBACK production về int1: 4 file Python của 8018 từ release_int1/, frontend/chat.html từ bản sao lưu lúc
# deploy (mốc .deploy_q1_last); restart 8018 (8019 không cần). Code q1 giữ lại thành *.q1_<thời điểm> (và release_q1/).
# Không đụng general_config.json (đợt q1 không đổi cấu hình) và .env.
#   bash scripts/rollback_q1.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
LAST=$(cat .deploy_q1_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_q1_last (deploy_q1.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_int1/MANIFEST.sha256 ] || { echo "THIẾU release_int1 -> dừng"; exit 1; }
echo "=== 1. Khôi phục code int1"
for f in api8018.py table_ops.py auth_api.py memory/auth.py; do
  cmp -s "release_int1/$f" "$f" || { cp -p "$f" "$f.q1_${TS}"; cp -p "release_int1/$f" "$f"; echo "  $f <- release_int1"; }
done
if [ -f "frontend/chat.html.before_q1_${LAST}" ]; then
  cp -p frontend/chat.html "frontend/chat.html.q1_${TS}"; cp -p "frontend/chat.html.before_q1_${LAST}" frontend/chat.html
  echo "  frontend/chat.html <- frontend/chat.html.before_q1_${LAST}"
fi
$PY -m py_compile api8018.py table_ops.py auth_api.py memory/auth.py
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về int1. Code q1 vẫn ở release_q1/ và *.q1_${TS}. Mật khẩu ai đã đổi bằng chức năng mới vẫn giữ (dữ liệu tài khoản không đổi)."
