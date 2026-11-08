#!/usr/bin/env bash
# [Đợt partner_md] ROLLBACK: trả api8018.py về bản trước deploy (bỏ đăng ký /API/RagFile), tắt partner_markdown.enabled
# (chỉ đổi đúng khóa này, giữ mọi thay đổi khác của general_config), restart CHỈ 8018. partner_md.py để nguyên (không ai gọi).
#   DRY_RUN=1 bash scripts/rollback_partner_md.sh ; bash scripts/rollback_partner_md.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
P_API="${CT_PORT_API:-8018}"
API=http://127.0.0.1:$P_API
LAST=$(cat deploy/state/partner_md_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/partner_md_last (deploy chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_partner_md_$LAST
[ -f "$SNAP/api8018.py" ] || { echo "THIẾU $SNAP/api8018.py -> dừng"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: đủ bản chụp ($SNAP), KHÔNG đổi gì."; exit 0; }
cp -p api8018.py "deploy/snapshots/api8018.py.partner_md_rolled_back_$(date +%Y%m%d_%H%M%S)"
cp -p "$SNAP/api8018.py" api8018.py.rb_tmp && mv -f api8018.py.rb_tmp api8018.py
$PY - <<'PYE'
import json, os
p = "general_config.json"
c = json.load(open(p, encoding="utf-8"))
if "partner_markdown" in c:
    c["partner_markdown"]["enabled"] = False
tmp = p + ".rb_tmp"
json.dump(c, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
os.replace(tmp, p)
print("partner_markdown.enabled = false; api8018.py đã khôi phục")
PYE
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active && echo "$P_API đã chạy lại (không còn /API/RagFile)" || { echo "$P_API KHÔNG lên -> xem logs/api8018.log"; exit 1; }
