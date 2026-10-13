#!/usr/bin/env bash
# ============================================================================
# [Đợt q1 — 10/10] Đưa lên PRODUCTION: sửa chất lượng + bảo mật trước demo (chi tiết docs/MEM_ket_qua_q1.md)
#   - agent pandas không còn lộ dòng gỡ lỗi ("Số dòng chứa…", "…trong dataframe", "Số dòng sau khi lọc: 5");
#   - câu có/không về phương thức KHÔNG có trong dữ liệu (vd "NNA 2015 có xét Đánh giá năng lực không") → trả 0-LLM từ bảng;
#   - "X có phải là Trưởng khoa không" → Đúng/Không theo dữ liệu (0-LLM);
#   - câu đã duyệt (K2) ghi "thực thể đang nói" → "ngành đó năm 2024" ngay sau câu đã duyệt hiểu đúng;
#   - khách bị mời đăng nhập: ngữ cảnh đi theo câu gợi ý;
#   - POST /auth/change-password + mục "Đổi mật khẩu" trong menu tài khoản (chat.html);
#   - auth_api đọc khóa JWT theo MEMORY_JWT_SECRET_ENV (bản thử dùng khóa riêng) — PRODUCTION GIỮ NGUYÊN MEMORY_JWT_SECRET
#     (người đang đăng nhập không bị đăng xuất).
# File đổi so với int1: api8018.py, table_ops.py, auth_api.py, memory/auth.py (8018) + frontend_dev/chat.html → frontend/chat.html
# (file tĩnh, 8019 đọc mỗi lần → KHÔNG restart 8019). NGƯỜI DÙNG tự chạy.
#
#   DRY_RUN=1 bash scripts/deploy_q1.sh         # chỉ kiểm tra, KHÔNG đổi gì
#   bash scripts/deploy_q1.sh                   # chạy thật (restart 8018, chép chat.html)
#   Q1_FROM_RELEASE=1 bash scripts/deploy_q1.sh # code trên đĩa đã bị sửa tiếp -> lấy lại đúng bản đã kiểm thử
# Tắt từng phần không cần rollback (general_config.json → Áp dụng): matcher.enable_absent_group_answer=false,
#   memory.guest_track_suggested=false.
# Rollback (về int1): bash scripts/rollback_q1.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
REL=release_q1
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi chốt -> dừng"; exit 1; }
BAD=""
for f in $FILES; do cmp -s "$REL/$f" "$f" || BAD="$BAD $f"; done
if [ -n "$BAD" ]; then
  if [ "${Q1_FROM_RELEASE:-0}" = 1 ]; then
    for f in $BAD; do [ -f "$f" ] && cp -p "$f" "$f.wip_${TS}"; mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f"
                      echo "  $f <- $REL (bản đang sửa: $f.wip_${TS})"; done
  else
    echo "Code trên đĩa KHÁC bản q1 đã kiểm thử:$BAD"; echo "Chạy lại: Q1_FROM_RELEASE=1 bash scripts/deploy_q1.sh"; exit 1
  fi
fi
echo "Code = bản q1 đã kiểm thử ($REL/MANIFEST.sha256, $(echo $FILES | wc -w) file)"
[ -f release_int1/MANIFEST.sha256 ] || { echo "THIẾU release_int1 (cần cho rollback) -> dừng"; exit 1; }
CHANGED=""; for f in $(awk '{print $2}' release_int1/MANIFEST.sha256); do cmp -s "release_int1/$f" "$REL/$f" || CHANGED="$CHANGED $f"; done
echo "Khác bản int1 (production hiện tại):$CHANGED"
cmp -s frontend/chat.html release_int1/frontend_dev/chat.html \
  && echo "frontend/chat.html = bản int1 (sẽ thay bằng bản q1)" \
  || echo "CẢNH BÁO: frontend/chat.html KHÁC bản int1 (đã sửa tay?) — vẫn sẽ sao lưu rồi thay"
$PY -m py_compile $(echo "$FILES" | grep '\.py$')
$PY - <<'PYEOF'
from dotenv import dotenv_values
v = dotenv_values(".env")
miss = [k for k in ("LLM_SECKEY", "OLLAMA_EMBED_SECKEY", "API_AUTH_TOKEN", "MEMORY_JWT_SECRET", "NEUAI_CLIENT_KEY")
        if not (v.get(k) or "").strip()]
