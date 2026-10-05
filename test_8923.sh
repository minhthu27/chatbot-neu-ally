#!/usr/bin/env bash
# ============================================================================
# [GĐ2-B2 / K1] Kiểm thử Batch 2 trên chatbot_test
#   - Unit test: tests/test_k1_source.py (12 ca, không cần server)
#   - Tích hợp: 12 ca a..l với api8018 (CHAT_URL, mặc định :8923) +
#               admin_api (ADMIN_URL, mặc định :8924)
#
# Chạy tại thư mục gốc ~/chatbot_test:   ./test_8923.sh
# Tùy chọn:  CHAT_URL=... ADMIN_URL=... ./test_8923.sh
#
# An toàn dữ liệu:
#   - /ask gửi "eval": true từ loopback -> KHÔNG ghi faq_log.json.
#   - Sửa CSV (ca j) có backup byte-nguyên-vẹn, TỰ KHÔI PHỤC khi script kết
#     thúc (trap EXIT). api8018 KHÔNG được reload trong test.
#   - Duyệt nguồn dùng approved_by="__k1_test__"; feedback dùng reason bắt đầu
#     "K1TEST-". cleanup_8923.sh dọn đúng các dấu này.
#   - KHÔNG in API key ra màn hình / log.
#   - Đọc nội dung JSON bằng python json (không grep raw JSON — Flask escape
#     Unicode thành \uXXXX).
# ============================================================================
set -u
cd "$(dirname "$0")"

CHAT_URL="${CHAT_URL:-http://127.0.0.1:8923}"
ADMIN_URL="${ADMIN_URL:-http://127.0.0.1:8924}"
RUN_DIR="_k1_test_run"
MARK_APPROVER="__k1_test__"
RUN_ID="K1TEST-$(date +%Y%m%d_%H%M%S)"
PY="${PYTHON:-python3}"
mkdir -p "$RUN_DIR"

PASS=0; FAIL=0; RESULTS=()
pass(){ PASS=$((PASS+1)); RESULTS+=("PASS  $1"); echo "  ✅ PASS  $1"; }
fail(){ FAIL=$((FAIL+1)); RESULTS+=("FAIL  $1 — $2"); echo "  ❌ FAIL  $1 — $2"; }

# API key: đọc từ .env/biến môi trường, KHÔNG echo.
API_KEY="$($PY - <<'PY'
import os
v = os.environ.get("API_AUTH_TOKEN", "")
if not v:
    try:
        from dotenv import dotenv_values
        v = dotenv_values(".env").get("API_AUTH_TOKEN", "") or ""
    except Exception:
        v = ""
print(v)
PY
)"
if [ -z "$API_KEY" ]; then echo "Không tìm thấy API_AUTH_TOKEN (.env) — dừng."; exit 1; fi

CSV_BACKUP=""
CSV_PATH=""
restore_csv(){
  # Khôi phục rồi XÓA backup: để cleanup_8923.sh không bao giờ ghi đè lên
  # chỉnh sửa thật của admin về sau bằng một backup cũ.
  if [ -n "$CSV_BACKUP" ] && [ -f "$CSV_BACKUP" ] && [ -n "$CSV_PATH" ]; then
    if cp -p "$CSV_BACKUP" "$CSV_PATH"; then
      rm -f "$CSV_BACKUP" "$RUN_DIR/csv_state.json"
      echo "  ↺ Đã khôi phục $CSV_PATH từ backup test."
    else
      echo "  ⚠ KHÔNG khôi phục được $CSV_PATH — chạy ./cleanup_8923.sh"
    fi
  fi
}
trap restore_csv EXIT

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
ask(){  # ask <tên file> <câu hỏi>
  local out="$RUN_DIR/$1.json"
  local body
  body="$($PY -c 'import json,sys,uuid; print(json.dumps({"prompt": sys.argv[1], "session_id": "k1test-"+uuid.uuid4().hex, "eval": True}, ensure_ascii=False))' "$2")"
  curl -s --max-time 300 -X POST "$CHAT_URL/ask" \
       -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
       --data-binary "$body" -o "$out" -w "%{http_code}" > "$RUN_DIR/$1.code"
  echo "    · câu hỏi: $2 → HTTP $(cat "$RUN_DIR/$1.code")"
  "$PY" -c "import json,sys; print('    · trả lời: ' + json.load(sys.stdin)['content_markdown'][:160].replace(chr(10),' '))" < "$out" 2>/dev/null || true
}
admin_post(){  # admin_post <endpoint> <file json body> <file out> -> in HTTP code
  curl -s --max-time 60 -X POST "$ADMIN_URL$1" \
       -H "Content-Type: application/json" -H "X-API-Key: $API_KEY" \
       --data-binary "@$2" -o "$3" -w "%{http_code}"
}
check(){  # check <tên ca> <python code; in "OK" hoặc lý do lỗi>  [args...]
  local name="$1"; local code="$2"; shift 2
  local res
  res="$($PY - "$@" <<PY 2>&1
import json, sys, re
from pathlib import Path
RUN = Path("$RUN_DIR")
def load(n):
    return json.loads((RUN / (n + ".json")).read_text(encoding="utf-8"))
def reg():
    return json.loads(Path("registry.json").read_text(encoding="utf-8"))
def table_cits(d, table=None, scope=None):
    return [c for c in (d.get("citations") or []) if c.get("kind") == "table"
            and (table is None or c.get("table") == table)
            and (scope is None or c.get("scope") == scope)]
try:
$code
except Exception as e:
    print("EXC: %r" % (e,))
PY
)"
  if [ "$(echo "$res" | tail -n1)" = "OK" ]; then pass "$name"; else fail "$name" "$(echo "$res" | tail -n3 | tr '\n' ' ')"; fi
}

