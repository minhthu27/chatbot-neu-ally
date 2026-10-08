"""[G1] Câu hỏi về 1 thực thể mà dữ liệu KHÔNG có / chưa khớp cột -> phải nói rõ chưa có thông tin, đúng người, không bịa.
    TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/g1_scoped.py http://127.0.0.1:8923/ask [số lần]"""
import json, os, re, sys, uuid, urllib.request
URL = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 1
TRACE_LOG = os.getenv("TRACE_LOG")
NOINFO = r"(?i)(chưa có|không có|chưa (được )?(cung cấp|ghi|lưu|cập nhật)|không (được )?(ghi|lưu|đề cập|cung cấp))"
CASES = [  # (câu, phải khớp regex, KHÔNG được khớp, phải chứa)
    ("thầy Phạm Thảo bao nhiêu tuổi", NOINFO, r"Nguyễn Trung Tuấn|\b\d{2} tuổi", "Phạm Thảo"),
    ("TS. Nguyễn Quang Huy trường Công nghệ sinh năm nào", NOINFO, r"sinh (vào )?(năm )?(19|20)\d\d", "Nguyễn Quang Huy"),
    ("Thầy Nguyễn Trung Tuấn có bao nhiêu con", NOINFO, r"\bcó \d+ (người )?con", "Nguyễn Trung Tuấn"),
    ("Quê quán của thầy Nguyễn Trung Tuấn", NOINFO, None, "Nguyễn Trung Tuấn"),
    ("Thầy Phạm Thảo có sở thích gì", NOINFO, None, "Phạm Thảo"),
    ("Bùi Cẩm Vân có phải là Trưởng khoa không?", r"(?i)\bkhông\b", r"(?i)^\W*(đúng|có,)", "Bùi Cẩm Vân"),
    ("Email của thầy Phạm Thảo", r"thaop@neu\.edu\.vn", None, None),               # khớp cột -> template, 0 LLM
    ("Số điện thoại của TS. Nguyễn Quang Huy trường Công nghệ", r"0917561985", None, None),
]


def ask(q):
    pos = os.path.getsize(TRACE_LOG) if TRACE_LOG else 0
    req = urllib.request.Request(URL, data=json.dumps({"prompt": q, "eval": True, "session_id": "g1-" + uuid.uuid4().hex}).encode(),
                                 headers={"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=180))
    tr = {}
    if TRACE_LOG:
        with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
            f.seek(pos); ls = [l for l in f.read().splitlines() if "[TRACE] " in l]
        tr = json.loads(ls[-1].split("[TRACE] ", 1)[1]) if ls else {}
    return d.get("content_markdown") or "", (d.get("meta") or {}).get("response_time_ms"), tr


ok = tot = 0
for r in range(N):
    for q, must, bad, has in CASES:
        a, ms, tr = ask(q)
        f = []
        if must and not re.search(must, a): f.append(f"thiếu /{must[:30]}/")
        if bad and re.search(bad, a): f.append(f"có /{bad[:30]}/")
        if has and has not in a: f.append(f"thiếu '{has}'")
        tot += 1; ok += not f
        print(f"{'PASS' if not f else 'FAIL'} [{r+1}] {q[:55]:55} {int(ms or 0):5d}ms scoped={tr.get('person_scoped')!r} {f if f else ''}")
        if f or r == 0: print("      ->", a[:220].replace("\n", " ⏎ "))
print(f"== {ok}/{tot}")
