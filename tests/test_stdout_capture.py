"""[GĐ-B3] Bắt stdout theo luồng — không cần Ollama."""
import io
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import stdout_capture as sc


class TestThreadLocalStdout(unittest.TestCase):
    def setUp(self):
        self._orig = sys.stdout

    def tearDown(self):
        sys.stdout = self._orig

    def test_two_threads_do_not_leak(self):
        """Luồng A đang bắt; luồng B in log -> log B KHÔNG vào buffer A."""
        outer = io.StringIO()
        with redirect_stdout(outer):          # "stdout thật" giả lập
            sc.install()
            buf_a = io.StringIO()
            started = threading.Event()
            done_b = threading.Event()

            def worker_a():
                with sc.thread_redirect_stdout(buf_a):
                    print("A1")
                    started.set()
                    done_b.wait(5)
                    print("A2")

            def worker_b():
                started.wait(5)
                for i in range(20):
                    print(f"[table branch] B{i}")
                done_b.set()

            ta, tb = threading.Thread(target=worker_a), threading.Thread(target=worker_b)
            ta.start(); tb.start(); ta.join(); tb.join()
            sys.stdout = outer   # gỡ proxy trước khi thoát redirect
        self.assertEqual(buf_a.getvalue().split(), ["A1", "A2"])
        self.assertIn("[table branch] B0", outer.getvalue())
        self.assertNotIn("A1", outer.getvalue())

    def test_nested_inner_takes_precedence(self):
        """Giữ ngữ nghĩa cũ: buffer trong nhận nội dung, buffer ngoài không thấy."""
        outer, inner = io.StringIO(), io.StringIO()
        sc.install()
        with sc.thread_redirect_stdout(outer):
            print("ngoai")
            with sc.thread_redirect_stdout(inner):
                print("trong")
            print("ngoai2")
        self.assertEqual(outer.getvalue().split(), ["ngoai", "ngoai2"])
        self.assertEqual(inner.getvalue().split(), ["trong"])

    def test_interleaved_exit_does_not_stick(self):
        """2 luồng vào/ra xen kẽ -> sau cùng sys.stdout vẫn là proxy, không kẹt StringIO."""
        proxy = sc.install()
        b1, b2 = io.StringIO(), io.StringIO()
        e1, e2 = threading.Event(), threading.Event()

        def t1():
            with sc.thread_redirect_stdout(b1):
                e1.set(); e2.wait(5); time.sleep(0.01)

        def t2():
            e1.wait(5)
            with sc.thread_redirect_stdout(b2):
                e2.set()

        x, y = threading.Thread(target=t1), threading.Thread(target=t2)
        x.start(); y.start(); x.join(); y.join()
        self.assertIs(sys.stdout, proxy)
        self.assertIs(proxy._target(), proxy._real)

    def test_install_idempotent(self):
        p1 = sc.install()
        p2 = sc.install()
        self.assertIs(p1, p2)

    def test_patch_langchain_repl(self):
        if not sc.patch_langchain_repl():
            self.skipTest("langchain_experimental không có")
        import langchain_experimental.tools.python.tool as t
        self.assertIs(t.redirect_stdout, sc.thread_redirect_stdout)


if __name__ == "__main__":
    unittest.main()
