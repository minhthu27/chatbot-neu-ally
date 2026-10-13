#!/usr/bin/env bash
# ============================================================================
# [Đợt L0 — L0-MODEL-SWITCH 07/10] ROLLBACK production 8018 về code TRƯỚC L0 (Ollama qwen2.5).
#   bash scripts/rollback_l0.sh
#
# ⚠ CẢNH BÁO — ĐỌC TRƯỚC KHI CHẠY:
#   Rollback về code cũ KHÔNG cứu được các đường có LLM (RAG, agent, router, giảng viên tổng hợp)
#   nếu Ollama 10.2.13.58 VẪN CHƯA có lại model qwen2.5:14b-instruct-ctx16k — code cũ gọi đúng model
#   đã mất → lỗi 500 như từ 06/10 14:58. CHỈ rollback khi bản L0 làm hỏng cả đường 0-LLM
#   (K2, trực tiếp bảng, table_ops, từ chối) hoặc 8018 không khởi động được.
#   Script tự kiểm tra Ollama có model cũ không và hỏi xác nhận nếu không có.
#
# Phương án tắt nhanh THAY THẾ (không đổi code): đặt LLM_BACKEND=ollama trong .env rồi restart 8018
#   (code L0 có nhánh ollama y hệt bản cũ — cũng chỉ có ích khi Ollama có lại model qwen2.5).
#
# Khôi phục api8018.py, conflict_detection.py, pipeline_pdf.py từ *.before_l0 (= commit eca48d0).
# llm_factory.py giữ lại (code cũ không import nó). .env không bị đổi.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018

echo "=== 0. Ollama có model chat cũ không?"
HAS=$($PY - <<'EOF'
import os, json, urllib.request
from dotenv import load_dotenv
load_dotenv(".env")
srv = os.getenv("OLLAMA_SERVER", "http://10.2.13.58:8037/ollama")
want = os.getenv("CHAT_MODEL", "qwen2.5:14b-instruct-ctx16k")
try:
    req = urllib.request.Request(srv + "/api/tags", headers={"x-ollama-seckey": os.getenv("OLLAMA_SECKEY", "research")})
    names = [m["name"] for m in json.load(urllib.request.urlopen(req, timeout=15)).get("models", [])]
    print("yes" if want in names else "no:" + ",".join(names))
except Exception as e:
    print(f"no:lỗi {e}")
EOF
)
if [ "${HAS%%:*}" != "yes" ]; then
  echo "  Ollama KHÔNG có model chat cũ (${HAS#no:})."
  echo "  -> Sau rollback, mọi đường có LLM sẽ LỖI. Chỉ tiếp tục nếu bản L0 làm hỏng cả đường 0-LLM."
  read -r -p "  Gõ 'rollback' để tiếp tục, Enter để hủy: " ans
  [ "$ans" = "rollback" ] || { echo "Đã hủy."; exit 1; }
else
  echo "  Có model cũ — rollback sẽ chạy được như trước 06/10."
fi

restore() {
  if [ -f "$2" ]; then cp -p "$1" "$1.l0_${TS}"; cp -p "$2" "$1"; echo "  $1 <- $2"
  else echo "  (bỏ qua $1: không có $2)"; fi
}
echo "=== 1. Khôi phục file"
restore api8018.py api8018.py.before_l0
restore conflict_detection.py conflict_detection.py.before_l0
restore pipeline_pdf.py pipeline_pdf.py.before_l0
$PY -m py_compile api8018.py conflict_detection.py pipeline_pdf.py

echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then
  kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ':8018 ' || break; sleep 1; done
fi
[ -f api8018.log ] && cp -p api8018.log "api8018.log.l0_${TS}"
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active && echo "8018 đã chạy lại (code trước L0)" \
  || { echo "8018 KHÔNG lên — xem api8018.log"; exit 1; }
echo "Tiếp: bash verify_all.sh. Muốn lên lại L0: khôi phục các file *.l0_${TS} rồi bash scripts/deploy_l0.sh"
