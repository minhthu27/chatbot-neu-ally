#!/usr/bin/env bash
# ============================================================================
# [Giai đoạn B] ROLLBACK production 8018 về trạng thái TRƯỚC Giai đoạn B. NGƯỜI DÙNG tự chạy.
#   bash scripts/rollback_b.sh
#
# Khôi phục: api8018.py (.before_gdB3 = bản gốc trước mọi sửa B), multi_entity_matcher.py
# (.before_gdB4), direct_answer.py (.before_gdB6 nếu có), registry.json (.before_gdB do
# deploy_b.sh tạo). Rồi restart 8018. table_ops.py / stdout_capture.py để lại (code cũ
# không import, vô hại). Bản code B hiện tại được giữ ở *.gdB_<thời gian> để làm lại.
# Muốn TẮT TỪNG MỤC mà không rollback toàn bộ: dùng cờ trong general_config.json khóa
# "matcher" (enable_table_ops / enable_person_rag / weak_key_anchor = false) + /admin/reload-index.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018

restore() {  # file backup
  if [ -f "$2" ]; then
    cp -p "$1" "$1.gdB_${TS}"
    cp -p "$2" "$1"
    echo "  $1 <- $2"
  else
    echo "  (bỏ qua $1: không có $2)"
  fi
}
echo "=== 1. Khôi phục file"
restore api8018.py api8018.py.before_gdB3
restore multi_entity_matcher.py multi_entity_matcher.py.before_gdB4
restore direct_answer.py direct_answer.py.before_gdB6
restore registry.json registry.json.before_gdB
$PY -m py_compile api8018.py multi_entity_matcher.py direct_answer.py

echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then
  kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ':8018 ' || break; sleep 1; done
fi
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active && echo "8018 đã chạy lại (bản trước B)" \
  || { echo "8018 KHÔNG lên — xem api8018.log"; exit 1; }
curl -s -X POST "$API/ask" -H 'Content-Type: application/json' \
  -d '{"prompt":"Điểm chuẩn CNTT 2025","eval":true}' | head -c 300; echo
echo "Tiếp: bash verify_all.sh"
