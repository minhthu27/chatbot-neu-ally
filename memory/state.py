"""[M1] Trạng thái hội thoại theo phiên — cache trong tiến trình, có lock + TTL (không dùng Redis).

Khóa = (session_id, user_key). Trạng thái nhỏ, có cấu trúc (slot), KHÔNG lưu văn bản câu trả lời:
  focus        : thực thể đang nói tới {table, pk, name, noun} hoặc None
  focus_turn   : lượt đặt focus (để giới hạn "câu mềm" trong cửa sổ thời gian)
  last_resolved: câu hỏi (đã giải ngữ cảnh) của lượt trước
  turn, ts     : số lượt, thời điểm cập nhật
"""
import copy
import threading
import time

_EMPTY = {"focus": None, "focus_ts": 0.0, "last_resolved": "", "turn": 0, "ts": 0.0}


class StateCache:
    def __init__(self, ttl_s: float = 1800, max_items: int = 20000):
        self.ttl_s = ttl_s
        self.max_items = max_items
        self._lock = threading.Lock()
        self._d: dict = {}

    def _gc(self, now: float):
        """Dọn trạng thái hết hạn — gọi khi ĐANG giữ lock (sửa lỗi H2: không duyệt dict khi luồng khác ghi)."""
        dead = [k for k, v in self._d.items() if now - v["ts"] > self.ttl_s]
        for k in dead:
            del self._d[k]
        if len(self._d) > self.max_items:          # chặn phình bộ nhớ: bỏ phiên cũ nhất
            for k, _ in sorted(self._d.items(), key=lambda kv: kv[1]["ts"])[: len(self._d) - self.max_items]:
                del self._d[k]

    def get(self, key) -> dict:
        """Bản SAO trạng thái (rỗng nếu chưa có / hết hạn) — người gọi sửa thoải mái rồi put()."""
        now = time.time()
        with self._lock:
            self._gc(now)
            return copy.deepcopy(self._d.get(key) or _EMPTY)

    def put(self, key, state: dict, turn: int):
        """Ghi có điều kiện: chỉ nhận lượt MỚI hơn lượt đang lưu (2 request cùng phiên chạy song song → lượt sau thắng)."""
        now = time.time()
        with self._lock:
            cur = self._d.get(key)
            if cur and cur["turn"] >= turn:
                return False
            st = copy.deepcopy(state)
            st["turn"], st["ts"] = turn, now
            self._d[key] = st
            return True

    def patch(self, key, **fields) -> bool:
        """[cq1] Gắn trường phụ (vd tóm tắt nền) vào trạng thái hiện có KHÔNG đổi lượt — không ghi đè lượt mới hơn."""
        with self._lock:
            cur = self._d.get(key)
            if not cur:
                return False
            cur.update(copy.deepcopy(fields))
            return True

    def drop(self, key):
        with self._lock:
            self._d.pop(key, None)

    def drop_where(self, pred) -> int:
        """[M3] Xóa mọi khóa thỏa pred(key) — vd khi người dùng xóa hội thoại / tài khoản."""
        with self._lock:
            ks = [k for k in self._d if pred(k)]
            for k in ks:
                del self._d[k]
            return len(ks)

    def __len__(self):
        with self._lock:
            return len(self._d)
