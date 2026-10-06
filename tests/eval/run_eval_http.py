"""Chạy test_questions.csv vào /ask với eval:true, lưu JSON để so trước/sau."""
import csv, json, sys, time, uuid, urllib.request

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
    json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{r['STT']} {results[-1]['sec']}s", flush=True)
print("DONE", flush=True)
