#!/usr/bin/env bash
# ============================================================================
# [Đợt M3] Đưa lên PRODUCTION (8018 + 8019): M2 (đăng nhập email/mật khẩu, JWT + refresh xoay vòng, JSON store, bộ ghi nền)
# + M3 (lịch sử phía server, xuất / xóa dữ liệu, trang quản trị "Người dùng & thống kê" có phân vai trò, giao diện đăng nhập,
# icon nét thay emoji, thư viện JS chép cục bộ vendor/). NGƯỜI DÙNG tự chạy.
#
#   DRY_RUN=1 bash scripts/deploy_m3.sh           # chỉ kiểm tra, KHÔNG đổi gì
#   bash scripts/deploy_m3.sh                     # chạy thật: code + giao diện, restart 8018 VÀ 8019 — đăng nhập vẫn TẮT
#   ENABLE_AUTH=1 bash scripts/deploy_m3.sh       # như trên + BẬT đăng nhập + nhớ ngữ cảnh (memory.enable_auth/enable_memory)
#   M3_FROM_RELEASE=1 bash scripts/deploy_m3.sh   # code trên đĩa đã bị sửa tiếp -> lấy lại đúng bản đã kiểm thử
#
# Mặc định (đăng nhập TẮT): /auth/*, /me trả 404, /ask chạy như bản G; giao diện tự về chế độ cũ (ô tên/email tự khai),
# trang admin không đòi đăng nhập (vẫn cần API Key). Chỉ đổi: icon, Enter gửi câu, thư viện JS cục bộ.
# ENABLE_AUTH=1: theo Q7/Q9 chỉ dùng TÀI KHOẢN THỬ NỘI BỘ khi chưa có HTTPS + chính sách dữ liệu được duyệt. Dữ liệu ở
# data/memory_prod (tách bản thử). Sau khi bật phải tạo tài khoản admin trên production (lệnh in ở cuối).
# Tắt nhanh KHÔNG cần rollback: tab Cấu hình -> memory.enable_auth=false -> Lưu -> Áp dụng (hoặc sửa general_config + restart).
# Rollback toàn bộ (về bản G): bash scripts/rollback_m3.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
REL=release_m3
FRONT="chat.html admin.html chinh-sach-du-lieu.html css/common.css css/chat.css css/admin.css vendor/marked-9.1.2.min.js vendor/purify-3.1.6.min.js vendor/README.md"
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi chốt -> dừng"; exit 1; }
BAD=""
for f in $FILES; do cmp -s "$REL/$f" "$f" || BAD="$BAD $f"; done
if [ -n "$BAD" ]; then
  if [ "${M3_FROM_RELEASE:-0}" = 1 ]; then
    for f in $BAD; do [ -f "$f" ] && cp -p "$f" "$f.wip_${TS}"; mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f"
                      echo "  $f <- $REL (bản đang sửa: $f.wip_${TS})"; done
  else
    echo "Code trên đĩa KHÁC bản M3 đã kiểm thử:$BAD"
    echo "Chạy lại: M3_FROM_RELEASE=1 bash scripts/deploy_m3.sh"; exit 1
  fi
fi
echo "Code = bản M3 đã kiểm thử ($REL/MANIFEST.sha256, $(echo $FILES | wc -w) file)"
[ -f release_g/MANIFEST.sha256 ] || { echo "THIẾU release_g (cần cho rollback) -> dừng"; exit 1; }
$PY -m py_compile $(echo "$FILES" | grep '\.py$')
$PY -c "import jwt; print('PyJWT', jwt.__version__)"
echo "Biên dịch OK"
ENABLE_AUTH=${ENABLE_AUTH:-0} $PY - <<'EOF'
import json, os
from dotenv import dotenv_values
v = dotenv_values(".env")
need = ["LLM_SECKEY", "OLLAMA_EMBED_SECKEY", "API_AUTH_TOKEN"]
if os.environ.get("ENABLE_AUTH") == "1":
    need.append("MEMORY_JWT_SECRET")
miss = [k for k in need if not (v.get(k) or "").strip()]
if miss:
    raise SystemExit(f"THIẾU trong .env: {', '.join(miss)}")
if os.environ.get("ENABLE_AUTH") == "1" and len(v.get("MEMORY_JWT_SECRET") or "") < 32:
    raise SystemExit("MEMORY_JWT_SECRET ngắn hơn 32 ký tự -> dừng")
cfg = json.load(open("general_config.json", encoding="utf-8"))
m = cfg.get("memory") or {}
print("general_config:", {"memory.enable_memory": m.get("enable_memory"), "memory.enable_auth": m.get("enable_auth"),
                          "memory.guest_policy_when_auth": m.get("guest_policy_when_auth"),
                          "auth.allowed_email_domains": (cfg.get("auth") or {}).get("allowed_email_domains")})
for k in ("memory", "auth"):
    if k not in cfg:
        raise SystemExit(f"general_config.json THIẾU khóa '{k}' -> dừng")
if os.environ.get("ENABLE_AUTH") == "1":
    print("ENABLE_AUTH=1: sẽ bật đăng nhập trên production — dữ liệu data/memory_prod; CHỈ tài khoản thử nội bộ (Q7, Q9)")
EOF
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_m3_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_m3_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_m3_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
for f in $FRONT; do cmp -s "$REL/frontend_dev/$f" "frontend/$f" && echo "  frontend/$f: đã giống" || echo "  frontend/$f: sẽ cập nhật"; done
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Snapshot dữ liệu"
curl -s -X POST -H "X-API-Key: $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"label\":\"before_m3_${TS}\"}" "$ADM/admin/snapshot" | head -c 300; echo

