"""[L0-MODEL-SWITCH 07/10] So 2 lần eval (vd qwen2.5 after_gdB8 vs vLLM): đường 0-LLM phải GIỐNG HỆT;
thống kê lỗi/chữ Hán/<think>/'không có'/độ trễ theo đường.
Dùng: .venv/bin/python tests/eval/l0_compare.py OLD.json NEW.json [NEW2.json ...]"""
import json, re, sys, collections

CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")
NO_INFO = re.compile(r"(chưa có|không có|không tìm thấy)\s+(thông tin|dữ liệu)", re.I)


def path_of(r):
    if r.get("source") == "approved":
        return "approved"
    if r.get("direct"):
        return "direct"
    return r.get("path") or "?"


def zero_llm(r):
    p = path_of(r)
    return p in ("approved", "direct") or p.startswith("refused") or (r.get("sec") or 0) <= 0.8


def q(a, p):
    a = sorted(a)
    return a[min(len(a) - 1, int(round(p * (len(a) - 1))))] if a else 0


def main(old_f, *new_fs):
    old = {r["stt"]: r for r in json.load(open(old_f))}
    for nf in new_fs:
        new = {r["stt"]: r for r in json.load(open(nf))}
        print(f"\n######## {nf} vs {old_f}")
        diff0, err, cjk, think, noinfo = [], [], [], [], []
        for k, o in old.items():
            n = new.get(k)
            if not n:
                err.append((k, "thiếu")); continue
            a = n.get("answer") or ""
            if not a or a.startswith("ERROR") or "Đã có lỗi xảy ra" in a:
                err.append((k, a[:80]))
            if CJK.search(a): cjk.append(k)
            if "<think>" in a: think.append(k)
            if NO_INFO.search(a) and not NO_INFO.search(o.get("answer") or ""): noinfo.append(k)
            if zero_llm(o) and (o.get("answer") != a):
                diff0.append((k, path_of(o), path_of(n), (o.get("answer") or "")[:90], a[:90]))
        print(f"lỗi={len(err)} {err[:5]} | chữ Hán={cjk} | <think>={think} | MỚI nói 'không có'={noinfo}")
        print(f"đường 0-LLM (theo bản cũ) khác câu chữ: {len(diff0)}")
        for d in diff0:
            print(f"  #{d[0]} {d[1]}->{d[2]}\n     CŨ : {d[3]!r}\n     MỚI: {d[4]!r}")
        by = collections.defaultdict(list)
        for r in new.values():
            by[path_of(r)].append(r.get("sec") or 0)
        byo = collections.defaultdict(list)
        for r in old.values():
            byo[path_of(r)].append(r.get("sec") or 0)
        print("độ trễ theo đường (giây)  MỚI p50/p95 (n)  |  CŨ p50/p95 (n)")
        for p in sorted(set(by) | set(byo), key=lambda x: -len(by.get(x, []))):
            print(f"  {p:30s} {q(by.get(p, []), .5):6.2f}/{q(by.get(p, []), .95):6.2f} ({len(by.get(p, []))})"
                  f"  |  {q(byo.get(p, []), .5):6.2f}/{q(byo.get(p, []), .95):6.2f} ({len(byo.get(p, []))})")


if __name__ == "__main__":
    main(*sys.argv[1:])
