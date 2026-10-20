#!/usr/bin/env bash
# ============================================================================
# [Đợt meta2 — 20/10] Câu hỏi TỔNG HỢP về chính chatbot/kho ("kho có gì", "làm được gì", "có bao nhiêu văn bản"):
#   router sẵn có gắn thêm nhãn catalog/capability -> trả từ DANH MỤC KHO dựng tự động (docstore + registry + lớp phủ), 0 LLM;
#   hỏi lại khi SỐ HIỆU văn bản trùng; tổng quan MỘT văn bản TẮT (meta.doc_overview không có khóa = tắt -> RAG như cũ);
#   BƯỚC 1/BƯỚC 3 prompt router + ví dụ cq1 (memory/llm_rewrite.py); kèm sửa nhỏ t1: lọc theo tên ("giảng viên tên Huy").
# File: api8018.py table_query.py meta_route.py corpus_catalog.py memory/llm_rewrite.py + tests; lớp phủ data/catalog/catalog_overlay.json
#   (tạo mới ở data/ dùng chung); general_config.json: CỘNG khóa "meta" nếu chưa có (KHÔNG ghi đè cấu hình admin đang sửa).
# Chỉ restart 8018 (8019 không import file nào đổi). Registry/dữ liệu bảng: KHÔNG đổi.
# Tắt nhanh không cần rollback (Áp dụng ở admin): meta.enable=false (cả tầng meta) · matcher.enable_table_query=false
#   DRY_RUN=1 bash scripts/deploy_meta2.sh     # kiểm điều kiện + unit test trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_meta2.sh
#   Rollback: bash scripts/rollback_meta2.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_meta2
SNAP=deploy/snapshots/before_meta2_$TS
DLOG=deploy/logs
P_API="${META2_PORT_API:-8018}"; P_ADM="${META2_PORT_ADM:-8019}"
API=http://127.0.0.1:$P_API
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
OVL=data/catalog/catalog_overlay.json
mkdir -p "$DLOG" deploy/state logs
step(){ echo; echo "=== $* ==="; }
# cộng khóa meta vào general_config.json (nếu chưa có); in "added" hoặc "kept"
merge_meta(){ $PY - "$1" "$ROOT/$REL/general_config.meta.json" <<'PYE'
import json, os, sys
p, src = sys.argv[1], sys.argv[2]
g = json.load(open(p, encoding="utf-8"))
if "meta" in g:
    print("kept"); sys.exit(0)
g["meta"] = json.load(open(src, encoding="utf-8"))
tmp = p + ".meta2_tmp"
json.dump(g, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
os.replace(tmp, p)
print("added")
PYE
}

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi đóng gói -> dừng"; exit 1; }
sha256sum -c --quiet "$REL/BASE_OVERWRITTEN.sha256" \
  || { echo "Code trên đĩa KHÁC bản cơ sở (release_t1 / s1fix) ở file sẽ ghi đè -> dừng (không ghi đè thay đổi chưa rõ)"; exit 1; }
for f in meta_route.py corpus_catalog.py; do [ ! -e "$f" ] || { echo "$f đã tồn tại trên đĩa -> dừng"; exit 1; }; done
[ ! -e "$OVL" ] || cmp -s "$REL/data_catalog/catalog_overlay.json" "$OVL" || { echo "$OVL đã có và KHÁC bản đóng gói -> dừng (không ghi đè lớp phủ)"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256" | grep -v '^data_catalog/' | grep -v '^general_config.meta.json$')
echo "Cơ sở khớp. Sẽ cập nhật: $FILES + $OVL + khóa meta trong general_config.json"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "http://127.0.0.1:$P_ADM/admin/active-jobs" || echo '{}')
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
# unit test trên BẢN SAO TẠM: code hiện tại + file của release + lớp phủ + khóa meta
TMPD=$(mktemp -d "$ROOT/deploy/tmp_meta2_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
mkdir -p "$TMPD/data/catalog"
for e in "$ROOT"/data/*; do [ "$(basename "$e")" = catalog ] || ln -s "$e" "$TMPD/data/$(basename "$e")"; done
[ -d "$ROOT/data/catalog" ] && cp -p "$ROOT"/data/catalog/* "$TMPD/data/catalog/" 2>/dev/null || true
cp -p "$REL/data_catalog/catalog_overlay.json" "$TMPD/$OVL"
merge_meta "$TMPD/general_config.json" >/dev/null
ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_meta2_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_meta2_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_meta2_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES general_config.json; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
[ -e "$OVL" ] && echo "overlay_existed" > "$SNAP/OVERLAY_STATE" || echo "overlay_new" > "$SNAP/OVERLAY_STATE"
echo "$TS" > deploy/state/meta2_last
cp -p logs/api8018.log "logs/api8018.log.before_meta2_${TS}" 2>/dev/null || true

step "2. Chép code + lớp phủ + khóa meta"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.m2_tmp" && mv -f "$f.m2_tmp" "$f"; done
mkdir -p data/catalog
[ -e "$OVL" ] || cp -p "$REL/data_catalog/catalog_overlay.json" "$OVL"
echo "general_config.json: meta $(merge_meta general_config.json)"
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_meta2.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart 8018 (khởi động bằng start_prod_on_reboot.sh = lệnh crontab @reboot; 8019 giữ nguyên)"
stop_port(){ local p="$1" pid; pid=$(ss -ltnp | grep ":$p " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
  if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$p " || break; sleep 1; done; fi; }
stop_port "$P_API"
if [ -n "${META2_START_CMD:-}" ]; then bash -c "$META2_START_CMD" || true
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 60); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_meta2.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: 8019 không LISTEN (script này không đụng 8019)"
echo "8018 đã chạy · /me = $(curl -s -o /dev/null -w '%{http_code}' "$API/me")"

step "4. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Kho của bạn có những tài liệu gì vậy?" "Bạn trả lời được những loại câu hỏi nào?" "Có bao nhiêu giảng viên tên Huy trong trường?" \
         "tom tat qd 501" "Điều kiện xét học bổng khuyến khích học tập là gì?" "Khoa Marketing có bao nhiêu phó giáo sư?" "Giá vàng hôm nay bao nhiêu?"; do
  echo "--- $q"
  curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); print((d.get('content_markdown') or d.get('error',''))[:220].replace(chr(10),' | '))"
done
grep -h "danh mục kho" logs/api8018.log | tail -1

step "5. verify_all.sh"
bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: 'Kho dữ liệu mình đang dùng … 42 văn bản và 2 bảng' · 'Mình là trợ lý hỏi đáp …' · 16 giảng viên tên Huy · 'tom tat qd 501' hỏi lại (2 văn bản trùng số hiệu) ·"
echo "học bổng = Điều 5 QĐ 110 · Marketing = 6 PGS · giá vàng = 'chưa tìm thấy đủ căn cứ' · log có dòng '[meta1] danh mục kho: N văn bản' · verify_all 0 FAIL."
echo "Có lỗi: bash scripts/rollback_meta2.sh"
