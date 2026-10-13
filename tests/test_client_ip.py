"""[y2030] IP thật sau proxy cục bộ: chỉ tin X-Real-IP / X-Forwarded-For khi kết nối đến từ proxy tin cậy (loopback)."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import client_ip


class TestClientIp(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.pop("TRUSTED_PROXIES", None)

    def tearDown(self):
        os.environ.pop("TRUSTED_PROXIES", None)
        if self._old is not None:
            os.environ["TRUSTED_PROXIES"] = self._old

    def test_direct_client_cannot_spoof(self):
        h = {"X-Real-IP": "10.0.0.5", "X-Forwarded-For": "10.0.0.5"}
        self.assertEqual(client_ip.resolve("203.0.113.9", h), "203.0.113.9")
        self.assertEqual(client_ip.resolve("172.30.2.3", h), "172.30.2.3")      # NEUAI gọi thẳng: giữ nguyên

    def test_behind_local_proxy_uses_real_ip(self):
        self.assertEqual(client_ip.resolve("127.0.0.1", {"X-Real-IP": "14.191.162.130"}), "14.191.162.130")
        # X-Forwarded-For KHÔNG được tin (client tự thêm được) — chỉ X-Real-IP do nginx ghi đè
        self.assertEqual(client_ip.resolve("127.0.0.1", {"X-Forwarded-For": "1.2.3.4"}), "127.0.0.1")
        self.assertEqual(client_ip.resolve("127.0.0.1", {"X-Real-IP": "14.191.162.130",
                                                         "X-Forwarded-For": "1.2.3.4"}), "14.191.162.130")
        self.assertEqual(client_ip.resolve("::1", {"X-Real-IP": "2001:db8::1"}), "2001:db8::1")

    def test_local_tools_without_headers_stay_internal(self):
        self.assertEqual(client_ip.resolve("127.0.0.1", {}), "127.0.0.1")
        self.assertEqual(client_ip.resolve("127.0.0.1", {"X-Real-IP": "rác"}), "127.0.0.1")

    def test_trusted_proxies_env(self):
        os.environ["TRUSTED_PROXIES"] = "172.30.2.1"
        self.assertEqual(client_ip.resolve("172.30.2.1", {"X-Real-IP": "1.2.3.4"}), "1.2.3.4")
        self.assertEqual(client_ip.resolve("127.0.0.1", {"X-Real-IP": "1.2.3.4"}), "127.0.0.1")


if __name__ == "__main__":
    unittest.main()
