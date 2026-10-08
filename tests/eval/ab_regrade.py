"""Chấm lại kết quả A/B đã lưu bằng hàm grade() hiện tại (không gọi lại hệ thống). Dùng: ab_regrade.py IN.json"""
import json, re, statistics, sys, types
from collections import Counter
src = open(__file__.replace("ab_regrade.py", "ab_table_vs_rag.py"), encoding="utf-8").read()
head = src[:src.index("# ---------------------------------------------------------------- dựng hệ thống")]
mod = types.ModuleType("ab"); mod.__file__ = __file__.replace("ab_regrade.py", "ab_table_vs_rag.py"); sys.argv = [sys.argv[0], "/dev/null"] + sys.argv[1:]
exec(compile(head, "ab_head", "exec"), mod.__dict__)
IN = sys.argv[2]
R = json.load(open(IN, encoding="utf-8"))
cases = json.load(open(mod.CASES_PATH, encoding="utf-8"))
for r in R:
    r.update(mod.grade(cases[r["i"]], r["answer"]))
json.dump(R, open(IN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
MODES = ["A", "B", "A2"]
pct = lambda xs: f"{100*sum(xs)/len(xs):.0f}% ({sum(xs)}/{len(xs)})"
for g in sorted({r["group"] for r in R}) + ["TỔNG"]:
    print(g.ljust(22), "  ".join(f"{m}: {pct([r['pass'] for r in R if r['mode']==m and (g=='TỔNG' or r['group']==g)]):>12}" for m in MODES))
for m in MODES:
    s = sorted(r["sec"] for r in R if r["mode"] == m); l = [r["llm_calls"] for r in R if r["mode"] == m]
    print(f"{m}: p50={statistics.median(s):.2f}s p95={s[int(.95*(len(s)-1))]:.2f}s LLM TB={statistics.mean(l):.2f} 0-LLM={sum(x==0 for x in l)}/{len(l)}",
          dict(Counter(x for r in R if r["mode"] == m for x in r["modes"])))
