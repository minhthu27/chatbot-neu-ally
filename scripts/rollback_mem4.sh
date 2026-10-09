#!/usr/bin/env bash
# [Đợt mem4] ROLLBACK production về M3: code từ release_m3/, cờ memory.enable_memory / enable_auth về như trước deploy_mem4
# (mốc .deploy_mem4_last); restart 8018. Code mem4 giữ lại thành *.mem4_<thời điểm> (và release_mem4/).
#   bash scripts/rollback_mem4.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
API=http://127.0.0.1:8018
LAST=$(cat .deploy_mem4_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy .deploy_mem4_last (deploy_mem4.sh chưa chạy thật?) -> dừng"; exit 1; }
[ -f release_m3/MANIFEST.sha256 ] || { echo "THIẾU release_m3 -> dừng"; exit 1; }
echo "=== 1. Khôi phục code M3"
for f in $(awk '{print $2}' release_m3/MANIFEST.sha256); do
  cmp -s "release_m3/$f" "$f" || { cp -p "$f" "$f.mem4_${TS}"; cp -p "release_m3/$f" "$f"; echo "  $f <- release_m3"; }
done
$PY -m py_compile $(awk '{print $2}' release_m3/MANIFEST.sha256 | grep '\.py$')
LAST=$LAST $PY - <<'PYEOF'
import json, os
from json_store import atomic_write_json
old = json.load(open(f"general_config.json.deploy_mem4_{os.environ['LAST']}", encoding="utf-8")).get("memory") or {}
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
echo "ĐÃ ROLLBACK về M3. Code mem4 vẫn ở release_mem4/ và *.mem4_${TS}."
