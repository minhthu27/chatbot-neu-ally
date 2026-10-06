"""[GĐ-B3] Thử tải: gửi N câu SONG SONG (eval:true) và kiểm tra không có log server
lọt vào câu trả lời, đồng thời log server vẫn ghi đủ.

    python tests/eval/load_test.py http://127.0.0.1:8923/ask <log server> [số luồng]
"""
import json
import os
import sys
import threading
import time
import urllib.request
import uuid

URL, LOG = sys.argv[1], sys.argv[2]
N = int(sys.argv[3]) if len(sys.argv) > 3 else 8
QUESTIONS = [
    "Chỉ tiêu tuyển sinh ngành Công nghệ thông tin thay đổi thế nào qua các năm 2023 2024 2025?",
    "Ngành nào có điểm chuẩn cao nhất năm 2024?",
    "Điểm chuẩn ngành Ngôn ngữ Anh năm 2024",
    "Năm nào ngành Ngôn ngữ Anh có nhiều nhóm XTKH nhất?",
    "Chỉ tiêu ngành Kinh tế quốc tế qua các năm",
    "Ngành Quản trị kinh doanh có tổ hợp môn xét tuyển nào?",
    "Sinh viên bị kỷ luật ở mức nào thì không được xét học bổng?",
    "Kinh nghiệm làm việc của TS. Nguyễn Quang Huy trường Công nghệ",
    "Điểm chuẩn ngành Quản lý công các năm gần đây biến động thế nào?",
    "Điều kiện xét học bổng khuyến khích học tập là gì?",
]
LEAK_MARKERS = ("[table branch]", "[probe_rag]", "[matcher]", "[B5]", "[B1]", "[FIX-2]",
                "[fallback]", "[N1.5", "⚠️", "[TRACE]", "[WARN ")
results = [None] * N


def worker(i):
    q = QUESTIONS[i % len(QUESTIONS)]
    body = json.dumps({"prompt": q, "eval": True, "session_id": "load-" + uuid.uuid4().hex}).encode()
    req = urllib.request.Request(URL, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            ans = json.loads(r.read().decode()).get("content_markdown", "")
    except Exception as e:
        ans = f"__ERROR__ {e}"
    results[i] = (q, ans, round(time.time() - t, 1))


size0 = os.path.getsize(LOG)
threads = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
for t in threads:
    t.start()
for t in threads:
    t.join()
time.sleep(2)   # [TRACE] được ghi SAU khi response gửi đi
with open(LOG, "rb") as f:     # offset tính theo BYTE (log tiếng Việt nhiều byte/ký tự)
    f.seek(size0)
    new_log = f.read().decode("utf-8", errors="replace")
bad = 0
for q, ans, sec in results:
    leak = [m for m in LEAK_MARKERS if m in ans]
    err = ans.startswith("__ERROR__")
    bad += bool(leak or err)
    print(f"{'LỖI' if (leak or err) else 'OK '} {sec:5}s {q[:60]!r} {('LỌT: ' + str(leak)) if leak else ''}"
          f"{ans[:120] if err else ''}")
n_trace = new_log.count("[TRACE]")
n_branch = new_log.count("[table branch]")
print(f"\nLog server: {n_trace} dòng [TRACE] (mong đợi {N}), {n_branch} dòng [table branch]")
print("KẾT QUẢ:", "ĐẠT" if bad == 0 and n_trace >= N else "KHÔNG ĐẠT")
