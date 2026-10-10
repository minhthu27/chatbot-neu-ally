#!/usr/bin/env bash
# [Đợt M4] ROLLBACK production về q1: auth_api.py + memory/stats.py từ release_q1/ (file mới store_factory / mongo_store để nguyên,
# code q1 không import); restart 8018. Kho JSON và dữ liệu không đổi. Code m4 giữ thành *.m4_<thời điểm> (và release_m4/).
#   bash scripts/rollback_m4.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
[ -n "$(cat .deploy_m4_last 2>/dev/null || true)" ] || { echo "Không thấy .deploy_m4_last (deploy_m4.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_q1/MANIFEST.sha256 ] || { echo "THIẾU release_q1 -> dừng"; exit 1; }
echo "=== 1. Khôi phục code q1"
for f in auth_api.py memory/stats.py scripts/mem_create_test_user.py scripts/mem_set_role.py; do
  cmp -s "release_q1/$f" "$f" || { cp -p "$f" "$f.m4_${TS}"; cp -p "release_q1/$f" "$f"; echo "  $f <- release_q1"; }
done
$PY -m py_compile auth_api.py memory/stats.py
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH -u MEMORY_STORE -u MONGO_DB $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về q1. Code m4 vẫn ở release_m4/ và *.m4_${TS}."
