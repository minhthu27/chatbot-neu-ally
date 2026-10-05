"""Test session key (session_id, user_id) — không cần Ollama."""
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from api8018 import get_session, _sessions


class TestSession(unittest.TestCase):
    def setUp(self):
        _sessions.clear()

    def test_different_user_different_session(self):
        s1 = get_session("sess_A", "user1@x.com")
        s2 = get_session("sess_A", "user2@x.com")
        self.assertIsNot(s1, s2)

    def test_empty_user_is_anonymous(self):
        s1 = get_session("sess_A", "user1@x.com")
        s3 = get_session("sess_A", "")
        self.assertIsNot(s1, s3)
        self.assertIn(("sess_A", "_anonymous_"), _sessions)

    def test_same_user_same_session(self):
        s1 = get_session("sess_A", "user1@x.com")
        s4 = get_session("sess_A", "user1@x.com")
        self.assertIs(s1, s4)


if __name__ == "__main__":
    unittest.main()