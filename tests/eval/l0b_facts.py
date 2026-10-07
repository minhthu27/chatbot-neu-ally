"""[L0b] Bộ hồi quy câu HỌC PHÍ + câu DẠNG BẢNG ở văn bản khác, chấm theo DỮ KIỆN BẮT BUỘC đối chiếu văn bản gốc
(QĐ 985/QĐ-ĐHKTQD; Thông tin tuyển sinh 2026; QĐ 2269 văn thư; QĐ 830 thi; QĐ 981 một cửa).

    TRACE_LOG=$PWD/api8923_dev.log .venv/bin/python tests/eval/l0b_facts.py http://127.0.0.1:8923/ask out.json [--ab]

--ab : A/B XEN KẼ — mỗi câu hỏi 2 lần liền nhau: cờ L0b BẬT, rồi TẮT (gửi "ab_off", chỉ có tác dụng với eval nội bộ).
Danh sách câu = tests/eval/subset_hocphi.csv (cột Cau_hoi); điều kiện chấm ở CHECKS bên dưới (theo STT).
"""
import csv
import json
import os
import re
import sys
import time
import urllib.request
import uuid

URL, OUT = sys.argv[1], sys.argv[2]
AB = "--ab" in sys.argv
TRACE_LOG = os.getenv("TRACE_LOG")
CSV = os.path.join(os.path.dirname(__file__), "subset_hocphi.csv")
L0B_FLAGS = ["enable_abbreviation_patterns", "enable_router_column_fallback",
             "enable_section_labels", "enable_table_expansion"]

NO_INFO = r"(?i)(hệ thống|chúng tôi)[^.\n]{0,30}chưa có (dữ liệu|thông tin)"
WRONG_770 = r"(?i)(chất lượng cao|clc|pohe|tiên tiến)[^.\n]{0,90}770\.000"
# (loại, giá trị): any = chứa ÍT NHẤT 1 trong danh sách; re = khớp regex; not_re = KHÔNG khớp regex
CHECKS = {
    1: [("any", ["770.000"]), ("not_re", WRONG_770), ("not_re", NO_INFO)],
    2: [("any", ["880.000"]), ("not_re", NO_INFO)],
    3: [("any", ["770.000"]), ("not_re", WRONG_770), ("not_re", NO_INFO)],
    4: [("any", ["880.000"]), ("not_re", NO_INFO)],
    5: [("any", ["880.000"]), ("not_re", NO_INFO)],
    6: [("any", ["55 triệu", "5.500.000"]), ("not_re", r"(?i)chất lượng cao[^.\n]{0,60}770\.000")],
    7: [("any", ["71 triệu", "7.100.000"])],
    8: [("any", ["55 triệu", "5.500.000"])],
    9: [("any", ["54 triệu"])],
    10: [("any", ["56,5"])],
    11: [("any", ["53 triệu"])],
    12: [("any", ["880.000"])],
    13: [("any", ["770.000"]), ("any", ["880.000"])],
    14: [("re", r"2\s*%?\s*(đến|–|-|tới)\s*6\s*%"), ("not_re", NO_INFO)],
    15: [("any", ["71 triệu", "7.100.000"]), ("not_re", NO_INFO)],
    16: [("any", ["55 triệu"]), ("not_re", r"(?i)esom[^.\n]{0,40}60 triệu")],
    17: [("re", r"0?1/0?8/2026|01 tháng 8 năm 2026|1 tháng 8 năm 2026")],
    18: [("any", ["54 triệu"])],
    19: [("any", ["3%"]), ("any", ["97%"])],
    20: [("any", ["9.5", "9,5"])],
    21: [("any", ["6,0", "6.0"])],
    22: [("any", ["5,5", "5.5"])],
    23: [("re", r"\b50\b")],
    24: [("any", ["QLĐT"])],
    25: [("any", ["TCKT"])],
    26: [("re", r"\bNQ\b")],
    27: [("re", r"(?i)một cửa")],
    28: [("re", r"(?i)trưởng bộ môn")],
    29: [("re", r"(?i)hướng dẫn hoàn thiện hồ sơ")],
    30: [("re", r"(?i)vĩnh viễn")],
    31: [("re", r"(?i)phòng tài chính[ -–]*kế toán|tckt")],
}


def ask(q, ab_off=None):
    pos = os.path.getsize(TRACE_LOG) if TRACE_LOG else 0
    payload = {"prompt": q, "eval": True, "session_id": "l0b-" + uuid.uuid4().hex}
    if ab_off:
        payload["ab_off"] = ab_off
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read().decode())
    sec = time.time() - t
    trace = {}
    if TRACE_LOG:
        with open(TRACE_LOG, encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            lines = [l for l in f.read().splitlines() if "[TRACE] " in l]
        if lines:
            trace = json.loads(lines[-1].split("[TRACE] ", 1)[1])
    return d, sec, trace


def judge(stt, ans):
    fails = []
    for kind, val in CHECKS.get(stt, []):
        if kind == "any" and not any(v in ans for v in val):
            fails.append(f"thiếu {val}")
        elif kind == "re" and not re.search(val, ans):
            fails.append(f"không khớp /{val}/")
        elif kind == "not_re" and re.search(val, ans):
            fails.append(f"KHÔNG được có /{val[:40]}…/")
    return fails


def main():
    rows = list(csv.DictReader(open(CSV, encoding="utf-8")))
    modes = [("ON", None), ("OFF", L0B_FLAGS)] if AB else [("ON", None)]
    out, score = [], {m: 0 for m, _ in modes}
    for r in rows:
        stt, q = int(r["STT"]), r["Cau_hoi"]
        for mode, off in modes:
            d, sec, tr = ask(q, off)
            ans = d.get("content_markdown") or d.get("error") or ""
            fails = judge(stt, ans)
            score[mode] += not fails
            out.append({"stt": stt, "nhom": r["Nhom"], "q": q, "mode": mode, "pass": not fails, "fails": fails,
                        "sec": round(sec, 1), "path": tr.get("path"), "ctx_chars": tr.get("rag_context_chars"),
                        "table_expansion": tr.get("table_expansion"), "answer": ans})
            print(f"{'PASS' if not fails else 'FAIL'} [{mode}] #{stt} {q}  ({sec:.1f}s, path={tr.get('path')}, "
                  f"ctx={tr.get('rag_context_chars')})" + ("" if not fails else f"  -> {fails}"))
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = len(rows)
    print("== " + "  ".join(f"{m}: {score[m]}/{n}" for m in score))


if __name__ == "__main__":
    main()
