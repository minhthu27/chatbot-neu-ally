#!/usr/bin/env bash
# [banner 13/10] admin.html: banner "Sai hoặc thiếu API Key" chỉ hiện khi request gửi X-API-Key (không Bearer) bị 401.
# Trước: F5 → trang gọi /me của chatbot (token đăng nhập mất khi tải lại) → 401 bình thường → banner báo NHẦM dù key đúng.
# Chỉ chép 1 file tĩnh frontend_dev/admin.html → frontend/admin.html (8019 phục vụ ngay, KHÔNG restart). Ctrl+F5 trang admin.
#   bash scripts/deploy_banner.sh            # rollback: bash scripts/deploy_banner.sh --rollback
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
if [ "${1:-}" = "--rollback" ]; then
  B=$(ls -t frontend/admin.html.before_banner_* 2>/dev/null | head -1)
  [ -n "$B" ] || { echo "Không có bản sao lưu frontend/admin.html.before_banner_*"; exit 1; }
  cp -p "$B" frontend/admin.html; echo "frontend/admin.html <- $B"; exit 0
fi
grep -q '\[banner\] CHỈ báo' frontend_dev/admin.html || { echo "frontend_dev/admin.html chưa có bản sửa -> dừng"; exit 1; }
TS=$(date +%Y%m%d_%H%M%S)
cp -p frontend/admin.html "frontend/admin.html.before_banner_${TS}"
cp -p frontend_dev/admin.html frontend/admin.html
echo "frontend/admin.html đã cập nhật (sao lưu: frontend/admin.html.before_banner_${TS}). Mở trang admin, Ctrl+F5."
