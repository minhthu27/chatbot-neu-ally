"""[s1fix 16/10] Tiến trình CON chạy code do pandas agent (LLM) viết — thay cho exec() ngay trong tiến trình 8018.

Gọi bởi agent_sandbox.py: `python -I agent_sandbox_worker.py`, env rỗng, cwd="/", rlimit (RAM, CPU, không ghi file, không fork).
Sau khi nạp xong module cho phép và nhận DataFrame, hạ RLIMIT_NOFILE xuống fd trống thấp nhất -> mọi open()/socket()
(đọc .env, pd.read_csv('/…'), gọi mạng) đều lỗi EMFILE. Builtins cắt bớt; import chỉ trong danh sách; cấm thuộc tính "_…".

Ngữ nghĩa GIỐNG PythonAstREPLTool._run (langchain_experimental): biến giữ qua các bước (cùng locals); câu lệnh trước câu cuối
chạy exec() và print() của chúng "thoát" ra stdout (ở đây trả về trường "escaped" để tiến trình cha in lại vào stdout của luồng,
run_agent_captured bắt như cũ); câu cuối eval() trong redirect_stdout — khác None thì trả str(giá trị), lỗi eval thì exec lại.

Giao thức (stdin/stdout nhị phân): khung = 4 byte độ dài (big-endian) + dữ liệu. Khung đầu: pickle {"df": DataFrame, "opts": {...}}
(tiến trình cha tin cậy -> con). Các khung sau: JSON {"code": str} -> JSON {"escaped": str, "result": str}.




Sandbox là phòng kín cho LLM viết code. LLM chỉ được cầm bảng dữ liệu và máy tính, 
không được mở tệp, không ra mạng, không gọi lệnh hệ thống.
Hai lớp khóa: lớp một kiểm tra code trước khi chạy (cấm lệnh nguy hiểm). 
Lớp hai là hệ điều hành giới hạn khi chạy (bộ nhớ, thời gian, tệp). 
Một lớp hỏng thì lớp kia vẫn chặn.
"""
import ast
import builtins
import contextlib
import io
import json
import os
import pickle
import resource
import struct
import sys
# chỉ dùng thư viên tính toán
ALLOWED_MODULES = ("pandas", "numpy", "re", "math", "statistics", "datetime", "collections", "itertools", "functools",
                   "decimal", "fractions", "string", "unicodedata", "operator", "json", "difflib")
# Cấm đọc/ghi tệp của pandas, cấm thuộc tính _x 
_BLOCKED_BUILTINS = {"open", "exec", "eval", "compile", "input", "breakpoint", "help", "exit", "quit", "globals", "locals",
                     "vars", "setattr", "delattr", "memoryview", "__import__", "__build_class__", "__loader__", "__spec__"}
# thuộc tính pandas đọc/ghi file hoặc chạy chuỗi biểu thức (đọc file đã bị chặn ở tầng hệ điều hành; đây là lớp thứ hai)
_BLOCKED_ATTR_PREFIX = ("read_", "to_csv", "to_pickle", "to_parquet", "to_excel", "to_json", "to_sql", "to_hdf", "to_feather",
                        "to_stata", "to_html", "to_xml", "to_clipboard", "to_latex", "to_orc", "eval")
MAX_RESULT = 500_000          # đủ lớn để giống công cụ gốc (bản in df.T 1.313 cột ~150k ký tự); chỉ chặn bất thường


class SandboxViolation(Exception):
    pass


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in ALLOWED_MODULES:
        raise ImportError(f"module '{name}' is not allowed")
    return __import__(name, globals, locals, fromlist, level)


def _safe_getattr(obj, name, *default):
    if isinstance(name, str) and name.startswith("_"):
        raise SandboxViolation(f"attribute '{name}' is not allowed")
    return getattr(obj, name, *default)


