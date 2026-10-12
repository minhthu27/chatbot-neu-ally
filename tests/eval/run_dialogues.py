"""[M0/M1] Chạy bộ hội thoại đa lượt tests/eval/dialogues.json và chấm theo kết quả mong đợi.

    TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/run_dialogues.py http://127.0.0.1:8923/ask OUT.json [--ab]

Mỗi hội thoại dùng 1 session_id riêng, gửi "eval": true (không ghi FAQ log).
--only 37,38 : chỉ chạy các hội thoại có id này.
[int1] --neuai     : gửi ĐÚNG định dạng body NEUAI (session_id cố định theo hội thoại, user, model_id, context) + header X-Client-Key
                     (khóa NEUAI_CLIENT_KEY đọc từ .env, không in). --neuai-raw: như NEUAI đang gọi (session MỚI mỗi câu, không khóa).
--ab : chạy XEN KẼ từng hội thoại 2 lần — BỘ NHỚ BẬT rồi TẮT ("memory_off": true = luồng cũ) — để so cùng thời điểm.
[M2] --login    : đăng nhập (env DLG_EMAIL / DLG_PASSWORD, không in) rồi gửi Bearer; session_id do server cấp
                  (lượt đầu không gửi, các lượt sau dùng session_id trả về). Kỳ vọng như khách legacy.
[M2] --guest-lr : khách khi auth bật (login_required): lượt có "resolved" (câu nối tiếp) đạt khi được mời đăng nhập
                  (meta.needs_login, gợi ý chứa phần resolved nếu có) hoặc là câu "mềm" không bị viết lại; lượt
                  độc lập phải trả lời như thường và KHÔNG bị mời đăng nhập. Kèm --ref LEGACY.json (kết quả chạy
                  khách legacy) để nhận cả câu nối tiếp mà kỳ vọng không ghi "resolved".
Chấm 2 mức: lượt (mọi điều kiện của lượt) và hội thoại (mọi lượt đạt).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

URL, OUT = sys.argv[1], sys.argv[2]
AB = "--ab" in sys.argv
LOGIN = "--login" in sys.argv
NEUAI = "--neuai" in sys.argv
NEUAI_RAW = "--neuai-raw" in sys.argv
GUEST_LR = "--guest-lr" in sys.argv
# --ref FILE (kèm --guest-lr): kết quả chạy khách legacy cùng bộ — lượt legacy đã viết lại = câu nối tiếp
_REF = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else None
REF = {(r["id"], i): bool(t.get("resolved")) for r in (json.load(open(_REF, encoding="utf-8")) if _REF else [])
       for i, t in enumerate(r["turns"])}
_TOK = {}
TRACE_LOG = os.getenv("TRACE_LOG")
# [cq1] DLG_FILE=tests/eval/dialogues_hard.json → chạy bộ khác (mặc định dialogues.json)
DATA = json.load(open(os.getenv("DLG_FILE") or os.path.join(os.path.dirname(__file__), "dialogues.json"),
                      encoding="utf-8"))["dialogues"]
if "--only" in sys.argv:          # [mem4] chạy 1 phần bộ hội thoại
    _ids = {int(x) for x in sys.argv[sys.argv.index("--only") + 1].split(",")}
    DATA = [x for x in DATA if x["id"] in _ids]


def _post(path, body, headers=None):
    base = URL.rsplit("/ask", 1)[0]
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def login():
    j = _post("/auth/login", {"email": os.environ["DLG_EMAIL"], "password": os.environ["DLG_PASSWORD"]})
    _TOK.update(access=j["access_token"], refresh=j["refresh_token"])


def _neuai_key():
    from dotenv import dotenv_values
    return dotenv_values(os.path.join(os.path.dirname(__file__), "..", "..", ".env")).get("NEUAI_CLIENT_KEY") or ""


def ask(q, sid, memory_off):
    pos = os.path.getsize(TRACE_LOG) if TRACE_LOG else 0
    body = {"prompt": q, "eval": True}
    if sid:
        body["session_id"] = sid
    if NEUAI or NEUAI_RAW:            # [int1] định dạng body NEUAI (neu.agent.ts)
        body.update({"model_id": "qwen", "user": "neuai_test_" + (sid or "x")[-8:], "context": ""})
        if NEUAI_RAW:
            body["session_id"], body["user"] = f"neu_{time.time_ns()}", "neu_user"
    if memory_off:
        body["memory_off"] = True
    t = time.time()
    for attempt in range(2):
        hdr = {"Content-Type": "application/json"}
        if LOGIN:
            hdr["Authorization"] = "Bearer " + _TOK["access"]
        if NEUAI:
            hdr["X-Client-Key"] = _NEUAI_KEY
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=hdr)
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                d = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            if LOGIN and e.code == 401 and attempt == 0:      # access hết hạn → refresh 1 lần rồi gửi lại
                j = _post("/auth/refresh", {"refresh_token": _TOK["refresh"]})
                _TOK.update(access=j["access_token"], refresh=j["refresh_token"])
                continue
            raise
    sec = time.time() - t
    tr = {}
    if TRACE_LOG:
        with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            ls = [l for l in f.read().splitlines() if "[TRACE] " in l]
        if ls:
            tr = json.loads(ls[-1].split("[TRACE] ", 1)[1])
    return d, sec, tr


def judge_guest_lr(exp, d, tr, first, ref_followup=False):
    meta = d.get("meta") or {}
    if (exp.get("resolved") or ref_followup) and not first:
        if meta.get("needs_login"):
            sq = meta.get("suggested_question")
            if sq and exp.get("resolved") and exp["resolved"] not in sq:
                return [f"gợi ý {sq!r} không chứa {exp['resolved']!r}"]
            return []
        if tr.get("memory_kind") == "soft" and not meta.get("resolved_question"):
            return []
        return [f"không mời đăng nhập (kind={tr.get('memory_kind')}, resolved={meta.get('resolved_question')!r})"]
    if meta.get("needs_login"):
        return ["mời đăng nhập NHẦM câu độc lập"]
    return judge(exp, d, tr)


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
    for x in exp.get("resolved_not") or []:          # [mem4] câu hiểu lại KHÔNG được chứa (vd văn bản cũ)
        if x in (rq or ""):
            f.append(f"resolved={rq!r} không được chứa {x!r}")
    if exp.get("resolved_any") and not any(x in (rq or "") for x in exp["resolved_any"]):      # [cq1] LLM diễn đạt khác nhau
        f.append(f"resolved={rq!r} không chứa {exp['resolved_any']}")
    if "llm" in exp:                                   # [cq1] có / KHÔNG được gọi LLM viết lại câu
        used = tr.get("memory_kind") == "llm_rewrite" or bool(tr.get("rewrite_ms"))
        if used != bool(exp["llm"]):
            f.append(f"llm_rewrite={'có' if used else 'không'} (mong đợi {'có' if exp['llm'] else 'không'})")
    if exp.get("path_any") and not any(str(tr.get("path") or "").startswith(x) for x in exp["path_any"]):
        f.append(f"path={tr.get('path')}")
    if exp.get("path") and tr.get("path") != exp["path"]:
        f.append(f"path={tr.get('path')}")
    if exp.get("source") and meta.get("source") != exp["source"]:
        f.append(f"source={meta.get('source')}")
    return f


def run(mode, dialogues):
    res = []
    for dlg in dialogues:
        sid = None if LOGIN else f"dlg-{mode}-{dlg['id']}-{uuid.uuid4().hex[:8]}"
        turns = []
        for i, t in enumerate(dlg["turns"]):
            d, sec, tr = ask(t["q"], sid, mode == "OFF")
            if LOGIN:
                sid = d.get("session_id") or sid
            f = (judge_guest_lr(t["expect"], d, tr, i == 0, REF.get((dlg["id"], i), False)) if GUEST_LR
                 else judge(t["expect"], d, tr))
            turns.append({"q": t["q"], "pass": not f, "fails": f, "sec": round(sec, 2), "path": tr.get("path"),
                          "kind": tr.get("memory_kind"), "resolved": (d.get("meta") or {}).get("resolved_question"),
                          "answer": d.get("content_markdown") or d.get("error")})
        ok = all(x["pass"] for x in turns)
        res.append({"id": dlg["id"], "name": dlg["name"], "mode": mode, "pass": ok, "turns": turns})
        bad = "; ".join(f"[{x['q'][:35]}] {x['fails']}" for x in turns if not x["pass"])
        print(f"{'PASS' if ok else 'FAIL'} [{mode}] #{dlg['id']} {dlg['name']}" + (f"  -> {bad}" if bad else ""))
    return res


_NEUAI_KEY = _neuai_key() if NEUAI else ""


def main():
    if LOGIN:
        login()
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