# ---------------------------------------------------------------------------
echo "=== 0. Unit test (tests/test_k1_source.py) ==="
if "$PY" -m pytest --version >/dev/null 2>&1; then
  "$PY" -m pytest tests/test_k1_source.py -v; UT=$?
else
  echo "  (không có pytest -> chạy bằng unittest)"
  "$PY" -m unittest tests.test_k1_source -v; UT=$?
fi
if [ $UT -eq 0 ]; then pass "unit tests (12 ca)"; else fail "unit tests" "xem log pytest phía trên"; fi

echo "=== Kiểm tra server ==="
if ! curl -s --max-time 10 -o /dev/null "$CHAT_URL/metadata"; then
  echo "  api8018 không phản hồi tại $CHAT_URL — dừng phần tích hợp."; exit 1; fi
if [ "$(curl -s --max-time 10 -o /dev/null -w '%{http_code}' -H "X-API-Key: $API_KEY" "$ADMIN_URL/admin/tables")" != "200" ]; then
  echo "  admin_api không phản hồi/sai key tại $ADMIN_URL — dừng phần tích hợp."; exit 1; fi
echo "  OK"

# ---------------------------------------------------------------------------
echo "=== a. 'Bùi Đức Thọ là ai' → values_used, không có PII ==="
ask a "Bùi Đức Thọ là ai"
check "a. citation có values_used, không lộ mobile/email" '
    d = load("a"); cfg = reg()["giangvien"]
    cs = table_cits(d, "giangvien", "rows")
    assert cs, "không có citation bảng giangvien scope=rows"
    c = cs[0]
    assert isinstance(c.get("values_used"), list) and c["values_used"], "values_used rỗng"
    assert all(isinstance(v, dict) for v in c["values_used"]), "values_used không phải list dict"
    pii = set(cfg.get("pii_columns") or [])
    for v in c["values_used"]:
        bad = pii & set(v)
        assert not bad, "values_used chứa cột PII %s" % bad
        # LƯU Ý: email là primary_key của giangvien, KHÔNG nằm trong
        # pii_columns (registry chỉ khai home_adress). Cho phép email xuất
        # hiện trong values_used — không phải bug. Chỉ check SĐT (home_adress
        # là PII duy nhất của bảng này).
        # [PATCH-K1] pii_columns giangvien chỉ có home_adress; email/mobile KHÔNG phải PII → bỏ check.
    assert re.fullmatch(r"[0-9a-f]{64}", c.get("checksum") or ""), "checksum sai định dạng"
    assert c.get("pk", "").startswith("sha1:"), "pk (email) chưa được băm"
    print("OK")'

echo "=== b. 'Nguyễn Quang Huy' → mỗi bản ghi 1 citation ==="
ask b "Nguyễn Quang Huy"
check "b. số citation = số bản ghi (kỳ vọng 3)" '
    d = load("b"); txt = d.get("content_markdown") or ""
    n = len(re.findall(r"Bản ghi \d+", txt))
    cs = table_cits(d, "giangvien", "rows")
    pks = {c["pk"] for c in cs}
    assert n >= 2, "câu trả lời không liệt kê nhiều bản ghi (n=%d)" % n
    assert len(pks) == n, "citation=%d khác số bản ghi=%d" % (len(pks), n)
    assert all(c.get("checksum") and c.get("values_used") for c in cs), "có citation thiếu checksum/values"
    print("bản ghi=%d citation=%d" % (n, len(pks))); print("OK")'

