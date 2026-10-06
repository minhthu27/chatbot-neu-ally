"""Chạy test_questions.csv vào /ask với eval:true, lưu JSON để so trước/sau."""
import csv, json, os, sys, time, uuid, urllib.request

# Tùy chọn: TRACE_LOG=<log của server> -> lấy dòng [TRACE] mới nhất sau mỗi câu
# (đường đi: path/direct_answer...). Chỉ đúng khi không ai khác gọi server cùng lúc.
TRACE_LOG = os.getenv("TRACE_LOG")


def _log_size():
    try:
        return os.path.getsize(TRACE_LOG) if TRACE_LOG else 0
    except OSError:
        return 0


def _read_trace(pos):
    if not TRACE_LOG:
        return None
    try:
        with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            lines = [l for l in f.read().splitlines() if "[TRACE] " in l]
        return json.loads(lines[-1].split("[TRACE] ", 1)[1]) if lines else None
    except Exception:
        return None

url = sys.argv[1]
out = sys.argv[2]
rows = list(csv.DictReader(open(sys.argv[3], encoding="utf-8")))
results = []
for r in rows:
    body = json.dumps({"prompt": r["Cau_hoi"], "eval": True,
                       "session_id": "eval-" + uuid.uuid4().hex}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    t = time.time()
    pos = _log_size()
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            d = json.loads(resp.read().decode("utf-8"))
        ans = d.get("content_markdown", "")
        cits = [c.get("table") or c.get("source_file") for c in d.get("citations") or []]
        warns = [w.get("type") for w in d.get("answer_warnings") or []]
    except Exception as e:
        ans, cits, warns = f"__ERROR__ {e}", [], []
    results.append({"stt": r["STT"], "nhom": r.get("Nhom"), "q": r["Cau_hoi"], "answer": ans,
                    "citations": cits, "warnings": warns, "sec": round(time.time() - t, 1)})
    tr = _read_trace(pos)
    if tr is not None:
        results[-1]["path"] = tr.get("path")
        results[-1]["direct"] = bool(tr.get("direct_answer"))
        results[-1]["source"] = tr.get("source") or tr.get("approved")
    json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{r['STT']} {results[-1]['sec']}s", flush=True)
print("DONE", flush=True)
