import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_daily_archive import FILES, inspect

class ArchiveTests(unittest.TestCase):
    def test_absent_date(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(set(inspect(Path(tmp),date(2026,12,30)).values()),{"missing"})
    def test_present_empty_and_legacy(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"2026-12-30"; folder.mkdir()
            (folder/FILES[0]).write_text("# report",encoding="utf-8")
            (folder/FILES[1]).write_text(" ",encoding="utf-8")
            (folder/"doubao_evening.md").write_text("# legacy",encoding="utf-8")
            (folder/FILES[4]).write_bytes(b"\xff")
            self.assertEqual(list(inspect(root,date(2026,12,30)).values()),["present","empty","missing","legacy_name","unreadable"])
    def test_all_present(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"2026-12-30"; folder.mkdir()
            for name in FILES: (folder/name).write_text("# report",encoding="utf-8")
            self.assertEqual(set(inspect(root,date(2026,12,30)).values()),{"present"})
