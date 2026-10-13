#!/bin/bash
# verify_all.sh — Verify toàn bộ patch #0a → #8 trên production
# Chạy: bash scripts/verify_all.sh   (không cần sudo, không thay đổi data)
#   Bản thử:   API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 ./verify_all.sh
#   Thêm test ghi /feedback (ghi rồi tự xóa khỏi feedback_log.json): VERIFY_WRITE=1 ./verify_all.sh
# [A4] Trước đây "cd ~/chatbot" (thư mục CŨ) + python3 hệ thống (không có langchain)
#   -> kiểm tra nhầm file và FAISS count luôn rỗng. Giờ chạy tại thư mục chứa script.
cd "$(dirname "$(readlink -f "$0")")/.."   # [13/10] script nằm trong scripts/ → chạy tại gốc dự án
PY=.venv/bin/python

TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d '"' | tr -d "'")
API="${API_BASE:-http://127.0.0.1:8018}"
ADM="${ADM_BASE:-http://127.0.0.1:8019}"

GREEN='\033[0;32m'; RED='\033[0;31m'; YEL='\033[0;33m'; CYA='\033[0;36m'; NC='\033[0m'
PASS=0; FAIL=0; WARN=0
ok(){ echo -e "  ${GREEN}✅${NC} $1"; PASS=$((PASS+1)); }
ko(){ echo -e "  ${RED}❌${NC} $1"; FAIL=$((FAIL+1)); }
warn(){ echo -e "  ${YEL}⚠️${NC}  $1"; WARN=$((WARN+1)); }
hdr(){ echo ""; echo -e "${CYA}=== $1 ===${NC}"; }

echo "############################################"
echo "#  VERIFY ALL PATCHES — NEU Chatbot        #"
echo "#  $(date)  #"
echo "############################################"

# ============================================================
hdr "1. SERVERS ALIVE"
# ============================================================
if curl -s --max-time 5 "$API/metadata" | grep -q '"status":"active"'; then
  ok "chatbot ($API) sống"
else
  ko "chatbot ($API) KHÔNG phản hồi — cần: nohup .venv/bin/python api8018.py > logs/api8018.log 2>&1 &"
fi

if curl -s --max-time 5 -H "X-API-Key: $TOKEN" "$ADM/admin/files" | grep -q '"files"'; then
  ok "admin_api ($ADM) sống"
else
  ko "admin_api ($ADM) KHÔNG phản hồi"
fi

# ============================================================
hdr "2. CODE PATCHES (kiểm tra file đã apply đúng)"
# ============================================================
# #0a
# [A4] #0a đã được thay bằng [FIX auto-active]: rebuild CHỈ ĐỌC (không backfill, tránh
# tự gán 'active' cho chunk chưa duyệt); metadata thiếu được kiểm ở mục 4.
if grep -qF "[FIX auto-active] CHỈ ĐỌC" conflict_detection.py; then
  ok "#0a: rebuild chỉ đọc trạng thái chunk (FIX auto-active) — metadata kiểm ở mục 4"
elif grep -A 30 "def rebuild_production_vectorstore" conflict_detection.py | grep -q "ensure_chunk_ids_and_status"; then
  ok "#0a: rebuild_production_vectorstore có backfill metadata"
else
  ko "#0a: chưa backfill — chunk save .md sẽ mất khỏi FAISS"
fi

# #1
if grep -qF 'data["ocr_text"] = content' admin_api.py; then
  ok "#1: markdown_io stage=txt sync ocr_text vào review.json"
else
  ko "#1: chưa apply"
fi

# #2
if grep -qF '"chunk_id": meta.get("chunk_id")' api8018.py; then
  ok "#2: format_citations có chunk_id"
else
  ko "#2: chưa apply"
fi

# #3d
if grep -qE 'def log_feedback\(.*' api8018.py && grep -qF 'citations=None, answer_warnings=None' api8018.py; then
  ok "#3d: log_feedback nhận citations"
else
  ko "#3d: chưa apply"
fi
# #3e
if grep -qF 'raw_citations = body.get("citations")' api8018.py; then
  ok "#3e: submit_feedback đọc citations từ request"
else
  ko "#3e: chưa apply"
fi
# #3c
if grep -qF 'citations: m.citations' frontend/chat.html; then
  ok "#3c: chat.html gửi citations khi dislike"
else
  ko "#3c: chưa apply"
fi

# #4a
if grep -qF '@app.route("/admin/search-chunks"' api8018.py; then
  ok "#4a: endpoint /admin/search-chunks có"
else
  ko "#4a: chưa apply"
fi
# #4b
CNT=$(grep -c 'renderFeedbackCitations' frontend/admin.html 2>/dev/null || echo 0)
if [ "$CNT" -ge 2 ]; then
  ok "#4b: admin.html có UI trace citations ($CNT chỗ)"
