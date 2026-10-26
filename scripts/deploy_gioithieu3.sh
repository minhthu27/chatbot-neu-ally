#!/usr/bin/env bash
# ============================================================================
# [Đợt gioithieu → gioithieu3 + gt5fix — 26/10] Định tuyến câu mở "giới thiệu/khoa", nối tiếp, 5 lỗi có từ trước (CHỈ 8018):
#   1 câu mở khớp tên thực thể bảng ("giới thiệu khoa CNTT") không vào Pandas agent -> RAG (53–72 s -> 7–10 s); trần agent ra cấu hình
#   2 danh từ loại khác bảng ("Khoa CNTT" ≠ ngành CNTT); số trong RAG gán nhầm dòng bảng -> bỏ (row guard)
#   3 nối tiếp tài liệu không số hiệu (chủ đề), "ở đó", "năm đó/năm ấy"; không kế thừa khi câu đã nêu đơn vị khác
#   4 "mã xét tuyển" = cột Manganh (registry: nhãn + column_synonyms); "Trường X gồm những khoa nào" -> RAG (không đếm giảng viên)
#   5 RAG liệt kê đủ dòng cùng nhóm của bảng (chỉ dòng dữ liệu — gt5fix); nêu đích danh văn bản đã bị thay thế -> văn bản thay thế
# Kiểm ở 8923: unit 629 OK; must_pass 19/19; 101 câu 0 đổi đường; hội thoại 45/45 ×3; câu khó 25/27 (#110 cũ, #113 timeout vLLM);
#   held-out gt5: 0 item trượt do đợt này (docs/KET_QUA_gioithieu3_gt5_20261026.xlsx).
# general_config.json + registry.json: GỘP THEO KHÓA (7 + 2 khóa, mỗi khóa phải đúng giá trị cũ), KHÔNG ghi đè cả file.
# Dữ liệu (data/): KHÔNG đổi. 8019: KHÔNG restart (admin_api không dùng module đổi). Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_gioithieu3.sh   # kiểm điều kiện + unit test trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_gioithieu3.sh
#   Rollback: bash scripts/rollback_gioithieu3.sh
# Tắt nhanh từng phần (general_config, Áp dụng ở admin): matcher.enable_open_question_guard · matcher.enable_type_noun_conflict
#   · matcher.enable_subunit_to_rag · rag.enable_row_guard · rag.enable_table_sibling_rows · rag.enable_superseded_redirect
#   · memory.doc_topic.untitled.enabled · memory.followup.year_deixis=[]
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_gioithieu3
SNAP=deploy/snapshots/before_gioithieu3_$TS
DLOG=deploy/logs
P_API="${GT3_PORT_API:-8018}"     # chỉ đổi khi thử script trong sandbox
P_ADM="${GT3_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
ADM=http://127.0.0.1:$P_ADM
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
echo "Code trên đĩa = bản nền lúc đóng gói; sẽ cập nhật: $FILES"
$PY "$REL/merge_config.py" apply general_config.json "$REL/general_config.patch.json" --check \
  || { echo "general_config.json xung đột khóa -> dừng"; exit 1; }
$PY "$REL/merge_config.py" apply registry.json "$REL/registry.patch.json" --check \
  || { echo "registry.json xung đột khóa -> dừng"; exit 1; }
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
# unit test trên BẢN SAO TẠM = code gốc hiện tại + file release + cấu hình đã gộp -> đúng trạng thái sau deploy
TMPD=$(mktemp -d "$ROOT/deploy/tmp_gioithieu3_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
$PY "$REL/merge_config.py" apply "$TMPD/general_config.json" "$REL/general_config.patch.json" >/dev/null
$PY "$REL/merge_config.py" apply "$TMPD/registry.json" "$REL/registry.patch.json" >/dev/null
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_gioithieu3_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_gioithieu3_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_gioithieu3_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES general_config.json registry.json; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/gioithieu3_last
cp -p logs/api8018.log "logs/api8018.log.before_gioithieu3_${TS}" 2>/dev/null || true

step "2. Chép code + gộp cấu hình theo khóa"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.gt3_tmp" && mv -f "$f.gt3_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_gioithieu3.sh"; exit 1; }; done
$PY "$REL/merge_config.py" apply general_config.json "$REL/general_config.patch.json" \
  || { echo "Gộp general_config.json lỗi -> bash scripts/rollback_gioithieu3.sh"; exit 1; }
$PY "$REL/merge_config.py" apply registry.json "$REL/registry.patch.json" \
  || { echo "Gộp registry.json lỗi -> bash scripts/rollback_gioithieu3.sh"; exit 1; }
echo "Đã chép $(echo $FILES | wc -w) file + gộp 2 file cấu hình"

step "3. Restart CHỈ 8018 (khởi động bằng start_prod_on_reboot.sh = lệnh crontab @reboot; 8019 đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${GT3_START_CMD:-}" ]; then bash -c "$GT3_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_gioithieu3.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /me = $(curl -s -o /dev/null -w '%{http_code}' "$API/me") (401 = đăng nhập bật) · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng, chỉ bản thử mới phục vụ)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~10 lời gọi LLM)"
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; d={'prompt':sys.argv[1],'eval':True}; d.update({'session_id':sys.argv[2]} if len(sys.argv)>2 else {}); print(json.dumps(d))" "$@")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:260].replace(chr(10),' | '))"; }
for q in "Mã xét tuyển ngành Kỹ thuật phần mềm là gì?" "Điểm chuẩn CNTT 2025" "Giới thiệu khoa Công nghệ thông tin" \
         "Trường Công nghệ gồm những khoa nào?" \
         "Tôi có thể dùng chứng chỉ TOEIC để xét chuẩn đầu ra không mức điểm yêu cầu là bao nhiêu?" \
         "Quyết định 1442/QĐ-ĐHKTQD quy định gì?"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
# Câu nối tiếp ("năm đó", "khoa đó"…) cần ĐĂNG NHẬP (khách không có bộ nhớ hội thoại) -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: mã xét tuyển KTPM = EP17 · CNTT 2025 = 25.89 · giới thiệu khoa CNTT ≤ ~15 s, KHÔNG là bảng điểm chuẩn ·"
echo "Trường Công nghệ: danh sách KHOA (không phải danh sách giảng viên) · TOEIC có B2 800-845 và C1 850-940 ·"
echo "QĐ 1442 -> nói đã được thay thế bởi QĐ 317/2023 · verify_all 0 FAIL."
echo "Kiểm tay khi ĐĂNG NHẬP trên chat: 'Điểm chuẩn ngành Kiểm toán năm 2026' rồi 'Chỉ tiêu năm đó?' -> 50 (Kiểm toán 2026)."
echo "Có lỗi: bash scripts/rollback_gioithieu3.sh"
