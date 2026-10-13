#!/usr/bin/env bash
# ============================================================================
# [Đợt L0 — L0-MODEL-SWITCH 07/10] Đưa lên PRODUCTION 8018: chuyển LLM chat từ Ollama
# qwen2.5:14b-instruct-ctx16k (ĐÃ MẤT trên 10.2.13.58 từ 06/10) sang vLLM qwen3.5-35b-a3b-int4.
# Embedding giữ Ollama qwen3-embedding:8b-ctx16k (khóa riêng). NGƯỜI DÙNG tự chạy.
#
#   DRY_RUN=1 bash scripts/deploy_l0.sh   # chỉ kiểm tra điều kiện + gọi thử vLLM/embedding, KHÔNG đổi gì
#   bash scripts/deploy_l0.sh             # chạy thật
#
# TRƯỚC KHI CHẠY: tự thêm vào .env (xem docs/MEM_doi_model_LLM.md mục 3):
#   LLM_SECKEY=<khóa vLLM>   OLLAMA_EMBED_SECKEY=<khóa embedding>
#   (LLM_BACKEND mặc định vllm; KHÔNG cần sửa CHAT_MODEL/AGENT_MODEL cũ — vLLM dùng LLM_CHAT_MODEL.)
# Code (llm_factory.py, api8018.py, conflict_detection.py, pipeline_pdf.py) đã nằm trên đĩa.
# 8019 KHÔNG restart: admin_api.py không đổi; conflict_detection/pipeline_pdf chạy bằng subprocess,
# tự load_dotenv() nên nhận biến MỚI trong .env (LLM_SECKEY…) mà không cần restart 8019.
# Rollback: scripts/rollback_l0.sh (đọc kỹ cảnh báo trong đó) — hoặc tắt nhanh: LLM_BACKEND=ollama.
# ============================================================================
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d "\"'")
API=http://127.0.0.1:8018
ADM=http://127.0.0.1:8019
step(){ echo; echo "=== $* ==="; }

step "0. Kiểm tra trước"
# [L0] Code trên đĩa PHẢI đúng bản L0 đã kiểm thử (release_l0/MANIFEST.sha256). Claude làm tiếp L0b trên
# chính các file này; nếu đã bị sửa, chạy lại với L0_FROM_RELEASE=1: script sao lưu bản đang sửa thành
# *.l0b_wip_<ts> rồi chép bản L0 từ release_l0/ vào chỗ (công việc L0b không mất, báo Claude để khôi phục).
if ! (cd release_l0 && sha256sum --quiet -c <(grep -v general_config.json MANIFEST.sha256) --status 2>/dev/null \
      && for f in $(grep -v general_config.json MANIFEST.sha256 | awk '{print $2}'); do cmp -s "$f" "../$f" || exit 1; done); then
  if [ "${L0_FROM_RELEASE:-0}" = 1 ]; then
    for f in $(grep -v general_config.json release_l0/MANIFEST.sha256 | awk '{print $2}'); do
      cmp -s "release_l0/$f" "$f" || { cp -p "$f" "$f.l0b_wip_${TS}"; cp -p "release_l0/$f" "$f"; echo "  $f <- release_l0 (bản đang sửa: $f.l0b_wip_${TS})"; }
    done
  else
    echo "Code trên đĩa KHÁC bản L0 đã kiểm thử (Claude đang làm L0b). Chạy lại: L0_FROM_RELEASE=1 bash scripts/deploy_l0.sh"
    exit 1
  fi
fi
echo "Code = bản L0 đã kiểm thử (release_l0/MANIFEST.sha256)"
for f in llm_factory.py api8018.py conflict_detection.py pipeline_pdf.py \
         api8018.py.before_l0 conflict_detection.py.before_l0 pipeline_pdf.py.before_l0; do
  [ -f "$f" ] || { echo "THIẾU $f -> dừng"; exit 1; }
done
$PY -c "import langchain_openai" 2>/dev/null || { echo "THIẾU gói langchain-openai trong .venv -> .venv/bin/python -m pip install langchain-openai==1.6.2 langchain-core==1.6.2"; exit 1; }
$PY -m py_compile llm_factory.py api8018.py conflict_detection.py pipeline_pdf.py
echo "Biên dịch OK"
# Khóa phải có trong .env (KHÔNG in giá trị)
$PY - <<'EOF'
from dotenv import dotenv_values
v = dotenv_values(".env")
miss = [k for k in ("LLM_SECKEY", "OLLAMA_EMBED_SECKEY") if not (v.get(k) or "").strip()]
if miss:
    raise SystemExit(f"THIẾU trong .env: {', '.join(miss)} -> thêm theo docs/MEM_doi_model_LLM.md rồi chạy lại")
