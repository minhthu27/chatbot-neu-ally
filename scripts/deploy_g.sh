#!/usr/bin/env bash
# ============================================================================
# [Đợt G] Đưa lên PRODUCTION (8018 + 8019): M1 (code nhớ ngữ cảnh — cờ TẮT mặc định) + G1 (trả lời 1 người theo
# registry, LLM khoanh vùng) + G2 (kiểm tra sẵn sàng khi đưa bảng vào, chặn Áp dụng < 95%) + G2b (nhận diện tên ngành
# có dấu câu/bí danh, khoảng năm, lọc phương thức, chặn nhầm "Thương mại", agent không lộ log) + G2c (so sánh N ngành
# bằng code) + giao diện (frontend_dev -> frontend: nút "Kiểm tra sẵn sàng", chat không gửi khóa admin, dòng 🔎).
# NGƯỜI DÙNG tự chạy.
#
#   DRY_RUN=1 bash scripts/deploy_g.sh            # chỉ kiểm tra, KHÔNG đổi gì
#   bash scripts/deploy_g.sh                      # chạy thật: registry + giao diện + restart 8018 VÀ 8019
#   ENABLE_MEMORY=1 bash scripts/deploy_g.sh      # như trên + BẬT nhớ ngữ cảnh (memory.enable_memory=true)
#   G_FROM_RELEASE=1 bash scripts/deploy_g.sh     # code trên đĩa đã bị sửa tiếp -> lấy lại đúng bản đã kiểm thử
#
# Thay đổi DỮ LIỆU: registry.json được THÊM các khóa đã kiểm thử từ registry staging (giangvien: quy tắc trả lời G1,
# column_synonyms, nhãn degree_year/academic_title_year, table_kind; nganh: table_kind, year_column). Không đổi khóa khác.
# Tắt nhanh từng phần KHÔNG cần rollback (tab Cấu hình -> Lưu -> Áp dụng):
#   single_person.enable_scoped_llm=false · table_readiness.enabled=false · matcher.auto_aliases=false · memory.enable_memory=false
# Rollback toàn bộ (về L0b): bash scripts/rollback_g.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
REL=release_g
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa sau khi chốt -> dừng"; exit 1; }
BAD=""
for f in $FILES; do cmp -s "$REL/$f" "$f" || BAD="$BAD $f"; done
if [ -n "$BAD" ]; then
  if [ "${G_FROM_RELEASE:-0}" = 1 ]; then
    for f in $BAD; do [ -f "$f" ] && cp -p "$f" "$f.wip_${TS}"; mkdir -p "$(dirname "$f")"; cp -p "$REL/$f" "$f"
                      echo "  $f <- $REL (bản đang sửa: $f.wip_${TS})"; done
  else
    echo "Code trên đĩa KHÁC bản G đã kiểm thử:$BAD"
    echo "Chạy lại: G_FROM_RELEASE=1 bash scripts/deploy_g.sh"; exit 1
  fi
fi
echo "Code = bản G đã kiểm thử ($REL/MANIFEST.sha256, $(echo $FILES | wc -w) file)"
[ -f release_l0b/MANIFEST.sha256 ] || { echo "THIẾU release_l0b (cần cho rollback) -> dừng"; exit 1; }
$PY -m py_compile $(echo "$FILES" | grep '\.py$')
echo "Biên dịch OK"
$PY - <<'EOF'
import json
from dotenv import dotenv_values
v = dotenv_values(".env")
miss = [k for k in ("LLM_SECKEY", "OLLAMA_EMBED_SECKEY", "API_AUTH_TOKEN") if not (v.get(k) or "").strip()]
if miss:
    raise SystemExit(f"THIẾU trong .env: {', '.join(miss)}")
cfg = json.load(open("general_config.json", encoding="utf-8"))
print("general_config:", {"memory.enable_memory": (cfg.get("memory") or {}).get("enable_memory"),
                          "single_person.enable_scoped_llm": (cfg.get("single_person") or {}).get("enable_scoped_llm"),
                          "table_readiness": cfg.get("table_readiness"),
                          "matcher.table_ops_stopwords": len((cfg.get("matcher") or {}).get("table_ops_stopwords") or [])})