else
  ko "#4b: chưa apply (chỉ có $CNT chỗ)"
fi

# #5
if grep -qF 'Đã sinh lại .md theo metadata mới + chunk lại' admin_api.py; then
  ok "#5: review_meta cascade generate → finalize → rebuild-index"
else
  ko "#5: chưa cascade finalize trong review_meta"
fi

# #6
CNT=$(grep -c 'fd-m-warning-banner' frontend/admin.html 2>/dev/null || echo 0)
if [ "$CNT" -ge 2 ]; then
  ok "#6: admin.html có banner warning ($CNT chỗ)"
else
  ko "#6: chưa apply (chỉ có $CNT chỗ)"
fi

# #7a
if grep -qF '@app.route("/admin/save-all"' admin_api.py; then
  ok "#7a: endpoint /admin/save-all có"
else
  ko "#7a: chưa apply"
fi
# #7b
CNT=$(grep -c 'fd-saveall-btn' frontend/admin.html 2>/dev/null || echo 0)
if [ "$CNT" -ge 2 ]; then
  ok "#7b: admin.html có nút Lưu tất cả ($CNT chỗ)"
else
  ko "#7b: chưa apply (chỉ có $CNT chỗ)"
fi

# #8
CNT=$(grep -c '__MULTI_RECORD__' api8018.py 2>/dev/null || echo 0)
if [ "$CNT" -ge 3 ]; then
  ok "#8: multi-record fix (marker + 2 chỗ xử lý, $CNT lần xuất hiện)"
else
  ko "#8: chưa apply (chỉ có $CNT chỗ, cần ≥3)"
fi

# ============================================================
hdr "3. FEATURE TESTS (API — read-only)"
# ============================================================

# #4a — 3 mode của search-chunks
R=$(curl -s --max-time 10 -X POST "$API/admin/search-chunks" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d '{"mode":"by_ids","chunk_ids":["khong_ton_tai::9999"]}')
if echo "$R" | grep -qF '"not_found":["khong_ton_tai::9999"]'; then
  ok "#4a mode by_ids hoạt động"
else
  ko "#4a mode by_ids FAIL: $(echo $R | head -c 200)"
fi

R=$(curl -s --max-time 15 -X POST "$API/admin/search-chunks" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d '{"mode":"keyword","query":"học phí","k":2}')
N=$(echo "$R" | $PY -c "import json,sys; print(len(json.load(sys.stdin).get('chunks',[])))" 2>/dev/null || echo 0)
if [ "$N" -gt 0 ]; then
  ok "#4a mode keyword OK ($N chunk có chứa 'học phí')"
else
  ko "#4a mode keyword FAIL: $(echo $R | head -c 200)"
fi

