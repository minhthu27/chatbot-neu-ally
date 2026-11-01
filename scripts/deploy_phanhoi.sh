#!/usr/bin/env bash
# ============================================================================
# [Đợt phanhoi — 01/11] GỒM CẢ 3 ĐỢT chưa deploy: bgd + phanhoi + instov/unitq (CHỈ 8018):
#   bgd      "Ban Giám đốc Đại học KTQD / ĐH Kinh tế Quốc dân / KTQD" ra đúng nhóm (không nhầm Giám đốc NXB/đơn vị cấp 2); cụm tên
#            trường = PHẠM VI (không phải tên đơn vị); chuẩn hóa \xa0 khi nạp bảng; table_query gọi đơn vị bằng tên có/không đuôi trường
#   phanhoi  câu GIỚI THIỆU trường/khoa/ngành trả gọn 150–200 từ (5,8 -> 2,3 s), lọc đoạn không về thực thể; TRACE: synth_tok_per_s,
#            router_prompt_tokens/router_tokens, intro_kind/intro_words, ctx_dropped
#   instov/unitq  câu giới thiệu / LIỆT KÊ đơn vị của CHÍNH trường ("Đại học KTQD có những trường nào", "NEU có mấy trường") chèn mục
#            đầu tài liệu giới thiệu trường; "NEU có mấy trường" không còn đếm 1054 giảng viên; bỏ qua cổng no_evidence khi đã có mục khớp
# File đổi: api8018.py · multi_entity_matcher.py · table_query.py · intro_answer.py (MỚI) · tests (3 MỚI + test_phanhoi_role.py bỏ gắn tên người).
# general_config.json: KHÔNG đổi (mặc định trong code). Dữ liệu (data/): KHÔNG đổi — muốn nhãn "Ban Giám đốc Đại học Kinh tế Quốc dân"
#   thì sửa cột department của 5 người qua trang admin SAU deploy (code chạy đúng cả dữ liệu cũ lẫn mới).
# 8019: KHÔNG restart. Không đặt SERVE_CHAT_HTML.
#   DRY_RUN=1 bash scripts/deploy_phanhoi.sh    # kiểm điều kiện + unit trên bản sao tạm, KHÔNG đổi gì
#   bash scripts/deploy_phanhoi.sh
#   Rollback: bash scripts/rollback_phanhoi.sh
# Tắt nhanh (general_config, Áp dụng ở admin): rag.intro_length.enabled · rag.enable_intro_context_filter · rag.enable_institution_overview
#   · rag.enable_institution_unit_list  (= false)
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
ROOT=$PWD
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
REL=deploy/releases/release_phanhoi
SNAP=deploy/snapshots/before_phanhoi_$TS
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
TMPD=$(mktemp -d "$ROOT/deploy/tmp_phanhoi_XXXX")
trap 'rm -rf "$TMPD"' EXIT
tar cf - --exclude='*/__pycache__' ./*.py ./*.json memory integration tests scripts frontend frontend_dev 2>/dev/null | (cd "$TMPD" && tar xf -)
(cd "$REL" && tar cf - $FILES) | (cd "$TMPD" && tar xf -)
ln -s "$ROOT/data" "$TMPD/data"; ln -s "$ROOT/.venv" "$TMPD/.venv"; ln -s "$ROOT/.env" "$TMPD/.env"
mkdir -p "$TMPD/.tmp"
(cd "$TMPD" && TMPDIR="$TMPD/.tmp" MEMORY_DATA_DIR="$TMPD/.tmp/memory_unit" PYTHONDONTWRITEBYTECODE=1 API8018_BASE_URL=http://127.0.0.1:9 \
   .venv/bin/python -m unittest discover -s tests -t . -p "test_*.py") > "$DLOG/deploy_phanhoi_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_phanhoi_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran |^OK" "$DLOG/deploy_phanhoi_unit_${TS}.log"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu ($SNAP)"
mkdir -p "$SNAP"
for f in $FILES; do [ -f "$f" ] && { mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f"; }; done
(cd "$SNAP" && find . -type f | sed 's|^\./||' | sort > FILES.txt)
echo "$TS" > deploy/state/phanhoi_last
cp -p logs/api8018.log "logs/api8018.log.before_phanhoi_${TS}" 2>/dev/null || true

step "2. Chép code"
for f in $FILES; do mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f.ph_tmp" && mv -f "$f.ph_tmp" "$f"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$' | grep -v '^tests/')
for f in $FILES; do cmp -s "$REL/$f" "$f" || { echo "Chép lỗi $f -> bash scripts/rollback_phanhoi.sh"; exit 1; }; done
echo "Đã chép $(echo $FILES | wc -w) file"

step "3. Restart CHỈ $P_API (start_prod_on_reboot.sh = lệnh crontab @reboot; $P_ADM đang chạy -> bỏ qua)"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${CT_START_CMD:-}" ]; then bash -c "$CT_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_phanhoi.sh"; exit 1; }
ss -ltn | grep -q ":$P_ADM " || echo "CẢNH BÁO: $P_ADM không LISTEN (script này không đụng $P_ADM)"
echo "$P_API đã chạy · /chat.html = $(curl -s -o /dev/null -w '%{http_code}' "$API/chat.html") (404 = đúng)"

step "4. Hỏi thử (eval:true — không ghi FAQ; ~14 lời gọi LLM)"
if [ "${CT_SKIP_ASK:-0}" != 1 ]; then   # CT_SKIP_ASK=1 chỉ khi thử script trong sandbox
ask(){ curl -s -m 180 -X POST "$API/ask" -H 'Content-Type: application/json' \
         -d "$($PY -c "import json,sys; print(json.dumps({'prompt':sys.argv[1],'eval':True}))" "$1")"; }
show(){ $PY -c "import json,sys; d=json.load(sys.stdin); print('  ', (d.get('content_markdown') or d.get('error',''))[:300].replace(chr(10),' | '))"; }
for q in "Điểm chuẩn CNTT 2025" "Ban giám đốc Đại học Kinh tế Quốc dân gồm những ai" "Giám đốc nhà xuất bản là ai" \
         "giới thiệu về Đại học KTQD" "Đại học KTQD có những trường nào" "NEU có mấy trường" "giới thiệu trường công nghệ"; do
  t0=$(date +%s); echo "--- $q"; ask "$q" | show; echo "   ($(( $(date +%s) - t0 )) s)"
done
fi
# Nối tiếp ("văn phòng ở đâu", "viện trưởng là ai" sau câu về một viện) cần ĐĂNG NHẬP -> kiểm tay trên chat sau deploy.

step "5. verify_all.sh"
API_BASE=$API ADM_BASE=$ADM bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 · Ban giám đốc ĐH KTQD = 5 người (không phải NXB) · Giám đốc NXB = 1 người · giới thiệu / liệt kê"
echo "trường: đủ 3 trường thành viên (Công nghệ, Kinh tế và Quản lý công, Kinh doanh) · NEU có mấy trường = 3 (không phải 1054) ·"
echo "giới thiệu trường công nghệ ≲ 5 s, ~200 từ · verify_all 0 FAIL. Câu 'NEU có mấy trường' cần dữ liệu có đoạn '…có 3 trường thành viên'."
echo "Có lỗi: bash scripts/rollback_phanhoi.sh"
