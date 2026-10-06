#!/usr/bin/env bash
# ============================================================================
# [Giai đoạn B] Đưa B1–B5 (+B6 nếu có) lên PRODUCTION 8018.
# NGƯỜI DÙNG tự chạy (Claude bị chặn quyền restart 8018/8019). Rollback: scripts/rollback_b.sh
#
#   bash scripts/deploy_b.sh            # chạy thật
#   DRY_RUN=1 bash scripts/deploy_b.sh  # chỉ kiểm tra điều kiện, không đổi gì
#
# Code (api8018.py, multi_entity_matcher.py, table_ops.py, stdout_capture.py,
# direct_answer.py) ĐÃ nằm trên đĩa — 8018 chỉ cần restart để nạp. Dữ liệu duy nhất
# đổi: registry.json được THÊM 2 khóa cho bảng nganh (entity_nouns, comparison_defaults)
# lấy từ data/staging/gdB/registry_gdB.json — các khóa khác của registry.json giữ nguyên.
# admin_api.py KHÔNG đổi -> KHÔNG restart 8019.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
STAGED=data/staging/gdB/registry_gdB.json
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
for f in api8018.py multi_entity_matcher.py table_ops.py stdout_capture.py direct_answer.py "$STAGED" \
         api8018.py.before_gdB3 multi_entity_matcher.py.before_gdB4; do
  [ -f "$f" ] || { echo "THIẾU $f -> dừng"; exit 1; }
done
$PY -m py_compile api8018.py multi_entity_matcher.py table_ops.py stdout_capture.py direct_answer.py
echo "Biên dịch OK"
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_b_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_b_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_b_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Snapshot dữ liệu (chunks + manifest)"
curl -s -X POST -H "X-API-Key: $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"label\":\"before_gdB_${TS}\"}" "$ADM/admin/snapshot" | head -c 400; echo

step "2. Sao lưu registry.json + log"
cp -p registry.json "registry.json.bak_${TS}"
[ -f registry.json.before_gdB ] || cp -p registry.json registry.json.before_gdB
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_gdB_${TS}"

step "3. Thêm khóa registry (entity_nouns, comparison_defaults) cho bảng nganh"
$PY - "$STAGED" <<'EOF'
import json, sys, os
staged = json.load(open(sys.argv[1], encoding="utf-8"))
reg = json.load(open("registry.json", encoding="utf-8"))
for t, cfg in staged.items():
    for k in ("entity_nouns", "comparison_defaults"):
        if k in cfg and t in reg:
            reg[t][k] = cfg[k]
            print(f"  {t}.{k} <- staging")
tmp = "registry.json.tmp"
json.dump(reg, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
json.load(open(tmp, encoding="utf-8"))   # đọc lại được mới thay
os.replace(tmp, "registry.json")
EOF

step "4. Restart 8018"
PID=$(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then
  kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ':8018 ' || break; sleep 1; done
fi
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> chạy scripts/rollback_b.sh"; exit 1; }
echo "8018 đã chạy (PID $(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2))"

step "5. Hỏi thử (eval:true)"
for q in "Điểm chuẩn CNTT 2025" "Ngành nào có điểm chuẩn cao nhất năm 2024?" \
         "Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?" \
         "Kinh nghiệm làm việc của TS. Nguyễn Quang Huy trường Công nghệ"; do
  echo "--- $q"
  curl -s -X POST "$API/ask" -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); print(d.get('content_markdown','')[:500]); print('meta.source =', (d.get('meta') or {}).get('source'))"
done

step "6. verify_all.sh"
bash verify_all.sh || true
echo
echo "XONG. Nếu có lỗi: bash scripts/rollback_b.sh"
