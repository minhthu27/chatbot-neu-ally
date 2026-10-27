#!/usr/bin/env bash
# ============================================================================
# [Đợt p1p4 — 27/10] Nối tiếp theo đơn vị, câu mô tả ngành vào đúng mục, bớt Pandas agent, đoạn vụn (CHỈ 8018):
#   1 nối tiếp: chủ đề = đơn vị (phòng/viện/trung tâm), "văn phòng ở đâu" / "viện trưởng là ai" giữ đúng đơn vị; focus sau lượt RAG;
#     "còn X thì sao" dùng cụm người dùng gõ (tên có "*", đuôi "ạ/nhỉ…")
#   2–3 "ngành X học môn gì" (kể cả chỉ mã EP15 / tên cũ) -> đúng mục tài liệu; "có … không" chỉ là câu bảng khi có cụm của bảng
#   4 câu chỉ có tên đơn vị -> RAG; 5 "N năm gần nhất", cao–thấp + chênh lệch, liệt kê ngầm số nhiều, "các PGS của khoa X" -> code
#   7 đoạn vụn của mục nhỏ -> lấy trọn mục (địa chỉ 1209B); "<đơn vị> nào …" bảng người không hiểu -> RAG
# Kiểm ở 8923: unit 697 OK; A/B 33 item BẬT 26 / TẮT 6; must_pass 19/19; 101 câu 0 đổi đường (457 s -> 315 s);
#   hội thoại 45/45 ×3; câu khó 25/27; held-out gt7 64/92, 0 kế thừa sai (docs/BAO_CAO_p1p4_20261027.md).
# general_config.json: GỘP THEO KHÓA (10 khóa memory.*, đều mới), KHÔNG ghi đè cả file. Dữ liệu (data/): KHÔNG đổi.
# 8019: KHÔNG restart. Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_p1p4.sh    # kiểm điều kiện + unit trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_p1p4.sh
#   Rollback: bash scripts/rollback_p1p4.sh
# Tắt nhanh (general_config, Áp dụng ở admin): memory.rag_turn_focus · memory.doc_topic.untitled.unit_topic / unit_followup
#   · rag.section_title_variants · rag.enable_section_by_entity · rag.section_route_phrase_vocab · rag.section_route_content_words
#   · rag.enable_bare_unit_rag · rag.enable_small_section_expand · matcher.compute_yesno_needs_table_word
#   · matcher.table_ops_relative_years · matcher.table_query_implicit_plural · matcher.enable_unit_question_to_rag   (= false)
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_p1p4
SNAP=deploy/snapshots/before_p1p4_$TS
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
$PY "$REL/merge_config.py" apply general_config.json "$REL/general_config.patch.json" --check \
  || { echo "general_config.json xung đột khóa -> dừng"; exit 1; }
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
TMPD=$(mktemp -d "$ROOT/deploy/tmp_p1p4_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
$PY "$REL/merge_config.py" apply "$TMPD/general_config.json" "$REL/general_config.patch.json" >/dev/null
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_p1p4_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_p1p4_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_p1p4_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES general_config.json; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/p1p4_last
cp -p logs/api8018.log "logs/api8018.log.before_p1p4_${TS}" 2>/dev/null || true

step "2. Chép code + gộp cấu hình theo khóa"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.p14_tmp" && mv -f "$f.p14_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_p1p4.sh"; exit 1; }; done
$PY "$REL/merge_config.py" apply general_config.json "$REL/general_config.patch.json" \
  || { echo "Gộp general_config.json lỗi -> bash scripts/rollback_p1p4.sh"; exit 1; }
echo "Đã chép $(echo $FILES | wc -w) file + gộp general_config.json"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_p1p4.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~10 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "Ngành EP15 học những môn gì?" "Điểm chuẩn ngành Kiểm toán 3 năm gần nhất" \
         "Các phó giáo sư của Khoa Thống kê" "Viện Đào tạo Quốc tế ở đâu?"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi
# Nối tiếp ("văn phòng ở đâu", "viện trưởng là ai" sau câu về một viện) cần ĐĂNG NHẬP -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · EP15: học phần theo mục tài liệu (không phải bảng điểm) · Kiểm toán: 3 năm có dữ liệu,"
echo "tính bằng code (không qua Pandas agent, ≲ 10 s) · PGS Khoa Thống kê: danh sách tên · Viện ĐTQT: địa chỉ · verify_all 0 FAIL."
echo "Kiểm tay khi ĐĂNG NHẬP: 'Giới thiệu Viện Đào tạo Quốc tế' rồi 'Viện trưởng là ai?' -> viện trưởng của Viện ĐTQT."
echo "Có lỗi: bash scripts/rollback_p1p4.sh"
