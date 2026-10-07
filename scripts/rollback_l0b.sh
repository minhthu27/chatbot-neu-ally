#!/usr/bin/env bash
# ============================================================================
# [Đợt L0b] ROLLBACK production về code L0 (trước L0b): khôi phục api8018.py, patterns.py,
# approved_answers.py, admin_api.py từ *.before_l0b, restart 8018 + 8019.
#   bash scripts/rollback_l0b.sh
# general_config.json KHÔNG khôi phục (giữ chỉnh sửa của admin); code L0 bỏ qua khóa "rag" và
# "abbreviation_patterns". Chỉ muốn tắt từng phần: tab Cấu hình → khóa "rag" → false → Lưu → Áp dụng.
# Lưu ý: câu K2 được DUYỆT sau L0b với câu có "kNN" (vd "học phí k68") lưu khóa đã đổi thành "khóa 68";
# sau rollback, câu gõ "k68" sẽ không khớp nữa (gõ "khóa 68" vẫn khớp) — cần duyệt lại nếu muốn.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019

JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }

restore() {
  if [ -f "$2" ]; then cp -p "$1" "$1.l0b_${TS}"; cp -p "$2" "$1"; echo "  $1 <- $2"
  else echo "  (bỏ qua $1: không có $2)"; fi
}
echo "=== 1. Khôi phục file"
for f in api8018.py patterns.py approved_answers.py admin_api.py; do restore "$f" "$f.before_l0b"; done
$PY -m py_compile api8018.py patterns.py approved_answers.py admin_api.py

restart() {
  local PID
  PID=$(ss -ltnp | grep ":$1 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
  if [ -n "$PID" ]; then
    kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":$1 " || break; sleep 1; done
  fi
  nohup $PY "$2" > "$3" 2>&1 &
}
echo "=== 2. Restart 8018"
restart 8018 api8018.py api8018.log
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active && echo "8018 đã chạy lại (code L0)" \
  || { echo "8018 KHÔNG lên — xem api8018.log"; exit 1; }
echo "=== 3. Restart 8019"
restart 8019 admin_api.py admin_api.log
for i in $(seq 1 60); do curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && break; sleep 2; done
curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && echo "8019 đã chạy lại" \
  || { echo "8019 KHÔNG lên — xem admin_api.log"; exit 1; }
echo "Tiếp: bash verify_all.sh. Lên lại L0b: khôi phục *.l0b_${TS} rồi bash scripts/deploy_l0b.sh"