for k in ("memory", "single_person", "table_readiness", "matcher"):
    if k not in cfg:
        raise SystemExit(f"general_config.json THIẾU khóa '{k}' -> dừng")
EOF
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_g_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_g_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_g_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
# Xem trước thay đổi registry (không ghi)
G_APPLY=0 $PY scripts/deploy_g_registry.py
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Snapshot dữ liệu"
curl -s -X POST -H "X-API-Key: $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"label\":\"before_g_${TS}\"}" "$ADM/admin/snapshot" | head -c 300; echo

step "2. Sao lưu (log, cấu hình, registry, giao diện)"
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_g_${TS}"
[ -f admin_api.log ] && cp -p admin_api.log "admin_api.log.before_g_${TS}"
cp -p general_config.json "general_config.json.deploy_g_${TS}"
cp -p registry.json "registry.json.before_g_${TS}"
for f in admin.html chat.html; do cp -p "frontend/$f" "frontend/$f.before_g_${TS}"; done
echo "$TS" > .deploy_g_last          # rollback_g.sh dùng mốc này

step "3. Registry + giao diện + cờ"
G_APPLY=1 $PY scripts/deploy_g_registry.py
for f in admin.html chat.html; do cp -p "$REL/frontend_dev/$f" "frontend/$f"; echo "  frontend/$f <- $REL/frontend_dev/$f"; done
if [ "${ENABLE_MEMORY:-0}" = 1 ]; then
  $PY - <<'EOF'
import json
p = "general_config.json"; c = json.load(open(p, encoding="utf-8"))
c.setdefault("memory", {})["enable_memory"] = True
json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("  memory.enable_memory = true")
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
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log; bash scripts/rollback_g.sh"; exit 1; }
grep -a "\[L0\]" api8018.log | tail -1

step "5. Restart 8019"
restart 8019 admin_api.py admin_api.log
for i in $(seq 1 60); do curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && break; sleep 2; done
curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' \
  || { echo "8019 KHÔNG lên -> xem admin_api.log; bash scripts/rollback_g.sh"; exit 1; }
echo "8019 đã chạy"

step "6. Hỏi thử (eval:true — không ghi FAQ)"
for q in "Quản trị điều hành thông minh (E-SOM) điểm chuẩn 2026" \
         "Định phí Bảo hiểm & Quản trị rủi ro (Actuary) EP02 điểm chuẩn 2025" \
         "Khởi nghiệp và phát triển kinh doanh (BBAE) điểm chuẩn 2025" \
         "Điểm chuẩn phương thức Chuẩn của ngành Luật từ năm 2021 đến năm 2024" \
         "So sánh điểm chuẩn phương thức Chuẩn năm 2024 của Kế toán, Kiểm toán, Marketing và Luật" \
         "So sánh điểm chuẩn năm 2025 của ngành Thương mại điện tử và Quản lý công" \
         "thầy Phạm Thảo bao nhiêu tuổi" "Email của thầy Phạm Thảo" \
         "Điểm chuẩn CNTT 2025" "học phí k68"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:400]); print('meta.source =', m.get('source'), '| ms =', int(m.get('response_time_ms') or 0))"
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
echo "XONG. Mong đợi: E-SOM 2026 = 25.8 · Actuary = 25.5 (KHÔNG ra Bảo hiểm) · BBAE 2025 = 24.92 · Luật 2021–2024 đủ 4 năm, chỉ Chuẩn ·"
echo "so sánh 4 ngành (Kế toán mã 7340301/TT1 tách riêng) · Thương mại điện tử KHÔNG bị từ chối · tuổi: nói chưa có thông tin ·"
echo "email: thaop@neu.edu.vn · CNTT 2025: meta.source = approved · k68: 880.000 đồng/tín chỉ · readiness 2 bảng pass=True."
echo "Trên trang admin: sửa metadata bảng phải bấm '🔎 Kiểm tra sẵn sàng' (ĐẠT) mới Lưu/Áp dụng được."
echo "Có lỗi: tắt cờ trong tab Cấu hình hoặc bash scripts/rollback_g.sh"
