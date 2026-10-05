"""Test G1-5: đổi followup_rules → reload → hành vi đổi."""
import json
import shutil
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import general_config as gc
from api8018 import has_followup_signal


class TestConfigReload(unittest.TestCase):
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

    def test_add_keyword_changes_behavior(self):
        # Câu test: "xyzabc học phí k65" — ban đầu không có keyword
        q = "xyzabc học phí k65"
        self.assertFalse(has_followup_signal(q),
                         "Trước reload: câu không có followup signal")

        # Đọc config hiện tại, thêm keyword dài
        cfg = json.loads(gc.CONFIG_PATH.read_text(encoding="utf-8"))
        cfg["followup_rules"]["keywords"].append("xyzabc")
        gc.CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        gc.reload_config()

        self.assertTrue(has_followup_signal(q),
                        "Sau reload: câu có keyword mới phải True")


if __name__ == "__main__":
    unittest.main()