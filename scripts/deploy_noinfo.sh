#!/usr/bin/env bash
# ============================================================================
# [Đợt noinfo — 01/11] Đường bảng do router chọn NHẦM (vd "Đại học KTQD có những trường nào" -> bảng ngành) tự nhận "dữ liệu không chứa
# thông tin này" -> thử RAG (cơ chế dinhtuyen-2, lý do mới "table_no_info"); chỉ dùng kết quả RAG khi có căn cứ (cosine ≥ ngưỡng hoặc đã chèn
# mục đầu tài liệu giới thiệu trường), không thì giữ câu trả lời trung thực của bảng. Chỉ xét câu mở đầu, bỏ qua câu có bảng/danh sách/số liệu.
# File đổi: api8018.py · answer_signals.py (MỚI) · tests/test_answer_signals.py (MỚI). Cấu hình/dữ liệu: KHÔNG đổi. 8019: KHÔNG restart.
# Đo ở 8923: câu mẫu 12/12 đúng (trước: 10/12); 16 câu "không có thông tin" thật trong eval: 0 đổi câu trả lời; 187 câu nhanh không đổi.
#   DRY_RUN=1 bash scripts/deploy_noinfo.sh ; bash scripts/deploy_noinfo.sh ; Rollback: bash scripts/rollback_noinfo.sh
# Tắt nhanh (general_config, Áp dụng ở admin): rag.enable_table_noinfo_fallback = false ; mẫu thêm: rag.table_noinfo_patterns (regex, bỏ dấu)
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_noinfo
SNAP=deploy/snapshots/before_noinfo_$TS
DLOG=deploy/logs
P_API="${CT_PORT_API:-8018}"      # chỉ đổi khi thử script trong sandbox
P_ADM="${CT_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
ADM=http://127.0.0.1:$P_ADM
export API8018_BASE_URL=$API
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
mkdir -p "$DLOG" deploy/state logs
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi đóng gói -> dừng"; exit 1; }
sha256sum -c --quiet "$REL/OLD_ROOT.sha256" \
  || { echo "File trên đĩa KHÁC bản lúc đóng gói (có người sửa/deploy xen vào) -> dừng, không ghi đè. Báo lại để gộp lại bản mới."; exit 1; }
FILES=$(cat "$REL/FILES.txt")
for f in $(cat "$REL/NEW_FILES.txt"); do
  [ ! -e "$f" ] || cmp -s "$f" "$REL/$f" || { echo "$f đã tồn tại và KHÁC bản release -> dừng"; exit 1; }
done
echo "Code trên đĩa = bản nền lúc đóng gói; sẽ cập nhật: $(echo $FILES)"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
TMPD=$(mktemp -d "$ROOT/deploy/tmp_noinfo_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_noinfo_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_noinfo_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_noinfo_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/noinfo_last
cp -p logs/api8018.log "logs/api8018.log.before_noinfo_${TS}" 2>/dev/null || true

step "2. Chép code"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.ni_tmp" && mv -f "$f.ni_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_noinfo.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_noinfo.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~6 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "Đại học KTQD có những trường nào?" "Điểm chuẩn ngành Y khoa năm 2024 là bao nhiêu?"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi
# Nối tiếp ("văn phòng ở đâu", "viện trưởng là ai" sau câu về một viện) cần ĐĂNG NHẬP -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · KTQD có những trường nào = 3 trường (hỏi vài lần) · Y khoa 2024 = không có dữ liệu · verify_all 0 FAIL."
echo "Có lỗi: bash scripts/rollback_noinfo.sh"
