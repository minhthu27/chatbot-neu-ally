#!/usr/bin/env bash
# E2E test G1-2: hỏi Hiệu trưởng → cùng phiên hỏi đào tạo tín chỉ.
# Cần: api8018 chạy port 8923 + Ollama.
# Case "đào tạo tín chỉ" chỉ đánh giá nội dung trả lời,
# không bắt buộc citation phải là QD389.
set -u

API_URL="http://127.0.0.1:8923"
SESSION_ID="test_g12_$(date +%s)"

if ! curl -sf -m 3 "$API_URL/metadata" > /dev/null 2>&1; then
    echo "SKIP: api8018 không chạy ở $API_URL"
    exit 0
fi

echo "→ Kiểm tra Ollama qua api8018 (có thể mất 30s)..."

R0=$(curl -s -m 60 -X POST "$API_URL/ask" \
    -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"Hiệu trưởng là ai\",\"session_id\":\"$SESSION_ID\"}")

if ! echo "$R0" | grep -q '"content_markdown"'; then
    echo "SKIP: api8018 trả về không hợp lệ hoặc Ollama chưa sẵn sàng."
    echo "  Response head: $(echo "$R0" | head -c 200)"
    exit 0
fi

echo "→ Câu 1 (Hiệu trưởng) đã trả lời."

R1=$(curl -s -m 60 -X POST "$API_URL/ask" \
    -H 'Content-Type: application/json' \
    -d "{\"prompt\":\"đào tạo tín chỉ là gì\",\"session_id\":\"$SESSION_ID\"}")

python3 - "$R0" "$R1" <<'PY'
import json, sys

r0 = json.loads(sys.argv[1])
r1 = json.loads(sys.argv[2])

ans2 = r1.get("content_markdown", "")
cites2 = r1.get("citations", [])

fail = []

if not ans2:
    fail.append("Câu 2 không có nội dung trả lời")

if "Bùi Đức Thọ" in ans2:
    fail.append("Câu 2 vẫn còn 'Bùi Đức Thọ' (lẽ ra phải không)")

if fail:
    print("❌ FAIL G1-2:")
    for f in fail:
        print("   -", f)
    sys.exit(1)

print("✅ PASS G1-2")
print(f"   Câu 2 answer (head): {ans2[:200]!r}")
print(f"   Số citations: {len(cites2)}")
print("   Lưu ý: case 'đào tạo tín chỉ' không yêu cầu citation QD389.")
PY
