"""[s1fix 16/10] Sandbox cho pandas agent: code do LLM viết chạy trong TIẾN TRÌNH CON thay vì exec() trong tiến trình 8018.

tách sandbox làm hai phần, chạy ở hai tiến trình. 
- Phần quản lý nằm trong máy chủ (file này): nó khởi tạo tiến trình con, đặt giới hạn và canh thời gian. 
- Phần thi hành: tiến trình con riêng (worker), nơi code của LLM thực sự chạy, 
và tiến trình này bị tước quyền mở tệp, mở mạng, tạo tiến trình. 

=> Nhờ tách như vậy, nếu code của LLM sai, lặp vô hạn hoặc cố làm điều nguy hiểm, chỉ tiến trình con bị hủy, 
còn máy chủ chatbot vẫn hoạt động bình thường


Trước đây: create_pandas_dataframe_agent(allow_dangerous_code=True) -> PythonAstREPLTool exec() code của LLM ngay trong
tiến trình API (đọc được os.environ có khóa LLM/JWT, đọc/ghi mọi file, mở mạng). Prompt injection qua câu hỏi hoặc dữ liệu
bảng có thể khiến LLM viết code như vậy.

Nay: mỗi lần chạy agent dùng MỘT tiến trình con riêng (agent_sandbox_worker.py) — giữ biến qua các bước như REPL gốc, bị hủy
khi agent xong. Tiến trình con: env rỗng, cwd "/", RLIMIT_AS / RLIMIT_CPU / RLIMIT_FSIZE=0 / RLIMIT_NPROC=0, và tự hạ
RLIMIT_NOFILE sau khi nạp xong -> không mở được file hay socket. Timeout từng bước -> kill. Kho tiến trình con dựng sẵn
(pandas đã import) để không cộng ~0,3 s vào mỗi câu.

Cấu hình general_config.json khóa "agent_sandbox" (đọc mỗi lần): enabled (mặc định true), mem_mb, cpu_s, step_timeout_s,
prewarm. enabled=false -> công cụ gốc (chỉ để quay lui khẩn cấp).
"""
import json
import os
import pickle
import resource
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

from langchain_experimental.tools.python.tool import PythonAstREPLTool, sanitize_input

WORKER = str(Path(__file__).resolve().parent / "agent_sandbox_worker.py")
DEFAULTS = {"enabled": True, "mem_mb": 1024, "cpu_s": 30, "step_timeout_s": 20, "prewarm": 1}   # ~78 MB RAM / tiến trình chờ
_CHILD_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_MAX_THREADS": "1",
              "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}
_PD_OPTS = ("display.max_columns", "display.width", "display.max_colwidth", "display.max_rows")


def cfg() -> dict:
    try:
        from general_config import get_config
        c = get_config().get("agent_sandbox") or {}
        c = c if isinstance(c, dict) else {}
    except Exception:
        c = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in c.items() if k in DEFAULTS})
    return out

# Giới hạn tài nguyên
def _limits(mem_mb: int, cpu_s: int):
    def f():
        os.setsid()                                   # nhóm tiến trình riêng: kill cả nhóm khi timeout
        b = int(mem_mb) << 20
        resource.setrlimit(resource.RLIMIT_AS, (b, b))
        resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_s), int(cpu_s)))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return f


