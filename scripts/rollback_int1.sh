#!/usr/bin/env bash
# [Đợt int1] ROLLBACK production về mem4: code từ release_mem4/, cờ memory.enable_memory / enable_auth về như trước deploy_int1
# (mốc .deploy_int1_last); restart 8018. Code mem4 giữ lại thành *.int1_<thời điểm> (và release_mem4/).
#   bash scripts/rollback_int1.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
LAST=$(cat .deploy_int1_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_int1_last (deploy_int1.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_mem4/MANIFEST.sha256 ] || { echo "THIẾU release_mem4 -> dừng"; exit 1; }
echo "=== 1. Khôi phục code mem4"
# CHỈ file do đợt int1 đổi (api8018.py). integration_clients.py để nguyên (code mem4 không import). KHÔNG đụng file khác
# (vd thay đổi OCR pipeline_pdf.py / admin_api.py của commit e1483fa — không thuộc đợt int1).
for f in api8018.py; do
  cmp -s "release_mem4/$f" "$f" || { cp -p "$f" "$f.int1_${TS}"; cp -p "release_mem4/$f" "$f"; echo "  $f <- release_mem4"; }
done
$PY -m py_compile $(awk '{print $2}' release_mem4/MANIFEST.sha256 | grep '\.py$')
LAST=$LAST $PY - <<'PYEOF'
import json, os
from json_store import atomic_write_json
old = json.load(open(f"general_config.json.deploy_int1_{os.environ['LAST']}", encoding="utf-8")).get("memory") or {}
p = "general_config.json"; c = json.load(open(p, encoding="utf-8")); m = c.setdefault("memory", {})
m["enable_memory"] = bool(old.get("enable_memory", False)); m["enable_auth"] = bool(old.get("enable_auth", False))
atomic_write_json(p, c)
print("  memory.enable_memory =", m["enable_memory"], "· memory.enable_auth =", m["enable_auth"])
PYEOF
echo "=== 2. Restart 8018"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log"; exit 1; }
echo "=== 3. verify_all.sh"
bash verify_all.sh || true
echo "ĐÃ ROLLBACK về mem4. Code int1 vẫn ở release_int1/ và *.int1_${TS}."
