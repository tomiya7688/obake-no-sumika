"""ホーム画面と、ホーム・作業画面の切り替えを確かめる。"""

import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from tests.tk_support import require_tk
from tests.user_settings_support import SETTINGS_ENV

require_tk()

import tkinter as tk

import engine_app
from engine.godot_runner import GodotInvocation
from engine.main_window import MainWindow
from engine.manifest_loader import load_project_manifest
from engine.process_launcher import ProcessLauncher
from engine.project_creator import ProjectCreator

BUNDLED = PROJECT_DIR / "engine_project.json"


def widgets(widget, widget_class):
    """子孫の部品のうち、指定の種類のものを返す。"""
    found = [widget] if widget.winfo_class() == widget_class else []
    for child in widget.winfo_children():
        found.extend(widgets(child, widget_class))
    return found


def texts(root, widget_class="TButton"):
    return [widget.cget("text") for widget in widgets(root, widget_class)]


class HomeSupport(unittest.TestCase):
    """非表示のウィンドウと一時フォルダーを用意する（テスト自体は持たない）。"""

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.update_idletasks()
        self.addCleanup(self.root.destroy)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        # 利用者設定は各テストの一時フォルダーへ向け、テスト同士で最近のプロジェクトを共有しない
        settings = patch.dict(os.environ, {SETTINGS_ENV: str(self.temp / "settings.json")})
        settings.start()
        self.addCleanup(settings.stop)

    def broken_manifest(self):
        path = self.temp / "engine_project.json"
        path.write_text("{", encoding="utf-8")
        return path

    def button(self, text):
        return next(b for b in widgets(self.root, "TButton") if b.cget("text") == text)


# {
#   "責務": "起動時の画面（定義なし・正しい定義・壊れた定義）と、ホームの診断・再読込・取消を確かめる"
# }
class StartScreenTests(HomeSupport):
    def test_without_a_project_the_home_has_no_project_operations(self):
        window = MainWindow(self.root)
        self.assertIsNone(window.manifest)
        self.assertEqual(self.root.title(), "エンジン")
        # 最近のプロジェクトは同梱の項目だけ。編集・実行の操作は出さない
        self.assertEqual(
            texts(self.root, "TButton"),
            [
                "新規プロジェクトを作成",
                "プロジェクトを開く",
                "おばけの住処",
                "変更",
                "自動検出に戻す",
            ],
        )
        self.assertEqual(widgets(self.root, "TRadiobutton"), [])
        self.assertEqual(window._monitor._state_poll_ids, set())

    def test_a_valid_project_opens_the_workspace(self):
        window = MainWindow(self.root)
        self.assertTrue(window.try_open(BUNDLED))
        labels = texts(self.root)
        self.assertIn("ホームへ戻る", labels)
        self.assertNotIn("プロジェクトを開く", labels)
        self.assertNotIn("新規プロジェクトを作成", labels)
        self.assertIsNone(window.failure)

    def test_run_gui_opens_the_home_for_a_broken_project(self):
        broken = self.broken_manifest()
        opened = []
        real_init = MainWindow.__init__

        def remember(window, *args, **kwargs):
            opened.append(window)
            real_init(window, *args, **kwargs)

        with (
            patch("tkinter.Tk", return_value=self.root),
            patch.object(self.root, "mainloop"),
            patch.object(MainWindow, "__init__", remember),
        ):
            self.assertEqual(engine_app.run_gui(broken), 0)
        failure = opened[0].failure
        self.assertEqual(failure.path, broken.resolve())
        self.assertTrue(
            failure.message.startswith("JSONの書式が正しくありません（1行目の2文字目）")
        )
        shown = texts(self.root, "TLabel")
        self.assertIn(str(broken.resolve()), shown)
        self.assertIn(f"原因: {failure.message}", shown)

    def test_the_diagnosis_lists_the_syntax_error_without_opening_an_editor(self):
        window = MainWindow(self.root)
        self.assertFalse(window.try_open(self.broken_manifest()))
        with patch("engine.home_view.show_diagnostics") as shown:
            self.button("診断を開く").invoke()
        self.assertEqual([item.code for item in shown.call_args.args[2]], ["manifest_invalid"])
        self.assertEqual(shown.call_args.kwargs, {})

    def test_reload_clears_the_failure_once_the_file_is_fixed(self):
        window = MainWindow(self.root)
        broken = self.broken_manifest()
        window.try_open(broken)
        (self.temp / "game.py").write_text("", encoding="utf-8")
        broken.write_text(
            json.dumps({"schema_version": 1, "name": "直した", "entrypoint": "game.py"}),
            encoding="utf-8",
        )
        self.button("もう一度読み込む").invoke()
        assert window.manifest is not None
        self.assertEqual(window.manifest.name, "直した")
        self.assertIsNone(window.failure)
        window.show_home()
        self.assertNotIn("診断を開く", texts(self.root))

    def test_cancelling_the_file_dialog_stays_on_the_home(self):
        window = MainWindow(self.root)
        with patch("engine.home_view.filedialog.askopenfilename", return_value=""):
            self.button("プロジェクトを開く").invoke()
        self.assertIsNone(window.manifest)


