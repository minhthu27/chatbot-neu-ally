#!/usr/bin/env bash
# ============================================================================
# [Đợt partner_md — 08/11] API đối tác: POST /API/RagFile (1 file -> markdown cuối, KHÔNG kiểm tra xung đột). CHỈ restart 8018.
# File đổi: partner_md.py (MỚI) · api8018.py (+3 dòng đăng ký blueprint) · general_config.json (khối partner_markdown, bật enabled=true)
#           tests/test_partner_md.py (MỚI) · docs/API_PARTNER_MARKDOWN.md (MỚI). /ask, /metadata: KHÔNG đổi. 8019: KHÔNG restart.
# Xác thực: header X-Client-Key = NEUAI_CLIENT_KEY trong .env (>= 32 ký tự; script KHÔNG in khóa). OCR PDF: vLLM 8037 (cfg ocr_backend).
#   DRY_RUN=1 bash scripts/deploy_partner_md.sh ; bash scripts/deploy_partner_md.sh ; Rollback: bash scripts/rollback_partner_md.sh
# Tắt nhanh không restart code: admin -> general_config -> partner_markdown.enabled=false (Áp dụng) rồi restart 8018.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
SNAP=deploy/snapshots/before_partner_md_$TS
DLOG=deploy/logs
P_API="${CT_PORT_API:-8018}"
P_ADM="${CT_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
export API8018_BASE_URL=$API
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
KEY=$(grep '^NEUAI_CLIENT_KEY=' .env | cut -d= -f2- | tr -d "\"'" || true)
mkdir -p "$DLOG" deploy/state logs
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
for f in partner_md.py tests/test_partner_md.py; do [ -f "$f" ] || { echo "THIẾU $f -> dừng"; exit 1; }; done
grep -q 'partner_md.init(get_config)' api8018.py || { echo "api8018.py chưa đăng ký partner_md -> dừng"; exit 1; }
grep -q '"partner_markdown"' general_config.json || { echo "general_config.json chưa có khối partner_markdown -> dừng"; exit 1; }
[ "${#KEY}" -ge 32 ] || { echo "NEUAI_CLIENT_KEY trong .env thiếu hoặc < 32 ký tự -> đặt khóa rồi chạy lại (không in khóa)"; exit 1; }
$PY -m py_compile partner_md.py api8018.py
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "http://127.0.0.1:$P_ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
$PY -m unittest tests.test_partner_md tests.test_general_config > "$DLOG/deploy_partner_md_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_partner_md_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_partner_md_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP) + bật partner_markdown.enabled"
mkdir -p "$SNAP"
cp -p api8018.py general_config.json "$SNAP/"
echo "$TS" > deploy/state/partner_md_last
cp -p logs/api8018.log "logs/api8018.log.before_partner_md_${TS}" 2>/dev/null || true
$PY - <<'PYE'
import json, os
p = "general_config.json"
c = json.load(open(p, encoding="utf-8"))
c["partner_markdown"]["enabled"] = True
tmp = p + ".pm_tmp"
json.dump(c, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
os.replace(tmp, p)
print("partner_markdown.enabled = true")
PYE

step "2. Restart CHỈ $P_API (8019 giữ nguyên)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_partner_md.sh"; exit 1; }
echo "$P_API đã chạy"

step "3. Thử API đối tác"
printf '# Quy định thử\n\n## Điều 1. Phạm vi\nÁp dụng cho sinh viên.\n' > "$SNAP/smoke.md"
echo -n "thiếu khóa  : HTTP "; curl -s -o /dev/null -w '%{http_code}\n' -F "file=@$SNAP/smoke.md" "$API/API/RagFile"
echo -n "sai khóa    : HTTP "; curl -s -o /dev/null -w '%{http_code}\n' -H "X-Client-Key: $(printf 'x%.0s' $(seq 40))" -F "file=@$SNAP/smoke.md" "$API/API/RagFile"
curl -s -m 120 -H "X-Client-Key: $KEY" -F "file=@$SNAP/smoke.md" "$API/API/RagFile" \
  | $PY -c "import json,sys; d=json.load(sys.stdin); print('đúng khóa    :', d.get('status'), '|', (d.get('content_markdown') or d.get('error'))[:60].replace(chr(10),' / '))"
echo -n "/metadata   : "; curl -s "$API/metadata" | $PY -c "import json,sys; print(json.load(sys.stdin)['status'])"

step "4. verify_all.sh"
API_BASE=$API ADM_BASE=http://127.0.0.1:$P_ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: thiếu khóa 401 · sai khóa 401 · đúng khóa done · /metadata active · verify_all 0 FAIL."
echo "PDF scan: thử bằng Postman (docs/API_PARTNER_MARKDOWN.md). Có lỗi: bash scripts/rollback_partner_md.sh"
