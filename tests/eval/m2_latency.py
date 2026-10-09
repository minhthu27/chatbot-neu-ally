"""[M2] Độ trễ thêm của M2.

Phần 1 (trong tiến trình, không cần máy chủ): thời gian các bước M2 thêm vào /ask —
  auth TẮT: principal_from_request (chỉ kiểm cờ); auth BẬT: không Bearer, có Bearer (verify JWT + đọc user),
  ensure_session, đưa lượt vào hàng đợi ghi nền.
Phần 2 (HTTP, máy chủ auth BẬT): câu 0-LLM (direct / từ chối / đã duyệt) trong baseline, hỏi XEN KẼ khách ↔ Bearer,
  so p50/p95 meta.response_time_ms và thời gian tường.

    MEMORY_DATA_DIR=$PWD/data/memory_test .venv/bin/python tests/eval/m2_latency.py [http://127.0.0.1:8923 BASELINE.json N]
"""
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def part1():
    from flask import Flask
    import auth_api
    from memory.auth import hash_password
    tmp = tempfile.mkdtemp()
    cfg = {"memory": {"enable_auth": False}}
    auth_api.init(lambda: cfg)
    app = Flask("lat")
    out = {}

    def bench(name, fn, n=3000):
        fn()
        t = []
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            t.append((time.perf_counter() - t0) * 1000)
        out[name] = (round(statistics.median(t), 4), round(pct(t, 95), 4))

    with mock.patch.dict(os.environ, {"MEMORY_AUTH_ENABLE": "", "MEMORY_JWT_SECRET": "s" * 48,
                                      "MEMORY_DATA_DIR": tmp}):
        with app.test_request_context(headers={"Authorization": "Bearer abc"}):
            bench("auth TẮT: principal_from_request (có header)", auth_api.principal_from_request)
        cfg["memory"]["enable_auth"] = True
        svc, prov = auth_api.service()
        u = svc.store.create_user("lat@st.neu.edu.vn", hash_password("x" * 12))
        tok = svc.issue_access(u)
        with app.test_request_context():
            bench("auth BẬT: khách (không Bearer)", auth_api.principal_from_request)
        with app.test_request_context(headers={"Authorization": f"Bearer {tok}"}):
            bench("auth BẬT: Bearer (verify JWT + user)", auth_api.principal_from_request)
        sid = svc.store.ensure_session(u["_id"], None, "q")["_id"]
        bench("ensure_session (phiên có sẵn)", lambda: svc.store.ensure_session(u["_id"], sid, "q"))
        w = auth_api.writer()
        k = iter(range(10 ** 9))
        bench("writer.submit (đưa vào hàng đợi)", lambda: w.submit(f"k{next(k)}", lambda: None), n=900)
        w.flush(5)
    return out


def part2(api, baseline, n):
    import urllib.request
    creds = json.loads((BASE / "data" / "memory_test_creds.json").read_text())
    rows = json.load(open(baseline, encoding="utf-8"))
    qs = [r["q"] for r in rows if r.get("direct") or (r.get("path") or "").startswith("refused")
          or r.get("path") == "approved"]

    def call(path, body, tok=None):
        h = {"Content-Type": "application/json"}
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        req = urllib.request.Request(api + path, data=json.dumps(body).encode(), headers=h)
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read().decode())
        return d, (time.time() - t0) * 1000

    tok = call("/auth/login", {"email": "sec.a@st.neu.edu.vn", "password": creds["a"]})[0]["access_token"]
    res = {"guest": {"srv": [], "wall": []}, "bearer": {"srv": [], "wall": []}}
    t_tok = time.time()
    for _ in range(n):
        for q in qs:
            if time.time() - t_tok > 600:
                tok = call("/auth/login", {"email": "sec.a@st.neu.edu.vn", "password": creds["a"]})[0]["access_token"]
                t_tok = time.time()
            for mode in ("guest", "bearer"):
                body = {"prompt": q, "eval": True}
                d, wall = call("/ask", body, tok if mode == "bearer" else None)
                res[mode]["srv"].append(float((d.get("meta") or {}).get("response_time_ms") or 0))
                res[mode]["wall"].append(wall)
    return len(qs), {m: {k: (round(statistics.median(v), 1), round(pct(v, 95), 1)) for k, v in x.items()}
                     for m, x in res.items()}


if __name__ == "__main__":
    print("== Phần 1 (ms, p50 / p95)")
    for k, v in part1().items():
        print(f"  {k}: {v[0]} / {v[1]}")
    if len(sys.argv) > 2:
        nq, r = part2(sys.argv[1].rstrip("/"), sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3)
        print(f"== Phần 2: {nq} câu 0-LLM, xen kẽ khách ↔ Bearer (ms, p50 / p95)")
        for m, x in r.items():
            print(f"  {m}: server {x['srv'][0]} / {x['srv'][1]} · tường {x['wall'][0]} / {x['wall'][1]}")
