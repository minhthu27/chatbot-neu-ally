#!/bin/bash
set -e
cd "$(dirname "$0")"

TOKEN=$(grep '^API_AUTH_TOKEN=' .env | cut -d= -f2- | tr -d '"' | tr -d "'")
[ -z "$TOKEN" ] && { echo "❌ Không đọc được API_AUTH_TOKEN từ .env"; exit 1; }
ADMIN_URL="http://127.0.0.1:8019"
CHAT_URL="http://127.0.0.1:8018"

TESTFILE=""
for f in data/processed/txt/*.txt; do
  [ -f "$f" ] || continue
  bn=$(basename "$f" .txt)
  if [ -f "data/processed/markdown/${bn}_review.json" ] && \
     python3 -c "import json; m=json.load(open('data/processed/conflict/manifest.json')); exit(0 if '$bn' in m else 1)" 2>/dev/null; then
    TESTFILE="$bn"
    break
  fi
done
[ -z "$TESTFILE" ] && { echo "❌ Không tìm thấy file test"; exit 1; }
echo "=== TESTFILE: $TESTFILE ==="

BK=$(mktemp -d /tmp/test567_XXXXXX)
echo "=== Backup vào $BK ==="
mkdir -p "$BK/processed/txt" "$BK/processed/markdown" "$BK/processed/chunks"
cp "data/processed/txt/$TESTFILE.txt" "$BK/processed/txt/"
cp "data/processed/markdown/${TESTFILE}_review.json" "$BK/processed/markdown/"
cp "data/processed/markdown/$TESTFILE.md" "$BK/processed/markdown/"
cp "data/processed/chunks/$TESTFILE.json" "$BK/processed/chunks/"
cp data/processed/conflict/manifest.json "$BK/manifest.json"
cp -r data/processed/vectorstore "$BK/vectorstore"

chksum() { md5sum "$@" 2>/dev/null | awk '{print $1}' | md5sum | awk '{print $1}'; }
FILES_TO_CHECK=(
  "data/processed/txt/$TESTFILE.txt"
  "data/processed/markdown/${TESTFILE}_review.json"
  "data/processed/markdown/$TESTFILE.md"
  "data/processed/chunks/$TESTFILE.json"
  "data/processed/conflict/manifest.json"
)
CS_BEFORE=$(chksum "${FILES_TO_CHECK[@]}")
echo "Checksum trước test: $CS_BEFORE"

FAISS_BEFORE=$(python3 -c "
from langchain_community.vectorstores import FAISS
from langchain_ollama import OllamaEmbeddings
import warnings; warnings.filterwarnings('ignore')
vs = FAISS.load_local('data/processed/vectorstore',
    OllamaEmbeddings(base_url='http://10.2.13.58:8037/ollama', model='qwen3-embedding:8b-ctx16k',
                     client_kwargs={'headers':{'x-ollama-seckey':'research'}}),
    allow_dangerous_deserialization=True)
print(len(vs.docstore._dict))
")
echo "FAISS chunks trước test: $FAISS_BEFORE"

echo ""
echo "=== TEST #6: Save metadata KHÔNG regen ==="
RESP6=$(curl -s -X POST "$ADMIN_URL/admin/review-meta" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d "{\"base_name\":\"$TESTFILE\",\"metadata_xac_nhan\":{},\"regenerate_md\":false}")
echo "$RESP6" | python3 -c "
import json,sys
d=json.load(sys.stdin)
if d.get('warning'):
    print('✅ #6 PASS — có warning:', d['warning'][:100],'...')
else:
    print('❌ #6 FAIL — không có warning. Response:', d); sys.exit(1)
"

echo ""
echo "=== TEST #5: Save metadata CÓ regen ==="
RESP5=$(curl -s -X POST "$ADMIN_URL/admin/review-meta" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d "{\"base_name\":\"$TESTFILE\",\"metadata_xac_nhan\":{},\"regenerate_md\":true}")
echo "$RESP5" | python3 -c "
import json,sys
d=json.load(sys.stdin)
cascade = d.get('cascade',[])
steps = [s['step'] for s in cascade]
expected = ['generate','finalize','rebuild-index']
missing = [s for s in expected if s not in steps]
if missing:
    print('❌ #5 FAIL — thiếu bước:', missing)
    for s in cascade: print(f\"  {s['step']}: ok={s['ok']}\")
    sys.exit(1)
print('✅ #5 PASS — cascade đủ 3 bước:', steps)
for s in cascade: print(f\"  {s['step']}: ok={s['ok']}\")
"

echo ""
echo "=== TEST #7: Save-all ==="
PAYLOAD=$(python3 -c "
import json
txt = open('data/processed/txt/$TESTFILE.txt', encoding='utf-8').read()
print(json.dumps({'base_name':'$TESTFILE','txt_content':txt,'metadata_xac_nhan':{},'force_regen':True}, ensure_ascii=False))
")
RESP7=$(curl -s -X POST "$ADMIN_URL/admin/save-all" \
  -H "Content-Type: application/json" -H "X-API-Key: $TOKEN" \
  -d "$PAYLOAD")
echo "$RESP7" | python3 -c "
import json,sys
d=json.load(sys.stdin)
if not d.get('ok'):
    print('❌ #7 FAIL:', d); sys.exit(1)
cascade = d.get('cascade',[])
steps = [s['step'] for s in cascade]
expected = ['generate','finalize','rebuild-index']
missing = [s for s in expected if s not in steps]
if missing:
    print('❌ #7 FAIL — thiếu bước:', missing, '| cascade:', steps); sys.exit(1)
print('✅ #7 PASS — steps_done:', d.get('steps_done'))
print('   cascade:', [(s['step'], s['ok']) for s in cascade])
"

echo ""
echo "=== RESTORE data về nguyên trạng ==="
cp "$BK/processed/txt/$TESTFILE.txt" "data/processed/txt/$TESTFILE.txt"
cp "$BK/processed/markdown/${TESTFILE}_review.json" "data/processed/markdown/"
cp "$BK/processed/markdown/$TESTFILE.md" "data/processed/markdown/"
cp "$BK/processed/chunks/$TESTFILE.json" "data/processed/chunks/"
cp "$BK/manifest.json" data/processed/conflict/manifest.json
rm -rf data/processed/vectorstore
cp -r "$BK/vectorstore" data/processed/vectorstore
curl -s -X POST "$CHAT_URL/admin/reload-index" -H "X-API-Key: $TOKEN" > /dev/null
echo "→ Đã reload api8018 với FAISS cũ"

echo ""
echo "=== VERIFY ==="
CS_AFTER=$(chksum "${FILES_TO_CHECK[@]}")
if [ "$CS_BEFORE" = "$CS_AFTER" ]; then
  echo "✅ Checksum files khớp — data trở về nguyên trạng"
else
  echo "❌ Checksum KHÁC"; echo "  BEFORE: $CS_BEFORE"; echo "  AFTER:  $CS_AFTER"
fi

FAISS_AFTER=$(python3 -c "
from langchain_community.vectorstores import FAISS
from langchain_ollama import OllamaEmbeddings
import warnings; warnings.filterwarnings('ignore')
vs = FAISS.load_local('data/processed/vectorstore',
    OllamaEmbeddings(base_url='http://10.2.13.58:8037/ollama', model='qwen3-embedding:8b-ctx16k',
                     client_kwargs={'headers':{'x-ollama-seckey':'research'}}),
    allow_dangerous_deserialization=True)
print(len(vs.docstore._dict))
")
echo "FAISS chunks sau:  $FAISS_AFTER  (trước: $FAISS_BEFORE)"
[ "$FAISS_BEFORE" = "$FAISS_AFTER" ] && echo "✅ FAISS count khớp" || echo "❌ FAISS count khác"

rm -rf "$BK"
echo "=== HOÀN TẤT ==="