step "2. Sao lưu (log, cấu hình, giao diện)"
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_m3_${TS}"
[ -f admin_api.log ] && cp -p admin_api.log "admin_api.log.before_m3_${TS}"
cp -p general_config.json "general_config.json.deploy_m3_${TS}"
for f in $FRONT; do [ -f "frontend/$f" ] && cp -p "frontend/$f" "frontend/$f.before_m3_${TS}"; done
echo "$TS" > .deploy_m3_last          # rollback_m3.sh dùng mốc này

step "3. Giao diện + cờ"
mkdir -p frontend/css frontend/vendor
for f in $FRONT; do cp -p "$REL/frontend_dev/$f" "frontend/$f"; echo "  frontend/$f <- $REL/frontend_dev/$f"; done
if [ "${ENABLE_AUTH:-0}" = 1 ]; then
  $PY - <<'EOF'
import json
from json_store import atomic_write_json
p = "general_config.json"; c = json.load(open(p, encoding="utf-8"))
c.setdefault("memory", {})["enable_auth"] = True
c["memory"]["enable_memory"] = True
atomic_write_json(p, c)
print("  memory.enable_auth = true · memory.enable_memory = true")
EOF
fi

restart() {  # $1=cổng $2=file $3=log
  local PID
  PID=$(ss -ltnp | grep ":$1 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
  if [ -n "$PID" ]; then
    kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":$1 " || break; sleep 1; done
  fi
  nohup $PY "$2" > "$3" 2>&1 &
}
step "4. Restart 8018"
restart 8018 api8018.py api8018.log
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log; bash scripts/rollback_m3.sh"; exit 1; }
ME=$(curl -s -o /dev/null -w '%{http_code}' "$API/me")
if [ "${ENABLE_AUTH:-0}" = 1 ]; then
  [ "$ME" = 401 ] || { echo "Đăng nhập CHƯA bật (/me=$ME, mong đợi 401) -> xem api8018.log"; exit 1; }
  echo "Đăng nhập: BẬT (/me không token = 401)"
else
  [ "$ME" = 404 ] || { echo "Đăng nhập đang BẬT ngoài ý muốn (/me=$ME) -> kiểm tra general_config memory.enable_auth"; exit 1; }
  echo "Đăng nhập: TẮT (/me = 404) — /ask như bản G"
fi

step "5. Restart 8019"
restart 8019 admin_api.py admin_api.log
for i in $(seq 1 60); do curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && break; sleep 2; done
curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' \
  || { echo "8019 KHÔNG lên -> xem admin_api.log; bash scripts/rollback_m3.sh"; exit 1; }
echo "8019 đã chạy · /admin/memory/stats: $(curl -s -o /dev/null -w '%{http_code}' -H "X-API-Key: $TOKEN" "$ADM/admin/memory/stats")"
for f in chat.html admin.html chinh-sach-du-lieu.html vendor/purify-3.1.6.min.js; do
  echo "  $f: $(curl -s -o /dev/null -w '%{http_code}' "$ADM/$f")"; done

step "6. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Quản trị điều hành thông minh (E-SOM) điểm chuẩn 2026" \
         "Khởi nghiệp và phát triển kinh doanh (BBAE) điểm chuẩn 2025" \
         "So sánh điểm chuẩn phương thức Chuẩn năm 2024 của Kế toán, Kiểm toán, Marketing và Luật" \
         "Email của thầy Phạm Thảo" "Điểm chuẩn CNTT 2025" "học phí k68"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:300]); print('meta.source =', m.get('source'), '| ms =', int(m.get('response_time_ms') or 0))"
done

step "7. Kiểm tra sẵn sàng 2 bảng đang chạy (chỉ đọc)"
$PY - <<'EOF'
import json, os, urllib.request
from dotenv import load_dotenv
load_dotenv(".env")
reg = json.load(open("registry.json", encoding="utf-8"))
for t, cfg in reg.items():
    r = urllib.request.Request("http://127.0.0.1:8018/admin/readiness-check", method="POST",
        data=json.dumps({"table": t, "cfg": cfg, "csv_path": cfg["path"], "sample_n": 15}).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": os.getenv("API_AUTH_TOKEN", "")})
    j = json.loads(urllib.request.urlopen(r, timeout=900).read())
    print(f"  {t}: {j.get('score')} ({j.get('passed')}/{j.get('total')}) pass={j.get('pass')}")
EOF

step "8. verify_all.sh"
bash verify_all.sh || true
echo
echo "XONG. Mong đợi: E-SOM 2026 = 25.8 · BBAE 2025 = 24.92 · so sánh 4 ngành · email: thaop@neu.edu.vn ·"
echo "CNTT 2025: meta.source = approved · k68: 880.000 đồng/tín chỉ · readiness 2 bảng pass=True · verify_all 0 FAIL."
if [ "${ENABLE_AUTH:-0}" = 1 ]; then
  echo
  echo "ĐĂNG NHẬP ĐÃ BẬT. Tạo tài khoản quản trị trên PRODUCTION (mật khẩu nhập từ bàn phím, không hiện):"
  echo "  MEMORY_DATA_DIR=\$PWD/data/memory_prod .venv/bin/python scripts/mem_create_test_user.py --email <email> --name \"<Tên>\""
  echo "  MEMORY_DATA_DIR=\$PWD/data/memory_prod .venv/bin/python scripts/mem_set_role.py --email <email> --role admin"
fi
echo "Có lỗi: tab Cấu hình memory.enable_auth=false (tắt đăng nhập) hoặc bash scripts/rollback_m3.sh"
