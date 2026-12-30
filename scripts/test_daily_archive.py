import tempfile
import unittest
from datetime import date
from pathlib import Path

from check_daily_archive import inspect, FILES, MANAGED_FILES

class ArchiveAcceptanceTests(unittest.TestCase):
    def test_managed_scope_is_chatgpt_and_miaoxiang_only(self):
        self.assertEqual(MANAGED_FILES, ("chatgpt_morning.md", "miaoxiang_cn_overnight.md"))

    def test_external_agent_slots_do_not_change_managed_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "2026-12-30"
            folder.mkdir()
            (folder / "chatgpt_morning.md").write_text("# morning", encoding="utf-8")
            (folder / "miaoxiang_cn_overnight.md").write_text("# notices", encoding="utf-8")
            result = inspect(Path(tmp), date(2026, 12, 30))
            self.assertTrue(all(result[name] == "present" for name in MANAGED_FILES))
            self.assertEqual(result["qwen_us_overnight.md"], "missing")
            self.assertEqual(result["qwen_us_premarket.md"], "missing")
            self.assertEqual(result["doubao_cn_postmarket.md"], "missing")

    def test_empty_and_unreadable_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "2026-12-30"
            folder.mkdir()
            (folder / "chatgpt_morning.md").write_text("  ", encoding="utf-8")
            (folder / "miaoxiang_cn_overnight.md").write_bytes(b"\xff")
            result = inspect(Path(tmp), date(2026, 12, 30))
            self.assertEqual(result["chatgpt_morning.md"], "empty")
            self.assertEqual(result["miaoxiang_cn_overnight.md"], "unreadable")

if __name__ == "__main__":
    unittest.main()