def _check(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            a = node.attr
            if a.startswith("_") or a.startswith(_BLOCKED_ATTR_PREFIX):
                raise SandboxViolation(f"attribute '{a}' is not allowed")
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            raise SandboxViolation(f"name '{node.id}' is not allowed")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [al.name for al in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if (getattr(node, "level", 0) or 0) or m.split(".")[0] not in ALLOWED_MODULES:
                    raise SandboxViolation(f"module '{m}' is not allowed")


def _read_frame(f):
    h = f.read(4)
    if len(h) < 4:
        return None
    n = struct.unpack(">I", h)[0]
    return f.read(n)


def _write_frame(f, data: bytes):
    f.write(struct.pack(">I", len(data)) + data)
    f.flush()


def _lowest_free_fd() -> int:
    fd = 0
    while True:
        try:
            os.fstat(fd)
        except OSError:
            return fd
        fd += 1


# module pandas/numpy nạp LƯỜI ở lần dùng đầu (đo bằng sys.modules trước/sau ~75 thao tác thường gặp, 16/10) — phải nạp trước khi
# khóa fd, nếu không thao tác đầu tiên lỗi "Too many open files"
_LAZY_MODULES = ("pandas.core.computation.expressions", "numpy.rec", "pandas.core.methods.to_dict",
                 "pandas.core.reshape.reshape", "pandas.io.formats.string", "pandas.core.reshape.pivot",
                 "pandas.core.reshape.melt", "pandas.core.reshape.merge", "pandas.core.reshape.concat", "pandas.core.groupby",
                 "pandas.io.formats.format", "pandas.io.formats.info", "pandas.core.window",
                 "tabulate", "jinja2", "pandas.io.formats.style")          # df.to_markdown() (agent qwen hay dùng), df.style


def _warmup(pd):
    """Chạy thử các thao tác thường gặp trên bảng mẫu để nạp nốt phần nạp lười (lỗi bỏ qua)."""
    import numpy as np
    d = pd.DataFrame({"t": ["Kinh tế", "Luật", None], "n": [2024, 2025, 2025], "g": ["A", "B", "A"], "v": [25.5, None, 27.0]})
    for f in (lambda: str(d), lambda: str(d["v"].max()), lambda: str(d.groupby("g")["v"].agg(["min", "max", "mean", "count"])),
              lambda: str(d[d["t"].str.contains("Kinh", na=False)]), lambda: str(d["t"].unique()), lambda: str(d.describe()),
              lambda: str(d.sort_values("v").head()), lambda: str(d.value_counts("g")), lambda: str(d.nlargest(2, "v")),
              lambda: str(d.pivot_table(index="n", columns="g", values="v", aggfunc="max")), lambda: str(d.to_dict("records")),
              lambda: str(d.merge(d, on="g").shape), lambda: str(d.query("n == 2025")), lambda: str(d.loc[d["v"].idxmax()]),
              lambda: str(d.iloc[0]), lambda: str(d.T), lambda: str(d.melt()), lambda: str(pd.concat([d, d])),
              lambda: str(d.set_index("n").sort_index()), lambda: str(d["v"].diff()), lambda: str(d.isna().sum()),
              lambda: str(d.corr(numeric_only=True)), lambda: str(d["t"].str.split().str[-1]), lambda: str(np.mean([1, 2])),
              lambda: str(d.to_string()), lambda: str(d.nunique()), lambda: str(d.rolling(2).mean(numeric_only=True)),
              lambda: str(pd.to_numeric(d["v"], errors="coerce").sum()), lambda: str(d.apply(lambda r: r["n"], axis=1)),
              lambda: d.to_markdown(), lambda: str(d.style)):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                f()
        except Exception:
            pass


def run_code(query: str, g: dict, loc: dict) -> dict:
    """Bản sao PythonAstREPLTool._run (sanitize_input đã làm ở tiến trình cha)."""
    escaped = io.StringIO()
    try:
        tree = ast.parse(query)
        _check(tree)
        module = ast.Module(tree.body[:-1], type_ignores=[])
        with contextlib.redirect_stdout(escaped):
            exec(ast.unparse(module), g, loc)  # noqa: S102 — trong tiến trình con cách ly
        module_end_str = ast.unparse(ast.Module(tree.body[-1:], type_ignores=[]))
        io_buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(io_buffer):
                ret = eval(module_end_str, g, loc)  # noqa: S307
                result = io_buffer.getvalue() if ret is None else str(ret)
        except Exception:
            with contextlib.redirect_stdout(io_buffer):
                exec(module_end_str, g, loc)  # noqa: S102
            result = io_buffer.getvalue()
    except MemoryError:
        result = "MemoryError: sandbox memory limit"
    except Exception as e:  # noqa: BLE001 — giống công cụ gốc: lỗi thành Observation
        result = "{}: {}".format(type(e).__name__, str(e))
    return {"escaped": escaped.getvalue()[:MAX_RESULT], "result": result[:MAX_RESULT]}


def main():
    fin, fout = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = io.TextIOWrapper(io.BytesIO())       # print() lạc không làm hỏng khung giao thức
    import pandas as pd
    for m in ALLOWED_MODULES:                         # nạp TRƯỚC khi khóa fd (import sau đó không mở được file)
        __import__(m)
    for m in _LAZY_MODULES:
        try:
            __import__(m)
        except Exception:
            pass
    _warmup(pd)
    _write_frame(fout, b'{"ready": true}')
    init = _read_frame(fin)
    if init is None:
        return
    payload = pickle.loads(init)                      # noqa: S301 — dữ liệu từ tiến trình cha (tin cậy)
    for k, v in (payload.get("opts") or {}).items():
        try:
            pd.set_option(k, v)
        except Exception:
            pass
    safe = {k: getattr(builtins, k) for k in dir(builtins) if k not in _BLOCKED_BUILTINS and not k.startswith("_")}
    safe["__import__"] = _safe_import
    safe["getattr"] = _safe_getattr
    g = {"__builtins__": safe}
    loc = {"df": payload["df"]}
    n = _lowest_free_fd()
    resource.setrlimit(resource.RLIMIT_NOFILE, (n, n))
    while True:
        frame = _read_frame(fin)
        if frame is None:
            return
        req = json.loads(frame.decode("utf-8"))
        _write_frame(fout, json.dumps(run_code(req.get("code") or "", g, loc), ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
