#!/usr/bin/env bash
# Kiểm thử bảo mật (mục 4.2 HANDOFF) trên bản THỬ. Mặc định 8923/8924.
#   API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash tests/eval/security_test.sh
# Bài 429 gửi /ask KHÔNG eval (bắt buộc để rate limit có hiệu lực) -> CHỈ chạy trên bản thử.
API_BASE="${API_BASE:-http://127.0.0.1:8923}"
ADM_BASE="${ADM_BASE:-http://127.0.0.1:8924}"
case "$API_BASE" in *:8018*) echo "Không chạy bài này trên production (8018)"; exit 2;; esac
PASS=0; FAIL=0
chk() {  # tên, mã mong đợi, mã thật
  if [ "$2" = "$3" ]; then echo "PASS $1 ($3)"; PASS=$((PASS+1)); else echo "FAIL $1: mong đợi $2, nhận $3"; FAIL=$((FAIL+1)); fi
}
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

chk "chatbot /admin/search-chunks không key" 401 "$(code -X POST "$API_BASE/admin/search-chunks" -H 'Content-Type: application/json' -d '{"query":"x"}')"
chk "chatbot /admin/reload-index không key" 401 "$(code -X POST "$API_BASE/admin/reload-index")"
chk "admin /admin/general-config không key" 401 "$(code "$ADM_BASE/admin/general-config")"
chk "admin /admin/approved-answers sai key" 401 "$(code "$ADM_BASE/admin/approved-answers" -H 'X-API-Key: sai-key')"
LONG=$(python3 -c "print('a'*1001)")
chk "prompt > 1000 ký tự" 400 "$(code -X POST "$API_BASE/ask" -H 'Content-Type: application/json' -d "{\"prompt\":\"$LONG\",\"eval\":true}")"

# Rate limit: 16 lần /ask KHÔNG eval trong 1 phút -> lần 16 bị 429. Rate limit kiểm TRƯỚC
# độ dài -> gửi prompt > 1000 ký tự: 15 lần đầu bị 400 (không ghi FAQ log), lần 16 -> 429.
last=""
for i in $(seq 1 16); do
  last=$(code -X POST "$API_BASE/ask" -H 'Content-Type: application/json' \
         -d "{\"prompt\":\"$LONG\",\"session_id\":\"sec-rl\"}")
done
chk "lần /ask thứ 16 trong 1 phút" 429 "$last"
echo "== Bảo mật: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" = 0 ]
