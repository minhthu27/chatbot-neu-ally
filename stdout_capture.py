"""[GĐ-B3] Bắt stdout THEO TỪNG LUỒNG (thay cho contextlib.redirect_stdout).

contextlib.redirect_stdout đổi sys.stdout cho CẢ tiến trình. Flask chạy nhiều luồng
=> trong lúc request A đang bắt stdout của agent, log print() của request B
("[table branch] ...") rơi vào buffer của A và lọt vào câu trả lời của A (đã gặp:
baseline câu #16). PythonAstREPLTool của LangChain cũng tự gọi redirect_stdout bên
trong -> 2 luồng xen kẽ có thể khôi phục sai thứ tự, để sys.stdout kẹt ở 1 StringIO.

Cách làm: thay sys.stdout MỘT LẦN bằng proxy; mỗi luồng có ngăn xếp buffer riêng
(threading.local). Luồng không bắt gì -> ghi ra stdout thật. Lồng nhau giữ đúng ngữ
nghĩa cũ: buffer trong cùng nhận nội dung, buffer ngoài KHÔNG thấy (extract_grounded_answer
dựa vào điều này).
"""
import contextlib
import sys
import threading


class ThreadLocalStdout:
    def __init__(self, real):
        self._real = real
        self._local = threading.local()

    def _target(self):
        stack = getattr(self._local, "stack", None)
        return stack[-1] if stack else self._real

    def write(self, s):
        return self._target().write(s)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        try:
            self._target().flush()
        except Exception:
            pass

    def __getattr__(self, name):
        # fileno, encoding, isatty, buffer... -> stdout thật
        return getattr(self._real, name)

    @contextlib.contextmanager
    def capture(self, target):
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = self._local.stack = []
        stack.append(target)
        try:
            yield target
        finally:
            # Gỡ đúng phần tử của mình (không pop mù quáng)
            for i in range(len(stack) - 1, -1, -1):
                if stack[i] is target:
                    del stack[i]
                    break


_install_lock = threading.Lock()


def install() -> ThreadLocalStdout:
    """Đặt proxy làm sys.stdout (idempotent). Trả về proxy."""
    with _install_lock:
        if not isinstance(sys.stdout, ThreadLocalStdout):
            sys.stdout = ThreadLocalStdout(sys.stdout)
        return sys.stdout


@contextlib.contextmanager
def thread_redirect_stdout(target):
    """Thay thế contextlib.redirect_stdout, chỉ có hiệu lực trong luồng hiện tại."""
    proxy = install()
    with proxy.capture(target):
        yield target


def patch_langchain_repl() -> bool:
    """PythonAstREPLTool import redirect_stdout ở cấp module -> thay bằng bản theo luồng."""
    try:
        import langchain_experimental.tools.python.tool as _tool
    except Exception:
        return False
    if getattr(_tool, "redirect_stdout", None) is not thread_redirect_stdout:
        _tool.redirect_stdout = thread_redirect_stdout
    return True
