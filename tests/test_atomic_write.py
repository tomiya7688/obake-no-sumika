"""保存先を一時ファイル経由で置き換える共通の書き込みを確かめる。"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from engine.atomic_write import write_text_atomic
from engine.pixel_object_repository import PixelObjectRepository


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
        with mock.patch.object(os, "replace", side_effect=OSError("置き換えできません")) as replace:
            with self.assertRaises(OSError):
                write_text_atomic(self.target, "new\n")
        # PermissionError 以外は再試行しない
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old\n")
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])

    # {"責務": "一時的な拒否の後に保存できることを確かめる",
    #  "処理": "os.replace を2回 PermissionError にしてから本物を呼ぶ", "引数": {}, "戻り値": []}
    def test_a_temporarily_denied_replace_is_retried(self) -> None:
        self.target.write_text("old\n", encoding="utf-8")
        real = os.replace
        attempts: list[int] = []

        def flaky(source: Path, target: Path) -> None:
            attempts.append(1)
            if len(attempts) <= 2:
                raise PermissionError("使用中です")
            real(source, target)

        with mock.patch.object(os, "replace", side_effect=flaky):
            write_text_atomic(self.target, "new\n")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new\n")
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])

    # {"責務": "ピクセル画像の保存も一時的な拒否を再試行することを確かめる",
    #  "処理": "PNGと元データの置き換えを1回ずつ PermissionError にしてから本物を呼ぶ", "引数": {}, "戻り値": []}
    def test_pixel_object_save_retries_a_temporarily_denied_replace(self) -> None:
        repository = PixelObjectRepository(self.folder, self.folder / "objects", (2,), 2)
        pixels: list[list[str | None]] = [["#112233", None], [None, "#445566"]]
        real = os.replace
        denied: set[str] = set()

        def flaky(source: Path, target: Path) -> None:
            if str(target) not in denied:
                denied.add(str(target))
                raise PermissionError("使用中です")
            real(source, target)

        with mock.patch.object(os, "replace", side_effect=flaky):
            png_path, source_path = repository.save("石", 2, pixels)
        self.assertEqual(len(denied), 2)
        self.assertEqual(repository.load(source_path), (2, pixels))
        self.assertEqual(
            sorted(path.name for path in png_path.parent.iterdir()),
            sorted([png_path.name, source_path.name]),
        )

    # {"責務": "拒否が続けば失敗し、元のファイルが残ることを確かめる",
    #  "処理": "os.replace を常に PermissionError にする", "引数": {}, "戻り値": []}
    def test_a_permanently_denied_replace_gives_up_and_keeps_the_old_file(self) -> None:
        self.target.write_text("old\n", encoding="utf-8")
        with mock.patch.object(os, "replace", side_effect=PermissionError("使用中です")) as replace:
            with self.assertRaises(PermissionError):
                write_text_atomic(self.target, "new\n")
        self.assertGreater(replace.call_count, 1)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "old\n")
        self.assertEqual([path.name for path in self.folder.iterdir()], ["data.json"])

    # {"責務": "Windowsで読み手が短時間開いていても保存できることを確かめる",
    #  "処理": "別スレッドで保存先を0.1秒開き、開いた後に保存する", "引数": {}, "戻り値": []}
    @unittest.skipUnless(sys.platform == "win32", "開いたファイルの置き換えを拒むのはWindowsだけ")
    def test_a_file_held_open_briefly_is_still_saved(self) -> None:
        self.target.write_text("old\n", encoding="utf-8")
        opened = threading.Event()

        def hold() -> None:
            with self.target.open(encoding="utf-8"):
                opened.set()
                time.sleep(0.1)

        reader = threading.Thread(target=hold)
        reader.start()
        self.addCleanup(reader.join)
        self.assertTrue(opened.wait(timeout=5))
        write_text_atomic(self.target, "new\n")
        reader.join()
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new\n")


if __name__ == "__main__":
    unittest.main()
