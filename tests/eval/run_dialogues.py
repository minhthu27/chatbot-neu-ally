"""[M0/M1] Chạy bộ hội thoại đa lượt tests/eval/dialogues.json và chấm theo kết quả mong đợi.

    TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/run_dialogues.py http://127.0.0.1:8923/ask OUT.json [--ab]

Mỗi hội thoại dùng 1 session_id riêng, gửi "eval": true (không ghi FAQ log).
--ab : chạy XEN KẼ từng hội thoại 2 lần — BỘ NHỚ BẬT rồi TẮT ("memory_off": true = luồng cũ) — để so cùng thời điểm.
Chấm 2 mức: lượt (mọi điều kiện của lượt) và hội thoại (mọi lượt đạt).
"""
import json
import os
import sys
import time
import urllib.request
import uuid

URL, OUT = sys.argv[1], sys.argv[2]
AB = "--ab" in sys.argv
TRACE_LOG = os.getenv("TRACE_LOG")
DATA = json.load(open(os.path.join(os.path.dirname(__file__), "dialogues.json"), encoding="utf-8"))["dialogues"]


def ask(q, sid, memory_off):
    pos = os.path.getsize(TRACE_LOG) if TRACE_LOG else 0
    body = {"prompt": q, "eval": True, "session_id": sid}
    if memory_off:
        body["memory_off"] = True
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read().decode())
    sec = time.time() - t
    tr = {}
    if TRACE_LOG:
        with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            ls = [l for l in f.read().splitlines() if "[TRACE] " in l]
        if ls:
            tr = json.loads(ls[-1].split("[TRACE] ", 1)[1])
    return d, sec, tr


def judge(exp, d, tr):
    ans = d.get("content_markdown") or d.get("error") or ""
    meta = d.get("meta") or {}
    rq = meta.get("resolved_question")
    f = []
    if exp.get("any") and not any(x in ans for x in exp["any"]):
        f.append(f"thiếu {exp['any']}")
    for x in exp.get("not") or []:
        if x in ans:
            f.append(f"có '{x}'")
    if "resolved" in exp:
        if exp["resolved"] is None and rq:
            f.append(f"KHÔNG được viết lại (đã thành {rq!r})")
        elif exp["resolved"] and exp["resolved"] not in (rq or ""):
            f.append(f"resolved={rq!r} không chứa {exp['resolved']!r}")
    if exp.get("path") and tr.get("path") != exp["path"]:
        f.append(f"path={tr.get('path')}")
    if exp.get("source") and meta.get("source") != exp["source"]:
        f.append(f"source={meta.get('source')}")
    return f


def run(mode, dialogues):
    res = []
    for dlg in dialogues:
        sid = f"dlg-{mode}-{dlg['id']}-{uuid.uuid4().hex[:8]}"
        turns = []
        for t in dlg["turns"]:
            d, sec, tr = ask(t["q"], sid, mode == "OFF")
            f = judge(t["expect"], d, tr)
            turns.append({"q": t["q"], "pass": not f, "fails": f, "sec": round(sec, 2), "path": tr.get("path"),
                          "kind": tr.get("memory_kind"), "resolved": (d.get("meta") or {}).get("resolved_question"),
                          "answer": d.get("content_markdown") or d.get("error")})
        ok = all(x["pass"] for x in turns)
        res.append({"id": dlg["id"], "name": dlg["name"], "mode": mode, "pass": ok, "turns": turns})
        bad = "; ".join(f"[{x['q'][:35]}] {x['fails']}" for x in turns if not x["pass"])
        print(f"{'PASS' if ok else 'FAIL'} [{mode}] #{dlg['id']} {dlg['name']}" + (f"  -> {bad}" if bad else ""))
    return res


def main():
    allres = []
    for dlg in DATA:                          # --ab: xen kẽ BẬT/TẮT theo từng hội thoại
        for m in (["ON", "OFF"] if AB else ["ON"]):
            allres += run(m, [dlg])
    json.dump(allres, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for m in sorted({r["mode"] for r in allres}):
        rs = [r for r in allres if r["mode"] == m]
        nt = sum(len(r["turns"]) for r in rs)
        pt = sum(t["pass"] for r in rs for t in r["turns"])
        print(f"== {m}: hội thoại {sum(r['pass'] for r in rs)}/{len(rs)} · lượt {pt}/{nt}")


if __name__ == "__main__":
    main()