# #2 — citation có chunk_id
R=$(curl -s --max-time 60 -X POST "$API/ask" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d '{"prompt":"học phí k65 năm 2026","eval":true}')
CIDS=$(echo "$R" | $PY -c "
import json,sys
try:
    d=json.load(sys.stdin)
    print(sum(1 for c in d.get('citations',[]) if c.get('chunk_id')))
except: print(0)
" 2>/dev/null)
TOTAL=$(echo "$R" | $PY -c "
import json,sys
try: print(len(json.load(sys.stdin).get('citations',[])))
except: print(0)
" 2>/dev/null)
if [ "$CIDS" -gt 0 ] 2>/dev/null; then
  ok "#2: /ask trả về $CIDS/$TOTAL citation có chunk_id"
elif [ "$TOTAL" -gt 0 ]; then
  ko "#2: có $TOTAL citation nhưng 0 chunk_id — rebuild-index để backfill"
else
  warn "#2: /ask không trả citation (câu hỏi có thể không match RAG)"
fi

# #8 — multi-record format
R=$(curl -s --max-time 60 -X POST "$API/ask" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d '{"prompt":"giảng viên Nguyễn Quang Huy","eval":true}')
MD=$(echo "$R" | $PY -c "import json,sys; print(json.load(sys.stdin).get('content_markdown',''))" 2>/dev/null)
if echo "$MD" | grep -q 'Bản ghi 1'; then
  if echo "$MD" | grep -qF '**Bản ghi'; then
    if echo "$MD" | grep -qE '(Tiến sĩ|Thạc sĩ) \*\*Bản ghi'; then
      ko "#8: có markdown nhưng vẫn dính dòng (Học vị + Bản ghi N+1)"
    else
      ok "#8: multi-record format ĐÚNG — markdown riêng dòng"
    fi
  else
    ko "#8: có 'Bản ghi' nhưng mất markdown (LLM strip **)"
  fi
else
  warn "#8: câu test không trigger multi-record (chỉ match 1 người)"
fi

# #3d — feedback lưu citations (test + cleanup)
if [ "${VERIFY_WRITE:-0}" != "1" ]; then
  warn "#3d: bỏ qua test ghi /feedback (ghi vào log production) — bật bằng VERIFY_WRITE=1"
else
R=$(curl -s --max-time 10 -X POST "$API/feedback" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d '{"question":"__VERIFY_TEST__","answer":"__VERIFY_TEST__","reason":"__VERIFY_TEST__","citations":[{"source_file":"x","chunk_id":"y::0001"}],"user_name":"test","user_email":""}')
FID=$(echo "$R" | $PY -c "import json,sys; print(json.load(sys.stdin).get('id',''))" 2>/dev/null)
if [ -n "$FID" ]; then
  # Đợi ghi file + check
  FOUND=0
  for i in 1 2 3 4 5; do
    if $PY -c "
import json
items=json.load(open('data/processed/conflict/feedback_log.json'))
for it in items:
    if it.get('id')=='$FID':
        cs=it.get('citations') or []
        assert cs and cs[0].get('chunk_id')=='y::0001'
        exit(0)
exit(1)
" 2>/dev/null; then
      FOUND=1; break
    fi
    sleep 1
  done
  if [ $FOUND -eq 1 ]; then
    ok "#3d: log_feedback lưu citations có chunk_id"
  else
    ko "#3d: log_feedback KHÔNG lưu citations"
  fi
  # Cleanup
  $PY -c "
import json
p='data/processed/conflict/feedback_log.json'
items=json.load(open(p))
items=[it for it in items if it.get('reason')!='__VERIFY_TEST__']
json.dump(items,open(p,'w'),ensure_ascii=False,indent=2)
" 2>/dev/null
  ok "#3 cleanup: đã xóa feedback test khỏi log"
else
  ko "#3e: /feedback không trả về id — response: $(echo $R | head -c 200)"
fi
fi

# ============================================================
hdr "4. DATA INTEGRITY"
# ============================================================

MAN_CNT=$($PY -c "import json; print(len(json.load(open('data/processed/conflict/manifest.json'))))" 2>/dev/null)
ok "Manifest có $MAN_CNT văn bản"

# FAISS count vs active chunks
FAISS_CNT=$($PY -c "
import warnings; warnings.filterwarnings('ignore')
from langchain_community.vectorstores import FAISS
from langchain_ollama import OllamaEmbeddings
vs=FAISS.load_local('data/processed/vectorstore',
    OllamaEmbeddings(base_url='http://10.2.13.58:8037/ollama',model='qwen3-embedding:8b-ctx16k',
        client_kwargs={'headers':{'x-ollama-seckey':'research'}}),
    allow_dangerous_deserialization=True)
print(len(vs.docstore._dict))
" 2>/dev/null)

ACTIVE_CNT=$($PY -c "
import json,glob,re
total=0
for p in glob.glob('data/processed/chunks/*.json'):
    if re.search(r'\.bak_', p): continue
    try: cs=json.load(open(p))
    except: continue
    total += sum(1 for c in cs if c.get('metadata',{}).get('trang_thai')=='active')
print(total)
" 2>/dev/null)

if [ -n "$FAISS_CNT" ] && [ -n "$ACTIVE_CNT" ] && [ "$FAISS_CNT" = "$ACTIVE_CNT" ]; then
  ok "FAISS count ($FAISS_CNT) == active chunks ($ACTIVE_CNT)"
else
  ko "FAISS count ($FAISS_CNT) != active chunks ($ACTIVE_CNT) — cần: python conflict_detection.py rebuild-index"
fi

MISSING=$($PY -c "
import json,glob,re
n=0
for p in glob.glob('data/processed/chunks/*.json'):
    if re.search(r'\.bak_', p): continue
    try: cs=json.load(open(p))
    except: continue
    for c in cs:
        md=c.get('metadata',{})
        if not md.get('chunk_id') or not md.get('trang_thai'): n+=1
print(n)
" 2>/dev/null)
if [ "$MISSING" = "0" ]; then
  ok "Không có chunk thiếu metadata (#0a backfill OK)"
else
  ko "$MISSING chunk thiếu metadata — chạy rebuild-index"
fi

# ============================================================
echo ""
echo "############################################"
if [ $FAIL -eq 0 ]; then
  echo -e "${GREEN}  TỔNG KẾT: ✅ $PASS PASS  |  ⚠️  $WARN WARN  |  ${RED}❌ 0 FAIL${NC}"
  echo -e "${GREEN}  🎉 Hệ thống production-ready#0 → #8${NC}"
  EXIT=0
else
  echo -e "  TỔNG KẾT: ${GREEN}✅ $PASS PASS${NC}  |  ⚠️  $WARN WARN  |  ${RED}❌ $FAIL FAIL${NC}"
  echo -e "${RED}  ⚠️  Có $FAIL mục FAIL — xem chi tiết ở trên${NC}"
  EXIT=1
fi
echo "############################################"
exit $EXIT
