#!/usr/bin/env bash
# [banner 13/10] admin.html: banner "Sai hoặc thiếu API Key" chỉ hiện khi request gửi X-API-Key (không Bearer) bị 401.
# Trước: F5 → trang gọi /me của chatbot (token đăng nhập mất khi tải lại) → 401 bình thường → banner báo NHẦM dù key đúng.
# Chỉ chép 1 file tĩnh frontend_dev/admin.html → frontend/admin.html (8019 phục vụ ngay, KHÔNG restart). Ctrl+F5 trang admin.
# Bản sao lưu ở deploy/snapshots/frontend/ (không để trong frontend/ — 8019 phục vụ công khai mọi file trong đó).
#   bash scripts/deploy_banner.sh            # rollback: bash scripts/deploy_banner.sh --rollback  (DRY_RUN=1: chỉ kiểm)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
SNAP=deploy/snapshots/frontend
if [ "${1:-}" = "--rollback" ]; then
  B=$(ls -t $SNAP/admin.html.before_banner_* 2>/dev/null | head -1)
  [ -n "$B" ] || { echo "Không có bản sao lưu $SNAP/admin.html.before_banner_*"; exit 1; }
  [ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: sẽ khôi phục frontend/admin.html <- $B. KHÔNG đổi gì."; exit 0; }
  cp -p "$B" frontend/admin.html; echo "frontend/admin.html <- $B"; exit 0
fi
grep -q '\[banner\] CHỈ báo' frontend_dev/admin.html || { echo "frontend_dev/admin.html chưa có bản sửa -> dừng"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: sẽ chép frontend_dev/admin.html → frontend/admin.html. KHÔNG đổi gì."; exit 0; }
TS=$(date +%Y%m%d_%H%M%S)
mkdir -p "$SNAP"
cp -p frontend/admin.html "$SNAP/admin.html.before_banner_${TS}"
cp -p frontend_dev/admin.html frontend/admin.html
echo "frontend/admin.html đã cập nhật (sao lưu: $SNAP/admin.html.before_banner_${TS}). Mở trang admin, Ctrl+F5."
