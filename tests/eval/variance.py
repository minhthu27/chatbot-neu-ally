"""Đánh dấu câu DAO ĐỘNG giữa nhiều lần chạy cùng cấu hình.

    python tests/eval/variance.py run1.json run2.json [run3.json ...] [--out unstable.json]

In: số câu ổn định / dao động, và danh sách câu dao động (path, các câu trả lời khác nhau).
--out: ghi {stt: [answer...]} của câu dao động để compare.py/đọc tay dùng lại.
"""
import json
import re
import sys


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


args = [a for a in sys.argv[1:] if not a.startswith("--")]
out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
if out in args:
    args.remove(out)
runs = [{r["stt"]: r for r in json.load(open(p, encoding="utf-8"))} for p in args]
unstable = {}
for k in sorted(runs[0], key=int):
    answers = [norm(r[k]["answer"]) for r in runs if k in r]
    if len(set(answers)) > 1:
        unstable[k] = answers
        r0 = runs[0][k]
        print(f"=== #{k} [{r0.get('path')}] {len(set(answers))} kiểu trả lời khác nhau / {len(answers)} lần")
        print("Q:", r0["q"])
        for i, a in enumerate(answers, 1):
            print(f"  lần {i}: {a[:250]}")
print(f"\nỔN ĐỊNH {len(runs[0]) - len(unstable)} / DAO ĐỘNG {len(unstable)}: {sorted(unstable, key=int)}")
if out:
    json.dump(unstable, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
