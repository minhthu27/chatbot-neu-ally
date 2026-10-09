"""[M2] Bộ ghi nền — đưa việc ghi file lịch sử ra khỏi đường /ask.

queue.Queue(maxsize) + 1 luồng daemon. Mỗi việc có khóa idempotent (vd turn_id): việc trùng khóa đang chờ bị bỏ, và
store.append_turn tự upsert theo message_id nên chạy lại cũng không nhân đôi. Lỗi → thử lại (0,5 / 2 / 5 s) rồi bỏ +
đếm + log (KHÔNG làm hỏng /ask). Hàng đợi đầy → bỏ + đếm. atexit: chờ tối đa 5 s cho hàng đợi cạn.
Kèm việc định kỳ (vd dọn dữ liệu quá hạn) chạy trong cùng luồng khi rảnh.
"""
from __future__ import annotations

import atexit
import logging
import queue
import threading
import time

log = logging.getLogger("memory.writer")


class BackgroundWriter:
    def __init__(self, maxsize: int = 1000, retries=(0.5, 2.0, 5.0), periodic=None, period_s: float = 3600):
        self._q: queue.Queue = queue.Queue(maxsize=maxsize)
        self._pending: set = set()
        self._plock = threading.Lock()
        self.retries = tuple(retries)
        self.periodic = periodic
        self.period_s = period_s
        self._next_periodic = time.time() + 60
        self.stats = {"enqueued": 0, "done": 0, "dropped_full": 0, "dropped_dup": 0, "failed": 0, "retried": 0}
        self._t = threading.Thread(target=self._run, name="memory-writer", daemon=True)
        self._t.start()
        atexit.register(self.flush, 5.0)

    def submit(self, key: str, fn) -> bool:
        """Đưa việc vào hàng đợi; không bao giờ ném lỗi, không chặn."""
        try:
            with self._plock:
                if key in self._pending:
                    self.stats["dropped_dup"] += 1
                    return False
                self._pending.add(key)
            self._q.put_nowait((key, fn))
            self.stats["enqueued"] += 1
            return True
        except queue.Full:
            with self._plock:
                self._pending.discard(key)
            self.stats["dropped_full"] += 1
            log.warning("[M2] hàng đợi ghi nền đầy — bỏ 1 việc (lịch sử lượt này không được lưu)")
            return False
        except Exception as e:          # pragma: no cover
            log.warning(f"[M2] không đưa được việc vào hàng đợi: {type(e).__name__}")
            return False

    def _run_one(self, key, fn):
        for i, delay in enumerate((0.0,) + self.retries):
            if delay:
                time.sleep(delay)
                self.stats["retried"] += 1
            try:
                fn()
                self.stats["done"] += 1
                return
            except Exception as e:
                log.warning(f"[M2] ghi nền lỗi (lần {i + 1}): {type(e).__name__}: {e}")
        self.stats["failed"] += 1

    def _run(self):
        while True:
            try:
                key, fn = self._q.get(timeout=5)
            except queue.Empty:
                key = None
            if key is not None:
                try:
                    self._run_one(key, fn)
                finally:
                    with self._plock:
                        self._pending.discard(key)
                    self._q.task_done()
            if self.periodic and time.time() >= self._next_periodic:
                self._next_periodic = time.time() + self.period_s
                try:
                    self.periodic()
                except Exception as e:
                    log.warning(f"[M2] việc định kỳ lỗi: {type(e).__name__}: {e}")

    def flush(self, timeout: float = 5.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self._q.unfinished_tasks == 0:
                return True
            time.sleep(0.02)
        return self._q.unfinished_tasks == 0

    def qsize(self) -> int:
        return self._q.qsize()
