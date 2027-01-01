"""実際のGodotで、エンジンの画面の実行方式でGodot版を選んだ「ゲームを実行」が最後まで動くことを確認する。

準備の結果を差し替えず、画面が使う準備（prepare_godot_async）と起動（launch_prepared_godot）を
そのまま通す。Godotが無い環境では省く（GODOT_BIN または PATH）。
"""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))

from tests.tk_support import require_tk

require_tk()

import tkinter as tk

from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher
from engine.project_creator import ProjectCreator
from tests.godot_support import create_godot_test_project, find_test_godot

GODOT = find_test_godot()


class HeadlessGodotLauncher(ProcessLauncher):
    """画面のボタンが呼ぶ準備に、headless と短いフレーム数だけを足す（実Godotは実際に動く）。"""

    def prepare_godot_async(self, **kwargs):
        return super().prepare_godot_async(
            executable=GODOT, headless=True, test_frames=120, seed=12345, **kwargs
        )


@unittest.skipUnless(GODOT, "Godot runtime unavailable; set GODOT_BIN")
class MainWindowRealGodotTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk を開けません: {error}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.logs = tempfile.TemporaryDirectory(prefix="Godot 画面 ")
        self.addCleanup(self.logs.cleanup)

    def window(self) -> MainWindow:
        manifest = load_project_manifest(ROOT / "engine_project.json")
        launcher = HeadlessGodotLauncher(manifest, log_dir=Path(self.logs.name))
        return MainWindow(self.root, manifest, launcher)

    def godot_button(self, window: MainWindow):
        """Godot版を選んだ状態の実行ボタンを返す。"""
        window._workspace._runtime.set("godot")
        button = window._workspace._run_button
        self.assertIsNotNone(button)
        assert button is not None
        return button

    def wait_for(self, condition, seconds: float = 90) -> None:
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.05)
        self.assertTrue(condition(), "画面が時間内に終わりませんでした")

    def test_the_button_runs_real_godot_to_a_clean_exit(self) -> None:
        window = self.window()
        statuses: list[str] = []
        window.status.trace_add("write", lambda *_: statuses.append(window.status.get()))
        # 準備の失敗（作業画面）と、起動後の異常終了（監視）の両方を見る。モジュールごと差し替えて取り違えを防ぐ
        with (
            patch("engine.project_workspace.messagebox") as workspace_box,
            patch("engine.launch_monitor.messagebox") as monitor_box,
        ):
            self.godot_button(window).invoke()
            self.assertEqual(window.status.get(), "Godot版を準備しています")
            self.assertTrue(self.godot_button(window).instate(["disabled"]))
            self.wait_for(lambda: "が終了しました" in window.status.get())
            workspace_box.showerror.assert_not_called()
            monitor_box.showerror.assert_not_called()
        # 準備 → 起動の確認 → 終了の順に、状態が進む
        order = [
            next(i for i, text in enumerate(statuses) if key in text)
            for key in ("準備しています", "起動を確認しています", "が終了しました")
        ]
        self.assertEqual(order, sorted(order))
        self.assertTrue(self.godot_button(window).instate(["!disabled"]))
        self.assertEqual(window._monitor._launch_poll_ids, set())
        # Godotが実際に動いた証拠: ログに、会話の読込と、指定フレームでの正常終了が残る
        logs = sorted(Path(self.logs.name).glob("godot-*.log"))
        self.assertEqual(len(logs), 1)
        output = logs[0].read_text(encoding="utf-8", errors="replace")
        self.assertIn("CONVERSATION_DECK runnable=", output)
        self.assertIn("GODOT_SMOKE_OK frames=120 ghosts=2", output)
        self.assertNotIn("SCRIPT ERROR", output)

    def test_a_project_without_runtimes_offers_no_godot_choice(self) -> None:
        with tempfile.TemporaryDirectory(prefix="Godot非対応の住処 ") as directory:
            manifest_path = ProjectCreator().create_project(Path(directory), "雛形", "minimal")
            manifest = load_project_manifest(manifest_path)
            launcher = HeadlessGodotLauncher(manifest, log_dir=Path(self.logs.name))
            window = MainWindow(self.root, manifest, launcher)
            self.assertEqual(window._workspace._runtime_buttons, {})
            self.assertEqual(window._workspace._runtime.get(), "python")

    def test_a_project_godot_cannot_run_is_reported_in_the_window(self) -> None:
        # 起動準備を通る構成で、Godotが部屋データを読み込んだときのエラーを確認する。
        with tempfile.TemporaryDirectory(prefix="Godotが動かせない住処 ") as directory:
            manifest_path = create_godot_test_project(Path(directory), "雛形")
            manifest = load_project_manifest(manifest_path)
            manifest.content["room"].write_text("{", encoding="utf-8")
            launcher = HeadlessGodotLauncher(manifest, log_dir=Path(self.logs.name))
            window = MainWindow(self.root, manifest, launcher)
            with patch("engine.launch_monitor.messagebox.showerror") as error:
                self.godot_button(window).invoke()
                self.wait_for(lambda: error.called, seconds=60)
            self.assertIn("異常終了しました（終了コード: 1）", window.status.get())
            # ダイアログに、Godotの実際のエラーと、ログの場所が出る
            self.assertRegex(error.call_args.args[1], r"Invalid JSON: .*room\.json")
            self.assertIn("ログ:", error.call_args.args[1])
            logs = list(Path(self.logs.name).glob("godot-*.log"))
            self.assertEqual(len(logs), 1)
            self.assertNotIn(
                "GODOT_SMOKE_OK", logs[0].read_text(encoding="utf-8", errors="replace")
            )


if __name__ == "__main__":
    unittest.main()
