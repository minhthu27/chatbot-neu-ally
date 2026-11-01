#!/usr/bin/env bash
# [theme 01/11] Giao diện sáng: palette light đủ tương phản (>= 4.5:1), màu pastel nền tối đổi tông đậm khi light,
# nhãn "Cột bảo mật (PII)" / "Cột ẩn" rõ hơn ở cả hai theme, color-scheme cho ô nhập/thanh cuộn.
# Chỉ chép 3 file tĩnh frontend_dev/css/{common,chat,admin}.css -> frontend/css/ (8019 phục vụ ngay, KHÔNG restart 8018/8019).
# Dark theme giữ nguyên (mọi thay đổi light đều nằm dưới html[data-theme="light"]). Ctrl+F5 sau khi chạy.
# Bản sao lưu ở deploy/snapshots/frontend/ (không để trong frontend/ vì 8019 phục vụ công khai mọi file trong đó).
#   bash scripts/deploy_theme.sh            # rollback: bash scripts/deploy_theme.sh --rollback  (DRY_RUN=1: chỉ kiểm)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
SNAP=deploy/snapshots/frontend
FILES="common chat admin"
if [ "${1:-}" = "--rollback" ]; then
  for n in $FILES; do
    B=$(ls -t $SNAP/$n.css.before_theme_* 2>/dev/null | head -1)
    [ -n "$B" ] || { echo "Không có bản sao lưu $SNAP/$n.css.before_theme_*"; exit 1; }
    [ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: sẽ khôi phục frontend/css/$n.css <- $B"; continue; }
    cp -p "$B" frontend/css/$n.css; echo "frontend/css/$n.css <- $B"
  done
  exit 0
fi
grep -q 'color-scheme: light' frontend_dev/css/common.css || { echo "frontend_dev/css/common.css chưa có bản sửa -> dừng"; exit 1; }
grep -q 'col-pii-legend' frontend_dev/css/admin.css || { echo "frontend_dev/css/admin.css chưa có bản sửa -> dừng"; exit 1; }
[ "${DRY_RUN:-0}" = 1 ] && { echo "DRY_RUN: sẽ chép frontend_dev/css/{common,chat,admin}.css -> frontend/css/. KHÔNG đổi gì."; exit 0; }
TS=$(date +%Y%m%d_%H%M%S)
mkdir -p "$SNAP"
for n in $FILES; do
  cp -p frontend/css/$n.css "$SNAP/$n.css.before_theme_${TS}"
  cp -p frontend_dev/css/$n.css frontend/css/$n.css
done
echo "frontend/css đã cập nhật (sao lưu: $SNAP/*.css.before_theme_${TS}). Mở chat/admin, Ctrl+F5."
