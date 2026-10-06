import json, re, sys

b = {r["stt"]: r for r in json.load(open(sys.argv[1], encoding="utf-8"))}
a = {r["stt"]: r for r in json.load(open(sys.argv[2], encoding="utf-8"))}
NO_INFO = re.compile(r"không có thông tin|chưa có (dữ liệu|thông tin)|không tìm thấy", re.I)


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


same = changed = 0
tb = ta = 0.0
for k in sorted(a, key=int):
    x, y = b.get(k), a[k]
    if not x:
        continue
    tb += x["sec"]; ta += y["sec"]
    if norm(x["answer"]) == norm(y["answer"]):
        same += 1
        continue
    changed += 1
    flag = ""
    if NO_INFO.search(y["answer"]) and not NO_INFO.search(x["answer"]):
        flag = "  <<< MỚI NÓI 'KHÔNG CÓ'"
    elif NO_INFO.search(x["answer"]) and not NO_INFO.search(y["answer"]):
        flag = "  >>> HẾT 'KHÔNG CÓ'"
    print(f"=== #{k} [{x['nhom']}] direct={y.get('direct')} {x['sec']}s -> {y['sec']}s{flag}")
    print("Q:", y["q"])
    print("TRƯỚC:", norm(x["answer"])[:400])
    print("SAU  :", norm(y["answer"])[:400])
    print()
n = same + changed
print(f"TỔNG {n} câu: giống {same}, khác {changed} | thời gian {tb:.0f}s -> {ta:.0f}s")
