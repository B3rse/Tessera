import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.download_examples import retire_demo


class DemoRetirement(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.slides = root / "slides"
        self.slides.mkdir()
        self.backup = root / "backup"
        self.reference = root / "original.json"
        self.notes = self.slides / "demo.json"
        self.pins = [{"x": 1, "y": 2, "text": "Example"}]
        self.reference.write_text(json.dumps({"pins": self.pins, "strokes": []}))
        self.notes.write_text(self.reference.read_text())
        (self.slides / "demo.dzi").write_text('<Size Width="8192" Height="6144"/>')
        (self.slides / "demo_files").mkdir()
        self.names = {"demo.dzi", "demo.json", "demo_files"}

    def retire(self):
        retire_demo(self.slides, self.backup, self.reference)

    def assert_intact(self):
        self.assertEqual({p.name for p in self.slides.iterdir()}, self.names)

    def test_invalid_notes_never_match(self):
        for invalid in ("{", "null", "{}"):
            with self.subTest(invalid=invalid):
                self.reference.write_text(invalid)
                self.notes.write_text(invalid)
                self.retire()
                self.assert_intact()
                self.assertFalse(self.backup.exists())

    def test_partial_backup_is_untouched(self):
        self.backup.mkdir()
        existing = self.backup / "demo_files"
        existing.mkdir()
        self.retire()
        self.assert_intact()
        self.assertEqual(list(self.backup.iterdir()), [existing])

    def test_edited_notes_are_preserved(self):
        self.notes.write_text(
            json.dumps({"pins": self.pins, "strokes": [[[1, 2], [3, 4]]]})
        )
        self.retire()
        self.assert_intact()

    def assert_retired(self):
        self.retire()
        self.assertEqual({p.name for p in self.backup.iterdir()}, self.names)
        self.assertEqual(list(self.slides.iterdir()), [])

    def test_legacy_notes(self):
        self.notes.write_text(json.dumps(self.pins))
        self.assert_retired()

    def test_reformatted_notes(self):
        self.notes.write_text(
            json.dumps(json.loads(self.reference.read_text()), indent=2)
        )
        self.assert_retired()

    def test_move_failure_restores_files(self):
        rename = Path.rename

        def fail_on_tiles(src, dst):
            if src.name == "demo_files":
                raise OSError("Simulated move failure")
            return rename(src, dst)

        with patch.object(Path, "rename", fail_on_tiles), self.assertRaises(OSError):
            self.retire()
        self.assert_intact()
        self.assertFalse(self.backup.exists())