b = (v.get("LLM_BACKEND") or "vllm").strip().lower()
print(f".env: LLM_SECKEY, OLLAMA_EMBED_SECKEY có; LLM_BACKEND={b}")
if b != "vllm":
    raise SystemExit("LLM_BACKEND trong .env không phải vllm -> sửa (hoặc xóa dòng đó) rồi chạy lại")
EOF
PATH=.venv/bin:$PATH bash tests/run_all.sh > "deploy_l0_unit_${TS}.log" 2>&1 \
  || { echo "UNIT TEST HỎNG — xem deploy_l0_unit_${TS}.log -> dừng"; exit 1; }
grep -E "^Ran " "deploy_l0_unit_${TS}.log"
# Gọi thử vLLM + embedding bằng khóa trong .env (không in khóa)
$PY - <<'EOF'
import os, time
from dotenv import load_dotenv
load_dotenv(".env")
import llm_factory as lf
print("  ", lf.describe())
t = time.time(); r = lf.make_chat("synth").invoke("Trả lời đúng 1 từ: Thủ đô Việt Nam?").content
print(f"   vLLM: {time.time()-t:.2f}s -> {r[:40]!r}")
from langchain_ollama import OllamaEmbeddings
e = OllamaEmbeddings(base_url=os.getenv("OLLAMA_SERVER", "http://10.2.13.58:8037/ollama"),
                     model=os.getenv("EMBED_MODEL", "qwen3-embedding:8b-ctx16k"),
                     client_kwargs={"headers": {"x-ollama-seckey": os.environ["OLLAMA_EMBED_SECKEY"]}})
t = time.time(); v = e.embed_query("điểm chuẩn")
print(f"   embedding: dim={len(v)} {time.time()-t:.2f}s")
EOF
JOBS=$(curl -s -H "X-API-Key: $TOKEN" "$ADM/admin/active-jobs")
echo "active-jobs: $JOBS"
echo "$JOBS" | $PY -c "import json,sys; j=json.load(sys.stdin); sys.exit(1 if j.get('jobs') else 0)" \
  || { echo "Admin đang có job chạy -> chờ xong rồi chạy lại"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo; echo "DRY_RUN: điều kiện đạt, KHÔNG đổi gì."; exit 0; }

step "1. Snapshot dữ liệu"
curl -s -X POST -H "X-API-Key: $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"label\":\"before_l0_${TS}\"}" "$ADM/admin/snapshot" | head -c 300; echo

step "2. Sao lưu log (code đã có *.before_l0)"
[ -f api8018.log ] && cp -p api8018.log "api8018.log.before_l0_${TS}"

step "3. Restart 8018"
PID=$(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2 || true)
if [ -n "$PID" ]; then
  kill "$PID"; for i in $(seq 1 20); do ss -ltn | grep -q ':8018 ' || break; sleep 1; done
fi
nohup $PY api8018.py > api8018.log 2>&1 &
for i in $(seq 1 90); do curl -s --max-time 2 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 2 "$API/metadata" | grep -q active || { echo "8018 KHÔNG lên -> xem api8018.log; tắt nhanh: LLM_BACKEND=ollama hoặc scripts/rollback_l0.sh"; exit 1; }
echo "8018 đã chạy (PID $(ss -ltnp | grep ':8018 ' | grep -o 'pid=[0-9]*' | cut -d= -f2))"
grep -a "\[L0\]" api8018.log | tail -1

step "4. Hỏi thử 5 câu (eval:true)"
for q in "Điểm chuẩn CNTT 2025" \
         "Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?" \
         "So sánh điểm chuẩn ngành Ngôn ngữ Anh giữa năm 2019 và 2020 năm nào cao hơn?" \
         "Ngành nào có điểm chuẩn cao nhất năm 2025?" \
         "Thầy Nguyễn Trung Tuấn dạy môn gì?"; do
  echo "--- $q"
  curl -s -m 120 -X POST "$API/ask" -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"$q\",\"eval\":true}" \
    | $PY -c "import json,sys; d=json.load(sys.stdin); m=d.get('meta') or {}; print((d.get('content_markdown') or d.get('error',''))[:400]); print('meta.source =', m.get('source'), '| model =', m.get('model'), '| ms =', int(m.get('response_time_ms') or 0))"
done

step "5. verify_all.sh"
bash verify_all.sh || true
echo
echo "XONG. Mong đợi: câu 1 meta.source = approved (K2, 0 LLM); câu 2 có 'khiển trách' (Điều 5 QĐ 110);"
echo "câu 3 '2020 (35.6) cao hơn 2019 (33.65)'; câu 4 'Thương mại điện tử — 28.83'; model = qwen3.5-35b-a3b-int4."
echo "Có lỗi: tắt nhanh LLM_BACKEND=ollama (chỉ có ích nếu Ollama có lại qwen2.5) hoặc bash scripts/rollback_l0.sh"