# {
#   "責務": "定義どおりの作業画面と、ホームとの行き来で予約と監視がどうなるかを確かめる"
# }
class WorkspaceSwitchTests(HomeSupport):
    def test_a_differently_built_project_is_shown_as_defined(self):
        (self.temp / "game.py").write_text("", encoding="utf-8")
        (self.temp / "tool.py").write_text("", encoding="utf-8")
        path = self.temp / "engine_project.json"
        raw = {
            "schema_version": 1,
            "name": "別の作品",
            "entrypoint": "game.py",
            "runtimes": ["python", "godot"],
            "editors": [{"id": "map", "label": "地図を直す", "script": "tool.py"}],
        }
        path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        window = MainWindow(self.root)
        window.open_project(path)
        self.assertEqual(
            texts(self.root),
            [
                "ホームへ戻る",
                "ゲームを実行",
                "プレイテスト（再起動）",
                "プレイテストを停止",
                "地図を直す",
                "プロジェクトを検証",
            ],
        )
        self.assertEqual(texts(self.root, "TRadiobutton"), ["Python版", "Godot版"])

    def test_a_template_without_editors_says_so(self):
        window = MainWindow(self.root)
        window.open_project(ProjectCreator().create_project(self.temp, "t", "minimal"))
        self.assertIn("エディターはありません", texts(self.root, "TLabel"))

    def test_returning_home_leaves_no_state_check_and_keeps_one_after_reopening(self):
        manifest = load_project_manifest(BUNDLED)
        window = MainWindow(self.root, manifest, ProcessLauncher(manifest))
        for _ in range(3):
            self.button("ホームへ戻る").invoke()
            self.assertEqual(window._monitor._state_poll_ids, set())
            window.open_project(BUNDLED)
            self.assertEqual(len(window._monitor._state_poll_ids), 1)

    def test_returning_home_cancels_the_preparation_but_keeps_the_launch_watch(self):
        manifest = load_project_manifest(BUNDLED)
        launcher = ProcessLauncher(manifest)
        future: Future[GodotInvocation] = Future()
        window = MainWindow(self.root, manifest, launcher)
        with patch.object(launcher, "prepare_godot_async", return_value=future):
            window._workspace._launch_godot()
        with patch.object(launcher, "launch_game") as launch:
            window._workspace._launch_game()
        self.assertTrue(launch.called)
        window.show_home()
        self.assertTrue(future.cancelled())
        self.assertEqual(window._monitor._state_poll_ids, set())
        self.assertEqual(len(window._monitor._launch_poll_ids), 1)

    def test_a_missing_godot_leaves_the_screen_usable(self):
        manifest = load_project_manifest(BUNDLED)
        launcher = ProcessLauncher(manifest)
        window = MainWindow(self.root, manifest, launcher)
        with (
            patch.object(
                launcher, "prepare_godot_async", side_effect=OSError("Godot 4が見つかりません")
            ),
            patch("engine.project_workspace.messagebox.showerror"),
        ):
            window._workspace._run_selected()
        self.button("ホームへ戻る").invoke()
        self.assertIn("プロジェクトを開く", texts(self.root))


if __name__ == "__main__":
    unittest.main()