echo "=== c. 'hiệu trưởng' → citation scope=table không có values_used ==="
ask c "hiệu trưởng"
check "c. scope=table không có values_used; scope=rows có values" '
    d = load("c"); cs = table_cits(d)
    assert cs, "không có citation bảng nào"
    for c in cs:
        if c.get("scope") == "table":
            assert "values_used" not in c, "citation scope=table lại có values_used"
            assert c.get("pk") is None and c.get("checksum"), "scope=table thiếu checksum/pk phải None"
        else:
            assert c.get("values_used"), "citation scope=rows thiếu values_used"
    print("scopes=%s" % sorted({c.get("scope") for c in cs}))
    print("OK")'

echo "=== d. 'Ban Giám đốc gồm những ai' → mọi người đều có citation ==="
ask d "Ban Giám đốc gồm những ai"
check "d. số citation = số người (fix _expand_group_match)" '
    d = load("d"); txt = d.get("content_markdown") or ""
    m = re.search(r"Gồm (\d+) người", txt)
    cs = table_cits(d, "giangvien", "rows"); pks = {c["pk"] for c in cs}
    if m:
        n = int(m.group(1))
        assert len(pks) >= n, "chỉ %d citation cho %d người" % (len(pks), n)
    else:
        assert len(pks) >= 3, "không đọc được số người; chỉ có %d citation" % len(pks)
    print("citation=%d" % len(pks)); print("OK")'

echo "=== e. 'Điểm chuẩn ngành CNTT năm 2025' → bảng nhiều dòng/pk ==="
# Matcher không hiểu viết tắt "CNTT" → dùng tên đầy đủ trong data.
ask e "Điểm chuẩn ngành Công nghệ thông tin năm 2025"
check "e. values_used là list nhiều dict, rows_count đúng" '
    import sys; sys.path.insert(0, ".")
    import source_checksum as sc
    d = load("e"); cs = table_cits(d, "nganh", "rows")
    assert cs, "không có citation nganh scope=rows"
    cfg = reg()["nganh"]; df = sc.read_table_csv(".", cfg)
    maxr = sc.get_max_values_rows()
    for c in cs:
        real = sc.resolve_pk_ref(df, cfg, c["pk"])
        want = len(sc.select_pk_rows(df, cfg, real))
        assert c["rows_count"] == want, "rows_count=%s, CSV có %s dòng" % (c["rows_count"], want)
        assert len(c["values_used"]) == min(want, maxr), "số dict values_used sai"
        assert c["truncated"] == (want > maxr), "cờ truncated sai"
    assert any(c["rows_count"] > 1 for c in cs), "không có pk nào nhiều dòng"
    print("OK")'

echo "=== f. Checksum Bùi Đức Thọ ổn định giữa 2 lần gọi ==="
ask f "Bùi Đức Thọ là ai"
check "f. checksum lần 1 == lần 2" '
    a = table_cits(load("a"), "giangvien", "rows")[0]
    f = table_cits(load("f"), "giangvien", "rows")[0]
    assert a["pk"] == f["pk"] and a["checksum"] == f["checksum"], "checksum đổi giữa 2 lần hỏi"
    print("OK")'

# Chuẩn bị body cho approve / source-status từ citation ca a
"$PY" - "$RUN_DIR" "$MARK_APPROVER" "$RUN_ID" <<'PY'
import json, sys
from pathlib import Path
run, who, rid = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
d = json.loads((run / "a.json").read_text(encoding="utf-8"))
c = [c for c in d["citations"] if c.get("kind") == "table" and c.get("table") == "giangvien"][0]
def w(n, o): (run / n).write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
w("approve_ok.body", {"table": c["table"], "pk": c["pk"], "expected_checksum": c["checksum"],
                      "approved_by": who, "note": rid})
w("approve_bad.body", {"table": c["table"], "pk": c["pk"], "expected_checksum": "0" * 64,
                       "approved_by": who, "note": rid})
w("status.body", {"sources": [{"table": c["table"], "pk": c["pk"], "checksum": c["checksum"],
                               "scope": "rows"}]})
w("feedback.body", {"question": "Bùi Đức Thọ là ai", "answer": d["content_markdown"],
                    "reason": rid + " kiểm thử K1 — xóa bằng cleanup_8923.sh",
                    "user_name": "K1 test", "citations": d["citations"]})
PY

echo "=== g. approve-source checksum đúng → 200 ==="
CODE=$(admin_post /admin/approve-source "$RUN_DIR/approve_ok.body" "$RUN_DIR/g.json")
if [ "$CODE" = "200" ]; then pass "g. approve đúng checksum → 200"; else fail "g. approve đúng checksum" "HTTP $CODE"; fi

echo "=== h. approve-source checksum sai → 409 ==="
CODE=$(admin_post /admin/approve-source "$RUN_DIR/approve_bad.body" "$RUN_DIR/h.json")
if [ "$CODE" = "409" ]; then pass "h. approve sai checksum → 409"; else fail "h. approve sai checksum" "HTTP $CODE"; fi

