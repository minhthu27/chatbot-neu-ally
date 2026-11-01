#!/usr/bin/env bash
# ============================================================================
# [Đợt adtq — 27/10] Chức vụ + đơn vị, câu hỏi vị trí đơn vị, đại lượng bảng không có, học kỳ đánh số, nối tiếp (CHỈ 8018):
#   AD-006 "giám đốc trung tâm X" không còn khớp mảnh "Giám đốc Trung tâm thư viện" (multi_entity_matcher, cờ matcher.enable_role_unit_overlap)
#   AD-003/004 "đơn vị X ở chỗ nào / như thế nào" không liệt kê người -> RAG (table_query)
#   F3-004/005 "ngành X bao nhiêu tín chỉ": đại lượng bảng không có -> RAG mục của ngành (cờ matcher.enable_unknown_measure_to_rag)
#   F1-003 "học những môn gì": đủ nhóm mục đánh số (HỌC KỲ 01…08) (cờ rag.enable_section_numbered_group)
#   E2-002 "còn marketing năm đó…": "còn X" đầu câu là điểm neo của tên 1 từ (cờ matcher.weak_key_contrast_anchor)
#   văn bản chủ đạo: nguồn đầu không số hiệu -> tỉ lệ trên mọi trích dẫn (cờ memory.doc_topic.share_over_all_docs)
#   "còn X thì Y": câu đem embed bỏ từ nối (cờ rag.enable_discourse_strip)
# Kiểm ở 8923: xem docs/BAO_CAO_adtq_20261027.md. general_config.json: KHÔNG đổi (cờ mặc định trong code). Dữ liệu: KHÔNG đổi.
# 8019: KHÔNG restart. Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_adtq.sh    # kiểm điều kiện + unit trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_adtq.sh
#   Rollback: bash scripts/rollback_adtq.sh
# Tắt nhanh (general_config, Áp dụng ở admin; = false): các cờ nêu trên.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_adtq
SNAP=deploy/snapshots/before_adtq_$TS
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
TMPD=$(mktemp -d "$ROOT/deploy/tmp_adtq_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_adtq_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_adtq_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_adtq_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/adtq_last
cp -p logs/api8018.log "logs/api8018.log.before_adtq_${TS}" 2>/dev/null || true

step "2. Chép code"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.adtq_tmp" && mv -f "$f.adtq_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_adtq.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_adtq.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~10 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "giám đốc Trung tâm Ứng dụng Công nghệ thông tin là ai" "phòng quản lý đào tạo ở chỗ nào" \
         "ngành Ngôn ngữ Anh bao nhiêu tín chỉ" "EP16 học những môn gì vậy"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi
# Nối tiếp ("còn marketing năm đó chỉ tiêu bao nhiêu" sau câu QTKD 2023) cần ĐĂNG NHẬP -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · GĐ TT ƯD CNTT = TS. Lê Việt Thủy · Phòng QLĐT: địa chỉ (không liệt kê giảng viên)"
echo "· Ngôn ngữ Anh: số tín chỉ theo tài liệu (không in bảng điểm) · EP16: đủ 8 học kỳ · verify_all 0 FAIL."
echo "Kiểm tay khi ĐĂNG NHẬP: 'năm 2023 ngành quản trị kinh doanh tuyển bao nhiêu chỉ tiêu' rồi 'còn marketing năm đó chỉ tiêu bao nhiêu'."
echo "Có lỗi: bash scripts/rollback_adtq.sh"
