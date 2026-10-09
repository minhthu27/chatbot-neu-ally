#!/usr/bin/env bash
# [M2] Kiểm thử bảo mật đăng nhập trên bản thử (8923 phải chạy với MEMORY_AUTH_ENABLE=1).
#   TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log bash tests/eval/security_auth.sh [http://127.0.0.1:8923]
# Không in khóa / mật khẩu / token. Sau khi chạy, đăng nhập từ 127.0.0.1 bị giới hạn ~60 s (ca brute force).
set -e
cd "$(dirname "$0")/../.."
API="${1:-${API_BASE:-http://127.0.0.1:8923}}"
MEMORY_DATA_DIR="${MEMORY_DATA_DIR:-$PWD/data/memory_test}" .venv/bin/python tests/eval/security_auth.py "$API"