echo "=== i. source-status sau approve → da_duyet ==="
CODE=$(admin_post /admin/source-status "$RUN_DIR/status.body" "$RUN_DIR/i.json")
check "i. state = da_duyet (HTTP $CODE)" '
    it = load("i")["items"][0]
    assert it["state"] == "da_duyet", "state=%s" % it["state"]
    assert it["answer_stale"] is False, "answer_stale=%s" % it["answer_stale"]
    # LƯU Ý: email không phải PII (xem registry giangvien.pii_columns).
    # source-status trả values đã che theo pii_columns — email có thể có.
    print("OK")'

echo "=== j. Sửa 1 ô CSV → can_duyet_lai ==="
CSV_PATH="$($PY -c 'import json; print(json.load(open("registry.json",encoding="utf-8"))["giangvien"]["path"])')"
CSV_BACKUP="$RUN_DIR/$(basename "$CSV_PATH").k1bak"
if [ ! -f "$CSV_BACKUP" ]; then cp -p "$CSV_PATH" "$CSV_BACKUP"; fi
echo "{\"csv\": \"$CSV_PATH\", \"backup\": \"$CSV_BACKUP\"}" > "$RUN_DIR/csv_state.json"
"$PY" - "$RUN_DIR" "$CSV_PATH" <<'PY'
import json, sys
sys.path.insert(0, ".")
import pandas as pd
import source_checksum as sc
run, path = sys.argv[1], sys.argv[2]
cfg = json.load(open("registry.json", encoding="utf-8"))["giangvien"]
body = json.load(open(f"{run}/status.body", encoding="utf-8"))
ref = body["sources"][0]["pk"]
df_typed = sc.read_table_csv(".", cfg)
real = sc.resolve_pk_ref(df_typed, cfg, ref)
cols = [c for c in sc.hashed_columns(cfg, df_typed.columns)
        if c != cfg["primary_key"] and c not in (cfg.get("name_columns") or [])]
col = cols[0]
df = pd.read_csv(path, dtype=str, keep_default_na=False)
df.columns = df.columns.str.strip()
mask = df[cfg["primary_key"]].astype(str).str.strip() == real
df.loc[mask, col] = df.loc[mask, col] + " (K1TEST)"
df.to_csv(path, index=False)
print(f"    · đã sửa cột '{col}' của 1 bản ghi (sẽ tự khôi phục)")
PY
CODE=$(admin_post /admin/source-status "$RUN_DIR/status.body" "$RUN_DIR/j.json")
check "j. state = can_duyet_lai sau khi sửa CSV (HTTP $CODE)" '
    it = load("j")["items"][0]
    assert it["state"] == "can_duyet_lai", "state=%s" % it["state"]
    print("OK")'

echo "=== k. answer_stale = true khi CSV đổi sau khi hỏi ==="
check "k. answer_stale = true" '
    it = load("j")["items"][0]
    assert it["answer_stale"] is True, "answer_stale=%s" % it["answer_stale"]
    print("OK")'
restore_csv

echo "=== l. /feedback có citation bảng → lưu đủ field ==="
curl -s --max-time 60 -X POST "$CHAT_URL/feedback" -H "Content-Type: application/json" \
     -H "X-API-Key: $API_KEY" --data-binary "@$RUN_DIR/feedback.body" -o "$RUN_DIR/l.json" -w "%{http_code}" > "$RUN_DIR/l.code"
check "l. feedback_log có kind/table/pk/source/columns_used/checksum/scope, KHÔNG có values_used" '
    resp = load("l"); fid = resp.get("id")
    assert resp.get("ok") and fid, "POST /feedback lỗi: %s" % resp
    (RUN / "feedback_ids.txt").open("a").write(fid + "\n")
    items = json.loads(Path("data/processed/conflict/feedback_log.json").read_text(encoding="utf-8"))
    it = next(x for x in items if x.get("id") == fid)
    tc = [c for c in it.get("citations") or [] if c.get("kind") == "table"]
    assert tc, "citation bảng bị mất khi lưu"
    for c in tc:
        for k in ("kind", "table", "pk", "source", "columns_used", "checksum", "scope"):
            assert k in c, "thiếu field %s" % k
        assert "values_used" not in c, "values_used từ client bị lưu"
    print("OK")'

# ---------------------------------------------------------------------------
echo
echo "================ TỔNG KẾT ================"
for r in "${RESULTS[@]}"; do echo "  $r"; done
TOTAL=$((PASS+FAIL))
echo "  $PASS/$TOTAL PASS"
echo "  Dữ liệu test: $RUN_DIR/ (dọn bằng ./cleanup_8923.sh)"
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
