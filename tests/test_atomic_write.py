"""保存先を一時ファイル経由で置き換える共通の書き込みを確かめる。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from engine.atomic_write import write_text_atomic


class WriteTextAtomicTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="atomic ")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.target = self.folder / "data.json"

    def test_writes_the_text_and_leaves_no_temporary_file(self) -> None:
        write_text_atomic(self.target, '{"a": "日本語"}\n')
        self.assertEqual(self.target.read_text(encoding="utf-8"), '{"a": "日本語"}\n')
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])

    def test_replaces_an_existing_file(self) -> None:
        self.target.write_text("old\n", encoding="utf-8")
        write_text_atomic(self.target, "new\n")
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new\n")
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])

    def test_a_failed_replace_keeps_the_old_file_and_removes_the_temporary(self) -> None:
        self.target.write_text("old\n", encoding="utf-8")
        with mock.patch.object(os, "replace", side_effect=OSError("置き換えできません")):
            with self.assertRaises(OSError):
                write_text_atomic(self.target, "new\n")
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old\n")
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])


if __name__ == "__main__":
    unittest.main()
