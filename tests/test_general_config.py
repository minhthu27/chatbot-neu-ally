"""Test general_config.py — không cần Ollama."""
import json
import shutil
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import general_config as gc


class TestGeneralConfig(unittest.TestCase):
    def setUp(self):
        self.bak = gc.CONFIG_PATH.with_suffix(".json.test_bak")
        if gc.CONFIG_PATH.exists():
            shutil.copy2(gc.CONFIG_PATH, self.bak)
        gc._config_cache = None

    def tearDown(self):
        if self.bak.exists():
            shutil.copy2(self.bak, gc.CONFIG_PATH)
            self.bak.unlink()
        gc._config_cache = None

    def test_get_returns_default_when_missing(self):
        gc.CONFIG_PATH.unlink(missing_ok=True)
        gc._config_cache = None
        cfg = gc.get_config()
        self.assertEqual(cfg["version"], 1)
        self.assertTrue(gc.CONFIG_PATH.exists())

    def test_get_does_not_cache_when_corrupt(self):
        gc.CONFIG_PATH.write_text("{{{ not json", encoding="utf-8")
        gc._config_cache = None
        c1 = gc.get_config()
        self.assertEqual(c1["version"], 1)
        self.assertIsNone(gc._config_cache, "cache phải None sau lần gọi với file hỏng")

    def test_get_recovers_after_fix(self):
        gc.CONFIG_PATH.write_text("{{{ not json", encoding="utf-8")
        gc._config_cache = None
        gc.get_config()
        shutil.copy2(self.bak, gc.CONFIG_PATH)
        c2 = gc.get_config()
        self.assertIsNotNone(gc._config_cache)

    def test_reload_raises_on_corrupt(self):
        gc.CONFIG_PATH.write_text("{{{ not json", encoding="utf-8")
        gc._config_cache = None
        with self.assertRaises(Exception):
            gc.reload_config()


if __name__ == "__main__":
    unittest.main()