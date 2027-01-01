import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_daily_archive import FILES, MANAGED_FILES, inspect


class ArchiveTests(unittest.TestCase):
    def test_absent_date(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(set(inspect(Path(tmp), date(2026, 12, 30)).values()), {"missing"})

    def test_present_empty_legacy_and_unreadable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "2026-12-30"
            folder.mkdir()
            (folder / FILES[0]).write_text("# report", encoding="utf-8")
            (folder / FILES[1]).write_text(" ", encoding="utf-8")
            (folder / "doubao_evening.md").write_text("# legacy", encoding="utf-8")
            (folder / FILES[4]).write_bytes(bytes([255]))
            self.assertEqual(
                list(inspect(root, date(2026, 12, 30)).values()),
                ["present", "empty", "missing", "legacy_name", "unreadable"],
            )

    def test_managed_acceptance_excludes_external_agents(self):
        self.assertEqual(MANAGED_FILES, ("chatgpt_morning.md", "miaoxiang_cn_overnight.md"))
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "2026-12-30"
            folder.mkdir()
            (folder / "chatgpt_morning.md").write_text("# morning", encoding="utf-8")
            (folder / "miaoxiang_cn_overnight.md").write_text("# notices", encoding="utf-8")
            result = inspect(Path(tmp), date(2026, 12, 30))
            self.assertTrue(all(result[name] == "present" for name in MANAGED_FILES))
            self.assertEqual(result["qwen_us_overnight.md"], "missing")
            self.assertEqual(result["qwen_us_premarket.md"], "missing")
            self.assertEqual(result["doubao_cn_postmarket.md"], "missing")

    def test_all_present(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "2026-12-30"
            folder.mkdir()
            for name in FILES:
                (folder / name).write_text("# report", encoding="utf-8")
            self.assertEqual(set(inspect(root, date(2026, 12, 30)).values()), {"present"})


if __name__ == "__main__":
    unittest.main()
