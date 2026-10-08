"""[M1] Thử tải NHIỀU PHIÊN SONG SONG: N hội thoại (tests/eval/dialogues.json, chỉ hội thoại có câu được giải ngữ cảnh)
chạy cùng lúc, mỗi luồng 1 session_id — kiểm trạng thái hội thoại KHÔNG lẫn giữa các phiên.

    TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/load_dialogues.py http://127.0.0.1:8923/ask [N]
"""
import os
import sys
import threading
import uuid

sys.argv = sys.argv[:1] + [sys.argv[1], os.devnull] + sys.argv[2:]
sys.path.insert(0, os.path.dirname(__file__))
import run_dialogues as RD   # noqa: E402

N = int(sys.argv[3]) if len(sys.argv) > 3 else 10
picked = [d for d in RD.DATA if any(t["expect"].get("resolved") for t in d["turns"])][:N]
results, lock = [], threading.Lock()


def work(dlg):
    sid = f"loaddlg-{dlg['id']}-{uuid.uuid4().hex[:8]}"
    fails = []
    for t in dlg["turns"]:
        d, _, _ = RD.ask(t["q"], sid, False)
        f = RD.judge({k: v for k, v in t["expect"].items() if k != "path"}, d, {})   # trace không tách được theo luồng
        if f:
            fails.append((t["q"], f))
    with lock:
        results.append((dlg["id"], dlg["name"], fails))


ts = [threading.Thread(target=work, args=(d,)) for d in picked]
[t.start() for t in ts]
[t.join() for t in ts]
for i, name, f in sorted(results):
    print(("OK  " if not f else "FAIL") + f" #{i} {name}" + (f"  -> {f}" if f else ""))
ok = sum(not f for _, _, f in results)
print(f"KẾT QUẢ: {ok}/{len(results)} hội thoại song song đúng — {'ĐẠT' if ok == len(results) else 'KHÔNG ĐẠT'}")
