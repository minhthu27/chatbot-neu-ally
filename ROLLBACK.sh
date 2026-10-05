#!/usr/bin/env bash
# ============================================================================
# [GĐ2-B2 / K1] ROLLBACK Batch 2 trên chatbot_test. Idempotent.
#
# Dùng khi test FAIL NẶNG (hỏng /ask, hỏng admin). Chỉ cần dọn dữ liệu test
# thì dùng ./cleanup_8923.sh, KHÔNG dùng script này.
#
# Việc làm:
#   1. Copy ngược từ _backup_before_b2/: api8018.py, admin_api.py,
#      frontend/admin.html, general_config.json (+ registry.json nếu có backup).
#   2. Restart api8018 (8923) + admin_api (8924) — admin_api cũng đổi ở B2.
#
# ./ROLLBACK.sh --restart-only : CHỈ restart (dùng ở bước deploy), không khôi phục file.
#
# Không xóa: source_checksum.py, tests/test_k1_source.py (code cũ không import,
# vô hại), data/processed/conflict/approvals.json (dữ liệu duyệt; code cũ không
# đọc). Muốn gỡ hẳn: rm source_checksum.py tests/test_k1_source.py.
#
# Cách restart (biến môi trường RESTART_MODE):
#   nohup (mặc định) — dừng ĐÚNG tiến trình api8018.py/admin_api.py có thư mục
#                      làm việc là thư mục này (không đụng MAIN), chạy lại
#                      bằng CHÍNH interpreter + tham số cũ, log vào logs/.
#   systemd          — CHAT_SERVICE=<tên unit> ADMIN_SERVICE=<tên unit>
#   supervisor       — CHAT_SERVICE=<tên program> ADMIN_SERVICE=<tên program>
#   none             — chỉ khôi phục file, tự restart tay.
# ============================================================================
set -u
cd "$(dirname "$0")"
HERE="$(pwd -P)"
BK="_backup_before_b2"
RESTART_MODE="${RESTART_MODE:-nohup}"

RESTART_ONLY=0
[ "${1:-}" = "--restart-only" ] && RESTART_ONLY=1   # dùng khi DEPLOY: chỉ restart, không khôi phục file

if [ $RESTART_ONLY -eq 0 ] && [ ! -d "$BK" ]; then
  echo "Không có $BK/ — không có gì để rollback (chưa backup trước khi apply?). Dừng."
  exit 1
fi

if [ $RESTART_ONLY -eq 1 ]; then echo "=== 1. Bỏ qua khôi phục file (--restart-only) ==="; else
echo "=== 1. Khôi phục file từ $BK/ ==="
restore(){  # restore <tên trong backup> <đích>
  if [ -f "$BK/$1" ]; then
    if cmp -s "$BK/$1" "$2"; then echo "  = $2 (đã là bản gốc)"
    else cp -p "$BK/$1" "$2" && echo "  ↺ $2"; fi
  else
    echo "  - bỏ qua $2 (không có $BK/$1)"
  fi
}
restore api8018.py          api8018.py
restore admin_api.py        admin_api.py
restore admin.html          frontend/admin.html
restore general_config.json general_config.json
restore registry.json       registry.json
fi

echo "=== 2. Restart ($RESTART_MODE) ==="
restart_nohup(){  # restart_nohup <script.py> <log>
  local script="$1" log="$2" found=0
  mkdir -p logs
  for pid in $(pgrep -f "$script" 2>/dev/null); do
    [ "$pid" = "$$" ] && continue
    [ "$(readlink -f /proc/$pid/cwd 2>/dev/null)" = "$HERE" ] || continue
    local exe args
    exe="$(readlink -f /proc/$pid/exe 2>/dev/null)"
    # Chỉ nhận tiến trình PYTHON chạy đúng file script (không bắt nhầm shell
    # có chuỗi tên script trong dòng lệnh).
    case "$(basename "$exe")" in python*) ;; *) continue ;; esac
    tr '\0' '\n' < /proc/$pid/cmdline | tail -n +2 | grep -qE "(^|/)${script//./\\.}\$" || continue
    args="$(tr '\0' '\n' < /proc/$pid/cmdline | tail -n +2 | tr '\n' ' ')"
    echo "  dừng pid $pid ($exe $args)"
    kill "$pid"; found=1
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid"
    # shellcheck disable=SC2086
    nohup "$exe" $args >> "$log" 2>&1 &
    echo "  chạy lại: pid $! (log: $log)"
  done
  if [ $found -eq 0 ]; then
    echo "  không thấy $script đang chạy trong $HERE -> khởi động mới bằng python3"
    nohup python3 "$script" >> "$log" 2>&1 &
    echo "  pid $! (log: $log)"
  fi
}
case "$RESTART_MODE" in
  nohup)
    restart_nohup api8018.py   logs/api8018_8923.log
    restart_nohup admin_api.py logs/admin_api_8924.log ;;
  systemd)
    : "${CHAT_SERVICE:?Cần CHAT_SERVICE}" "${ADMIN_SERVICE:?Cần ADMIN_SERVICE}"
    sudo systemctl restart "$CHAT_SERVICE" "$ADMIN_SERVICE" && echo "  systemctl restart OK" ;;
  supervisor)
    : "${CHAT_SERVICE:?Cần CHAT_SERVICE}" "${ADMIN_SERVICE:?Cần ADMIN_SERVICE}"
    sudo supervisorctl restart "$CHAT_SERVICE" "$ADMIN_SERVICE" ;;
  none) echo "  bỏ qua restart (RESTART_MODE=none)" ;;
  *) echo "  RESTART_MODE không hợp lệ: $RESTART_MODE"; exit 1 ;;
esac

echo "=== 3. Kiểm tra ==="
sleep 8
curl -s --max-time 10 -o /dev/null -w "  api8018 :8923 /metadata -> HTTP %{http_code}\n" http://127.0.0.1:8923/metadata \
  || echo "  api8018 chưa lên (FAISS nạp lâu — đợi thêm rồi kiểm tra logs/)"
curl -s --max-time 10 -o /dev/null -w "  admin_api :8924 / -> HTTP %{http_code}\n" http://127.0.0.1:8924/ \
  || echo "  admin_api chưa lên — xem logs/admin_api_8924.log"
[ $RESTART_ONLY -eq 1 ] && echo "Restart xong." || echo "Rollback xong."