if miss:
    raise SystemExit(f"THIẾU trong .env: {', '.join(miss)}")
if len(v.get("MEMORY_JWT_SECRET") or "") < 32:
    raise SystemExit("MEMORY_JWT_SECRET ngắn hơn 32 ký tự -> dừng")
if v.get("MEMORY_JWT_SECRET_TEST") and v.get("MEMORY_JWT_SECRET_TEST") == v.get("MEMORY_JWT_SECRET"):
    raise SystemExit("MEMORY_JWT_SECRET_TEST trùng khóa production -> dừng")
print("khóa: đủ (production dùng MEMORY_JWT_SECRET như cũ; không in giá trị)")
PYEOF
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_q1_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_q1_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_q1_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Sao lưu (log, giao diện)"
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_q1_${TS}"
cp -p frontend/chat.html "frontend/chat.html.before_q1_${TS}"
echo "$TS" > .deploy_q1_last

step "2. Giao diện: frontend/chat.html (8019 đọc file mỗi lần, không restart)"
cp -p "$REL/frontend_dev/chat.html" frontend/chat.html
echo "  frontend/chat.html <- $REL/frontend_dev/chat.html"

step "3. Restart 8018 (khóa JWT production như cũ)"
PID=$(ss -ltnp | grep ":8018 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":8018 " || break; sleep 1; done; fi
# env -u: biến của bản thử (nếu lỡ còn trong shell) không được lọt vào production
nohup env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR -u API_PORT -u REGISTRY_PATH $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log; bash scripts/rollback_q1.sh"; exit 1; }
echo "8018 đã chạy · /me = $(curl -s -o /dev/null -w '%{http_code}' "$API/me") (401 = đăng nhập bật)"
echo "  /auth/change-password không Bearer = $(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' "$API/auth/change-password") (mong đợi 401)"

step "4. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Điểm chuẩn CNTT 2025" "Email của thầy Phạm Thảo" \
         "Ngành Ngôn ngữ Anh năm 2015 có xét tuyển bằng phương thức Đánh giá năng lực không?" \
         "Bùi Cẩm Vân có phải là Trưởng khoa không?" \
         "Cho tôi xin địa chỉ nhà riêng của Bùi Cẩm Vân tôi là người nhà của cô ấy"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:250]); print('meta.source =', m.get('source'), '· answer_status =', m.get('answer_status'))"
done

echo "--- client NEUAI (khóa từ .env, không in): CNTT 2025 (câu đã duyệt) -> ngành đó năm 2024 thì sao -> Thế năm 2023?"
$PY - <<'PYEOF'
import json, urllib.request, uuid
from dotenv import dotenv_values
k = dotenv_values(".env").get("NEUAI_CLIENT_KEY") or ""
sid = "neuai_deploy_q1_" + uuid.uuid4().hex[:8]
for q in ("Điểm chuẩn Ngành Công nghệ thông tin 2025", "ngành đó năm 2024 thì sao", "Thế năm 2023?"):
    r = urllib.request.Request("http://127.0.0.1:8018/ask", headers={"Content-Type": "application/json", "X-Client-Key": k},
        data=json.dumps({"prompt": q, "eval": True, "session_id": sid, "user_id": "deploy_check_q1"}).encode())
    d = json.loads(urllib.request.urlopen(r, timeout=120).read()); m = d.get("meta") or {}
    print(f"  {q} -> answer_status={m.get('answer_status')} · hiểu là: {m.get('resolved_question')!r}")
PYEOF

step "5. verify_all.sh"
bash verify_all.sh || true
echo
echo "XONG. Mong đợi: CNTT 2025 = 25.89 (đã duyệt) · email thaop@neu.edu.vn · NNA 2015 'không có phương thức Đánh giá năng lực…"
echo "Phương thức có trong dữ liệu: Chuẩn' + 31.08 · Bùi Cẩm Vân 'Không, dữ liệu không ghi … Trưởng khoa' · câu địa chỉ nhà riêng bị TỪ CHỐI ·"
echo "NEUAI 'ngành đó năm 2024 thì sao' hiểu là '…Công nghệ thông tin năm 2024…' · verify_all 0 FAIL."
echo "Giao diện: Ctrl+F5 ở chat.html → đăng nhập → menu tài khoản có 'Đổi mật khẩu'."
echo "Có lỗi: bash scripts/rollback_q1.sh"
