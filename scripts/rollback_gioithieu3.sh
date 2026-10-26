#!/usr/bin/env bash
# [Đợt gioithieu3] ROLLBACK 8018 về bản trước deploy_gioithieu3.sh:
#   - code: khôi phục ĐÚNG các file đã chụp (deploy/snapshots/before_gioithieu3_<TS>/); test MỚI của đợt cất sang bản chụp quay lui
#   - general_config.json + registry.json: ĐẢO NGƯỢC THEO KHÓA (chỉ 7 + 2 khóa của đợt, khóa phải còn đúng giá trị đợt ghi) —
#     giữ nguyên mọi chỉnh sửa khác admin làm sau deploy. Khóa đã bị admin sửa -> dừng, báo khóa (bản chụp đầy đủ ở $SNAP).
#   - restart CHỈ 8018 bằng start_prod_on_reboot.sh (8019 không đổi).
#   DRY_RUN=1 bash scripts/rollback_gioithieu3.sh    # chỉ kiểm, không đổi gì
#   bash scripts/rollback_gioithieu3.sh
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
PY=.venv/bin/python
TS=$(date +%Y%m%d_%H%M%S)
P_API="${GT3_PORT_API:-8018}"     # chỉ đổi khi thử script trong sandbox
API=http://127.0.0.1:$P_API
REL=deploy/releases/release_gioithieu3
LAST=$(cat deploy/state/gioithieu3_last 2>/dev/null || true)
[ -n "$LAST" ] || { echo "Không thấy deploy/state/gioithieu3_last (deploy_gioithieu3.sh chưa chạy thật?) -> dừng"; exit 1; }
SNAP=deploy/snapshots/before_gioithieu3_$LAST
[ -f "$SNAP/FILES.txt" ] || { echo "THIẾU $SNAP/FILES.txt -> dừng"; exit 1; }
while read -r f; do [ "$f" = FILES.txt ] || [ -f "$SNAP/$f" ] || { echo "THIẾU $SNAP/$f -> dừng"; exit 1; }; done < "$SNAP/FILES.txt"
(cd "$REL" && sha256sum -c --quiet MANIFEST.sha256) || { echo "$REL bị sửa -> dừng"; exit 1; }
# code trong bản chụp phải là bản nền lúc đóng gói
(cd "$SNAP" && sha256sum -c --quiet "$OLDPWD/$REL/OLD_ROOT.sha256") || echo "CẢNH BÁO: bản chụp khác OLD_ROOT.sha256 (vẫn khôi phục đúng bản chụp)"
$PY "$REL/merge_config.py" reverse general_config.json "$REL/general_config.patch.json" --check \
  || { echo "general_config.json: khóa của đợt đã bị sửa sau deploy -> dừng; xem $SNAP/general_config.json"; exit 1; }
$PY "$REL/merge_config.py" reverse registry.json "$REL/registry.patch.json" --check \
  || { echo "registry.json: khóa của đợt đã bị sửa sau deploy -> dừng; xem $SNAP/registry.json"; exit 1; }
if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: đủ file để quay lui ($SNAP), cấu hình đảo ngược được. KHÔNG đổi gì."; exit 0
fi
OUTSNAP=deploy/snapshots/gioithieu3_rolled_back_$TS; mkdir -p "$OUTSNAP"
echo "=== 1. Khôi phục code từ $SNAP (bản gioithieu3 cất ở $OUTSNAP)"
while read -r f; do
  case "$f" in FILES.txt|general_config.json|registry.json) continue;; esac
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; cp -p "$f" "$OUTSNAP/$f"; }
  cp -p "$SNAP/$f" "$f.rb_tmp" && mv -f "$f.rb_tmp" "$f"; echo "  $f"
done < "$SNAP/FILES.txt"
for f in $(cat "$REL/NEW_FILES.txt"); do
  [ -f "$f" ] && { mkdir -p "$OUTSNAP/$(dirname "$f")"; mv -f "$f" "$OUTSNAP/$f"; echo "  cất file mới: $f"; }
done
echo "=== 2. Đảo ngược cấu hình theo khóa"
cp -p general_config.json "$OUTSNAP/general_config.json"; cp -p registry.json "$OUTSNAP/registry.json"
$PY "$REL/merge_config.py" reverse general_config.json "$REL/general_config.patch.json"
$PY "$REL/merge_config.py" reverse registry.json "$REL/registry.patch.json"
echo "=== 3. Restart CHỈ 8018"
pid=$(ss -ltnp | grep ":$P_API " | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1 || true)
if [ -n "$pid" ]; then kill "$pid"; for i in $(seq 1 30); do ss -ltn | grep -q ":$P_API " || break; sleep 1; done; fi
if [ -n "${GT3_START_CMD:-}" ]; then bash -c "$GT3_START_CMD" || true   # chỉ khi thử script trong sandbox
else BOOT_DELAY=0 bash scripts/start_prod_on_reboot.sh || true; fi
for i in $(seq 1 120); do curl -s --max-time 3 "$API/metadata" | grep -q active && break; sleep 2; done
curl -s --max-time 3 "$API/metadata" | grep -q active || { echo "$P_API KHÔNG lên -> xem logs/api8018.log"; exit 1; }
BAD=""; while read -r sum f; do echo "$sum  $f" | sha256sum -c --quiet - 2>/dev/null || BAD="$BAD $f"; done < "$REL/OLD_ROOT.sha256"
[ -z "$BAD" ] && echo "Code = bản trước deploy (khớp OLD_ROOT.sha256)" || echo "CẢNH BÁO còn khác bản trước:$BAD"
echo "=== 4. verify_all.sh"
bash scripts/verify_all.sh || true
echo "ĐÃ ROLLBACK gioithieu3."
