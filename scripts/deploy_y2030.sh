#!/usr/bin/env bash
# ============================================================================
# [Đợt y2030 — 12/10] Sửa sau khi chạy C1 trên production (cq1m5):
#   - "Điểm chuẩn CNTT 2030" (năm không có dữ liệu) trả 0-LLM nhất quán: "Hiện chưa có dữ liệu … năm 2030. Dữ liệu hiện có các năm
#     2018–2026" (trước: agent cả bảng, 5–31 s, mỗi lần một kiểu, có lần lộ bản in gỡ lỗi "Kết quả lọc năm 2030 … False");
#     chặn thêm dạng bản in gỡ lỗi đó (api8018.py, table_ops.missing_years_answer).
#   - admin.html (C1 bước 16b): API Key dán vào được làm sạch (khoảng trắng/xuống dòng/dấu nháy/"API_AUTH_TOKEN=") và kiểm NGAY khi
#     Lưu (báo đúng/sai); chat.html làm sạch key tương tự. Đồng bộ thêm tùy chọn OCR qwen35 đã có trên frontend/.
#   - client_ip.py (mới) + api8018.py + auth_api.py: request qua nginx chatts.neu.edu.vn (peer 127.0.0.1) dùng IP thật từ X-Real-IP
#     → eval:true từ Internet KHÔNG còn được miễn rate limit / FAQ log; mỗi người 1 hạn mức /ask và đăng nhập (trước: chung 127.0.0.1).
#     Gọi thẳng cổng 8018 (kể cả NEUAI qua docker) không đổi; không tin X-Forwarded-For.
# Không đổi cờ general_config. Chỉ restart 8018 (giao diện là file tĩnh, 8019 nhận ngay sau Ctrl+F5).
#   DRY_RUN=1 bash scripts/deploy_y2030.sh
#   bash scripts/deploy_y2030.sh
#   Y2030_FROM_RELEASE=1 bash scripts/deploy_y2030.sh   # code trên đĩa đã bị sửa tiếp -> lấy lại bản đã kiểm thử
# Tắt riêng phần năm thiếu: general_config matcher.enable_missing_year_answer=false → Áp dụng. Rollback: bash scripts/rollback_y2030.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
SNAP=deploy/snapshots; DLOG=deploy/logs; mkdir -p "$SNAP/frontend" "$DLOG" deploy/state logs   # [13/10] gom đồ deploy vào deploy/
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
REL=deploy/releases/release_y2030
BASEREL=deploy/releases/release_cq1m5
FRONT="admin.html chat.html"
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
for r in "$REL" "$BASEREL"; do [ -f "$r/MANIFEST.sha256" ] || { echo "THIẾU $r/MANIFEST.sha256 -> dừng"; exit 1; }; done
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi chốt -> dừng"; exit 1; }
[ "$(cat deploy/state/cq1m5_last 2>/dev/null)" ] || { echo "Production chưa phải cq1m5 (deploy/state/cq1m5_last) -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
BAD=""
for f in $FILES; do cmp -s "$REL/$f" "$f" || BAD="$BAD $f"; done
if [ -n "$BAD" ]; then
  if [ "${Y2030_FROM_RELEASE:-0}" = 1 ]; then
    for f in $BAD; do [ -f "$f" ] && mkdir -p "$SNAP/$(dirname "$f")"; cp -p "$f" "$SNAP/$f.wip_${TS}"; mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f"
                      echo "  $f <- $REL (bản đang sửa: $SNAP/$f.wip_${TS})"; done
  else
    echo "Code trên đĩa KHÁC bản y2030 đã kiểm thử:$BAD"; echo "Chạy lại: Y2030_FROM_RELEASE=1 bash scripts/deploy_y2030.sh"; exit 1
  fi
fi
echo "Code = bản y2030 đã kiểm thử ($(echo $FILES | wc -w) file)"
CHANGED=""; for f in $FILES; do [ -f "$BASEREL/$f" ] && cmp -s "$BASEREL/$f" "$REL/$f" || CHANGED="$CHANGED $f"; done
echo "Khác bản đang chạy ($BASEREL):$CHANGED"
for f in $FRONT; do cmp -s "$REL/frontend_dev/$f" "frontend/$f" && echo "  frontend/$f: đã giống" || echo "  frontend/$f: sẽ cập nhật"; done
$PY -m py_compile $(echo "$FILES" | grep '\.py$')
PATH=.venv/bin:$PATH bash tests/run_all.sh > "$DLOG/deploy_y2030_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem $DLOG/deploy_y2030_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "$DLOG/deploy_y2030_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
echo "active-jobs: rỗng"
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu"
[ -f logs/api8018.log ] && cp -p logs/api8018.log "logs/api8018.log.before_y2030_${TS}"
echo "$TS" > deploy/state/y2030_last
for f in $FRONT; do [ -f "frontend/$f" ] && cp -p "frontend/$f" "$SNAP/frontend/$f.before_y2030_${TS}"; done

step "1b. Giao diện (tĩnh)"
for f in $FRONT; do cp -p "$REL/frontend_dev/$f" "frontend/$f"; echo "  frontend/$f <- $REL"; done

step "2. Restart 8018 (cờ general_config giữ nguyên)"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH -u MEMORY_STORE -u MONGO_DB \
  -u MEMORY_LLM_REWRITE -u MEMORY_ASYNC_SUMMARY -u MEMORY_PERSONALIZATION $PY api8018.py > logs/api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem logs/api8018.log; bash scripts/rollback_y2030.sh"; exit 1; }
echo "8018 đã chạy · /me = $(curl -s -o /dev/null -w '%{http_code}' "$API/me") (401 = đăng nhập bật)"

step "3. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Điểm chuẩn CNTT 2030" "Điểm chuẩn Công nghệ thông tin 2030" "Điểm chuẩn CNTT 2025" \
         "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024" "Dự đoán điểm chuẩn CNTT năm 2030"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:220]); print('answer_status =', m.get('answer_status'))"
done

step "4. verify_all.sh"
bash scripts/verify_all.sh || true
echo
echo "XONG. Mong đợi: 2 câu 2030 → 'Hiện chưa có dữ liệu điểm chuẩn của ngành Công nghệ thông tin năm 2030 … 2018–2026' (< 1 s,"
echo "answer_status=no_result) · CNTT 2025 = 25.89 (đã duyệt) · NNA 2024 bảng 35.6/26.44/21.85 · câu Dự đoán bị TỪ CHỐI · verify_all 0 FAIL."
echo "Admin: Ctrl+F5 trang admin → Cấu hình kết nối → dán API Key → Lưu → phải báo 'API Key đúng'."
echo "Có lỗi: bash scripts/rollback_y2030.sh"
