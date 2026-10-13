#!/usr/bin/env bash
# ============================================================================
# [Đợt L0b] Đưa lên PRODUCTION: sửa câu học phí / câu dạng bảng (P1 router→RAG khi bảng thiếu cột,
# P2 nhãn văn bản·mục trong ngữ cảnh, P3 lấy cả bảng + chú thích, P4 mẫu viết tắt k68→khóa 68).
# NGƯỜI DÙNG tự chạy. Bao gồm luôn L0 nếu chưa deploy L0 (code L0b = L0 + L0b).
#
#   DRY_RUN=1 bash scripts/deploy_l0b.sh   # chỉ kiểm tra, KHÔNG đổi gì
#   bash scripts/deploy_l0b.sh             # chạy thật: restart 8018 VÀ 8019
#
# Restart 8019 vì admin_api.py + approved_answers.py đổi (khóa K2 lúc duyệt dùng chung mẫu k68→khóa 68 với /ask).
# Cấu hình: general_config.json đã có khóa "rag" + "abbreviation_patterns" (code cũ bỏ qua 2 khóa này).
# Tắt nhanh từng phần KHÔNG cần rollback: tab Cấu hình → "rag": enable_router_column_fallback /
# enable_section_labels / enable_table_expansion / enable_abbreviation_patterns = false → Lưu → Áp dụng.
# Rollback toàn bộ L0b (về code L0): bash scripts/rollback_l0b.sh
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
REL=release_l0b
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
[ -f "$REL/MANIFEST.sha256" ] || { echo "THIẾU $REL/MANIFEST.sha256 -> dừng"; exit 1; }
FILES=$(awk '{print $2}' "$REL/MANIFEST.sha256")
BAD=""
for f in $FILES; do cmp -s "$REL/$f" "$f" || BAD="$BAD $f"; done
if [ -n "$BAD" ]; then
  if [ "${L0B_FROM_RELEASE:-0}" = 1 ]; then
    for f in $BAD; do cp -p "$f" "$f.wip_${TS}"; cp -p "$REL/$f" "$f"; echo "  $f <- $REL (bản đang sửa: $f.wip_${TS})"; done
  else
    echo "Code trên đĩa KHÁC bản L0b đã kiểm thử:$BAD"
    echo "(Claude đang sửa tiếp). Chạy lại: L0B_FROM_RELEASE=1 bash scripts/deploy_l0b.sh"; exit 1
  fi
fi
echo "Code = bản L0b đã kiểm thử ($REL/MANIFEST.sha256)"
for f in api8018.py.before_l0b patterns.py.before_l0b approved_answers.py.before_l0b admin_api.py.before_l0b; do
  [ -f "$f" ] || { echo "THIẾU bản sao lưu $f -> dừng"; exit 1; }
done
$PY -c "import langchain_openai" 2>/dev/null || { echo "THIẾU langchain-openai: .venv/bin/python -m pip install langchain-openai==1.6.2 langchain-core==1.6.2"; exit 1; }
$PY -m py_compile llm_factory.py api8018.py patterns.py approved_answers.py admin_api.py conflict_detection.py pipeline_pdf.py
echo "Biên dịch OK"
$PY - <<'EOF'
import json, re
from dotenv import dotenv_values
v = dotenv_values(".env")
miss = [k for k in ("LLM_SECKEY", "OLLAMA_EMBED_SECKEY") if not (v.get(k) or "").strip()]
if miss:
    raise SystemExit(f"THIẾU trong .env: {', '.join(miss)}")
cfg = json.load(open("general_config.json", encoding="utf-8"))
rag = cfg.get("rag") or {}
print("general_config rag:", {k: rag.get(k) for k in ("enable_abbreviation_patterns", "enable_router_column_fallback",
                                                      "enable_section_labels", "enable_table_expansion")})
for p in cfg.get("abbreviation_patterns") or []:
    re.compile(p["pattern"])
print("abbreviation_patterns:", len(cfg.get("abbreviation_patterns") or []), "mẫu, biên dịch OK")
EOF
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_l0b_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_l0b_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_l0b_unit_${TS}.log"
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Snapshot dữ liệu"
curl -s -X POST -H "X-API-Key: $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"label\":\"before_l0b_${TS}\"}" "$ADM/admin/snapshot" | head -c 300; echo

step "2. Sao lưu log + cấu hình"
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_l0b_${TS}"
[ -f admin_api.log ] && cp -p admin_api.log "admin_api.log.before_l0b_${TS}"
cp -p general_config.json "general_config.json.deploy_l0b_${TS}"

restart() {  # $1=cổng $2=file $3=log
  local PID
  PID=$(ss -ltnp | grep ":$1 " | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
  if [ -n "$PID" ]; then
    kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ":$1 " || break; sleep 1; done
  fi
  nohup $PY "$2" > "$3" 2>&1 &
}
step "3. Restart 8018"
restart 8018 api8018.py api8018.log
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log; bash scripts/rollback_l0b.sh"; exit 1; }
grep -a "\[L0\]" api8018.log | tail -1

step "4. Restart 8019"
restart 8019 admin_api.py admin_api.log
for i in $(seq 1 60); do curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' && break; sleep 2; done
curl -s --max-time 2 -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs" | grep -q '"ok"' \
  || { echo "8019 KHÔNG lên -> xem admin_api.log; bash scripts/rollback_l0b.sh"; exit 1; }
echo "8019 đã chạy"

step "5. Hỏi thử (eval:true)"
for q in "Điểm chuẩn CNTT 2025" "học phí k68" "học phí khóa 65" "Chương trình nào có học phí cao nhất?" \
         "Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:500]); print('meta.source =', m.get('source'), '| ms =', int(m.get('response_time_ms') or 0))"
done

step "6. verify_all.sh"
bash verify_all.sh || true
echo
echo "XONG. Mong đợi: (1) meta.source = approved; (2) 880.000 đồng/tín chỉ (khóa 68); (3) 770.000 đồng/tín chỉ là hệ"
echo "đại trà, CLC/POHE 55 triệu, KHÔNG gán 770.000 cho CLC; (4) Tiên tiến/BA 71 triệu; (5) 'khiển trách'."
echo "Có lỗi: tắt cờ trong tab Cấu hình (khóa rag) hoặc bash scripts/rollback_l0b.sh"
