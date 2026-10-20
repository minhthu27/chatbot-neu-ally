#!/usr/bin/env bash
# ============================================================================
# [Đợt t1 — 20/10] Tầng bảng tất định + định tuyến (đã kiểm ở staging/dinhtuyen, 8923):
#   - table_query.py (mới): đếm/liệt kê/xếp hạng theo cột facet bằng code; thực thể không có -> "không có" tất định
#   - table_ops: xu hướng nhiều năm; "thuộc về … chương trình"; câu bảng trả lời được bằng code đi TRƯỚC router/từ chối
#   - hướng 1 dấu (matcher + memory/resolver), hướng 2/2b/5 (lùi RAG khi bảng thất bại, chặn tên bịa) trong api8018.py
#   - registry.json: query_nouns/value_abbreviations/list_columns/field_patterns năm (giangvien), "chương trình" (nganh)
# Cờ tắt nhanh (general_config.json -> matcher.*, "Áp dụng" ở admin, không cần rollback):
#   enable_table_query · enable_table_first · enable_absent_entity · enable_unexplained_guard · enable_table_trend = false
#   rag.enable_table_failure_fallback · rag.enable_table_admit_fallback · rag.enable_name_guard · matcher.diacritic_guard = false
# Chỉ restart 8018 (8019/admin không import file nào đổi). Cơ sở: production = release_s1fix (kiểm sha từng file ghi đè).
#   DRY_RUN=1 bash scripts/deploy_t1.sh     # kiểm điều kiện + unit test trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_t1.sh
#   Rollback: bash scripts/rollback_t1.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_t1
SNAP=deploy/snapshots/before_t1_$TS
DLOG=deploy/logs
P_API="${T1_PORT_API:-8018}"; P_ADM="${T1_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
mkdir -p "$DLOG" deploy/state logs
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi đóng gói -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256" | grep -v '^registry.json.new$')
# file sẽ bị ghi đè trên đĩa phải đúng bản đã đóng gói làm cơ sở (release_s1fix), không có thay đổi lạ
(cd "$ROOT" && sha256sum -c --quiet "$REL/BASE_OVERWRITTEN.sha256") \
  || { echo "Code trên đĩa KHÁC bản cơ sở (release_s1fix) ở file sẽ ghi đè -> dừng (không ghi đè thay đổi chưa rõ)"; exit 1; }
OLDREG=$(cat "$REL/registry.json.expected_old_sha")
[ "$(sha256sum registry.json | awk '{print $1}')" = "$OLDREG" ] \
  || { echo "registry.json đã bị sửa (admin?) sau khi đóng gói -> dừng; đóng gói lại từ registry hiện tại"; exit 1; }
echo "Cơ sở khớp; registry.json = bản lúc đóng gói"
CHANGED=""; for f in $FILES; do cmp -s "$REL/$f" "$f" 2>/dev/null || CHANGED="$CHANGED $f"; done
echo "Sẽ cập nhật:$CHANGED registry.json"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "http://127.0.0.1:$P_ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
# unit test trên BẢN SAO TẠM (code hiện tại + file của release phủ lên + registry mới)
TMPD=$(mktemp -d "$ROOT/deploy/tmp_t1_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
cp -p "$REL/registry.json.new" "$TMPD/registry.json"
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_t1_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_t1_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_t1_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES registry.json; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/t1_last
cp -p logs/api8018.log "logs/api8018.log.before_t1_${TS}" 2>/dev/null || true

step "2. Chép code + registry"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.t1_tmp" && mv -f "$f.t1_tmp" "$f"; done
cp -p "$REL/registry.json.new" registry.json.t1_tmp && mv -f registry.json.t1_tmp registry.json
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_t1.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file + registry.json"

step "3. Restart 8018 (khởi động bằng start_prod_on_reboot.sh = lệnh crontab @reboot; 8019 giữ nguyên)"
stop_port(){ local p="$1" pid; pid=$(ss -ltnp | grep ":$p " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
  if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$p " || break; sleep 1; done; fi; }
stop_port "$P_API"
if [ -n "${T1_START_CMD:-}" ]; then bash -c "$T1_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 60); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_t1.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: 8019 không LISTEN (script này không đụng 8019)"
echo "8018 đã chạy · /me = $(curl -s -o /dev/null -w '%{http_code}' "$API/me")"

step "4. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Khoa Marketing có bao nhiêu phó giáo sư và bao nhiêu giáo sư?" "Toàn trường có bao nhiêu người giữ chức Trưởng khoa?" \
         "Điểm chuẩn ngành Kinh tế đầu tư từ 2022 đến 2026 biến động thế nào?" "Điểm chuẩn thấp nhất năm 2025 thuộc về ngành nào?" \
         "Điểm chuẩn ngành Dược học năm 2025 là bao nhiêu?" "Điểm chuẩn CNTT 2025" "Ai là Trưởng khoa của Khoa Marketing?" "Giá vàng hôm nay bao nhiêu?"; do
  echo "--- $q"
  curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); print((d.get('content_markdown') or d.get('error',''))[:220].replace(chr(10),' | '))"
done

step "5. verify_all.sh"
bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: Marketing = 6 PGS, 1 GS · 18 trưởng khoa · KTĐT 2022–2026 có bảng 27.75…27.56 · thấp nhất 2025 = Quản lý công và Chính sách (E-PMP) 23 ·"
echo "Dược học = 'Không tìm thấy ngành' · CNTT 2025 = 25.89 · Khoa Marketing = Vũ Huy Thông · giá vàng = 'chưa tìm thấy đủ căn cứ' · verify_all 0 FAIL."
echo "Có lỗi: bash scripts/rollback_t1.sh"
