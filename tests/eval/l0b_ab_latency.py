"""[L0b] A/B XEN KẼ độ trễ + độ dài ngữ cảnh RAG: mỗi câu RAG (path=rag trong baseline) hỏi lần lượt ở 3 chế độ
ALL_ON / P2_ONLY (tắt P3) / ALL_OFF, lặp N vòng.  Dùng:
  TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/l0b_ab_latency.py http://127.0.0.1:8923/ask BASELINE.json OUT.json [N]"""
import json, os, sys, time, uuid, urllib.request, statistics
URL, BASE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
N = int(sys.argv[4]) if len(sys.argv) > 4 else 2
TRACE_LOG = os.getenv("TRACE_LOG")
ALL = ["enable_abbreviation_patterns", "enable_router_column_fallback", "enable_section_labels", "enable_table_expansion"]
MODES = {"ALL_ON": [], "P2_ONLY": ["enable_table_expansion"], "ALL_OFF": ALL}
qs = [r["q"] for r in json.load(open(BASE, encoding="utf-8")) if r.get("path") == "rag"]


def ask(q, off):
    pos = os.path.getsize(TRACE_LOG)
    body = {"prompt": q, "eval": True, "session_id": "ab-" + uuid.uuid4().hex, "ab_off": off}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t = time.time(); d = json.load(urllib.request.urlopen(req, timeout=300)); sec = time.time() - t
    with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
        f.seek(pos); tl = [l for l in f.read().splitlines() if "[TRACE] " in l]
    tr = json.loads(tl[-1].split("[TRACE] ", 1)[1]) if tl else {}
    return sec, tr.get("rag_context_chars"), d.get("content_markdown") or ""


rows = []
for rnd in range(N):
    for q in qs:
        for m, off in MODES.items():
            sec, ctx, ans = ask(q, off)
            rows.append({"round": rnd, "q": q, "mode": m, "sec": round(sec, 2), "ctx": ctx, "answer": ans})
json.dump(rows, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def q_(a, p):
    a = sorted(a); return a[min(len(a) - 1, int(round(p * (len(a) - 1))))]


for m in MODES:
    s = [r["sec"] for r in rows if r["mode"] == m]; c = [r["ctx"] for r in rows if r["mode"] == m and r["ctx"]]
    print(f"{m:8s} n={len(s)} p50={q_(s,.5):.2f}s p95={q_(s,.95):.2f}s | ngữ cảnh ký tự p50={q_(c,.5)} TB={statistics.mean(c):.0f}")