class _Worker:
    def __init__(self, c: dict):
        self.p = subprocess.Popen([sys.executable, "-I", WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=dict(_CHILD_ENV), cwd="/",
                                  preexec_fn=_limits(c["mem_mb"], c["cpu_s"]), close_fds=True)
        self.ready = False
        self.lock = threading.Lock()

    def _read(self, timeout: float) -> Optional[bytes]:
        out: list = []

        def rd():
            try:
                h = self.p.stdout.read(4)
                if len(h) == 4:
                    out.append(self.p.stdout.read(struct.unpack(">I", h)[0]))
            except Exception:
                pass
        t = threading.Thread(target=rd, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive() or not out:
            return None
        return out[0]

    def _write(self, data: bytes):
        self.p.stdin.write(struct.pack(">I", len(data)) + data)
        self.p.stdin.flush()

    def wait_ready(self, timeout: float = 15.0) -> bool:
        if not self.ready:
            self.ready = self._read(timeout) == b'{"ready": true}'
        return self.ready

    def start(self, df, opts: dict, timeout: float) -> bool:
        if not self.wait_ready(timeout):
            return False
        self._write(pickle.dumps({"df": df, "opts": opts}, protocol=pickle.HIGHEST_PROTOCOL))
        return True

    def run(self, code: str, timeout: float) -> Optional[dict]:
        with self.lock:
            if self.p.poll() is not None:
                return None
            try:
                self._write(json.dumps({"code": code}, ensure_ascii=False).encode("utf-8"))
            except Exception:
                return None
            raw = self._read(timeout)
            if raw is None:
                self.kill()
                return None
            return json.loads(raw.decode("utf-8"))

    def alive(self) -> bool:
        return self.p.poll() is None

    def kill(self):
        try:
            os.killpg(self.p.pid, 9)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass
        try:
            self.p.wait(timeout=2)
        except Exception:
            pass


class _Pool:
    """Tiến trình con dựng sẵn (chưa có dữ liệu). Mỗi worker chỉ dùng cho MỘT lần chạy agent rồi hủy."""

    def __init__(self):
        self.lock = threading.Lock()
        self.idle: list = []

    def _refill(self):
        c = cfg()
        with self.lock:
            need = max(0, int(c["prewarm"]) - len(self.idle))
        for _ in range(need):
            try:
                w = _Worker(c)
            except Exception as e:
                print(f"⚠️  [agent_sandbox] không dựng được tiến trình con: {e}", file=sys.stderr)
                return
            with self.lock:
                self.idle.append(w)

    def refill_async(self):
        threading.Thread(target=self._refill, daemon=True).start()

    def get(self) -> _Worker:
        w = None
        with self.lock:
            while self.idle and w is None:
                cand = self.idle.pop(0)
                if cand.alive():
                    w = cand
                else:
                    cand.kill()
        if w is None:
            w = _Worker(cfg())
        self.refill_async()
        return w


POOL = _Pool()
STATS = {"workers": 0, "steps": 0, "timeouts": 0, "violations": 0, "start_fail": 0}

# Bước 3: Sanbox       Thay công cụ chạy code bằng bản cô lập
class SandboxedPythonAstREPLTool(PythonAstREPLTool):
    """Cùng tên/mô tả/đầu vào với python_repl_ast; code chạy trong tiến trình con. Observation giống công cụ gốc;
    print() của các câu lệnh trước câu cuối được in lại ra stdout của luồng (run_agent_captured bắt như cũ)."""

    _worker: Any = None

    def _ensure(self):
        if self._worker is not None and self._worker.alive():
            return self._worker
        import pandas as pd
        c = cfg()
        w = POOL.get()
        opts = {}
        try:                                          # MỌI tùy chọn display.* để bản in giống hệt tiến trình API
            from pandas._config.config import _registered_options
            keys = [k for k in _registered_options if k.startswith("display.")]
        except Exception:
            keys = list(_PD_OPTS)
        for k in keys:
            try:
                opts[k] = pd.get_option(k)
            except Exception:
                pass
        if not w.start((self.locals or {}).get("df"), opts, timeout=float(c["step_timeout_s"])):
            w.kill()
            STATS["start_fail"] += 1
            raise RuntimeError("sandbox worker failed to start")
        STATS["workers"] += 1
        print(f"[agent_sandbox] tiến trình con pid={w.p.pid} (lần {STATS['workers']}, bước {STATS['steps']}, "
              f"timeout {STATS['timeouts']}, chặn {STATS['violations']})", file=sys.stderr)
        object.__setattr__(self, "_worker", w)
        return w

    def _run(self, query: str, run_manager=None) -> str:
        try:
            if self.sanitize_input:
                query = sanitize_input(query)
            w = self._ensure()
        except Exception as e:
            return "{}: {}".format(type(e).__name__, str(e))
        STATS["steps"] += 1
        res = w.run(query, timeout=float(cfg()["step_timeout_s"]))
        if res is None:
            STATS["timeouts"] += 1
            object.__setattr__(self, "_worker", None)
            return "TimeoutError: code execution exceeded the sandbox time/CPU limit"
        if "SandboxViolation" in (res.get("result") or "")[:40]:
            STATS["violations"] += 1
            print(f"[agent_sandbox] chặn: {res['result'][:160]}", file=sys.stderr)
        if res.get("escaped"):
            sys.stdout.write(res["escaped"])          # như exec() gốc: thoát ra stdout (luồng hiện tại bị redirect)
        return res.get("result") or ""

    def close(self):
        w = self._worker
        object.__setattr__(self, "_worker", None)
        if w is not None:
            w.kill()


def install(agent_executor) -> bool:
    """Thay python_repl_ast của AgentExecutor bằng bản sandbox (cùng tên + locals). False nếu tắt bằng cấu hình."""
    if not cfg()["enabled"]:
        return False
    tools = list(agent_executor.tools)
    for i, t in enumerate(tools):
        if isinstance(t, PythonAstREPLTool) and not isinstance(t, SandboxedPythonAstREPLTool):
            tools[i] = SandboxedPythonAstREPLTool(locals=t.locals, globals={}, name=t.name,
                                                  description=t.description, sanitize_input=t.sanitize_input)
    agent_executor.tools = tools
    return True


def close(agent_executor):
    for t in getattr(agent_executor, "tools", []) or []:
        if isinstance(t, SandboxedPythonAstREPLTool):
            t.close()
