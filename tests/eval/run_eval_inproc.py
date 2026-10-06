"""Chạy test_questions.csv trên CODE MỚI trong tiến trình riêng (Flask test
client, eval:true từ 127.0.0.1) — không đụng server đang chạy."""
import csv, json, os, sys, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import api8018 as a

out = sys.argv[1]
rows = list(csv.DictReader(open(sys.argv[2], encoding="utf-8")))
c = a.app.test_client()
results = []
for r in rows:
    t = time.time()
    try:
        d = c.post("/ask", json={"prompt": r["Cau_hoi"], "eval": True,
                                 "session_id": "eval-" + uuid.uuid4().hex}).get_json()
        ans = d.get("content_markdown", "") if d else "__ERROR__ no json"
        cits = [x.get("table") or x.get("source_file") for x in (d or {}).get("citations") or []]
        warns = [w.get("type") for w in (d or {}).get("answer_warnings") or []]
    except Exception as e:
        ans, cits, warns = f"__ERROR__ {e}", [], []
    results.append({"stt": r["STT"], "nhom": r.get("Nhom"), "q": r["Cau_hoi"], "answer": ans,
                    "citations": cits, "warnings": warns, "sec": round(time.time() - t, 1),
                    "direct": bool(a._get_trace().get("direct_answer"))})
    json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{r['STT']} {results[-1]['sec']}s", flush=True)
print("DONE", flush=True)
