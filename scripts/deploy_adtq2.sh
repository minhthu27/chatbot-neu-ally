#!/usr/bin/env bash
# ============================================================================
# [Đợt adtq2 — 27/10, sau adtq; sửa lỗi held-out gt8] (CHỈ 8018):
#   KHÔNG BỊA SỐ: đại lượng bảng không có (tín chỉ / học mấy năm / "học những MÔN gì") -> RAG; chốt chặn trước Pandas agent
#     (matcher.enable_unknown_measure_to_rag, matcher.enable_agent_measure_guard)
#   "còn phó giám đốc thì sao", "phó trưởng phòng đó", "còn Luật" (sau câu về 1 người theo chức vụ); "còn <đơn vị khác>" giữ ý hỏi;
#     nhiều mã cùng 1 tên = 1 thực thể (memory.followup.role_unit_followup / unit_swap_followup / same_name_one_entity)
#   "Khoa X ở phòng nào / ở đâu": đoạn liên hệ của tài liệu khớp tên đơn vị (rag.enable_location_contact)
#   "học gì": mục con CHƯƠNG TRÌNH ĐÀO TẠO (rag.enable_section_intent_children); tên viết HOA (LSIC, IHME) là điểm neo
#     (matcher.weak_key_upper_anchor); từ đầu tên dùng chung ("logistics") -> mọi thực thể đó (matcher.enable_head_word_keys)
#   "năm nào … cao nhất, năm nào thấp nhất" = mọi năm có dữ liệu (table_ops); văn bản chủ đạo theo tỉ lệ khi nguồn đầu có số hiệu
#     (memory.doc_topic.top_by_share); tìm chặt trong văn bản kế thừa + câu lượt trước (rag.enable_doc_prev_query)
# Kiểm ở 8923: xem docs/BAO_CAO_adtq_20261027.md (phần adtq2). general_config.json: KHÔNG đổi. Dữ liệu: KHÔNG đổi.
# 8019: KHÔNG restart. Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_adtq2.sh    # kiểm điều kiện + unit trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_adtq2.sh
#   Rollback: bash scripts/rollback_adtq2.sh
# Tắt nhanh (general_config, Áp dụng ở admin; = false): các cờ nêu trên.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_adtq2
SNAP=deploy/snapshots/before_adtq2_$TS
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
TMPD=$(mktemp -d "$ROOT/deploy/tmp_adtq2_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_adtq2_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_adtq2_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_adtq2_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/adtq2_last
cp -p logs/api8018.log "logs/api8018.log.before_adtq2_${TS}" 2>/dev/null || true

step "2. Chép code"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.adtq2_tmp" && mv -f "$f.adtq2_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_adtq2.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_adtq2.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~10 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "ngành tài chính ngân hàng tổng số tín chỉ bao nhiêu" "IHME hoc nhung mon gi" \
         "khoa toán kinh tế ở phòng nào" "điểm chuẩn logistics năm 2025"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi
# Nối tiếp ("còn marketing năm đó chỉ tiêu bao nhiêu" sau câu QTKD 2023) cần ĐĂNG NHẬP -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · Tài chính – Ngân hàng: 131 tín chỉ (theo tài liệu, KHÔNG số tự tính) · IHME: các môn"
echo "(MICE, du thuyền…) không phải tổ hợp xét tuyển · Toán KT: Phòng 1106 · logistics 2025: 2 chương trình · verify_all 0 FAIL."
echo "Kiểm tay khi ĐĂNG NHẬP: 'ai là giám đốc trung tâm đào tạo từ xa' rồi 'còn phó giám đốc thì sao' (-> Đoàn Xuân Hậu)."
echo "Có lỗi: bash scripts/rollback_adtq2.sh"
