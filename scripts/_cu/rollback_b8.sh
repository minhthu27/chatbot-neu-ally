#!/usr/bin/env bash
# ============================================================================
# [Đợt gdB8] ROLLBACK production 8018 về trạng thái SAU Giai đoạn B, TRƯỚC đợt gdB8.
#   bash scripts/rollback_b8.sh
# Khôi phục api8018.py, table_ops.py (.before_gdB8) và registry.json (.before_gdB8 do
# deploy_b8.sh tạo), rồi restart 8018. Muốn về hẳn trước Giai đoạn B: scripts/rollback_b.sh.
# Chỉ muốn TẮT từng phần: general_config.json khóa "matcher": "enable_title_scoped_rag": false
# (B1) / "enable_table_ops": false (A1/A2 cùng toàn bộ B5) + Áp dụng ở tab Cấu hình.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018

restore() {
  if [ -f "$2" ]; then cp -p "$1" "$1.gdB8_${TS}"; cp -p "$2" "$1"; echo "  $1 <- $2"
  else echo "  (bỏ qua $1: không có $2)"; fi
}
echo "=== 1. Khôi phục file"
restore api8018.py api8018.py.before_gdB8
restore table_ops.py table_ops.py.before_gdB8
restore registry.json registry.json.before_gdB8
$PY -m py_compile api8018.py table_ops.py

echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then
  kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ':8018 ' || break; sleep 1; done
fi
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active && echo "8018 đã chạy lại (bản trước gdB8)" \
  || { echo "8018 KHÔNG lên — xem api8018.log"; exit 1; }
echo "Tiếp: bash verify_all.sh"
