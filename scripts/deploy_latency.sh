#!/usr/bin/env bash
# ============================================================================
# [Đợt latency — 26/10] Giảm câu trả lời quá dài ở nhánh RAG (CHỈ 8018, không đổi dữ liệu/cấu hình):
#   - rag.enable_section_container_compact: câu nêu tên mục chứa đơn vị có tên riêng ở tầng cháu (Trường › Khoa › chương trình,
#     Viện POHE, Khoa HTTTQL) chỉ chèn đoạn mở đầu + danh sách đơn vị con (kèm tên ngành/chương trình), không chèn chi tiết
#     từng chương trình ("Giới thiệu về Trường Kinh doanh": 1024 token bị cắt / 10–22 s -> 283–710 token / 7–12 s). Khoa giữ nguyên.
#   - TRACE thêm t_router_ms / t_retrieve_ms / t_synth_ms / synth_prompt_tokens (đo latency thật trên production).
# Kiểm ở 8923: unit 666 OK; must_pass 19/19; A/B xen kẽ 10 câu bị ảnh hưởng: danh sách/sự kiện giữ nguyên, nhanh hơn;
#   quét 0 LLM: 53/1683 câu cũ đổi ngữ cảnh (đều là câu về Trường/Viện POHE/Khoa HTTTQL).
# 8019: KHÔNG restart. Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_latency.sh    # kiểm điều kiện + unit trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_latency.sh
#   Rollback: bash scripts/rollback_latency.sh
# Tắt nhanh (general_config, Áp dụng ở admin): rag.enable_section_container_compact = false
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_latency
SNAP=deploy/snapshots/before_latency_$TS
DLOG=deploy/logs
P_API="${CT_PORT_API:-8018}"      # chỉ đổi khi thử script trong sandbox
P_ADM="${CT_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
ADM=http://127.0.0.1:$P_ADM
export API8018_BASE_URL=$API      # rebuild-index báo nạp lại ĐÚNG cổng này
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
TMPD=$(mktemp -d "$ROOT/deploy/tmp_latency_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_latency_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_latency_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_latency_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/latency_last
cp -p logs/api8018.log "logs/api8018.log.before_latency_${TS}" 2>/dev/null || true

step "2. Chép code"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.lt_tmp" && mv -f "$f.lt_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_latency.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_latency.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~10 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "Giới thiệu về Trường Kinh doanh" "Trường Kinh doanh gồm những khoa, viện nào?" \
         "Khoa Hệ thống thông tin quản lý đào tạo những ngành nào" "Ngành Khoa học máy tính học những gì"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · Giới thiệu Trường Kinh doanh ≲ 12 s, có danh sách khoa/viện, KHÔNG bị cắt giữa chừng ·"
echo "Trường Kinh doanh: 6 khoa + 2 viện · Khoa HTTTQL: Kinh tế số, HTTT quản lý, HTTT · KHMT: học phần của KHMT · verify_all 0 FAIL."
echo "Theo dõi latency: grep TRACE logs/api8018.log -> t_router_ms / t_retrieve_ms / t_synth_ms. Có lỗi: bash scripts/rollback_latency.sh"
